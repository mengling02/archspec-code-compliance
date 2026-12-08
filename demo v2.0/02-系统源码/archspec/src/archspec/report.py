"""核查清单的报告导出：Word 与 PDF。

为什么要做这一层
----------------
清单原来只能导出 Markdown 文本。Markdown 在工程师之间是成果，
在设计院的工作流里不是 —— 交付物是报告。一份给审查人、给甲方、
存档用的东西，必须是能直接打开、带项目信息与出处的文档。

因此这里不做「把 Markdown 换个后缀」，而是按报告的读法重排：
项目信息头 → 判定汇总 → 逐条（问题 / 判定状态 / 依据条号 / 页码 /
出处规范 / 条文内容）。每条都保留可回溯的出处，
这是本系统对「结论可核对」承诺在交付环节的延续。

依赖选择
--------
Word 用 python-docx（唯一可靠的 .docx 写法）。
PDF 用项目已有的 PyMuPDF，不引入新依赖；中文走 MuPDF 内置的
「china-s」字体，实测可直接渲染且文本层可提取，
不依赖使用者机器上装了什么字体文件 —— 换机演示不会突然变豆腐块。
"""

from __future__ import annotations

import io
from datetime import datetime

VERDICT_LABEL = {
    "answered": "可给出结论",
    "partial": "待补条件",
    "gap": "证据缺口",
}

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MIME = "application/pdf"

# 项目信息头的展示字段：(键, 显示名, 单位后缀)
PROJECT_FIELDS = (
    ("name", "项目名称", ""),
    ("code", "项目编号", ""),
    ("city", "所在城市", ""),
    ("building_type", "建筑类型", ""),
    ("design_stage", "设计阶段", ""),
    ("height_m", "建筑高度", " m"),
    ("floors", "地上层数", " 层"),
    ("fire_rating", "耐火等级", ""),
    ("sprinkler", "自动灭火系统", ""),
)


def _fmt_height(value) -> str:
    if value in (None, ""):
        return ""
    try:
        text = f"{float(value):g}"
    except (TypeError, ValueError):
        return str(value)
    return text


def report_lines(report: dict) -> list[tuple[str, str]]:
    """把项目信息摊平成 (标签, 值)，未填的字段不进报告。

    空字段在这里就滤掉，两种导出才不会各写一遍过滤逻辑。
    """
    project = report.get("project") or {}
    rows: list[tuple[str, str]] = []
    for key, label, unit in PROJECT_FIELDS:
        value = project.get(key)
        if key == "height_m":
            value = _fmt_height(value)
        text = "" if value in (None, "") else f"{value}{unit}"
        if text:
            rows.append((label, text))
    return rows


def summary_line(report: dict) -> str:
    s = report.get("summary") or {}
    return (
        f"共 {s.get('total', 0)} 项："
        f"可给出结论 {s.get('answered', 0)} 项、"
        f"待补条件 {s.get('partial', 0)} 项、"
        f"证据缺口 {s.get('gap', 0)} 项"
    )


def source_of(item: dict) -> str:
    """出处：规范编号 + 名称。缺编号时退回名称，两者都缺则留空。"""
    code = (item.get("standard_code") or "").strip()
    name = (item.get("standard_name") or "").strip()
    if code and name:
        return f"{code}《{name}》"
    return code or name


def _basis(item: dict) -> str:
    parts = []
    if item.get("clause_no"):
        parts.append(f"第 {item['clause_no']} 条")
    if item.get("page"):
        parts.append(f"原页 {item['page']}")
    src = source_of(item)
    if src:
        parts.append(src)
    return " · ".join(parts)


