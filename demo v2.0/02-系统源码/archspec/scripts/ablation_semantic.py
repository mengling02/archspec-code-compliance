"""语义编码器消融实验：只在现有规范库（data/app.db）上跑。

三组对照：
  1. ngram     —— 默认字符 n-gram TF-IDF（零依赖基线）
  2. lexicon   —— 词典增强（术语表 + 口语映射的同义扩展代理）
  3. bge       —— BGE-small-zh ONNX 真句向量（模型存在时才跑）

每组再对比：向量单路 / BM25 单路 / RRF 融合，
回答两个问题：换真模型有没有提升？融合是否优于单路？

题库来自真实入库规范的 10 个问答对，条号经校验存在。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from archspec.search.bm25 import BM25Index  # noqa: E402
from archspec.search.fusion import fuse_two  # noqa: E402
from archspec.search.semantic import (  # noqa: E402
    LexiconEncoder, NgramEncoder, VectorIndex, register_encoder,
)
from archspec.storage.models import ClauseRow, Standard, create_engine  # noqa: E402

QUESTIONS = [
    ("疏散楼梯净宽", "GB 55037-2022", "7.1.4"),
    ("疏散走道最小净宽", "GB 55037-2022", "7.1.5"),
    ("梯段净宽", "GB 50352-2019", "6.8.2"),
    ("防火分区最大面积", "GB 55037-2022", "4.1.2"),
    ("耐火等级确定", "GB 55037-2022", "5.1.2"),
    ("安全出口数量", "GB 55037-2022", "7.1.2"),
    ("无障碍坡道坡度", "GB 55019-2021", "2.3.1"),
    ("无障碍扶手高度", "GB 55019-2021", "2.8.1"),
    ("室内净高", "GB 50352-2019", "6.3.3"),
    ("建筑高度计算", "GB 55031-2022", "4.1.1"),
]


def load_corpus():
    db = ROOT / "data" / "app.db"
    engine = create_engine(str(db))
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    with sf() as s:
        rows = s.execute(
            sa.select(ClauseRow, Standard.code)
            .join(Standard, ClauseRow.standard_id == Standard.id)
            .where(Standard.content_status == "ready")
        ).all()
    docs, meta = [], {}
    for c, code in rows:
        did = f"{c.standard_id}:{c.clause_no}@{c.page}"
        docs.append((did, (c.title or "") + "\n" + (c.text or "")))
        meta[did] = (c.clause_no, code)
    present = set(meta.values())
    valid = [(q, no) for q, code, no in QUESTIONS if (no, code) in present]
    return docs, meta, valid


def metrics(ids_fn, meta, valid, top_k=10):
    hit = rr = 0
    for q, expected in valid:
        ids = ids_fn(q, top_k)
        for rank, did in enumerate(ids[:top_k], 1):
            if meta.get(did, ("", ""))[0] == expected:
                hit += 1; rr += 1.0 / rank; break
    n = max(1, len(valid))
    return hit / n, rr / n


def run_group(name, docs, meta, valid, encoder):
    """跑一组编码器：向量单路 / BM25 单路 / RRF 融合。"""
    t0 = time.time()
    register_encoder(encoder)
    vec = VectorIndex()
    vec.build(docs)
    bm = BM25Index()
    bm.build(docs)
    build_s = time.time() - t0

    def v_ids(q, k): return [h.doc_id for h in vec.search(q, k)]
    def b_ids(q, k): return [h.doc_id for h in bm.search(q, k)]
    def f_ids(q, k):
        return [h.doc_id for h in fuse_two(bm.search(q, k), vec.search(q, k), k)]

    print(f"--- 编码器: {name}  (建索引 {build_s:.2f}s) ---")
    for label, fn in [("向量单路", v_ids), ("BM25单路", b_ids), ("RRF融合", f_ids)]:
        rec, mrr = metrics(fn, meta, valid)
        print(f"  {label:8s}  Recall@10={rec:.3f}  MRR={mrr:.3f}")
    register_encoder(None)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    docs, meta, valid = load_corpus()
    if not docs or not valid:
        print("语料或题库为空，请先建库")
        return 1
    print(f"语料：{len(docs)} 条真实条文，{len(valid)} 个有效问题\n")

    run_group("ngram(基线)", docs, meta, valid, NgramEncoder())
    run_group("lexicon(词典增强)", docs, meta, valid, LexiconEncoder())

    # BGE 真模型：存在才跑，缺失时如实标注
    from pathlib import Path
    mdir = ROOT / "models" / "bge-small-zh"
    if (mdir / "model_optimized.onnx").exists():
        try:
            from archspec.search.bge_encoder import BgeOnnxEncoder
            run_group("bge-small-zh(ONNX真模型)", docs, meta, valid, BgeOnnxEncoder(mdir))
        except Exception as e:
            print(f"BGE 模型加载失败，跳过：{e}")
    else:
        print("--- BGE 模型缺失，跳过真模型组（可下载 Qdrant/bge-small-zh-v1.5 后重跑）---")

    print("\n说明：全部实验只在现有规范库上运行，未引入外部语料。")
    return 0


if __name__ == "__main__":
    sys.exit(main())