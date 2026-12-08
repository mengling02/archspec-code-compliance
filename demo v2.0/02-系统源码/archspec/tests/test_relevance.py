"""条文与项目相关度测试。

设计意图
--------
检索只回答「哪些条文含查询词」，不回答「哪条适用于我这个项目」。
本模块补上后者：给命中条文打「与本项目相关」标签并据此重排。

实测场景（用户提出）
--------------------
搜「电梯厅」命中两条：
  第 2.6.1 条 无障碍电梯候梯厅尺寸，提及「公共建筑」
  第 6.9.1 条 电梯台数配置，提及「公共建筑」「住宅建筑」
办公建筑项目（属公共建筑）看这两条，前者直接适用，后者只有部分适用。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from archspec.qa.relevance import (  # noqa: E402
    LEVEL_CATEGORY,
    LEVEL_GENERAL,
    LEVEL_SAME,
    LEVEL_UNRELATED,
    judge_relevance,
    sort_by_relevance,
)


class TestDirectMatch:
    def test_提到本项目类型(self):
        r = judge_relevance("办公建筑的室内净高不应低于2.60m", "办公建筑")
        assert r.level == LEVEL_SAME
        assert "办公建筑" in r.matched

    def test_同义写法(self):
        r = judge_relevance("办公室的净高应符合下列规定", "办公建筑")
        assert r.level == LEVEL_SAME

    def test_其他项目类型的专属词(self):
        r = judge_relevance("住宅建筑的层高不宜大于3.30m", "商业建筑")
        assert r.level == LEVEL_UNRELATED


class TestCategoryMatch:
    def test_提到所属大类(self):
        """办公建筑属公共建筑，条文只写「公共建筑」也算相关。"""
        r = judge_relevance("公共建筑的候梯厅深度不应小于1.80m", "办公建筑")
        assert r.level == LEVEL_CATEGORY
        assert "公共建筑" in r.matched

    def test_提到民用建筑(self):
        r = judge_relevance("民用建筑的疏散楼梯应符合下列规定", "办公建筑")
        assert r.level == LEVEL_CATEGORY


class TestPartialClause:
    def test_前半句通用后半句讲别家(self):
        """实测案例：「电梯台数应根据计算确定；住宅建筑的电梯台数不应少于2台」

        前半句对办公楼同样适用，整条标成「仅提及其他类型」会误导用户跳过。
        """
        text = "电梯台数应根据计算确定并满足使用要求；住宅建筑的电梯台数不应少于2台"
        r = judge_relevance(text, "办公建筑")
        assert r.level == LEVEL_CATEGORY
        assert "适用部分" in r.label

    def test_通篇只讲别家(self):
        text = "住宅建筑的电梯台数不应少于2台，且应成组布置"
        r = judge_relevance(text, "办公建筑")
        assert r.level == LEVEL_UNRELATED


class TestGeneral:
    def test_未提任何类型(self):
        r = judge_relevance("建筑高度应按室外地坪至屋面面层计算", "办公建筑")
        assert r.level == LEVEL_GENERAL

    def test_未指定项目类型(self):
        r = judge_relevance("公共建筑的候梯厅", "")
        assert r.level == LEVEL_GENERAL

    def test_空文本(self):
        assert judge_relevance("", "办公建筑").level == LEVEL_GENERAL


class TestSorting:
    def test_按相关度排序(self):
        hits = [
            {"clause_no": "a", "text": "住宅建筑的层高不宜大于3.30m"},
            {"clause_no": "b", "text": "建筑高度应按室外地坪计算"},
            {"clause_no": "c", "text": "办公建筑的净高不应低于2.60m"},
            {"clause_no": "d", "text": "公共建筑的候梯厅深度不应小于1.80m"},
        ]
        out = sort_by_relevance(hits, "办公建筑")
        assert [h["clause_no"] for h in out] == ["c", "d", "b", "a"]

    def test_同级保持原序(self):
        """稳定排序：不能把检索分数决定的顺序打乱。"""
        hits = [
            {"clause_no": "x1", "text": "公共建筑的规定一"},
            {"clause_no": "x2", "text": "公共建筑的规定二"},
            {"clause_no": "x3", "text": "公共建筑的规定三"},
        ]
        out = sort_by_relevance(hits, "办公建筑")
        assert [h["clause_no"] for h in out] == ["x1", "x2", "x3"]

    def test_空列表(self):
        assert sort_by_relevance([], "办公建筑") == []

    def test_未指定类型时保持原序(self):
        hits = [
            {"clause_no": "a", "text": "住宅建筑"},
            {"clause_no": "b", "text": "办公建筑"},
        ]
        out = sort_by_relevance(hits, "")
        assert [h["clause_no"] for h in out] == ["a", "b"]

    def test_每条都带标签(self):
        hits = [{"clause_no": "a", "text": "公共建筑的候梯厅"}]
        out = sort_by_relevance(hits, "办公建筑")
        assert "project_relevance" in out[0]
        assert out[0]["project_relevance"]["level"] == LEVEL_CATEGORY


class TestRealClauses:
    """用真实入库条文验证（库存在则跑，不存在跳过）。"""

    @pytest.fixture
    def db_rows(self):
        db = ROOT / "data" / "app.db"
        if not db.exists():
            pytest.skip("数据库不存在")
        from sqlalchemy.orm import sessionmaker
        import sqlalchemy as sa
        from archspec.storage.models import ClauseRow, create_engine

        engine = create_engine(str(db))
        with sessionmaker(bind=engine)() as s:
            return {r.clause_no: r.text for r in s.scalars(sa.select(ClauseRow)).all()}

    def test_电梯厅两条的相关度不同(self, db_rows):
        """536 条里搜「电梯厅」命中的两条，对办公建筑应有不同判定。"""
        if "2.6.1" not in db_rows or "6.9.1" not in db_rows:
            pytest.skip("缺少目标条文")
        r1 = judge_relevance(db_rows["2.6.1"], "办公建筑")
        r2 = judge_relevance(db_rows["6.9.1"], "办公建筑")
        # 2.6.1 讲公共建筑候梯厅 -> 大类相关
        assert r1.level == LEVEL_CATEGORY
        # 6.9.1 前半句通用、后半句讲住宅 -> 部分适用，不该整条判为无关
        assert r2.level in (LEVEL_CATEGORY, LEVEL_GENERAL)
