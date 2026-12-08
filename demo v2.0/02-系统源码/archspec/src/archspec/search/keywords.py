"""查询理解：把口语化问法转成可用于检索的规范术语。

为什么需要这一层
----------------
检索两路都是字面匹配（BM25 + 二元 n-gram 向量），所以「房间太暗」
召不回采光条文 —— 正文里写的是「窗地面积比」「采光系数」。
交接说明把这条列为待做：真实问法测试漏 3/10。

本模块只做查询改写，不生成答案：提取出的词只喂给检索引擎，
结论仍然来自实际命中的条文。换说法的召回补上了，
「指不到出处就不下结论」的主线不受影响 —— 提取到术语但库里没有
对应正文时，判据依然是 gap，并照常指出该补哪本规范。

两条路径
--------
离线词典（默认）：疑问句式剥离 + 术语表命中 + 口语→术语映射。
    确定、可单测、不依赖网络。
大模型（可选）：配置 ARCHSPEC_LLM_API_BASE / _API_KEY / _MODEL 后启用，
    走 OpenAI 兼容的 /chat/completions。任何异常都回落离线结果，
    provider 标为 llm-fallback，让界面能说清这次实际走的是哪条路。
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from archspec.search.tokenizer import normalize_clause_no

MAX_TERMS = 8

# 疑问句式、礼貌前缀、通用套话。这些片段撑大查询词项、稀释覆盖率，
# 对定位条文却没有区分度，提取前先去掉。
_NOISE_PATTERNS: tuple[str, ...] = (
    r"^(请问|想问一下?|问一下|帮我查一?下|查一?下|麻烦)[，,、\s]*",
    r"^(按|根据|依照|按照)(国家|现行|有关|相关)?(规范|标准|规定)?[，,、\s]*",
    r"(请问|麻烦)[，,、\s]*",
    r"(是多少|有多少|是几|多大|多高|多长|多宽|多远|是什么|什么样)[？?。！\s]*$",
    r"(多少(米|个|倍|平方米|㎡)?)[？?。！\s]*$",
    r"[吗呢啊吧呀][？?。！\s]*$",
    r"(的)?(规定|要求|标准|限值|指标|要求是)[是为]?",
    r"(应该|应当|需要|必须)(怎么|如何)?",
    r"[？?。！，,、\s]+$",
)

# 规范正文里真实出现的术语。查询中命中即直接作为检索词。
TERM_LEXICON: tuple[str, ...] = (
    # 疏散与防火
    "疏散楼梯", "疏散走道", "疏散距离", "疏散门", "安全出口", "梯段净宽",
    "净宽", "耐火等级", "防火分区", "建筑面积", "自动灭火系统",
    "自动喷水", "消火栓", "建筑高度", "高层建筑", "单层", "多层",
    # 空间尺寸
    "层高", "室内净高", "净高", "地下室", "半地下室", "起居", "卧室",
    # 无障碍
    "无障碍坡道", "无障碍出入口", "无障碍", "扶手", "休息平台",
    "升降设施", "防撞护板", "坡度", "轮椅", "盲道",
    # 光热声
    "采光", "窗地面积比", "采光系数", "日照", "日照标准", "日照间距",
    "隔声", "保温", "防水",
    # 其他常见
    "汽车库", "停车位", "车位", "电梯", "消防电梯", "容积率", "抗震",
)

# 口语说法 -> 规范术语。左侧任一子串命中，就补上右侧术语。
# 只收录「字面完全不同或差异很大」的说法，否则交给术语表命中即可。
COLLOQUIAL_MAP: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("太暗", "很暗", "光线差", "光线不足", "不够亮", "不见光", "照不到光"),
     ("采光", "窗地面积比", "采光系数")),
    (("晒不到", "日照不足", "见不到太阳", "没有太阳"),
     ("日照", "日照标准", "日照间距")),
    (("太窄", "太挤", "走不动", "过不去", "不够宽", "挤"),
     ("疏散楼梯", "梯段净宽", "净宽")),
    (("着火", "起火", "火灾", "逃生", "跑不出去", "往哪跑", "跑不掉"),
     ("安全出口", "疏散楼梯", "疏散门", "疏散走道")),
    (("轮椅", "推婴儿车", "行动不便", "老人", "残障", "推车上不去"),
     ("无障碍坡道", "无障碍出入口", "扶手")),
    (("太矮", "太压抑", "顶得慌", "层高不够", "净高不够", "房子矮", "房间矮"),
     ("室内净高", "层高")),
    (("多高算高层", "算不算高层", "几层算高"),
     ("建筑高度", "高层建筑")),
    (("停车", "车往哪停", "车位不够", "停不下"),
     ("汽车库", "停车位", "车位")),
    (("吵", "隔音", "噪音"), ("隔声",)),
    (("电梯", "楼电梯", "坐电梯"), ("电梯", "消防电梯")),
)

# 大模型输出只接受这个形状，其余一律丢弃：
# 首字为汉字或字母数字，总长 2-12，不含标点与空白。
_TERM_SHAPE = re.compile(r"^[\u4e00-\u9fffA-Za-z0-9][\u4e00-\u9fffA-Za-z0-9·/]{1,11}$")

_LLM_SYSTEM = (
    "你是建筑规范检索系统的查询理解模块，只做关键词提取，不回答问题、"
    "不解释、不补充规定内容。把用户问句改写成 2 到 6 个建筑规范术语"
    "（如「疏散楼梯」「梯段净宽」「窗地面积比」「室内净高」「无障碍坡道」）。"
    "口语说法要换成规范用语。只输出 JSON："
    '{"terms":["术语1","术语2"]}。无法确定术语时输出 {"terms":[]}。'
)


@dataclass
class KeywordTerm:
    """一个提取出的检索词及其来源，界面据此说明「这个词哪来的」。"""

    term: str
    source: str

    def to_dict(self) -> dict:
        return {"term": self.term, "source": self.source}


@dataclass
class KeywordPlan:
    """一次查询理解的结果。"""

    query: str
    terms: list[KeywordTerm] = field(default_factory=list)
    provider: str = "offline"      # offline | llm | llm-fallback
    note: str = ""

    @property
    def expanded_query(self) -> str:
        return expand_query(self.query, [t.term for t in self.terms])

    def term_list(self) -> list[str]:
        return [t.term for t in self.terms]

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "terms": [t.to_dict() for t in self.terms],
            "expanded": self.expanded_query,
            "provider": self.provider,
            "note": self.note,
        }


def strip_noise(query: str) -> str:
    """去掉疑问句式与套话，留下承载信息的部分。"""
    text = (query or "").strip()
    for _ in range(3):          # 套话可能叠着出现：「根据规范，……是多少」
        cleaned = text
        for pat in _NOISE_PATTERNS:
            cleaned = re.sub(pat, "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if cleaned == text:
            break
        text = cleaned
    return text


def extract_offline(query: str) -> list[KeywordTerm]:
    """离线提取：术语表命中 + 口语映射，按首次出现顺序去重。"""
    core = strip_noise(query)
    if not core:
        return []

    found: dict[str, KeywordTerm] = {}

    for term in TERM_LEXICON:
        if term in core and term not in found:
            found[term] = KeywordTerm(term, "术语表命中")

    for aliases, terms in COLLOQUIAL_MAP:
        hit = next((a for a in aliases if a in core), None)
        if hit is None:
            continue
        for term in terms:
            if term not in found:
                found[term] = KeywordTerm(term, f"口语「{hit}」映射")

    return list(found.values())[:MAX_TERMS]


def llm_configured() -> bool:
    return bool(
        os.getenv("ARCHSPEC_LLM_API_BASE", "").strip()
        and os.getenv("ARCHSPEC_LLM_API_KEY", "").strip()
    )


def extract_by_llm(query: str) -> list[str]:
    """调用 OpenAI 兼容接口提取术语。失败抛 RuntimeError，由调用方回落。"""
    base = os.getenv("ARCHSPEC_LLM_API_BASE", "").strip().rstrip("/")
    key = os.getenv("ARCHSPEC_LLM_API_KEY", "").strip()
    model = os.getenv("ARCHSPEC_LLM_MODEL", "deepseek-chat").strip()
    try:
        timeout = float(os.getenv("ARCHSPEC_LLM_TIMEOUT", "8"))
    except ValueError:
        timeout = 8.0
    url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"

    body = json.dumps({
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": _LLM_SYSTEM},
            {"role": "user", "content": query},
        ],
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # 服务端把原因写在响应体里（模型名不存在、额度用尽、触发限流），
        # 只报「HTTP Error 404」等于让用户自己猜。响应体不含密钥，可以带出。
        detail = exc.read().decode("utf-8", "replace")[:200]
        raise RuntimeError(f"大模型调用失败：HTTP {exc.code} {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"大模型调用失败：{exc}") from exc

    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"大模型返回格式异常：{exc}") from exc

    return _parse_llm_terms(content)


def _parse_llm_terms(content: str) -> list[str]:
    """解析模型输出。只认白名单形状，避免把解释性长句当成检索词。"""
    text = (content or "").strip()
    start, end = text.find("{"), text.rfind("}")
    raw: list = []
    if start != -1 and end > start:
        try:
            data = json.loads(text[start:end + 1])
            got = data.get("terms") if isinstance(data, dict) else None
            if isinstance(got, list):
                raw = got
        except json.JSONDecodeError:
            raw = []
    if not raw:                      # 模型没给 JSON 时按行拆，仍受形状校验
        raw = [line.strip(" ，,、。") for line in text.splitlines()]

    out: list[str] = []
    for item in raw:
        term = str(item).strip()
        if _TERM_SHAPE.match(term) and term not in out:
            out.append(term)
        if len(out) >= MAX_TERMS:
            break
    return out


def extract(query: str) -> KeywordPlan:
    """查询理解入口。条号查询直接放行，不做提取。"""
    query = (query or "").strip()
    if not query:
        return KeywordPlan(query=query, note="空查询")

    if normalize_clause_no(query):
        return KeywordPlan(query=query, note="条号查询，按原文精确匹配")

    if llm_configured():
        try:
            terms = extract_by_llm(query)
            return KeywordPlan(
                query=query,
                terms=[KeywordTerm(t, "大模型提取") for t in terms],
                provider="llm",
                note=f"由 {os.getenv('ARCHSPEC_LLM_MODEL', 'deepseek-chat')} 提取",
            )
        except RuntimeError as exc:
            return KeywordPlan(
                query=query,
                terms=extract_offline(query),
                provider="llm-fallback",
                note=f"{exc}；已回落离线词典",
            )

    terms = extract_offline(query)
    return KeywordPlan(
        query=query,
        terms=terms,
        provider="offline",
        # provider 已经说明走的是词典，note 只在「什么都没提到」时补充原因
        note="" if terms else "未识别到规范术语，按原文检索",
    )


def expand_query(query: str, terms: list[str] | None) -> str:
    """把提取词并入查询串。已在原文里出现的词不重复追加。

    相关度门槛（engine.retrieve 的「实词命中≥2 或 覆盖率≥0.6」）
    对扩展串同样生效：新增术语若正文里没有，命中数不会增加，
    无关条文依旧被过滤 —— 所以扩展不会削弱拒答。
    """
    extra = [
        t.strip() for t in (terms or [])
        if t and t.strip() and t.strip() not in query
    ]
    if not extra:
        return query
    return " ".join([query, *extra])
