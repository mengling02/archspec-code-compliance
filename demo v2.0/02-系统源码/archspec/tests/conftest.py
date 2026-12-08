"""测试全局夹具。

存在的一个理由：缺口推荐会调用查询理解层，而查询理解在配了密钥时
会真的发 HTTP 请求。测试机上有 .env 也不该因此联网 —— 那会让
`pytest` 变成慢而不确定的东西，答辩前跑一遍还可能烧掉调用额度。
所以在这里统一把大模型相关环境变量清掉，强制走离线词典。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

LLM_ENV = (
    "ARCHSPEC_LLM_API_BASE",
    "ARCHSPEC_LLM_API_KEY",
    "ARCHSPEC_LLM_MODEL",
    "ARCHSPEC_LLM_TIMEOUT",
)


@pytest.fixture(autouse=True)
def force_offline(monkeypatch):
    """每条用例都从「未配置大模型」开始。"""
    for name in LLM_ENV:
        monkeypatch.delenv(name, raising=False)
