"""批量导入规范 PDF：把一整个目录的规范原件入库。

为什么单独做这个脚本
------------------
界面上一次只能传一个 PDF，而规范库要成规模地补正文时，
通常是手里攒了一批官方 PDF。逐个点上传既慢又容易漏。

官方渠道不提供 PDF 下载（实测：国标全文公开系统只有在线预览，
下载接口返回 HTML；第三方站点有真人验证反爬），
所以正文只能人工取得 —— 这个脚本负责的是「取得之后」那一步。

用法：
    python scripts/import_standards.py "D:/规范PDF"          # 整个目录
    python scripts/import_standards.py a.pdf b.pdf           # 指定文件
    python scripts/import_standards.py "D:/规范PDF" --dry-run # 只探测题录不入库
    python scripts/import_standards.py ... --force           # 已入库的也重导

重复导入的代价：每次导入都会生成新的规范 id，同一本书会在库里出现两遍，
检索结果跟着重复。因此默认跳过「同编号且已有正文」的规范，
除非显式 --force。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from sqlalchemy.orm import sessionmaker  # noqa: E402

from archspec.service import AppService  # noqa: E402
from archspec.storage.ingest import detect_title  # noqa: E402
from archspec.storage.models import create_engine, init_schema  # noqa: E402


def collect_files(target: str | Path) -> list[Path]:
    p = Path(target)
    if p.is_dir():
        return sorted(f for f in p.rglob("*.pdf") if f.is_file())
    if p.is_file():
        return [p]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="批量导入规范 PDF")
    parser.add_argument("targets", nargs="+", help="PDF 文件或所在目录")
    parser.add_argument("--db", default=str(ROOT / "data" / "app.db"))
    parser.add_argument("--dry-run", action="store_true",
                        help="只识别题录并列出计划，不写库")
    parser.add_argument("--force", action="store_true",
                        help="同编号已入库时也重新导入")
    args = parser.parse_args()

    files: list[Path] = []
    for t in args.targets:
        found = collect_files(t)
        if not found:
            print(f"[warn] 没找到 PDF：{t}")
        files.extend(found)
    if not files:
        print("没有可导入的文件")
        return 1

    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(str(db_path))
    init_schema(engine)
    service = AppService(sessionmaker(bind=engine, expire_on_commit=False),
                         db_path=str(db_path))

    # 已有正文的编号集合：用于跳过重复导入
    ready = {s["code"] for s in service.list_standards()
             if s["content_status"] == "ready"}

    imported, skipped, failed = [], [], []
    for f in files:
        try:
            name, code = detect_title(f)
        except Exception as exc:
            failed.append((f.name, f"题录识别失败：{exc}"))
            continue

        if not name and not code:
            # 题录识别不出来就不入库：库里多一条「未知规范」比不导入更糟，
            # 后续既没法按编号去重，缺口提示也指不到它。
            failed.append((f.name, "未能从首页识别规范名称与编号，"
                                   "请确认是文字版 PDF（扫描件需先 OCR）"))
            continue

        if args.dry_run:
            print(f"  [dry] {f.name} -> {code or '未识别编号'}《{name}》"
                  f"{'（已入库，将跳过）' if code in ready and not args.force else ''}")
            continue

        if code and code in ready and not args.force:
            skipped.append((f.name, code))
            continue

        try:
            result = service.import_pdf(f, name=name, code=code or "")
        except Exception as exc:
            failed.append((f.name, str(exc)))
            continue

        imported.append((f.name, code or "?", result["clauses"], result["pages"]))
        if result.get("code"):
            ready.add(result["code"])
        for w in result.get("warnings", []):
            print(f"  [warn] {f.name}: {w}")

    if not args.dry_run:
        stats = service.rebuild_index()
        print(f"\n导入 {len(imported)} 部 / 跳过 {len(skipped)} 部 / 失败 {len(failed)} 部")
        for fname, code, clauses, pages in imported:
            print(f"  ✓ {code:<18} {fname} -> {clauses} 条 / {pages} 页")
        for fname, code in skipped:
            print(f"  - 跳过（已有正文）：{code}  {fname}")
        for fname, err in failed:
            print(f"  ✗ {fname}：{err}")
        print(f"索引：{stats}")
        return 0 if not failed else 2

    print("\n（--dry-run 未写库）")
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
