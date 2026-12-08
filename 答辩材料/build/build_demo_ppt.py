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
add_text(s, Inches(1.15), Inches(1.30), Inches(10.8), Inches(0.4), '《高级软件工程》课程设计 · 系统演示答辩', size=15, color=RGBColor(0x8F, 0xC4, 0xD4), bold=True)
add_text(s, Inches(1.15), Inches(1.95), Inches(11.0), Inches(1.9), '建筑规范检索与设计合规\n辅助系统的设计与实现', size=42, color=WHITE, bold=True, line_spacing=1.22)
add_rect(s, Inches(1.15), Inches(4.05), Inches(1.5), Inches(0.055), fill=ACCENT2)
add_text(s, Inches(1.15), Inches(4.35), Inches(10.6), Inches(0.9), '汇报人：随机抽取　｜　小组成员：闵国舜 · 孟志超 · 张旭\n指导教师：吴云　｜　贵州大学 计算机科学与技术学院', size=15, color=RGBColor(0xCF, 0xE2, 0xEA), line_spacing=1.5)
add_text(s, Inches(1.15), Inches(6.45), Inches(10.6), Inches(0.4), '2026年12月　｜　答辩时间 8 分钟', size=13, color=RGBColor(0x8F, 0xC4, 0xD4))

# 02 目录
s = prs.slides.add_slide(BLANK)
slide_header(s, 'AGENDA', '汇报内容', 2)
items = [('01  系统是什么', '背景与定位 · 一句话主张'), ('02  做了什么功能', '闭环五环节 · 三个回流点'), ('03  怎么实现的', '分层架构 · 算法链 · 原页核对'), ('04  演示与测试', '现场演示 · 356项测试 · 验收'), ('05  总结与提问', '创新点 · 边界 · 敬请提问')]
yy = Inches(2.0)
for no, (h, d) in enumerate(items):
    add_rect(s, Inches(1.0), yy, Inches(0.55), Inches(0.55), fill=ACCENT)
    add_text(s, Inches(1.0), yy + Inches(0.08), Inches(0.55), Inches(0.4), str(no+1).zfill(2), size=16, color=WHITE, bold=True, align=PP_ALIGN.CENTER)
    add_text(s, Inches(1.8), yy, Inches(4.6), Inches(0.35), h, size=18, color=INK, bold=True)
    add_text(s, Inches(1.8), yy + Inches(0.36), Inches(9.5), Inches(0.3), d, size=13, color=MUTED)
    yy += Inches(0.95)
