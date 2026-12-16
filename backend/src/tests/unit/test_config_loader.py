"""harness/config loader 测试——分层加载 / 运行时状态 / 热重载回调 / 异常路径。

全部经 ``tmp_path`` 配置目录注入（config_dir 参数），零真实配置依赖。
"""

from __future__ import annotations

import traceback
from pathlib import Path

import pytest
import yaml
from pydantic import SecretStr

from packages.harness.config import loader
from packages.harness.config.loader import (
    load_all_config,
    load_config_yaml,
    load_extensions_config,
    parse_config_text,
    parse_llm_config_section,
    register_reload_callback,
    reset_config_runtime_state,
    setup_logging_from_settings,
)
from packages.harness.config.model_resolver import get_model_resolver
from packages.harness.config.models import DatabaseConfig, ExtensionsConfig, LogConfig
from packages.harness.config.multimodal_fallback_loader import resolve_multimodal_chain
from packages.harness.config.settings import build_isolated_settings
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.llm.intimate_models import IntimateChannelConfig
from packages.harness.llm.route_policy_models import (
    INTIMATE_BUILTIN_POLICY_NAME,
    INTIMATE_TARGET_ROLE,
)


def _write_config(
    config_dir: Path,
    *,
    yaml_payload: dict[str, object] | None = None,
    yaml_text: str | None = None,
    extensions_payload: dict[str, object] | None = None,
    include_yaml: bool = True,
    include_extensions: bool = True,
) -> None:
    """写入测试配置文件（yaml_payload / yaml_text 二选一；控制文件存在性）。"""
    if include_yaml:
        text = yaml_text if yaml_text is not None else yaml.dump(yaml_payload, allow_unicode=True)
        (config_dir / "config.yaml").write_text(text, encoding="utf-8")
    if include_extensions:
        import json

        payload = (
            extensions_payload
            if extensions_payload is not None
            else {
                "tools": [
                    {
                        "name": "t1",
                        "description": "测试工具",
                        "parameters": {
                            "type": "object",
                            "properties": {"a": {"type": "string"}},
                            "required": ["a"],
                            "additionalProperties": False,
                        },
                        "kind": "http",
                        "http": {"url": "http://127.0.0.1:8091/t1"},
                    }
                ]
            }
        )
        (config_dir / "extensions_config.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )


def _sample_llm_payload() -> dict[str, object]:
    """标准样例 llm 段（1 条目 + 角色绑定 + 回退链，条目恒带能力字段）。"""
    return {
        "llm": {
            "models": [
                {
                    "name": "main",
                    "base_url": "http://h/v1",
                    "api_key_env": "MAIN_KEY",
                    "model": "m1",
                    "max_context_length": 131072,
                    "max_input_tokens": 122880,
                    "max_output_tokens": 8192,
                    "roles": ["chat"],
                },
                {
                    "name": "vision",
                    "base_url": "http://v/v1",
                    "model": "mv",
                    "max_context_length": 8192,
                    "max_input_tokens": 7168,
                    "max_output_tokens": 1024,
                    "roles": ["look_at"],
                    "multimodal": True,
                },
            ],
            "role_bindings": {"duty": "main"},
            "multimodal_fallback": {
                "local": {
                    "name": "lv",
                    "base_url": "http://lv/v1",
                    "model": "lmv",
                    "max_context_length": 8192,
                    "max_input_tokens": 7168,
                    "max_output_tokens": 1024,
                },
                "remote": {
                    "name": "rv",
                    "base_url": "http://rv/v1",
                    "model": "rmv",
                    "max_context_length": 65536,
                    "max_input_tokens": 61440,
                    "max_output_tokens": 4096,
                },
            },
        }
    }


def _model_entry_raw(name: str, **overrides: object) -> dict[str, object]:
    """构造带能力字段的最小模型条目 dict（inline payload 复用；可覆盖键）。"""
    entry: dict[str, object] = {
        "name": name,
        "base_url": "http://h/v1",
        "model": f"m-{name}",
        "max_context_length": 131072,
        "max_input_tokens": 122880,
        "max_output_tokens": 8192,
    }
    entry.update(overrides)
    return entry


#: 占位语法非法的加载期拒绝文案（点名请求头、陈述规则、不携带值）。
_MALFORMED_PLACEHOLDER_REFUSAL = (
    "扩展工具请求头 Authorization 的 {env:} 占位语法非法；须写作 {env:VAR_NAME}"
    "（小写 env，变量名以字母或下划线开头、只含字母数字下划线）"
)
#: 内联密钥形态的加载期拒绝文案（点名请求头与长度上限、不携带值）。
_INLINE_SECRET_REFUSAL = (
    "扩展工具请求头 Authorization 疑似直接写入密钥；请改用 {env:VAR_NAME} 占位（值长度上限 32）"
)

#: 任务书 §1 的文件头（YAML 误写形态共用）。
_T60_HEAD = "llm:\n  models:\n    - name: main\n      base_url: https://h/v1\n"
#: 形态 A——引号未闭合的文件文本与 format_yaml_error 应给的确切文本。
_T60_SHAPE_A_TEXT = _T60_HEAD + '      api_key: "sk-live-SECRET1234567890\n'
_T60_SHAPE_A_REASON = (
    "while scanning a quoted scalar\n"
    '  in "<unicode string>", line 5, column 16:\n'
    "found unexpected end of stream\n"
    '  in "<unicode string>", line 6, column 1:'
)
#: 形态 B——标量上再起 mapping 值的文件文本与应给文本（单标记形态）。
_T60_SHAPE_B_TEXT = _T60_HEAD + "      api_key: sk-live-SECRET1234567890: [x\n"
_T60_SHAPE_B_REASON = (
    "mapping values are not allowed here\n"
    '  in "<unicode string>", line 5, column 40:'
)
#: loader 包装文案的前缀（与实现字面同源——只经常量引用，不在断言内重写）。
_T60_PARSE_PREFIX = "配置解析失败（"
#: 形态——未定义别名（Y7）：别名即密钥的文件文本与应给文本（原话丢掉名字）。
_T60_ALIAS_TEXT = _T60_HEAD + "      api_key: *sk-live-SECRET1234567890\n"
_T60_ALIAS_REASON = (
    "found undefined alias\n"
    '  in "<unicode string>", line 5, column 16:'
)
#: 形态——三个内建 tag（Y8）：解析器自身 KeyError / ValueError 的文件文本与类名。
_T60_TAGGED_SHAPES = [
    pytest.param(
        _T60_HEAD + "      api_key: !!bool sk-live-SECRET1234567890\n",
        "KeyError",
        id="bool",
    ),
    pytest.param(
        _T60_HEAD + "      api_key: !!int sk-live-SECRET1234567890\n",
        "ValueError",
        id="int",
    ),
    pytest.param(
        _T60_HEAD + "      api_key: !!float sk-live-SECRET1234567890\n",
        "ValueError",
        id="float",
    ),
]
#: 解析器异类异常的 reason 前缀（与实现字面同源——只经常量引用，不在断言内重写）。
_T60_PARSER_RAISED_PREFIX = "YAML 解析器抛出 "
#: 密钥的小写形态（pyyaml 对 !!bool 的报错文本使用小写——大小写各验一遍）。
_T60_SECRET_LOWER = "sk-live-secret1234567890"


def _extensions_payload_with_header(header_value: str) -> dict[str, object]:
    """示例工具首个工具的请求头面替换为给定值（加载期拒绝参数化承载）。"""
    tool = ExtensionsConfig.default_tools()[0]
    http = tool["http"]
    assert isinstance(http, dict)
    http["headers"] = {"Authorization": header_value}
    return {"enabled": True, "tools": [tool]}


async def test_load_config_yaml_populates_runtime_state(tmp_path: Path) -> None:
    """加载成功：runtime_llm_config / 解析器索引 / 回退链记录三面同步。"""
    _write_config(tmp_path, yaml_payload=_sample_llm_payload())
    config = load_config_yaml(config_dir=tmp_path)

    assert config is loader.runtime_llm_config
    assert len(config.models) == 2
    assert config.role_bindings == {"duty": "main"}
    assert config.multimodal_fallback.local is not None
    assert config.multimodal_fallback.local.name == "lv"

    resolver = get_model_resolver()
    assert resolver.resolve("chat").name == "main"
    assert resolver.resolve("duty").name == "main"  # 显式绑定
    assert resolver.resolve("look_at").name == "vision"

    # 非多模态 chat 条目 → 回退链可用（loader → fallback loader 联动）
    chain = resolve_multimodal_chain(resolver.resolve("chat"))
    assert [entry.name for entry in chain] == ["lv", "rv"]


async def test_load_config_yaml_missing_file_keeps_defaults(tmp_path: Path) -> None:
    """文件缺失为合法状态：返回当前运行时值（初始空注册表）。"""
    reset_config_runtime_state()
    config = load_config_yaml(config_dir=tmp_path)
    assert config.models == []
    assert config.role_bindings == {}


def _set_default_endpoint_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """注入配置齐全的默认端点 env（conftest 留空的三个能力键覆盖为测试值）。"""
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_MAX_CONTEXT_LENGTH", "32768")
    monkeypatch.setenv("LLM_MAX_INPUT_TOKENS", "30720")
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "2048")


