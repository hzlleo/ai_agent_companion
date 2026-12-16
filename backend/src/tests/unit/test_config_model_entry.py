"""harness/config model_entry 测试——条目归一化 / 密钥解析 / 校验路径。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from packages.harness.config.loader import parse_llm_config_section
from packages.harness.config.model_entry import (
    SUPPORTED_MODEL_ROLES,
    LlmModelEntry,
    ModelRole,
    parse_model_entry,
    resolve_api_key,
    url_has_userinfo,
)
from packages.harness.config.model_resolver import ModelResolver
from packages.harness.config.models import LlmConfig, MultimodalFallbackConfig
from packages.harness.config.validation_reason import format_validation_reason
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.llm.limits import chat_compose_floor
from packages.harness.llm.route_policy_models import RouteConditionModel, RoutePolicyModel

#: R4 拒绝消息点名的条目名（模块常量——断言只引用名字，不重写实现文案）。
_FLOOR_GUARD_ENTRY: str = "floor-guard"


def _chat_entry_named(name: str, max_input_tokens: int) -> LlmModelEntry:
    """声明 chat 角色的条目（输入帽可指定——R4 地板判定的载体）。"""
    return parse_model_entry(
        {
            "name": name,
            "base_url": "http://h/v1",
            "model": "m",
            "max_context_length": 131072,
            "max_input_tokens": max_input_tokens,
            "max_output_tokens": 8192,
            "roles": ["chat"],
        }
    )


async def test_a_chat_entry_at_the_compose_floor_is_refused_by_its_name() -> None:
    """R4：声明 chat 且输入帽恰在组装地板的条目被容器拒绝，消息点名条目与地板。"""
    with pytest.raises(ValidationError) as exc_info:
        LlmConfig(
            models=[_chat_entry_named(_FLOOR_GUARD_ENTRY, chat_compose_floor())],
            role_bindings={},
        )
    message = str(exc_info.value)
    assert _FLOOR_GUARD_ENTRY in message
    assert str(chat_compose_floor()) in message


async def test_a_chat_entry_above_the_compose_floor_passes() -> None:
    """R4：声明 chat 且输入帽高于地板的条目照常通过（地板只拒等于与低于）。"""
    parsed = LlmConfig(
        models=[_chat_entry_named("above-floor", chat_compose_floor() + 1)],
        role_bindings={},
    )
    assert parsed.models[0].max_input_tokens == chat_compose_floor() + 1


async def test_a_non_chat_entry_below_the_floor_passes() -> None:
    """R4：非 chat 条目不受地板约束（embed 条目小输入帽照常注册）。"""
    entry = parse_model_entry(
        {
            "name": "small-embed",
            "base_url": "http://h/v1",
            "model": "m",
            "max_context_length": 8192,
            "max_input_tokens": 8192,
            "max_output_tokens": 0,
            "roles": ["embed"],
        }
    )
    parsed = LlmConfig(models=[entry], role_bindings={"embed": "small-embed"})
    assert parsed.models[0].max_input_tokens == 8192


async def test_an_entry_bound_to_chat_without_declaring_it_is_refused() -> None:
    """R4：未声明 chat 但被 role_bindings 绑定到 chat 的条目同受地板约束。"""
    entry = parse_model_entry(
        {
            "name": "bound-only",
            "base_url": "http://h/v1",
            "model": "m",
            "max_context_length": 131072,
            "max_input_tokens": chat_compose_floor(),
            "max_output_tokens": 8192,
            "roles": [],
        }
    )
    with pytest.raises(ValidationError) as exc_info:
        LlmConfig(models=[entry], role_bindings={"chat": "bound-only"})
    assert "bound-only" in str(exc_info.value)


async def test_an_entry_targeted_by_a_chat_policy_is_refused() -> None:
    """R4：chat 源策略的目标角色绑定到的条目同受地板约束。"""
    entry = parse_model_entry(
        {
            "name": "policy-target",
            "base_url": "http://h/v1",
            "model": "m",
            "max_context_length": 131072,
            "max_input_tokens": chat_compose_floor(),
            "max_output_tokens": 8192,
            "roles": [],
        }
    )
    policy = RoutePolicyModel(
        name="night",
        source_role="chat",
        target_role="chat_night",
        priority=10,
        condition=RouteConditionModel(),
    )
    with pytest.raises(ValidationError) as exc_info:
        LlmConfig(
            models=[entry],
            role_bindings={"chat_night": "policy-target"},
            route_policies=[policy],
        )
    assert "policy-target" in str(exc_info.value)


async def test_the_default_example_entries_pass_the_compose_floor() -> None:
    """R4：default_models 的示例条目（含示例绑定与策略）全部通过地板规则。"""
    parsed = LlmConfig(
        models=[parse_model_entry(raw) for raw in LlmConfig.default_models()],
        role_bindings=LlmConfig.default_role_bindings(),
        route_policies=[
            RoutePolicyModel.model_validate(raw)
            for raw in LlmConfig.default_route_policies()
        ],
    )
    assert parsed.models


def _duplicate_entry(model: str, roles: list[str], max_input_tokens: int) -> LlmModelEntry:
    """同名对的成员条目（``model`` 字段区分成员——断言据此指认受检的是哪一个）。"""
    return parse_model_entry(
        {
            "name": "dup",
            "base_url": "http://h/v1",
            "model": model,
            "max_context_length": 131072,
            "max_input_tokens": max_input_tokens,
            "max_output_tokens": 8192,
            "roles": roles,
        }
    )


async def test_duplicate_name_declaring_chat_is_judged_on_its_own_numbers() -> None:
    """R4：同名条目逐条裁决——声明 chat 的条目按自己的输入帽受检，后者的数字不代其受检。"""
    declaring = _duplicate_entry("m-declaring", ["chat"], chat_compose_floor() + 1)
    follower = _duplicate_entry("m-follower", ["duty"], chat_compose_floor())
    parsed = LlmConfig(models=[declaring, follower], role_bindings={})
    assert parsed.models[0].max_input_tokens == chat_compose_floor() + 1
    assert ModelResolver([declaring, follower]).resolve("chat") is declaring


async def test_duplicate_name_refusal_names_the_declaring_entry_numbers() -> None:
    """R4：声明 chat 的条目低于地板即拒——即便同名的后一条目高于地板；拒绝消息点名受检条目的两个数字。"""
    declaring = _duplicate_entry("m-declaring", ["chat"], chat_compose_floor() - 1)
    follower = _duplicate_entry("m-follower", ["duty"], chat_compose_floor() + 1)
    with pytest.raises(ValidationError) as exc_info:
        LlmConfig(models=[declaring, follower], role_bindings={})
    message = str(exc_info.value)
    assert "dup" in message
    assert str(chat_compose_floor() - 1) in message
    assert str(chat_compose_floor()) in message
    assert ModelResolver([declaring, follower]).resolve("chat") is declaring


async def test_a_bound_duplicate_name_is_judged_on_the_last_entry_only() -> None:
    """R4：被绑到 chat 的名字按名字表取最后一个条目受检——前面条目的输入帽不参与。"""
    below = _duplicate_entry("m-below", ["duty"], chat_compose_floor())
    above = _duplicate_entry("m-above", ["duty"], chat_compose_floor() + 1)
    parsed = LlmConfig(models=[below, above], role_bindings={"chat": "dup"})
    assert parsed.role_bindings == {"chat": "dup"}
    assert ModelResolver([below, above], {"chat": "dup"}).resolve("chat") is above

    with pytest.raises(ValidationError) as exc_info:
        LlmConfig(models=[above, below], role_bindings={"chat": "dup"})
    message = str(exc_info.value)
    assert "dup" in message
    assert str(chat_compose_floor()) in message
    assert ModelResolver([above, below], {"chat": "dup"}).resolve("chat") is below


def _limits(**overrides: object) -> dict[str, object]:
    """构造满足条目一致性规则的三个能力字段（数字字面量单源——用例复用）。"""
    limits: dict[str, object] = {
        "max_context_length": 131072,
        "max_input_tokens": 122880,
        "max_output_tokens": 8192,
    }
    limits.update(overrides)
    return limits


async def test_model_role_enum_values() -> None:
    """角色值域锁定（chat / duty / dream / look_at / embed）。"""
    assert {member.value for member in ModelRole} == {
        "chat",
        "duty",
        "dream",
        "look_at",
        "embed",
    }
    assert frozenset({"chat", "duty", "dream", "look_at", "embed"}) == SUPPORTED_MODEL_ROLES


async def test_parse_model_entry_full_fields() -> None:
    """全字段条目归一化：roles 枚举化 + concurrency / multimodal 透传。"""
    entry = parse_model_entry(
        {
            "name": "main-chat",
            "provider": "openai_compatible",
            "base_url": "https://api.example.com/v1",
            "api_key_env": "MAIN_CHAT_API_KEY",
            "model": "glm-5.3",
            **_limits(),
            "roles": ["chat", "duty"],
            "concurrency": 4,
            "multimodal": True,
        }
    )
    assert entry.name == "main-chat"
    assert entry.provider == "openai_compatible"
    assert entry.base_url == "https://api.example.com/v1"
    assert entry.api_key_env == "MAIN_CHAT_API_KEY"
    assert entry.model == "glm-5.3"
    assert entry.roles == [ModelRole.CHAT, ModelRole.DUTY]
    assert entry.concurrency == 4
    assert entry.multimodal is True


async def test_parse_model_entry_defaults() -> None:
    """最小条目：provider 默认 openai_compatible，roles 空列表。"""
    entry = parse_model_entry(
        {"name": "n", "base_url": "http://h/v1", "model": "m", **_limits()}
    )
    assert entry.provider == "openai_compatible"
    assert entry.roles == []
    assert entry.concurrency is None
    assert entry.multimodal is False
    assert entry.api_key_env == ""


async def test_parse_model_entry_strips_whitespace() -> None:
    """关键字段去首尾空白（name/base_url/model 非空契约）。"""
    entry = parse_model_entry(
        {"name": "  n  ", "base_url": "  http://h/v1 ", "model": " m ", **_limits()}
    )
    assert entry.name == "n"
    assert entry.base_url == "http://h/v1"
    assert entry.model == "m"


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        pytest.param("base_url", None, id="base_url-none"),
        pytest.param("base_url", 5, id="base_url-number"),
        pytest.param("base_url", True, id="base_url-bool"),
        pytest.param("base_url", ["http://h/v1"], id="base_url-list"),
        pytest.param("model", 7, id="model-number"),
    ],
)
async def test_parse_model_entry_refuses_a_non_string_base_url_or_model(
    field: str, bad_value: object
) -> None:
    """非字符串形态的 base_url / model 原值交模型裁决：恰一处 string_type。"""
    raw = {"name": "n", "base_url": "http://h/v1", "model": "m", **_limits()}
    raw[field] = bad_value
    with pytest.raises(ValidationError) as exc_info:
        parse_model_entry(raw)
    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == (field,)
    assert errors[0]["type"] == "string_type"


@pytest.mark.parametrize(
    "bad_value",
    [
        pytest.param(None, id="none"),
        pytest.param(5, id="number"),
        pytest.param(True, id="bool"),
        pytest.param(["KEY"], id="list"),
    ],
)
async def test_parse_model_entry_refuses_a_non_string_api_key_env(bad_value: object) -> None:
    """非字符串形态的 api_key_env 原值交模型裁决：恰一处 string_type。"""
    raw = {"name": "n", "base_url": "http://h/v1", "model": "m", **_limits()}
    raw["api_key_env"] = bad_value
    with pytest.raises(ValidationError) as exc_info:
        parse_model_entry(raw)
    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == ("api_key_env",)
    assert errors[0]["type"] == "string_type"


async def test_parse_model_entry_refuses_a_null_provider() -> None:
    """provider 为 null 的原值交模型裁决：恰一处 string_type。"""
    raw = {"name": "n", "base_url": "http://h/v1", "model": "m", **_limits()}
    raw["provider"] = None
    with pytest.raises(ValidationError) as exc_info:
        parse_model_entry(raw)
    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == ("provider",)
    assert errors[0]["type"] == "string_type"


@pytest.mark.parametrize(
    "bad_value",
    [
        pytest.param(None, id="none"),
        pytest.param(5, id="number"),
        pytest.param(True, id="bool"),
        pytest.param(["n"], id="list"),
    ],
)
async def test_parse_model_entry_refuses_a_non_string_name(bad_value: object) -> None:
    """非字符串形态的 name 原值交模型裁决：恰一处 string_type。"""
    raw = {"name": bad_value, "base_url": "http://h/v1", "model": "m", **_limits()}
    with pytest.raises(ValidationError) as exc_info:
        parse_model_entry(raw)
    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == ("name",)
    assert errors[0]["type"] == "string_type"


@pytest.mark.parametrize(
    ("field", "raw_value", "expected_value", "expected_type"),
    [
        pytest.param("concurrency", "8", 8, None, id="concurrency-numeric-string"),
        pytest.param("concurrency", "8.0", 8, None, id="concurrency-float-string"),
        pytest.param("concurrency", 2.0, 2, None, id="concurrency-whole-float"),
        pytest.param("concurrency", 2.5, None, "int_from_float", id="concurrency-fraction"),
        pytest.param("concurrency", "abc", None, "int_parsing", id="concurrency-non-numeric"),
        pytest.param("concurrency", [], None, "int_type", id="concurrency-list"),
        pytest.param("multimodal", "false", False, None, id="multimodal-false-string"),
        pytest.param("multimodal", "no", False, None, id="multimodal-no-string"),
        pytest.param("multimodal", "off", False, None, id="multimodal-off-string"),
        pytest.param("multimodal", 0, False, None, id="multimodal-zero"),
        pytest.param("multimodal", "maybe", None, "bool_parsing", id="multimodal-other-string"),
        pytest.param("multimodal", 2, None, "bool_parsing", id="multimodal-two"),
        pytest.param("multimodal", None, None, "bool_type", id="multimodal-null"),
        pytest.param("multimodal", 1, True, None, id="multimodal-number"),
    ],
)
async def test_parse_model_entry_hands_concurrency_and_multimodal_to_the_model(
    field: str, raw_value: object, expected_value: object, expected_type: str | None
) -> None:
    """concurrency / multimodal 原值交模型裁决：收敛为值或恰一处该类型错误。"""
    raw = {"name": "n", "base_url": "http://h/v1", "model": "m", **_limits()}
    raw[field] = raw_value
    if expected_type is None:
        entry = parse_model_entry(raw)
        assert getattr(entry, field) == expected_value
    else:
        with pytest.raises(ValidationError) as exc_info:
            parse_model_entry(raw)
        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == (field,)
        assert errors[0]["type"] == expected_type


async def test_parse_model_entry_empty_required_field_rejected() -> None:
    """空 name / model 被 min_length 校验拒绝。"""
    with pytest.raises(ValidationError):
        parse_model_entry(
            {"name": "  ", "base_url": "http://h/v1", "model": "m", **_limits()}
        )
    with pytest.raises(ValidationError):
        parse_model_entry(
            {"name": "n", "base_url": "http://h/v1", "model": "", **_limits()}
        )


async def test_parse_model_entry_invalid_concurrency_rejected() -> None:
    """concurrency 越界（<=0）被 ge=1 校验拒绝。"""
    with pytest.raises(ValidationError):
        parse_model_entry(
            {
                "name": "n",
                "base_url": "http://h/v1",
                "model": "m",
                **_limits(),
                "concurrency": 0,
            }
        )


async def test_parse_model_entry_unknown_role_rejected() -> None:
    """未知角色名 → CONFIG_INVALID（含合法值提示）。"""
    with pytest.raises(BusinessException) as exc_info:
        parse_model_entry(
            {"name": "n", "base_url": "http://h/v1", "model": "m", "roles": ["chat", "vip"]}
        )
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    assert "vip" in str(exc_info.value.details)


async def test_parse_model_entry_roles_not_list_rejected() -> None:
    """roles 非 list → CONFIG_INVALID。"""
    with pytest.raises(BusinessException) as exc_info:
        parse_model_entry({"name": "n", "base_url": "http://h/v1", "model": "m", "roles": "chat"})
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID


async def test_parse_model_entry_non_dict_rejected() -> None:
    """条目非 mapping → CONFIG_INVALID。"""
    raw: object = "not-a-dict"
    with pytest.raises(BusinessException) as exc_info:
        parse_model_entry(raw)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    assert exc_info.value.message == "模型条目必须是 mapping（got=str）"


async def test_a_missing_capability_field_says_it_is_missing() -> None:
    """缺写的能力字段按缺失拒绝（Field required）；显式 null 仍按整数类型拒绝。"""
    raw = {"name": "n", "base_url": "http://h/v1", "model": "m", **_limits()}
    del raw["max_output_tokens"]
    with pytest.raises(ValidationError) as missing_info:
        parse_model_entry(raw)
    assert (
        format_validation_reason(missing_info.value, 200)
        == "max_output_tokens: Field required"
    )

    nulled = {"name": "n", "base_url": "http://h/v1", "model": "m", **_limits()}
    nulled["max_output_tokens"] = None
    with pytest.raises(ValidationError) as null_info:
        parse_model_entry(nulled)
    assert format_validation_reason(null_info.value, 200) == (
        "max_output_tokens: Input should be a valid integer"
    )


async def test_entry_role_refusals_name_the_entry() -> None:
    """roles 形态与未知角色的拒绝：消息点名条目（规则加定位键），details 保持原样。"""
    with pytest.raises(BusinessException) as shape_info:
        parse_model_entry(
            {"name": "bad-roles", "base_url": "http://h/v1", "model": "m", "roles": "chat"}
        )
    assert shape_info.value.code == ErrorCode.CONFIG_INVALID
    assert shape_info.value.details["entry"] == "bad-roles"
    assert set(shape_info.value.details) == {"reason", "entry"}
    assert shape_info.value.message == f"{shape_info.value.details['reason']}（entry=bad-roles）"

    with pytest.raises(BusinessException) as unknown_info:
        parse_model_entry(
            {
                "name": "bad-roles",
                "base_url": "http://h/v1",
                "model": "m",
                "roles": ["chat", "wizard"],
            }
        )
    assert unknown_info.value.code == ErrorCode.CONFIG_INVALID
    details = unknown_info.value.details
    assert details["entry"] == "bad-roles"
    assert details["invalid_roles"] == ["wizard"]
    assert details["valid_roles"] == sorted(SUPPORTED_MODEL_ROLES)
    assert set(details) == {"reason", "entry", "invalid_roles", "valid_roles"}
    assert unknown_info.value.message == (
        f"{details['reason']}（entry=bad-roles; invalid_roles=['wizard']）"
    )


async def test_resolve_api_key_bare_and_interpolated(monkeypatch: pytest.MonkeyPatch) -> None:
    """密钥解析：裸名与 ${ENV_VAR} 形式等价；缺失返回空串。"""
    monkeypatch.setenv("PROVIDER_X_KEY", "sk-abc123")
    assert resolve_api_key("PROVIDER_X_KEY") == "sk-abc123"
    assert resolve_api_key("${PROVIDER_X_KEY}") == "sk-abc123"
    assert resolve_api_key("") == ""
    assert resolve_api_key(None) == ""
    assert resolve_api_key("NEVER_SET_KEY_XYZ") == ""


async def test_resolve_api_key_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """首选变量缺失时读兜底变量。"""
    monkeypatch.delenv("PRIMARY_KEY_XYZ", raising=False)
    monkeypatch.setenv("FALLBACK_KEY_XYZ", "sk-fb")
    assert resolve_api_key("PRIMARY_KEY_XYZ", fallback_env="FALLBACK_KEY_XYZ") == "sk-fb"


async def test_llm_model_entry_is_immutable_model() -> None:
    """条目为 Pydantic 模型（frozen 语义由 pydantic 默认非 frozen——
    此处锁定其为 BaseModel 实例，热重建安全依赖其不可变使用约定）。"""
    entry = LlmModelEntry(
        name="n",
        base_url="http://h/v1",
        model="m",
        max_context_length=131072,
        max_input_tokens=122880,
        max_output_tokens=8192,
    )
    assert isinstance(entry, LlmModelEntry)
    dumped = entry.model_dump()
    assert dumped["name"] == "n"
    assert dumped["roles"] == []


async def test_parse_model_entry_carries_capability_limits() -> None:
    """数字字符串形态的三个能力字段透传并收敛为 int。"""
    entry = parse_model_entry(
        {
            "name": "n",
            "base_url": "http://h/v1",
            "model": "m",
            "max_context_length": "131072",
            "max_input_tokens": "122880",
            "max_output_tokens": "8192",
        }
    )
    assert entry.max_context_length == 131072
    assert entry.max_input_tokens == 122880
    assert entry.max_output_tokens == 8192
    assert isinstance(entry.max_context_length, int)
    assert isinstance(entry.max_input_tokens, int)
    assert isinstance(entry.max_output_tokens, int)


@pytest.mark.parametrize(
    "limit_key",
    ["max_context_length", "max_input_tokens", "max_output_tokens"],
)
async def test_capability_limits_are_required(limit_key: str) -> None:
    """任一能力字段缺失即 ValidationError 且 location 命名该字段。"""
    raw = {"name": "n", "base_url": "http://h/v1", "model": "m", **_limits()}
    del raw[limit_key]
    with pytest.raises(ValidationError) as exc_info:
        parse_model_entry(raw)
    assert any(error["loc"] == (limit_key,) for error in exc_info.value.errors())


@pytest.mark.parametrize(
    ("limit_key", "bad_value"),
    [
        ("max_context_length", 0),
        ("max_input_tokens", 0),
        ("max_output_tokens", -1),
    ],
)
async def test_capability_bounds_are_enforced(limit_key: str, bad_value: int) -> None:
    """越界能力字段（C=0 / I=0 / O=-1）被声明边界拒绝且 location 命名字段。"""
    raw = {"name": "n", "base_url": "http://h/v1", "model": "m", **_limits()}
    raw[limit_key] = bad_value
    with pytest.raises(ValidationError) as exc_info:
        parse_model_entry(raw)
    assert any(error["loc"] == (limit_key,) for error in exc_info.value.errors())


async def test_input_plus_output_must_not_exceed_context() -> None:
    """最大输入 + 最大输出不得超过上下文总长：超过拒绝、相等放行（闭区间）。

    该构造下另两条一致性规则必然成立（最大输出非 0、无条目级缺省
    max_tokens），故拒绝只能来自和式规则——以错误的类型与位置断言，不钉文案。
    """
    over = {"name": "n", "base_url": "http://h/v1", "model": "m"}
    over.update(_limits(max_context_length=9, max_input_tokens=5, max_output_tokens=5))
    with pytest.raises(ValidationError) as exc_info:
        parse_model_entry(over)
    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["type"] == "value_error"
    assert errors[0]["loc"] == ()

    equal = {"name": "n", "base_url": "http://h/v1", "model": "m"}
    equal.update(_limits(max_context_length=10, max_input_tokens=5, max_output_tokens=5))
    entry = parse_model_entry(equal)
    assert entry.max_input_tokens + entry.max_output_tokens == entry.max_context_length


async def test_default_max_tokens_must_not_exceed_output() -> None:
    """条目级缺省 max_tokens 超过最大输出拒绝；等于最大输出 / 未设置放行。"""
    base = {"name": "n", "base_url": "http://h/v1", "model": "m"}
    over = dict(base)
    over.update(_limits(max_output_tokens=10))
    over["default_params"] = {"max_tokens": 11}
    with pytest.raises(ValidationError):
        parse_model_entry(over)

    equal = dict(base)
    equal.update(_limits(max_output_tokens=10))
    equal["default_params"] = {"max_tokens": 10}
    entry = parse_model_entry(equal)
    assert entry.default_params is not None
    assert entry.default_params.max_tokens == 10

    absent = dict(base)
    absent.update(_limits(max_output_tokens=10))
    assert parse_model_entry(absent).default_params is None


@pytest.mark.parametrize(
    ("roles", "should_pass"),
    [
        (["embed"], True),
        ([], False),
        (["embed", "chat"], False),
        (["chat"], False),
    ],
)
async def test_zero_output_is_for_embed_only_entries(roles: list[str], should_pass: bool) -> None:
    """最大输出为 0 仅限 roles 非空且全为 embed 的条目；其余角色形态以模型级校验错误拒绝。

    该构造下另两条一致性规则必然成立（I + O == C、无条目级缺省 max_tokens），
    故失败只能来自这一条规则——以错误的类型与位置断言，不钉文案。
    """
    raw = {
        "name": "n",
        "base_url": "http://h/v1",
        "model": "m",
        "max_context_length": 8192,
        "max_input_tokens": 8192,
        "max_output_tokens": 0,
        "roles": roles,
    }
    if should_pass:
        entry = parse_model_entry(raw)
        assert entry.max_output_tokens == 0
        assert entry.roles == [ModelRole.EMBED]
    else:
        with pytest.raises(ValidationError) as exc_info:
            parse_model_entry(raw)
        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["type"] == "value_error"
        assert errors[0]["loc"] == ()


@pytest.mark.parametrize(
    "limit_key",
    [
        pytest.param("max_context_length", id="local-max_context_length"),
        pytest.param("max_input_tokens", id="local-max_input_tokens"),
        pytest.param("max_output_tokens", id="local-max_output_tokens"),
    ],
)
async def test_fallback_chain_entries_validate_their_limits(limit_key: str) -> None:
    """回退链条目经 model_validate 同规则裁决：缺任一能力字段拒绝（location 命名该字段），补齐放行。"""
    complete = {
        "name": "lv",
        "base_url": "http://lv/v1",
        "model": "lmv",
        "max_context_length": 8192,
        "max_input_tokens": 7168,
        "max_output_tokens": 1024,
    }
    lacking = {key: value for key, value in complete.items() if key != limit_key}
    with pytest.raises(ValidationError) as exc_info:
        MultimodalFallbackConfig.model_validate({"local": lacking, "remote": None})
    assert any(error["loc"] == ("local", limit_key) for error in exc_info.value.errors())
    fallback = MultimodalFallbackConfig.model_validate({"local": complete, "remote": None})
    assert fallback.local is not None
    assert fallback.local.max_context_length == 8192


async def test_role_binding_rejects_a_zero_output_entry_for_a_generating_role() -> None:
    """容器级绑定校验：输出为 0 的条目被显式绑定到生成角色即拒绝，embed 绑定放行。"""
    zero_entry = parse_model_entry(
        {
            "name": "emb0",
            "base_url": "http://h/v1",
            "model": "m",
            "max_context_length": 8192,
            "max_input_tokens": 8192,
            "max_output_tokens": 0,
            "roles": ["embed"],
        }
    )
    with pytest.raises(ValidationError):
        LlmConfig(models=[zero_entry], role_bindings={"chat": "emb0"})
    parsed = LlmConfig(models=[zero_entry], role_bindings={"embed": "emb0"})
    assert parsed.role_bindings == {"embed": "emb0"}


@pytest.mark.parametrize(
    "level",
    [
        pytest.param("local", id="local"),
        pytest.param("remote", id="remote"),
    ],
)
async def test_fallback_chain_entries_must_be_able_to_generate(level: str) -> None:
    """回退链两级条目都必须能够生成：O = 0 的任一级条目以容器级模型错误拒绝；同形态 O > 0 放行。"""
    base = {
        "name": "lv",
        "base_url": "http://lv/v1",
        "model": "lmv",
        "max_context_length": 16384,
        "max_input_tokens": 8192,
        "roles": ["embed"],
    }
    zero_output = dict(base)
    zero_output["max_output_tokens"] = 0
    with pytest.raises(ValidationError) as exc_info:
        MultimodalFallbackConfig.model_validate({level: zero_output})
    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["type"] == "value_error"
    assert errors[0]["loc"] == ()
    assert "lv" in errors[0]["msg"]

    generative = dict(base)
    generative["max_output_tokens"] = 1024
    fallback = MultimodalFallbackConfig.model_validate({level: generative})
    parsed = {"local": fallback.local, "remote": fallback.remote}
    entry = parsed[level]
    assert entry is not None
    assert entry.max_output_tokens == 1024


async def test_binding_check_follows_the_last_of_duplicate_names() -> None:
    """同名条目的绑定裁决随最后一个（与解析器后注册者覆盖一致）：零输出在前不误拒。"""
    zero_then_generative = [
        LlmModelEntry(
            name="dup",
            base_url="http://h/v1",
            model="m-zero",
            max_context_length=8192,
            max_input_tokens=8192,
            max_output_tokens=0,
            roles=[ModelRole.EMBED],
        ),
        LlmModelEntry(
            name="dup",
            base_url="http://h/v1",
            model="m-gen",
            max_context_length=131072,
            max_input_tokens=122880,
            max_output_tokens=8192,
        ),
    ]
    parsed = LlmConfig(models=zero_then_generative, role_bindings={"chat": "dup"})
    assert parsed.role_bindings == {"chat": "dup"}

    with pytest.raises(ValidationError):
        LlmConfig(models=list(reversed(zero_then_generative)), role_bindings={"chat": "dup"})


def _generative_entry(name: str) -> LlmModelEntry:
    """可生成的条目（最大输出大于 0；能力字段满足 R4 组装地板——绑定 chat 合法）。"""
    return parse_model_entry(
        {
            "name": name,
            "base_url": "http://h/v1",
            "model": "m",
            **_limits(max_context_length=131072, max_input_tokens=122880, max_output_tokens=8192),
        }
    )


def _embed_only_zero_output_entry(name: str) -> LlmModelEntry:
    """输出为 0 的 embed 专用条目。"""
    return parse_model_entry(
        {
            "name": name,
            "base_url": "http://h/v1",
            "model": "m",
            "roles": ["embed"],
            **_limits(max_context_length=8192, max_input_tokens=8192, max_output_tokens=0),
        }
    )


async def test_the_container_strips_binding_targets_itself() -> None:
    """绑定目标由容器自己去首尾空白：带空白的目标经任何构造途径都与条目名同形。"""
    parsed = LlmConfig(models=[_generative_entry("gen")], role_bindings={"chat": " gen "})
    assert parsed.role_bindings == {"chat": "gen"}

    zero = _embed_only_zero_output_entry("emb0")
    with pytest.raises(ValidationError) as exc_info:
        LlmConfig(models=[zero], role_bindings={"chat": " emb0 "})
    assert "[('chat', 'emb0')]" in str(exc_info.value)


@pytest.mark.parametrize(
    "bad_target",
    [
        pytest.param(None, id="null"),
        pytest.param(5, id="number"),
        pytest.param(["gen"], id="list"),
    ],
)
async def test_the_container_refuses_a_non_string_binding_target(bad_target: object) -> None:
    """非字符串的绑定目标不被字符串化：容器以 string_type 拒绝，定位到该角色。"""
    with pytest.raises(ValidationError) as exc_info:
        LlmConfig(models=[_generative_entry("gen")], role_bindings={"chat": bad_target})
    errors = exc_info.value.errors()
    assert [error["loc"] for error in errors] == [("role_bindings", "chat")]
    assert errors[0]["type"] == "string_type"


_USERINFO_TRUE_URLS: list[tuple[str, str]] = [
    ("https://alice:s3cret@example.com/v1", "user-and-password"),
    ("https://alice@example.com/v1", "user-only"),
    ("https://:s3cret@example.com/v1", "password-only"),
    ("https://@example.com/v1", "empty-userinfo"),
    ("HTTPS://alice:s3cret@example.com/v1", "upper-case-scheme"),
    ("https://al%40ice:p%40ss@example.com/v1", "percent-encoded"),
    ("https://alice:s3cret@192.168.1.10:8000/v1", "literal-ip-with-port"),
    ("https://alice:s3cret@example.com@evil.example/v1", "two-at-signs"),
    ("https://alice:s3cret@/v1", "no-host"),
    ("//alice:s3cret@example.com/v1", "no-scheme"),
    ("ftp://alice:s3cret@example.com/v1", "another-scheme"),
    (" https://alice:s3cret@example.com/v1", "leading-space"),
    ("https://alice:s3c\tret@example.com/v1", "tab-inside-the-password"),
    ("https://alice:s3c\nret@example.com/v1", "line-feed-inside-the-password"),
    ("https://\x00alice:s3cret@example.com/v1", "nul-inside-the-user-name"),
]

_USERINFO_FALSE_URLS: list[tuple[str, str]] = [
    ("https://example.com/v1?a=b@c.com", "at-in-the-query"),
    ("https://example.com/users/@me", "at-in-the-path"),
    ("https://example.com/v1@x", "at-in-the-last-path-segment"),
    ("https://example.com/@alice", "at-first-in-the-path"),
    ("https://example.com/v1#alice:s3cret@x", "at-in-the-fragment"),
    ("https://example.com/v1?next=https://alice:s3cret@x/v1", "nested-url-in-the-query"),
    ("https://example.com/v1?u=alice%3As3cret%40x", "encoded-in-the-query"),
    ("https://example.com/v1/", "plain-https"),
    ("http://localhost:8000/v1", "plain-http"),
    ("https://[::1]:8000/v1", "ipv6-literal-host"),
    ("https:///v1", "no-authority"),
    ("https:x//alice:s3cret@example.com/v1", "oblique-form"),
    ("https://[::1]:8000@evil.example/v1", "bracketed-host-urlparse-refuses"),
    ("", "empty"),
    ("example.com/v1", "no-scheme"),
    ("not-a-url", "not-a-url"),
]

_USERINFO_MATRIX: list[tuple[str, str, bool]] = [
    (value, case_id, True) for value, case_id in _USERINFO_TRUE_URLS
] + [(value, case_id, False) for value, case_id in _USERINFO_FALSE_URLS]


@pytest.mark.parametrize(
    ("value", "case_id", "carries"),
    [pytest.param(value, case_id, carries, id=case_id) for value, case_id, carries in _USERINFO_MATRIX],
)
async def test_url_has_userinfo_matches_the_measured_forms(
    value: str, case_id: str, carries: bool
) -> None:
    """url_has_userinfo 按实测的三十一种形态逐项裁决。"""
    assert url_has_userinfo(value) is carries


def _entry_kwargs(base_url: str) -> dict[str, object]:
    """构造携带指定 base_url 的最小合法条目参数（三个能力字段齐备）。"""
    return {"name": "n", "base_url": base_url, "model": "m", **_limits()}


async def test_llm_model_entry_refuses_base_url_userinfo() -> None:
    """携带凭据的 base_url 恰被一处 value_error 拒绝且不回显凭据。"""
    with pytest.raises(ValidationError) as exc_info:
        LlmModelEntry.model_validate(_entry_kwargs("https://alice:s3cret@example.com/v1"))
    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == ("base_url",)
    assert errors[0]["type"] == "value_error"
    assert "userinfo" in errors[0]["msg"]
    assert "alice" not in errors[0]["msg"]
    assert "s3cret" not in errors[0]["msg"]


@pytest.mark.parametrize(
    "base_url",
    [
        pytest.param("https://example.com/users/@me", id="at-in-path"),
        pytest.param("https://example.com/v1?a=b@c.com", id="at-in-query"),
    ],
)
async def test_llm_model_entry_accepts_an_at_sign_outside_the_authority(base_url: str) -> None:
    """路径 / 查询串携带 @ 的 base_url 照常通过条目校验。"""
    entry = LlmModelEntry.model_validate(_entry_kwargs(base_url))
    assert entry.base_url == base_url


@pytest.mark.parametrize(
    "base_url",
    [
        pytest.param("//alice:s3cret@example.com/v1", id="no-scheme"),
        pytest.param("ftp://alice:s3cret@example.com/v1", id="ftp-scheme"),
        pytest.param(" https://alice:s3cret@example.com/v1 ", id="surrounding-space"),
    ],
)
async def test_llm_model_entry_refuses_credentials_in_any_shape(base_url: str) -> None:
    """任意 scheme 与首尾空白形态的凭据 base_url 同被拒绝且不回显凭据。"""
    with pytest.raises(ValidationError) as exc_info:
        LlmModelEntry.model_validate(_entry_kwargs(base_url))
    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == ("base_url",)
    assert errors[0]["type"] == "value_error"
    assert "alice" not in errors[0]["msg"]
    assert "s3cret" not in errors[0]["msg"]


async def test_the_chat_rule_follows_the_block_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """容器规则随 COMPOSE_BLOCK_ env 变化：核心记忆帽 4400 时 9703 被拒且消息携带 11702、11703 通过；帽回缺省时恰在缺省地板的输入帽被拒、地板加一通过。"""
    monkeypatch.setenv("COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS", "4400")
    with pytest.raises(ValidationError) as exc_info:
        LlmConfig(models=[_chat_entry_named("raised-floor", 9703)], role_bindings={})
    assert "11702" in str(exc_info.value)

    parsed = LlmConfig(models=[_chat_entry_named("raised-above", 11703)], role_bindings={})
    assert parsed.models[0].max_input_tokens == 11703

    monkeypatch.delenv("COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS")
    with pytest.raises(ValidationError):
        LlmConfig(models=[_chat_entry_named("default-at-floor", chat_compose_floor())], role_bindings={})
    default = LlmConfig(models=[_chat_entry_named("default-above", chat_compose_floor() + 1)], role_bindings={})
    assert default.models[0].max_input_tokens == chat_compose_floor() + 1


async def test_a_refused_block_cap_is_refused_where_it_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """非法帽在读取处拒绝：0 / -5 / abc 三个取值下 chat 条目的容器构造即失败，错误位置点名 core_memory_max_chars。"""
    for bad in ("0", "-5", "abc"):
        monkeypatch.setenv("COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS", bad)
        with pytest.raises(ValidationError) as exc_info:
            LlmConfig(models=[_chat_entry_named("capped", 122880)], role_bindings={})
        assert any(
            error["loc"] == ("core_memory_max_chars",)
            for error in exc_info.value.errors()
        )


async def test_a_chat_entry_with_a_small_input_cap_is_refused_under_the_default_floor() -> None:
    """加载拒绝：缺省地板下 12288 输入帽的 chat 条目按 CONFIG_INVALID 拒绝且消息携带地板。"""
    with pytest.raises(BusinessException) as exc_info:
        parse_llm_config_section(
            {
                "llm": {
                    "models": [
                        {
                            "name": "small-chat",
                            "base_url": "http://h/v1",
                            "model": "m",
                            "max_context_length": 131072,
                            "max_input_tokens": 12288,
                            "max_output_tokens": 8192,
                            "roles": ["chat"],
                        }
                    ]
                }
            },
            source="config.yaml",
        )
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    assert str(chat_compose_floor()) in exc_info.value.message
