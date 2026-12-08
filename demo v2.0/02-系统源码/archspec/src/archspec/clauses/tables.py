"""表格解析：把规范附表里的数值抽成可检索的结构化数据。

为什么必须做这一层
------------------
开题报告「研究内容(1)」写的是「PDF 版面解析、条文切块、跨页续文归属、
表格还原、页码回填」。在补齐本模块之前，代码里只有一句
「系统不解析表格，因此标记 needs_table=True」—— 等于把最常被问的
一类问题（踏步最小宽度是多少）原封不动推回给用户。

为什么不用 PyMuPDF 的 find_tables()
-----------------------------------
实测这批 PDF 一个表格都识别不出来：find_tables() 返回 0 个表，
get_drawings() 返回 0 个图形对象 —— 规范正文里的表格没有任何框线，
而 find_tables 依赖线条与单元格边界推断结构。

更麻烦的是文本层：这批 PDF 由 OCR 转制，每个汉字是独立 span，
且同一行的 y 坐标有 0.5-2pt 的抖动。因此既不能靠框线，
也不能靠精确 y 值分组。本模块用两段式还原：

  1. 行聚类：按 y 坐标把 span 聚成行，容差取字高的一半。
  2. 列切分：在行内按 x 间距找列边界，阈值取字间距中位数的倍数。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pymupdf

_TABLE_REF = re.compile(
    r"(?:表|附表)\s*(\d{1,2}(?:\s*[.．,，]\s*\d{1,3}){0,3}|[0-9]{1,2})"
)

_TABLE_TITLE = re.compile(
    r"^\s*表\s*(\d{1,2}(?:\s*[.．,，]\s*\d{1,3}){0,3})\s*(.*)$"
)

_CLAUSE_HEAD = re.compile(r"^\s*\d{1,2}\s*[.．]\s*\d{1,2}\s*[.．]\s*\d{1,3}")

_ROW_TOL_RATIO = 0.5
_COL_GAP_RATIO = 4.0
@dataclass
class ExtractedTable:
    """从一页里还原出的一个表格。"""

    page: int
    ref: str = ""
    title: str = ""
    header: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    y0: float = 0.0
    y1: float = 0.0

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def col_count(self) -> int:
        if self.header:
            return len(self.header)
        return len(self.rows[0]) if self.rows else 0

    def to_dict(self) -> dict:
        return {
            "page": self.page,
            "ref": self.ref,
            "title": self.title,
            "header": list(self.header),
            "rows": [list(r) for r in self.rows],
            "row_count": self.row_count,
            "col_count": self.col_count,
        }

    def searchable_text(self) -> str:
        """拼成可检索文本。

        表头必须参与：用户问「踏步最小宽度」，单元格里只有 0.26，
        不把表头带进来，这条表格永远检索不到。
        """
        parts = []
        if self.ref:
            parts.append("表" + self.ref)
        if self.title:
            parts.append(self.title)
        parts.extend(self.header)
        for r in self.rows:
            parts.extend(c for c in r if c)
        return " ".join(parts)


def extract_table_refs(text: str) -> list[str]:
    """从条文正文里抽出它引用了哪些表，返回归一化表号。"""
    if not text:
        return []
    out: list[str] = []
    for m in _TABLE_REF.finditer(text):
        no = re.sub(r"\s*[.．,，]\s*", ".", m.group(1).strip())
        no = re.sub(r"\s+", "", no)
        if no and no not in out:
            out.append(no)
    return out


def _norm_no(raw: str) -> str:
    s = re.sub(r"\s*[.．,，]\s*", ".", (raw or "").strip())
    return re.sub(r"\s+", "", s)

def _spans(page):
    """收集页内所有非空 span：(文本, x0, y0, x1, y1, 字高)。"""
    out = []
    data = page.get_text("dict")
    for blk in data.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            for sp in ln.get("spans", []):
                txt = sp.get("text", "")
                if not txt.strip():
                    continue
                x0, y0, x1, y1 = sp["bbox"]
                out.append((txt, x0, y0, x1, y1, max(1.0, y1 - y0)))
    return out


def _cluster_rows(spans, tol_ratio=_ROW_TOL_RATIO):
    """按 y 坐标把 span 聚成行。

    用「当前行 y 的均值」做参考，而不是首元素的 y ——
    逐字 OCR 的抖动会累积，用均值更稳。
    """
    if not spans:
        return []
    ordered = sorted(spans, key=lambda s: (s[2], s[1]))
    rows = []
    cur = [ordered[0]]
    cur_y = ordered[0][2]
    cur_h = ordered[0][5]

    for sp in ordered[1:]:
        tol = max(2.0, cur_h * tol_ratio)
        if abs(sp[2] - cur_y) <= tol:
            cur.append(sp)
            cur_y = sum(s[2] for s in cur) / len(cur)
            cur_h = max(cur_h, sp[5])
        else:
            rows.append(sorted(cur, key=lambda s: s[1]))
            cur = [sp]
            cur_y = sp[2]
            cur_h = sp[5]
    if cur:
        rows.append(sorted(cur, key=lambda s: s[1]))
    return rows


def _row_to_cells(row, gap_ratio=_COL_GAP_RATIO):
    """把一行的 span 按 x 间距切成单元格。

    先算字间距中位数，再以「中位数 x gap_ratio」为阈值判断列边界。
    这样被拆碎的数值（0 . 26）会重新拼回一格，
    而真正的列间距（通常 10pt 以上）会被切开。
    """
    if not row:
        return []

    gaps = []
    for a, b in zip(row, row[1:]):
        g = b[1] - a[3]
        if g >= 0:
            gaps.append(g)

    if not gaps:
        return ["".join(s[0] for s in row).strip()]

    # 列边界阈值。
    #
    # 实测这批 PDF 的间距分布是双峰的：
    #   字间距   0.5 - 2.0 pt（逐字 OCR 的相邻字）
    #   列间距  25 - 124 pt（「楼梯类别」与「最小宽度」之间）
    # 中间几乎没有过渡值，因此用中位数乘系数反而不可靠 ——
    # 一行里字间距远多于列间距，中位数落在 0.8pt，
    # 乘 4 只有 3.2pt，会把「。260165」里的 0.26 和 0.165 当成同格。
    # 改用绝对阈值：超过 12pt 的间隙一定是列边界（远大于任何字间距）。
    # 用「最小间距」而非中位数做基准。
    #
    # 实测数值行的 span 很少（5 个），间距为 [52.4, 4.9, 39.6, 5.4]，
    # 中位数落在 39.6 —— 乘系数后阈值变成 158pt，一个列都切不出来。
    # 而最小值 4.9 才是真正的字间距基准：4.9 x 4 = 19.6pt，
    # 能干净地分开 52pt 与 39pt 的列间隙，同时把 4.9pt 的「0」与「165」并回一格。
    gaps_sorted = sorted(gaps)
    min_gap = gaps_sorted[0]
    threshold = max(12.0, min_gap * gap_ratio)

    cells = []
    cur = row[0][0]
    prev_x1 = row[0][3]
    for sp in row[1:]:
        if sp[1] - prev_x1 > threshold:
            cells.append(cur.strip())
            cur = sp[0]
        else:
            cur += sp[0]
        prev_x1 = sp[3]
    cells.append(cur.strip())
    return cells

def _clean_cell(s: str) -> str:
    """单元格清理：压空白，并修 OCR 把前导 0 认成句号的情况。

    实测表格里出现「。．26」「。．25」—— OCR 把 0 认成了句号。
    只在这一类「标点紧跟数字」的模式上修，不动正文标点。
    """
    if not s:
        return ""
    s = s.replace("\n", " ")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^[。．.]+\s*(?=\d)", "0.", s)
    s = re.sub(r"(?<=\d)\s*\.\s*(?=\d)", ".", s)
    return s.strip()


def _is_numeric(cell: str) -> bool:
    return bool(re.fullmatch(r"[\d.]+\s*(?:m|mm|㎡|%)?", (cell or "").strip()))


def _is_fragment_row(row: list[str]) -> bool:
    """判断某行是否是「碎片行」。

    碎片行特征：只有一个非空单元格，且内容极短（单个标点、
    孤立数值、或者只有两三个字）。这类行是 OCR 把一行表格
    拆成多个视觉行的产物，应与相邻行合并。
    """
    filled = [c for c in row if c]
    if len(filled) != 1:
        return False
    return len(filled[0]) <= 6


def _merge_fragment_rows(cells: list[list[str]]) -> list[list[str]]:
    """把碎片行并回相邻的完整行。

    规则：
      · 碎片行并入「上一个非碎片行」的同列
      · 若碎片行出现在首行之前，并入下一个非碎片行
      · 连续碎片行依次追加

    合并时按列位置对齐：碎片若在第 1 列，就并到目标行第 1 列后面。
    """
    if not cells:
        return cells

    out: list[list[str]] = []
    pending: list[list[str]] = []

    for row in cells:
        if _is_fragment_row(row):
            pending.append(row)
            continue

        # 遇到完整行：先把之前挂起的碎片并进来
        if pending:
            row = _absorb(row, pending)
            pending = []
        out.append(row)

    # 末尾还有挂起碎片：并入最后一个完整行
    if pending and out:
        out[-1] = _absorb(out[-1], pending)

    return out or cells


def _absorb(target: list[str], fragments: list[list[str]]) -> list[str]:
    """把碎片行按列并进目标行。"""
    t = list(target)
    # 补齐列数，避免碎片落在目标行的列数之外
    for frag in fragments:
        for ci, val in enumerate(frag):
            if not val:
                continue
            while len(t) <= ci:
                t.append("")
            t[ci] = (t[ci] + val) if t[ci] else val
    return t


def extract_page_tables(page, page_no: int):
    """从一页里还原表格。

    定位方式：找「表 X.X.X」标题行，取其下方到下一个条号行之前的区域。
    没有表标题的页直接返回空 —— 不做全页猜测，猜错的表格比没有更糟。
    """
    spans = _spans(page)
    if not spans:
        return []

    rows = _cluster_rows(spans)
    if not rows:
        return []

    out = []
    i = 0
    while i < len(rows):
        line_text = "".join(s[0] for s in rows[i]).strip()
        m = _TABLE_TITLE.match(line_text)
        if not m:
            i += 1
            continue

        ref = _norm_no(m.group(1))
        title = m.group(2).strip()
        table_y0 = rows[i][0][2]

        body_rows = []
        j = i + 1
        table_y1 = table_y0
        while j < len(rows):
            t = "".join(s[0] for s in rows[j]).strip()
            if not t:
                j += 1
                continue
            if _CLAUSE_HEAD.match(t) or _TABLE_TITLE.match(t):
                break
            body_rows.append(rows[j])
            table_y1 = rows[j][0][3]
            j += 1

        if len(body_rows) >= 2:
            cells = [_row_to_cells(r) for r in body_rows]
            cells = [[_clean_cell(c) for c in row] for row in cells]
            # 跨行合并：OCR 常把一行的文字与数值拆到相邻的多个「视觉行」
            # （「以楼梯作为主要垂直交通的公共建筑」单独一行，
            #  「、」「0.26」「0.165」挤在下一行）。若不合并，
            # 表格会变成一堆只有一列有值的碎片行，无法阅读。
            cells = _merge_fragment_rows(cells)
            width = max(len(r) for r in cells)
            cells = [r + [""] * (width - len(r)) for r in cells]

            header = cells[0]
            data = cells[1:]
            if all(_is_numeric(c) for c in header if c):
                header = []
                data = cells

            out.append(ExtractedTable(
                page=page_no, ref=ref, title=title,
                header=header, rows=data,
                y0=table_y0, y1=table_y1,
            ))
        i = j if j > i else i + 1

    return out

def extract_tables(pdf_path: str, pages=None):
    """抽取指定页（或全部页）的表格。"""
    out = []
    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception:
        return out
    try:
        targets = pages if pages is not None else range(1, doc.page_count + 1)
        for pno in targets:
            if 1 <= pno <= doc.page_count:
                out.extend(extract_page_tables(doc[pno - 1], pno))
    finally:
        doc.close()
    return out


def attach_tables_to_clauses(clauses, tables, *, page_window: int = 2) -> int:
    """把表格挂到引用它的条文上，返回挂接成功的条文数。

    优先按表号精确匹配；表号对不上时按页码邻近兜底 ——
    规范表格常排在引用它的条文之后一两页。
    """
    if not clauses or not tables:
        return 0

    by_ref = {}
    by_page = {}
    for t in tables:
        if t.ref and t.ref not in by_ref:
            by_ref[t.ref] = t
        by_page.setdefault(t.page, []).append(t)

    attached = 0
    for c in clauses:
        text = getattr(c, "text", "") or ""
        refs = extract_table_refs(text)
        if not refs:
            continue

        picked = []
        cpage = getattr(c, "page", 0)
        for ref in refs:
            hit = by_ref.get(ref)
            if hit is None:
                for delta in range(0, page_window + 1):
                    for p in (cpage + delta, cpage - delta):
                        cand = by_page.get(p) or []
                        if cand:
                            hit = cand[0]
                            break
                    if hit:
                        break
            if hit is not None and hit not in picked:
                if not hit.ref:
                    hit.ref = ref
                picked.append(hit)

        if picked:
            setattr(c, "table_data", [t.to_dict() for t in picked])
            setattr(c, "annex_refs", ",".join(refs))
            attached += 1
    return attached