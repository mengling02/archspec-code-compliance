# -*- coding: utf-8 -*-
"""生成《高级软件工程》课程设计选题答辩 PPT：建筑规范检索与合规辅助系统。"""

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

# ---------- 主题 ----------
INK = RGBColor(0x1B, 0x2A, 0x3A)        # 主文字
MUTED = RGBColor(0x5B, 0x6B, 0x7B)      # 次文字
ACCENT = RGBColor(0x0E, 0x6B, 0x8A)     # 主色（青蓝）
ACCENT2 = RGBColor(0xC9, 0x6A, 0x1E)    # 强调（砖橙）
LIGHT = RGBColor(0xF2, 0xF6, 0xF8)      # 浅底
LINE = RGBColor(0xD5, 0xDF, 0xE5)       # 分隔线
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT = "微软雅黑"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]
SW = prs.slide_width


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
            run = p.add_run()
            run.text = str(val)
            run.font.size = Pt(header_size if ri == 0 else body_size)
            run.font.bold = (ri == 0)
            run.font.color.rgb = WHITE if ri == 0 else INK
            run.font.name = FONT
    return gt


# ============================================================
# 01 封面
# ============================================================
s = prs.slides.add_slide(BLANK)
add_rect(s, 0, 0, SW, Inches(7.5), fill=RGBColor(0x0B, 0x33, 0x44))
add_rect(s, 0, 0, Inches(0.18), Inches(7.5), fill=ACCENT2)
add_text(s, Inches(1.15), Inches(1.45), Inches(10.8), Inches(0.4),
         "《高级软件工程》课程设计 · 选题讨论", size=15, color=RGBColor(0x8F, 0xC4, 0xD4), bold=True)
add_text(s, Inches(1.15), Inches(2.0), Inches(11.0), Inches(1.9),
         "建筑规范检索与设计合规\n辅助系统的设计与实现", size=42, color=WHITE, bold=True, line_spacing=1.22)
add_rect(s, Inches(1.15), Inches(3.95), Inches(1.5), Inches(0.055), fill=ACCENT2)
add_text(s, Inches(1.15), Inches(4.30), Inches(11.0), Inches(0.9),
         "以「检索—溯源—条件核查」为主线的工程化实现",
         size=17, color=RGBColor(0xB9, 0xD6, 0xE0))
add_text(s, Inches(1.15), Inches(5.35), Inches(11.0), Inches(0.5),
         "Computer Science and Technology  ·  2026 级", size=13, color=RGBColor(0x7F, 0xA8, 0xB8))
add_text(s, Inches(1.15), Inches(6.30), Inches(11.0), Inches(0.5),
         "指导教师：吴云        答辩小组：第 __ 组        汇报人：______        2026 年 11 月",
         size=13, color=RGBColor(0x8F, 0xC4, 0xD4))

# ============================================================
# 02 目录
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "CONTENTS", "汇报提纲", 2)
items = [
    ("01", "题目来源", "为什么做这件事"),
    ("02", "团队分工", "三人职责无交集"),
    ("03", "基本功能", "六组功能覆盖"),
    ("04", "模块框架", "四层架构与依赖"),
    ("05", "算法设计", "四个核心算法点"),
    ("06", "界面设计", "工作台三栏结构"),
    ("07", "文档要求", "四类文档与计划"),
]
x0, y0 = Inches(1.05), Inches(1.85)
for i, (no, t, d) in enumerate(items):
    col = i % 2
    row = i // 2
    x = x0 + Inches(col * 5.85)
    y = y0 + Inches(row * 1.28)
    add_text(s, x, y, Inches(0.85), Inches(0.5), no, size=26, color=ACCENT, bold=True)
    add_text(s, x + Inches(0.88), y + Inches(0.02), Inches(4.4), Inches(0.36),
             t, size=17, color=INK, bold=True)
    add_text(s, x + Inches(0.88), y + Inches(0.38), Inches(4.4), Inches(0.32),
             d, size=12, color=MUTED)

# ============================================================
# 03 题目来源
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "01 / 题目来源", "从「查得到」到「查得准、核得住」", 3)
add_text(s, Inches(0.9), Inches(1.80), Inches(11.5), Inches(0.6),
         "建筑设计中的规范核对，是一个高频、强约束、且极易出错的场景。",
         size=16, color=INK)
cards = [
    ("现状一：规范分散", "国家标准、行业标准、地方标准层层叠加，\n同一事项常有多份文件交叉规定。\n人工翻阅耗时长，且容易漏检。"),
    ("现状二：结论要可追溯", "设计成果需要对每一条结论说出\n「出自哪本规范、第几条、第几页」。\n仅给出文字答案无法通过审查。"),
    ("现状三：答案随条件而变", "办公建筑与居住建筑的疏散要求不同，\n地上与地下、有无灭火系统亦不同。\n通用回答基本不可用。"),
]
for i, (t, b) in enumerate(cards):
    card(s, Inches(0.9) + Inches(i * 3.95), Inches(2.55), Inches(3.65), Inches(2.05),
         t, b, accent=ACCENT if i != 2 else ACCENT2, title_size=15, body_size=12)
