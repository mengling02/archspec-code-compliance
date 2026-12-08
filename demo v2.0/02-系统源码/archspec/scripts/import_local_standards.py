"""导入地方规划管理文件。

与 import_real_standards.py 的分工
----------------------------------
那个脚本处理「1.0.1」格式的国家标准；本脚本处理「第九条」格式的
地方规划管理文件。两者共用同一套数据表，靠 `level` 字段区分层级。

为什么单独一个脚本而不是加参数
------------------------------
地方文件的差异不只是条号格式：
  · 无标准编号（不是 GB/DBJ 而是行政规范性文件）
  · 大量「按附表 X 执行」，需标记 needs_table
  · 附表在文件末尾，需记录页码供人工查阅

写成独立脚本，两边的特殊性都写在注释里，比塞一堆 if 清楚。

当前入库的文件
--------------
贵阳市城市规划管理技术规定（试行）
  29 页，20 条，其中 12 条是「按附表执行」型
  无标准编号，属地方行政规范性文件
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from archspec.clauses.local_pdf import chunk_local_pdf  # noqa: E402
from archspec.service import AppService  # noqa: E402
from archspec.storage.models import (  # noqa: E402
    ClauseRow,
    Standard,
    create_engine,
    init_schema,
)

# 规范 PDF 目录。优先用仓库内的 data/standards（自包含，换机可复现）。
PDF_DIR = ROOT / "data" / "standards"


@dataclass
class LocalSpec:
    filename: str
    code: str          # 无标准编号时用文件简称，供界面显示
    name: str
    level: str = "地方"
    region: str = "贵阳市"


SPECS = [
    LocalSpec(
        filename="贵阳市城市规划管理技术规定（试行）.pdf",
        code="贵阳市规划管理规定",
        name="贵阳市城市规划管理技术规定（试行）",
    ),
]


def import_one(service: AppService, spec: LocalSpec) -> dict:
    path = PDF_DIR / spec.filename
    if not path.exists():
        return {"code": spec.code, "error": f"文件不存在: {path}"}

    result = chunk_local_pdf(str(path))
    if not result.clauses:
        return {"code": spec.code, "error": "切块结果为空"}

    sid = f"local-{spec.region}"
    with service._session_factory() as session:
        old = session.scalars(
            sa.select(Standard).where(Standard.code == spec.code)
        ).all()
        for o in old:
            session.delete(o)
        session.flush()

        # 附表页码写进 note，界面可展示「附表 4 在 p12」
        annex_note = "；".join(
            f"附表{k} p{v}" for k, v in sorted(result.annex_pages.items())
        )
        std = Standard(
            id=sid,
            code=spec.code,
            name=spec.name,
            level=spec.level,
            content_status="ready",
            clause_count=len(result.clauses),
            page_count=result.pages,
            source_path=str(path),
            note=(
                f"地方行政规范性文件（{spec.region}），无标准编号；"
                f"共 {len(result.clauses)} 条，其中 "
                f"{result.stats()['needs_table']} 条为「按附表执行」型。"
                f"{annex_note}"
            ),
        )
        session.add(std)

        for idx, c in enumerate(result.clauses, start=1):
            session.add(ClauseRow(
                id=f"{sid}:{c.no}:{idx}",
                standard_id=sid,
                clause_no=c.no,
                title=c.chapter,
                text=c.text,
                annex="",                      # 地方文件无条文说明
                page=c.page,
                is_mandatory=False,            # 地方文件未声明强条
                needs_table=c.needs_table,
                annex_refs=",".join(c.annex_refs),
            ))
        session.commit()

    return {
        "code": spec.code,
        "clauses": len(result.clauses),
        "needs_table": result.stats()["needs_table"],
        "annex_pages": result.annex_pages,
        "pages": result.pages,
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    db = ROOT / "data" / "app.db"
    engine = create_engine(str(db))
    init_schema(engine)   # 新增字段需要 create_all 补齐（新库）
    service = AppService(sessionmaker(bind=engine, expire_on_commit=False),
                         db_path=str(db))

    print(f"导入 {len(SPECS)} 份地方文件\n" + "=" * 66)
    ok = 0
    for spec in SPECS:
        print(f"\n📄 {spec.code}  {spec.name}")
        r = import_one(service, spec)
        if "error" in r:
            print(f"   ✗ {r['error']}")
        else:
            ok += 1
            print(f"   ✓ {r['clauses']} 条（需查表 {r['needs_table']} 条）")
            print(f"     附表页码: {r['annex_pages']}")

    stats = service.rebuild_index()
    print("\n" + "=" * 66)
    print(f"索引：{stats}")
    return 0 if ok == len(SPECS) else 1


if __name__ == "__main__":
    sys.exit(main())
