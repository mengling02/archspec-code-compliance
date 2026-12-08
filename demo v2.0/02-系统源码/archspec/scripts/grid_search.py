"""BM25 参数网格搜索 + 消融实验：基于真实规范库，不依赖演示口径。

这是开题报告「算法环节具备可量化的对照实验设计」的落地实现，
也是设计文档中 k1=1.5、b=0.75 取值依据的来源。

修复说明（对照核查表第 7 项）
--------------------------------
早期版本从演示 PDF 切出 18 条语料，题库写的是「5.5.2 疏散楼梯」这类
演示条号，与真实库（722 条、条号形如 7.1.4）完全对不上 —— 参数实验
等于在虚拟数据上做，结论不可信。本版改为：
  ① 语料直接读 data/app.db 的真实条文；
  ② 题库用真实库里存在的条号，并校验每条都能索引到；
  ③ 补消融实验：BM25 单路 / 向量单路 / RRF 融合三组对照，
     输出 Recall@10 与 MRR，验证「融合优于单路」。

指标
----
Recall@K  正确条文是否出现在前 K 位
MRR       首个正确命中的排名倒数
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from archspec.search.bm25 import BM25Index  # noqa: E402
from archspec.search.fusion import fuse_two  # noqa: E402
from archspec.search.semantic import VectorIndex  # noqa: E402
from archspec.storage.models import create_engine, init_schema  # noqa: E402

# (问题, 真实库中的规范编号, 应命中的条号)
# 全部来自已入库的 5 部规范，条号经 DB 校验存在。
QUESTIONS: list[tuple[str, str, str]] = [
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

K1_GRID = (0.9, 1.2, 1.5, 1.8, 2.1)
B_GRID = (0.5, 0.65, 0.75, 0.85, 1.0)


@dataclass
class Score:
    k1: float
    b: float
    recall: float
    mrr: float

    @property
    def combined(self) -> float:
        return (self.recall + self.mrr) / 2


def load_corpus():
    """从真实数据库加载条文与规范编号，同时校验题库条号存在。"""
    db = ROOT / "data" / "app.db"
    engine = create_engine(str(db))
    init_schema(engine)
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    import archspec.storage.models as M
    with sf() as s:
        rows = s.execute(
            sa.select(M.ClauseRow, M.Standard.code)
            .join(M.Standard, M.ClauseRow.standard_id == M.Standard.id)
            .where(M.Standard.content_status == "ready")
        ).all()

    docs = []
    meta = {}
    for clause, code in rows:
        did = f"{clause.standard_id}:{clause.clause_no}@{clause.page}"
        docs.append((did, (clause.title or "") + "\n" + (clause.text or "")))
        meta[did] = (clause.clause_no, code)

    # 校验题库：每个期望条号必须真实存在
    present = {(n, c) for n, c in meta.values()}
    valid = []
    for q, code, no in QUESTIONS:
        if (no, code) in present:
            valid.append((q, code, no))
        else:
            print(f"[warn] 题库条号不存在，已跳过：{code} 第{no}条 ({q})")
    return docs, meta, valid


def _score(ranked_ids, expected, meta, top_k=10):
    """计算一对命中结果。"""
    hit = 0
    rr = 0.0
    for rank, did in enumerate(ranked_ids[:top_k], start=1):
        no, _code = meta.get(did, ("", ""))
        if no == expected:
            hit = 1
            rr = 1.0 / rank
            break
    return hit, rr


def evaluate_bm25(docs, meta, valid, k1, b, top_k=10) -> Score:
    index = BM25Index(k1=k1, b=b)
    index.build(docs)
    hits = rr_sum = 0
    for q, _code, no in valid:
        h, r = _score([x.doc_id for x in index.search(q, top_k)], no, meta, top_k)
        hits += h; rr_sum += r
    n = max(1, len(valid))
    return Score(k1=k1, b=b, recall=hits/n, mrr=rr_sum/n)


def ablation(docs, meta, valid, top_k=10):
    """消融实验：BM25 单路 / 向量单路 / RRF 融合。

    验证设计文档中「RRF 融合优于单路」的论断，
    而不是只写一句设计选择。
    """
    bm = BM25Index(k1=1.5, b=0.75); bm.build(docs)
    vec = VectorIndex(n=2); vec.build(docs)

    rows = []
    for name in ("bm25", "vector", "rrf"):
        hits = rr_sum = 0
        for q, _code, no in valid:
            b_hits = bm.search(q, top_k)
            v_hits = vec.search(q, top_k)
            if name == "bm25":
                ids = [x.doc_id for x in b_hits]
            elif name == "vector":
                ids = [x.doc_id for x in v_hits]
            else:
                ids = [x.doc_id for x in fuse_two(b_hits, v_hits, top_k)]
            h, r = _score(ids, no, meta, top_k)
            hits += h; rr_sum += r
        n = max(1, len(valid))
        rows.append((name, hits/n, rr_sum/n))
    return rows


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    docs, meta, valid = load_corpus()
    if not docs or not valid:
        print("语料或题库为空，请先运行 import_real_standards.py 建库")
        return 1
    print(f"语料：{len(docs)} 条真实条文，{len(valid)} 个有效评测问题")
    print(f"网格：k1 {len(K1_GRID)} 档 x b {len(B_GRID)} 档 = {len(K1_GRID)*len(B_GRID)} 组\n")

    scores = [evaluate_bm25(docs, meta, valid, k1, b) for k1 in K1_GRID for b in B_GRID]
    scores.sort(key=lambda s: (-s.combined, -s.recall, s.k1))
    print(f"{'k1':>5s} {'b':>6s} {'Recall@10':>10s} {'MRR':>8s} {'综合':>8s}")
    print("-" * 42)
    for s in scores:
        print(f"{s.k1:>5.2f} {s.b:>6.2f} {s.recall:>10.3f} {s.mrr:>8.3f} {s.combined:>8.3f}")

    best = scores[0]
    print("-" * 42)
    print(f"最优：k1={best.k1}, b={best.b} (Recall={best.recall:.3f}, MRR={best.mrr:.3f})")
    default = next((s for s in scores if s.k1 == 1.5 and s.b == 0.75), None)
    if default:
        print(f"默认：k1=1.50, b=0.75 (Recall={default.recall:.3f}, MRR={default.mrr:.3f})")
        print(f"相对默认：{best.combined - default.combined:+.3f}")

    print("\n=== 消融实验：融合 vs 单路 ===")
    for name, rec, mrr in ablation(docs, meta, valid):
        print(f"  {name:8s}  Recall={rec:.3f}  MRR={mrr:.3f}")
    print("\n说明：题库来自真实入库规范，条号经校验；结论基于真实语料，"
          "但仍属小规模评测，不宜外推到全量规范。")
    return 0


if __name__ == "__main__":
    sys.exit(main())