# ---------------------------------------------------------------- Word
def to_docx(report: dict) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    def set_font(run, size=10.5, bold=False, eastasia="宋体"):
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.name = "Times New Roman"
        rpr = run._element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = rpr.makeelement(qn("w:rFonts"), {})
            rpr.append(rfonts)
        rfonts.set(qn("w:ascii"), "Times New Roman")
        rfonts.set(qn("w:hAnsi"), "Times New Roman")
        rfonts.set(qn("w:eastAsia"), eastasia)

    def para(text, size=10.5, bold=False, align=None, eastasia="宋体", after=4):
        p = doc.add_paragraph()
        if align is not None:
            p.alignment = align
        p.paragraph_format.space_after = Pt(after)
        p.paragraph_format.line_spacing = 1.3
        set_font(p.add_run(text), size, bold, eastasia)
        return p

    doc = Document()
    # A4 与页边距：报告要打印，默认 Letter 会切掉中文表格的右边距
    section = doc.sections[0]
    section.page_width = Pt(595)
    section.page_height = Pt(842)
    section.left_margin = section.right_margin = Pt(60)
    section.top_margin = section.bottom_margin = Pt(60)

    para(report.get("title") or "设计合规核查清单", 16, True,
         WD_ALIGN_PARAGRAPH.CENTER, "黑体", after=2)
    project = report.get("project") or {}
    para(f"生成时间：{report.get('generated_at', '')}", 9,
         align=WD_ALIGN_PARAGRAPH.CENTER, after=10)

    # 项目信息头
    para("一、项目基本信息", 12, True, eastasia="黑体", after=4)
    rows = report_lines(report)
    head = doc.add_table(rows=len(rows), cols=2)
    head.style = "Table Grid"
    for i, (label, value) in enumerate(rows):
        cells = head.rows[i].cells
        for cell, text, bold in ((cells[0], label, True), (cells[1], value, False)):
            p = cell.paragraphs[0]
            p.paragraph_format.line_spacing = 1.2
            set_font(p.add_run(text), 10, bold)
    para("", 6, after=2)

    para("二、判定汇总", 12, True, eastasia="黑体", after=4)
    para(summary_line(report), 10.5, after=10)

    para("三、核查清单", 12, True, eastasia="黑体", after=4)
    items = report.get("items") or []
    if not items:
        para("（清单为空）", 10.5, after=6)
    table = doc.add_table(rows=1, cols=5)
    table.style = "Table Grid"
    widths = (Pt(34), Pt(140), Pt(72), Pt(132), Pt(142))
    for i, text in enumerate(("序号", "核查问题", "判定状态", "依据", "条文内容")):
        cell = table.rows[0].cells[i]
        cell.width = widths[i]
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_font(p.add_run(text), 9.5, True, "黑体")
    for item in items:
        cells = table.add_row().cells
        values = (
            str(item.get("index", "")),
            item.get("question") or "",
            VERDICT_LABEL.get(item.get("verdict"), item.get("verdict") or ""),
            _basis(item),
            item.get("snippet") or "",
        )
        for i, text in enumerate(values):
            cells[i].width = widths[i]
            p = cells[i].paragraphs[0]
            p.paragraph_format.line_spacing = 1.15
            if i == 0:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            set_font(p.add_run(text), 9 if i == 4 else 9.5)

    para("", 6, after=6)
    para(
        "说明：本清单由系统按检索到的条文生成。每条结论的依据均可回溯到"
        "指定规范的原页页码；标注「待补条件」的条目表示已检索到条文但判定"
        "所需条件不全，标注「证据缺口」的条目表示未检索到可支撑结论的条文，"
        "两者都不构成合规结论。",
        9, after=0,
    )

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- PDF
# 排版方案的三次踩坑，别再走回头路：
# 1. 逐字估算宽度 + insert_text：中文正常，但 ASCII 被拉成「2 0 2 6 - 1 1 - 1 8」
#    —— 内置中文字体把半角字符按全角宽度排了。
# 2. insert_htmlbox 交给 MuPDF 排版：间距正确，但每次调用都内嵌一整套
#    Droid Sans Fallback（3.5MB），实测 8 页导出 205MB；且内容放不下时
#    静默截断（实测只放了 57%，其余直接消失）。
# 3. TextWriter + font.text_length 精确折行 + subset_fonts：间距正确、
#    不截断，字体子集化后同一份内容从 3.5MB 降到十几 KB。采用此方案。
_pdf_font_cache: dict = {}