async def test_the_default_endpoint_fills_only_the_unbound_roles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """注册表已有 chat 条目且默认端点配置齐全：chat 归注册表条目，其余四角色归兜底。"""
    _set_default_endpoint_env(monkeypatch)
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {"models": [_model_entry_raw("main", roles=["chat"], model="m1")]}
        },
    )
    load_config_yaml(config_dir=tmp_path)
    resolver = get_model_resolver()
    assert resolver.resolve("chat").name == "main"
    for role in ("duty", "dream", "look_at", "embed"):
        assert resolver.resolve(role).name == "llm-default-endpoint"
    assert resolver.bound_roles == ["chat", "dream", "duty", "embed", "look_at"]


async def test_an_empty_registry_with_the_default_endpoint_resolves_every_role(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """空注册表 + 默认端点配置齐全：五角色全部由兜底条目承接。"""
    _set_default_endpoint_env(monkeypatch)
    _write_config(tmp_path, yaml_payload={"llm": {"models": []}})
    load_config_yaml(config_dir=tmp_path)
    resolver = get_model_resolver()
    for role in ("chat", "duty", "dream", "look_at", "embed"):
        assert resolver.resolve(role).name == "llm-default-endpoint"


async def test_a_missing_config_file_with_the_default_endpoint_rebuilds_the_resolver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """无 config.yaml + 默认端点配置齐全：解析器仍被重建并持有兜底条目。"""
    _set_default_endpoint_env(monkeypatch)
    reset_config_runtime_state()
    config = load_config_yaml(config_dir=tmp_path)
    assert config.models == []
    resolver = get_model_resolver()
    for role in ("chat", "duty", "dream", "look_at", "embed"):
        assert resolver.resolve(role).name == "llm-default-endpoint"


async def test_a_missing_config_file_without_the_default_endpoint_leaves_the_resolver_untouched(
    tmp_path: Path,
) -> None:
    """无 config.yaml 且默认端点未配置：解析器保持原样（对象与角色面均不动）。"""
    reset_config_runtime_state()
    resolver_before = get_model_resolver()
    assert resolver_before.resolve_optional("chat") is None

    config = load_config_yaml(config_dir=tmp_path)
    assert config.models == []
    assert get_model_resolver() is resolver_before
    assert resolver_before.resolve_optional("chat") is None
    assert resolver_before.resolve_optional("embed") is None


async def test_reset_clears_the_default_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """复位清空兜底条目：配置齐全的端点加载后 reset，五角色无一可解析。"""
    _set_default_endpoint_env(monkeypatch)
    load_config_yaml(config_dir=tmp_path)
    resolver = get_model_resolver()
    assert resolver.resolve("chat").name == "llm-default-endpoint"

    reset_config_runtime_state()
    for role in ("chat", "duty", "dream", "look_at", "embed"):
        assert resolver.resolve_optional(role) is None


async def test_a_registry_entry_named_like_the_fallback_keeps_its_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """注册表条目占用兜底条目名：兜底不追加，按名查到的是注册表条目。"""
    _set_default_endpoint_env(monkeypatch)
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    _model_entry_raw("llm-default-endpoint", roles=["chat"], model="m1")
                ]
            }
        },
    )
    load_config_yaml(config_dir=tmp_path)
    resolver = get_model_resolver()
    assert [entry.name for entry in resolver.models] == ["llm-default-endpoint"]
    entry = resolver.get("llm-default-endpoint")
    assert entry is not None
    assert entry.model == "m1"


