"""BM25 稀疏检索。

按 Okapi BM25 计算条文与查询的相关度，三个因子各自解决一个问题：

    score(D, Q) = Σ_{q ∈ Q} IDF(q) · tf(q,D)·(k1+1)
                  ─────────────────────────────────────
                  tf(q,D) + k1·(1 - b + b·|D|/avgdl)

    IDF(q) = ln( 1 + (N - n(q) + 0.5) / (n(q) + 0.5) )

IDF      词项稀有性：越少见的词越有区分度
k1       词频饱和：同一词出现十次不该是出现一次的十倍
b        长度归一：长条文天然词多，按 |D|/avgdl 折回

参数经网格搜索确定（见 scripts/grid_search.py），默认 k1=1.5、b=0.75。
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

from archspec.search.tokenizer import tokenize, unique_terms


@dataclass(frozen=True)
class ScoredHit:
    """一次检索命中。score 只在本次结果内部可比。"""

    doc_id: str
    score: float


@dataclass(frozen=True)
class _Doc:
    """建好索引的文档：词频表 + 长度。"""

    doc_id: str
    term_freqs: Counter
    length: int


class BM25Index:
    """可复用的 BM25 索引。

    建索引时一次性统计词频与文档频次，之后每次查询只做打分，
    避免每次检索都重新扫全部条文。
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        if k1 <= 0:
            raise ValueError("k1 必须为正数")
        if not 0.0 <= b <= 1.0:
            raise ValueError("b 必须落在 [0, 1]")
        self.k1 = k1
        self.b = b
        self._docs: list[_Doc] = []
        self._doc_freq: Counter = Counter()
        self._avg_length: float = 0.0
        self._built = False

    # ---------------------------------------------------------------- 建索引
    def build(self, documents: list[tuple[str, str]]) -> None:
        """用 (doc_id, text) 列表重建索引。"""
        self._docs = []
        self._doc_freq = Counter()

        for doc_id, text in documents:
            terms = tokenize(text)
            if not terms:
                # 空条文仍要收录，否则 doc_id 查不到（页码溯源会断）
                self._docs.append(_Doc(doc_id, Counter(), 0))
                continue
            freqs = Counter(terms)
            self._docs.append(_Doc(doc_id, freqs, len(terms)))
            # 文档频次按「出现过该词的文档数」统计，同一文档内重复只算一次
            self._doc_freq.update(freqs.keys())

        total = sum(d.length for d in self._docs)
        self._avg_length = (total / len(self._docs)) if self._docs else 0.0
        self._built = True

    @property
    def doc_count(self) -> int:
        return len(self._docs)

    @property
    def average_length(self) -> float:
        return self._avg_length

    def _idf(self, term: str) -> float:
        """词项稀有性。加入 1+ 是为了让 IDF 恒为正，避免超高频词产生负分。"""
        n = self._doc_freq.get(term, 0)
        if n == 0:
            return 0.0
        return math.log(1 + (self.doc_count - n + 0.5) / (n + 0.5))

    # ---------------------------------------------------------------- 查询
    def search(self, query: str, top_k: int = 10) -> list[ScoredHit]:
        """返回得分大于 0 的前 top_k 条，按分数降序。"""
        if not self._built:
            raise RuntimeError("索引尚未建立，请先调用 build()")
        if top_k < 1:
            return []

        terms = unique_terms(query)
        if not terms:
            return []

        # 查询词里索引中不存在的直接跳过，避免无谓遍历
        weighted = [(t, self._idf(t)) for t in terms]
        weighted = [(t, w) for t, w in weighted if w > 0.0]
        if not weighted:
            return []

        hits: list[ScoredHit] = []
        for doc in self._docs:
            score = 0.0
            for term, idf in weighted:
                tf = doc.term_freqs.get(term, 0)
                if tf == 0:
                    continue
                if self._avg_length > 0:
                    length_norm = 1 - self.b + self.b * doc.length / self._avg_length
                else:
                    length_norm = 1.0
                score += idf * (tf * (self.k1 + 1)) / (tf + self.k1 * length_norm)
            if score > 0:
                hits.append(ScoredHit(doc_id=doc.doc_id, score=round(score, 6)))

        # 分数相同时按 doc_id 稳定排序，保证结果可复现
        hits.sort(key=lambda h: (-h.score, h.doc_id))
        return hits[:top_k]
