"""启动脚本：初始化数据库、导入演示数据、启动服务。

用法：
    python scripts/run.py            # 使用 data/app.db
    python scripts/run.py --reset    # 清库重建并重新导入演示 PDF
    python scripts/run.py --port 8080
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import uvicorn  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from archspec.api import create_app  # noqa: E402
from archspec.qa.coverage import STANDARDS  # noqa: E402
from archspec.service import AppService  # noqa: E402
from archspec.search.keywords import llm_configured  # noqa: E402
from archspec.storage.ingest import detect_title  # noqa: E402
from archspec.storage.models import create_engine, init_schema  # noqa: E402

# 大模型密钥放项目内 .env（不入库、不进压缩包），只在这一个入口加载，
# 免得每个脚本各自找一遍。未配置时查询理解自动走离线词典。
load_dotenv(ROOT / ".env")


def bootstrap(db_path: Path, standards_dir: Path, reset: bool) -> dict:
    """建库、导入演示 PDF、返回统计。"""
    if reset and db_path.exists():
        db_path.unlink()

    engine = create_engine(str(db_path))
    init_schema(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    service = AppService(session_factory, db_path=str(db_path))

    imported = []
    skipped = []
    # 已有规范的编号集合。用途：避免每次启动都重新导入同一批 PDF。
    #
    # 实测缺陷：早先版本无条件调用 import_pdf，而它每次生成新的
    # standard_id，于是同一份 PDF 被反复插入成多部规范，
    # 条文数在重启几次后从 18 涨到 36 —— 库里出现重复条文，
    # 检索结果也会重复，看上去像排序出了问题。
    existing_codes = {s["code"] for s in service.list_standards()}
    if standards_dir.exists():
        for pdf in sorted(standards_dir.glob("*.pdf")):
            try:
                name, code = detect_title(pdf)
                if code and code in existing_codes:
                    skipped.append(pdf.name)
                    continue
                result = service.import_pdf(pdf, name=name, code=code)
                imported.append((pdf.name, result["clauses"]))
                if result.get("code"):
                    existing_codes.add(result["code"])
            except Exception as exc:  # 单个文件失败不阻断启动
                print(f"[warn] 导入 {pdf.name} 失败：{exc}")

    # 题录种子：把「该查哪本规范」映射表整体登记进库，状态为「仅题录」。
    # 官方渠道不提供 PDF 下载，正文要人工取得后导入；先把题录立起来，
    # 缺口提示才能说「已登记题录、正文待补」，规范库也不再只有演示的三部。
    registered = []
    for ref in STANDARDS:
        if ref.code in existing_codes:
            continue
        service.register_standard(code=ref.code, name=ref.name,
                                  level=ref.level, note=ref.scope)
        existing_codes.add(ref.code)
        registered.append(ref.code)

    stats = service.rebuild_index()
    return {
        "imported": imported,
        "skipped": skipped,
        "registered": registered,
        "index": stats,
        "existing_codes": sorted(existing_codes),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="建筑规范检索与合规辅助系统")
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--db", default=str(ROOT / "data" / "app.db"))
    parser.add_argument("--reset", action="store_true", help="清空数据库并重新导入")
    parser.add_argument("--no-demo", action="store_true", help="不导入演示 PDF")
    args = parser.parse_args()

    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    if not args.no_demo:
        info = bootstrap(db_path, ROOT / "data" / "standards", args.reset)
        for fname, count in info["imported"]:
            print(f"  导入 {fname} -> {count} 条")
        if info["skipped"]:
            print(f"  跳过 {len(info['skipped'])} 份已入库的规范（避免重复导入）")
        if info["registered"]:
            print(f"  登记题录 {len(info['registered'])} 部（仅题录，正文待导入）")
        print(f"  索引：{info['index']}")

    app = create_app(str(db_path))
    # 启动时确保索引就绪，避免首个请求承担建索引开销
    app.state.service.rebuild_index()

    print(f"\n  服务地址：http://{args.host}:{args.port}")
    print(f"  接口文档：http://{args.host}:{args.port}/docs")
    if llm_configured():
        print(f"  查询理解：大模型 {os.getenv('ARCHSPEC_LLM_MODEL', '')}"
              f"（{os.getenv('ARCHSPEC_LLM_API_BASE', '')}）\n")
    else:
        print("  查询理解：离线词典（未配置 ARCHSPEC_LLM_API_KEY）\n")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
