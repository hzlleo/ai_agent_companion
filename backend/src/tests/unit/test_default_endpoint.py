"""默认端点兜底条目构建测试——五角色条目 / 未配置返回 None / 拒绝转译。"""

from __future__ import annotations

import pytest

from packages.harness.config.models import LlmEndpointConfig
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.llm.default_endpoint import (
    DEFAULT_ENDPOINT_ENTRY_NAME,
    build_default_endpoint_entry,
)
from packages.harness.llm.limits import chat_compose_floor


def _endpoint(
    *,
    base_url: str = "http://127.0.0.1:9/v1",
    model: str = "test-model",
    max_context_length: int | None = 32768,
    max_input_tokens: int | None = 30720,
    max_output_tokens: int | None = 2048,
) -> LlmEndpointConfig:
    """构造默认端点配置（五必填项齐全为基底；显式参数覆盖环境值）。"""
    return LlmEndpointConfig(
        base_url=base_url,
        model=model,
        max_context_length=max_context_length,
        max_input_tokens=max_input_tokens,
        max_output_tokens=max_output_tokens,
    )


async def test_build_default_endpoint_entry_builds_a_five_role_entry() -> None:
    """配置齐全：条目名 / 五角色 / provider / 密钥变量 / 三个能力字段逐项落位。"""
    entry = build_default_endpoint_entry(_endpoint())
    assert entry is not None
    assert entry.name == DEFAULT_ENDPOINT_ENTRY_NAME
    assert [role.value for role in entry.roles] == [
        "chat",
        "duty",
        "dream",
        "look_at",
        "embed",
    ]
    assert entry.provider == "openai_compatible"
    assert entry.api_key_env == "LLM_API_KEY"
    assert entry.base_url == "http://127.0.0.1:9/v1"
    assert entry.model == "test-model"
    assert (
        entry.max_context_length,
        entry.max_input_tokens,
        entry.max_output_tokens,
    ) == (32768, 30720, 2048)


async def test_build_default_endpoint_entry_is_none_when_unconfigured() -> None:
    """未配置 → None：缺能力字段与缺模型各一例（兜底不构建）。"""
    assert build_default_endpoint_entry(_endpoint(max_context_length=None)) is None
    assert build_default_endpoint_entry(_endpoint(model="")) is None


async def test_an_input_cap_at_the_compose_floor_is_refused_naming_the_key() -> None:
    """输入帽恰在组装地板：CONFIG_INVALID，details 点名 LLM_MAX_INPUT_TOKENS，
    端点 / 模型与上下文、输出数值不入拒绝文本。"""
    with pytest.raises(BusinessException) as exc_info:
        build_default_endpoint_entry(_endpoint(max_input_tokens=chat_compose_floor()))
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    details_repr = str(exc.details)
    assert "LLM_MAX_INPUT_TOKENS" in details_repr
    rendered = exc.message + details_repr
    assert "http://127.0.0.1:9/v1" not in rendered
    assert "test-model" not in rendered
    assert "32768" not in rendered
    assert "2048" not in rendered


async def test_limits_that_disagree_are_refused() -> None:
    """输入 + 输出超过上下文总长：条目一致性规则转译为 CONFIG_INVALID。"""
    with pytest.raises(BusinessException) as exc_info:
        build_default_endpoint_entry(
            _endpoint(max_context_length=32768, max_input_tokens=31000)
        )
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
