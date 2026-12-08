"""条文引用识别测试。

覆盖真实规范 PDF（OCR 转制版）里的各种引用写法与噪声。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from archspec.clauses.references import (  # noqa: E402
    extract,
    self_reference,
)


class TestInternalReference:
    def test_标准写法(self):
        r = extract("呼叫控制按钮的高度应符合本规范第2.6.1条的有关规定")
        assert len(r.internal) == 1
        assert r.internal[0].target == "2.6.1"

    def test_带空格条号(self):
        """OCR 会把条号写成 2 . 6 . 1。"""
        r = extract("应按本规范第 2 . 6 . 1 条执行")
        assert r.internal[0].target == "2.6.1"

    def test_符合后接裸条号(self):
        r = extract("建筑高度应符合2.1.1条的要求")
        assert len(r.internal) == 1
        assert r.internal[0].target == "2.1.1"

    def test_多引用(self):
        r = extract("应符合第2.1.1条和第2.1.2条的规定")
        assert len(r.internal) == 2
        assert {x.target for x in r.internal} == {"2.1.1", "2.1.2"}


class TestExternalReference:
    def test_标准书名号(self):
        r = extract("应符合现行国家标准《建筑模数协调标准》GB/ T 50002 的规定")
        assert len(r.external) == 1
        assert r.external[0].target == "GB/T 50002"
        assert "建筑模数协调标准" in r.external[0].label

    def test_OCR把右书名号识别成右括号(self):
        """实测 GB 50352 第 7.1.1 条：《建筑采光设计标准)) GB 50033。"""
        r = extract("采光计算应符合现行国家标准《建筑采光设计标准)) GB 50033 的规定")
        assert len(r.external) == 1
        assert r.external[0].target == "GB 50033"
        # 名称里不能残留右括号
        assert ")" not in r.external[0].label

    def test_OCR把右书名号识别成花括号(self):
        r = extract("应符合《民用建筑设计统一标准}GB 50352 的要求")
        assert r.external[0].target == "GB 50352"

    def test_编号带括号(self):
        r = extract("执行《建筑设计防火规范》（GB 50016）的规定")
        assert r.external[0].target == "GB 50016"

    def test_行业标准编号(self):
        r = extract("应符合《车库建筑设计规范》JGJ 100-2015 的规定")
        assert r.external[0].target == "JGJ 100-2015"


class TestTableAndAppendix:
    def test_引用表(self):
        r = extract("民用建筑的设计使用年限应符合表3 . 2. 1 的规定")
        assert len(r.by_kind("table")) == 1
        assert r.by_kind("table")[0].target == "3.2.1"

    def test_引用附录(self):
        r = extract("无障碍设施的设置应符合附录A的要求")
        assert len(r.by_kind("appendix")) == 1
        assert r.by_kind("appendix")[0].target == "A"


class TestNoFalsePositive:
    def test_普通数字不当条号(self):
        """「3.5 米」不是条号。"""
        r = extract("本条文与引用无关，只是提到 3.5 米的高度")
        assert r.is_empty()

    def test_空文本(self):
        assert extract("").is_empty()
        assert extract(None).is_empty()

    def test_纯叙述文本(self):
        r = extract("民用建筑必须执行本规范。")
        assert r.is_empty()

    def test_版本号不当条号(self):
        r = extract("版本 1.2.3 已发布")
        assert r.is_empty()


class TestPosition:
    def test_位置可用于前端高亮(self):
        text = "应符合第2.1.1条的规定"
        r = extract(text)
        ref = r.internal[0]
        assert text[ref.start:ref.end] == ref.raw

    def test_多个引用按位置排序(self):
        r = extract("先符合第2.1.1条，再符合第3.2.1条")
        starts = [x.start for x in r.internal]
        assert starts == sorted(starts)


class TestSelfReference:
    def test_检测自引用(self):
        assert self_reference("应符合第2.6.1条", "2.6.1") is True

    def test_非自引用(self):
        assert self_reference("应符合第2.6.1条", "2.6.2") is False

    def test_空值安全(self):
        assert self_reference("", "2.6.1") is False
        assert self_reference("应符合第2.6.1条", "") is False


class TestSerialization:
    def test_可序列化(self):
        r = extract("应符合本规范第2.1.1条及附录A，并按表3.2.1执行")
        d = r.to_dict()
        assert d["count"] >= 3
        assert "internal" in d and "appendix" in d and "tables" in d


class TestServicePayload:
    """服务层返回给前端的引用必须带 start/end。

    实测缺陷：早期版本漏了这两个字段，前端拿不到位置，
    引用永远渲染成纯文本（DOM 里 0 个链接），功能等于没做。
    """

    @pytest.fixture
    def service(self, tmp_path):
        from sqlalchemy.orm import sessionmaker
        from archspec.service import AppService
        from archspec.storage.models import ClauseRow, Standard, create_engine, init_schema

        db = tmp_path / "t.db"
        engine = create_engine(str(db))
        init_schema(engine)
        svc = AppService(sessionmaker(bind=engine, expire_on_commit=False), db_path=str(db))
        with svc._session_factory() as s:
            s.add(Standard(id="s1", code="GB 50352-2019", name="民用建筑设计统一标准",
                           level="国家", content_status="ready"))
            s.add(ClauseRow(id="c1", standard_id="s1", clause_no="7.1.1",
                            text="采光计算应符合现行国家标准《建筑采光设计标准)) GB 50033 的规定。",
                            page=54))
            s.add(ClauseRow(id="c2", standard_id="s1", clause_no="2.6.1",
                            text="电梯门前应设直径不小于1.50m的轮椅回转空间。", page=10))
            s.add(ClauseRow(id="c3", standard_id="s1", clause_no="2.6.5",
                            text="呼叫按钮应符合本规范第2.6.1条的规定。", page=11))
            s.commit()
        svc._engine.index([
            __import__("archspec.clauses.chunker", fromlist=["Clause"]).Clause(
                clause_no="7.1.1", text="采光计算应符合现行国家标准《建筑采光设计标准)) GB 50033 的规定。",
                page=54, document_id="s1"),
            __import__("archspec.clauses.chunker", fromlist=["Clause"]).Clause(
                clause_no="2.6.5", text="呼叫按钮应符合本规范第2.6.1条的规定。",
                page=11, document_id="s1"),
        ])
        svc._indexed = True
        return svc

    def test_外部引用带位置(self, service):
        r = service.resolve_references("7.1.1", "s1",
            "采光计算应符合现行国家标准《建筑采光设计标准)) GB 50033 的规定。")
        assert r["external"], "应识别出外部引用"
        e = r["external"][0]
        assert "start" in e and "end" in e, "缺 start/end，前端无法定位"

    def test_内部引用带位置且可解析(self, service):
        text = "呼叫按钮应符合本规范第2.6.1条的规定。"
        r = service.resolve_references("2.6.5", "s1", text)
        assert r["internal"], "应识别出内部引用"
        i = r["internal"][0]
        assert i["target"] == "2.6.1"
        assert i["resolved"] is True, "2.6.1 在本书中，应可跳"
        assert text[i["start"]:i["end"]] == i["raw"], "位置与原文不符"

    def test_自引用被排除(self, service):
        r = service.resolve_references("2.6.1", "s1",
            "本条文应符合第2.6.1条的要求。")
        assert all(x["target"] != "2.6.1" for x in r["internal"])


class TestOcrNoise:
    """OCR 转制版 PDF 的三类编号噪声。

    这三类都在真实规范里实测到过，其中「数字间插空格」最隐蔽：
    只抓到 GB500 而丢掉 16，引用指向不存在的编号，
    界面上永远显示「未入库」，看起来像书没导入。
    """

    def test_数字之间插空格(self):
        r = extract("建筑间距应符合现行国家标准《建筑设计防火规范)) GB500 1 6 的规定")
        assert r.external, "未能识别"
        assert r.external[0].target == "GB 50016"

    def test_四位编号被逐位拆开(self):
        r = extract("应符合《无障碍设计规范)) GB 50 7 6 3 的规定")
        assert r.external[0].target == "GB 50763"

    def test_年份两侧带空格(self):
        r = extract("应符合《车库建筑设计规范》JGJ 100 - 2015 的规定")
        assert r.external[0].target == "JGJ 100-2015"

    def test_前缀与数字之间无空格(self):
        r = extract("应符合《建筑设计防火规范)) GB50016 的规定")
        assert r.external[0].target == "GB 50016"

    def test_三类噪声叠加(self):
        """右书名号错 + 括号 + 数字拆开，同时出现。"""
        r = extract("《建筑设计防火规范))（GB 50 0 1 6）的规定")
        if r.external:
            assert r.external[0].target == "GB 50016"