add_rect(s, Inches(0.9), Inches(5.05), Inches(11.5), Inches(1.30), fill=LIGHT)
add_text(s, Inches(1.15), Inches(5.22), Inches(11.0), Inches(0.34),
         "本课题要解决的问题", size=14, color=ACCENT, bold=True)
add_text(s, Inches(1.15), Inches(5.60), Inches(11.0), Inches(0.62),
         "构建一个能把「问题 → 条文 → 原页 → 项目条件 → 核查结论」串成闭环的系统，"
         "使每一条输出都可核对、可拒答、可随条件变化。",
         size=14, color=INK, line_spacing=1.25)

# ============================================================
# 04 题目来源：与现有方案的差异
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "01 / 题目来源", "与通用检索 / 通用问答的差异", 4)
rows = [
    ["对比维度", "通用搜索引擎 / 通用大模型问答", "本系统"],
    ["结果形态", "网页摘要或一段文字答案", "条文卡片 + 原页页码 + 出处"],
    ["可信度处理", "无法判断答案是否有依据", "证据不足时明确报「缺口」而非生成"],
    ["条件敏感性", "同一问题给出通用答案", "按建筑类型/耐火等级/灭火情况分流"],
    ["领域约束", "不区分国家/行业/地方规范层级", "题录按层级治理，区分现行与废止"],
    ["检索方式", "单一关键词匹配或单一向量召回", "BM25 + 语义双路召回，RRF 融合再重排"],
]
table_simple(s, Inches(0.85), Inches(1.85), Inches(11.6), rows,
             [2.0, 4.4, 4.4], header_size=13, body_size=12, row_h=0.72)
add_text(s, Inches(0.85), Inches(6.35), Inches(11.6), Inches(0.5),
         "结论：题目不是「做一个搜索框」，而是把「可核对」做成系统的硬约束。",
         size=14, color=ACCENT, bold=True)

# ============================================================
# 05 团队分工
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "02 / 团队分工", "三人按「输入—检索—判定」切分，边界无交集", 5)
members = [
    ("成员 A · 组长", "项目与呈现", ACCENT,
     ["项目条件建模（城市/类型/阶段/高度/层数）",
      "资料上传与专业分类调度",
      "工作台前端与交互",
      "查阅备份导出与合并导入",
      "需求分析文档 · 答辩主讲"]),
    ("成员 B", "检索与评测", ACCENT2,
     ["中文分词与 BM25 实现与调参",
      "向量语义检索与索引",
      "RRF 排名融合与重排",
      "固定题库评测：Recall@K / MRR",
      "设计文档（算法章节）· 实验数据"]),
    ("成员 C", "解析与判定", RGBColor(0x2E, 0x7D, 0x5B),
     ["PDF 解析与扫描件 OCR",
      "条文切块、表格还原、页码溯源",
      "条件域规则与证据要求",
      "答案充分性判定与拒答",
      "测试文档 · 用户说明书"]),
]
for i, (name, scope, colr, pts) in enumerate(members):
    x = Inches(0.85) + Inches(i * 3.95)
    add_rect(s, x, Inches(1.80), Inches(3.62), Inches(4.55), fill=WHITE, line=LINE)
    add_rect(s, x, Inches(1.80), Inches(3.62), Inches(0.90), fill=colr)
    add_text(s, x + Inches(0.22), Inches(1.93), Inches(3.2), Inches(0.32),
             name, size=15, color=WHITE, bold=True)
    add_text(s, x + Inches(0.22), Inches(2.28), Inches(3.2), Inches(0.32),
             scope, size=12, color=WHITE)
    yy = Inches(2.92)
    for p in pts:
        add_rect(s, x + Inches(0.22), yy + Inches(0.08), Inches(0.09), Inches(0.09),
                 fill=colr, shape=MSO_SHAPE.OVAL)
        add_text(s, x + Inches(0.44), yy, Inches(3.0), Inches(0.34),
                 p, size=11, color=INK, line_spacing=1.15)
        yy += Inches(0.62)
add_rect(s, Inches(0.85), Inches(6.52), Inches(11.6), Inches(0.60), fill=LIGHT)
add_text(s, Inches(1.05), Inches(6.64), Inches(11.2), Inches(0.36),
         "分工原则：A 负责「进来什么」，B 负责「怎么找到」，C 负责「找到之后怎么下结论」——"
         "模块之间通过明确接口协作，不交叉修改。",
         size=12, color=INK)

