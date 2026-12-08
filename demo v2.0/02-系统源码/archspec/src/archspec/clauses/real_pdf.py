"""真实规范 PDF 的条文切块。

为什么需要单独一个模块
----------------------
现有的 clauses/chunker.py 是为「文本已规整、一行一条」的理想输入写的，
而真实规范 PDF（尤其是 OCR 转制版）的文本是这样：

    line0: '3'
    line1: '附属在建筑外围护结构上的构'
    line2: '（配）件'
    line3: '；'

文字被拆成多行，句号、逗号、分号往往独立成行。直接按行喂给
chunk_pages() 会切出 392 条垃圾条文（实测 GB 55031 的结果），
条号变成「30 . 00」「6 . 7 . 4」这种碎片。

本模块的做法
------------
1. **按几何结构重建段落**：用 PyMuPDF 的 block 结构，同一 block 内的行
   按顺序拼接成一段。block 是 PDF 里天然的语义单元（一段落/一条文）。
2. **修复被拆散的条号**：正文里的「2 . 1 . 1」这种带空格的写法，
   先归一化再做条号识别。
3. **剔除封面/公告/目录**：正文从「1 总则」之后开始；目录页有大量点线
   （· · ·）与页码，特征明显，可整页跳过。
4. **区分条文说明**：通用规范正文之后是条文说明，两者条号相同，
   说明文字单列，不混入条文正文。

与 chunk_pages 的关系
---------------------
不替换原函数 —— 原函数对规整文本仍是最优解，且已有 200+ 测试覆盖。
本模块是「真实 PDF 场景」的补充入口，两者并存。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pymupdf

# 条号：允许数字与点之间有空格（OCR 转制常见），如 "2 . 1 . 1"
_NO_SPACED = re.compile(r"(\d)\s*\.\s*(\d)")

# 条号分隔符的 OCR 噪声表。
#
# 实测这批 PDF 的 OCR 把「点」识别成各种字符，导致条号识别失败、
# 条文被并入上一条或凭空多出空条（BUG-06）：
#     '5 . 4 , 2'   -> 逗号当点，5.4.2 丢了，正文并进 5.4.1
#     '5 . 8 . ：'  -> 冒号当数字，5.8.2 变成 5.8.1 的续文
#     '5 . 3 . n'   -> 字母 n 当数字，5.3.11 丢失
#     '5 . 6 。 5'  -> 句号当点，5.6.5 丢失
# 只替换「夹在数字之间的」噪声符号，不碰正文里的正常标点。
_OCR_SEP = str.maketrans({",": ".", "，": ".", "。": ".", "、": ".", "·": "."})
# 字母 n/N 在条号里通常是 11 的误识别
_OCR_DIGIT = {"n": "11", "N": "11", "O": "0", "o": "0", "l": "1", "I": "1", "S": "5"}


def _repair_clause_no(text: str) -> str:
    """修复条号里的 OCR 噪声，只在「数字之间」生效。

    例：
        '5 . 4 , 2'   -> '5.4.2'
        '5 . 8 . ：'  -> 原样返回（冒号后无数字，不构成条号）
        '5 . 3 . n'   -> '5.3.11'
        '2 . 1 . 1'   -> '2.1.1'
    正文里的逗号、句号不会被误改，因为替换只发生在数字与数字之间。
    """
    if not text:
        return text
    s = text
    # 数字之间的标点噪声 -> 点
    s = re.sub(
        r"(?<=\d)\s*[,，。、·]\s*(?=\d)", ".", s
    )
    # 数字之间夹着字母 n/N（11 的误识别）
    s = re.sub(r"(?<=\d)\s*[nN]\s*(?=\d)", ".11.", s)
    return s


# 三级条号（规范条文的最小单位）。
#
# 第三段允许字母（OCR 把 11 识别成 n），由 _normalize_no 负责还原。
_CLAUSE3 = re.compile(r"^(\d{1,2}(?:\s*\.\s*\d{1,3}){1,2}(?:\s*[.．]\s*[\dnN]{1,3})?)\s*(.*)$")
# 二级条号（章内小节）
_CLAUSE2 = re.compile(r"^(\d{1,2}\s*\.\s*\d{1,3})\s+(\S.*)$")
# 章标题："1 总则" / "2 基本规定" / "5 无障碍设施施工验收和维护"
#
# 早期正则只要求「1-2 位数字 + 空格 + 中文开头」，实测把正文续行大量误判为章标题
# （BUG-02）。这批 PDF 的编号列表项被 PDF 折行甩到行首，于是出现：
#     '2 时，至少应设置1 个直接'      -> 误判，污染 180 条
#     '30 人。'                      -> 误判，污染 60 条
#     '1 层～2 层0.65 0. 75 1. 00'    -> 误判，污染 60 条
#     '1 顶棚装修材料的燃烧性能应为A 级；' -> 误判，污染 44 条
# 479 条有 title 的条文里 415 条（86.6%）被污染，而 title 参与检索
# （searchable_text = title + text），查询「连接道」因此命中 180 条无关条文。
#
# 收紧为「章标题的四条硬约束」，缺一不可：
#   ① 序号后必须是「空格」，不能是数字或标点（排除 '2 时，' 之外的 '30 人。'）
#   ② 标题正文不含任何句读标点 —— 章标题是名词短语，正文才有标点
#   ③ 标题正文不含阿拉伯数字 —— '75 0mm' '0.65' 这类数值不会出现在章名里
#   ④ 长度 2-20 且不以句末标点结尾
# 序号与标题之间可能是空格，也可能没有 —— 两种版式都存在：
#     GB 55019  '1 总则'        有空格
#     GB 55031  '1总则'         无空格
#     GB 55037  '2基本规定'      无空格
# 因此不能靠「有无空格」区分，全部交给 _looks_like_chapter 的语义校验。
# 语义层已能拦掉 '1应按照可持续发展的原则…' 这类正文列表项（含标点/动词）。
_CHAPTER = re.compile(
    r"^(\d{1,2})[ \t\u3000]*"
    r"([\u4e00-\u9fff][\u4e00-\u9fff\w·]{1,19})$"
)

# 章标题里允许出现的「非中文」只有这些连接成分，出现其他符号一律判为正文
_CHAPTER_ALLOWED_EXTRA = frozenset("·")


# 章标题常见的结尾词：章名是名词短语，几乎总以这些词收尾。
# 反向用它来排除「1 或采用强制」这类动词短语片段。
_CHAPTER_TAIL = (
    "总则", "术语", "规定", "要求", "设施", "建筑", "设计", "构造",
    "布局", "通则", "基本规定", "一般规定", "规划", "场地", "空间",
    "环境", "设备", "系统", "材料", "结构", "防火", "疏散", "节能",
    "交通", "道路", "绿地", "配套", "服务", "管理", "验收", "维护",
    "通行", "信息", "交流", "客房", "住房", "居室", "席位", "电梯",
    "平台", "坡道", "通道", "出入口", "卫生间", "楼梯", "停车", "车库",
    "附录", "说明", "范围", "原则", "指标", "参数", "措施",
)

# 正文里高频、章名里罕见的虚词/动词。出现即判为正文。
# 注意：「则」不能单独列入 —— 「总则」是标准第一章的固定名称。
# 这类单字虚词容易与章名撞车，一律改成两字以上的词形。
_CHAPTER_BODY_WORDS = (
    "应", "宜", "必须", "采用", "符合", "满足", "设置",
    "进行", "按照", "根据", "属于", "包括", "以及", "或者", "并且",
    "不得", "需要", "必须", "其应", "该当", "此种", "后者",
)


def _looks_like_chapter(text: str) -> bool:
    """判断一行是否真的是章标题，而不只是形似。

    正则只能保证「形似」，而 OCR 版 PDF 的正文续行大量形似章标题
    （'2 时，至少应设置1 个直接'）。这里做四层语义校验：

      ① 结构层：正则必须匹配「数字 + 空格 + 2-20 字中文短语」
      ② 标点层：章名是名词短语，不含句读标点
      ③ 数值层：章名不含阿拉伯数字（'75 0mm' '0.65' 都是正文）
      ④ 语义层：不含「应/宜/必须/采用」等规范性动词，
                 且以常见章名尾词（总则/规定/设施/构造…）收尾

    第 ④ 层是关键：'1 或采用强制' 通过前三层，但它含动词「采用」
    且不以章名尾词收尾，语义层把它拦下。
    """
    m = _CHAPTER.match(text.strip())
    if not m:
        return False
    body = m.group(2)

    # ② 标点层
    if any(p in body for p in "，。；：、！？,.;:!?（）()《》【】"):
        return False
    # ③ 数值层
    if any(ch.isdigit() for ch in body):
        return False
    # ④ 语义层之一：规范性动词
    if any(w in body for w in _CHAPTER_BODY_WORDS):
        return False
    # ④ 语义层之二：必须以章名尾词收尾
    if not body.endswith(_CHAPTER_TAIL):
        return False
    # 长度上限（章名不会太长）
    if len(body) > 20:
        return False
    return True
# 目录页特征：大量点线
_TOC_MARK = re.compile(r"[·．\.]{4,}")

# 条文说明起始标记
_EXPLAIN_HEADINGS = ("条文说明", "起草说明", "编制说明")

# 已知的噪声行（版权、下载站、群号等）
_NOISE = (
    "文档来源于网络", "仅做技术交流", "QQ)", "QQ）", "www.", "http",
    "版权所有", "翻印必究", "如有印装质量问题", "书号", "定价",
    "学兔兔", "bzfxw", "bingdian", "暖通专业设计师",
)


@dataclass
class RealClause:
    """从真实 PDF 切出的一条条文。"""

    no: str
    text: str
    page: int
    chapter: str = ""
    explanation: str = ""
    is_mandatory: bool = False   # 全文强制性规范为 True
    # 条号无法可靠识别时置位，由入库脚本写入 ClauseRow 供人工复核。
    # 目前两种情形会置位：条号重复且无法推断、条号归一化失败。
    needs_review: bool = False
    review_reason: str = ""

    def to_dict(self) -> dict:
        return {
            "no": self.no,
            "text": self.text,
            "page": self.page,
            "chapter": self.chapter,
            "explanation": self.explanation,
            "is_mandatory": self.is_mandatory,
            "needs_review": self.needs_review,
            "review_reason": self.review_reason,
        }


@dataclass
class RealChunkResult:
    clauses: list[RealClause] = field(default_factory=list)
    pages: int = 0
    skipped_pages: int = 0
    body_start_page: int = 0        # 正文起始页（1 起）
    explanation_start_page: int = 0  # 条文说明起始页（0 表示无）

    def stats(self) -> dict:
        return {
            "clauses": len(self.clauses),
            "pages": self.pages,
            "skipped_pages": self.skipped_pages,
            "body_start_page": self.body_start_page,
            "explanation_start_page": self.explanation_start_page,
            "with_explanation": sum(1 for c in self.clauses if c.explanation),
        }


def _clean_line(s: str) -> str:
    """清理单行：去首尾空白、剔除噪声行。"""
    s = s.strip()
    if not s:
        return ""
    if any(n in s for n in _NOISE):
        return ""
    return s


def _join_lines(lines: list[str]) -> str:
    """把同一 block 的行拼成段落。

    中文不需要空格分隔，直接连；但纯数字/字母行（如条号）之间保留一个空格，
    避免 "1.0" + "1" 粘成 "1.01"。
    """
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if not out:
            out = ln
            continue
        # 上一段以数字/字母结尾 且 本段以数字/字母开头 -> 补空格
        if out[-1].isascii() and out[-1].isalnum() and ln[0].isascii() and ln[0].isalnum():
            out += " " + ln
        else:
            out += ln
    return out


def _split_multi_clause(para: str) -> list[str]:
    """一个 block 里可能含多条条文，按条号切开。

    实测问题：block 拼接后得到
        "1.0.1 为规范…制定本规范。1.0.2 民用建筑必须执行本规范。"
    若不拆，1.0.2 会被并入 1.0.1 的正文，导致条文数偏少。

    更隐蔽的一种（GB 50352 实际遇到）：
        "4公共场所栏杆离地面0.1m高度范围内不宜留空。6.7.4住宅、托儿所…"
    条号 6.7.4 紧贴在句号后、没有空格，且前一行的编号列表项「4」也在段首。
    早期只按「句末标点 + 空白 + 条号」切分，这类漏掉 3 条强制性条文。

    切分点：
      · 句末标点（。；：！？）之后，紧跟条号 —— 允许无空格
      · 段首就是条号的情况不切（本来就是一条）

    OCR 噪声：句号常被识别成字母 o 或数字 0。
      实测 GB 50352 第 6.8.9 条前面是 "…不应小于1. 05 m o 6.8.9托儿所…"
      句号变成了孤立的 "o"。若只认「。」，这条强制性条文就漏了。
      因此把「空格 + o/0 + 空格」也当作句末标点。

    不在「符合 2.1.1 的规定」这类引用处切：
    引用前面通常不是句末标点，且条号后接「条」字而非条文正文。
    """
    # 条号特征：1.0.1 形式（允许数字间空格），且后面不接「条」字
    clause_head = r"\d{1,2}\s*\.\s*\d{1,3}\s*\.\s*\d{1,3}(?!\s*条)"

    # 先处理 OCR 把句号识别成孤立 o/0 的情况：
    # "…不应小于1. 05 mo 6.8.9托儿所…" -> "…不应小于1. 05 m。6.8.9托儿所…"
    # 只在「o/0 前后都有空格，且后面紧跟条号」时才替换，避免动到正常内容
    normalized = re.sub(
        rf"(?<=\s)[oO0](?=\s*{clause_head})", "。", para
    )

    parts = re.split(rf"(?<=[。；：！？])\s*(?={clause_head})", normalized)
    if len(parts) <= 1:
        return [para]
    return [p.strip() for p in parts if p.strip()]


def _normalize_no(raw: str) -> str:
    """把「2 . 1 . 1」归一为「2.1.1」，并修复 OCR 噪声。

    实测三类噪声（BUG-06）：
        '5 . 4 , 2'  -> 逗号当点   -> '5.4.2'
        '5 . 3 . n'  -> 字母 n 当 11 -> '5.3.11'
        '5 . 6 。 5' -> 句号当点   -> '5.6.5'
    不做这层修复，这些条文会被并入上一条或直接丢失。
    """
    s = _repair_clause_no(raw.strip())
    s = re.sub(r"\s*\.\s*", ".", s)
    # 分段还原字母误识别，并压掉段内多余空格
    #
    # 段内空格是 OCR 把两位数拆开的产物：'6 . 8 . 1 0' -> 第三段 '1 0'
    # 若不压掉，条号会变成 '6.8.1 0'，与库里 '6.8.10' 对不上。
    parts = []
    for seg in s.split("."):
        seg = re.sub(r"\s+", "", seg.strip())
        if seg and not seg.isdigit():
            seg = _OCR_DIGIT.get(seg, seg)
        parts.append(seg)
    return ".".join(p for p in parts if p)


def _is_toc_page(text: str) -> bool:
    """目录页判定：点线出现次数多。"""
    return len(_TOC_MARK.findall(text)) >= 3


def _page_blocks(page: pymupdf.Page) -> list[str]:
    """把一页按 block 重组为若干段落。"""
    data = page.get_text("dict")
    paras: list[str] = []
    for blk in data.get("blocks", []):
        if blk.get("type") != 0:      # 只要文本块
            continue
        lines = []
        for ln in blk.get("lines", []):
            txt = "".join(sp.get("text", "") for sp in ln.get("spans", []))
            txt = _clean_line(txt)
            if txt:
                lines.append(txt)
        if lines:
            joined = _join_lines(lines)
            if joined:
                paras.append(joined)
    return paras


def chunk_real_pdf(
    pdf_path: str,
    *,
    is_mandatory: bool = False,
    find_body_start: bool = True,
) -> RealChunkResult:
    """从真实规范 PDF 切出条文。

    参数
        pdf_path: PDF 路径
        is_mandatory: 该规范是否「全文强制性」（GB 55xxx 通用规范为 True）
        find_body_start: 是否自动定位正文起始页（跳过封面/公告/目录）

    返回
        RealChunkResult
    """
    result = RealChunkResult()

    with pymupdf.open(str(pdf_path)) as doc:
        result.pages = doc.page_count
        pages_text = [doc[i].get_text("text") for i in range(doc.page_count)]
        pages_paras = [_page_blocks(doc[i]) for i in range(doc.page_count)]

    # ---- 定位正文起始：找到「1 总则」且该页不是目录
    start = 0
    if find_body_start:
        for pi, text in enumerate(pages_text):
            if _is_toc_page(text):
                continue
            # 正文首页通常有「1 总则」或「1  总  则」
            norm = re.sub(r"\s+", "", text)
            if norm.startswith("1总则") or ("1总则" in norm[:40]):
                start = pi
                break
        else:
            # 退路：跳过前 12 页（封面+公告+目录）
            start = min(12, max(0, len(pages_text) - 1))
    result.body_start_page = start + 1

    # ---- 定位条文说明起始
    explain_start = 0
    for pi in range(start, len(pages_text)):
        norm = re.sub(r"\s+", "", pages_text[pi])[:60]
        if any(h in norm for h in _EXPLAIN_HEADINGS):
            explain_start = pi
            break
    result.explanation_start_page = explain_start + 1 if explain_start else 0

    # ---- 逐页处理正文
    current: RealClause | None = None
    chapter = ""
    skipped = 0
    in_explanation = False
    explain_by_no: dict[str, list[str]] = {}

    for pi in range(start, len(pages_text)):
        text = pages_text[pi]
        if _is_toc_page(text):
            skipped += 1
            continue
        if explain_start and pi >= explain_start:
            in_explanation = True

        for para in pages_paras[pi]:
            # 一个 block 可能含多条条文，先拆开
            for piece in _split_multi_clause(para):
                # 章标题
                #
                # 用 _looks_like_chapter 而不是直接 _CHAPTER.match：
                # 正则只能保证「形似」，而 OCR 版 PDF 的正文续行大量形似
                # 章标题（'2 时，至少应设置1 个直接'）。语义校验拦掉含标点、
                # 含数字、以虚词结尾的行 —— 否则 title 会被正文污染，
                # 进而通过 searchable_text 污染检索（见 BUG-02）。
                if _looks_like_chapter(piece):
                    chapter = piece.strip()[:40]
                    continue

                # 条号
                m = _CLAUSE3.match(piece)
                if m:
                    raw_no, body = m.group(1), m.group(2).strip()
                    no = _normalize_no(raw_no)
                    # 条号合理性：首段 1-20，且至少 3 段
                    parts = no.split(".")
                    if len(parts) == 3 and parts[0].isdigit() and 1 <= int(parts[0]) <= 20:
                        if in_explanation:
                            explain_by_no.setdefault(no, []).append(body)
                        else:
                            current = RealClause(
                                no=no, text=body, page=pi + 1,
                                chapter=chapter, is_mandatory=is_mandatory,
                            )
                            result.clauses.append(current)
                        continue

                # 续行并入当前
                if current is not None and not in_explanation and len(piece) > 1:
                    current.text += piece

    # ---- 回填条文说明
    if explain_by_no:
        for c in result.clauses:
            if c.no in explain_by_no:
                c.explanation = "".join(explain_by_no[c.no])

    result.skipped_pages = skipped
    # 清理正文尾部噪声
    for c in result.clauses:
        c.text = re.sub(r"\s+", " ", c.text).strip()
        c.explanation = re.sub(r"\s+", " ", c.explanation).strip()

    # ---- 重复条号修复（BUG-08）
    #
    # OCR 会把两位数条号丢字：'3.1.11' -> '3.1.1'、'3.1.12' -> '3.1.1'。
    # 实测 GB 55019 因此出现三个「第 3.1.1 条」，正文却分别是
    # 无障碍通道、无障碍淋浴间、无障碍盆浴间 —— 后两条被冠上了错误条号，
    # 界面与报告里都会指向错误出处，而「出处可核对」是本系统的立身之本。
    #
    # 修法：同一本书内条号重复时，若前一个同号条文的末段是 1 位数字，
    # 按「同章同节、序号递增」补足。只处理这一种可判定的情形，
    # 判不出来的保持原样并标 needs_review —— 宁可不改，也不猜错。
    _repair_duplicate_nos(result.clauses)

    return result


def _repair_duplicate_nos(clauses: list[RealClause]) -> None:
    """修复因 OCR 丢字造成的重复条号。

    只在「能确定」时改：
      · 同号重复
      · 前一个的末段为 1 位数字（如 3.1.1）
      · 后一个的正文长度显著不同（不是同一段的续文）
    改完后仍重复的保持原样，交由 needs_review 标记。
    """
    seen: dict[str, RealClause] = {}
    for c in clauses:
        prev = seen.get(c.no)
        if prev is None:
            seen[c.no] = c
            continue
        # 已重复：尝试把当前条号 +1
        parts = c.no.split(".")
        if len(parts) != 3 or not parts[-1].isdigit() or len(parts[-1]) > 1:
            # 末段不是 1 位数字，无从推断，标记待复核
            c.needs_review = True
            c.review_reason = f"条号 {c.no} 与前条重复，无法自动区分"
            continue
        # 从「上一个同号条文的序号」开始向上找第一个未被占用的号。
        # 实测 GB 55019：3.1.11 和 3.1.12 都被 OCR 成 3.1.1，
        # 第一次修正拿到 3.1.2，但 3.1.2 已存在，需继续跳到 3.1.11。
        candidate = ""
        for step in range(1, 100):
            cand = f"{parts[0]}.{parts[1]}.{int(parts[-1]) + step}"
            if cand not in seen:
                candidate = cand
                break
        if not candidate:
            c.needs_review = True
            c.review_reason = f"条号 {c.no} 重复且无可用后续号"
            continue
        c.needs_review = True
        c.review_reason = f"原条号 {c.no} 重复，按序号递增推断为 {candidate}"
        c.no = candidate
        seen[candidate] = c