async def test_a_missing_config_file_wires_the_intimate_channel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """无 config.yaml + 默认端点配置齐全：传入的亲密通道配置随兜底条目一并写入。"""
    _set_default_endpoint_env(monkeypatch)
    reset_config_runtime_state()
    load_config_yaml(
        config_dir=tmp_path,
        intimate_config=IntimateChannelConfig(
            enabled=True, base_url="http://i/v1", api_key=SecretStr("k"), model="im"
        ),
    )
    resolver = get_model_resolver()
    assert resolver.resolve("chat").name == "llm-default-endpoint"
    assert resolver.intimate_config is not None
    assert resolver.resolve_route_target(INTIMATE_TARGET_ROLE) is not None


async def test_load_config_yaml_malformed_yaml_raises(tmp_path: Path) -> None:
    """YAML 语法错误 → CONFIG_INVALID fail loud。"""
    _write_config(tmp_path, yaml_text="llm: [unclosed")
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID


async def test_load_config_yaml_non_mapping_top_level_raises(tmp_path: Path) -> None:
    """顶层非 mapping → CONFIG_INVALID。"""
    _write_config(tmp_path, yaml_text="- just\n- a\n- list\n")
    with pytest.raises(BusinessException):
        load_config_yaml(config_dir=tmp_path)


async def test_load_config_yaml_llm_section_not_mapping_raises(tmp_path: Path) -> None:
    """llm 段非 mapping → CONFIG_INVALID。"""
    _write_config(tmp_path, yaml_text="llm: [1, 2]\n")
    with pytest.raises(BusinessException):
        load_config_yaml(config_dir=tmp_path)


async def test_load_config_yaml_models_not_list_raises(tmp_path: Path) -> None:
    """llm.models 非 list → CONFIG_INVALID。"""
    _write_config(tmp_path, yaml_payload={"llm": {"models": {"name": "x"}}})
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID


async def test_load_config_yaml_invalid_entry_raises(tmp_path: Path) -> None:
    """模型条目非法（空 name）→ CONFIG_INVALID（pydantic 校验包装）。"""
    _write_config(
        tmp_path,
        yaml_payload={"llm": {"models": [{"name": "", "base_url": "http://h/v1", "model": "m", "max_context_length": 131072, "max_input_tokens": 122880, "max_output_tokens": 8192}]}},
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID


async def test_load_all_config_refuses_a_credentials_base_url(tmp_path: Path) -> None:
    """config.yaml 条目携带凭据 base_url → CONFIG_INVALID，点名条目且不回显。"""
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    {
                        "name": "cred-entry",
                        "base_url": "https://alice:s3cret@example.com/v1",
                        "model": "m",
                        "max_context_length": 131072,
                        "max_input_tokens": 122880,
                        "max_output_tokens": 8192,
                    }
                ]
            }
        },
    )
    with pytest.raises(BusinessException) as exc_info:
        load_all_config(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.__cause__ is None
    entries = exc.details["entries"]
    assert isinstance(entries, list)
    assert entries[0]["index"] == 0
    assert entries[0]["name"] == "cred-entry"
    reason = entries[0]["reason"]
    assert isinstance(reason, str)
    assert "base_url" in reason
    assert "userinfo" in reason
    rendered = exc.message + str(exc.details)
    for token in ("alice", "s3cret"):
        assert token not in rendered


async def test_load_config_yaml_invalid_role_binding_raises(tmp_path: Path) -> None:
    """role_bindings 含未知角色 → ValidationError 包装为 CONFIG_INVALID。"""
    _write_config(
        tmp_path,
        yaml_payload={"llm": {"models": [], "role_bindings": {"wizard": "x"}}},
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID


async def test_load_config_yaml_warns_dangling_route_role_binding(tmp_path: Path) -> None:
    """策略角色的显式绑定指向不存在条目：重建时一条 warning（角色 + 条目名）。"""
    from loguru import logger

    captured: list[str] = []
    handler_id = logger.add(lambda message: captured.append(str(message)), level="WARNING")
    try:
        _write_config(
            tmp_path,
            yaml_payload={
                "llm": {
                    "models": [
                        _model_entry_raw("main", roles=["chat"], model="m1"),
                    ],
                    "role_bindings": {"chat_night": "missing-night"},
                    "route_policies": [
                        {
                            "name": "night-chat",
                            "source_role": "chat",
                            "target_role": "chat_night",
                            "condition": {"time_window": {"start_hour": 22, "end_hour": 6}},
                        }
                    ],
                }
            },
        )
        config = load_config_yaml(config_dir=tmp_path)
    finally:
        logger.remove(handler_id)
    assert config.role_bindings == {"chat_night": "missing-night"}
    matching = [
        message
        for message in captured
        if "chat_night" in message and "missing-night" in message
    ]
    assert len(matching) == 1


async def test_load_config_yaml_unknown_top_keys_warned_not_fatal(tmp_path: Path) -> None:
    """未识别顶层键：告警但不 fatal（前向兼容）。"""
    from loguru import logger

    captured: list[str] = []
    handler_id = logger.add(lambda message: captured.append(str(message)), level="WARNING")
    try:
        _write_config(
            tmp_path,
            yaml_payload={"future_section": {"x": 1}, **_sample_llm_payload()},
        )
        config = load_config_yaml(config_dir=tmp_path)
    finally:
        logger.remove(handler_id)
    assert len(config.models) == 2
    assert any("future_section" in message for message in captured)
    assert any("未识别的顶层键（已忽略，仅解析 llm / search 段）" in message for message in captured)


async def test_load_config_yaml_with_search_section_does_not_warn(tmp_path: Path) -> None:
    """合法 search 段：不产生未知顶层键告警（该段由搜索域加载器消费）。"""
    from loguru import logger

    captured: list[str] = []
    handler_id = logger.add(lambda message: captured.append(str(message)), level="WARNING")
    try:
        _write_config(
            tmp_path,
            yaml_payload={
                "search": {
                    "providers": [
                        {
                            "name": "bocha-main",
                            "kind": "bocha",
                            "api_key_env": "SEARCH_BOCHA_API_KEY",
                        }
                    ],
                },
                **_sample_llm_payload(),
            },
        )
        config = load_config_yaml(config_dir=tmp_path)
    finally:
        logger.remove(handler_id)
    assert len(config.models) == 2
    assert not any("未识别的顶层键" in message for message in captured)


async def test_load_config_yaml_writes_route_state_and_clears_on_disable(
    tmp_path: Path,
) -> None:
    """loader 写入策略 + 内置通道；关闭后热重建清空（无陈旧策略 / 条目）。"""
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    _model_entry_raw("main", roles=["chat"], model="m1"),
                    _model_entry_raw("night", base_url="http://n/v1", model="n1"),
                ],
                "role_bindings": {"chat_night": "night"},
                "route_policies": [
                    {
                        "name": "night-chat",
                        "source_role": "chat",
                        "target_role": "chat_night",
                        "condition": {},
                    }
                ],
            }
        },
    )
    intimate = IntimateChannelConfig(
        enabled=True,
        base_url="http://i/v1",
        api_key=SecretStr("k"),
        model="im",
    )
    load_config_yaml(config_dir=tmp_path, intimate_config=intimate)

    resolver = get_model_resolver()
    names = [policy.name for policy in resolver.route_policies]
    assert names == ["night-chat", INTIMATE_BUILTIN_POLICY_NAME]
    assert resolver.resolve_route_target(INTIMATE_TARGET_ROLE) is not None
    assert INTIMATE_TARGET_ROLE in resolver.builtin_route_entries

    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    _model_entry_raw("main", roles=["chat"], model="m1"),
                ]
            }
        },
    )
    load_config_yaml(
        config_dir=tmp_path,
        intimate_config=IntimateChannelConfig(
            enabled=False, base_url="", api_key=SecretStr(""), model=""
        ),
    )

    assert resolver.route_policies == ()
    assert resolver.builtin_route_entries == {}
    assert resolver.resolve_route_target(INTIMATE_TARGET_ROLE) is None


