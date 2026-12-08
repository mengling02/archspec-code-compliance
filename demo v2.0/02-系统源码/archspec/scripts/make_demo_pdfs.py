"""生成演示用规范 PDF。

为什么自己生成而不是下载
------------------------
1. 网络受限时无法稳定获取官方 PDF（实测 GitHub/部分站点间歇性失败）
2. 演示与测试需要**确定内容**，才能断言「查某条应命中第几页」
3. 便于构造边界情形（编号变体、附注、附表）来验证切块鲁棒性

条文内容依据公开的建筑设计规范条文改写整理，用于教学演示；
正式使用时应当导入官方发布的规范原件，本脚本产出仅供课程设计演示与测试。

生成三份：
  GB 50352 民用建筑设计统一标准（节选）—— 疏散、楼梯、层高
  GB 50016 建筑设计防火规范（节选）    —— 防火分区、疏散距离
  GB 55019 建筑与市政工程无障碍通用规范（节选）—— 坡道、出入口
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

FONT_PATH = r"C:\Windows\Fonts\simsun.ttc"

# 每份 = (文件名, 标题行, 章节列表)
# 章节 = (章节标题, [(条号, 正文, [附注...])])
DOCUMENTS = [
    (
        "GB50352-民用建筑设计统一标准-节选.pdf",
        [
            "中华人民共和国国家标准",
            "民用建筑设计统一标准",
            "GB 50352-2019",
            "（课程设计演示节选）",
        ],
        [
            ("5 安全疏散", [
                ("5.5.2", "疏散楼梯的净宽度不应小于 1.10m。楼梯净宽度应按梯段净宽计算，"
                          "有扶手时按扶手内侧计算。", []),
                ("5.5.3", "疏散走道的最小净宽度不应小于 1.10m。疏散走道的净宽度应按"
                          "其通过人数计算确定。", []),
                ("5.5.4", "楼梯梯段净宽应按本条规定计算。住宅建筑中，一边设有栏杆的"
                          "梯段净宽不应小于 1.00m。", ["注：梯段净宽系指墙面至扶手中心线"
                                                      "之间的水平距离。"]),
                ("5.5.7", "建筑内的疏散门应向疏散方向开启。人员密集场所的疏散门不得"
                          "采用推拉门、卷帘门、转门、折叠门。", []),
            ]),
            ("6 层高与净高", [
                ("6.1.1", "住宅建筑的层高不宜大于 3.30m。卧室、起居室的室内净高"
                          "不应低于 2.40m。", []),
                ("6.1.2", "办公建筑的室内净高不应低于 2.60m。设集中空调时，净高"
                          "不应低于 2.40m。", ["注：局部净高可按实际使用要求确定。"]),
                ("6.1.3", "地下室、半地下室的净高不应低于 2.00m。", []),
            ]),
        ],
    ),
    (
        "GB50016-建筑设计防火规范-节选.pdf",
        [
            "中华人民共和国国家标准",
            "建筑设计防火规范",
            "GB 50016-2014（2018年版）",
            "（课程设计演示节选）",
        ],
        [
            ("5 民用建筑", [
                ("5.1.1", "民用建筑应根据其建筑高度和层数分为单层、多层、高层民用建筑。"
                          "建筑高度大于 27m 的住宅建筑和建筑高度大于 24m 的非单层"
                          "公共建筑为高层建筑。", []),
                ("5.3.1", "一、二级耐火等级建筑内的疏散走道，其净宽度不应小于 1.10m。"
                          "三级耐火等级时不应小于 1.20m。", []),
                ("5.3.2", "建筑内每个防火分区或一个防火分区的每个楼层，其安全出口的"
                          "数量应经计算确定，且不应少于 2 个。", ["注：符合条件的建筑"
                                                                  "可设置 1 个安全出口。"]),
            ]),
            ("6 防火分区与耐火等级", [
                ("6.1.1", "一、二级耐火等级的多层民用建筑，每个防火分区的最大允许"
                          "建筑面积为 2500 平方米。", []),
                ("6.1.2", "设置自动灭火系统时，每个防火分区的最大允许建筑面积可增加"
                          "一倍。", []),
                ("6.2.1", "建筑的耐火等级应根据其使用性质、重要性及火灾危险性确定。"
                          "一类高层建筑的耐火等级不应低于一级。", []),
            ]),
        ],
    ),
    (
        "GB55019-建筑与市政工程无障碍通用规范-节选.pdf",
        [
            "中华人民共和国国家标准",
            "建筑与市政工程无障碍通用规范",
            "GB 55019-2021",
            "（课程设计演示节选）",
        ],
        [
            ("2 无障碍通行设施", [
                ("2.1.1", "无障碍坡道的坡度不应大于 1/12。当坡道高度不大于 0.30m 时，"
                          "坡度可不受此限，但不应大于 1/8。", []),
                ("2.1.2", "无障碍坡道的净宽度不应小于 1.20m。坡道高度每升高 0.75m "
                          "应设置休息平台，平台深度不应小于 1.50m。", []),
                ("2.1.3", "无障碍坡道两侧应设置扶手，扶手高度宜为 0.85m。", []),
            ]),
            ("3 无障碍出入口", [
                ("3.1.1", "无障碍出入口的净宽度不应小于 1.20m。出入口处有台阶时应"
                          "设置无障碍坡道或升降设施。", []),
                ("3.1.2", "无障碍出入口的门应采用横执把手，门扇内侧应设置高 0.35m "
                          "的防撞护板。", ["注：自动门不受此限。"]),
            ]),
        ],
    ),
]


def build_pdf(out_path: Path, header: list[str], sections, font_path: str = FONT_PATH) -> dict:
    """把章节结构渲染为 PDF，返回统计。

    排版刻意模仿规范正文：章节小标题、条号 + 条文、附注单独成段。
    这样切块算法面对的就是真实版式结构，而非理想化输入。
    """
    doc = pymupdf.open()
    clause_count = 0

    # 封面页
    page = doc.new_page(width=595, height=842)   # A4
    y = 220
    for i, line in enumerate(header):
        size = 20 if i == 1 else 13
        page.insert_text((70, y), line, fontsize=size,
                         fontname="china-s", fontfile=font_path)
        y += 42 if i == 1 else 30

    # 正文页
    page = doc.new_page(width=595, height=842)
    y = 80
    line_height = 22
    margin_bottom = 780

    def newline_if_needed(page_obj, y_pos, need=40):
        """空间不足时翻页，返回 (page, y)。"""
        if y_pos + need > margin_bottom:
            return doc.new_page(width=595, height=842), 80
        return page_obj, y_pos

    for title, clauses in sections:
        page, y = newline_if_needed(page, y, need=70)
        # 章节标题
        page.insert_text((70, y), title, fontsize=14,
                         fontname="china-s", fontfile=font_path)
        y += line_height + 6

        for no, body, annexes in clauses:
            clause_count += 1
            text = f"{no} {body}"
            # 按字符数折行（中文每行约 26 字，A4 宽度 70~525）
            for i in range(0, len(text), 26):
                page, y = newline_if_needed(page, y)
                page.insert_text((70, y), text[i:i + 26], fontsize=11,
                                 fontname="china-s", fontfile=font_path)
                y += line_height
            for note in annexes:
                for i in range(0, len(note), 26):
                    page, y = newline_if_needed(page, y)
                    page.insert_text((84, y), note[i:i + 26], fontsize=9,
                                     fontname="china-s", fontfile=font_path)
                    y += line_height - 4
            y += 6

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    pages = doc.page_count
    doc.close()
    return {"path": str(out_path), "pages": pages, "clauses": clause_count}


def main(out_dir: str = "data/standards") -> None:
    target = Path(out_dir)
    results = []
    for filename, header, sections in DOCUMENTS:
        results.append(build_pdf(target / filename, header, sections))
    for r in results:
        print(f"生成 {r['path']}  页数={r['pages']}  条文={r['clauses']}")


if __name__ == "__main__":
    main()