# ============================================================
# 06 基本功能
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "03 / 基本功能", "六组功能，覆盖完整核查链路", 6)
funcs = [
    ("P0  项目与资料", "新建项目（城市/类型/阶段/高度/层数）\n上传 TXT/DOCX/PDF 并按专业分类\n资料主题识别 → 推荐相关规范\n查阅备份导出与合并导入"),
    ("P1  规范库", "题录管理：名称/编号/地域层级\n官方来源发现与链接登记\n正文准备：下载→提取→OCR→切块\n库盘点：已收录/缺正文/待核查"),
    ("P2  检索", "关键词 / 条款号 / 自然语言三入口\n范围限定：选定规范或全部正文\nBM25 + 语义双路 + RRF + 重排\n本机 PDF 内查找"),
    ("P3  阅读与核对", "条文卡片：正文 + 续文 + 表格\n原页阅读器：翻页/缩放/下载原件\n条文对照：最多 4 条并排\n查阅清单加入与导出"),
    ("P4  条件化问答", "问题清单增删与按人归属\n条件域自动切换输入项\n日照间距 / 建筑高度 / 车库 / 防火\n输出核查清单，缺证据即报缺口"),
    ("P5  AI 与评测", "模型可选开关，无 Key 仍可演示\n仅发送必要文字，不传原文件\n步数与字符预算控制\n固定题库检查与质量指标"),
]
for i, (t, b) in enumerate(funcs):
    col = i % 3
    row = i // 3
    x = Inches(0.85) + Inches(col * 4.02)
    y = Inches(1.78) + Inches(row * 2.48)
    card(s, x, y, Inches(3.72), Inches(2.22), t, b,
         accent=ACCENT if row == 0 else ACCENT2, title_size=14, body_size=11)

# ============================================================
# 07 模块框架
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "04 / 模块框架", "四层架构：呈现 / 业务 / 检索 / 数据", 7)
layers = [
    ("呈现层", "项目工作台 · 评测中心 · 题录管理", "3 个页面 · 组件化 JS 模块", ACCENT),
    ("业务层", "条件化问答 · 核查报告 · 审查 · 项目与资料", "贯穿「问 → 答 → 核」", RGBColor(0x2E, 0x7D, 0x5B)),
    ("检索层", "BM25 · 语义检索 · RRF 融合 · 交叉编码器重排", "两阶段排序", ACCENT2),
    ("数据层", "PDF解析 · OCR · 条文切块 · 题录 · 持久化", "SQLite 本地库", RGBColor(0x6A, 0x4C, 0x93)),
]
y = Inches(1.80)
for name, desc, note, colr in layers:
    add_rect(s, Inches(0.85), y, Inches(2.10), Inches(0.92), fill=colr)
    add_text(s, Inches(0.85), y + Inches(0.26), Inches(2.10), Inches(0.42),
             name, size=17, color=WHITE, bold=True, align=PP_ALIGN.CENTER)
    add_rect(s, Inches(3.05), y, Inches(7.30), Inches(0.92), fill=WHITE, line=LINE)
    add_text(s, Inches(3.30), y + Inches(0.16), Inches(6.9), Inches(0.32),
             desc, size=14, color=INK, bold=True)
    add_text(s, Inches(3.30), y + Inches(0.52), Inches(6.9), Inches(0.30),
             note, size=11, color=MUTED)
    add_rect(s, Inches(10.55), y, Inches(1.90), Inches(0.92), fill=LIGHT)
    add_text(s, Inches(10.55), y + Inches(0.30), Inches(1.90), Inches(0.34),
             ["3 个页面", "8 个模块", "4 个算法", "6 张核心表"][layers.index((name, desc, note, colr))],
             size=13, color=colr, bold=True, align=PP_ALIGN.CENTER)
    y += Inches(1.02)
    if name != "数据层":
        add_text(s, Inches(1.60), y - Inches(0.14), Inches(0.5), Inches(0.24),
                 "▼", size=11, color=MUTED, align=PP_ALIGN.CENTER)
add_text(s, Inches(0.85), Inches(6.30), Inches(11.6), Inches(0.55),
         "依赖方向自上而下单向：上层只调用下层公开接口，下层不感知上层——"
         "这是三人并行开发而不互相阻塞的前提。",
         size=12, color=ACCENT, bold=True)

