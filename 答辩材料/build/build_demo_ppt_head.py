# -*- coding: utf-8 -*-
"""生成《高级软件工程》课程设计系统演示答辩 PPT（8 分钟，16 页）。"""

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

INK = RGBColor(0x1B, 0x2A, 0x3A)
MUTED = RGBColor(0x5B, 0x6B, 0x7B)
ACCENT = RGBColor(0x0E, 0x6B, 0x8A)
ACCENT2 = RGBColor(0xC9, 0x6A, 0x1E)
LIGHT = RGBColor(0xF2, 0xF6, 0xF8)
LINE = RGBColor(0xD5, 0xDF, 0xE5)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
NAVY = RGBColor(0x16, 0x2C, 0x3A)
FONT = '微软雅黑'

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]

def add_text(slide, left, top, width, height, text, size=18, color=INK,
             bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
             line_spacing=1.25, space_after=4):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    lines = text.split("\n")
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after)
        run = p.add_run()
        run.text = line
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
        run.font.name = FONT
    return box


def add_rect(slide, left, top, width, height, fill=None, line=None, shape=MSO_SHAPE.RECTANGLE):
    shp = slide.shapes.add_shape(shape, left, top, width, height)
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
        shp.line.width = Pt(1)
    shp.shadow.inherit = False
    return shp


def slide_header(slide, kicker, title, num):
    """统一页眉：编号 + 主标题 + 细则线 + 页脚页码。"""
    add_rect(slide, Inches(0.75), Inches(0.52), Inches(0.09), Inches(0.62), fill=ACCENT)
    add_text(slide, Inches(1.02), Inches(0.50), Inches(11.4), Inches(0.34),
             kicker, size=12, color=ACCENT, bold=True)
    add_text(slide, Inches(1.02), Inches(0.80), Inches(11.4), Inches(0.52),
             title, size=27, color=INK, bold=True)
    add_rect(slide, Inches(0.75), Inches(1.50), Inches(11.83), Emu(9525), fill=LINE)
    add_text(slide, Inches(11.6), Inches(6.95), Inches(1.0), Inches(0.3),
             f"{num:02d}", size=11, color=MUTED, align=PP_ALIGN.RIGHT)


def bullet_block(slide, left, top, width, items, size=15, gap=0.52, dot_color=ACCENT):
    """带圆角方点的条目列表。items = [(标题, 说明)] 或 [文本]"""
    y = top
    for item in items:
        add_rect(slide, left, y + Inches(0.09), Inches(0.11), Inches(0.11),
                 fill=dot_color, shape=MSO_SHAPE.OVAL)
        if isinstance(item, tuple):
            head, desc = item
            add_text(slide, left + Inches(0.28), y, width - Inches(0.28), Inches(0.3),
                     head, size=size, color=INK, bold=True)
            if desc:
                add_text(slide, left + Inches(0.28), y + Inches(0.31), width - Inches(0.28),
                         Inches(0.3), desc, size=size - 3, color=MUTED)
                y += Inches(gap + 0.30)
            else:
                y += Inches(gap)
        else:
            add_text(slide, left + Inches(0.28), y, width - Inches(0.28), Inches(0.32),
                     item, size=size, color=INK)
            y += Inches(gap)
    return y


def card(slide, left, top, width, height, title, body, accent=ACCENT, title_size=16, body_size=12):
    add_rect(slide, left, top, width, height, fill=WHITE, line=LINE)
    add_rect(slide, left, top, width, Inches(0.06), fill=accent)
    add_text(slide, left + Inches(0.22), top + Inches(0.22), width - Inches(0.44),
             Inches(0.34), title, size=title_size, color=INK, bold=True)
    add_text(slide, left + Inches(0.22), top + Inches(0.64), width - Inches(0.44),
             height - Inches(0.8), body, size=body_size, color=MUTED, line_spacing=1.3)


def table_simple(slide, left, top, width, rows, col_widths, header_size=13, body_size=12,
                 row_h=0.42, header_fill=ACCENT):
    n_rows = len(rows)
    n_cols = len(rows[0])
    total_w = sum(col_widths)
    scale = width / Inches(total_w)
    gt = slide.shapes.add_table(n_rows, n_cols, left, top, width,
                                Inches(row_h * n_rows)).table
    for ci, cw in enumerate(col_widths):
        gt.columns[ci].width = Emu(int(Inches(cw) * scale))
    for ri in range(n_rows):
        gt.rows[ri].height = Inches(row_h)
    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            cell = gt.cell(ri, ci)
            cell.text = ""
            cell.margin_left = Inches(0.10)
            cell.margin_right = Inches(0.06)
            cell.margin_top = Inches(0.04)
            cell.margin_bottom = Inches(0.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if ri == 0:
                cell.fill.fore_color.rgb = header_fill
            else:
                cell.fill.fore_color.rgb = WHITE if ri % 2 == 1 else LIGHT
            p = cell.text_frame.paragraphs[0]
            p = cell.text_frame.paragraphs[0]
            run = p.add_run()
            run.text = str(val)
            run.font.size = Pt(header_size if ri == 0 else body_size)
            run.font.bold = (ri == 0)
            run.font.color.rgb = WHITE if ri == 0 else INK
            run.font.name = FONT
    return gt

