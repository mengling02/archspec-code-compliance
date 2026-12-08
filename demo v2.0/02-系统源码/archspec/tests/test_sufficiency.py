"""证据充分性判定测试。

核心验证「拒答」三种状态是否都正确触发：
answered / partial / gap。
"""

import pytest

from archspec.qa.sufficiency import (
    DOMAINS,
    Verdict,
    domain_dicts,
    find_domain,
    judge,
)


class TestDomainMapping:
    def test_疏散问题归入疏散域(self):
        d = find_domain("疏散楼梯的最小净宽是多少")
        assert d is not None
        assert d.key == "evacuation"

    def test_日照问题归入日照域(self):
        d = find_domain("住宅的日照间距怎么计算")
        assert d is not None
        assert d.key == "daylight"

    def test_无障碍问题归入无障碍域(self):
        d = find_domain("无障碍坡道的坡度限值")
        assert d is not None
        assert d.key == "barrier_free"

    def test_无关问题不归入任何域(self):
        assert find_domain("今天天气怎么样") is None

    def test_空问题(self):
        assert find_domain("") is None
        assert find_domain(None) is None

    def test_命中词更多者胜出(self):
        # 「疏散楼梯净宽」命中疏散域多个关键词
        d = find_domain("疏散楼梯净宽与疏散距离")
        assert d.key == "evacuation"


class TestGapVerdict:
    def test_无条文时判定为缺口(self):
        j = judge("疏散楼梯净宽", {}, matched_clause_count=0)
        assert j.verdict is Verdict.GAP
        assert not j.can_conclude
        assert j.matched_clauses == 0

    def test_缺口给出可执行下一步(self):
        j = judge("疏散楼梯净宽", {}, matched_clause_count=0)
        assert len(j.next_actions) >= 2
        assert any("入库" in a for a in j.next_actions)

    def test_缺口消息说明不是无规定(self):
        j = judge("疏散楼梯净宽", {}, matched_clause_count=0)
        # 必须避免让人误解为「规范没有规定」
        assert "而非该问题无规定" in j.message


class TestPartialVerdict:
    def test_有条文但条件不全(self):
        j = judge("疏散楼梯最小净宽", {}, matched_clause_count=3)
        assert j.verdict is Verdict.PARTIAL
        assert not j.can_conclude
        assert len(j.missing_fields) == 4  # 疏散域四个证据项

    def test_部分条件已提供(self):
        j = judge("疏散楼梯最小净宽", {"building_use": "办公建筑"}, matched_clause_count=3)
        assert j.verdict is Verdict.PARTIAL
        labels = [f.label for f in j.missing_fields]
        assert "建筑用途" not in labels
        assert "耐火等级" in labels

    def test_缺口条件转为待办(self):
        j = judge("疏散楼梯最小净宽", {}, matched_clause_count=3)
        actions = j.next_actions
        assert any("建筑用途" in a for a in actions)
        assert any("耐火等级" in a for a in actions)

    def test_空白字符串视为未提供(self):
        j = judge("疏散楼梯最小净宽", {"building_use": "   "}, matched_clause_count=3)
        assert j.verdict is Verdict.PARTIAL
        assert "建筑用途" in [f.label for f in j.missing_fields]


class TestAnsweredVerdict:
    def test_条件齐备且有条文(self):
        conditions = {
            "building_use": "办公建筑",
            "fire_rating": "一级",
            "position": "地上",
            "sprinkler": "设有",
        }
        j = judge("疏散楼梯最小净宽", conditions, matched_clause_count=3)
        assert j.verdict is Verdict.ANSWERED
        assert j.can_conclude
        assert j.missing_fields == []

    def test_结论消息给出条件项数量(self):
        conditions = {
            "building_use": "办公建筑",
            "fire_rating": "一级",
            "position": "地上",
            "sprinkler": "设有",
        }
        j = judge("疏散楼梯最小净宽", conditions, matched_clause_count=3)
        assert "4 项条件齐备" in j.message

    def test_无条件域时不强求条件(self):
        """一般性检索（不属于任何域）不应因缺条件而拒答。"""
        j = judge("建筑高度怎么定义", {}, matched_clause_count=2)
        assert j.verdict is Verdict.ANSWERED
        assert j.domain is None
        # 但要提示适用性需自行判断
        assert "适用性" in j.message


class TestThreeStatesExclusive:
    @pytest.mark.parametrize("count,conditions,expected", [
        (0, {}, Verdict.GAP),
        (0, {"building_use": "办公建筑"}, Verdict.GAP),
        (3, {}, Verdict.PARTIAL),
        (3, {"building_use": "办公建筑"}, Verdict.PARTIAL),
        (3, {"building_use": "办公建筑", "fire_rating": "一级",
             "position": "地上", "sprinkler": "设有"}, Verdict.ANSWERED),
    ])
    def test_状态判定一致(self, count, conditions, expected):
        j = judge("疏散楼梯最小净宽", conditions, matched_clause_count=count)
        assert j.verdict is expected


class TestSerialization:
    def test_可序列化为字典(self):
        j = judge("疏散楼梯", {}, matched_clause_count=0)
        data = j.to_dict()
        assert data["verdict"] == "gap"
        assert "missing_fields" in data
        assert "next_actions" in data
        assert data["can_conclude"] is False

    def test_缺失字段含选项(self):
        j = judge("疏散楼梯", {}, matched_clause_count=2)
        data = j.to_dict()
        first = data["missing_fields"][0]
        assert "key" in first
        assert "label" in first
        assert isinstance(first["options"], list)


class TestDomainExport:
    def test_导出所有域(self):
        data = domain_dicts()
        assert len(data) == len(DOMAINS)
        keys = {d["key"] for d in data}
        # 疏散、日照、无障碍、车库
        assert keys == {"evacuation", "daylight", "barrier_free", "garage"}

    def test_每个域都有证据项(self):
        for d in domain_dicts():
            assert len(d["fields"]) > 0
            for f in d["fields"]:
                assert f["key"] and f["label"]


class TestDomainMissing:
    def test_missing只返回未提供的(self):
        domain = next(d for d in DOMAINS if d.key == "evacuation")
        missing = domain.missing({"building_use": "办公建筑"})
        assert len(missing) == 3
        assert all(f.key != "building_use" for f in missing)

    def test_全提供时为空(self):
        domain = next(d for d in DOMAINS if d.key == "evacuation")
        # 用每个字段的首个合法选项填充。
        # 早期用 "x" 做占位值，但 BUG-05 修复后非法值按「未提供」处理，
        # 占位值必须换成真实合法值才能测「全提供」这个场景。
        full = {f.key: (f.options[0] if f.options else "x") for f in domain.fields}
        assert domain.missing(full) == []
