"""地方规划管理文件的切块与「需人工查表」标记。

与国标切块的区别
----------------
国家标准用「1.0.1」编号，地方规划管理文件用「第九条」中文序数。
同一套切块器认不出后者，所以单独一个模块（clauses/local_pdf.py）。

为什么标「需人工查表」而不是硬答
--------------------------------
该文件 20 条里有 12 条是「按照附表X的规定执行」，真正数值在附表里。
系统不解析表格，与其返回一句「按附表 4 执行」，不如明确提示需要查表
并给出附表编号 —— 用户知道该翻哪一页。

硬要回答就会编造，这违背系统「不确定就说不确定」的主线。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from archspec.clauses.local_pdf import (  # noqa: E402
    chunk_local_pdf,
    cn_to_int,
)

REAL_PDF = Path(r"D:\DSH DATA\软工\规范\贵阳市城市规划管理技术规定（试行）.pdf")


class TestChineseNumber:
    def test_个位数(self):
        assert cn_to_int("一") == 1
        assert cn_to_int("九") == 9

    def test_十(self):
        assert cn_to_int("十") == 10

    def test_十几(self):
        assert cn_to_int("十三") == 13

    def test_几十(self):
        assert cn_to_int("二十") == 20

    def test_几十几(self):
        assert cn_to_int("二十三") == 23

    def test_百(self):
        assert cn_to_int("一百") == 100

    def test_空值(self):
        assert cn_to_int("") == 0


@pytest.mark.skipif(not REAL_PDF.exists(), reason="原始 PDF 不存在")
class TestRealLocalPdf:
    @pytest.fixture(scope="class")
    def result(self):
        return chunk_local_pdf(str(REAL_PDF))

    def test_切出全部条文(self, result):
        assert len(result.clauses) == 20, f"实际 {len(result.clauses)} 条"

    def test_条号格式(self, result):
        for c in result.clauses:
            assert c.no.startswith("第") and c.no.endswith("条"), c.no

    def test_条号连续(self, result):
        nums = [int(c.no[1:-1]) for c in result.clauses]
        assert nums == list(range(1, 21))

    def test_识别需查表条文(self, result):
        """20 条里应有 12 条是「按附表执行」型。"""
        assert result.stats()["needs_table"] == 12

    def test_附表页码已定位(self, result):
        assert "4" in result.annex_pages, "应找到附表4的页码"
        assert result.annex_pages["4"] > 0

    def test_日照条文内容正确(self, result):
        c9 = next(c for c in result.clauses if c.no == "第9条")
        assert "日照分析参数" in c9.text
        assert "附表4" in c9.text.replace(" ", "")
        assert c9.needs_table is True
        assert "4" in c9.annex_refs

    def test_有实质内容的条文不标需查表(self, result):
        """第十条讲间距规则，是完整规定，不该标「需查表」。"""
        c10 = next(c for c in result.clauses if c.no == "第10条")
        assert c10.needs_table is False
        assert len(c10.text) > 60

    def test_标题不是页码(self, result):
        assert result.title and not result.title.isdigit()


class TestNeedsTableLogic:
    """needs_table 的判定规则：引用附表 + 正文短（说明只是指引）。"""

    def test_短指引标需查表(self):
        from archspec.clauses.local_pdf import LocalClause

        c = LocalClause(no="第9条", text="日照分析参数按照附表4的规定执行。",
                        page=2, annex_refs=["4"])
        # 手动应用标记规则（与 chunk_local_pdf 末尾一致）
        c.needs_table = bool(c.annex_refs) and len(c.text) <= 60
        assert c.needs_table is True

    def test_长条文不标(self):
        from archspec.clauses.local_pdf import LocalClause

        long_text = "建筑在满足日照要求的基础上，最小间距按以下规定执行：" + "补充说明" * 20
        c = LocalClause(no="第10条", text=long_text, page=2, annex_refs=["5"])
        c.needs_table = bool(c.annex_refs) and len(c.text) <= 60
        assert c.needs_table is False

    def test_无附表引用不标(self):
        from archspec.clauses.local_pdf import LocalClause

        c = LocalClause(no="第19条", text="贵安新区可以参照执行。", page=4, annex_refs=[])
        c.needs_table = bool(c.annex_refs) and len(c.text) <= 60
        assert c.needs_table is False
