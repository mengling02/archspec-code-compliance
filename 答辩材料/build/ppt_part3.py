
# 06 功能清单
s = prs.slides.add_slide(BLANK)
slide_header(s, '02  做了什么功能', '七组功能 · 33 个接口', 6)
rows = [['功能组', '核心内容', '对应接口'], ['项目与条件', '项目增删查改、条件自动带入、条件预设复用', '9 个'], ['规范库', '题录登记、PDF解析入库、强条识别、表格还原', '5 个'], ['检索与理解', '三入口检索、双路召回、口语转术语、条号置顶', '4 个'], ['判定与核对', '三态判定、缺口推荐、原页渲染高亮、条文对照', '9 个'], ['闭环与报告', '核查清单、缺口待办、Word/PDF 导出', '6 个']]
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
algos = [('二元切词', '相邻两字成词，不产单字；过滤助词碎片，保住拒答'), ('BM25', 'k1=1.5, b=0.75；25组网格搜索验证默认值'), ('向量召回', '字符 n-gram 的 TF-IDF 余弦相似度'), ('RRF融合', 'k=60，只用排名位次，免疫分数尺度差异'), ('相关度门槛', '命中实词≥2 或 覆盖率≥0.6'), ('三态判定', 'answered / partial / gap')]
for i, (t, d) in enumerate(algos):
    card(s, Inches(0.95+(i%3)*4.05), Inches(1.95+(i//3)*2.25), Inches(3.85), Inches(2.0), t, d)
add_text(s, Inches(0.95), Inches(6.6), Inches(11.4), Inches(0.4), '关键否决：单字切词（摧毁拒答）、加权求和（尺度不一）、预训练句向量（复现门槛高）', size=12, color=ACCENT2)