def _pdf_font():
    import pymupdf

    if "font" not in _pdf_font_cache:
        _pdf_font_cache["font"] = pymupdf.Font("china-s")
    return _pdf_font_cache["font"]


def _wrap_text(font, text: str, width: float, size: float) -> list[str]:
    """按真实字形宽度折行。中文没有空格可断，逐字累加。"""
    if not text:
        return [""]
    lines: list[str] = []
    current = ""
    for ch in text:
        if ch == "\n":
            lines.append(current)
            current = ""
            continue
        trial = current + ch
        if current and font.text_length(trial, size) > width:
            lines.append(current)
            current = ch
        else:
            current = trial
    if current:
        lines.append(current)
    return lines or [""]


def to_pdf(report: dict) -> bytes:
    """核查清单的 PDF 报告。"""
    import pymupdf

    font = _pdf_font()
    LEFT, RIGHT, TOP, BOTTOM = 56, 539, 60, 790
    TEXT_W = RIGHT - LEFT

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    writer = pymupdf.TextWriter(page.rect)
    y = TOP

    def new_page() -> None:
        nonlocal page, writer, y
        writer.write_text(page)
        page = doc.new_page(width=595, height=842)
        writer = pymupdf.TextWriter(page.rect)
        y = TOP

    def line_height(size: float) -> float:
        return size * 1.55

    def flow(text: str, size: float = 10.5, indent: float = 0,
             gap_before: float = 0, gap_after: float = 3) -> None:
        nonlocal y
        if gap_before:
            y += gap_before
        for seg in _wrap_text(font, text, TEXT_W - indent, size):
            if y + line_height(size) > BOTTOM:
                new_page()
            writer.append(pymupdf.Point(LEFT + indent, y + size), seg,
                          font=font, fontsize=size)
            y += line_height(size)
        y += gap_after

    flow(report.get("title") or "设计合规核查清单", 16,
         gap_after=2)
    flow(f"生成时间：{report.get('generated_at', '')}", 9, gap_after=14)

    flow("一、项目基本信息", 12.5, gap_after=5)
    for label, value in report_lines(report):
        flow(f"{label}：{value}", 10.5, gap_after=1)
    y += 10

    flow("二、判定汇总", 12.5, gap_after=5)
    flow(summary_line(report), 10.5, gap_after=12)

    flow("三、核查清单", 12.5, gap_after=6)
    items = report.get("items") or []
    if not items:
        flow("（清单为空）", 10.5, gap_after=6)
    for item in items:
        # 一条至少留 5 行高度，避免标题落在页底、正文跑到下一页
        if y + line_height(10.5) * 5 > BOTTOM:
            new_page()
        verdict = VERDICT_LABEL.get(item.get("verdict"), item.get("verdict") or "")
        flow(f"{item.get('index', '')}. {item.get('question') or ''}",
             11, gap_before=4, gap_after=2)
        flow(f"判定状态：{verdict}", 10, indent=14, gap_after=1)
        basis = _basis(item)
        if basis:
            flow(f"依据：{basis}", 10, indent=14, gap_after=1)
        if item.get("snippet"):
            flow(f"条文内容：{item['snippet']}", 10, indent=14, gap_after=1)
        if item.get("note"):
            flow(f"备注：{item['note']}", 9.5, indent=14, gap_after=1)

    flow("说明：本清单由系统按检索到的条文生成。每条结论的依据均可回溯到指定规范的"
         "原页页码；标注「待补条件」的条目表示已检索到条文但判定所需条件不全，"
         "标注「证据缺口」的条目表示未检索到可支撑结论的条文，两者都不构成合规结论。",
         8.5, gap_before=14, gap_after=0)

    writer.write_text(page)
    doc.subset_fonts()          # 只保留用到的字形，否则整份 3.5MB 字体被塞进去
    buf = io.BytesIO()
    doc.save(buf, garbage=4, deflate=True)
    return buf.getvalue()
