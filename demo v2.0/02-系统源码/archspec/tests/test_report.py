"""核查清单报告导出测试：Word / PDF。

守住两条底线：
  1. 报告里不能出现内部主键（std-xxxx）—— 审查者看不懂的东西不算交付物；
  2. 内容不能丢 —— PDF 排版曾出现过静默截断，丢一段结论比排版难看严重。
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from archspec import report  # noqa: E402
from archspec.clauses.chunker import Clause  # noqa: E402
from archspec.service import AppService  # noqa: E402
from archspec.storage.models import CheckItem, create_engine, init_schema  # noqa: E402

CLAUSES = [
    Clause(clause_no="5.5.2", text="疏散楼梯的净宽度不应小于 1.10m。楼梯净宽度应按梯段净宽计算。",
           page=2, document_id="std-a", title="5 安全疏散"),
    Clause(clause_no="5.3.1", text="一、二级耐火等级建筑内的疏散走道，其净宽度不应小于 1.10m。",
           page=2, document_id="std-b", title="5 民用建筑"),
]

FULL = {"building_use": "办公建筑", "fire_rating": "一级",
        "position": "地上", "sprinkler": "设有"}


@pytest.fixture
def service(tmp_path):
    db = tmp_path / "test.db"
    engine = create_engine(str(db))
    init_schema(engine)
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    svc = AppService(sf, db_path=str(db))
    # 题录先登记，报告才有「编号《名称》」可显示
    svc.register_standard(code="GB 50352-2019", name="民用建筑设计统一标准")
    svc.register_standard(code="GB 50016-2014", name="建筑设计防火规范")
    by_code = {s["code"]: s["id"] for s in svc.list_standards()}
    CLAUSES[0].document_id = by_code["GB 50352-2019"]
    CLAUSES[1].document_id = by_code["GB 50016-2014"]
    svc._engine.index(CLAUSES)
    svc._indexed = True
    return svc


@pytest.fixture
def project(service):
    return service.create_project({
        "name": "博学楼", "code": "001", "city": "贵阳",
        "building_type": "办公建筑", "design_stage": "方案设计",
        "height_m": 24.0, "floors": 6, "fire_rating": "一级", "sprinkler": "设有",
    })


def fill_checklist(service, project, questions=("疏散楼梯的最小净宽是多少",
                                                "疏散走道净宽度")):
    for q in questions:
        service.ask(q, FULL, project_id=project["id"], top_k=1)
    return service.build_check_report(project["id"])


def all_text_docx(data: bytes) -> str:
    import docx

    d = docx.Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.extend(c.text for c in row.cells)
    return "\n".join(parts)


def all_text_pdf(data: bytes) -> str:
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as d:
        return "".join(page.get_text() for page in d)


class Test报告数据组装:
    def test_出处解析成编号加名称(self, service, project):
        rep = fill_checklist(service, project)
        assert rep["items"], "应有核查条目"
        for it in rep["items"]:
            assert it["standard_code"].startswith("GB ")
            assert it["standard_name"] not in ("", None)
            assert not it["standard_name"].startswith("std-")

    def test_历史数据存的是主键也能解析(self, service, project):
        """旧库里 standard_name 存的是内部 id，报告不能因此显示主键。"""
        service.ask("疏散楼梯的最小净宽是多少", FULL, project_id=project["id"], top_k=1)
        item = service.list_check_items(project["id"])[0]
        # 条文 id 形如 "std-xxxx:5.5.2@2"，前缀即该条文真正所属的规范
        std_id = item["clause_id"].split(":", 1)[0]
        expected = next(s for s in service.list_standards() if s["id"] == std_id)

        with service._session_factory() as session:
            row = session.scalars(
                sa.select(CheckItem).where(CheckItem.id == item["id"])
            ).first()
            row.standard_name = std_id          # 模拟旧数据
            session.commit()

        rep = service.build_check_report(project["id"])
        assert rep["items"][0]["standard_code"] == expected["code"]
        assert rep["items"][0]["standard_name"] == expected["name"]

    def test_判定汇总计数(self, service, project):
        rep = fill_checklist(service, project)
        assert rep["summary"]["total"] == len(rep["items"])
        assert rep["summary"]["answered"] == len(rep["items"])

    def test_序号连续(self, service, project):
        rep = fill_checklist(service, project)
        assert [it["index"] for it in rep["items"]] == list(range(1, len(rep["items"]) + 1))

    def test_项目不存在返回空(self, service):
        assert service.build_check_report("proj-不存在") is None

    def test_检索结果也带可读出处(self, service):
        hit = service.search("疏散楼梯", top_k=1)["hits"][0]
        assert hit["standard_code"] == "GB 50352-2019"
        assert hit["standard_name"] == "民用建筑设计统一标准"


class Test摊平与格式化:
    def test_高度去掉多余小数(self):
        rows = dict(report.report_lines({"project": {"height_m": 24.0}}))
        assert rows["建筑高度"] == "24 m"

    def test_空字段不出现在报告头(self):
        rows = dict(report.report_lines({"project": {"name": "博学楼", "city": ""}}))
        assert rows["项目名称"] == "博学楼"
        assert "所在城市" not in rows

    def test_缺编号时退回名称(self):
        assert report.source_of({"standard_code": "", "standard_name": "某标准"}) == "某标准"
        assert report.source_of({"standard_code": "GB 1-2020", "standard_name": ""}) == "GB 1-2020"


class TestWord导出:
    def test_可被python_docx读回(self, service, project):
        rep = fill_checklist(service, project)
        data = report.to_docx(rep)
        assert data[:2] == b"PK"
        text = all_text_docx(data)
        for probe in ("博学楼", "贵阳", "设计合规核查清单", "GB 50352-2019",
                      "民用建筑设计统一标准", "可给出结论", "第 5.5.2 条"):
            assert probe in text, probe

    def test_不泄漏内部主键(self, service, project):
        text = all_text_docx(report.to_docx(fill_checklist(service, project)))
        assert "std-" not in text

    def test_空清单也能生成(self, service, project):
        rep = service.build_check_report(project["id"])
        assert rep["items"] == []
        assert "清单为空" in all_text_docx(report.to_docx(rep))


class TestPDF导出:
    def test_文本层完整可提取(self, service, project):
        rep = fill_checklist(service, project)
        text = all_text_pdf(report.to_pdf(rep))
        for probe in ("博学楼", "GB 50352-2019", "民用建筑设计统一标准",
                      "可给出结论", "第 5.5.2 条", "不构成合规结论"):
            assert probe in text, probe

    def test_中英混排不被拉开(self, service, project):
        """内置中文字体曾把半角字符按全角宽度排，出现「2 0 2 6 - 1 1」这种间距。"""
        rep = fill_checklist(service, project)
        text = all_text_pdf(report.to_pdf(rep))
        assert "2026-" in text or "生成时间：20" in text
        assert "1.10m" in text.replace(" ", "")

    def test_不泄漏内部主键(self, service, project):
        assert "std-" not in all_text_pdf(report.to_pdf(fill_checklist(service, project)))

    def test_多条目不丢内容(self, service, project):
        """分页排版曾静默截断过一半内容，这里按条目数逐条核对。"""
        rep = fill_checklist(service, project)
        rep["items"] = [dict(it, index=i + 1) for i in range(20) for it in rep["items"]]
        text = all_text_pdf(report.to_pdf(rep))
        assert text.count("判定状态：") == len(rep["items"])
        assert text.count("条文内容：") == len(rep["items"])

    def test_体积合理(self, service, project):
        """字体子集化没生效时同一份内容会膨胀到几十 MB。"""
        data = report.to_pdf(fill_checklist(service, project))
        assert len(data) < 1_000_000

    def test_空清单也能生成(self, service, project):
        rep = service.build_check_report(project["id"])
        assert "清单为空" in all_text_pdf(report.to_pdf(rep))
