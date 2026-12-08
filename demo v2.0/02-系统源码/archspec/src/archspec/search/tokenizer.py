"""中文切词：面向建筑规范正文的二元切分（bigram）。

为什么用二元切分而不是单字 + 双字
----------------------------------
最初版本同时产出单字与双字词，实际测试暴露出严重问题：
单字「全」「无」「关」等在语料中高频出现，导致完全无关的查询
（如「完全无关的词汇」）也能命中条文。

这会直接破坏本系统的核心承诺——拒答机制。因为「证据不足」的判定
依赖检索返回空结果；若无关查询也返回条文，系统就会把
「查不到」误报为「查得到」，进而给出无依据的结论。

二元切分（相邻两字为一个词项）是中文检索的经典做法：
  · 不依赖词典，无需维护未登录词表
  · 保留局部语序信息，区分度显著高于单字
  · 与「疏散楼梯」「梯段净宽」这类专业术语天然对齐
代价是单字查询（如只输入「梯」）无法匹配到「楼梯」，
该情形在 UI 上引导用户输入至少两个字。

英文与数字串整体保留并转小写，以便匹配「GB 50352」这类编号。
"""

from __future__ import annotations

import re

# 连续汉字 / 连续字母数字，两类分别处理
_TOKEN_PATTERN = re.compile(r"[\u4e00-\u9fff]+|[A-Za-z0-9]+")
_CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]+")

# 高频虚词单字：仅用于判断「整个二元组是否都是虚词」
_STOP_CHARS = frozenset("的了和或及与在是为对按应可不其该此这那有无所个")

# 高频虚词二元组：整个词项无区分度，切词后直接丢弃
_STOP_BIGRAMS = frozenset({
    "应当", "应该", "可以", "不得", "必须", "并且", "或者", "以及",
    "对于", "关于", "如果", "因此", "所以", "但是", "而且", "然后",
    "进行", "采用", "符合", "满足", "规定", "要求", "情况", "条件",
    "按照", "根据", "其中", "其他", "同时", "分别",
})

# 结构助词与语气词。二元切分会在词与词的边界处产生以这些字开头或结尾的
# 碎片，它们不承载任何语义，却会制造假命中 —— 这是拒答失效的直接原因。
#
# 实测（BUG-04）：查询「完全无关的词汇」切成
#     ['完全','全无','无关','关的','的词','词汇']
# 其中「关的」「的词」是「无关/的/词汇」的跨边界碎片。某条文恰好含
# 「与基地无关的…」，于是 '无关' + '关的' 两个二元组同时命中，
# overlap=2 达到门槛 —— 系统不拒答，反而给出结论。
# 而系统最核心的承诺恰恰是「指不出出处就不下结论」。
#
# 修法：以这些字开头或结尾的二元组一律丢弃。它们是切分副产物，
# 不是词。「疏散楼梯的净宽」里的「梯的」同理被丢弃，不影响正常召回。
_PARTICLE_CHARS = frozenset("的地得了着过吗呢吧啊呀哦嘛之其")
_PARTICLE_TAIL = frozenset("的地得着过所")

# 纯数字二元组（如「30」）也没有区分度：规范里数字满地都是。
_PURE_NUMBER = __import__("re").compile(r"^\d+$")


def _bigrams(run: str) -> list[str]:
    """从一段连续汉字中抽取二元组；单字成段时保留该单字。"""
    if len(run) == 1:
        return [run]
    return [run[i:i + 2] for i in range(len(run) - 1)]


def tokenize(text: str, *, drop_stopwords: bool = True) -> list[str]:
    """把一段文本切成词项列表。

    参数
        text: 待切分文本
        drop_stopwords: 是否丢弃高频虚词二元组

    返回
        词项列表，按出现顺序，保留重复（BM25 需要词频）。
    """
    tokens: list[str] = []
    for run in _TOKEN_PATTERN.findall(text or ""):
        if _CJK_PATTERN.fullmatch(run):
            tokens.extend(_bigrams(run))
        else:
            tokens.append(run.lower())

    if not drop_stopwords:
        return tokens

    out: list[str] = []
    for t in tokens:
        if t in _STOP_BIGRAMS:
            continue
        if len(t) == 2:
            # 两端都是虚词：整个二元组无区分度
            if t[0] in _STOP_CHARS and t[1] in _STOP_CHARS:
                continue
            # 跨词边界的助词碎片：「关的」「的词」「梯的」
            if t[0] in _PARTICLE_CHARS or t[-1] in _PARTICLE_TAIL:
                continue
        # 纯数字二元组（如「30」「45」）无区分度，
        # 但长数字串（如「50352」）是条号检索的关键，必须保留。
        # 实测：过滤全部纯数字后，「GB 50352」只剩 ['gb']，条号检索直接失效。
        if len(t) == 2 and _PURE_NUMBER.match(t):
            continue
        out.append(t)
    return out


def unique_terms(text: str) -> list[str]:
    """切词并去重，保持首次出现顺序。

    查询侧用：同一查询里重复的词不应重复计分。
    """
    seen: set[str] = set()
    result: list[str] = []
    for t in tokenize(text):
        if t not in seen:
            seen.add(t)
            result.append(t)
    return result


def normalize_clause_no(text: str) -> str | None:
    """把各种条号写法归一为 "5.5.2" 形式。

    规范 OCR 与人工录入中同一条号常见以下变体：
        "第5.5.2条"  "第 5.5.2 条"  "5.5.2"  "５.５.２"(全角)
    返回 None 表示该文本不构成条号。
    """
    if not text:
        return None
    # 全角数字与句点转半角
    trans = str.maketrans("０１２３４５６７８９．", "0123456789.")
    s = text.translate(trans).strip()
    m = re.fullmatch(r"第?\s*(\d+(?:\.\d+)+)\s*条?", s)
    return m.group(1) if m else None
