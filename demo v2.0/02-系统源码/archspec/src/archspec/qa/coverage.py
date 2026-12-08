"""规范覆盖领域：回答「这类问题该由哪本规范管」。

为什么需要这张表
----------------
原来的缺口提示只有一句「相关规范正文尚未入库」，用户不知道该补哪本。
实测反馈：「查不到条文 → 提示该查哪本，但根本没提示缺哪本」。
这是真问题 —— 缺口机制的价值全在「具体」，说「缺规范」等于没说。

这张表把「建筑设计的常见问题类型」映射到「对应的规范编号与名称」，
于是缺口可以给出：

    该问题属于「采光与日照」类，应由以下规范规定：
      · GB 50033《建筑采光设计标准》—— 尚未入库
    下载该规范 PDF 后导入即可检索。

仍然不是 AI：表是人工整理的确定性知识，查表结果可复现、可追溯。
AI 联网找书名的可靠性远低于一张经过核对的映射表。

维护约定
--------
· 只收录确实规定该事项的规范，宁缺勿滥 —— 指向错误的规范比不指更糟
· topics 用问题里的常见词，供匹配用
· 一章之内能覆盖的就不用列整本
"""

from __future__ import annotations

from dataclasses import dataclass, field


# 专项核心词：命中即说明问题落在该规范的本行。
#
# 与普通关键词的区别：普通词（楼梯、坡道、混凝土）多本规范都会提到，
# 只能说明「相关」；核心词（防烟、隔声、采光、无障碍）能定位到具体专项。
# 实测「楼梯间防烟」只需命中「防烟」就应推荐 GB 51251，
# 不该被 GB 50352 的「楼梯」「楼梯间」两个泛词压过去。
CORE_TERMS: frozenset[str] = frozenset({
    "防烟", "排烟", "防排烟", "机械排烟", "自然排烟", "加压送风",
    "隔声", "撞击声", "空气声", "噪声", "吸声", "隔音",
    "采光", "采光系数", "窗地比", "窗地面积比", "光气候",
    "保温", "隔热", "热工", "传热", "结露", "热桥", "节能",
    "无障碍", "轮椅", "盲道", "缘石坡道",
    "防火分区", "耐火极限", "防火间距", "消防车道", "安全出口",
    "疏散距离", "疏散宽度", "避难",
})


@dataclass(frozen=True)
class StandardRef:
    """一条「规范能管什么」的记录。"""

    code: str                       # 规范编号，如 GB 50033-2013
    name: str                       # 规范名称
    topics: tuple[str, ...]         # 覆盖的问题关键词
    scope: str = ""                 # 简要说明管哪些内容
    level: str = "国家"
    # 效力状态。推荐一本已废止或部分废止的规范，比不推荐更糟 ——
    # 用户会照着过时条文做设计。实测发现 GB 50016 部分强条已被
    # GB 55037 废止，GB 50763 的强条已被 GB 55019 废止，
    # 但推荐表原先仍把它们放在首位且没有任何提示。
    status: str = "现行"
    status_note: str = ""

    def matches(self, question: str) -> int:
        """问题与本文档的匹配度：命中关键词的加权分。

        为什么加权
        ----------
        实测问题：「窗地面积比」同时命中
            GB 50352 的「窗」（泛词，1 字）
            GB 50033 的「窗地面积比」（专业术语，5 字）
        两者同分，系统分不出哪本更对口。

        修法：按关键词长度加权。术语越长越具体，区分度越高 ——
        「窗地面积比」比「窗」可靠得多。这是 IDF 思路的简化版：
        越少见的词越能定位文档。
        """
        if not question:
            return 0

        score = 0
        for t in self.topics:
            if t not in question:
                continue
            score += len(t)
            # 专项词加权：能定义一本规范「管哪一摊」的核心词。
            #
            # 实测问题：「楼梯间防烟」原先把 GB 50352 排第一，
            # 因为它命中「楼梯」+「楼梯间」（2 个泛词共 5 分），
            # 而 GB 51251 只命中「防烟」（2 分）—— 但后者才是防排烟专项。
            #
            # 按词长加权重仍不足以区分：泛词多命中几次就把专项压下去了。
            # 这里再给专项词一个倍数，让「问什么专项就推荐什么规范」成立。
            if t in CORE_TERMS:
                score += len(t) * 2

        # 效力状态降权：推荐一本已被替代的规范排第一，比没有推荐更糟 ——
        # 用户会照着已被废止的强条做设计。
        #
        # 实测问题：「无障碍坡道坡度」原先 GB 50763-2012 排第一（16 分），
        # 只因它的关键词表里多了个「无障碍坡道」，命中数比
        # GB 55019-2021（11 分）多。但后者才是现行全文强制规范，
        # 前者强条已被它废止。命中数不该压过效力状态。
        if self.status != "现行":
            score = score * 6 // 10        # 降为六成，仍可作参考但不排首位
        return score


