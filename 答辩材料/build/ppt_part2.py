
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