# ============================================================
# 08 算法设计 总览
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "05 / 算法设计", "四个算法点，构成一条完整判定链", 8)
algos = [
    ("① 中文分词", "固定规则：CJK 单字 + 双字词\n英文数字小写归一", "为 BM25 提供词项"),
    ("② BM25 检索", "TF 饱和 + IDF 稀有性 + 长度归一\nk1=1.5, b=0.75", "关键词召回的基线"),
    ("③ RRF 融合", "score = Σ 1 / (k + rank)\nk = 60，双路累加", "免归一化合并两路"),
    ("④ 充分性判定", "按条件域校验所需证据项\n缺项即报缺口", "把「答不出」变成结论"),
]
for i, (t, b, role) in enumerate(algos):
    x = Inches(0.85) + Inches(i * 3.02)
    add_rect(s, x, Inches(1.85), Inches(2.78), Inches(2.55), fill=WHITE, line=LINE)
    add_rect(s, x, Inches(1.85), Inches(2.78), Inches(0.06), fill=ACCENT2)
    add_text(s, x + Inches(0.20), Inches(2.05), Inches(2.4), Inches(0.34),
             t, size=15, color=INK, bold=True)
    add_text(s, x + Inches(0.20), Inches(2.50), Inches(2.4), Inches(1.0),
             b, size=11, color=MUTED, line_spacing=1.35)
    add_text(s, x + Inches(0.20), Inches(3.90), Inches(2.4), Inches(0.30),
             "→ " + role, size=11, color=ACCENT, bold=True)
    if i < 3:
        add_text(s, x + Inches(2.80), Inches(2.85), Inches(0.25), Inches(0.4),
                 "→", size=17, color=LINE, bold=True)
add_rect(s, Inches(0.85), Inches(4.70), Inches(11.6), Inches(1.75), fill=LIGHT)
add_text(s, Inches(1.15), Inches(4.88), Inches(11.0), Inches(0.34),
         "为什么这样串", size=14, color=ACCENT, bold=True)
add_text(s, Inches(1.15), Inches(5.26), Inches(11.0), Inches(1.05),
         "单靠 BM25，中文建筑术语命中不稳；单靠向量，条文精确引用容易漂移；\n"
         "两路各有长短，用 RRF 合并后既保留术语精确性，又覆盖同义表述；\n"
         "最后用充分性判定挡住「检索到了但不足以回答问题」的情况。",
         size=13, color=INK, line_spacing=1.35)

# ============================================================
# 09 BM25 细节
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "05 / 算法设计", "BM25：三个因子各自解决一个问题", 9)
add_rect(s, Inches(0.85), Inches(1.80), Inches(5.6), Inches(2.20), fill=RGBColor(0x0B, 0x33, 0x44))
add_text(s, Inches(1.10), Inches(2.00), Inches(5.1), Inches(1.75),
         "score(D,Q) = Σ IDF(qi) ·\n"
         "        tf(qi,D)·(k1+1) / (tf + k1·(1-b+b·|D|/avgdl))\n\n"
         "IDF(qi) = ln( 1 + (N - n(qi) + 0.5) / (n(qi) + 0.5) )",
         size=13, color=WHITE, line_spacing=1.5)
explain = [
    ("IDF · 稀有性", "越少见的词越有区分度。「疏散楼梯」权重高于「建筑」。"),
    ("TF 饱和 · k1=1.5", "同一词出现 10 次不该是 1 次的 10 倍，饱和避免长条文霸屏。"),
    ("长度归一 · b=0.75", "长条文天然词多，用 |D|/avgdl 折回，避免长文档优势过大。"),
]
bullet_block(s, Inches(6.80), Inches(1.82), Inches(5.7), explain, size=13, gap=0.40)
add_rect(s, Inches(0.85), Inches(4.30), Inches(11.6), Inches(2.10), fill=WHITE, line=LINE)
add_text(s, Inches(1.10), Inches(4.48), Inches(11.1), Inches(0.34),
         "参数怎么定：网格搜索（可写入设计文档的实验章节）", size=14, color=ACCENT, bold=True)
add_text(s, Inches(1.10), Inches(4.88), Inches(11.1), Inches(1.35),
         "k1 ∈ {0.9, 1.2, 1.5, 1.8, 2.1}，b ∈ {0.5, 0.65, 0.75, 0.85, 1.0}，共 25 组组合；\n"
         "以固定题库的 Recall@10 与 MRR 为指标，择优后固定参数并记录在测试文档中。\n"
         "—— 这样「算法设计」不是抄公式，而是一组可复现的对照实验。",
         size=12, color=MUTED, line_spacing=1.4)

# ============================================================
# 10 RRF 细节
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "05 / 算法设计", "RRF：两路分数不可比，那就只比排名", 10)
add_rect(s, Inches(0.85), Inches(1.80), Inches(5.55), Inches(1.55), fill=RGBColor(0x0B, 0x33, 0x44))
add_text(s, Inches(1.10), Inches(2.02), Inches(5.0), Inches(1.1),
         "RRF(d) = Σ over lists  1 / (k + rank_list(d))\n"
         "k = 60（平滑常数）",
         size=14, color=WHITE, line_spacing=1.5)
