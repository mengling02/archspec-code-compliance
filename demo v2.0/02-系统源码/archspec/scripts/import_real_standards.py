"""用真实规范 PDF 重建数据库。

为什么单独一个脚本
------------------
scripts/run.py 的演示数据流程用的是「改写生成的小 PDF」，已被真实规范取代。
本脚本按选定清单导入真实 PDF，并记录每份的来源与有效性状态，
避免与旧的演示数据混在一起。

选定的 4 份（依据 2026-11-19 的审核结论）
------------------------------------------
  GB 50352-2019  民用建筑设计统一标准    现行
  GB 55031-2022  民用建筑通用规范        现行，全文强条
  GB 55019-2021  建筑与市政工程无障碍通用规范  现行，全文强条
  GB 55037-2022  建筑防火通用规范        现行，全文强条

未纳入的及原因
--------------
  GB 50016-2014(2018年版)  部分强制性条文已被 GB 55037-2022 废止，
                           混入会误导；待取得可对应标注的版本后再入库。
  GB 51251-2017            手头 2 份均为无文本层扫描件。
  GB 55037 实施指南        是释义书，不是规范正文。
  贵州省近零能耗标准        DBJ52/T121-2025，2026-02 实施，与现有条件域
                           （疏散/日照/无障碍/车库）关联弱，暂不纳入检索。
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import pymupdf  # noqa: E402
import sqlalchemy as sa  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from archspec.clauses.mandatory import parse_pdf
from archspec.clauses.real_pdf import chunk_real_pdf  # noqa: E402
from archspec.service import AppService  # noqa: E402
from archspec.storage.models import (  # noqa: E402
    ClauseRow,
    Standard,
    create_engine,
    init_schema,
)

# 规范 PDF 目录。优先用仓库内的 data/standards（自包含，换机可复现），
# 找不到再退回原开发机的绝对路径 —— 交接后原路径大概率不存在。
PDF_DIR = ROOT / "data" / "standards"

SOURCE_NOTE = "用户提供的 PDF，从公开渠道获取；正式使用应核对住建部发布的现行版本"


@dataclass
class Spec:
    filename: str
    code: str
    name: str
    level: str
    mandatory: bool          # 是否全文强制性规范
    status: str              # 现行 / 待核


SPECS = [
    Spec("民用建筑设计统一标准GB 50352-2019.pdf",
         "GB 50352-2019", "民用建筑设计统一标准", "国家", False, "现行"),
    Spec("民用建筑通用规范GB55031-2022 .pdf",
         "GB 55031-2022", "民用建筑通用规范", "国家", True, "现行"),
    Spec("GB55019-2021建筑与市政工程无障碍通用规范.pdf",
         "GB 55019-2021", "建筑与市政工程无障碍通用规范", "国家", True, "现行"),
    Spec("建筑防火通用规范GB 55037-2022（高清带目录）.pdf",
         "GB 55037-2022", "建筑防火通用规范", "国家", True, "现行"),
]


def verify_text_layer(path: Path) -> int:
    """确认 PDF 有文本层：返回抽样页中有文本的页数。

    无文本层的扫描件无法切块，导入必然产出 0 条 —— 提前拦下，
    不要等到库里出现一本「有题录零条文」的书再去查。
    """
    with pymupdf.open(str(path)) as doc:
        n = doc.page_count
        step = max(1, n // 8)
        pages = list(range(0, n, step))[:8]
        return sum(1 for i in pages if len(doc[i].get_text("text").strip()) > 50)


def import_one(service: AppService, spec: Spec) -> dict:
    """导入一份规范，返回统计。"""
    path = PDF_DIR / spec.filename
    if not path.exists():
        return {"code": spec.code, "error": f"文件不存在: {path}"}

    ok_pages = verify_text_layer(path)
    if ok_pages == 0:
        return {"code": spec.code, "error": "无文本层（扫描件），无法切块"}

    # 从公告页解析强制性条文信息（不依赖 PDF 字体，见 clauses/mandatory.py）
    mand = parse_pdf(str(path))
    print(f"   强条: {mand.kind}（{mand.reason[:48]}）")

    # 根据公告结果决定每条条文是否标强条
    listed_nos = set(mand.clause_nos)
    is_full = mand.kind == "full"

    result = chunk_real_pdf(str(path), is_mandatory=is_full)
    if not result.clauses:
        return {"code": spec.code, "error": "切块结果为空"}

    # 表格还原（开题报告承诺的「表格还原」）。
    # 只扫条文引用到的页，不做全本普查 —— 规范里大量表格与检索无关，
    # 全解析会让入库慢一个数量级。
    from archspec.clauses.tables import attach_tables_to_clauses, extract_tables
    ref_pages = sorted({c.page for c in result.clauses if c.text and "表" in c.text})
    tables = extract_tables(str(path), pages=ref_pages) if ref_pages else []
    attach_tables_to_clauses(result.clauses, tables)

    session_factory = service._session_factory
    with session_factory() as session:
        # 先清掉同编号的旧记录（包括旧的演示数据）
        old = session.scalars(
            sa.select(Standard).where(Standard.code == spec.code)
        ).all()
        for o in old:
            session.delete(o)
        session.flush()

        sid = f"real-{spec.code.replace(' ', '').replace('/', '_')}"
        std = Standard(
            id=sid,
            code=spec.code,
            name=spec.name,
            level=spec.level,
            content_status="ready",
            clause_count=len(result.clauses),
            page_count=result.pages,
            source_path=str(path),
            mandatory_kind=mand.kind,
            mandatory_count=(
                len(result.clauses) if is_full else len(listed_nos)
            ),
            mandatory_note=mand.reason[:500],
            note=(
                f"{SOURCE_NOTE}；{'全文强制性规范' if is_full else '部分条文强制'}；"
                f"{spec.status}。正文起始 p{result.body_start_page}"
                + (f"，条文说明 p{result.explanation_start_page}"
                   if result.explanation_start_page else "")
            ),
        )
        session.add(std)

        marked = 0
        seen: set[str] = set()
        for idx, c in enumerate(result.clauses, start=1):
            cid = f"{sid}:{c.no}:{c.page}:{idx}"
            if cid in seen:
                continue
            seen.add(cid)
            # 全文强制 -> 全部标；指定条号 -> 只标公告列出的
            mandatory = is_full or (c.no in listed_nos)
            if mandatory:
                marked += 1
            session.add(ClauseRow(
                id=cid,
                standard_id=sid,
                clause_no=c.no,
                title=c.chapter,
                text=c.text,
                annex=c.explanation,      # 条文说明存入 annex 字段复用
                page=c.page,
                is_mandatory=mandatory,
                needs_review=bool(c.needs_review),
                review_reason=c.review_reason or "",
                needs_table=bool(getattr(c, "table_data", None)),
                annex_refs=getattr(c, "annex_refs", "") or "",
                table_data=json.dumps(getattr(c, "table_data", []), ensure_ascii=False)
                    if getattr(c, "table_data", None) else "",
            ))
        session.commit()

    return {
        "code": spec.code,
        "clauses": len(result.clauses),
        "with_explanation": result.stats()["with_explanation"],
        "pages": result.pages,
        "body_start": result.body_start_page,
        "mandatory": spec.mandatory,
    }


def main(reset: bool = True) -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    db = ROOT / "data" / "app.db"
    if reset and db.exists():
        backup = db.with_suffix(".db.demo-bak")
        db.replace(backup)
        print(f"旧数据库已改名为 {backup.name}")

    engine = create_engine(str(db))
    init_schema(engine)
    service = AppService(sessionmaker(bind=engine, expire_on_commit=False), db_path=str(db))

    print(f"\n开始导入 {len(SPECS)} 份真实规范\n" + "=" * 70)
    results = []
    for spec in SPECS:
        print(f"\n📄 {spec.code}  {spec.name}")
        r = import_one(service, spec)
        results.append(r)
        if "error" in r:
            print(f"   ✗ {r['error']}")
        else:
            print(f"   ✓ {r['clauses']} 条（含说明 {r['with_explanation']}），"
                  f"{r['pages']} 页，正文 p{r['body_start']}"
                  f"{'，全文强条' if r['mandatory'] else ''}")

    stats = service.rebuild_index()
    print("\n" + "=" * 70)
    print(f"索引：{stats}")

    ok = [r for r in results if "error" not in r]
    print(f"成功 {len(ok)}/{len(SPECS)} 份，共 {sum(r['clauses'] for r in ok)} 条条文")
    return 0 if len(ok) == len(SPECS) else 1


if __name__ == "__main__":
    sys.exit(main())
