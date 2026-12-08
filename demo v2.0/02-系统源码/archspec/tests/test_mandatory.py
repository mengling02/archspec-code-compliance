"""强制性条文标识测试。

背景
----
图片里的方案是「读 PDF 字体 bold 标记识别强条」。实测这批 PDF 不可行：

    GB 50352  主字体 HiddenHorzOCR(3436 段)，bold 标记 4375 个全部 normal
    GB 55019  主字体 STSong-Light(1689 段)，全部 normal
    GB 55037  主字体 HiddenHorzOCR(1991 段)，全部 normal

OCR 转制版的排版信息在图形层，文本层统一字体。改用公告文本解析 ——
它反而是最权威的来源：住建部公告本身写明哪些条文强制。

三类公告 + 一个陷阱
-------------------
  1. 全文强制：「本规范为强制性工程建设规范，全部条文必须严格执行」
  2. 指定条号：「其中，第 4.3.1、6.7.4、6.8.6、6.8.9 条为强制性条文」
  3. 废止他人：GB 55037 公告里的「同时废止《建筑设计防火规范》GB50016 第3.2.2…条」

第 3 类是陷阱：把它误当成本书强条会标错几百条。测试必须锁住这一点。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from archspec.clauses.mandatory import (  # noqa: E402
    MandatoryInfo,
    parse_mandatory,
    parse_pdf,
)


class TestFullMandatory:
    def test_全文强制表述(self):
        text = "本规范为强制性工程建设规范，全部条文必须严格执行。"
        info = parse_mandatory(text)
        assert info.kind == "full"
        assert info.clause_nos == []

    def test_简写表述(self):
        info = parse_mandatory("全部条文必须严格执行。")
        assert info.kind == "full"

    def test_全文强制时带废止清单不误判(self):
        """GB 55037 真实公告：既有「全部条文强制执行」，又列出废止别家的条号。

        必须判为 full，且不能把废止清单里的条号当成自己的强条。
        """
        text = (
            "本规范为强制性工程建设规范，全部条文必须严格执行。"
            "同时废止下列工程建设标准相关强制性条文："
            "一、《建筑设计防火规范》GB50016 第3.2.2、3.2.3、5.3.1、5.3.2条。"
        )
        info = parse_mandatory(text)
        assert info.kind == "full"
        assert info.clause_nos == [], "不应把废止清单的条号当成本书强条"


class TestListedMandatory:
    def test_指定条号(self):
        text = "其中，第4.3.1、6.7.4、6.8.6、6.8.9条为强制性条文，必须严格执行。"
        info = parse_mandatory(text)
        assert info.kind == "listed"
        assert info.clause_nos == ["4.3.1", "6.7.4", "6.8.6", "6.8.9"]

    def test_条号带空格(self):
        """OCR 常把 4.3.1 写成 4 . 3 . 1。"""
        text = "其中，第 4 . 3 . 1 、 6 . 7 . 4 条为强制性条文"
        info = parse_mandatory(text)
        assert "4.3.1" in info.clause_nos
        assert "6.7.4" in info.clause_nos

    def test_去重(self):
        text = "其中，第1.1.1、1.1.1、1.1.2条为强制性条文"
        info = parse_mandatory(text)
        assert info.clause_nos == ["1.1.1", "1.1.2"]


class TestNoMandatory:
    def test_无强条信息(self):
        info = parse_mandatory("本标准由住房和城乡建设部发布。")
        assert info.kind == "none"

    def test_空文本(self):
        info = parse_mandatory("")
        assert info.kind == "none"


class TestPriority:
    def test_指定条号优先于全文强制(self):
        """少数公告同时出现两种表述，具体条号更可信。"""
        text = (
            "其中，第4.3.1、6.7.4条为强制性条文，必须严格执行。"
            "本规范为强制性工程建设规范。"
        )
        info = parse_mandatory(text)
        assert info.kind == "listed", "具体条号应优先"
        assert "4.3.1" in info.clause_nos


class TestSerialization:
    def test_可序列化(self):
        info = MandatoryInfo(kind="listed", clause_nos=["1.1.1"], source_page=4,
                            reason="测试")
        d = info.to_dict()
        assert d["kind"] == "listed"
        assert d["clause_nos"] == ["1.1.1"]
        assert d["source_page"] == 4


REAL_DIR = Path(r"D:\DSH DATA\软工\规范")
REAL_CASES = [
    ("GB 50352", "民用建筑设计统一标准GB 50352-2019.pdf", "listed", 4),
    ("GB 55019", "GB55019-2021建筑与市政工程无障碍通用规范.pdf", "full", 0),
    ("GB 55031", "民用建筑通用规范GB55031-2022 .pdf", "full", 0),
    ("GB 55037", "建筑防火通用规范GB 55037-2022（高清带目录）.pdf", "full", 0),
]


@pytest.mark.parametrize("name,filename,expect_kind,expect_n", REAL_CASES)
def test_真实PDF解析(name, filename, expect_kind, expect_n):
    """用真实的 4 份规范 PDF 验证解析结果。

    文件不存在时跳过（换机器或清理后仍可跑其余测试）。
    """
    path = REAL_DIR / filename
    if not path.exists():
        pytest.skip(f"原始 PDF 不存在: {path}")

    info = parse_pdf(str(path))
    assert info.kind == expect_kind, f"{name} 应为 {expect_kind}，实际 {info.kind}"
    assert information_page_ok(info)
    if expect_kind == "listed":
        assert len(info.clause_nos) == expect_n


def information_page_ok(info: MandatoryInfo) -> bool:
    """公告页应在第 1-10 页之间被找到。"""
    return info.kind == "none" or 1 <= info.source_page <= 10