async def test_load_config_yaml_empty_file_treated_as_empty(tmp_path: Path) -> None:
    """空文件按空配置处理（不抛异常）。"""
    _write_config(tmp_path, yaml_text="")
    config = load_config_yaml(config_dir=tmp_path)
    assert config.models == []


async def test_load_extensions_config_parses_tools(tmp_path: Path) -> None:
    """extensions 加载：tools 结构化（JsonSchema 字段 + alias 兼容）。"""
    _write_config(tmp_path)
    config = load_extensions_config(config_dir=tmp_path)
    assert len(config.tools) == 1
    tool = config.tools[0]
    assert tool.name == "t1"
    assert tool.parameters.type == "object"
    assert tool.parameters.required == ["a"]
    assert tool.parameters.additional_properties is False
    assert config is loader.extensions_config


async def test_load_extensions_config_missing_file_keeps_defaults(tmp_path: Path) -> None:
    """文件缺失：返回当前运行时值。"""
    reset_config_runtime_state()
    config = load_extensions_config(config_dir=tmp_path)
    assert config.tools == []


async def test_load_extensions_config_malformed_json_raises(tmp_path: Path) -> None:
    """JSON 语法错误 → CONFIG_INVALID。"""
    (tmp_path / "extensions_config.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(BusinessException) as exc_info:
        load_extensions_config(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID


async def test_load_extensions_config_non_mapping_raises(tmp_path: Path) -> None:
    """顶层非 mapping → CONFIG_INVALID。"""
    (tmp_path / "extensions_config.json").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(BusinessException):
        load_extensions_config(config_dir=tmp_path)


@pytest.mark.parametrize(
    ("header_value", "expected_refusal"),
    [
        pytest.param(
            "Bearer sk-live-SECRET1234567890 {env:}",
            _MALFORMED_PLACEHOLDER_REFUSAL,
            id="extensions-malformed-with-inline-secret",
        ),
        pytest.param(
            "sk-live-SECRET1234567890{ENV:KEY}",
            _MALFORMED_PLACEHOLDER_REFUSAL,
            id="extensions-uppercase-variant-with-inline-secret",
        ),
        pytest.param(
            "{env:1BAD}sk-live-SECRET1234567890",
            _MALFORMED_PLACEHOLDER_REFUSAL,
            id="extensions-bad-variable-name-with-inline-secret",
        ),
        pytest.param(
            "Bearer {env:}",
            _MALFORMED_PLACEHOLDER_REFUSAL,
            id="extensions-malformed-without-secret",
        ),
        pytest.param(
            "Bearer sk-live-SECRET1234567890",
            _INLINE_SECRET_REFUSAL,
            id="extensions-inline-secret-only",
        ),
    ],
)
async def test_load_extensions_config_refusal_names_the_place_and_the_rule_not_the_value(
    tmp_path: Path, header_value: str, expected_refusal: str
) -> None:
    """加载期拒绝定位到 headers 路径并陈述规则，密钥不入消息与原因。"""
    _write_config(
        tmp_path,
        include_yaml=False,
        extensions_payload=_extensions_payload_with_header(header_value),
    )
    with pytest.raises(BusinessException) as exc_info:
        load_extensions_config(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    source = exc.details["source"]
    assert isinstance(source, str)
    assert source == str(tmp_path / "extensions_config.json")
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason == "tools.0.http.headers: Value error, " + expected_refusal
    assert "sk-live-SECRET1234567890" not in exc.message
    assert "SECRET1234567890" not in exc.message
    assert "sk-live-SECRET1234567890" not in reason
    assert "SECRET1234567890" not in reason
    assert "input_value" not in exc.message
    traceback_text = "".join(traceback.format_exception(exc))
    assert "sk-live-SECRET1234567890" not in traceback_text
    assert "SECRET1234567890" not in traceback_text
    assert "input_value" not in traceback_text


async def test_load_extensions_config_non_mapping_keeps_the_plain_text(
    tmp_path: Path,
) -> None:
    """顶层非 mapping 的拒绝保持纯文本原因（非 pydantic 异常不走收敛器）。"""
    (tmp_path / "extensions_config.json").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(BusinessException) as exc_info:
        load_extensions_config(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    reason = exc_info.value.details["reason"]
    assert isinstance(reason, str)
    assert reason == "顶层结构非 mapping（实际 list）"
    assert isinstance(exc_info.value.__cause__, ValueError)
    assert str(exc_info.value.__cause__) == "顶层结构非 mapping（实际 list）"


async def test_load_extensions_config_refusal_is_bounded(tmp_path: Path) -> None:
    """四十个工具全部违规的拒绝原因有界（2000 字符）且完整并入消息。"""
    tools = []
    for index in range(40):
        tool = ExtensionsConfig.default_tools()[0]
        tool["name"] = f"t{index}"
        http = tool["http"]
        assert isinstance(http, dict)
        http["headers"] = {"Authorization": "Bearer {env:}"}
        tools.append(tool)
    _write_config(
        tmp_path,
        include_yaml=False,
        extensions_payload={"enabled": True, "tools": tools},
    )
    with pytest.raises(BusinessException) as exc_info:
        load_extensions_config(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert len(reason) == 2000
    assert exc.message.endswith(reason)


async def test_yaml_syntax_error_reported_by_place_not_by_the_line(
    tmp_path: Path,
) -> None:
    """Y2：config.yaml 引号未闭合——拒绝按位置与解析器问题上报，密钥与出错行不入消息、原因与 traceback。"""
    _write_config(tmp_path, yaml_text=_T60_SHAPE_A_TEXT)
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason == _T60_SHAPE_A_REASON
    assert exc.message.endswith(_T60_SHAPE_A_REASON)
    assert exc.message.startswith(_T60_PARSE_PREFIX)
    for leaked in (_T60_SHAPE_A_TEXT, "sk-live-SECRET1234567890", "api_key"):
        assert leaked not in exc.message
        assert leaked not in reason
    assert exc.__cause__ is None
    traceback_text = "".join(traceback.format_exception(exc))
    assert "sk-live-SECRET1234567890" not in traceback_text
    assert "api_key" not in traceback_text


async def test_parse_config_text_yaml_error_reported_by_place_not_by_the_line() -> None:
    """Y3：parse_config_text 同一包装（标量上再起 mapping 值）——按位置上报、无 cause。"""
    with pytest.raises(BusinessException) as exc_info:
        parse_config_text(_T60_SHAPE_B_TEXT, source="config.yaml")
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.details["source"] == "config.yaml"
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason == _T60_SHAPE_B_REASON
    assert exc.message.endswith(_T60_SHAPE_B_REASON)
    assert exc.message.startswith(_T60_PARSE_PREFIX)
    for leaked in (_T60_SHAPE_B_TEXT, "sk-live-SECRET1234567890", "api_key"):
        assert leaked not in exc.message
        assert leaked not in reason
    assert exc.__cause__ is None
    traceback_text = "".join(traceback.format_exception(exc))
    assert "sk-live-SECRET1234567890" not in traceback_text
    assert "api_key" not in traceback_text


@pytest.mark.parametrize(("text", "exc_class_name"), _T60_TAGGED_SHAPES)
async def test_parser_internal_exception_is_named_by_its_class_only(
    text: str, exc_class_name: str
) -> None:
    """Y8：解析器自身的 KeyError / ValueError（!!bool / !!int / !!float）——只以类名上报，密钥不入消息、原因与 traceback。"""
    expected_reason = _T60_PARSER_RAISED_PREFIX + exc_class_name
    with pytest.raises(BusinessException) as exc_info:
        parse_config_text(text, source="config.yaml")
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason == expected_reason
    assert exc.message == _T60_PARSE_PREFIX + "config.yaml）: " + expected_reason
    for leaked in (text, _T60_SECRET_LOWER, "sk-live-SECRET1234567890", "api_key"):
        assert leaked not in exc.message
        assert leaked not in reason
    assert exc.__cause__ is None
    traceback_text = "".join(traceback.format_exception(exc))
    for leaked in ("sk-live-SECRET1234567890", _T60_SECRET_LOWER, "api_key"):
        assert leaked not in traceback_text


async def test_yaml_error_naming_a_key_reports_the_rule_without_the_key() -> None:
    """Y7：未定义别名（parse_config_text）——原话不带名字，密钥不入消息、原因与 traceback，无 cause。"""
    with pytest.raises(BusinessException) as exc_info:
        parse_config_text(_T60_ALIAS_TEXT, source="config.yaml")
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.details["source"] == "config.yaml"
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason == _T60_ALIAS_REASON
    assert exc.message.startswith(_T60_PARSE_PREFIX)
    assert exc.message.endswith(_T60_ALIAS_REASON)
    for leaked in (_T60_ALIAS_TEXT, "sk-live-SECRET1234567890", "api_key"):
        assert leaked not in exc.message
        assert leaked not in reason
    assert exc.__cause__ is None
    traceback_text = "".join(traceback.format_exception(exc))
    assert "sk-live-SECRET1234567890" not in traceback_text
    assert "api_key" not in traceback_text


async def test_load_all_config_notifies_reload_callbacks(tmp_path: Path) -> None:
    """load_all_config 完成后通知全部重载回调（热重载地基）。"""
    calls: list[str] = []
    register_reload_callback(lambda: calls.append("cb1"))

    def _boom() -> None:
        raise RuntimeError("cb2 failed")

    register_reload_callback(_boom)
    register_reload_callback(lambda: calls.append("cb3"))

    _write_config(tmp_path, yaml_payload=_sample_llm_payload())
    llm, extensions = load_all_config(config_dir=tmp_path)

    assert len(llm.models) == 2
    assert len(extensions.tools) == 1
    # 单回调失败不阻断后续回调（best-effort）
    assert calls == ["cb1", "cb3"]


async def test_load_all_config_default_paths_missing_files_ok() -> None:
    """默认路径（CWD scratch）无文件 → 空配置合法返回。"""
    reset_config_runtime_state()
    llm, extensions = load_all_config()
    assert llm.models == []
    assert extensions.tools == []


async def test_reset_config_runtime_state_full_reset(tmp_path: Path) -> None:
    """复位：llm 段 / 工具清单 / 解析器 / 路由状态 / 回退链 / 回调全清。"""
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    _model_entry_raw("main", roles=["chat"], model="m1"),
                    _model_entry_raw("night", base_url="http://n/v1", model="n1"),
                ],
                "role_bindings": {"chat_night": "night"},
                "route_policies": [
                    {
                        "name": "night-chat",
                        "source_role": "chat",
                        "target_role": "chat_night",
                        "condition": {},
                    }
                ],
            }
        },
    )
    load_config_yaml(
        config_dir=tmp_path,
        intimate_config=IntimateChannelConfig(
            enabled=True,
            base_url="http://i/v1",
            api_key=SecretStr("k"),
            model="im",
        ),
    )
    resolver = get_model_resolver()
    assert resolver.route_policies
    assert resolver.builtin_route_entries != {}
    assert resolver.intimate_config is not None

    reset_config_runtime_state()
    assert loader.runtime_llm_config.models == []
    assert loader.extensions_config.tools == []
    assert resolver.bound_roles == []
    assert resolver.route_policies == ()
    assert resolver.builtin_route_entries == {}
    assert resolver.intimate_config is None


async def test_setup_logging_from_settings_wires_core(tmp_path: Path) -> None:
    """Settings.log → core setup_logging 接线（字段映射 + 日志文件落盘）。"""
    from loguru import logger

    log = LogConfig(
        level="INFO",
        file=str(tmp_path / "logs" / "wired.log"),
        json_file=str(tmp_path / "logs" / "wired.json.log"),
        colorize_console=False,
    )
    settings = build_isolated_settings(
        database=DatabaseConfig(type="sqlite", name=":memory:"), log=log
    )
    setup_logging_from_settings(settings)
    logger.info("接线验证日志行")
    assert (tmp_path / "logs" / "wired.log").exists()
    assert (tmp_path / "logs" / "wired.json.log").exists()


async def test_loader_names_every_entry_missing_limits(tmp_path: Path) -> None:
    """L1：两个缺不同字段的条目 + 一个完整条目 → CONFIG_INVALID 收全清单。"""
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    {"name": "bad-a", "base_url": "http://a/v1", "model": "ma"},
                    {
                        "name": "bad-b",
                        "base_url": "http://b/v1",
                        "model": "mb",
                        "max_context_length": 8192,
                    },
                    _model_entry_raw("good"),
                ]
            }
        },
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    entries = exc_info.value.details["entries"]
    assert isinstance(entries, list)
    assert [entry["name"] for entry in entries] == ["bad-a", "bad-b"]
    assert [entry["index"] for entry in entries] == [0, 1]
    # reason 为逐位置清单（bad-a 缺全部三个字段，三个字段名全点名；
    # bad-b 缺两个字段）——有界截断不影响前序字段命名。
    assert "max_context_length" in entries[0]["reason"]
    assert "max_input_tokens" in entries[1]["reason"]
    assert len(entries[1]["reason"]) <= 200
    assert any(entry["name"] == "good" for entry in entries) is False