# ---------------------------------------------------------------- 知识表
# 覆盖民用建筑设计的主要专项规范。按「专项 → 规范」组织，
# 与 condition domain（判定需要哪些证据）是两回事：
#   domain  回答「要判这个结论需要哪些条件」
#   standard 回答「这个结论由哪本规范规定」
STANDARDS: tuple[StandardRef, ...] = (
    # ---- 已入库的（可检索）----------------------------------------
    StandardRef(
        "GB 50352-2019", "民用建筑设计统一标准",
        ("层高", "净高", "楼梯", "踏步", "走道", "建筑高度",
         "层数", "地下室", "门窗", "窗台", "门洞", "疏散", "梯段",
         # 补充：民用建筑通用设计要求，实测常被问到的条目
         "开间", "进深", "层数计算", "建筑分类", "栏杆", "阳台",
         "楼梯宽度", "楼梯间", "电梯厅", "候梯厅", "前室"),
        "建筑设计通用要求：层高净高、楼梯走道、门窗、建筑高度与层数",
    ),
    StandardRef(
        "GB 55031-2022", "民用建筑通用规范",
        ("民用建筑", "建筑空间", "建筑面积", "建筑高度", "建筑分类",
         "层高", "净高", "楼梯", "栏杆", "电梯", "无障碍设施",
         "停车", "车库", "公共建筑", "住宅建筑"),
        "全文强制性：建筑规模、布局、功能、性能的底线要求",
    ),
    StandardRef(
        "GB 55037-2022", "建筑防火通用规范",
        ("防火", "耐火", "火灾", "消防", "疏散", "安全出口",
         "防火分区", "防火间距", "消防车道", "救援场地",
         "防火分隔", "耐火极限", "燃烧性能", "装修材料",
         "疏散距离", "疏散宽度", "避难", "消防电梯"),
        "全文强制性：防火与疏散的底线要求（替代 GB 50016 的强条部分）",
    ),
    StandardRef(
        "GB 55019-2021", "建筑与市政工程无障碍通用规范",
        ("无障碍", "坡道", "轮椅", "盲道", "扶手", "无障碍卫生间",
         "无障碍电梯", "无障碍住房", "无障碍通道", "缘石坡道",
         "无障碍停车位", "低位服务设施", "无障碍标识",
         "轮椅回转", "通行净宽"),
        "全文强制性：无障碍通行与服务设施的底线要求（替代 GB 50763 的强条部分）",
    ),

    # ---- 未入库的（缺口提示用）------------------------------------
    StandardRef(
        "GB 50016-2014", "建筑设计防火规范",
        ("防火", "耐火", "疏散", "安全出口", "防火分区", "消防", "灭火",
         "火灾", "楼梯间", "前室", "间距", "消防车道",
         "厂房", "仓库", "甲类", "乙类", "丙类", "防爆"),
        "防火分区、耐火等级、安全疏散、消防设施的详细规定",
        status="部分强条已废止",
        status_note="部分强制性条文已被 GB 55037-2022 废止，现行版本应查通用规范",
    ),
    StandardRef(
        "GB 50033-2013", "建筑采光设计标准",
        ("采光", "窗地比", "窗地面积比", "采光系数", "光气候", "日照",
         "进深", "太暗", "发暗", "光线差", "光线不足", "不够亮",
         # 补充口语与相关术语
         "自然采光", "天然采光", "侧窗", "天窗", "采光窗",
         "采光等级", "照度", "眩光", "遮阳",
         # 更多真实口语（设计人常这么问）
         #
         # 只收有区分度的说法。实测「黑色外墙」因含单字「黑」被误推给采光标准，
         # 「走廊照明」因「照明」被误推 —— 采光与照明是两回事（天然光 vs 人工光）。
         # 因此不收「黑」「亮」「照明」「灯光」这类单字/近义泛词。
         "很暗", "好暗", "昏暗", "太黑了", "看不见", "没阳光",
         "阳光不足", "没有阳光", "光线", "看不清", "看不清楚"),
        "采光系数、窗地面积比、光气候分区",
    ),
    StandardRef(
        "GB 50176-2016", "民用建筑热工设计规范",
        ("保温", "隔热", "热工", "传热", "结露", "热桥", "节能",
         # 补充
         "围护结构", "外墙保温", "屋面保温", "传热系数", "热阻",
         "冷凝", "防潮", "体形系数", "窗墙比", "冬季保温", "夏季隔热",
         "采暖", "空调"),
        "围护结构保温隔热、防潮、传热系数",
    ),
    StandardRef(
        "GB 50118-2010", "民用建筑隔声设计规范",
        ("隔声", "噪声", "声压级", "撞击声", "吸声", "隔墙", "隔音",
         "太吵", "吵", "脚步声", "楼板上",
         # 补充
         "空气声", "分户墙", "楼板隔声", "允许噪声", "背景噪声",
         "隔声量", "降噪", "消声", "混响", "声响", "音响"),
        "空气声隔声、撞击声隔声、室内允许噪声级",
    ),
    StandardRef(
        "GB 50763-2012", "无障碍设计规范",
        ("无障碍", "坡道", "盲道", "轮椅席", "无障碍住房",
         "无障碍坡道", "无障碍入口"),
        "无障碍设施的具体尺寸与做法（详细做法，强条部分已由 GB 55019 替代）",
        status="部分强条已被替代",
        status_note="强制性条文已被 GB 55019-2021 废止，具体做法仍可参考",
    ),
    StandardRef(
        "GB 50067-2014", "汽车库、修车库、停车场设计防火规范",
        ("车库", "汽车库", "停车场", "修车库", "地下车库",
         # 补充
         "车库防火", "车库疏散", "车库分区", "汽车坡道", "车库出口"),
        "汽车库防火分区、疏散、消防设施",
    ),
    StandardRef(
        "GB 50368-2005", "住宅建筑规范",
        ("住宅", "套型", "卧室", "起居室", "厨房", "卫生间", "阳台", "电梯",
         # 补充
         "住宅层高", "住宅净高", "户门", "楼道", "住宅楼梯", "住户"),
        "住宅套内空间、共用部分、设备",
    ),
    StandardRef(
        "GB 50099-2011", "中小学校设计规范",
        ("中小学", "教室", "学校", "操场", "教学用房",
         # 补充
         "普通教室", "实验室", "小学", "中学", "课桌", "黑板",
         "教室净高", "教室面积", "学校楼梯", "校园"),
        "中小学校教学用房、场地、安全",
    ),
    StandardRef(
        "JGJ 100-2015", "车库建筑设计规范",
        ("车库", "停车位", "坡道", "车库出入口", "地下车库", "车位", "停车",
         # 补充
         "车库净高", "车库层高", "汽车坡道", "车库柱距", "车库通道",
         "无障碍车位", "充电桩"),
        "车库建筑设计的尺寸、坡道、出入口",
    ),
    StandardRef(
        "JGJ 39-2016", "托儿所、幼儿园建筑设计规范",
        ("托儿所", "幼儿园", "幼儿", "活动室", "寝室", "乳儿",
         # 补充
         "幼儿园层高", "幼儿卫生间", "活动场地", "托幼", "幼儿园楼梯",
         "幼儿园净高", "游戏场地"),
        "托幼建筑的规模、用地、活动室与寝室、安全疏散",
    ),
    StandardRef(
        "GB 51251-2017", "建筑防烟排烟系统技术标准",
        ("防烟", "排烟", "自然通风", "机械加压", "排烟口",
         # 补充
         "防烟楼梯间", "排烟窗", "机械排烟", "加压送风", "送风口",
         "排烟量", "防烟分区", "挡烟垂壁", "自然排烟", "排烟风机",
         "防排烟"),
        "防烟分区、自然排烟、机械排烟",
    ),
)


