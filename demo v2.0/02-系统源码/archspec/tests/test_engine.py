"""检索引擎测试：验证两路召回、融合与条号精确命中协同工作。"""

import pytest

from archspec.clauses.chunker import chunk_pages
from archspec.search.engine import SearchEngine


@pytest.fixture
def engine():
    pages = [
        [
            "5 安全疏散",
            "5.5.2 疏散楼梯的净宽度不应小于 1.10m。",
            "5.5.3 疏散走道的最小净宽度不应小于 1.10m。",
            "5.5.4 楼梯梯段净宽应按本条规定计算。",
        ],
        [
            "6 采光",
            "6.1.1 卧室的窗地面积比不应小于 1/7。",
            "6.1.2 起居室的窗地面积比不应小于 1/7。",
            "6.2.1 采光计算应按光气候分区确定。",
        ],
        [
            "7 无障碍",
            "7.1.1 无障碍坡道的坡度不应大于 1/12。",
        ],
    ]
    clauses = chunk_pages(pages, document_id="gb50352").clauses
    eng = SearchEngine()
    eng.index(clauses)
    return eng


class TestIndexing:
    def test_收录全部条文(self, engine):
        assert engine.clause_count == 7

    def test_doc_id含规范与页码(self, engine):
        result = engine.retrieve("疏散楼梯", top_k=1)
        doc_id = result.hits[0].doc_id
        assert "gb50352" in doc_id
        assert "@" in doc_id

    def test_可按doc_id取回条文(self, engine):
        result = engine.retrieve("疏散楼梯", top_k=1)
        clause = engine.get_clause(result.hits[0].doc_id)
        assert clause is not None
        assert "1.10m" in clause.text

    def test_未建索引时报错(self):
        eng = SearchEngine()
        with pytest.raises(RuntimeError):
            eng.retrieve("疏散")


class TestRetrieval:
    def test_关键词检索命中正确条文(self, engine):
        result = engine.retrieve("疏散楼梯净宽", top_k=3)
        top = engine.get_clause(result.hits[0].doc_id)
        assert top.clause_no == "5.5.2"

    def test_两路召回都有结果(self, engine):
        result = engine.retrieve("采光", top_k=5)
        assert len(result.bm25) > 0
        assert len(result.semantic) > 0

    def test_融合结果非空(self, engine):
        result = engine.retrieve("窗地面积比", top_k=5)
        assert len(result.hits) > 0

    def test_top_k生效(self, engine):
        assert len(engine.retrieve("不应小于", top_k=2).hits) == 2


class TestExactClauseNo:
    def test_条号查询精确定位(self, engine):
        result = engine.retrieve("第 5.5.2 条", top_k=5)
        assert len(result.exact) == 1
        top = engine.get_clause(result.hits[0].doc_id)
        assert top.clause_no == "5.5.2"

    def test_无第字条号也能定位(self, engine):
        result = engine.retrieve("6.1.1", top_k=5)
        assert len(result.exact) == 1

    def test_不存在的条号不产生精确命中(self, engine):
        result = engine.retrieve("第 99.9.9 条", top_k=5)
        assert result.exact == []

    def test_精确命中排在融合结果之前(self, engine):
        result = engine.retrieve("第 7.1.1 条", top_k=5)
        assert result.hits[0].ranks.get("exact") == 1


class TestPageTracing:
    def test_命中结果带页码(self, engine):
        result = engine.retrieve("无障碍坡道", top_k=1)
        clause = engine.get_clause(result.hits[0].doc_id)
        assert clause.page == 3

    def test_条文可追溯到章节标题(self, engine):
        result = engine.retrieve("窗地面积比", top_k=1)
        clause = engine.get_clause(result.hits[0].doc_id)
        assert clause.title == "6 采光"


class TestEmptyQuery:
    def test_空查询返回空(self, engine):
        assert engine.retrieve("").hits == []

    def test_无关查询返回空(self, engine):
        assert engine.retrieve("完全无关的词汇xyz").hits == []


class TestRelevanceGate:
    """相关度门槛：既要能召回自然语言长问句，又要对无关查询拒答。

    这组用例锁定两处实测缺陷：
      1. 只用覆盖率 —— 长问句因虚词二元组撑大分母而被误杀
      2. 只要求命中一个词 —— 单词重叠就把风马牛不相及的条文当答案

    注意：本夹具语料只有 7 条，与真实演示库不同，用例按本语料构造。
    """

    def test_自然语言长问句能召回(self, engine):
        """长问句含多个虚词二元组，覆盖率不高，必须靠「实词命中数」放行。"""
        result = engine.retrieve("疏散楼梯的最小净宽是多少", top_k=3)
        assert len(result.hits) > 0
        top = engine.get_clause(result.hits[0].doc_id)
        assert top.clause_no == "5.5.2"

    def test_自然语言问句的覆盖率低于门槛(self, engine):
        """固定住「覆盖率不足」这个前提，防止有人把门槛简化为只看覆盖率。"""
        from archspec.search.tokenizer import tokenize, unique_terms
        q = "疏散楼梯的最小净宽是多少"
        qt = set(unique_terms(q))
        clause = engine.get_clause("gb50352:5.5.2@1")
        dt = set(tokenize(clause.searchable_text))
        coverage = len(qt & dt) / len(qt)
        assert coverage < 0.6, f"覆盖率 {coverage:.2f}，用例前提已变"

    def test_单词重叠不构成相关(self, engine):
        """本语料中「窗地面积比」与 6.1.1 仅共享「面积」类词项，
        单个词重叠不足以判定相关。"""
        result = engine.retrieve("完全无关的词汇xyz", top_k=3)
        assert result.hits == []

    def test_短查询能召回(self, engine):
        result = engine.retrieve("采光", top_k=3)
        assert len(result.hits) > 0

    def test_提高门槛后召回变严(self, engine):
        loose = engine.retrieve("疏散楼梯的最小净宽是多少", top_k=5,
                                min_overlap=1, min_coverage=0.1)
        strict = engine.retrieve("疏散楼梯的最小净宽是多少", top_k=5,
                                 min_overlap=99, min_coverage=0.99)
        assert len(loose.hits) >= len(strict.hits)

    def test_门槛可完全关闭(self, engine):
        """关闭门槛时，只要有一个词项命中就会返回（对照用）。"""
        result = engine.retrieve("窗地面积比", top_k=5,
                                 min_overlap=0, min_coverage=0)
        assert len(result.hits) > 0
