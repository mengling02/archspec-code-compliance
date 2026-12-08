"""引用链的端到端测试：检索 -> 取引用 -> 按条号跳转。

与 test_references.py 的分工
----------------------------
test_references.py 测「文本里能不能识别出引用」（纯文本处理）。
本文件测「引用能不能跳过去」—— 涉及数据库、服务层与接口三层联动。

为什么单独一个文件
------------------
跳转失败的教训：早期版本接口返回引用时漏了 start/end 字段，
文本识别全对、单元测试全绿，但前端根本渲染不出链接。
之后又发现失败时不清空旧内容，界面自相矛盾。
这两类问题都只能在「整条链路」上才暴露，所以单独成篇。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from archspec.clauses.chunker import Clause  # noqa: E402
from archspec.service import AppService  # noqa: E402
from archspec.storage.models import (  # noqa: E402
    ClauseRow,
    Standard,
    create_engine,
    init_schema,
)

GB = "std-gb50352"


def _seed(service: AppService) -> None:
    """建一本含引用的规范。

    覆盖三种跳转结果：
      5.1.1 -> 第 5.1.2 条          目标存在，可跳
      5.1.2 -> 第 9.9.9 条          目标不存在，不可跳
      5.1.3 -> 《采光标准》GB 50033  外部规范未入库
      5.1.4 -> 表 5.1.1             表引用
    """
    clauses = [
        ("5.1.1", "楼梯净宽应符合本规范第5.1.2条的规定。", 10),
        ("5.1.2", "梯段净宽应符合本规范第9.9.9条的规定。", 11),
        ("5.1.3", "采光计算应符合现行国家标准《建筑采光设计标准)) GB 50033 的规定。", 12),
        ("5.1.4", "设计使用年限应符合表5.1.1的规定。", 13),
        ("5.1.5", "本条无任何引用。", 14),
    ]
    with service._session_factory() as s:
        s.add(Standard(id=GB, code="GB 50352-2019", name="民用建筑设计统一标准",
                       level="国家", content_status="ready"))
        for no, text, page in clauses:
            s.add(ClauseRow(id=f"{GB}:{no}", standard_id=GB, clause_no=no,
                            text=text, page=page))
        s.commit()

    service._engine.index([
        Clause(clause_no=no, text=text, page=page, document_id=GB)
        for no, text, page in clauses
    ])
    service._indexed = True


@pytest.fixture
def service(tmp_path):
    db = tmp_path / "t.db"
    engine = create_engine(str(db))
    init_schema(engine)
    svc = AppService(sessionmaker(bind=engine, expire_on_commit=False), db_path=str(db))
    _seed(svc)
    return svc


class TestResolveAndJump:
    def test_内部引用可跳(self, service):
        """5.1.1 引用 5.1.2，目标在库里 -> resolved=True。"""
        row = service.clause_by_no(GB, "5.1.1")
        refs = service.resolve_references("5.1.1", GB, row["text"])
        assert refs["internal"], "应识别出内部引用"
        r = refs["internal"][0]
        assert r["target"] == "5.1.2"
        assert r["resolved"] is True
        # 真的能取到目标条文
        target = service.clause_by_no(GB, r["target"])
        assert target is not None
        assert target["clause_no"] == "5.1.2"

    def test_内部引用指向不存在的条(self, service):
        """5.1.2 引用 9.9.9，库里没有 -> resolved=False 且带原因。

        这条对应界面上的「未收录」标记。若误判为可跳，
        用户点了会没反应。
        """
        row = service.clause_by_no(GB, "5.1.2")
        refs = service.resolve_references("5.1.2", GB, row["text"])
        r = refs["internal"][0]
        assert r["target"] == "9.9.9"
        assert r["resolved"] is False
        assert r["reason"], "不可跳时必须说明原因"

    def test_外部规范未入库(self, service):
        """引用《采光标准》GB 50033，该书没导入 -> resolved=False。"""
        row = service.clause_by_no(GB, "5.1.3")
        refs = service.resolve_references("5.1.3", GB, row["text"])
        assert refs["external"], "应识别出外部引用"
        e = refs["external"][0]
        assert e["target"] == "GB 50033"
        assert e["resolved"] is False
        assert "未入库" in e["reason"]

    def test_外部规范已入库时可跳(self, service):
        """该书导入后，同一引用应变成可跳。"""
        with service._session_factory() as s:
            s.add(Standard(id="std-gb50033", code="GB 50033-2013",
                           name="建筑采光设计标准", level="国家",
                           content_status="ready"))
            s.commit()
        row = service.clause_by_no(GB, "5.1.3")
        refs = service.resolve_references("5.1.3", GB, row["text"])
        e = refs["external"][0]
        assert e["resolved"] is True
        assert e["standard_id"] == "std-gb50033"

    def test_表引用不当作条号(self, service):
        """表 5.1.1 是表格引用，不是条号，不能让人跳到一个不存在的条文。"""
        row = service.clause_by_no(GB, "5.1.4")
        refs = service.resolve_references("5.1.4", GB, row["text"])
        assert refs["tables"], "应识别为表引用"
        assert all(x["target"] != "5.1.1" for x in refs["internal"])

    def test_无引用条文(self, service):
        row = service.clause_by_no(GB, "5.1.5")
        refs = service.resolve_references("5.1.5", GB, row["text"])
        assert refs["count"] == 0


class TestClauseLookup:
    def test_按条号取条文(self, service):
        row = service.clause_by_no(GB, "5.1.1")
        assert row is not None
        assert row["clause_no"] == "5.1.1"
        assert "第5.1.2条" in row["text"]
        assert row["page"] == 10

    def test_取不存在的条返回None(self, service):
        """接口层据此返回 404，前端据此渲染「未收录」页。"""
        assert service.clause_by_no(GB, "99.99.99") is None

    def test_取不存在的规范返回None(self, service):
        assert service.clause_by_no("no-such-std", "5.1.1") is None

    def test_返回带规范标识(self, service):
        """界面要显示「GB 50352-2019《民用建筑设计统一标准》」，
        而不是内部主键 std-xxx。"""
        row = service.clause_by_no(GB, "5.1.1")
        assert row["standard_code"] == "GB 50352-2019"
        assert row["standard_name"] == "民用建筑设计统一标准"


class TestSearchPayload:
    def test_检索结果自带引用(self, service):
        """检索命中后无需再发一次请求，引用应随结果一起返回。"""
        result = service.search("楼梯净宽", top_k=5)
        hit = next((h for h in result["hits"] if h["clause_no"] == "5.1.1"), None)
        assert hit is not None
        assert "references" in hit
        assert hit["references"]["count"] > 0

    def test_每条命中都有引用字段(self, service):
        result = service.search("规范", top_k=10)
        for h in result["hits"]:
            assert "references" in h, f"第{h['clause_no']}条缺 references 字段"


class TestJumpChain:
    def test_连续跳转两次(self, service):
        """5.1.1 -> 5.1.2 -> 9.9.9(不存在)。

        模拟用户点两次：第一次成功，第二次落到「未收录」。
        这里只验证数据层，界面行为由前端测试覆盖。
        """
        # 第一跳
        r1 = service.clause_by_no(GB, "5.1.1")
        refs1 = service.resolve_references("5.1.1", GB, r1["text"])
        target1 = refs1["internal"][0]["target"]
        r2 = service.clause_by_no(GB, target1)
        assert r2 is not None

        # 第二跳（目标不存在）
        refs2 = service.resolve_references(target1, GB, r2["text"])
        assert refs2["internal"][0]["resolved"] is False
        assert service.clause_by_no(GB, refs2["internal"][0]["target"]) is None