def _dedupe(refs: list[StandardRef]) -> list[StandardRef]:
    seen: set[str] = set()
    out: list[StandardRef] = []
    for r in refs:
        if r.code in seen:
            continue
        seen.add(r.code)
        out.append(r)
    return out


@dataclass
class Coverage:
    """一次「该查哪本」查询的结果。"""

    question: str
    candidates: list[StandardRef] = field(default_factory=list)
    in_library: list[str] = field(default_factory=list)      # 已入库的编号
    not_in_library: list[StandardRef] = field(default_factory=list)
    # 题录已登记但正文未入库的编号。这两者的下一步动作不同：
    # 前者只要导入 PDF，后者连题录都还没有。
    registered: set[str] = field(default_factory=set)
    # 真正让推荐成立的补充词，以及它来自哪条路径（offline / llm / confirmed）。
    # 界面上要能说清「凭什么推荐这本」，否则用户只能选择相信。
    matched_by: list[str] = field(default_factory=list)
    term_source: str = ""

    @property
    def has_suggestion(self) -> bool:
        return bool(self.candidates)

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "candidates": [
                {"code": r.code, "name": r.name, "scope": r.scope,
                 "level": r.level, "in_library": r.code in self.in_library,
                 "registered": r.code in self.registered,
                 "status": r.status, "status_note": r.status_note}
                for r in self.candidates
            ],
            "missing": [
                {"code": r.code, "name": r.name, "scope": r.scope,
                 "registered": r.code in self.registered,
                 # 效力状态：推荐一本部分废止的规范必须提示，
                 # 否则用户会照着过时条文做设计
                 "status": r.status, "status_note": r.status_note}
                for r in self.not_in_library
            ],
            "matched_by": list(self.matched_by),
            "term_source": self.term_source,
        }