# 03 背景与痛点
s = prs.slides.add_slide(BLANK)
slide_header(s, '01  系统是什么', '为什么需要这个系统', 3)
add_text(s, Inches(0.95), Inches(1.75), Inches(11.4), Inches(0.5), '建筑设计的规范核对高频、强约束，且三个结构性特征让人工方式很低效：', size=15, color=MUTED)
cards = [('层级叠加', '国标 / 行标 / 地标 / 全文强制规范并存，同一事项受多份文件约束，使用者要先判断归口。'), ('结论可追溯', '施工图审查要求写明出处，仅「符合」二字不具效力，必须落到具体条文与页码。'), ('答案随条件变', '办公与居住的疏散宽度不同，有无自动灭火系统取值不同，同一问句在不同项目下答案不同。'), ('通用AI会编造', '大模型回答流畅却引用不存在的条号，错误答案被写进图纸，危害大于「查不到」。')]
for i, (t, b) in enumerate(cards):
    card(s, Inches(0.95 + (i%2)*6.0), Inches(2.45 + (i//2)*2.0), Inches(5.7), Inches(1.75), t, b, accent=ACCENT2 if i==3 else ACCENT)

# 04 一句话主张
s = prs.slides.add_slide(BLANK)
add_rect(s, 0, 0, SW, Inches(7.5), fill=RGBColor(0x0B, 0x33, 0x44))
add_text(s, Inches(1.15), Inches(1.05), Inches(10.8), Inches(0.4), '系统的质量底线', size=14, color=RGBColor(0x8F, 0xC4, 0xD4), bold=True)
add_text(s, Inches(1.15), Inches(1.65), Inches(11.0), Inches(1.9), '每一条结论都能指到\n哪本规范 · 第几条 · 第几页', size=36, color=WHITE, bold=True, line_spacing=1.25)
add_rect(s, Inches(1.15), Inches(3.75), Inches(1.5), Inches(0.055), fill=ACCENT2)
add_text(s, Inches(1.15), Inches(4.05), Inches(10.8), Inches(0.6), '指不出的，不作为结论输出', size=26, color=RGBColor(0xFF, 0xD9, 0x8A), bold=True)
add_text(s, Inches(1.15), Inches(5.15), Inches(10.6), Inches(1.2), '证据不足时明确报缺口，而不是生成貌似合理的文字。\n在合规核对场景，一段无法核实的答案，危害甚于「查不到」。', size=16, color=RGBColor(0xCF, 0xE2, 0xEA), line_spacing=1.6)

# 05 闭环五环节
s = prs.slides.add_slide(BLANK)
slide_header(s, '02  做了什么功能', '业务闭环：五个环节 + 三个回流点', 5)
steps = [('1', '项目条件录入', '城市 / 建筑类型 / 耐火等级 / 灭火系统'), ('2', '规范正文准备', 'PDF解析 · 条文切块 · 页码回填 · 表格还原'), ('3', '混合检索定位', '二元切词 · BM25+向量 · RRF融合'), ('4', '原页核对', '点页码弹出原件，条文黄色高亮'), ('5', '条件化判定', 'answered / partial / gap 三态')]
xx = Inches(0.85)
for i, (n, t, d) in enumerate(steps):
    card(s, xx, Inches(2.05), Inches(2.3), Inches(2.3), n+'  '+t, d, accent=ACCENT)
    xx += Inches(2.42)
add_text(s, Inches(0.95), Inches(4.75), Inches(11.4), Inches(0.4), '三个回流点：让系统随使用累积而更可用，而非随单次查询归零', size=16, color=INK, bold=True)
backs = [('核查清单回流', '判定结论回挂项目，形成可复用资产'), ('条件预设回流', '同类项目免重填条件'), ('缺口回流', '「查不到」变成「该补哪本规范」的待办')]
for i, (t, d) in enumerate(backs):
    card(s, Inches(0.95+i*4.05), Inches(5.25), Inches(3.85), Inches(1.35), t, d, accent=ACCENT2)
# 06 功能清单
s = prs.slides.add_slide(BLANK)
slide_header(s, '02  做了什么功能', '七组功能 · 33 个接口', 6)
rows = [['功能组', '核心内容', '接口'], ['项目与条件', '项目增删查改、条件自动带入、条件预设复用', '9'], ['规范库', '题录登记、PDF解析入库、强条识别、表格还原、多格式导入', '5'], ['检索与理解', '三入口检索、双路召回+可插拔语义、口语转术语、条号置顶', '4'], ['判定与核对', '三态判定、缺口推荐、原页渲染高亮、条文对照', '9'], ['闭环与报告', '核查清单、缺口待办、Word/PDF 导出', '6']]
table_simple(s, Inches(0.95), Inches(1.95), Inches(11.4), rows, [2.2, 7.0, 1.6], header_size=13, body_size=12, row_h=0.62)
add_text(s, Inches(0.95), Inches(6.0), Inches(11.4), Inches(0.5), '数据底座：5 部规范 / 722 条条文 / 459 条强制性条文 / 12 条含结构化附表', size=15, color=ACCENT, bold=True)

# 07 架构
s = prs.slides.add_slide(BLANK)
slide_header(s, '03  怎么实现的', '分层架构：依赖单向向下', 7)
layers = [('表示层', '原生 HTML/CSS/JS 三栏工作台 · 零构建', ACCENT), ('接口层', 'api.py · 33 个 REST 接口 · 只做校验与序列化', ACCENT), ('服务层', 'service.py · 业务编排 · 三个回流点', ACCENT), ('算法层', 'search/ qa/ · 检索与判定独立封装', ACCENT2), ('数据层', 'clauses/ storage/ · PDF解析 · 7张数据表', ACCENT2)]
yy = Inches(1.95)
for i, (t, d, c) in enumerate(layers):
    add_rect(s, Inches(1.5), yy, Inches(10.3), Inches(0.82), fill=LIGHT, line=LINE)
    add_rect(s, Inches(1.5), yy, Inches(1.7), Inches(0.82), fill=c)
    add_text(s, Inches(1.5), yy + Inches(0.22), Inches(1.7), Inches(0.4), t, size=15, color=WHITE, bold=True, align=PP_ALIGN.CENTER)
    add_text(s, Inches(3.45), yy + Inches(0.22), Inches(8.0), Inches(0.4), d, size=14, color=INK)
    yy += Inches(0.92)
add_text(s, Inches(1.5), Inches(6.65), Inches(10.3), Inches(0.35), '上层只调用下层公开接口 —— 算法可单独替换、单独测试', size=13, color=MUTED)

# 08 算法链
s = prs.slides.add_slide(BLANK)
slide_header(s, '03  怎么实现的', '检索与判定算法链', 8)
algos = [('二元切词', '相邻两字成词，不产单字；过滤助词碎片，保住拒答'), ('BM25', 'k1=1.5, b=0.75；25组网格搜索验证默认值'), ('向量召回', '默认 n-gram TF-IDF；可插拔 BGE 真语义模型'), ('RRF融合', 'k=60，只用排名位次，免疫分数尺度差异'), ('相关度门槛', '命中实词≥2 或 覆盖率≥0.6'), ('三态判定', 'answered / partial / gap')]
for i, (t, d) in enumerate(algos):
    card(s, Inches(0.95+(i%3)*4.05), Inches(1.95+(i//3)*2.25), Inches(3.85), Inches(2.0), t, d)
add_text(s, Inches(0.95), Inches(6.6), Inches(11.4), Inches(0.4), '关键否决：单字切词（摧毁拒答）、加权求和（尺度不一）；真语义不做默认（体积与启动成本），改为可选配', size=12, color=ACCENT2)
s = prs.slides.add_slide(BLANK)
slide_header(s, '03  怎么实现的', '拒答是一等公民，不是兜底分支', 9)
rows = [['状态', '触发条件', '系统行为'], ['answered', '有条文 + 条件齐备且合法', '给出结论，附条号与原页页码'], ['partial', '有条文但缺条件 / 取值非法', '列出缺哪几项、可选值是什么'], ['gap', '无条文', '列出该查哪本规范，不生成内容']]
table_simple(s, Inches(0.95), Inches(2.0), Inches(11.4), rows, [2.0, 4.4, 5.0], header_size=13, body_size=13, row_h=0.66)
add_text(s, Inches(0.95), Inches(4.65), Inches(11.4), Inches(0.4), '实测缺陷与修复：无关查询曾因助词碎片误命中而给出结论', size=15, color=ACCENT2, bold=True)
card(s, Inches(0.95), Inches(5.15), Inches(5.6), Inches(1.35), '修复前', '「完全无关的词汇」→ overlap=2 → answered（错误）')
card(s, Inches(6.75), Inches(5.15), Inches(5.6), Inches(1.35), '修复后', '过滤助词碎片 → overlap=1 → gap（正确拒答）', accent=ACCENT2)

# 10 语义模型消融实验
s = prs.slides.add_slide(BLANK)
slide_header(s, '03  怎么实现的', '语义模型：可插拔 + 消融验证', 10)
add_text(s, Inches(0.95), Inches(1.75), Inches(11.4), Inches(0.42), '向量层做成可插拔编码器，默认零依赖 n-gram；真模型作为显式选配接入，用同一题库对比验证。', size=14, color=MUTED)
rows = [['编码器', '向量单路 MRR', 'BM25 MRR', 'RRF 融合 MRR'], ['ngram（默认）', '0.618', '0.539', '0.608'], ['lexicon（词典代理）', '0.460', '0.539', '0.553'], ['bge-small-zh（真模型）', '0.460', '0.539', '0.684']]
table_simple(s, Inches(0.95), Inches(2.25), Inches(7.2), rows, [2.6, 1.7, 1.5, 1.7], header_size=12, body_size=12, row_h=0.52)
add_rect(s, Inches(8.5), Inches(2.25), Inches(3.85), Inches(2.6), fill=LIGHT, line=LINE)
add_rect(s, Inches(8.5), Inches(2.25), Inches(3.85), Inches(0.06), fill=ACCENT2)
add_text(s, Inches(8.72), Inches(2.5), Inches(3.4), Inches(0.35), '关键发现', size=14, color=INK, bold=True)
add_text(s, Inches(8.72), Inches(2.95), Inches(3.4), Inches(1.8), '真语义接入后，\nRRF 融合 MRR\n0.608 → 0.684\n提升 +0.076\n\n首次明显优于两个单路', size=12.5, color=ACCENT2, line_spacing=1.5)
add_text(s, Inches(0.95), Inches(5.15), Inches(11.4), Inches(0.38), '工程权衡：真模型首次建索引约 130 秒（缓存后 0.5 秒），体积 95MB —— 因此默认 n-gram 保证可复现，真模型显式启用。', size=12.5, color=MUTED)
add_text(s, Inches(0.95), Inches(5.65), Inches(11.4), Inches(0.38), '复现命令：python scripts/ablation_semantic.py　（只在现有 722 条规范库上运行，未引入外部语料）', size=12, color=ACCENT)
card(s, Inches(0.95), Inches(6.15), Inches(5.6), Inches(0.85), '为什么不是默认', '零依赖可复现优先；模型体积与启动耗时不可接受', accent=ACCENT)
card(s, Inches(6.75), Inches(6.15), Inches(5.6), Inches(0.85), '为什么保留真模型', '答辩可现场验证能力上限，接口已打通', accent=ACCENT2)

# 11 原页核对
s = prs.slides.add_slide(BLANK)
slide_header(s, '03  怎么实现的', '原页核对：把页码变成看得见的证据', 11)
add_text(s, Inches(0.95), Inches(1.8), Inches(11.4), Inches(0.5), '此前系统只返回第45页这个数字，用户要自己翻 PDF —— 页码是索引，不是证据。', size=15, color=MUTED)
feats = [('① 渲染', 'PyMuPDF 150dpi 渲染指定页，零新依赖'), ('② 定位', '条号在 PDF 里是 7. 1. 4，按字面搜索永远落空；改用 span 拼接后宽松匹配'), ('③ 高亮', '黄底标出条文位置，可与正文逐字比对'), ('④ 缓存', '按规范+页码+条号缓存，上限512页 FIFO')]
for i, (t, d) in enumerate(feats):
    card(s, Inches(0.95+(i%2)*6.0), Inches(2.5+(i//2)*1.9), Inches(5.7), Inches(1.7), t, d)
add_text(s, Inches(0.95), Inches(6.5), Inches(11.4), Inches(0.4), '这是系统主张从设计口号变成一次点击的关键能力。', size=14, color=ACCENT, bold=True)
# 12 表格与OCR修复
s = prs.slides.add_slide(BLANK)
slide_header(s, '03  怎么实现的', '数据质量：从缺陷驱动的设计修正', 12)
fixes = [('重复导入', 'OCR 把年份拆行导致编号对不上，同一 PDF 导入两次。修：拼接相邻行补全年年份，统一破折号。'), ('章标题污染', '86.6% 的 title 是正文续行，查询连接道命中180条垃圾。修：四层语义校验。'), ('OCR条号丢失', '5.4,2 与 5.3.n 导致条文丢失。修：标点归一、n转11、重复条号递增推断。'), ('表格无框线', 'find_tables 返回 0。修：按 y 聚行、按 x 间距切列，抽出12条结构化附表。')]
for i, (t, d) in enumerate(fixes):
    card(s, Inches(0.95+(i%2)*6.0), Inches(2.0+(i//2)*2.15), Inches(5.7), Inches(1.95), t, d, accent=ACCENT2 if i%2 else ACCENT)
add_text(s, Inches(0.95), Inches(6.55), Inches(11.4), Inches(0.4), '重建后：722 条条文，21 个章节标题全部正确，零重复条号。', size=14, color=ACCENT, bold=True)# 13 现场演示流程
s = prs.slides.add_slide(BLANK)
slide_header(s, '04  演示与测试', '现场演示：8 分钟主流程', 13)
rows = [['时间', '动作', '讲解要点'], ['0:00-0:40', '新建项目，录入条件', '条件常驻、自动带入'], ['0:40-1:40', '搜疏散楼梯最小净宽', '双路召回、排序依据'], ['1:40-2:30', '点原页 45', '核心主张：可核对原件'], ['2:30-3:20', '清空条件再判定', 'partial 演示'], ['3:20-4:00', '搜房间太暗', '口语转术语 + gap'], ['4:00-4:40', '搜完全无关的词汇', '拒答演示'], ['4:40-5:30', '加入清单导出 Word', '闭环回流'], ['5:30-8:00', '算法讲解与提问', 'RRF、三态、OCR修复']]
table_simple(s, Inches(0.95), Inches(1.9), Inches(11.4), rows, [1.8, 4.3, 5.3], header_size=12, body_size=11.5, row_h=0.48)
# 14 测试数据
s = prs.slides.add_slide(BLANK)
slide_header(s, '04  演示与测试', '测试结果：356 项通过', 14)
stats = [('356', '单元测试通过'), ('12', '因环境跳过'), ('0', '失败'), ('722', '条文总数'), ('17/17', '正当查询召回'), ('14/17', '无关查询拒答')]
add_text(s, Inches(0.95), Inches(6.05), Inches(11.4), Inches(0.35), '另有：参数网格 25 组 + 三路消融、语义编码器 3 组对照、26 例检索质量验收、端到端闭环脚本', size=12.5, color=ACCENT2)
for i, (n, t) in enumerate(stats):
    x = Inches(0.95+(i%3)*4.05); y = Inches(1.95+(i//3)*2.0)
    add_rect(s, x, y, Inches(3.85), Inches(1.7), fill=LIGHT, line=LINE)
    add_text(s, x, y+Inches(0.2), Inches(3.85), Inches(0.8), n, size=34, color=ACCENT, bold=True, align=PP_ALIGN.CENTER)
    add_text(s, x, y+Inches(1.05), Inches(3.85), Inches(0.4), t, size=14, color=MUTED, align=PP_ALIGN.CENTER)
add_text(s, Inches(0.95), Inches(6.5), Inches(11.4), Inches(0.35), '全部实验与验收均只在现有规范库上运行，未引入外部语料；均可一条命令重跑', size=12.5, color=MUTED)
# 15 创新点
s = prs.slides.add_slide(BLANK)
slide_header(s, '05  总结与提问', '四个创新点', 15)
inns = [('① 业务闭环', '三个回流点让系统随使用累积，而非随单次查询归零。'), ('② 拒答一等公民', '三态判定，「不知道」变成可执行待办，而非编造的文字。'), ('③ 条件化判定', '同一问题在不同建筑类型与设施条件下给出不同条文，条件自动带入并标注来源。'), ('④ 给大模型划边界', '模型只做查询侧术语翻译，无权报规范编号，书名永远出自人工核对的映射表。')]
for i, (t, d) in enumerate(inns):
    card(s, Inches(0.95+(i%2)*6.0), Inches(2.0+(i//2)*2.2), Inches(5.7), Inches(1.95), t, d, accent=ACCENT2 if i==1 else ACCENT)# 16 边界与分工
s = prs.slides.add_slide(BLANK)
slide_header(s, '05  总结与提问', '诚实边界与团队分工', 16)
rows = [['成员', '负责主线', '主要贡献'], ['闵国舜', '组长 · 需求与前端', '项目管理、条件建模、三栏工作台、需求分析文档'], ['孟志超', '检索与评测', '二元切词、BM25、向量检索、RRF、查询理解、固定题库'], ['张旭', '解析与判定', 'PDF解析入库、条文切块、三态判定、原页核对、测试与手册']]
table_simple(s, Inches(0.95), Inches(1.95), Inches(11.4), rows, [1.8, 3.2, 6.4], header_size=13, body_size=12, row_h=0.66)
add_text(s, Inches(0.95), Inches(4.85), Inches(11.4), Inches(0.4), '已知边界（不掩盖）', size=16, color=ACCENT2, bold=True)
lims = ['扫描件 PDF 不支持，需先做 OCR', '语义检索实为字面 n-gram 向量', '表格还原基于坐标推断，数值解读需人工判断', '当前为单机使用，尚无多用户权限隔离']
yy = Inches(5.3)
for x in lims:
    add_rect(s, Inches(1.0), yy+Inches(0.08), Inches(0.1), Inches(0.1), fill=ACCENT2, shape=MSO_SHAPE.OVAL)
    add_text(s, Inches(1.25), yy, Inches(10.8), Inches(0.35), x, size=13, color=MUTED)
    yy += Inches(0.42)
# 17 结束页
s = prs.slides.add_slide(BLANK)
add_rect(s, 0, 0, SW, Inches(7.5), fill=RGBColor(0x0B, 0x33, 0x44))
add_rect(s, 0, 0, Inches(0.18), Inches(7.5), fill=ACCENT2)
add_text(s, Inches(1.15), Inches(1.5), Inches(10.8), Inches(0.4), '系统演示答辩 · 结束', size=15, color=RGBColor(0x8F, 0xC4, 0xD4), bold=True)
add_text(s, Inches(1.15), Inches(2.2), Inches(11.0), Inches(1.3), '查得到条文，更核得住出处', size=40, color=WHITE, bold=True)
add_rect(s, Inches(1.15), Inches(3.7), Inches(1.5), Inches(0.055), fill=ACCENT2)
add_text(s, Inches(1.15), Inches(4.0), Inches(10.6), Inches(1.0), '每一条结论都能指到「哪本规范、第几条、第几页」；\n指不出的，不作为结论输出。', size=17, color=RGBColor(0xCF, 0xE2, 0xEA), line_spacing=1.6)
add_text(s, Inches(1.15), Inches(6.3), Inches(10.6), Inches(0.4), '敬请各位老师批评指正', size=18, color=WHITE, bold=True)

prs.save("系统演示答辩-建筑规范检索与合规辅助系统.pptx")
print("slides:", len(prs.slides._sldIdLst))