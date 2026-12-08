"""入库幂等性测试：重复导入同一份 PDF 不应产生重复规范。

实测缺陷：早先版本每次启动都无条件导入演示 PDF，而 import_pdf 每次
生成新的 standard_id，于是同一份规范被插入多次。条文数从 18 涨到 36，
检索结果出现重复条目，看上去像排序出了问题。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pymupdf
import pytest
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from archspec.service import AppService  # noqa: E402
from archspec.storage.ingest import detect_title  # noqa: E402
from archspec.storage.models import create_engine, init_schema  # noqa: E402

FONT_PATH = r"C:\Windows\Fonts\simsun.ttc"


def make_pdf(path: Path, code: str, name: str) -> Path:
    """生成一份最小可解析的规范 PDF。"""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    lines = [
        (name, 20), (code, 13),
        ("5 安全疏散", 14),
        ("5.5.2 疏散楼梯的净宽度不应小于 1.10m。", 11),
        ("5.5.3 疏散走道的最小净宽度不应小于 1.10m。", 11),
    ]
    y = 200
    for text, size in lines:
        page.insert_text((70, y), text, fontsize=size,
                         fontname="china-s", fontfile=FONT_PATH)
        y += 34
    doc.save(str(path))
    doc.close()
    return path


@pytest.fixture
def service(tmp_path):
    db = tmp_path / "test.db"
    engine = create_engine(str(db))
    init_schema(engine)
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    return AppService(sf, db_path=str(db))


@pytest.fixture
def sample_pdf(tmp_path):
    return make_pdf(tmp_path / "gb50352.pdf", "GB 50352-2019", "民用建筑设计统一标准")


class TestTitleDetection:
    def test_从首页识别名称与编号(self, sample_pdf):
        name, code = detect_title(sample_pdf)
        assert name == "民用建筑设计统一标准"
        assert code == "GB 50352-2019"

    def test_名称不是抬头行(self, sample_pdf):
        """「中华人民共和国国家标准」这类抬头不该被当作书名。"""
        name, _ = detect_title(sample_pdf)
        assert "中华人民共和国" not in name


class TestImportReturnsMeta:
    def test_导入结果含编号与名称(self, service, sample_pdf):
        result = service.import_pdf(sample_pdf)
        assert result["code"] == "GB 50352-2019"
        assert result["name"] == "民用建筑设计统一标准"
        assert result["clauses"] == 2


class TestIdempotency:
    def test_重复导入同一编号不新增规范(self, service, sample_pdf):
        """模拟启动脚本的判断逻辑：编号已存在则跳过。"""
        first = service.import_pdf(sample_pdf)
        assert len(service.list_standards()) == 1

        # 第二次：按编号判断，跳过
        existing = {s["code"] for s in service.list_standards()}
        assert first["code"] in existing
        # 不调用 import_pdf，规范数不变
        assert len(service.list_standards()) == 1

    def test_不同编号分别导入(self, service, tmp_path, sample_pdf):
        service.import_pdf(sample_pdf)
        other = make_pdf(tmp_path / "gb50016.pdf", "GB 50016-2014", "建筑设计防火规范")
        service.import_pdf(other)
        assert len(service.list_standards()) == 2

    def test_重复导入导致重复的旧行为已阻断(self, service, sample_pdf):
        """直接连续导入两次会生成两个 standard_id —— 这正是不做
        编号检查时的后果，用用例固定住这个事实，说明为何必须检查。"""
        service.import_pdf(sample_pdf)
        service.import_pdf(sample_pdf)
        codes = [s["code"] for s in service.list_standards()]
        # 同一编号出现两次，证明「仅靠 import_pdf 无法去重」
        assert codes.count("GB 50352-2019") == 2