def suggest_standards(
    question: str,
    library_codes: set[str] | None = None,
    *,
    limit: int = 3,
    registered_codes: set[str] | None = None,
) -> Coverage:
    """按问题推荐应查的规范。

    参数
        question: 用户问题
        library_codes: 已入库（content_status=ready）的规范编号集合
        limit: 最多返回几条
        registered_codes: 库里登记过的全部编号（含仅题录的）

    返回
        Coverage，区分三档：有正文可检索 / 有题录待补正文 / 库里完全没有。
        分这么细是因为下一步动作完全不同 —— 第一档是换关键词，
        第二档只要导入 PDF，第三档得先确认归口哪本。
    """
    library_codes = library_codes or set()
    registered_codes = registered_codes or library_codes

    scored: list[tuple[int, StandardRef]] = []
    for ref in STANDARDS:
        score = ref.matches(question)
        if score > 0:
            scored.append((score, ref))

    # 命中多的优先；同分时已入库的优先（它对用户更有用）
    scored.sort(key=lambda x: (-x[0], x[1].code not in library_codes))

    candidates = _dedupe([r for _, r in scored])[:limit]
    not_in = [r for r in candidates if r.code not in library_codes]

    return Coverage(
        question=question,
        candidates=candidates,
        in_library=[r.code for r in candidates if r.code in library_codes],
        not_in_library=not_in,
        registered={r.code for r in not_in if r.code in registered_codes},
    )


def describe(coverage: Coverage) -> list[str]:
    """把覆盖情况转成给用户看的行动建议。

    分别处理两种缺口，因为下一步动作不同：
      · 正文未入库 -> 去下载 PDF 导入
      · 正文已入库但没命中 -> 换关键词或查条号
    """
    if not coverage.has_suggestion:
        return [
            "调整关键词后重新检索，或改用条号直接定位",
            "若确认该事项有规范规定，可在「规范库」登记题录后导入正文",
        ]

    actions: list[str] = []
    pending = [r for r in coverage.not_in_library if r.code in coverage.registered]
    unknown = [r for r in coverage.not_in_library if r.code not in coverage.registered]

    if pending:
        names = "、".join(f"{r.code}《{r.name}》" for r in pending)
        actions.append(
            f"该问题应由 {names} 规定 —— 题录已登记，导入官方 PDF 正文后即可检索"
        )
    if unknown:
        names = "、".join(f"{r.code}《{r.name}》" for r in unknown)
        actions.append(
            f"该问题可能由 {names} 规定，但库内连题录都没有 —— "
            "先确认归口，再下载 PDF 导入"
        )
    if coverage.in_library:
        codes = "、".join(coverage.in_library)
        actions.append(
            f"{codes} 已入库但本次未命中，建议换关键词或直接按条号检索"
        )
    return actions
