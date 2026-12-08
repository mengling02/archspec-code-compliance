"""BM25 打分测试。

重点验证三个因子各自的行为，而不是只验证「能返回结果」。
"""

import pytest

from archspec.search.bm25 import BM25Index


@pytest.fixture
def corpus():
    """构造一个有明确区分度的小语料。"""
    return [
        ("c1", "疏散楼梯的净宽度不应小于一点一米"),
        ("c2", "疏散楼梯间应设置防烟设施并保证自然通风"),
        ("c3", "卧室的窗地面积比不应小于七分之一"),
        ("c4", "无障碍坡道的坡度不应大于十二分之一"),
        ("c5", "建筑的耐火等级应根据使用性质确定"),
    ]


class TestBasicScoring:
    def test_返回相关条文(self, corpus):
        idx = BM25Index()
        idx.build(corpus)
        hits = idx.search("疏散楼梯净宽")
        assert len(hits) > 0
        # 两条疏散相关条文应排在前列
        assert {h.doc_id for h in hits[:2]} == {"c1", "c2"}

    def test_无关查询返回空(self, corpus):
        idx = BM25Index()
        idx.build(corpus)
        assert idx.search("完全不相干的词汇组合") == []

    def test_结果按分数降序(self, corpus):
        idx = BM25Index()
        idx.build(corpus)
        hits = idx.search("疏散楼梯")
        scores = [h.score for h in hits]
        assert scores == sorted(scores, reverse=True)

    def test_top_k限制生效(self, corpus):
        idx = BM25Index()
        idx.build(corpus)
        assert len(idx.search("不", top_k=2)) <= 2

    def test_未建索引时报错(self):
        idx = BM25Index()
        with pytest.raises(RuntimeError, match="索引尚未建立"):
            idx.search("疏散")


class TestIdfFactor:
    def test_稀有词权重高于常见词(self):
        """「疏散」只出现在 2 条中，「面」出现在多条中，前者 IDF 应更大。"""
        idx = BM25Index()
        idx.build([
            ("a", "疏散楼梯"),
            ("b", "疏散走道"),
            ("c", "房间面积计算"),
            ("d", "建筑面积计算"),
            ("e", "面积系数"),
        ])
        assert idx._idf("疏散") > idx._idf("面积")

    def test_未出现词的idf为零(self, corpus):
        idx = BM25Index()
        idx.build(corpus)
        assert idx._idf("不存在的词") == 0.0


class TestLengthNormalization:
    def test_长条文不因词多而无条件占优(self):
        """同含目标词时，超长条文不该因字数堆砌而压倒短条文。"""
        idx = BM25Index(b=1.0)
        idx.build([
            ("short", "疏散楼梯净宽一米一"),
            ("long", "疏散楼梯净宽一米一" + "其他无关内容" * 40 + "疏散"),
        ])
        hits = {h.doc_id: h.score for h in idx.search("疏散楼梯净宽")}
        # 长度归一后，短条文得分应不低于长条文
        assert hits["short"] >= hits["long"]

    def test_b为零时不做长度归一(self):
        idx = BM25Index(b=0.0)
        idx.build([
            ("short", "疏散楼梯"),
            ("long", "疏散楼梯" + "其他内容" * 30),
        ])
        hits = {h.doc_id: h.score for h in idx.search("疏散楼梯")}
        # b=0 时长度不参与，两文档词频相同则得分相同
        assert hits["short"] == pytest.approx(hits["long"], rel=1e-6)


class TestTfSaturation:
    def test_词频收益递减(self):
        """同一词出现 2 次与 8 次，得分差距应远小于 4 倍。"""
        idx = BM25Index(k1=1.5)
        idx.build([
            ("t2", "疏散楼梯"),
            ("t8", "疏散楼梯" * 4),
        ])
        hits = {h.doc_id: h.score for h in idx.search("疏散楼梯")}
        ratio = hits["t8"] / hits["t2"]
        assert ratio < 2.0, f"词频饱和失效，8次/2次得分比 {ratio:.2f}"

    def test_k1越小饱和越快(self):
        def build_and_ratio(k1):
            idx = BM25Index(k1=k1)
            idx.build([("t2", "疏散楼梯"), ("t8", "疏散楼梯" * 4)])
            h = {x.doc_id: x.score for x in idx.search("疏散楼梯")}
            return h["t8"] / h["t2"]

        assert build_and_ratio(0.5) < build_and_ratio(3.0)


class TestParameterValidation:
    def test_k1必须为正(self):
        with pytest.raises(ValueError, match="k1"):
            BM25Index(k1=0)
        with pytest.raises(ValueError, match="k1"):
            BM25Index(k1=-1)

    def test_b必须在零到一之间(self):
        with pytest.raises(ValueError, match="b"):
            BM25Index(b=-0.1)
        with pytest.raises(ValueError, match="b"):
            BM25Index(b=1.1)

    def test_边界值可用(self):
        BM25Index(b=0.0)
        BM25Index(b=1.0)


class TestEdgeCases:
    def test_空文档不导致除零(self):
        idx = BM25Index()
        idx.build([("empty", ""), ("normal", "疏散楼梯")])
        hits = idx.search("疏散楼梯")
        assert [h.doc_id for h in hits] == ["normal"]

    def test_全空文档集(self):
        idx = BM25Index()
        idx.build([("a", ""), ("b", "")])
        assert idx.search("疏散") == []

    def test_空查询(self, corpus):
        idx = BM25Index()
        idx.build(corpus)
        assert idx.search("") == []

    def test_结果稳定可复现(self, corpus):
        idx = BM25Index()
        idx.build(corpus)
        first = [(h.doc_id, h.score) for h in idx.search("建筑")]
        second = [(h.doc_id, h.score) for h in idx.search("建筑")]
        assert first == second