add_text(s, Inches(6.70), Inches(1.82), Inches(5.8), Inches(0.34),
         "为什么不用加权求和", size=14, color=ACCENT2, bold=True)
reasons = [
    "BM25 分数无上界（可达几十），余弦相似度在 0~1 —— 直接相加，BM25 会单方面主导结果。",
    "归一化（min-max / z-score）依赖当次候选集分布，同一 query 换个范围分数就变。",
    "权重 α 需要针对每个检索场景重调，场景一多就失控。",
    "RRF 只用排名位次，天然免疫分数尺度差异，且无需调权重。",
]
bullet_block(s, Inches(6.70), Inches(2.28), Inches(5.8), reasons, size=12, gap=0.55, dot_color=ACCENT2)
add_rect(s, Inches(0.85), Inches(3.75), Inches(11.6), Inches(2.55), fill=WHITE, line=LINE)
add_text(s, Inches(1.10), Inches(3.93), Inches(11.1), Inches(0.34),
         "一个具体例子（可现场讲解）", size=14, color=ACCENT, bold=True)
ex = [
    ["条文", "BM25 排名", "语义排名", "RRF 得分", "最终"],
    ["第 5.5.2 条", "1", "3", "1/61 + 1/63 = 0.0323", "1"],
    ["第 6.4.1 条", "2", "1", "1/62 + 1/61 = 0.0325", "→ 反超为 1", ],
    ["第 7.1.3 条", "5", "—", "1/65 = 0.0154", "3"],
]
table_simple(s, Inches(1.10), Inches(4.35), Inches(11.1), ex,
             [2.2, 1.8, 1.6, 3.2, 2.2], header_size=12, body_size=11, row_h=0.42)
add_text(s, Inches(1.10), Inches(6.05), Inches(11.1), Inches(0.4),
         "第 6.4.1 条虽然 BM25 只排第 2，但两路都在前列，融合后反超——"
         "这正是「被两种方法同时认可」的条文应该排第一的直觉。",
         size=11, color=MUTED)

# ============================================================
# 11 条文切块
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "05 / 算法设计", "条文切块：检索单元必须与「条」对齐", 11)
add_text(s, Inches(0.85), Inches(1.78), Inches(11.6), Inches(0.5),
         "按固定字数切块会把一条规范劈成两半，检索命中半句、答案缺前提高——"
         "所以切块边界必须服从规范自身的层级结构。", size=14, color=INK)
flow = [
    ("① 版面解析", "识别条款编号、\n标题层级、段落"),
    ("② 结构切分", "以「第 X.X.X 条」\n为最小单元"),
    ("③ 续文归属", "把「本条另有规定」\n类的续文挂回本条"),
    ("④ 表格还原", "单元格坐标还原，\n保留行列关系"),
    ("⑤ 页码回填", "记录每条在\nPDF 中的页码"),
]
for i, (t, b) in enumerate(flow):
    x = Inches(0.85) + Inches(i * 2.38)
    add_rect(s, x, Inches(2.45), Inches(2.18), Inches(1.55), fill=LIGHT, line=LINE)
    add_text(s, x + Inches(0.14), Inches(2.58), Inches(1.9), Inches(0.30),
             t, size=13, color=ACCENT, bold=True)
    add_text(s, x + Inches(0.14), Inches(2.95), Inches(1.9), Inches(0.95),
             b, size=11, color=INK, line_spacing=1.3)
    if i < 4:
        add_text(s, x + Inches(2.19), Inches(3.05), Inches(0.2), Inches(0.3),
                 "›", size=18, color=LINE, bold=True)
add_text(s, Inches(0.85), Inches(4.25), Inches(11.6), Inches(0.34),
         "两个必须处理的难题", size=14, color=ACCENT2, bold=True)
probs = [
    ("误切", "条款号被 OCR 误识为「第2.2.3条 / 第 2.2.3 条 / 2.2.3」等变体 → 用编号归一化匹配，匹配失败的降级为段落切分并标记待核查。"),
    ("漏切", "无编号的图示说明、附注、条文说明 → 单独识别为「附属文本」，不混入条文正文，但随条文一并返回，避免答案断章取义。"),
]
yy = Inches(4.65)
for t, b in probs:
    add_rect(s, Inches(0.85), yy, Inches(1.15), Inches(0.42), fill=ACCENT2)
    add_text(s, Inches(0.85), yy + Inches(0.08), Inches(1.15), Inches(0.3),
             t, size=12, color=WHITE, bold=True, align=PP_ALIGN.CENTER)
    add_text(s, Inches(2.15), yy + Inches(0.02), Inches(10.3), Inches(0.62),
             b, size=11, color=MUTED, line_spacing=1.25)
    yy += Inches(0.92)

