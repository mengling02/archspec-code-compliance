# 09 拒答机制
s = prs.slides.add_slide(BLANK)
slide_header(s, '03  怎么实现的', '拒答是一等公民，不是兜底分支', 9)
rows = [['状态', '触发条件', '系统行为'], ['answered', '有条文 + 条件齐备且合法', '给出结论，附条号与原页页码'], ['partial', '有条文但缺条件 / 取值非法', '列出缺哪几项、可选值是什么'], ['gap', '无条文', '列出该查哪本规范，不生成内容']]
table_simple(s, Inches(0.95), Inches(2.0), Inches(11.4), rows, [2.0, 4.4, 5.0], header_size=13, body_size=13, row_h=0.66)
add_text(s, Inches(0.95), Inches(4.65), Inches(11.4), Inches(0.4), '实测缺陷与修复：无关查询曾因助词碎片误命中而给出结论', size=15, color=ACCENT2, bold=True)
card(s, Inches(0.95), Inches(5.15), Inches(5.6), Inches(1.35), '修复前', '「完全无关的词汇」→ overlap=2 → answered（错误）')
card(s, Inches(6.75), Inches(5.15), Inches(5.6), Inches(1.35), '修复后', '过滤助词碎片 → overlap=1 → gap（正确拒答）', accent=ACCENT2)
# 10 原页核对
s = prs.slides.add_slide(BLANK)
slide_header(s, '03  怎么实现的', '原页核对：把页码变成看得见的证据', 10)
add_text(s, Inches(0.95), Inches(1.8), Inches(11.4), Inches(0.5), '此前系统只返回第45页这个数字，用户要自己翻 PDF —— 页码是索引，不是证据。', size=15, color=MUTED)
feats = [('① 渲染', 'PyMuPDF 150dpi 渲染指定页，零新依赖'), ('② 定位', '条号在 PDF 里是 7. 1. 4，按字面搜索永远落空；改用 span 拼接后宽松匹配'), ('③ 高亮', '黄底标出条文位置，可与正文逐字比对'), ('④ 缓存', '按规范+页码+条号缓存，上限512页 FIFO')]
for i, (t, d) in enumerate(feats):
    card(s, Inches(0.95+(i%2)*6.0), Inches(2.5+(i//2)*1.9), Inches(5.7), Inches(1.7), t, d)
add_text(s, Inches(0.95), Inches(6.5), Inches(11.4), Inches(0.4), '这是系统主张从设计口号变成一次点击的关键能力。', size=14, color=ACCENT, bold=True)
# 11 表格与OCR修复
s = prs.slides.add_slide(BLANK)
slide_header(s, '03  怎么实现的', '数据质量：从缺陷驱动的设计修正', 11)
fixes = [('重复导入', 'OCR 把年份拆行导致编号对不上，同一 PDF 导入两次。修：拼接相邻行补全年年份，统一破折号。'), ('章标题污染', '86.6% 的 title 是正文续行，查询连接道命中180条垃圾。修：四层语义校验。'), ('OCR条号丢失', '5.4,2 与 5.3.n 导致条文丢失。修：标点归一、n转11、重复条号递增推断。'), ('表格无框线', 'find_tables 返回 0。修：按 y 聚行、按 x 间距切列，抽出12条结构化附表。')]
for i, (t, d) in enumerate(fixes):
    card(s, Inches(0.95+(i%2)*6.0), Inches(2.0+(i//2)*2.15), Inches(5.7), Inches(1.95), t, d, accent=ACCENT2 if i%2 else ACCENT)
add_text(s, Inches(0.95), Inches(6.55), Inches(11.4), Inches(0.4), '重建后：722 条条文，21 个章节标题全部正确，零重复条号。', size=14, color=ACCENT, bold=True)