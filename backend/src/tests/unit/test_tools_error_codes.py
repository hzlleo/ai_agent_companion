"""harness/tools 结构化错误码测试——枚举值域 / 结果模型默认值 / 文案拒绝。

覆盖面：``ToolErrorCode`` 成员值（全大写蛇形、与成员名一致、``str`` 语义）；
``ToolResultModel.error_code`` 的默认值、序列化字段与机器码 pattern 拒绝
人读文案。
"""

from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from packages.harness.tools.tool_models import ToolErrorCode, ToolResultModel

#: 机器码形态（与结果模型字段 pattern 同源——大写字母开头，后接大写字母 /
#: 数字 / 下划线，总长不超过 64）。
_MACHINE_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")


async def test_error_code_members_are_uppercase_snake() -> None:
    """枚举成员值全大写蛇形且与成员名一致。"""
    for member in ToolErrorCode:
        assert _MACHINE_CODE_RE.fullmatch(member.value)
        assert member.value == member.name


async def test_error_code_default_is_none() -> None:
    """结果模型缺省不携带错误码（成功与历史反序列化形态）。"""
    result = ToolResultModel(tool="echo")
    assert result.error_code is None


async def test_error_code_rejects_prose() -> None:
    """人读文案不能进入机器码字段（pattern 在构造期拒绝）。"""
    with pytest.raises(ValidationError):
        ToolResultModel(tool="echo", ok=False, error_code="未注册工具")


async def test_model_dump_includes_error_code() -> None:
    """序列化面包含错误码字段（LLM 反馈与持久化同源）。"""
    result = ToolResultModel(
        tool="echo",
        ok=False,
        error="未注册工具: echo",
        error_code="UNREGISTERED_TOOL",
    )
    assert result.model_dump()["error_code"] == "UNREGISTERED_TOOL"


async def test_error_code_members_are_strings() -> None:
    """枚举成员是 ``str`` 子类且字符串化输出成员值。"""
    for member in ToolErrorCode:
        assert isinstance(member, str)
        assert str(member) == member.value