# ============================================================
# 12 条件化问答
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "05 / 算法设计", "条件化问答：同一问题，条件不同答案不同", 12)
add_rect(s, Inches(0.85), Inches(1.78), Inches(11.6), Inches(0.78), fill=RGBColor(0x0B, 0x33, 0x44))
add_text(s, Inches(1.10), Inches(1.98), Inches(11.1), Inches(0.42),
         "「疏散楼梯的最小净宽度是多少？」", size=17, color=WHITE, bold=True)
maps = [
    ("办公建筑", "耐火等级一二级", "地上部分", "按层数分档取值", ACCENT),
    ("居住建筑", "耐火等级一二级", "地上部分", "与办公取值不同", RGBColor(0x2E, 0x7D, 0x5B)),
    ("地下车库", "有自动灭火系统", "地下部分", "另按车库规范取值", ACCENT2),
    ("人员密集", "公共建筑范围", "有特殊要求", "需叠加专项条文", RGBColor(0x6A, 0x4C, 0x93)),
]
for i, (a, b, c, d, colr) in enumerate(maps):
    x = Inches(0.85) + Inches(i * 2.95)
    add_rect(s, x, Inches(2.82), Inches(2.72), Inches(2.0), fill=WHITE, line=LINE)
    add_rect(s, x, Inches(2.82), Inches(2.72), Inches(0.06), fill=colr)
    add_text(s, x + Inches(0.18), Inches(3.00), Inches(2.35), Inches(0.30),
             a, size=13, color=INK, bold=True)
    add_text(s, x + Inches(0.18), Inches(3.36), Inches(2.35), Inches(0.30),
             b, size=11, color=MUTED)
    add_text(s, x + Inches(0.18), Inches(3.66), Inches(2.35), Inches(0.30),
             c, size=11, color=MUTED)
    add_rect(s, x + Inches(0.18), Inches(4.02), Inches(2.35), Inches(0.62), fill=LIGHT)
    add_text(s, x + Inches(0.26), Inches(4.16), Inches(2.2), Inches(0.42),
             d, size=11, color=colr, bold=True)
add_text(s, Inches(0.85), Inches(5.10), Inches(11.6), Inches(0.34),
         "实现方式：条件域规则 + 证据要求清单", size=14, color=ACCENT, bold=True)
add_text(s, Inches(0.85), Inches(5.50), Inches(11.6), Inches(1.20),
         "每个条件域声明「回答该问题至少需要哪几类证据」——例如日照间距需要"
         "房间功能 + 采光方式 + 光气候区 + 双方建筑布置。\n"
         "系统按问题识别条件域 → 逐项校验证据是否齐备 → 齐备才给出结论，缺项则明确列出缺口并提示补充条件。\n"
         "这一步是「拒答」的落地：它把「不知道」变成一条可执行的待办，而不是一段编造的文字。",
         size=12, color=MUTED, line_spacing=1.4)

# ============================================================
# 13 界面设计
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "06 / 界面设计", "三栏工作台：左侧上下文、中间检索、右侧核对", 13)
add_rect(s, Inches(0.85), Inches(1.80), Inches(11.6), Inches(3.55), fill=WHITE, line=LINE)
# 顶栏
add_rect(s, Inches(0.85), Inches(1.80), Inches(11.6), Inches(0.62), fill=RGBColor(0x0B, 0x33, 0x44))
add_text(s, Inches(1.05), Inches(1.93), Inches(4.0), Inches(0.34),
         "查条文，核对出处", size=14, color=WHITE, bold=True)
add_text(s, Inches(5.20), Inches(1.95), Inches(6.9), Inches(0.30),
         "查规范    |    我的项目    |    规范库", size=12, color=RGBColor(0x8F, 0xC4, 0xD4))
# 左栏
add_rect(s, Inches(0.85), Inches(2.42), Inches(2.95), Inches(2.93), fill=LIGHT)
add_text(s, Inches(1.02), Inches(2.56), Inches(2.6), Inches(0.30),
         "当前项目", size=12, color=ACCENT, bold=True)
for i, t in enumerate(["项目名称 / 编号", "所在城市", "建筑类型", "设计阶段", "高度 · 层数"]):
    add_text(s, Inches(1.02), Inches(2.92) + Inches(i * 0.34), Inches(2.6), Inches(0.28),
             "· " + t, size=10, color=MUTED)
add_rect(s, Inches(1.02), Inches(4.70), Inches(2.6), Inches(0.48), fill=ACCENT)
add_text(s, Inches(1.02), Inches(4.80), Inches(2.6), Inches(0.30),
         "项目条件与核查清单", size=10, color=WHITE, bold=True, align=PP_ALIGN.CENTER)
