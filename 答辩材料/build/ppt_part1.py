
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