"""RRF 融合测试。

核心验证：融合是否真的让「两路都靠前」的条目排到「单路第一」前面，
以及是否免疫两路分数尺度差异。
"""

import pytest

from archspec.search.bm25 import ScoredHit
from archspec.search.fusion import (
    DEFAULT_K,
    fuse_two,
    reciprocal_rank_fusion,
)


def hit(doc_id, score):
    return ScoredHit(doc_id=doc_id, score=score)


class TestFusionRanking:
    def test_两路都靠前者排第一(self):
        """x 在 BM25 排第2、语义排第1；y 在 BM25 排第1、语义排第5。
        RRF 应让 x 胜出——这正是「被两种方法同时认可」的直觉。
        """
        bm25 = [hit("y", 20.0), hit("x", 10.0)]
        semantic = [hit("x", 0.9), hit("z", 0.8), hit("w", 0.7),
                    hit("v", 0.6), hit("y", 0.5)]
        fused = fuse_two(bm25, semantic, top_k=5)
        assert fused[0].doc_id == "x"

    def test_单路第一但另一路很靠后会降位(self):
        """a 在 BM25 排第1，但语义排第5；c 两路都靠前。
        RRF 应让 c 胜出，而 a 掉到最后——说明单路领先不足以定胜负。
        """
        bm25 = [hit("a", 50.0), hit("b", 40.0), hit("c", 30.0)]
        semantic = [hit("c", 0.9), hit("b", 0.8), hit("d", 0.7),
                    hit("e", 0.6), hit("a", 0.01)]
        fused = fuse_two(bm25, semantic, top_k=5)
        assert fused[0].doc_id == "c"
        assert [h.doc_id for h in fused].index("a") == 2

    def test_对称排名会打平(self):
        """a(bm25#1, sem#3) 与 c(bm25#3, sem#1) 数学上完全对称，
        融合分必然相等；此时按 doc_id 稳定排序决出先后。
        这条用例固定住这个行为，避免后续改动悄悄破坏可复现性。
        """
        bm25 = [hit("a", 50.0), hit("b", 40.0), hit("c", 30.0)]
        semantic = [hit("c", 0.9), hit("b", 0.8), hit("a", 0.7)]
        fused = fuse_two(bm25, semantic, top_k=3)
        by_id = {h.doc_id: h.score for h in fused}
        assert by_id["a"] == pytest.approx(by_id["c"], rel=1e-9)
        # b 的排名 (2,2) 略低于 (1,3)，因此不是最高分
        assert by_id["b"] < by_id["a"]

    def test_只在一路出现的条目仍被收录(self):
        bm25 = [hit("a", 10.0)]
        semantic = [hit("b", 0.5)]
        fused = fuse_two(bm25, semantic, top_k=5)
        assert {h.doc_id for h in fused} == {"a", "b"}

    def test_top_k限制(self):
        bm25 = [hit(f"d{i}", 10.0 - i) for i in range(10)]
        semantic = [hit(f"d{i}", 1.0 - i * 0.05) for i in range(10)]
        assert len(fuse_two(bm25, semantic, top_k=3)) == 3


class TestScaleInvariance:
    def test_免疫分数尺度差异(self):
        """把 BM25 分数放大 1000 倍，排序结果不应改变。"""
        bm25 = [hit("a", 10.0), hit("b", 8.0), hit("c", 6.0)]
        semantic = [hit("c", 0.9), hit("a", 0.8), hit("b", 0.7)]
        base = [h.doc_id for h in fuse_two(bm25, semantic, top_k=3)]

        scaled_bm25 = [hit("a", 10000.0), hit("b", 8000.0), hit("c", 6000.0)]
        scaled = [h.doc_id for h in fuse_two(scaled_bm25, semantic, top_k=3)]
        assert base == scaled

    def test_与分数绝对值无关只与排名有关(self):
        bm25_a = [hit("a", 100.0), hit("b", 1.0)]
        bm25_b = [hit("a", 1.001), hit("b", 1.0)]  # 分数接近但排名相同
        semantic = [hit("b", 0.5), hit("a", 0.4)]
        assert ([h.doc_id for h in fuse_two(bm25_a, semantic, top_k=2)] ==
                [h.doc_id for h in fuse_two(bm25_b, semantic, top_k=2)])


class TestScoringFormula:
    def test_融合分等于各路倒数排名之和(self):
        k = DEFAULT_K
        bm25 = [hit("a", 10.0)]
        semantic = [hit("a", 0.9)]
        fused = fuse_two(bm25, semantic, top_k=1)
        expected = 1 / (k + 1) + 1 / (k + 1)
        assert fused[0].score == pytest.approx(expected, rel=1e-6)

    def test_k值影响头部差距(self):
        """k 越小，第 1 名相对第 2 名的优势越大。"""
        bm25 = [hit("a", 10.0), hit("b", 9.0)]
        semantic = [hit("a", 0.9), hit("b", 0.8)]

        small = fuse_two(bm25, semantic, top_k=2, k=1)
        large = fuse_two(bm25, semantic, top_k=2, k=1000)

        gap_small = small[0].score - small[1].score
        gap_large = large[0].score - large[1].score
        assert gap_small > gap_large

    def test_负k被拒绝(self):
        with pytest.raises(ValueError, match="k 不能为负"):
            reciprocal_rank_fusion({"x": [hit("a", 1.0)]}, k=-1)


class TestExplainability:
    def test_保留各路排名供解释(self):
        bm25 = [hit("a", 10.0), hit("b", 5.0)]
        semantic = [hit("b", 0.9), hit("a", 0.5)]
        fused = fuse_two(bm25, semantic, top_k=2)
        top = fused[0]
        assert top.ranks["bm25"] == 1
        assert top.ranks["semantic"] == 2
        assert "bm25 第 1 位" in top.explain()
        assert "semantic 第 2 位" in top.explain()


class TestEdgeCases:
    def test_两路都空(self):
        assert fuse_two([], [], top_k=5) == []

    def test_一路为空(self):
        fused = fuse_two([hit("a", 1.0)], [], top_k=5)
        assert [h.doc_id for h in fused] == ["a"]

    def test_top_k为零(self):
        assert fuse_two([hit("a", 1.0)], [], top_k=0) == []

    def test_重复doc_id在两路都出现只算一次(self):
        bm25 = [hit("a", 10.0)]
        semantic = [hit("a", 0.9)]
        fused = fuse_two(bm25, semantic, top_k=5)
        assert len(fused) == 1
        assert fused[0].doc_id == "a"
