"""RRF（Reciprocal Rank Fusion）排名融合。

为什么不用加权求和
------------------
两路检索的分数不可直接比较：
  · BM25 分数无上界（可到几十），余弦相似度固定在 [0,1]
  · 直接相加，BM25 会单方面主导结果
  · 用 min-max 或 z-score 归一化，参数依赖当次候选集分布，
    同一查询换个检索范围分数就漂移
  · 融合权重 α 需按场景重调，场景一多就失控

RRF 只用排名位次：
    RRF(d) = Σ_lists  1 / (k + rank_list(d))
天然免疫分数尺度差异，无需调权重。
k=60 是原论文推荐值，起平滑作用，降低第 1 名与第 2 名的过度差距。
"""

from __future__ import annotations

from dataclasses import dataclass

from archspec.search.bm25 import ScoredHit

DEFAULT_K = 60


@dataclass(frozen=True)
class FusedHit:
    """融合后的一条结果，保留分数、两路得分与排名，便于解释排序依据。"""

    doc_id: str
    score: float
    ranks: dict[str, int]        # 检索路名 -> 排名（1 起）
    raw_scores: dict[str, float]  # 检索路名 -> 原始分

    def explain(self) -> str:
        """生成可读的排序依据，供界面展示与答辩讲解。"""
        parts = []
        for name in sorted(self.ranks):
            parts.append(f"{name} 第 {self.ranks[name]} 位")
        return " + ".join(parts)


def reciprocal_rank_fusion(
    ranked_lists: dict[str, list[ScoredHit]],
    top_k: int = 10,
    k: int = DEFAULT_K,
) -> list[FusedHit]:
    """融合多路排名结果。

    参数
        ranked_lists: {路名: [ScoredHit, ...]}，每路已按分数降序
        top_k: 返回条数
        k: 平滑常数，越大越弱化头部差距

    返回
        按融合分降序的结果；同分时按「最佳单路排名」升序，再按 doc_id 稳定排序。
    """
    if top_k < 1:
        return []
    if k < 0:
        raise ValueError("k 不能为负")

    scores: dict[str, float] = {}
    ranks: dict[str, dict[str, int]] = {}
    raws: dict[str, dict[str, float]] = {}

    for list_name, hits in ranked_lists.items():
        for rank, hit in enumerate(hits, start=1):
            scores[hit.doc_id] = scores.get(hit.doc_id, 0.0) + 1.0 / (k + rank)
            ranks.setdefault(hit.doc_id, {})[list_name] = rank
            raws.setdefault(hit.doc_id, {})[list_name] = hit.score

    results = [
        FusedHit(
            doc_id=doc_id,
            score=round(score, 8),
            ranks=ranks.get(doc_id, {}),
            raw_scores=raws.get(doc_id, {}),
        )
        for doc_id, score in scores.items()
    ]

    def sort_key(hit: FusedHit):
        best_rank = min(hit.ranks.values()) if hit.ranks else 10 ** 9
        return (-hit.score, best_rank, hit.doc_id)

    results.sort(key=sort_key)
    return results[:top_k]


def fuse_two(
    keyword_hits: list[ScoredHit],
    semantic_hits: list[ScoredHit],
    top_k: int = 10,
    k: int = DEFAULT_K,
) -> list[FusedHit]:
    """BM25 与语义两路融合的便捷封装。"""
    return reciprocal_rank_fusion(
        {"bm25": keyword_hits, "semantic": semantic_hits},
        top_k=top_k,
        k=k,
    )