# 中栏
add_rect(s, Inches(3.92), Inches(2.42), Inches(4.55), Inches(2.93), fill=WHITE, line=LINE)
add_text(s, Inches(4.10), Inches(2.56), Inches(4.2), Inches(0.30),
         "查规范", size=12, color=ACCENT, bold=True)
add_rect(s, Inches(4.10), Inches(2.90), Inches(4.2), Inches(0.46), fill=LIGHT, line=LINE)
add_text(s, Inches(4.22), Inches(3.00), Inches(3.9), Inches(0.28),
         "问题、关键词或完整条款号", size=10, color=MUTED)
add_rect(s, Inches(4.10), Inches(3.48), Inches(1.20), Inches(0.36), fill=ACCENT)
add_text(s, Inches(4.10), Inches(3.55), Inches(1.20), Inches(0.24),
         "查找条文", size=9, color=WHITE, bold=True, align=PP_ALIGN.CENTER)
for i, t in enumerate(["检索范围 · 全部已准备正文", "联网补充官方资料", "使用 DeepSeek"]):
    add_text(s, Inches(4.10), Inches(3.98) + Inches(i * 0.30), Inches(4.2), Inches(0.26),
             "☑ " + t, size=10, color=MUTED)
add_rect(s, Inches(4.10), Inches(4.92), Inches(4.2), Inches(0.36), fill=LIGHT)
add_text(s, Inches(4.20), Inches(4.99), Inches(4.0), Inches(0.24),
         "对照所选条文（0/4）· 导出查阅清单", size=9, color=ACCENT, bold=True)
# 右栏
add_rect(s, Inches(8.60), Inches(2.42), Inches(3.85), Inches(2.93), fill=LIGHT)
add_text(s, Inches(8.78), Inches(2.56), Inches(3.5), Inches(0.30),
         "已核验正文条文", size=12, color=ACCENT, bold=True)
add_rect(s, Inches(8.78), Inches(2.92), Inches(3.5), Inches(1.05), fill=WHITE, line=LINE)
add_text(s, Inches(8.92), Inches(3.00), Inches(3.2), Inches(0.9),
         "第 5.5.2 条\n疏散楼梯净宽……\n〔第 118 页〕", size=10, color=INK, line_spacing=1.2)
add_rect(s, Inches(8.78), Inches(4.08), Inches(3.5), Inches(0.36), fill=ACCENT2)
add_text(s, Inches(8.78), Inches(4.15), Inches(3.5), Inches(0.24),
         "打开原页 · 加入清单", size=9, color=WHITE, bold=True, align=PP_ALIGN.CENTER)
add_text(s, Inches(8.78), Inches(4.56), Inches(3.5), Inches(0.7),
         "设计要求与规范对照 → 一键审查\n→ 生成核查清单", size=10, color=MUTED, line_spacing=1.25)
# 说明
notes = [
    ("左 · 上下文", "项目条件常驻可见，避免每次重填"),
    ("中 · 检索", "三个入口合一，范围可控"),
    ("右 · 核对", "条文与页码同屏，结论即时可验"),
]
for i, (t, b) in enumerate(notes):
    x = Inches(0.85) + Inches(i * 3.90)
    add_text(s, x, Inches(5.55), Inches(3.7), Inches(0.30), t, size=12, color=ACCENT, bold=True)
    add_text(s, x, Inches(5.88), Inches(3.7), Inches(0.30), b, size=11, color=MUTED)

# ============================================================
# 14 文档要求
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "07 / 文档要求", "四类文档与阶段对应，严格可追溯", 14)
docs = [
    ("需求分析文档", "可行性研究、功能需求清单、用例描述、\n非功能需求、需求追踪矩阵", ACCENT),
    ("设计文档", "总体架构、模块划分与接口、数据库设计\n（E-R + 表结构 + 索引）、算法设计、界面原型", RGBColor(0x2E, 0x7D, 0x5B)),
    ("测试文档", "单元测试用例（分词/BM25/RRF/切块）、\n系统测试用例（检索/核查/导出）、缺陷记录", ACCENT2),
    ("用户说明书", "安装配置、项目创建、规范准备、\n检索核对、核查清单导出的操作步骤", RGBColor(0x6A, 0x4C, 0x93)),
]
for i, (t, b, colr) in enumerate(docs):
    x = Inches(0.85) + Inches(i * 2.95)
    add_rect(s, x, Inches(1.82), Inches(2.72), Inches(2.35), fill=WHITE, line=LINE)
    add_rect(s, x, Inches(1.82), Inches(2.72), Inches(0.62), fill=colr)
    add_text(s, x + Inches(0.16), Inches(1.96), Inches(2.4), Inches(0.34),
             t, size=13, color=WHITE, bold=True)
    add_text(s, x + Inches(0.16), Inches(2.60), Inches(2.4), Inches(1.4),
             b, size=10, color=MUTED, line_spacing=1.35)
