"""规范覆盖推荐测试：缺口要能说出「该查哪本」。

实测反馈：原来缺口只说「相关规范正文尚未入库」，用户不知道该补哪本。
说「缺规范」等于没说 —— 缺口机制的价值全在具体。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from archspec.qa.coverage import (  # noqa: E402
    STANDARDS,
    Coverage,
    describe,
    suggest_standards,
)


class TestMatching:
    def test_采光问题指向采光标准(self):
        cov = suggest_standards("窗地面积比不应小于多少")
        codes = [r.code for r in cov.candidates]
        assert "GB 50033-2013" in codes

    def test_专业术语优先于泛词(self):
        """「窗地面积比」应指向采光标准，而不是含「窗」的通用标准。

        实测问题：按命中数计分时，GB 50352 的「窗」与 GB 50033 的
        「窗地面积比」同为 1 分，分不出哪本更对口。
        改为按词长加权后，「窗地面积比」(5) 压过「窗」(1)。
        """
        cov = suggest_standards("窗地面积比是多少")
        assert cov.candidates, "应有推荐"
        assert cov.candidates[0].code == "GB 50033-2013"

    def test_疏散问题指向防火规范(self):
        """疏散类问题的推荐中应含防火通用规范。

        原断言要求含 GB 50016-2014。实测其部分强制性条文已被
        GB 55037-2022 废止，推荐表补充 GB 55037 后由它承担防火底线要求。
        """
        cov = suggest_standards("疏散楼梯的最小净宽是多少")
        codes = [r.code for r in cov.candidates]
        assert "GB 55037-2022" in codes or "GB 50016-2014" in codes

    def test_隔声问题指向隔声规范(self):
        cov = suggest_standards("卧室的隔声要求")
        codes = [r.code for r in cov.candidates]
        assert "GB 50118-2010" in codes

    def test_无关问题无推荐(self):
        cov = suggest_standards("今天天气怎么样")
        assert not cov.has_suggestion
        assert cov.candidates == []

    def test_空问题安全(self):
        assert suggest_standards("").candidates == []

    def test_最多返回limit条(self):
        cov = suggest_standards("楼梯疏散与防火分区", limit=2)
        assert len(cov.candidates) <= 2

    @pytest.mark.parametrize("question,expected", [
        ("窗地面积比是多少", "GB 50033-2013"),
        ("采光系数怎么算", "GB 50033-2013"),
        ("楼梯净宽", "GB 50352-2019"),
        ("卧室隔声要求", "GB 50118-2010"),
        ("保温传热系数", "GB 50176-2016"),
        ("地下车库防火", "GB 50067-2014"),
        ("防火分区面积", "GB 55037-2022"),   # 通用规范优先，GB 50016 部分强条已废止
        ("无障碍坡道坡度", "GB 55019-2021"),   # 现行全文强制，优先于已被替代的 GB 50763
    ])
    def test_典型问题推荐准确(self, question, expected):
        cov = suggest_standards(question)
        assert cov.candidates, f"{question} 无推荐"
        assert cov.candidates[0].code == expected


class TestLibraryAwareness:
    def test_区分已入库与缺失(self):
        library = {"GB 50016-2014"}
        cov = suggest_standards("防火分区面积", library_codes=library)
        assert "GB 50016-2014" in cov.in_library
        assert all(r.code != "GB 50016-2014" for r in cov.not_in_library)

    def test_全部缺失(self):
        cov = suggest_standards("采光系数", library_codes=set())
        assert cov.in_library == []
        assert len(cov.not_in_library) > 0

    def test_全部已入库(self):
        cov = suggest_standards("采光系数", library_codes={"GB 50033-2013"})
        assert cov.not_in_library == []
        assert "GB 50033-2013" in cov.in_library


class TestDescribe:
    def test_缺失时给出书名与下一步(self):
        cov = suggest_standards("采光系数", library_codes=set())
        actions = describe(cov)
        text = " ".join(actions)
        assert "GB 50033-2013" in text
        assert "建筑采光设计标准" in text
        assert "导入" in text or "下载" in text

    def test_有正文未命中时建议换关键词(self):
        """两种情况下一步动作不同，必须分开说。"""
        cov = suggest_standards("防火分区面积", library_codes={"GB 50016-2014"})
        actions = describe(cov)
        text = " ".join(actions)
        assert "已入库" in text
        assert "关键词" in text or "条号" in text

    def test_无推荐时给通用建议(self):
        cov = suggest_standards("今天天气")
        actions = describe(cov)
        assert len(actions) >= 2
        assert any("关键词" in a or "条号" in a for a in actions)

    def test_同时有缺失与已入库(self):
        """缺口已细分为三态，这里验证「已入库未命中」与「缺失」同时出现。

        原断言只认「尚未入库」这一种文案，队友把 describe() 拆成
        「连题录都没有 / 题录已登记待导正文 / 已入库未命中」三态后失效。
        按新语义断言，并把三种文案都覆盖到。
        """
        cov = suggest_standards("防火疏散与采光", library_codes={"GB 50016-2014"})
        actions = describe(cov)
        text = " ".join(actions)

        # 本次检索：已入库但未命中
        assert "已入库但本次未命中" in text
        # 缺失部分：要么是「连题录都没有」，要么是「题录已登记待导正文」
        if cov.not_in_library:
            assert ("连题录都没有" in text) or ("题录已登记" in text)


class TestCoverageSerialization:
    def test_可序列化(self):
        cov = suggest_standards("采光系数", library_codes=set())
        d = cov.to_dict()
        assert "candidates" in d
        assert "missing" in d
        assert d["question"]

    def test_candidates带in_library标记(self):
        cov = suggest_standards("防火分区", library_codes={"GB 50016-2014"})
        d = cov.to_dict()
        hit = [c for c in d["candidates"] if c["code"] == "GB 50016-2014"]
        assert hit and hit[0]["in_library"] is True


class TestStandardRefs:
    def test_每条记录字段完整(self):
        for ref in STANDARDS:
            assert ref.code
            assert ref.name
            assert ref.topics

    def test_编号不重复(self):
        codes = [r.code for r in STANDARDS]
        assert len(codes) == len(set(codes)), "存在重复编号"

    def test_matches按关键词计数(self):
        ref = next(r for r in STANDARDS if r.code == "GB 50033-2013")
        assert ref.matches("窗地面积比与采光系数") >= 2
        assert ref.matches("今天天气") == 0


class TestGapActionsIntegration:
    """服务层应把覆盖建议写进缺口的 next_actions。"""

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

    def test_缺口带具体书名(self, service):
        r = service.ask("窗地面积比是多少", {}, top_k=1, persist=False)
        data = r.to_dict()
        assert data["judgment"]["verdict"] == "gap"
        text = " ".join(data["judgment"]["next_actions"])
        assert "GB 50033-2013" in text
        assert "建筑采光设计标准" in text

    def test_缺口返回coverage字段(self, service):
        r = service.ask("隔声要求", {}, top_k=1, persist=False)
        data = r.to_dict()
        assert data["coverage"] is not None
        assert data["coverage"]["missing"]

    def test_非缺口时无coverage(self, service):
        """没有命中时才有 gap；有命中的情况不应带 coverage。"""
        from archspec.clauses.chunker import Clause
        service._engine.index([
            Clause(clause_no="5.5.2", text="疏散楼梯的净宽度不应小于 1.10m。",
                   page=2, document_id="std-a"),
        ])
        service._indexed = True
        r = service.ask("疏散楼梯净宽", {"building_use": "办公建筑",
                                       "fire_rating": "一级",
                                       "position": "地上",
                                       "sprinkler": "设有"},
                        top_k=1, persist=False)
        assert r.to_dict()["coverage"] is None


class TestDomainDisambiguation:
    """「坡道」是歧义词：车库坡道与无障碍坡道都叫坡道。"""

    def test_车库问题判为车库域(self):
        from archspec.qa.sufficiency import find_domain
        d = find_domain("车库坡道坡度")
        assert d is not None
        assert d.key == "garage"

    def test_无障碍问题判为无障碍域(self):
        from archspec.qa.sufficiency import find_domain
        d = find_domain("无障碍坡道坡度")
        assert d is not None
        assert d.key == "barrier_free"

    def test_地下车库判为车库域(self):
        from archspec.qa.sufficiency import find_domain
        d = find_domain("地下车库出入口数量")
        assert d.key == "garage"


class Test真实问法别名:
    """交接说明列的待做：真实问法测试漏 3/10。

    表里只记规范用语时，用户的生活用语永远查不到表 ——
    「太暗」对「采光」，字面零重叠。
    """

    def codes(self, question: str) -> list[str]:
        return [r.code for r in suggest_standards(question).candidates]

    def test_房间太暗指向采光标准(self):
        assert "GB 50033-2013" in self.codes("房间太暗了有什么要求")

    def test_脚步声太吵指向隔声标准(self):
        assert "GB 50118-2010" in self.codes("楼上脚步声太吵")

    def test_地下车位指向车库规范(self):
        assert "JGJ 100-2015" in self.codes("地下车位不够")

    def test_托儿所指向托幼规范(self):
        """这行是表里真缺条目，不是措辞问题：原来根本没收录托幼规范。"""
        assert self.codes("托儿所选址")[0] == "JGJ 39-2016"

    def test_别名不引入无关推荐(self):
        """加词的同时要盯住误命中：泛词会让不相干的规范挤进推荐。"""
        codes = self.codes("消防电梯前室面积")
        assert "GB 50033-2013" not in codes
        assert "GB 50118-2010" not in codes


class Test推荐经过翻译层:
    """缺口推荐前先做一次术语翻译，最终书名仍出自人工核对的表。"""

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

    def test_口语问法靠补充术语查到书名(self, service):
        got = service.suggest_standards_for("房间太暗了有什么要求")
        assert got["candidates"][0]["code"] == "GB 50033-2013"
        assert "采光" in got["matched_by"]
        assert got["term_source"] == "offline"

    def test_原文已含术语时不冒功(self, service):
        got = service.suggest_standards_for("窗地面积比是多少")
        assert got["matched_by"] == []

    def test_判定接口的缺口也带依据(self, service):
        data = service.ask("楼上脚步声太吵", {}, top_k=1, persist=False).to_dict()
        assert data["judgment"]["verdict"] == "gap"
        assert "隔声" in data["coverage"]["matched_by"]

    def test_翻译不出来时依旧无推荐(self, service):
        """没把握就不说书名 —— 指向错误的规范比不指更糟。"""
        got = service.suggest_standards_for("这个方案能不能过审")
        assert got["candidates"] == []
        assert got["matched_by"] == []


class Test自动路径离线优先:
    """模型词更宽，会污染本来正确的推荐。实测「卫生间没有窗」被它
    译成「自然通风」后，推荐跑偏到防烟排烟标准 —— 首条就错。
    所以自动路径离线命中即止，模型只补词典覆盖不到的说法。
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

    def test_离线命中时不劳模型(self, service, monkeypatch):
        calls: list[str] = []
        monkeypatch.setattr("archspec.service.llm_configured", lambda: True)
        monkeypatch.setattr(
            "archspec.service.extract_by_llm",
            lambda q: calls.append(q) or ["自然通风", "采光窗"],
        )
        got = service.suggest_standards_for("房间太暗了有什么要求")
        assert got["candidates"][0]["code"] == "GB 50033-2013"
        assert got["term_source"] == "offline"
        assert calls == []

    def test_离线查不到时才让模型翻译(self, service, monkeypatch):
        monkeypatch.setattr("archspec.service.llm_configured", lambda: True)
        monkeypatch.setattr(
            "archspec.service.extract_by_llm", lambda q: ["层高", "室内净高"])
        got = service.suggest_standards_for("两层楼之间高度多少合适")
        assert got["term_source"] == "llm"
        assert got["candidates"][0]["code"] == "GB 50352-2019"

    def test_模型不可用时保留离线结果(self, service, monkeypatch):
        def boom(question):
            raise RuntimeError("触发限流")

        monkeypatch.setattr("archspec.service.llm_configured", lambda: True)
        monkeypatch.setattr("archspec.service.extract_by_llm", boom)
        got = service.suggest_standards_for("房间太暗了有什么要求")
        assert got["candidates"][0]["code"] == "GB 50033-2013"
        assert got["term_source"] == "offline"

    def test_用户确认过的提取词直接采信(self, service):
        """按钮那条路径有人在环，不必再保守。"""
        data = service.ask("楼上脚步声太吵", {}, top_k=1, persist=False,
                           extra_terms=["隔声"]).to_dict()
        assert data["coverage"]["term_source"] == "confirmed"
        assert data["coverage"]["matched_by"] == ["隔声"]
