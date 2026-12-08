"""检索引擎：编排 BM25 + 向量双路召回、RRF 融合、条号精确匹配。

对外只暴露一个 retrieve() 接口，便于替换算法实现与单元测试。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from archspec.clauses.chunker import Clause
from archspec.search.bm25 import BM25Index, ScoredHit
from archspec.search.fusion import FusedHit, fuse_two
from archspec.search.semantic import VectorIndex
from archspec.search.tokenizer import normalize_clause_no, tokenize, unique_terms


@dataclass
class RetrievalResult:
    """一次检索的完整结果，保留中间态以便解释与评测。"""

    hits: list[FusedHit]
    bm25: list[ScoredHit]
    semantic: list[ScoredHit]
    exact: list[ScoredHit]          # 条号精确命中
    clauses: dict[str, Clause] = field(default_factory=dict)

    def clause_list(self, top_k: int = 10) -> list[Clause]:
        """按融合顺序返回条文对象。"""
        out = []
        for hit in self.hits[:top_k]:
            clause = self.clauses.get(hit.doc_id)
            if clause is not None:
                out.append(clause)
        return out


class SearchEngine:
    """条文检索引擎。

    用法：
        engine = SearchEngine()
        engine.index(clauses)          # 全量建索引
        result = engine.retrieve("疏散楼梯最小净宽", top_k=10)
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75, ngram: int = 2,
                 vector_index: VectorIndex | None = None) -> None:
        self.bm25 = BM25Index(k1=k1, b=b)
        # 允许注入预配置编码器的向量索引（如 BGE ONNX）。
        # 默认 None 时用内置 n-gram，保证零依赖可复现。
        self.vector = vector_index if vector_index is not None else VectorIndex(n=ngram)
        self._clauses: dict[str, Clause] = {}
        self._by_no: dict[str, list[str]] = {}
        self._indexed = False

    # ---------------------------------------------------------------- 建索引
    @staticmethod
    def make_doc_id(clause: Clause) -> str:
        base = f"{clause.document_id}:{clause.clause_no}"
        # 同一条号可能在不同规范出现，页码进一步区分
        return f"{base}@{clause.page}"

    def index(self, clauses: list[Clause]) -> int:
        """全量重建索引，返回收录条数。"""
        self._clauses = {}
        self._by_no = {}
        documents: list[tuple[str, str]] = []

        for clause in clauses:
            doc_id = self.make_doc_id(clause)
            # 极少数情况下 doc_id 重复（同页重复录同一条号），加序号区分
            if doc_id in self._clauses:
                suffix = 2
                while f"{doc_id}#{suffix}" in self._clauses:
                    suffix += 1
                doc_id = f"{doc_id}#{suffix}"

            self._clauses[doc_id] = clause
            self._by_no.setdefault(clause.clause_no, []).append(doc_id)
            documents.append((doc_id, clause.searchable_text))

        self.bm25.build(documents)
        self.vector.build(documents)
        self._indexed = True
        return len(documents)

    @property
    def clause_count(self) -> int:
        return len(self._clauses)

    def get_clause(self, doc_id: str) -> Clause | None:
        return self._clauses.get(doc_id)

    # ---------------------------------------------------------------- 检索
    def retrieve(
        self,
        query: str,
        top_k: int = 10,
        candidate_k: int = 20,
        *,
        use_exact: bool = True,
        min_overlap: int = 2,
        min_coverage: float = 0.6,
    ) -> RetrievalResult:
        """混合检索。

        参数
            query: 查询串，可以是关键词、条号或自然语言
            top_k: 最终返回条数
            candidate_k: 每一路召回的候选数，应 >= top_k
            use_exact: 是否启用条号精确命中
            min_overlap: 至少命中的实词个数
            min_coverage: 或条件 —— 命中比例达到此值也算相关

        相关度门槛为什么是两个条件取「或」
        ------------------------------------
        只用覆盖率会误杀自然语言问句。实测：
            查询「疏散楼梯的最小净宽是多少」
            切词 -> [疏散, 散楼, 楼梯, 梯的, 的最, 最小, 小净, 净宽, 宽是, 是多, 多少]
            条文 5.5.2 命中 [疏散, 楼梯, 净宽, 散楼, 梯的] 共 5 个
            覆盖率仅 5/11 = 0.45，低于 0.5，于是正确答案被判成缺口。
        问题在于「梯的」「的最」「是多」「多少」这类跨词二元组并非实词，
        把分母撑大了。

        只用绝对数又会误放：查询「窗地面积比」切成
        [窗地, 地面, 面积, 积比]，若只要 1 个词命中，
        「每个防火分区的最大允许建筑面积」就会因含「面积」而返回。

        因此取两者之或：
            · 命中的实词数 >= min_overlap(2)，或
            · 命中比例 >= min_coverage(0.6)
        前者放行自然语言长问句（实词够多），
        后者放行短查询（比例够高）。
        单一实词的查询（如「楼梯」）若只命中 1 个词、比例为 1.0，
        由覆盖率条件放行。
        """
        if not self._indexed:
            raise RuntimeError("引擎尚未建立索引，请先调用 index()")
        if top_k < 1:
            return RetrievalResult([], [], [], [])

        candidate_k = max(candidate_k, top_k)

        bm25_hits = self.bm25.search(query, top_k=candidate_k)
        semantic_hits = self.vector.search(query, top_k=candidate_k)

        # ---- 相关度门槛：实词命中数或覆盖率任一达标即视为相关
        query_terms = set(unique_terms(query))
        if query_terms and (min_overlap > 0 or min_coverage > 0):
            def relevant(doc_id: str) -> bool:
                clause = self._clauses.get(doc_id)
                if clause is None:
                    return False
                doc_terms = set(tokenize(clause.searchable_text))
                overlap = len(query_terms & doc_terms)
                coverage = overlap / len(query_terms)
                return overlap >= min_overlap or coverage >= min_coverage

            bm25_hits = [h for h in bm25_hits if relevant(h.doc_id)]
            semantic_hits = [h for h in semantic_hits if relevant(h.doc_id)]

        # ---- 条号精确命中：查询「第 5.5.2 条」时直接定位
        exact_hits: list[ScoredHit] = []
        if use_exact:
            no = normalize_clause_no(query)
            if no and no in self._by_no:
                exact_hits = [
                    ScoredHit(doc_id=d, score=1.0) for d in self._by_no[no]
                ]

        fused = fuse_two(bm25_hits, semantic_hits, top_k=candidate_k)

        # 精确命中提到最前，且不重复
        if exact_hits:
            exact_ids = [h.doc_id for h in exact_hits]
            seen = set(exact_ids)
            fused = [
                FusedHit(doc_id=d, score=1.0, ranks={"exact": i + 1}, raw_scores={"exact": 1.0})
                for i, d in enumerate(exact_ids)
            ] + [h for h in fused if h.doc_id not in seen]

        return RetrievalResult(
            hits=fused[:top_k],
            bm25=bm25_hits,
            semantic=semantic_hits,
            exact=exact_hits,
            clauses=dict(self._clauses),
        )

    # ---------------------------------------------------------------- 评测支持
    def retrieve_ids(self, query: str, top_k: int = 10) -> list[str]:
        """只返回 doc_id 列表，供评测脚本批量调用。"""
        return [h.doc_id for h in self.retrieve(query, top_k=top_k).hits]