async def test_loader_names_an_inconsistent_entry(tmp_path: Path) -> None:
    """I + O > C 的条目 → CONFIG_INVALID，清单点名该条目并给出有界的原因字段。

    该构造下另两条一致性规则必然成立（最大输出非 0、无条目级缺省
    max_tokens），故条目被拒只能来自和式规则——不钉原因文案。
    """
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    {
                        "name": "inconsistent",
                        "base_url": "http://h/v1",
                        "model": "m",
                        "max_context_length": 9,
                        "max_input_tokens": 5,
                        "max_output_tokens": 5,
                    }
                ]
            }
        },
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    entries = exc_info.value.details["entries"]
    assert isinstance(entries, list)
    assert entries[0]["name"] == "inconsistent"
    assert entries[0]["index"] == 0
    reason = entries[0]["reason"]
    assert isinstance(reason, str)
    assert 0 < len(reason) <= 200


async def test_loader_round_trips_limits_into_the_runtime_config(tmp_path: Path) -> None:
    """L3：合法文件加载后条目携带三个能力字段（含数字字符串收敛）。"""
    payload = _sample_llm_payload()
    entry = payload["llm"]["models"][0]
    assert isinstance(entry, dict)
    entry["max_context_length"] = "131072"
    entry["max_input_tokens"] = "122880"
    entry["max_output_tokens"] = "8192"
    _write_config(tmp_path, yaml_payload=payload)
    config = load_config_yaml(config_dir=tmp_path)
    main_entry = config.models[0]
    assert main_entry.max_context_length == 131072
    assert main_entry.max_input_tokens == 122880
    assert main_entry.max_output_tokens == 8192
    vision_entry = config.models[1]
    assert (vision_entry.max_context_length, vision_entry.max_input_tokens, vision_entry.max_output_tokens) == (
        8192,
        7168,
        1024,
    )