add_text(s, Inches(0.85), Inches(4.42), Inches(11.6), Inches(0.34),
         "研发计划（按 8 周排布）", size=14, color=ACCENT, bold=True)
plan = [
    ["阶段", "周次", "产出物"],
    ["选题与需求", "W1–W2", "选题答辩、需求分析文档、需求追踪矩阵"],
    ["设计", "W3–W4", "设计文档（架构/数据库/算法/界面原型）"],
    ["编码实现", "W5–W6", "检索层 → 业务层 → 呈现层，按模块并行"],
    ["测试与优化", "W7", "单元测试、系统测试、参数网格搜索实验"],
    ["文档与答辩", "W8", "测试文档、用户说明书、演示脚本"],
]
table_simple(s, Inches(0.85), Inches(4.85), Inches(11.6), plan,
             [2.2, 1.6, 7.8], header_size=12, body_size=11, row_h=0.32)

# ============================================================
# 15 预期成果 + 风险
# ============================================================
s = prs.slides.add_slide(BLANK)
slide_header(s, "07 / 文档要求", "预期成果与风险应对", 15)
add_text(s, Inches(0.85), Inches(1.78), Inches(5.7), Inches(0.34),
         "预期成果", size=16, color=ACCENT, bold=True)
outs = [
    "可运行系统一套：项目创建 → 规范准备 → 检索 → 核对 → 核查清单导出全链路可用",
    "算法模块四件：分词、BM25、RRF 融合、充分性判定，均可独立测试",
    "对照实验一组：k1/b 网格搜索 + 单路 vs 融合的 Recall@K / MRR 对比",
    "四类文档齐全：需求分析、设计、测试、用户说明书",
]
bullet_block(s, Inches(0.85), Inches(2.20), Inches(5.7), outs, size=12, gap=0.52)
add_text(s, Inches(6.85), Inches(1.78), Inches(5.6), Inches(0.34),
         "风险与对策", size=16, color=ACCENT2, bold=True)
risks = [
    ("扫描件识别率不足", "优先选用带原生文字层的规范，扫描件仅作补充并标记待核查"),
    ("规范正文获取受限", "以 3–5 本公开规范为演示基线，其余仅登记题录"),
    ("检索效果不达预期", "保留关键词单路作为降级方案，融合作为增强而非必需"),
    ("进度滞后", "按「算法 → 业务 → 界面」优先级推进，界面美化列为可裁剪项"),
]
bullet_block(s, Inches(6.85), Inches(2.20), Inches(5.6), risks, size=12, gap=0.52, dot_color=ACCENT2)

# ============================================================
# 16 结束页 / 预设质询提示
# ============================================================
s = prs.slides.add_slide(BLANK)
add_rect(s, 0, 0, SW, Inches(7.5), fill=RGBColor(0x0B, 0x33, 0x44))
add_rect(s, 0, 0, Inches(0.18), Inches(7.5), fill=ACCENT2)
add_text(s, Inches(1.15), Inches(1.35), Inches(11.0), Inches(0.45),
         "QUALITY GATE", size=13, color=RGBColor(0x8F, 0xC4, 0xD4), bold=True)
add_text(s, Inches(1.15), Inches(1.85), Inches(11.0), Inches(1.0),
         "系统的质量底线", size=38, color=WHITE, bold=True)
add_rect(s, Inches(1.15), Inches(3.05), Inches(1.5), Inches(0.055), fill=ACCENT2)
qs = [
    "每一条结论都能指到「哪本病规、第几条、第几页」——不能指出的，不作为结论输出。",
    "证据不足时明确报缺口并列出缺失项——宁可说「查不到」，不生成貌似合理的文字。",
    "同一问题在不同项目条件下给出不同条文——不给与条件无关的通用答案。",
]
yy = Inches(3.45)
for i, q in enumerate(qs):
    add_text(s, Inches(1.15), yy, Inches(0.4), Inches(0.36), f"0{i+1}", size=13, color=ACCENT2, bold=True)
    add_text(s, Inches(1.70), yy, Inches(10.4), Inches(0.36), q, size=15, color=RGBColor(0xCF, 0xE2, 0xEA))
    yy += Inches(0.72)
add_rect(s, Inches(1.15), Inches(6.05), Inches(10.6), Emu(9525), fill=RGBColor(0x2C, 0x55, 0x66))
add_text(s, Inches(1.15), Inches(6.30), Inches(10.6), Inches(0.42),
         "敬请各位老师批评指正", size=17, color=WHITE, bold=True)

prs.save("选题答辩-建筑规范检索与合规辅助系统.pptx")
print("slides:", len(prs.slides.__iter__.__self__._sldIdLst))
print("saved")
