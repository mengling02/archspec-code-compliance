# 15 边界与分工
s = prs.slides.add_slide(BLANK)
slide_header(s, '05  总结与提问', '诚实边界与团队分工', 15)
rows = [['成员', '负责主线', '主要贡献'], ['闵国舜', '组长 · 需求与前端', '项目管理、条件建模、三栏工作台、需求分析文档'], ['孟志超', '检索与评测', '二元切词、BM25、向量检索、RRF、查询理解、固定题库'], ['张旭', '解析与判定', 'PDF解析入库、条文切块、三态判定、原页核对、测试与手册']]
table_simple(s, Inches(0.95), Inches(1.95), Inches(11.4), rows, [1.8, 3.2, 6.4], header_size=13, body_size=12, row_h=0.66)
add_text(s, Inches(0.95), Inches(4.85), Inches(11.4), Inches(0.4), '已知边界（不掩盖）', size=16, color=ACCENT2, bold=True)
lims = ['扫描件 PDF 不支持，需先做 OCR', '语义检索实为字面 n-gram 向量', '表格还原基于坐标推断，数值解读需人工判断', '当前为单机使用，尚无多用户权限隔离']
yy = Inches(5.3)
for x in lims:
    add_rect(s, Inches(1.0), yy+Inches(0.08), Inches(0.1), Inches(0.1), fill=ACCENT2, shape=MSO_SHAPE.OVAL)
    add_text(s, Inches(1.25), yy, Inches(10.8), Inches(0.35), x, size=13, color=MUTED)
    yy += Inches(0.42)
# 16 结束页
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