async def test_loader_reports_a_bad_fallback_entry_by_section(tmp_path: Path) -> None:
    """L4：回退链 local 缺能力字段 → CONFIG_INVALID，details 命名段与来源。

    ``details["multimodal_fallback"]`` 的 reason 为逐位置清单（含 ``local.``
    定位与字段名），``details["source"]`` 携带配置文件路径。
    """
    payload = _sample_llm_payload()
    fallback = payload["llm"]["multimodal_fallback"]
    assert isinstance(fallback, dict)
    fallback["local"] = {"name": "lv", "base_url": "http://lv/v1", "model": "lmv"}
    _write_config(tmp_path, yaml_payload=payload)
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    details = exc_info.value.details
    assert details["source"] == str(tmp_path / "config.yaml")
    fallback_detail = details["multimodal_fallback"]
    assert isinstance(fallback_detail, dict)
    reason = fallback_detail["reason"]
    assert isinstance(reason, str)
    assert "local" in reason
    assert "max_context_length" in reason
    assert len(reason) <= 300


async def test_loader_reports_models_and_fallback_together(tmp_path: Path) -> None:
    """models 条目与回退链条目同时违规 → 一个 CONFIG_INVALID 同时点名两面。"""
    payload = _sample_llm_payload()
    entry = payload["llm"]["models"][0]
    assert isinstance(entry, dict)
    del entry["max_output_tokens"]
    fallback = payload["llm"]["multimodal_fallback"]
    assert isinstance(fallback, dict)
    fallback["remote"] = {"name": "rv", "base_url": "http://rv/v1", "model": "rmv"}
    _write_config(tmp_path, yaml_payload=payload)
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    details = exc_info.value.details
    entries = details["entries"]
    assert isinstance(entries, list)
    assert [entry_dict["name"] for entry_dict in entries] == ["main"]
    fallback_detail = details["multimodal_fallback"]
    assert isinstance(fallback_detail, dict)
    assert isinstance(fallback_detail["reason"], str)
    assert details["source"] == str(tmp_path / "config.yaml")


async def test_loader_reason_names_every_failing_location(tmp_path: Path) -> None:
    """缺两个字段的条目：reason 逐位置点名全部缺失字段且不含 pydantic URL。"""
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    {"name": "bad", "base_url": "http://h/v1", "model": "m"},
                ]
            }
        },
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    entries = exc_info.value.details["entries"]
    assert isinstance(entries, list)
    reason = entries[0]["reason"]
    assert isinstance(reason, str)
    assert "max_context_length" in reason
    assert "max_input_tokens" in reason
    assert "max_output_tokens" in reason
    assert "http" not in reason


