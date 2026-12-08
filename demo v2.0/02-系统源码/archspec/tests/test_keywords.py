"""查询理解（关键词提取）测试。

覆盖三条主线：
  1. 离线词典能把口语问法映射到规范术语 —— 这是补字面召回的路径
  2. 大模型路径可插拔：未配置走离线，调用失败回落离线且不丢词
  3. 提取只改写查询，不改变拒答：库里没有的术语不会凭空变出条文
"""

from __future__ import annotations

import json
import sys
import urllib.error
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from archspec.clauses.chunker import Clause  # noqa: E402
from archspec.search import keywords as kw  # noqa: E402
from archspec.service import AppService  # noqa: E402
from archspec.storage.models import create_engine, init_schema  # noqa: E402

# 「未配置大模型」的默认状态由 tests/conftest.py 的 autouse 夹具统一保证。


def terms_of(query: str) -> list[str]:
    return [t.term for t in kw.extract_offline(query)]


class Test剥离疑问句式:
    def test_礼貌前缀与疑问尾缀都去掉(self):
        assert kw.strip_noise("请问疏散楼梯的最小净宽是多少") == "疏散楼梯的最小净宽"

    def test_套话叠着出现也能清干净(self):
        assert kw.strip_noise("根据规范，防火分区的面积要求是多少？") == "防火分区的面积"

    def test_纯条号不受影响(self):
        assert kw.strip_noise("第 5.5.2 条") == "第 5.5.2 条"


class Test离线提取:
    def test_口语说法映射到规范术语(self):
        got = terms_of("房间太暗")
        assert "采光" in got and "窗地面积比" in got

    def test_楼梯太窄映射到疏散宽度术语(self):
        got = terms_of("楼梯太窄")
        assert "疏散楼梯" in got and "梯段净宽" in got

    def test_轮椅说法映射到无障碍术语(self):
        got = terms_of("坐轮椅方便吗")
        assert "无障碍坡道" in got

    def test_原文已有术语时直接命中术语表(self):
        got = terms_of("防火分区最大允许建筑面积")
        assert "防火分区" in got and "建筑面积" in got

    def test_来源标注可追溯(self):
        found = {t.term: t.source for t in kw.extract_offline("房间太暗")}
        assert found["采光"].startswith("口语")

    def test_无关问句不硬凑术语(self):
        assert terms_of("今天天气怎么样") == []

    def test_提取词有上限(self):
        plan = kw.extract("疏散楼梯 安全出口 防火分区 耐火等级 净宽 采光 日照 无障碍 停车位 电梯")
        assert len(plan.terms) <= kw.MAX_TERMS

    def test_空查询安全(self):
        assert kw.extract("").terms == []
        assert kw.extract("   ").provider == "offline"


class Test条号查询放行:
    def test_条号不做提取(self):
        plan = kw.extract("第 5.5.2 条")
        assert plan.terms == []
        assert "条号" in plan.note


class Test扩展查询:
    def test_无提取词时原样返回(self):
        assert kw.expand_query("疏散楼梯", []) == "疏散楼梯"
        assert kw.expand_query("疏散楼梯", None) == "疏散楼梯"

    def test_提取词追加在后(self):
        assert kw.expand_query("房间太暗", ["采光"]) == "房间太暗 采光"

    def test_原文已含的词不重复追加(self):
        """重复词项会让 BM25 对同一术语重复计分， ranking 无谓偏移。"""
        assert kw.expand_query("疏散楼梯净宽", ["疏散楼梯"]) == "疏散楼梯净宽"


