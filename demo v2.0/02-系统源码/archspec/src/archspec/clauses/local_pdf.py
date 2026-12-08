"""地方规划管理文件的条文切块。

为什么单独一个模块
------------------
现有 real_pdf.py 只认「1.0.1」这种标准编号格式，而地方规划管理文件
普遍用「第九条」这种中文序数：

    第九条 日照分析参数按照附表4的规定执行。
    第十条 建筑在满足日照要求的基础上，最小间距按以下规定执行：

直接喂给 real_pdf 会切出 0 条。

「按附表 X 执行」怎么处理
-------------------------
这类条文占本文件 20 条中的 12 条，正文只说「按附表 4 执行」，
真正的数值在附表里（表格）。

系统不解析表格，因此这类条文标记为 needs_table=True，并在界面上：
  · 明确打「需人工查表」标签
  · 给出附表编号与页码
  · 不假装能回答问题

这比返回一句「按附表 4 执行」有用 —— 用户知道该翻哪一页。
更重要的是不编造：正文说查表，系统就说查表。

附表页码怎么来
--------------
扫描全文找「附表4」所在页（通常附表本身有标题行「附表4 日照技术分析参数表」），
记下该页作为「附表所在页」。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pymupdf

# 中文序数条号：第一条 … 第一百条
_CN_NUM = "零一二三四五六七八九十百"
_ARTICLE = re.compile(rf"^\s*第([{_CN_NUM}]+)条\s*(.*)$")

# 附表 / 附图 / 附录 引用
_ANNEX_REF = re.compile(r"(?:附表|附图|附录)\s*([0-9]+|[（(][^）)]+[）)])")

# 附表标题行（用于定位页码）：如「附表4 日照技术分析参数表」
_ANNEX_TITLE = re.compile(r"^\s*(附表|附图)\s*([0-9]+)\s*(.*)$")

# 已知的说明性噪声
_NOISE = ("文档来源于网络", "仅做技术交流", "QQ)", "QQ）", "www.")


def cn_to_int(s: str) -> int:
    """中文序数转整数（支持到百）。「二十三」-> 23。"""
    if not s:
        return 0
    digits = {c: i for i, c in enumerate("零一二三四五六七八九")}
    if s == "十":
        return 10
    if "百" in s:
        head, _, tail = s.partition("百")
        n = (digits.get(head, 1) if head else 1) * 100
        if tail:
            n += cn_to_int(tail)
        return n
    if "十" in s:
        head, _, tail = s.partition("十")
        tens = digits.get(head, 1) if head else 1
        ones = digits.get(tail, 0) if tail else 0
        return tens * 10 + ones
    # 全是单字
    n = 0
    for c in s:
        n = n * 10 + digits.get(c, 0)
    return n


@dataclass
class LocalClause:
    """地方文件的一条条文。"""

    no: str                    # 规范化为「第9条」
    text: str
    page: int
    annex_refs: list[str] = field(default_factory=list)   # 引用到的附表编号
    needs_table: bool = False  # 正文只说「按附表执行」，需人工查表
    chapter: str = ""


@dataclass
class LocalChunkResult:
    clauses: list[LocalClause] = field(default_factory=list)
    annex_pages: dict[str, int] = field(default_factory=dict)  # 附表号 -> 页码
    pages: int = 0
    title: str = ""

    def stats(self) -> dict:
        return {
            "clauses": len(self.clauses),
            "needs_table": sum(1 for c in self.clauses if c.needs_table),
            "annex_pages": len(self.annex_pages),
            "pages": self.pages,
        }


def _clean(s: str) -> str:
    s = s.strip()
    if any(n in s for n in _NOISE):
        return ""
    return s


def chunk_local_pdf(pdf_path: str) -> LocalChunkResult:
    """切分地方规划管理文件。

    与 real_pdf.chunk_real_pdf 的区别：
      · 条号是「第X条」而非「1.0.1」
      · 表格引用单独标记，不假装读得到
    """
    result = LocalChunkResult()
    with pymupdf.open(str(pdf_path)) as doc:
        result.pages = doc.page_count
        pages = [doc[i].get_text("text") for i in range(doc.page_count)]

    if pages:
        # 首页首行往往是页码（"1"）或空行，书名通常是第一段像样的中文长行
        for ln in pages[0].splitlines():
            s = ln.strip()
            if len(s) >= 6 and re.search(r"[\u4e00-\u9fff]{4,}", s):
                result.title = s[:60]
                break

    current: LocalClause | None = None
    chapter = ""

    for pi, text in enumerate(pages, start=1):
        for raw in text.splitlines():
            line = _clean(raw)
            if not line:
                continue

            # 附表标题行：记录页码
            m_annex = _ANNEX_TITLE.match(line)
            if m_annex:
                num = m_annex.group(2)
                result.annex_pages.setdefault(num, pi)
                continue

            # 章标题
            m_ch = re.match(r"^第[一二三四五六七八九十]+章\s*(.+)$", line)
            if m_ch:
                chapter = line[:40]
                continue

            # 条号行
            m = _ARTICLE.match(line)
            if m:
                idx = cn_to_int(m.group(1))
                if 1 <= idx <= 200:
                    body = m.group(2).strip()
                    refs = _ANNEX_REF.findall(body)
                    current = LocalClause(
                        no=f"第{idx}条",
                        text=body,
                        page=pi,
                        annex_refs=refs,
                        chapter=chapter,
                    )
                    result.clauses.append(current)
                    continue

            # 续行：并入当前条
            if current is not None and len(line) > 1:
                current.text += line
                for r in _ANNEX_REF.findall(line):
                    if r not in current.annex_refs:
                        current.annex_refs.append(r)

    # 清理 + 标记「需人工查表」
    for c in result.clauses:
        c.text = re.sub(r"\s+", " ", c.text).strip()
        # 判定标准：正文引用了附表/附图，且正文较短（说明只是指引）
        # 例如「日照分析参数按照附表4的规定执行。」共 18 字
        c.needs_table = bool(c.annex_refs) and len(c.text) <= 60

    return result
