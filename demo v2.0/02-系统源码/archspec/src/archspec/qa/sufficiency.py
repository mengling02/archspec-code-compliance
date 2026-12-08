"""证据充分性判定：把「拒答」变成一条可执行的规则。

设计动机
--------
生成式方案的通病是「尽力作答」：检索结果为空或不足时，模型仍会产出
一段通顺文字。在合规核对这类容错率极低的场景中，一段无法核实出处的
答案，危害甚于「查不到」。

因此本模块显式建模三种状态：
    ANSWERED  证据齐备，可以给结论
    PARTIAL   检索到条文，但项目条件不全 —— 列出缺什么条件
    GAP       检索不到条文 —— 列出去哪补正文

核心是把「不知道」转化为可执行的待办，而不是一段编造的文字。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Verdict(str, Enum):
    """判定结论。"""

    ANSWERED = "answered"   # 证据齐备
    PARTIAL = "partial"     # 条文有，条件缺
    GAP = "gap"             # 条文缺


@dataclass(frozen=True)
class EvidenceField:
    """条件域中的一个证据项。"""

    key: str            # 程序用标识
    label: str          # 界面显示名
    hint: str = ""      # 提示：为什么需要这一项
    options: tuple[str, ...] = ()   # 可选值；空表示自由填写
    # 自动回填来源：对应 Project 表里的字段名。
    # 有了这一项，项目已录入的信息就不需要用户重填一遍。
    source: str = ""


@dataclass(frozen=True)
class ConditionDomain:
    """条件域：一类问题及其所需证据。

    同一句提问在不同条件下答案不同，因此每个问题先归入一个条件域，
    再由该域声明「回答它至少需要哪几类证据」。
    """

    key: str
    name: str
    description: str
    keywords: tuple[str, ...]          # 用于把问题映射到本域
    fields: tuple[EvidenceField, ...]  # 必需证据项

    def missing(self, provided: dict[str, str]) -> list[EvidenceField]:
        """返回尚未提供的证据项。

        两条判据缺一不可：
          ① 非空 —— 空字符串视为未提供
          ② 合法 —— 有 options 时，值必须落在选项内

        为什么必须校验合法性（BUG-05）
        ------------------------------
        早期只判空。实测传入
            {building_use:'火星建筑', fire_rating:'超一级',
             position:'天上', sprinkler:'看情况'}
        系统照样输出「4 项条件齐备，可据此给出结论」。

        这比缺条件更危险：缺条件时系统说 partial，用户知道要补；
        条件非法时系统说 answered，用户以为结论成立，
        而结论是建立在「天上」「超一级」这种不存在的取值上的。
        合规场景里，错的结论比没有结论更糟 —— 这与系统「指不出出处
        就不下结论」的主张是同一条原则。

        对自由填写字段（options 为空）不做取值限制，只要求非空。
        """
        result = []
        for f in self.fields:
            value = (provided.get(f.key) or "").strip()
            if not value:
                result.append(f)
                continue
            # 有固定选项的字段：必须落在选项内
            if f.options and value not in f.options:
                result.append(f)
        return result

    def invalid(self, provided: dict[str, str]) -> list[tuple[EvidenceField, str]]:
        """返回「填了但值非法」的证据项及原因。

        与 missing 分开，是因为两者对用户的提示不同：
          · missing  -> 「请补充 X」
          · invalid  -> 「X 的取值『火星建筑』无效，可选：办公建筑/居住建筑/…」
        合并成一个列表会让界面只能给出含糊的「条件不全」。
        """
        out: list[tuple[EvidenceField, str]] = []
        for f in self.fields:
            value = (provided.get(f.key) or "").strip()
            if not value:
                continue
            if f.options and value not in f.options:
                out.append((f, value))
        return out


@dataclass
class Judgment:
    """一次判定的结果。"""

    verdict: Verdict
    domain: ConditionDomain | None
    missing_fields: list[EvidenceField] = field(default_factory=list)
    matched_clauses: int = 0
    message: str = ""
    next_actions: list[str] = field(default_factory=list)

    @property
    def can_conclude(self) -> bool:
        return self.verdict is Verdict.ANSWERED

    def to_dict(self) -> dict:
        return {
            "verdict": self.verdict.value,
            "domain": self.domain.key if self.domain else None,
            "domain_name": self.domain.name if self.domain else None,
            "missing_fields": [
                {"key": f.key, "label": f.label, "hint": f.hint, "options": list(f.options)}
                for f in self.missing_fields
            ],
            "matched_clauses": self.matched_clauses,
            "message": self.message,
            "next_actions": self.next_actions,
            "can_conclude": self.can_conclude,
        }


# ---------------------------------------------------------------- 条件域定义
DOMAINS: tuple[ConditionDomain, ...] = (
    ConditionDomain(
        key="evacuation",
        name="安全疏散与楼梯",
        description="疏散楼梯净宽、疏散距离、出口数量等防火疏散要求",
        keywords=(
              "疏散", "楼梯", "净宽", "出口", "安全出口", "疏散距离", "梯段",
              # 补充：真实问法里常出现的相关说法
              "疏散走道", "疏散门", "疏散宽度", "楼梯间", "前室",
              "防火分区", "避难", "消防电梯", "避难层", "避难间",
              "室外楼梯", "剪刀楼梯", "封闭楼梯间", "防烟楼梯间",
              "袋形走道", "安全疏散", "逃生", "避险"),
        fields=(
            # 建筑用途直接取自项目的「建筑类型」，无需重填
            EvidenceField("building_use", "建筑用途", "办公与居住的疏散要求取值不同",
                          ("办公建筑", "居住建筑", "商业建筑", "教育建筑"),
                          source="building_type"),
            # 耐火等级取自项目，同一栋楼不会变
            EvidenceField("fire_rating", "耐火等级", "不同耐火等级对应不同宽度下限",
                          ("一级", "二级", "三级", "四级"),
                          source="fire_rating"),
            # 地上或地下无法从项目推导：同一项目可能两者都有，
            # 取决于问的是哪一部楼梯，必须由用户指明
            EvidenceField("position", "地上或地下", "地上与地下的取值规则不同",
                          ("地上", "地下")),
            # 自动灭火系统取自项目
            EvidenceField("sprinkler", "自动灭火系统", "设有自动灭火系统时可折减",
                          ("设有", "未设"),
                          source="sprinkler"),
        ),
    ),
    ConditionDomain(
        key="daylight",
        name="日照与采光",
        description="日照间距、采光系数、窗地面积比等采光要求",
        keywords=(
              "日照", "采光", "间距", "窗地比", "光气候", "日照标准",
              # 补充：术语与口语。太暗类说法在 coverage 表里也有，
              # 但那管「推荐哪本规范」，这里管「要填哪些条件」，需各自维护。
              "窗地面积比", "采光系数", "大寒", "冬至", "日照时数",
              "日照间距", "建筑间距", "自然采光", "天然采光",
              "太暗", "发暗", "很暗", "好暗", "昏暗", "光线不足",
              "光线差", "阳光", "遮阳", "采光窗"),
        fields=(
            EvidenceField("room_use", "房间功能", "住宅与公建的采光要求不同",
                          ("住宅卧室", "住宅起居室", "普通办公室", "教室")),
            EvidenceField("lighting_mode", "采光方式", "侧窗采光与天窗采光的计算不同",
                          ("侧面采光", "顶部采光", "混合采光")),
            # 光气候区可由项目所在城市推断（见 city_to_climate_zone）
            EvidenceField("climate_zone", "光气候区", "不同光气候区采光系数标准值不同",
                          ("Ⅰ区", "Ⅱ区", "Ⅲ区", "Ⅳ区", "Ⅴ区"),
                          source="city"),
            EvidenceField("building_pair", "双方建筑性质", "间距按双方性质与高度共同确定",
                          ("住宅对住宅", "住宅对公建", "公建对公建")),
            # 第 5 项：相对布置方式（《贵阳市城市规划管理技术规定》第 10 条
            # 明确区分「平行相对布置」与「遮挡计算」两种情形）。
            # 开题报告写「日照条件域五项（含相对布置）」，而代码长期只有 4 项，
            # 报告与实现不一致 —— 补齐此项使判定口径与报告一致。
            # 该项无可靠的项目字段可自动带入，必须由用户指明。
            EvidenceField("layout", "相对布置", "平行相对与侧向遮挡的间距算法不同",
                          ("平行相对", "侧向遮挡", "垂直布置", "不确定")),
        ),
    ),
    ConditionDomain(
        key="barrier_free",
        name="无障碍",
        description="无障碍坡道、出入口、通道的尺寸与设施要求",
        # 「坡道」是歧义词：车库坡道、无障碍坡道都叫坡道。
        # 只留「无障碍坡道」这类明确组合，避免把车库问题误判为无障碍问题。
        keywords=(
            "无障碍", "轮椅", "盲道", "无障碍入口", "无障碍坡道",
            "无障碍卫生间", "无障碍电梯", "扶手",
            # 补充：真实问法里的相关说法
            "缘石坡道", "无障碍通道", "无障碍住房", "无障碍停车位",
            "轮椅回转", "低位服务设施", "无障碍标识", "辅助器具",
            "残疾人", "老年人", "行动不便", "盲文", "语音提示",
            "无障碍设施", "轮椅坡道"),
        fields=(
            EvidenceField("facility", "设施类型", "坡道与出入口的限值不同",
                          ("无障碍坡道", "无障碍出入口", "无障碍通道", "无障碍卫生间")),
            EvidenceField("location", "设置位置", "室内外的坡度与宽度要求不同",
                          ("室内", "室外")),
        ),
    ),
    ConditionDomain(
        key="garage",
        name="车库与停车",
        description="汽车库出入口、坡道、车位尺寸与防火要求",
        keywords=(
              "车库", "汽车库", "停车", "车位", "停车场", "修车库",
              # 补充
              "地下车库", "汽车坡道", "车库出入口", "车库净高",
              "车库层高", "车位尺寸", "充电桩", "机械车库",
              "非机动车", "自行车库", "车库防火", "车库疏散"),
        fields=(
            EvidenceField("garage_type", "车库形式", "地下与地上车库的限值不同",
                          ("地下车库", "地上车库", "半地下车库", "机械式车库")),
            EvidenceField("garage_size", "车库规模", "不同规模对应不同要求",
                          ("Ⅰ类", "Ⅱ类", "Ⅲ类", "Ⅳ类")),
        ),
    ),
)


def find_domain(question: str) -> ConditionDomain | None:
    """把问题映射到条件域。

    按关键词命中数取最高分；全不命中返回 None（视为一般检索，
    不做条件判定，避免误判）。

    同分时优先更「具体」的域：车库问题里也可能出现「坡道」，
    但「车库」这个关键词只属于车库域，命中它就不该判成无障碍。
    具体度用命中关键词的总长度近似——越长越具体。
    """
    if not question:
        return None
    best: ConditionDomain | None = None
    best_key = (0, 0)
    for domain in DOMAINS:
        hits = [kw for kw in domain.keywords if kw in question]
        if not hits:
            continue
        score = len(hits)
        specificity = sum(len(kw) for kw in hits)
        key = (score, specificity)
        if key > best_key:
            best = domain
            best_key = key
    return best


def judge(
    question: str,
    conditions: dict[str, str],
    matched_clause_count: int,
    *,
    domain: ConditionDomain | None = None,
    extra_actions: list[str] | None = None,
) -> Judgment:
    """对一次问答做充分性判定。

    参数
        question: 用户问题
        conditions: 已提供的条件（键为 EvidenceField.key）
        matched_clause_count: 本次检索命中的条文数
        domain: 显式指定条件域；为 None 时按问题自动识别
        extra_actions: 缺口时的具体建议（如「应由 GB 50033 规定」）。
                       由服务层按规范库现状生成；为空时退回通用建议。

    返回
        Judgment，明确属于 answered / partial / gap 三者之一。
    """
    domain = domain or find_domain(question)

    # ---- 情况一：完全没有检索到条文
    if matched_clause_count <= 0:
        # 尽量指出「该查哪本」，而不是只说「没查到」。
        # 具体建议由调用方传入（服务层会带上规范库现状）；
        # 未传入时退回通用建议，保证本函数可独立使用。
        actions = list(extra_actions) if extra_actions else [
            "确认该规范的正文是否已入库（规范库页面可查看收录状态）",
            "调整关键词后重新检索，或改用条号直接定位",
        ]
        return Judgment(
            verdict=Verdict.GAP,
            domain=domain,
            matched_clauses=0,
            message=(
                "未检索到可支撑结论的条文，本次不给出结论。"
                "这通常意味着相关规范正文尚未入库，而非该问题无规定。"
            ),
            next_actions=actions,
        )

    # ---- 情况二：有条文，但无条件域（一般性检索，不判定适用性）
    if domain is None:
        return Judgment(
            verdict=Verdict.ANSWERED,
            domain=None,
            matched_clauses=matched_clause_count,
            message=(
                f"检索到 {matched_clause_count} 条相关条文。"
                "该问题未归入特定条件域，以下条文供参考，适用性需结合项目判断。"
            ),
            next_actions=["打开原页核对条文原文与页码"],
        )

    # ---- 情况三：有条文，条件不全或取值非法
    #
    # 非法取值按「未提供」处理，并单独给出可选项 —— 因为「填了但填错」
    # 与「没填」的下一步动作不同：前者要改，后者要补。
    # 早期只判空，非法值被当成有效证据，系统会输出
    # 「4 项条件齐备，可据此给出结论」（BUG-05）。
    missing = domain.missing(conditions)
    invalid_pairs = domain.invalid(conditions)

    if missing:
        # 非法项单独说明，避免用户以为只要补空的那几项
        invalid_hint = ""
        if invalid_pairs:
            parts = [
                f"{f.label}「{val}」无效（可选：{'/'.join(f.options)}）"
                for f, val in invalid_pairs
            ]
            invalid_hint = "另有取值无效：" + "；".join(parts) + "。"

        actions = [f"补充条件：{f.label}" for f in missing]
        for f, val in invalid_pairs:
            actions.append(
                f"修正条件：{f.label} 当前为「{val}」，可选 {'/'.join(f.options)}"
            )

        return Judgment(
            verdict=Verdict.PARTIAL,
            domain=domain,
            missing_fields=missing,
            matched_clauses=matched_clause_count,
            message=(
                f"已检索到 {matched_clause_count} 条相关条文，但缺少 {len(missing)} 项"
                f"判定条件，暂不给出结论。同一句问题在「{domain.name}」下的答案随条件变化，"
                f"补充后即可给出对应结论。{invalid_hint}"
            ),
            next_actions=actions,
        )

    # ---- 情况四：条文齐、条件齐
    return Judgment(
        verdict=Verdict.ANSWERED,
        domain=domain,
        matched_clauses=matched_clause_count,
        message=(
            f"已检索到 {matched_clause_count} 条相关条文，"
            f"且「{domain.name}」所需的 {len(domain.fields)} 项条件齐备，可据此给出结论。"
        ),
        next_actions=["打开原页核对条文原文与页码", "将确认的条文加入核查清单"],
    )


def domain_dicts() -> list[dict]:
    """导出条件域定义，供前端渲染条件输入区。"""
    return [
        {
            "key": d.key,
            "name": d.name,
            "description": d.description,
            "keywords": list(d.keywords),
            "fields": [
                {"key": f.key, "label": f.label, "hint": f.hint,
                 "options": list(f.options), "source": f.source}
                for f in d.fields
            ],
        }
        for d in DOMAINS
    ]


# ---------------------------------------------------------------- 项目信息回填
# 城市 -> 光气候区。依据《建筑采光设计标准》GB 50033 的光气候分区，
# 这里只收录常见城市，未命中时返回空由用户手填 —— 不做猜测。
_CITY_CLIMATE: dict[str, str] = {
    "贵阳": "Ⅴ区", "重庆": "Ⅴ区", "成都": "Ⅴ区", "昆明": "Ⅳ区",
    "北京": "Ⅲ区", "天津": "Ⅲ区", "西安": "Ⅲ区", "济南": "Ⅲ区",
    "上海": "Ⅳ区", "南京": "Ⅳ区", "杭州": "Ⅳ区", "武汉": "Ⅳ区",
    "广州": "Ⅳ区", "深圳": "Ⅳ区", "海口": "Ⅴ区", "拉萨": "Ⅰ区",
    "乌鲁木齐": "Ⅱ区", "西宁": "Ⅱ区", "兰州": "Ⅲ区", "哈尔滨": "Ⅱ区",
}


def city_to_climate_zone(city: str) -> str:
    """按城市名推光气候区，未收录返回空串。

    只用精确匹配收录表，不做模糊猜测：猜错会让采光系数取错标准值，
    比留空更糟。
    """
    if not city:
        return ""
    return _CITY_CLIMATE.get(city.strip(), "")


def autofill_conditions(
    domain: ConditionDomain | None,
    project: dict | None,
) -> tuple[dict[str, str], dict[str, str]]:
    """从项目信息自动推导条件值。

    返回 (条件字典, 来源说明)。来源说明用于界面标注「来自项目」，
    让用户知道哪些是自己填的、哪些是系统带出的。

    设计原则
    --------
    项目已有信息不该让用户重填一遍：
        building_type（建筑类型） -> building_use（建筑用途）
        city（所在城市）          -> climate_zone（光气候区）
        fire_rating（耐火等级）   -> fire_rating（耐火等级）
        sprinkler（灭火系统）     -> sprinkler（自动灭火系统）

    只做可靠映射，推不出来就留空 —— 宁可让用户手填，
    也不要自动填一个错的，那会让判定基于错误的证据。
    """
    if domain is None or not project:
        return {}, {}

    # 键为 EvidenceField.key，值为项目里对应的字段
    mapping = {
        "building_use": ("building_type", "建筑类型"),
        "fire_rating": ("fire_rating", "耐火等级"),
        "sprinkler": ("sprinkler", "自动灭火系统"),
    }

    filled: dict[str, str] = {}
    sources: dict[str, str] = {}
    for field in domain.fields:
        value = ""
        label = ""
        if field.key == "climate_zone":
            value = city_to_climate_zone(project.get("city") or "")
            if value:
                sources[field.key] = f"按所在城市「{project.get('city', '')}」推断"
        elif field.key in mapping:
            src_key, src_label = mapping[field.key]
            value = (project.get(src_key) or "").strip()
            if value:
                sources[field.key] = f"来自项目{src_label}"
        if not value:
            continue
        # 值必须在选项内，否则不采用（避免把非法值带进判定）
        if field.options and value not in field.options:
            continue
        filled[field.key] = value

    return filled, sources