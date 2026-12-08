# 12 现场演示流程
s = prs.slides.add_slide(BLANK)
slide_header(s, '04  演示与测试', '现场演示：8 分钟主流程', 12)
rows = [['时间', '动作', '讲解要点'], ['0:00-0:40', '新建项目，录入条件', '条件常驻、自动带入'], ['0:40-1:40', '搜疏散楼梯最小净宽', '双路召回、排序依据'], ['1:40-2:30', '点原页 45', '核心主张：可核对原件'], ['2:30-3:20', '清空条件再判定', 'partial 演示'], ['3:20-4:00', '搜房间太暗', '口语转术语 + gap'], ['4:00-4:40', '搜完全无关的词汇', '拒答演示'], ['4:40-5:30', '加入清单导出 Word', '闭环回流'], ['5:30-8:00', '算法讲解与提问', 'RRF、三态、OCR修复']]
table_simple(s, Inches(0.95), Inches(1.9), Inches(11.4), rows, [1.8, 4.3, 5.3], header_size=12, body_size=11.5, row_h=0.48)
# 13 测试数据
s = prs.slides.add_slide(BLANK)
slide_header(s, '04  演示与测试', '测试结果：356 项通过', 13)
stats = [('356', '单元测试通过'), ('12', '因环境跳过'), ('0', '失败'), ('722', '条文总数'), ('17/17', '正当查询召回'), ('14/17', '无关查询拒答')]
for i, (n, t) in enumerate(stats):
    x = Inches(0.95+(i%3)*4.05); y = Inches(2.0+(i//3)*2.2)
    add_rect(s, x, y, Inches(3.85), Inches(1.85), fill=LIGHT, line=LINE)
    add_text(s, x, y+Inches(0.25), Inches(3.85), Inches(0.8), n, size=34, color=ACCENT, bold=True, align=PP_ALIGN.CENTER)
    add_text(s, x, y+Inches(1.15), Inches(3.85), Inches(0.4), t, size=14, color=MUTED, align=PP_ALIGN.CENTER)
add_text(s, Inches(0.95), Inches(6.65), Inches(11.4), Inches(0.35), '另有检索质量验收 26 例、端到端闭环脚本，均可一条命令重跑', size=13, color=MUTED)
# 14 创新点
s = prs.slides.add_slide(BLANK)
slide_header(s, '05  总结与提问', '四个创新点', 14)
inns = [('① 业务闭环', '三个回流点让系统随使用累积，而非随单次查询归零。'), ('② 拒答一等公民', '三态判定，「不知道」变成可执行待办，而非编造的文字。'), ('③ 条件化判定', '同一问题在不同建筑类型与设施条件下给出不同条文，条件自动带入并标注来源。'), ('④ 给大模型划边界', '模型只做查询侧术语翻译，无权报规范编号，书名永远出自人工核对的映射表。')]
for i, (t, d) in enumerate(inns):
    card(s, Inches(0.95+(i%2)*6.0), Inches(2.0+(i//2)*2.2), Inches(5.7), Inches(1.95), t, d, accent=ACCENT2 if i==1 else ACCENT)