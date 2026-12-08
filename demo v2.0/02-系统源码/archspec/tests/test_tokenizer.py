"""切词与条号归一化测试。"""

from archspec.search.tokenizer import (
    normalize_clause_no,
    tokenize,
    unique_terms,
)


class TestTokenize:
    def test_二元切分产出相邻两字(self):
        tokens = tokenize("疏散楼梯")
        # 4 字连续串 -> 3 个二元组
        assert tokens == ["疏散", "散楼", "楼梯"]

    def test_不产出单字(self):
        """单字是无关查询误命中的根源，必须不产出。"""
        tokens = tokenize("疏散楼梯")
        assert all(len(t) == 2 for t in tokens), tokens

    def test_单字成段时保留(self):
        """单独出现的单字（被标点隔开）保留，否则「梯」查不到任何东西。"""
        assert tokenize("梯") == ["梯"]

    def test_跨标点不拼接(self):
        """「宽。第」这类跨标点的伪二元组不该出现。"""
        tokens = tokenize("净宽。第一")
        assert "宽第" not in tokens
        assert "净宽" in tokens
        assert "第一" in tokens

    def test_英文数字统一小写(self):
        tokens = tokenize("GB 50352")
        assert "gb" in tokens
        assert "50352" in tokens

    def test_虚词二元组被丢弃(self):
        tokens = tokenize("应当符合本条的规定")
        assert "应当" not in tokens
        assert "规定" not in tokens
        assert "本条" in tokens

    def test_保留原文重复以支持词频(self):
        tokens = tokenize("楼梯楼梯", drop_stopwords=False)
        assert tokens.count("楼梯") == 2

    def test_空字符串安全(self):
        assert tokenize("") == []
        assert tokenize(None) == []


class TestUniqueTerms:
    def test_去重且保持顺序(self):
        terms = unique_terms("楼梯 疏散 楼梯")
        assert terms.count("楼梯") == 1
        assert terms.index("楼梯") < terms.index("疏散")


class TestNormalizeClauseNo:
    def test_常见写法都归一(self):
        for variant in ["第5.5.2条", "第 5.5.2 条", "5.5.2", "第5.5.2", "5.5.2条"]:
            assert normalize_clause_no(variant) == "5.5.2", variant

    def test_全角数字(self):
        assert normalize_clause_no("第５.５.２条") == "5.5.2"

    def test_非条号返回None(self):
        for text in ["疏散楼梯", "5", "第5条", "", None]:
            assert normalize_clause_no(text) is None, text
