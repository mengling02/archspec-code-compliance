"""条件自动回填测试：项目已有信息不应要求用户重填。

背景问题
--------
界面上条件区有 4 项（建筑用途/耐火等级/地上或地下/自动灭火系统），
但项目里明明已经录了「建筑类型=办公建筑」，用户还得在下拉框再选一遍。
这是设计缺陷：同一事实存了两处，还可能不一致。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from archspec.qa.sufficiency import (  # noqa: E402
    autofill_conditions,
    city_to_climate_zone,
    find_domain,
)


class TestCityClimate:
    def test_常见城市可推断(self):
        assert city_to_climate_zone("贵阳") == "Ⅴ区"
        assert city_to_climate_zone("北京") == "Ⅲ区"
        assert city_to_climate_zone("拉萨") == "Ⅰ区"

    def test_未收录城市返回空(self):
        """宁可留空让用户填，也不猜一个错的。"""
        assert city_to_climate_zone("不存在的小城") == ""

    def test_空值安全(self):
        assert city_to_climate_zone("") == ""
        assert city_to_climate_zone(None) == ""


class TestAutofill:
    def test_建筑类型带入建筑用途(self):
        domain = find_domain("疏散楼梯净宽")
        project = {"building_type": "办公建筑", "city": ""}
        filled, sources = autofill_conditions(domain, project)
        assert filled["building_use"] == "办公建筑"
        assert sources["building_use"] == "来自项目建筑类型"

    def test_耐火等级带入(self):
        domain = find_domain("疏散楼梯净宽")
        filled, sources = autofill_conditions(
            domain, {"fire_rating": "二级"})
        assert filled["fire_rating"] == "二级"
        assert sources["fire_rating"] == "来自项目耐火等级"

    def test_灭火系统带入(self):
        domain = find_domain("疏散楼梯净宽")
        filled, _ = autofill_conditions(domain, {"sprinkler": "设有"})
        assert filled["sprinkler"] == "设有"

    def test_项目信息齐备时只剩一项要填(self):
        """这是本次改动的目标：4 项里 3 项能从项目带入。"""
        domain = find_domain("疏散楼梯净宽")
        project = {
            "building_type": "办公建筑",
            "fire_rating": "一级",
            "sprinkler": "设有",
        }
        filled, _ = autofill_conditions(domain, project)
        assert len(filled) == 3
        # 只剩「地上或地下」推不出来
        remaining = [f.key for f in domain.fields if f.key not in filled]
        assert remaining == ["position"]

    def test_地上或地下不自动填(self):
        """同一项目可能地上地下都有，取哪一部取决于具体问题。"""
        domain = find_domain("疏散楼梯净宽")
        project = {"building_type": "办公建筑", "fire_rating": "一级",
                   "sprinkler": "设有", "floors": 12, "height_m": 45.5}
        filled, _ = autofill_conditions(domain, project)
        assert "position" not in filled

    def test_城市带入光气候区(self):
        domain = find_domain("日照间距怎么算")
        project = {"building_type": "", "city": "贵阳"}
        filled, _ = autofill_conditions(domain, project)
        assert filled["climate_zone"] == "Ⅴ区"

    def test_无项目时全空(self):
        domain = find_domain("疏散楼梯净宽")
        filled, sources = autofill_conditions(domain, None)
        assert filled == {}
        assert sources == {}

    def test_无条件域时全空(self):
        filled, _ = autofill_conditions(None, {"building_type": "办公建筑"})
        assert filled == {}

    def test_非法值不采用(self):
        """项目里填了选项之外的值时，不强行带入。"""
        domain = find_domain("疏散楼梯净宽")
        project = {"building_type": "工业厂房"}
        filled, _ = autofill_conditions(domain, project)
        assert "building_use" not in filled

    def test_空建筑类型不填(self):
        domain = find_domain("疏散楼梯净宽")
        filled, _ = autofill_conditions(domain, {"building_type": ""})
        assert "building_use" not in filled


class TestSuggestService:
    """服务层 suggest_conditions：返回已填项与缺失项。"""

    @pytest.fixture
    def service(self, tmp_path):
        from sqlalchemy.orm import sessionmaker
        from archspec.service import AppService
        from archspec.storage.models import create_engine, init_schema

        db = tmp_path / "t.db"
        engine = create_engine(str(db))
        init_schema(engine)
        return AppService(sessionmaker(bind=engine, expire_on_commit=False), db_path=str(db))

    def test_项目信息自动带入(self, service):
        p = service.create_project({
            "name": "办公楼", "building_type": "办公建筑", "city": "贵阳",
            "fire_rating": "一级", "sprinkler": "设有",
        })
        out = service.suggest_conditions("疏散楼梯的最小净宽是多少", p["id"])
        assert out["domain"] == "evacuation"
        # 4 项里 3 项自动带入，只剩 1 项要填
        assert len(out["missing"]) == 1
        assert out["missing"][0]["key"] == "position"

    def test_字段带auto标记(self, service):
        p = service.create_project({"name": "办公楼", "building_type": "办公建筑"})
        out = service.suggest_conditions("疏散楼梯净宽", p["id"])
        by_key = {f["key"]: f for f in out["fields"]}
        assert by_key["building_use"]["auto"] is True
        assert by_key["building_use"]["value"] == "办公建筑"
        assert by_key["position"]["auto"] is False
        assert by_key["position"]["value"] == ""

    def test_项目后补耐火等级也能带入(self, service):
        """设计阶段信息常后补，编辑项目后条件应立即生效。"""
        p = service.create_project({"name": "办公楼", "building_type": "办公建筑"})
        out1 = service.suggest_conditions("疏散楼梯净宽", p["id"])
        assert len(out1["missing"]) == 3

        service.update_project(p["id"], {"fire_rating": "一级", "sprinkler": "设有"})
        out2 = service.suggest_conditions("疏散楼梯净宽", p["id"])
        assert len(out2["missing"]) == 1

    def test_无项目时全部手填(self, service):
        out = service.suggest_conditions("疏散楼梯净宽", None)
        assert out["filled"] == {}
        assert len(out["missing"]) == 4

    def test_无关问题时无条件域(self, service):
        out = service.suggest_conditions("今天天气怎么样", None)
        assert out["domain"] is None


class TestProjectFields:
    @pytest.fixture
    def service(self, tmp_path):
        from sqlalchemy.orm import sessionmaker
        from archspec.service import AppService
        from archspec.storage.models import create_engine, init_schema

        db = tmp_path / "t2.db"
        engine = create_engine(str(db))
        init_schema(engine)
        return AppService(sessionmaker(bind=engine, expire_on_commit=False), db_path=str(db))

    def test_新建项目可存耐火等级与灭火系统(self, service):
        p = service.create_project({
            "name": "A", "fire_rating": "二级", "sprinkler": "未设",
        })
        got = service.get_project(p["id"])
        assert got["fire_rating"] == "二级"
        assert got["sprinkler"] == "未设"

    def test_部分更新不影响其他字段(self, service):
        p = service.create_project({
            "name": "原名", "city": "贵阳", "building_type": "办公建筑",
        })
        service.update_project(p["id"], {"fire_rating": "一级"})
        got = service.get_project(p["id"])
        assert got["name"] == "原名"
        assert got["city"] == "贵阳"
        assert got["fire_rating"] == "一级"

    def test_更新不存在的项目返回None(self, service):
        assert service.update_project("nope", {"name": "x"}) is None


class TestAskReturnsDomain:
    """ask 必须返回条件域，否则前端无处渲染条件区。

    实测缺陷：界面提示「缺少 4 项判定条件」，但条件区根本没显示，
    用户点「点此定位」反而收到「未归入条件域」——前后矛盾。
    根因是前端靠本地状态判断条件区，而该状态在逐条判定路径下未初始化。
    """

    @pytest.fixture
    def service(self, tmp_path):
        from archspec.clauses.chunker import Clause
        from archspec.service import AppService
        from archspec.storage.models import create_engine, init_schema
        from sqlalchemy.orm import sessionmaker

        db = tmp_path / "t3.db"
        engine = create_engine(str(db))
        init_schema(engine)
        svc = AppService(sessionmaker(bind=engine, expire_on_commit=False),
                         db_path=str(db))
        svc._engine.index([
            Clause(clause_no="5.5.2", text="疏散楼梯的净宽度不应小于 1.10m。",
                   page=2, document_id="std-a", title="5 安全疏散"),
        ])
        svc._indexed = True
        return svc

    def test_返回条件域定义(self, service):
        r = service.ask("疏散楼梯的最小净宽是多少", {}, top_k=1)
        data = r.to_dict()
        assert data["domain"] is not None
        assert data["domain"]["key"] == "evacuation"
        assert len(data["domain"]["fields"]) == 4

    def test_返回缺失项含选项(self, service):
        r = service.ask("疏散楼梯的最小净宽是多少", {}, top_k=1)
        data = r.to_dict()
        assert len(data["missing"]) == 4
        assert all(m["options"] for m in data["missing"])

    def test_无关问题无条件域(self, service):
        r = service.ask("今天天气怎么样", {}, top_k=1)
        assert r.to_dict()["domain"] is None

    def test_persist为False不写清单(self, service):
        """界面「查一查」不应污染核查清单。"""
        p = service.create_project({"name": "项目"})
        service.ask("疏散楼梯净宽", {}, top_k=1,
                    project_id=p["id"], persist=False)
        assert service.list_check_items(p["id"]) == []

    def test_persist为True才写清单(self, service):
        p = service.create_project({"name": "项目"})
        service.ask("疏散楼梯净宽", {}, top_k=1,
                    project_id=p["id"], persist=True)
        assert len(service.list_check_items(p["id"])) == 1


class TestAutoFillParticipatesInJudgment:
    """自动带入的条件必须真正参与判定，而不只是显示。

    实测缺陷：界面把「建筑用途=办公建筑」显示成已填（绿底来自项目），
    但判定仍报「缺少 4 项，其中含建筑用途」。用户看到的和系统判的
    不一致，这是最危险的一类 bug —— 会让人以为补了其实没补。
    """

    @pytest.fixture
    def service(self, tmp_path):
        from archspec.clauses.chunker import Clause
        from archspec.service import AppService
        from archspec.storage.models import create_engine, init_schema
        from sqlalchemy.orm import sessionmaker

        db = tmp_path / "t4.db"
        engine = create_engine(str(db))
        init_schema(engine)
        svc = AppService(sessionmaker(bind=engine, expire_on_commit=False),
                         db_path=str(db))
        svc._engine.index([
            Clause(clause_no="5.5.2", text="疏散楼梯的净宽度不应小于 1.10m。",
                   page=2, document_id="std-a", title="5 安全疏散"),
        ])
        svc._indexed = True
        return svc

    def test_项目信息带入后缺失项减少(self, service):
        p = service.create_project({
            "name": "办公楼", "building_type": "办公建筑",
            "fire_rating": "一级", "sprinkler": "设有",
        })
        r = service.ask("疏散楼梯的最小净宽是多少", {}, top_k=1,
                        project_id=p["id"], persist=False)
        data = r.to_dict()
        # 4 项里 3 项由项目带入，只剩位置上要填
        assert len(data["missing"]) == 1
        assert data["missing"][0]["key"] == "position"

    def test_带入的值出现在返回条件中(self, service):
        p = service.create_project({
            "name": "办公楼", "building_type": "办公建筑", "fire_rating": "一级",
        })
        r = service.ask("疏散楼梯净宽", {}, top_k=1,
                        project_id=p["id"], persist=False)
        conds = r.to_dict()["conditions"]
        assert conds["building_use"] == "办公建筑"
        assert conds["fire_rating"] == "一级"

    def test_字段value反映带入值(self, service):
        p = service.create_project({
            "name": "办公楼", "building_type": "办公建筑",
        })
        r = service.ask("疏散楼梯净宽", {}, top_k=1,
                        project_id=p["id"], persist=False)
        by_key = {f["key"]: f for f in r.to_dict()["domain"]["fields"]}
        assert by_key["building_use"]["value"] == "办公建筑"
        assert by_key["building_use"]["auto"] is True
        assert by_key["position"]["value"] == ""
        assert by_key["position"]["auto"] is False

    def test_用户手填优先于项目值(self, service):
        """用户明确改过的值不能被项目值覆盖。"""
        p = service.create_project({
            "name": "办公楼", "building_type": "办公建筑",
        })
        r = service.ask("疏散楼梯净宽", {"building_use": "商业建筑"}, top_k=1,
                        project_id=p["id"], persist=False)
        assert r.to_dict()["conditions"]["building_use"] == "商业建筑"

    def test_条件齐备后判answered(self, service):
        p = service.create_project({
            "name": "办公楼", "building_type": "办公建筑",
            "fire_rating": "一级", "sprinkler": "设有",
        })
        # 只补位置上这一项，其余靠项目带入
        r = service.ask("疏散楼梯净宽", {"position": "地上"}, top_k=1,
                        project_id=p["id"], persist=False)
        assert r.to_dict()["judgment"]["verdict"] == "answered"

    def test_无项目时不带入(self, service):
        r = service.ask("疏散楼梯净宽", {}, top_k=1, project_id=None)
        data = r.to_dict()
        assert len(data["missing"]) == 4
        assert data["conditions"] == {}

    def test_前端回传自动值仍标记为auto(self, service):
        """实测缺陷：前端第二次请求会把界面上显示的值原样回传，
        后端误认为那是用户手填，界面上的「来自项目」标记随之消失。

        真实链路：第一次 ask 返回 auto=true → 前端渲染并填入 conditions
        → 再次 ask 时把这些值带上 → 标记变 false。
        """
        p = service.create_project({
            "name": "办公楼", "building_type": "办公建筑",
        })
        # 第一次
        first = service.ask("疏散楼梯净宽", {}, top_k=1,
                            project_id=p["id"], persist=False).to_dict()
        auto_val = first["conditions"]["building_use"]
        assert first["domain"]["fields"][0]["auto"] is True

        # 第二次：模拟前端把显示值回传
        second = service.ask("疏散楼梯净宽", {"building_use": auto_val},
                             top_k=1, project_id=p["id"], persist=False).to_dict()
        by_key = {f["key"]: f for f in second["domain"]["fields"]}
        assert by_key["building_use"]["auto"] is True, \
            "回传自动值后 auto 标记丢失"

    def test_用户改成别的值则不再是auto(self, service):
        """用户把「办公建筑」改成「商业建筑」，就不再算来自项目。"""
        p = service.create_project({
            "name": "办公楼", "building_type": "办公建筑",
        })
        r = service.ask("疏散楼梯净宽", {"building_use": "商业建筑"},
                        top_k=1, project_id=p["id"], persist=False).to_dict()
        by_key = {f["key"]: f for f in r["domain"]["fields"]}
        assert by_key["building_use"]["auto"] is False
        assert by_key["building_use"]["value"] == "商业建筑"
