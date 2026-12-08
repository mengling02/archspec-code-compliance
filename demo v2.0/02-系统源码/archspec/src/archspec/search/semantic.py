"""语义检索：可插拔的向量召回层。

默认编码器（ngram-tfidf）：字符 n-gram 的 TF-IDF 向量，零依赖、可离线复现。
可选编码器：实现 SentenceEncoder 协议后通过 register_encoder() 注入，
            可接入 sentence-transformers 等真实中文句向量模型。
LexiconEncoder：词典增强编码器，用术语表与口语映射做同义扩展，
                作为离线环境下「语义侧」的消融对照代理，不是真句向量。
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from archspec.search.bm25 import ScoredHit


@runtime_checkable
class SentenceEncoder(Protocol):
    """句向量编码器协议：输入文本列表，输出等长向量列表。"""
    name: str
    def encode(self, texts: list[str]) -> list[list[float]]: ...


_ACTIVE_ENCODER: SentenceEncoder | None = None


def register_encoder(encoder: SentenceEncoder | None) -> None:
    """注册全局句向量编码器；传 None 恢复默认 n-gram。

    接入真模型示例：
        class STEncoder:
            name = "sentence-transformers"
            def __init__(self, model_name):
                from sentence_transformers import SentenceTransformer
                self.m = SentenceTransformer(model_name)
            def encode(self, texts):
                return self.m.encode(texts).tolist()
        register_encoder(STEncoder("BAAI/bge-small-zh-v1.5"))
    """
    global _ACTIVE_ENCODER
    _ACTIVE_ENCODER = encoder


def active_encoder_name() -> str:
    return _ACTIVE_ENCODER.name if _ACTIVE_ENCODER else "ngram-tfidf"


def _ngrams(text: str, n: int = 2) -> list[str]:
    grams: list[str] = []
    for run in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", (text or "").lower()):
        if len(run) < n:
            grams.append(run)
            continue
        grams.extend(run[i:i + n] for i in range(len(run) - n + 1))
    return grams


class NgramEncoder:
    """默认编码器标识，实际稀疏逻辑由 VectorIndex 特判处理。"""
    name = "ngram-tfidf"


class LexiconEncoder:
    """词典增强编码器：用术语表与口语映射做同义扩展的轻量代理。

    这不是真句向量，只是「同义词扩展」的代理实现，
    用于离线环境下的消融对照。文档如实说明。
    """
    name = "lexicon-expanded"

    def __init__(self, n: int = 2) -> None:
        from archspec.search.keywords import COLLOQUIAL_MAP, TERM_LEXICON
        self.n = n
        self.map = list(COLLOQUIAL_MAP)
        self.terms = list(TERM_LEXICON)
        self._idf: dict[str, float] = {}

    def expand(self, text: str) -> str:
        out = text
        for aliases, terms in self.map:
            if any(a in text for a in aliases):
                out += " " + " ".join(terms)
        for term in self.terms:
            if term in text:
                out += " " + term
        return out


@dataclass(frozen=True)
class _VectorDoc:
    doc_id: str
    weights: dict[str, float]
    norm: float


class VectorIndex:
    """向量索引，接口与 BM25Index 对齐以便融合。

    默认内置 n-gram；register_encoder() 注册真模型后自动切换。
    """

    def __init__(self, n: int = 2, encoder: SentenceEncoder | None = None) -> None:
        if n < 1:
            raise ValueError("n 必须为正整数")
        self.n = n
        self.encoder = encoder
        self.cache_dir: Path | None = None
        self._docs: list[_VectorDoc] = []
        self._built = False

    @property
    def encoder_name(self) -> str:
        return (self.encoder or _ACTIVE_ENCODER).name if (self.encoder or _ACTIVE_ENCODER) else "ngram-tfidf"

    def build(self, documents: list[tuple[str, str]], cache_dir: Path | None = None) -> None:
        """建索引。cache_dir 非空时缓存真模型向量，避免重启重算（BGE 需 65 秒）。"""
        enc = self.encoder or _ACTIVE_ENCODER
        cd = cache_dir or self.cache_dir
        if enc is not None and not isinstance(enc, (NgramEncoder, LexiconEncoder)):
            self._build_dense(documents, enc, cd)
        else:
            self._build_sparse(documents, enc)
        self._built = True

    def _build_sparse(self, documents, enc) -> None:
        expander = enc.expand if isinstance(enc, LexiconEncoder) else (lambda x: x)
        raw: list[Counter] = []
        df: Counter = Counter()
        for _id, text in documents:
            g = Counter(_ngrams(expander(text), self.n))
            raw.append(g); df.update(g.keys())
        total = len(documents) or 1
        self._idf = {x: math.log((1 + total) / (1 + d)) + 1.0 for x, d in df.items()}
        self._docs = []
        for (doc_id, _text), grams in zip(documents, raw):
            w = {x: tf * self._idf.get(x, 1.0) for x, tf in grams.items()}
            self._docs.append(_VectorDoc(doc_id, w, math.sqrt(sum(v*v for v in w.values()))))

    def _build_dense(self, documents, enc, cache_dir: Path | None = None) -> None:
        import json
        cached = None
        cache_file = None
        if cache_dir is not None:
            cache_dir.mkdir(parents=True, exist_ok=True)
            # 缓存键：编码器名 + 文档数 + 首末 doc_id，结构变了就失效
            sig = f"{enc.name}_{len(documents)}_{documents[0][0]}_{documents[-1][0]}"
            import hashlib
            cache_file = cache_dir / (hashlib.md5(sig.encode()).hexdigest() + ".json")
            if cache_file.exists():
                try:
                    cached = json.loads(cache_file.read_text(encoding="utf-8"))
                except Exception:
                    cached = None
        if cached is not None and len(cached) == len(documents):
            vecs = cached
        else:
            vecs = enc.encode([t for _, t in documents])
            if cache_file is not None:
                try:
                    cache_file.write_text(json.dumps(vecs), encoding="utf-8")
                except Exception:
                    pass
        self._docs = []
        for (doc_id, _text), v in zip(documents, vecs):
            self._docs.append(_VectorDoc(doc_id, {str(i): x for i, x in enumerate(v)}, math.sqrt(sum(x*x for x in v))))

    def _vec_query(self, query: str):
        enc = self.encoder or _ACTIVE_ENCODER
        if enc is not None and not isinstance(enc, (NgramEncoder, LexiconEncoder)):
            v = enc.encode([query])[0]
            return {str(i): x for i, x in enumerate(v)}, math.sqrt(sum(x*x for x in v))
        expander = enc.expand if isinstance(enc, LexiconEncoder) else (lambda x: x)
        grams = Counter(_ngrams(expander(query), self.n))
        w = {x: tf * self._idf.get(x, 1.0) for x, tf in grams.items() if x in self._idf}
        return w, math.sqrt(sum(v*v for v in w.values()))

    def search(self, query: str, top_k: int = 10) -> list[ScoredHit]:
        if not self._built:
            raise RuntimeError("索引尚未建立，请先调用 build()")
        if top_k < 1:
            return []
        qw, qn = self._vec_query(query)
        if qn == 0.0:
            return []
        hits: list[ScoredHit] = []
        for doc in self._docs:
            if doc.norm == 0.0:
                continue
            dot = 0.0
            for g, w in qw.items():
                dw = doc.weights.get(g)
                if dw:
                    dot += w * dw
            if dot > 0:
                hits.append(ScoredHit(doc_id=doc.doc_id, score=round(dot / (qn * doc.norm), 6)))
        hits.sort(key=lambda h: (-h.score, h.doc_id))
        return hits[:top_k]