"""检索质量验收：同时检查召回与拒答两侧。

分为三组：
  A 自然语言问句   —— 必须召回（防止长问句被覆盖率误杀）
  B 关键词         —— 必须召回
  C 无关查询       —— 必须拒答（防止单词命中误放）

每项都打印覆盖率与命中数，便于定位阈值是否合适。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from sqlalchemy.orm import sessionmaker  # noqa: E402

from archspec.search.tokenizer import tokenize, unique_terms  # noqa: E402
from archspec.service import AppService  # noqa: E402
from archspec.storage.models import create_engine  # noqa: E402

A_NATURAL = [
    "疏散楼梯的最小净宽是多少",
    "楼梯的梯段净宽应该怎么算",
    "无障碍坡道的坡度限值是多少",
    "防火分区的最大面积是多少",
    "地下室的净高要求是什么",
    "建筑的耐火等级怎么确定",
    "办公建筑的室内净高不应低于多少",
]
B_KEYWORD = [
    "疏散楼梯净宽", "疏散走道", "梯段净宽", "无障碍坡道", "扶手高度",
    "防火分区面积", "耐火等级", "室内净高", "层高", "安全出口",
]
C_UNRELATED = [
    "窗地面积比", "采光系数", "日照间距", "楼板厚度", "电梯数量",
    "今天天气怎么样", "完全不相关的词汇xyz", "混凝土强度等级", "钢筋保护层",
]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    db = ROOT / "data" / "app.db"
    engine = create_engine(str(db))
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    service = AppService(sf, db_path=str(db))
    service.ensure_index()

    failures: list[str] = []

    def run(title: str, cases: list[str], should_hit: bool) -> None:
        print(f"\n=== {title} ===")
        for q in cases:
            hits = service.search(q, top_k=3)["hits"]
            got = len(hits) > 0
            ok = got == should_hit
            if not ok:
                failures.append(f"{title}:{q}")
            qt = set(unique_terms(q))
            mark = "OK  " if ok else "FAIL"
            detail = ""
            if hits:
                # 用首条计算覆盖率，解释为何召回
                clause = hits[0]
                dt = set(tokenize(clause["text"] + " " + clause.get("title", "")))
                inter = len(qt & dt)
                cov = inter / len(qt) if qt else 0
                detail = f"首条=第{clause['clause_no']}条 命中{inter}/{len(qt)}={cov:.2f}"
            else:
                detail = f"0 条（共 {len(qt)} 个词项）"
            print(f"  [{mark}] {q:<24s} {detail}")

    run("A 自然语言问句（应召回）", A_NATURAL, True)
    run("B 关键词（应召回）", B_KEYWORD, True)
    run("C 无关查询（应拒答）", C_UNRELATED, False)

    print("\n" + "=" * 60)
    if failures:
        print(f"失败 {len(failures)} 项：")
        for f in failures:
            print("  -", f)
        return 1
    print("全部通过：召回与拒答两侧均符合预期")
    return 0


if __name__ == "__main__":
    sys.exit(main())