class Test大模型路径:
    def test_未配置时走离线(self):
        assert kw.llm_configured() is False
        assert kw.extract("房间太暗").provider == "offline"

    def test_配置后走大模型(self, monkeypatch):
        monkeypatch.setenv("ARCHSPEC_LLM_API_BASE", "https://example.test/v1")
        monkeypatch.setenv("ARCHSPEC_LLM_API_KEY", "sk-test")
        payload = {"choices": [{"message": {"content": '{"terms":["采光系数","窗地面积比"]}'}}]}
        monkeypatch.setattr(kw.urllib.request, "urlopen", _fake_urlopen(payload))
        plan = kw.extract("房间太暗")
        assert plan.provider == "llm"
        assert plan.term_list() == ["采光系数", "窗地面积比"]

    def test_请求地址补全chat_completions(self, monkeypatch):
        monkeypatch.setenv("ARCHSPEC_LLM_API_BASE", "https://example.test/v1")
        monkeypatch.setenv("ARCHSPEC_LLM_API_KEY", "sk-test")
        seen = {}
        monkeypatch.setattr(kw.urllib.request, "urlopen",
                            _fake_urlopen({"choices": [{"message": {"content": '{"terms":[]}'}}]}, seen))
        kw.extract("房间太暗")
        assert seen["url"] == "https://example.test/v1/chat/completions"
        assert seen["auth"].startswith("Bearer ")

    def test_调用失败回落离线且不丢词(self, monkeypatch):
        monkeypatch.setenv("ARCHSPEC_LLM_API_BASE", "https://example.test/v1")
        monkeypatch.setenv("ARCHSPEC_LLM_API_KEY", "sk-test")

        def boom(*a, **k):
            raise urllib.error.URLError("connection refused")

        monkeypatch.setattr(kw.urllib.request, "urlopen", boom)
        plan = kw.extract("房间太暗")
        assert plan.provider == "llm-fallback"
        assert "采光" in plan.term_list()

    def test_回落信息不带出密钥(self, monkeypatch):
        """note 会显示在界面上，不能把 Authorization 内容带出去。"""
        monkeypatch.setenv("ARCHSPEC_LLM_API_BASE", "https://example.test/v1")
        monkeypatch.setenv("ARCHSPEC_LLM_API_KEY", "sk-secret-value")

        def boom(*a, **k):
            raise urllib.error.URLError("connection refused")

        monkeypatch.setattr(kw.urllib.request, "urlopen", boom)
        plan = kw.extract("房间太暗")
        assert "sk-secret-value" not in json.dumps(plan.to_dict(), ensure_ascii=False)

    def test_模型返回非JSON时按行兜底(self):
        assert kw._parse_llm_terms("采光系数\n窗地面积比") == ["采光系数", "窗地面积比"]

    def test_丢弃解释性长句与异常字符(self):
        got = kw._parse_llm_terms(json.dumps({"terms": [
            "采光", "根据 GB 50033 的规定应当满足", "，", "a", "正常术语",
        ]}, ensure_ascii=False))
        assert got == ["采光", "正常术语"]

    def test_去重并限量(self):
        got = kw._parse_llm_terms(json.dumps({"terms": ["采光"] * 20}, ensure_ascii=False))
        assert got == ["采光"]


def _fake_urlopen(payload: dict, seen: dict | None = None):
    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return json.dumps(payload).encode("utf-8")

    def inner(req, *a, **k):
        if seen is not None:
            seen["url"] = req.full_url
            seen["auth"] = req.get_header("Authorization") or ""
        return Resp()

    return inner


# ---------------------------------------------------------------- 拒答不被削弱
CLAUSES = [
    Clause(clause_no="5.5.2", text="疏散楼梯的净宽度不应小于 1.10m。",
           page=2, document_id="std-a", title="5 安全疏散"),
    Clause(clause_no="2.1.1", text="无障碍坡道的坡度不应大于 1/12。",
           page=5, document_id="std-b", title="2 无障碍通行设施"),
]


@pytest.fixture
def service(tmp_path):
    db = tmp_path / "test.db"
    engine = create_engine(str(db))
    init_schema(engine)
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    svc = AppService(sf, db_path=str(db))
    svc._engine.index(CLAUSES)
    svc._indexed = True
    return svc


class Test服务层集成:
    def test_口语问法原文检索落空(self, service):
        assert service.search("坐轮椅上不去台阶")["count"] == 0

    def test_带提取词后能命中(self, service):
        got = service.search("坐轮椅上不去台阶", extra_terms=["无障碍坡道"])
        assert got["count"] > 0
        assert got["hits"][0]["clause_no"] == "2.1.1"
        assert got["terms_used"] == ["无障碍坡道"]

    def test_提取词命中不到时依旧如实落空(self, service):
        """术语表里有「采光」，但库内没有采光条文 —— 不能因为提取了就假装命中。"""
        assert service.search("房间太暗", extra_terms=["采光", "窗地面积比"])["count"] == 0

    def test_无关提取词不会放水(self, service):
        assert service.search("今天天气怎么样", extra_terms=["采光"])["count"] == 0

    def test_判定按提取词归入正确条件域(self, service):
        got = service.ask("坐轮椅上不去台阶怎么办", {}, persist=False,
                          extra_terms=["无障碍坡道", "扶手"])
        assert got.judgment.verdict.value == "partial"
        assert got.judgment.domain.key == "barrier_free"

    def test_落库保留用户原话(self, service):
        service.ask("坐轮椅上不去台阶怎么办", {}, project_id=None,
                    extra_terms=["无障碍坡道"])
        gaps = service.list_gaps()
        assert all("无障碍坡道" not in g["question"] for g in gaps) or not gaps

    def test_提取接口返回结构(self, service):
        got = service.extract_keywords("房间太暗")
        assert got["provider"] == "offline"
        assert {"term", "source"} <= set(got["terms"][0])
        assert got["expanded"].startswith("房间太暗")