async def test_loader_reason_covers_a_non_limit_failure(tmp_path: Path) -> None:
    """能力字段齐全但 name 为空的条目：仍进违规清单，reason 点名 name。"""
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    {
                        "name": "",
                        "base_url": "http://h/v1",
                        "model": "m",
                        "max_context_length": 131072,
                        "max_input_tokens": 122880,
                        "max_output_tokens": 8192,
                    }
                ]
            }
        },
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    entries = exc_info.value.details["entries"]
    assert isinstance(entries, list)
    assert [entry_dict["name"] for entry_dict in entries] == [""]
    reason = entries[0]["reason"]
    assert isinstance(reason, str)
    assert "name" in reason


async def test_loader_reports_the_index_of_a_non_mapping_member(tmp_path: Path) -> None:
    """llm.models 混入非 mapping 成员（字符串）：CONFIG_INVALID 定位到成员下标。"""
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    _model_entry_raw("good"),
                    "a-string-entry",
                ]
            }
        },
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    details = exc_info.value.details
    assert details["index"] == 1
    reason = details["reason"]
    assert isinstance(reason, str)
    assert reason


async def test_loader_loads_when_limit_env_values_are_blank(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """三个能力字段 env 键留空（部署模板缺省形态）→ 启动路径不再崩溃。"""
    monkeypatch.setenv("LLM_INTIMATE_MAX_CONTEXT_LENGTH", "")
    monkeypatch.setenv("LLM_INTIMATE_MAX_INPUT_TOKENS", "")
    monkeypatch.setenv("LLM_INTIMATE_MAX_OUTPUT_TOKENS", "")
    _write_config(tmp_path, yaml_payload=_sample_llm_payload())
    config = load_config_yaml(config_dir=tmp_path)
    assert config.models[0].name == "main"


async def test_both_sections_refuse_a_null_base_url(tmp_path: Path) -> None:
    """base_url 为 null：models 条目与回退链级同被拒绝（两级同口径）。"""
    _write_config(
        tmp_path,
        yaml_payload={"llm": {"models": [_model_entry_raw("probe", base_url=None)]}},
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    entries = exc_info.value.details["entries"]
    assert isinstance(entries, list)
    assert entries == [{"name": "probe", "index": 0, "reason": entries[0]["reason"]}]
    reason = entries[0]["reason"]
    assert isinstance(reason, str)
    assert "base_url" in reason

    payload = _sample_llm_payload()
    fallback = payload["llm"]["multimodal_fallback"]
    assert isinstance(fallback, dict)
    fallback["local"] = {"name": "lv", "base_url": None, "model": "lmv"}
    _write_config(tmp_path, yaml_payload=payload)
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    fallback_detail = exc_info.value.details["multimodal_fallback"]
    assert isinstance(fallback_detail, dict)
    fallback_reason = fallback_detail["reason"]
    assert isinstance(fallback_reason, str)
    assert "base_url" in fallback_reason


async def test_the_loader_refuses_a_null_api_key_env_on_a_models_entry(tmp_path: Path) -> None:
    """api_key_env 为 null 的 models 条目：CONFIG_INVALID 且原因点名该字段。"""
    _write_config(
        tmp_path,
        yaml_payload={"llm": {"models": [_model_entry_raw("probe", api_key_env=None)]}},
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    entries = exc_info.value.details["entries"]
    assert isinstance(entries, list)
    reason = entries[0]["reason"]
    assert isinstance(reason, str)
    assert "api_key_env" in reason


async def test_a_padded_binding_target_binds_like_the_entry_name(tmp_path: Path) -> None:
    """绑定目标去首尾空白后与条目名同形比较：填充目标正常绑定并被解析器命中。"""
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [_model_entry_raw("a"), _model_entry_raw("b")],
                "role_bindings": {"chat": " b "},
            }
        },
    )
    config = load_config_yaml(config_dir=tmp_path)
    assert config.role_bindings == {"chat": "b"}
    assert get_model_resolver().resolve("chat").name == "b"


async def test_a_padded_binding_to_a_zero_output_entry_is_refused(tmp_path: Path) -> None:
    """填充绑定指向零输出条目：加载器拒绝，原因携带同形后的绑定对。"""
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [
                    {
                        "name": "dup",
                        "base_url": "http://h/v1",
                        "model": "m",
                        "max_context_length": 8192,
                        "max_input_tokens": 8192,
                        "max_output_tokens": 0,
                        "roles": ["embed"],
                    }
                ],
                "role_bindings": {"chat": " dup "},
            }
        },
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    reason = exc_info.value.details["reason"]
    assert isinstance(reason, str)
    assert "[('chat', 'dup')]" in reason


@pytest.mark.parametrize(
    "bad_target",
    [
        pytest.param(None, id="null"),
        pytest.param(5, id="number"),
        pytest.param(["main"], id="list"),
    ],
)
async def test_the_loader_refuses_a_non_string_binding_target(
    tmp_path: Path, bad_target: object
) -> None:
    """非字符串的绑定目标不被字符串化：CONFIG_INVALID，原因定位到 role_bindings。"""
    _write_config(
        tmp_path,
        yaml_payload={
            "llm": {
                "models": [_model_entry_raw("probe")],
                "role_bindings": {"chat": bad_target},
            }
        },
    )
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    reason = exc_info.value.details["reason"]
    assert isinstance(reason, str)
    assert "role_bindings.chat" in reason


async def test_llm_section_container_failure_names_the_place_and_the_rule() -> None:
    """llm 段容器级失败：原因定位到绑定路径与规则，不重复输入值。"""
    with pytest.raises(BusinessException) as exc_info:
        parse_llm_config_section(
            {
                "llm": {
                    "models": [_model_entry_raw("probe")],
                    "role_bindings": {"chat": 5},
                }
            },
            source="config.yaml",
        )
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    reason = exc_info.value.details["reason"]
    assert isinstance(reason, str)
    assert reason == "role_bindings.chat: Input should be a valid string"
    assert "input_value" not in "".join(traceback.format_exception(exc_info.value))


