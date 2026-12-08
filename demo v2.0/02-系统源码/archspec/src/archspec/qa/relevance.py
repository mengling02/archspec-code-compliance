"""条文与项目的相关度判定：给命中条文打「与项目相关」标签。

为什么需要这一层
----------------
检索只回答「哪些条文含查询词」，不回答「哪条适用于我这个项目」。
实测问题：搜「电梯厅」命中两条 ——

    第 2.6.1 条（GB 55019）无障碍电梯候梯厅尺寸，提及「公共建筑」
    第 6.9.1 条（GB 50352）电梯台数配置，提及「公共建筑」「住宅建筑」

一个办公建筑项目（属公共建筑）看这两条：
  2.6.1 直接适用
  6.9.1 也适用，但里面「住宅建筑不少于 2 台」那部分与办公楼无关

设计人需要的是「哪条跟我有关」，而不是「哪条出现过这个词」。

判定依据
--------
只用条文正文里**自然出现的建筑类型词**，不做语义推断：

  · 条文提到项目所属大类（如办公建筑属公共建筑）-> 完全相关
  · 条文提到项目类型本身（办公建筑）            -> 完全相关
  · 条文只提到其他类型（如仅住宅建筑）          -> 不相关
  · 条文不提任何类型词                          -> 通用条文，普遍适用

诚实说明：这是**字面匹配**，不是真正的适用性判断。
规范里的「适用条件」远比「提到某个词」复杂（层数、耐火等级、
使用性质组合等）。本模块的价值是「帮用户快速筛掉明显无关的」，
不是「替用户做合规判断」。标签措辞也据此设计 —— 说「提及本项目类型」，
不说「适用于本项目」。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# 项目类型 -> (本类型关键词, 所属大类关键词)
#
# 大类的作用：条文常按大类规定（「公共建筑应符合…」），
# 而项目是具体类型（办公建筑）。只匹配具体类型会漏掉大量适用条文。
TYPE_RELATIONS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "办公建筑": (("办公建筑", "办公室"), ("公共建筑", "民用建筑")),
    "商业建筑": (("商业建筑", "商店", "商场", "商业"), ("公共建筑", "民用建筑")),
    "教育建筑": (("教育建筑", "学校", "教室", "中小学校"), ("公共建筑", "民用建筑")),
    "居住建筑": (("住宅建筑", "住宅", "居住建筑"), ("民用建筑",)),
    "住宅建筑": (("住宅建筑", "住宅", "居住建筑"), ("民用建筑",)),
    "医疗建筑": (("医疗建筑", "医院", "病房"), ("公共建筑", "民用建筑")),
    "旅馆建筑": (("旅馆建筑", "旅馆", "酒店"), ("公共建筑", "民用建筑")),
}

# 定性判定用的关键词：出现这些词说明条文对该类建筑有专门规定
_MANDATORY_HINT = ("不应", "不得", "必须", "应符", "应设", "应满")

# 相关度等级
LEVEL_SAME = "same"        # 直接提到本项目类型
LEVEL_CATEGORY = "category"  # 提到所属大类
LEVEL_UNRELATED = "unrelated"  # 只提到其他类型
LEVEL_GENERAL = "general"  # 未提及任何类型，通用条文


@dataclass
class ProjectRelevance:
    """一条条文相对某个项目的相关度。"""

    level: str
    label: str              # 界面标签文字
    matched: tuple[str, ...] = ()   # 命中的类型词

    @property
    def rank(self) -> int:
        """排序权重，越小越靠前。"""
        return {
            LEVEL_SAME: 0,
            LEVEL_CATEGORY: 1,
            LEVEL_GENERAL: 2,
            LEVEL_UNRELATED: 3,
        }.get(self.level, 4)

    def to_dict(self) -> dict:
        return {"level": self.level, "label": self.label,
                "matched": list(self.matched)}


def _all_other_type_words(exclude: set[str]) -> tuple[str, ...]:
    """收集除本项目以外、其他项目类型的专属词。

    用于判断「条文只讲了别的建筑类型」。只看专属词，
    不看大类词 —— 否则「公共建筑」既是办公的大类又是别家的专属，
    会把所有条文都判成不相关。
    """
    words: list[str] = []
    for own, category in TYPE_RELATIONS.values():
        for w in own:
            if w not in exclude:
                words.append(w)
    return tuple(words)


def judge_relevance(
    clause_text: str,
    building_type: str,
) -> ProjectRelevance:
    """判断条文与项目建筑类型的相关度。

    参数
        clause_text: 条文正文
        building_type: 项目建筑类型，如「办公建筑」

    返回
        ProjectRelevance，含等级与界面标签。
    """
    text = clause_text or ""
    bt = (building_type or "").strip()

    if not bt:
        return ProjectRelevance(LEVEL_GENERAL, "未指定项目类型")

    own_words, category_words = TYPE_RELATIONS.get(bt, ((), ()))

    # 1. 直接提到本项目类型
    hit_same = tuple(w for w in own_words if w in text)
    if hit_same:
        return ProjectRelevance(
            LEVEL_SAME, f"提及本项目类型（{hit_same[0]}）", hit_same
        )

    # 2. 提到所属大类
    hit_cat = tuple(w for w in category_words if w in text)
    # 但若同时也明确提到了别的类型，说明是「分类型规定」，
    # 需要降级 —— 例如「住宅建筑不应小于 2 台，其他民用建筑…」
    others = _all_other_type_words(set(own_words) | set(category_words))
    hit_other = tuple(w for w in others if w in text)

    if hit_cat:
        if hit_other and len(hit_other) > len(hit_cat):
            return ProjectRelevance(
                LEVEL_CATEGORY, "含其他建筑类型规定，取其适用部分", hit_cat + hit_other
            )
        return ProjectRelevance(
            LEVEL_CATEGORY, f"提及所属大类（{hit_cat[0]}）", hit_cat
        )

    # 3. 只提及其他类型
    if hit_other:
        # 但要区分「通篇只讲别家」与「前半句通用、后半句讲别家」。
        # 实测案例：「电梯台数应根据计算确定；住宅建筑的电梯台数不应少于 2 台」
        # 前半句对办公楼同样适用，若整条标成「仅提及其他类型」会误导用户跳过它。
        # 判据：其他类型词出现的位置之前，是否已有实质内容。
        first_pos = min(text.find(w) for w in hit_other if w in text)
        head = text[:first_pos].strip()
        # 去除编号与标点后剩余长度，衡量前半句是否成句
        head_body = re.sub(r"^[\s\d.、,，;；:：]+", "", head)
        if len(head_body) >= 10:
            return ProjectRelevance(
                LEVEL_CATEGORY,
                f"部分条款涉及其他类型（{hit_other[0]}），需取适用部分",
                hit_other,
            )
        return ProjectRelevance(
            LEVEL_UNRELATED, f"仅提及其他类型（{hit_other[0]}）", hit_other
        )

    # 4. 未提及任何类型：通用条文
    return ProjectRelevance(LEVEL_GENERAL, "通用条文", ())


def sort_by_relevance(
    hits: list[dict],
    building_type: str,
    *,
    text_key: str = "text",
) -> list[dict]:
    """按项目相关度重排命中条文。

    不改变检索本身的相关性排序，只是在其之上叠加「与项目相关」这一维度：
      1. 直接提到本项目类型
      2. 提到所属大类
      3. 通用条文
      4. 只提及其他类型

    同级之间保持原有顺序（稳定排序），避免把检索分数丢掉。
    """
    annotated = []
    for h in hits:
        rel = judge_relevance(h.get(text_key, ""), building_type)
        annotated.append({**h, "project_relevance": rel.to_dict(),
                          "_rank": rel.rank})

    annotated.sort(key=lambda x: x["_rank"])   # 稳定排序，同级保序
    for h in annotated:
        h.pop("_rank", None)
    return annotated
