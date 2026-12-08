"""服务层测试：验证闭环回流与去重。

覆盖三处实测缺陷：
  1. 同一问题重复判定会在清单里堆出多条完全相同的条目
  2. 检索不应往清单写入（只有显式「加入清单」才写）
  3. 缺口应落库并可标记解决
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
from archspec.storage.models import create_engine, init_schema  # noqa: E402

CLAUSES = [
    Clause(clause_no="5.5.2", text="疏散楼梯的净宽度不应小于 1.10m。",
           page=2, document_id="std-a", title="5 安全疏散"),
    Clause(clause_no="5.5.3", text="疏散走道的最小净宽度不应小于 1.10m。",
           page=2, document_id="std-a", title="5 安全疏散"),
    Clause(clause_no="2.1.1", text="无障碍坡道的坡度不应大于 1/12。",
           page=5, document_id="std-b", title="2 无障碍通行设施"),
]


@pytest.fixture
def service(tmp_path):
    db = tmp_path / "test.db"
    engine = create_engine(str(db))
    init_schema(engine)
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    svc = AppService(sf, db_path=str(db))
    svc._engine.index(CLAUSES)
    svc._indexed = True
    return svc


class TestAskDoesNotWrite:
    def test_检索不自动写入清单(self, service):
        project = service.create_project({"name": "测试项目"})
        service.ask("疏散楼梯净宽", {}, top_k=1, project_id=None)
        items = service.list_check_items(project["id"])
        assert items == []

    def test_传项目但无命中也不写入(self, service):
        project = service.create_project({"name": "测试项目"})
        service.ask("完全无关的内容xyz", {}, top_k=1, project_id=project["id"])
        assert service.list_check_items(project["id"]) == []


class TestDeduplication:
    def test_同一问题重复判定只写一条(self, service):
        project = service.create_project({"name": "测试项目"})
        pid = project["id"]
        for _ in range(3):
            service.ask("疏散楼梯净宽", {}, top_k=1, project_id=pid)
        items = service.list_check_items(pid)
        assert len(items) == 1, f"实际 {len(items)} 条，去重未生效"

    def test_不同问题分别写入(self, service):
        project = service.create_project({"name": "测试项目"})
        pid = project["id"]
        service.ask("疏散楼梯净宽", {}, top_k=1, project_id=pid)
        service.ask("无障碍坡道坡度", {}, top_k=1, project_id=pid)
        assert len(service.list_check_items(pid)) == 2

    def test_不同项目互不影响(self, service):
        p1 = service.create_project({"name": "项目一"})
        p2 = service.create_project({"name": "项目二"})
        service.ask("疏散楼梯净宽", {}, top_k=1, project_id=p1["id"])
        service.ask("疏散楼梯净宽", {}, top_k=1, project_id=p2["id"])
        assert len(service.list_check_items(p1["id"])) == 1
        assert len(service.list_check_items(p2["id"])) == 1


class TestGapFlow:
    def test_缺口落库(self, service):
        service.ask("窗地面积比", {}, top_k=1)
        gaps = service.list_gaps()
        assert len(gaps) == 1
        assert "窗地" in gaps[0]["question"]

    def test_缺口可标记解决(self, service):
        service.ask("窗地面积比", {}, top_k=1)
        gap = service.list_gaps()[0]
        assert service.resolve_gap(gap["id"]) is True
        assert service.list_gaps() == []
        assert len(service.list_gaps(include_resolved=True)) == 1

    def test_不存在的缺口返回假(self, service):
        assert service.resolve_gap("nope") is False


class TestVerdictFlow:
    def test_条件不全判partial(self, service):
        result = service.ask("疏散楼梯的最小净宽是多少", {}, top_k=1)
        assert result.judgment.verdict.value == "partial"

    def test_条件齐备判answered(self, service):
        full = {"building_use": "办公建筑", "fire_rating": "一级",
                "position": "地上", "sprinkler": "设有"}
        result = service.ask("疏散楼梯的最小净宽是多少", full, top_k=1)
        assert result.judgment.verdict.value == "answered"

    def test_无条文判gap(self, service):
        result = service.ask("电梯数量怎么确定", {}, top_k=1)
        assert result.judgment.verdict.value == "gap"


class TestCheckItemCrud:
    def test_手动加入并删除条目(self, service):
        project = service.create_project({"name": "测试项目"})
        pid = project["id"]
        created = service.add_check_item(pid, {
            "question": "手工条目", "verdict": "answered",
            "clause_no": "5.5.2", "page": 2,
        })
        assert created is not None
        assert len(service.list_check_items(pid)) == 1
        assert service.delete_check_item(created["id"]) is True
        assert service.list_check_items(pid) == []

    def test_项目不存在时不写入(self, service):
        assert service.add_check_item("nope", {"question": "x"}) is None


class TestPreset:
    def test_预设可保存与读取(self, service):
        service.save_preset("办公楼条件", "evacuation", {"building_use": "办公建筑"})
        presets = service.list_presets("evacuation")
        assert len(presets) == 1
        assert presets[0]["conditions"]["building_use"] == "办公建筑"

    def test_按域筛选(self, service):
        service.save_preset("疏散条件", "evacuation", {})
        service.save_preset("采光条件", "daylight", {})
        assert len(service.list_presets("evacuation")) == 1
        assert len(service.list_presets()) == 2

    def test_同名同域保存不产生重复(self, service):
        """实测缺陷：多次点「保存预设」会在界面上堆出同名预设。"""
        for i in range(3):
            service.save_preset("办公楼条件", "evacuation",
                                {"building_use": f"办公建筑{i}"})
        presets = service.list_presets("evacuation")
        assert len(presets) == 1, f"实际 {len(presets)} 条，同名去重未生效"

    def test_同名保存会更新内容(self, service):
        service.save_preset("办公楼条件", "evacuation", {"building_use": "办公建筑"})
        service.save_preset("办公楼条件", "evacuation", {"building_use": "居住建筑"})
        presets = service.list_presets("evacuation")
        assert len(presets) == 1
        assert presets[0]["conditions"]["building_use"] == "居住建筑"

    def test_同名不同域互不覆盖(self, service):
        service.save_preset("标准条件", "evacuation", {"a": "1"})
        service.save_preset("标准条件", "daylight", {"b": "2"})
        assert len(service.list_presets()) == 2

    def test_返回值标记是否更新(self, service):
        first = service.save_preset("条件A", "evacuation", {})
        second = service.save_preset("条件A", "evacuation", {})
        assert first["updated"] is False
        assert second["updated"] is True


class TestProject:
    def test_项目可增删查(self, service):
        p = service.create_project({"name": "项目A", "city": "贵阳"})
        assert service.get_project(p["id"])["name"] == "项目A"
        assert len(service.list_projects()) == 1
        assert service.delete_project(p["id"]) is True
        assert service.get_project(p["id"]) is None

    def test_条件可合并更新(self, service):
        p = service.create_project({"name": "项目A", "conditions": {"building_use": "办公建筑"}})
        service.update_project_conditions(p["id"], {"fire_rating": "一级"})
        cond = service.get_project(p["id"])["conditions"]
        assert cond["building_use"] == "办公建筑"
        assert cond["fire_rating"] == "一级"


class TestCheckItemDedup:
    """核查清单去重。

    实测问题：对同一问题连点三次「逐条判定」，清单里出现三条一模一样的
    「电梯 / 第 5.4.1 条」。ask() 里原有去重，但前端走的是 add_check_item
    这条路径，绕过了它。
    """

    @pytest.fixture
    def service(self, tmp_path):
        from sqlalchemy.orm import sessionmaker
        from archspec.service import AppService
        from archspec.storage.models import create_engine, init_schema

        db = tmp_path / "t.db"
        engine = create_engine(str(db))
        init_schema(engine)
        return AppService(sessionmaker(bind=engine, expire_on_commit=False),
                          db_path=str(db))

    def test_同一问题同一条文只留一条(self, service):
        pr = service.create_project({"name": "测试"})
        pid = pr["id"]
        payload = {"question": "电梯", "verdict": "answered",
                   "clause_no": "5.4.1", "page": 21}
        for _ in range(3):
            service.add_check_item(pid, payload)
        items = service.list_check_items(pid)
        assert len(items) == 1, f"实际 {len(items)} 条"

    def test_第二次返回updated标记(self, service):
        pr = service.create_project({"name": "测试"})
        pid = pr["id"]
        payload = {"question": "电梯", "verdict": "answered", "clause_no": "5.4.1"}
        first = service.add_check_item(pid, payload)
        second = service.add_check_item(pid, payload)
        assert first["updated"] is False
        assert second["updated"] is True
        assert first["id"] == second["id"], "更新应复用同一行"

    def test_重复时更新判定状态(self, service):
        """补全条件后重新判定，状态应从 partial 变成 answered。"""
        pr = service.create_project({"name": "测试"})
        pid = pr["id"]
        service.add_check_item(pid, {"question": "电梯", "verdict": "partial",
                                     "clause_no": "5.4.1"})
        service.add_check_item(pid, {"question": "电梯", "verdict": "answered",
                                     "clause_no": "5.4.1"})
        items = service.list_check_items(pid)
        assert len(items) == 1
        assert items[0]["verdict"] == "answered"

    def test_同一问题不同条文各留一条(self, service):
        """同一问题的不同条文都是有效结论，不该合并。"""
        pr = service.create_project({"name": "测试"})
        pid = pr["id"]
        service.add_check_item(pid, {"question": "电梯", "clause_no": "5.4.1"})
        service.add_check_item(pid, {"question": "电梯", "clause_no": "2.6.1"})
        assert len(service.list_check_items(pid)) == 2

    def test_不同问题同一条文各留一条(self, service):
        pr = service.create_project({"name": "测试"})
        pid = pr["id"]
        service.add_check_item(pid, {"question": "电梯台数", "clause_no": "6.9.1"})
        service.add_check_item(pid, {"question": "电梯厅深度", "clause_no": "6.9.1"})
        assert len(service.list_check_items(pid)) == 2

    def test_不同项目互不影响(self, service):
        p1 = service.create_project({"name": "项目一"})
        p2 = service.create_project({"name": "项目二"})
        payload = {"question": "电梯", "clause_no": "5.4.1"}
        service.add_check_item(p1["id"], payload)
        service.add_check_item(p2["id"], payload)
        assert len(service.list_check_items(p1["id"])) == 1
        assert len(service.list_check_items(p2["id"])) == 1