async def test_a_chat_entry_at_the_compose_floor_is_config_invalid(tmp_path: Path) -> None:
    """R4 经加载器：chat 条目输入帽恰在组装地板 → CONFIG_INVALID，原因点名该条目。"""
    from packages.harness.llm.limits import chat_compose_floor

    payload = _sample_llm_payload()
    llm_section = payload["llm"]
    assert isinstance(llm_section, dict)
    models = llm_section["models"]
    assert isinstance(models, list)
    assert isinstance(models[0], dict)
    assert models[0]["name"] == "main"
    models[0]["max_input_tokens"] = chat_compose_floor()
    _write_config(tmp_path, yaml_payload=payload)
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    assert exc_info.value.code == ErrorCode.CONFIG_INVALID
    reason = exc_info.value.details["reason"]
    assert isinstance(reason, str)
    assert "main" in reason
    assert str(chat_compose_floor()) in reason


#: 两个坏条目夹在两个好条目之间的 config.yaml（坏条目在下标 1 与 3）。
_SCENARIO_C_YAML = """llm:
  models:
    - name: good
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: ""
      model: m
      max_context_length: 8192
      max_input_tokens: 7168
      max_output_tokens: 1024
    - name: missing-output
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: ""
      model: m
      max_context_length: 8192
      max_input_tokens: 7168
    - name: good-two
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: ""
      model: m
      max_context_length: 8192
      max_input_tokens: 7168
      max_output_tokens: 1024
    - name: conflict
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: ""
      model: m
      max_context_length: 8192
      max_input_tokens: 8000
      max_output_tokens: 1024
"""

#: 合并拒绝的规则句（loader 与消息合成器同源——断言只引用字面常量）。
_SCENARIO_C_RULE = (
    "llm.models 中 2 个条目未通过模型校验（常见原因：能力字段缺失或不一致）"
)


async def test_invalid_entries_are_named_in_the_refusal_message(tmp_path: Path) -> None:
    """两个坏条目夹在好条目中：拒绝消息点名两个下标与名字并各带原因，details 携带规则句。"""
    _write_config(tmp_path, yaml_text=_SCENARIO_C_YAML)
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.message == (
        "llm.models 中 2 个条目未通过模型校验（常见原因：能力字段缺失或不一致）"
        "（entries: #1 missing-output: max_output_tokens: Field required; "
        "#3 conflict: 条目: Value error, max_input_tokens + max_output_tokens"
        " 不得超过 max_context_length）"
    )
    assert exc.details["reason"] == _SCENARIO_C_RULE
    entries = exc.details["entries"]
    assert isinstance(entries, list)
    assert [entry["name"] for entry in entries] == ["missing-output", "conflict"]
    assert [entry["index"] for entry in entries] == [1, 3]


async def test_the_refusal_message_lists_at_most_ten_entries(tmp_path: Path) -> None:
    """十二个坏条目：消息只点名前十个、以计数句收尾，details 仍收全十二个。"""
    models = [
        {
            "name": f"bad-{index}",
            "base_url": "http://h/v1",
            "model": "m",
            "max_context_length": 8192,
            "max_input_tokens": 7168,
        }
        for index in range(12)
    ]
    _write_config(tmp_path, yaml_payload={"llm": {"models": models}})
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.message.count("#") == 10
    assert "#0 bad-0: max_output_tokens: Field required" in exc.message
    assert "#9 bad-9: max_output_tokens: Field required" in exc.message
    assert "#10" not in exc.message
    assert exc.message.count("另有 2 个条目未列出") == 1
    assert exc.details["reason"] == (
        "llm.models 中 12 个条目未通过模型校验（常见原因：能力字段缺失或不一致）"
    )
    entries = exc.details["entries"]
    assert isinstance(entries, list)
    assert len(entries) == 12


@pytest.mark.parametrize(
    ("llm_section", "rule"),
    [
        pytest.param({"models": {"name": "x"}}, "llm.models 必须是列表", id="models-not-list"),
        pytest.param(
            {"models": [], "role_bindings": ["chat"]},
            "llm.role_bindings 必须是 mapping",
            id="bindings-not-mapping",
        ),
        pytest.param(
            {"models": [], "multimodal_fallback": ["lv"]},
            "llm.multimodal_fallback 必须是 mapping",
            id="fallback-not-mapping",
        ),
        pytest.param(
            {
                "models": [_model_entry_raw("probe")],
                "multimodal_fallback": {},
                "route_policies": {"name": "p"},
            },
            "llm.route_policies 必须是列表",
            id="policies-not-list",
        ),
    ],
)
async def test_structural_refusals_state_their_rule_in_the_message(
    llm_section: dict[str, object], rule: str
) -> None:
    """四处容器形态拒绝：消息即规则句本身，details 保持仅 reason 一键。"""
    with pytest.raises(BusinessException) as exc_info:
        parse_llm_config_section({"llm": llm_section}, source="config.yaml")
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.message == rule
    assert exc.details == {"reason": rule}


async def test_a_non_mapping_member_is_located_in_the_message(tmp_path: Path) -> None:
    """非 mapping 成员：消息点名成员下标与类型名，details 保持规则句、类型名与下标。"""
    _write_config(tmp_path, yaml_text="llm:\n  models:\n    - 42\n")
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.details["got"] == "int"
    assert exc.details["index"] == 0
    assert set(exc.details) == {"reason", "got", "index"}
    assert exc.message == f"{exc.details['reason']}（index=0; got=int）"


async def test_the_fallback_refusal_names_its_reason(tmp_path: Path) -> None:
    """仅回退链条目违规：消息点名 multimodal_fallback 段及其原因，details 携带规则句。"""
    payload = _sample_llm_payload()
    fallback = payload["llm"]["multimodal_fallback"]
    assert isinstance(fallback, dict)
    fallback["local"] = {"name": "lv", "base_url": "http://lv/v1", "model": "lmv"}
    _write_config(tmp_path, yaml_payload=payload)
    with pytest.raises(BusinessException) as exc_info:
        load_config_yaml(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    details = exc.details
    fallback_detail = details["multimodal_fallback"]
    assert isinstance(fallback_detail, dict)
    reason = fallback_detail["reason"]
    assert isinstance(reason, str)
    assert f"multimodal_fallback: {reason}" in exc.message
    rule = details["reason"]
    assert isinstance(rule, str)
    assert rule == "llm.multimodal_fallback 条目未通过模型校验（常见原因：能力字段缺失或不一致）"
    assert exc.message.startswith(rule)
