"""harness/config wizard 六件套测试——解析 / 生成 / 注入式应答主流程 / CLI。

测试驱动方式：注入式应答（``answers`` 参数 + ``input_fn`` / ``secret_fn``
注入点 / ``--non-interactive``），永不真实交互；路径重定向经
``monkeypatch.setattr(wizard_paths, ...)``（两消费模块均经模块对象
限定访问路径属性，一次替换全局生效）。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from packages.harness.config import wizard_paths
from packages.harness.config.env_names import required_env_name_defaults
from packages.harness.config.wizard import (
    _BOOL_PROMPT_MAX_ATTEMPTS,
    _prompt_field,
    main,
    run_wizard,
)
from packages.harness.config.wizard_dtos import ConfigFilePlan
from packages.harness.config.wizard_fields import (
    EnvField,
    _is_bool_value,
    _is_numeric_value,
    _is_sensitive_key,
    parse_bool_answer,
    stringify_env_value,
)
from packages.harness.config.wizard_generators import (
    _STEP_DEFINITIONS,
    apply_config_files,
    build_setup_schema,
    generate_env_content,
    mask_sensitive,
    plan_config_files,
    write_config_files,
)
from packages.harness.config.wizard_parsers import (
    parse_env_template,
    parse_json_template,
    parse_yaml_template,
)
from packages.harness.config.wizard_ui import (
    _FIELD_LABELS,
    _Color,
    _print_error,
    _print_header,
    _print_info,
    _print_step,
    _print_success,
)
from packages.harness.llm.model_catalog import (
    CatalogOutcome,
    CatalogProbe,
    CatalogTarget,
)

# ---------------------------------------------------------------------------
# 模板文件前置断言（gen-examples 产物必须存在——wizard 依赖三件套）
# ---------------------------------------------------------------------------


async def test_example_templates_exist() -> None:
    """三件套 .example 模板存在（gen-examples 产物契约）。"""
    assert wizard_paths.ENV_EXAMPLE.is_file()
    assert wizard_paths.CONFIG_EXAMPLE.is_file()
    assert wizard_paths.EXTENSIONS_EXAMPLE.is_file()


# ---------------------------------------------------------------------------
# wizard_fields 纯函数
# ---------------------------------------------------------------------------


async def test_is_sensitive_key_matches() -> None:
    """敏感关键词（password/secret/token/api_key）命中返回 True。"""
    assert _is_sensitive_key("DATABASE_PASSWORD") is True
    assert _is_sensitive_key("LLM_API_KEY") is True
    assert _is_sensitive_key("AUTH_SECRET") is True
    assert _is_sensitive_key("ACCESS_TOKEN") is True
    assert _is_sensitive_key("SERVER_HOST") is False
    assert _is_sensitive_key("ENV") is False


async def test_is_bool_value_and_numeric() -> None:
    """布尔字面量 / 纯数字判定（大小写不敏感、含负数）。"""
    assert _is_bool_value("true") is True
    assert _is_bool_value("FALSE") is True
    assert _is_bool_value("1") is False
    assert _is_numeric_value("8000") is True
    assert _is_numeric_value("-1") is True
    assert _is_numeric_value("5.0") is False
    assert _is_numeric_value("") is False
    assert _is_numeric_value("abc") is False


async def test_stringify_env_value() -> None:
    """值字符串化：bool 小写、其他 str()。"""
    assert stringify_env_value(True) == "true"
    assert stringify_env_value(False) == "false"
    assert stringify_env_value(8000) == "8000"
    assert stringify_env_value("x") == "x"


async def test_env_field_type_inference() -> None:
    """EnvField 字段类型推断：password / boolean / number / text。"""
    assert EnvField(key="DATABASE_PASSWORD", default="x").field_type == "password"
    assert EnvField(key="DATABASE_POOL_PRE_PING", default="true").field_type == "boolean"
    assert EnvField(key="SERVER_PORT", default="8000").field_type == "number"
    assert EnvField(key="SERVER_HOST", default="127.0.0.1").field_type == "text"
    assert EnvField(key="DATABASE_PASSWORD", default="x").is_sensitive is True
    assert EnvField(key="SERVER_PORT", default="8000").is_sensitive is False


async def test_env_field_label_fallback_to_key() -> None:
    """标签缺失时回退 key 本身。"""
    field = EnvField(key="NEVER_REGISTERED_KEY", default="")
    assert field.label == "NEVER_REGISTERED_KEY"


# ---------------------------------------------------------------------------
# wizard_parsers 模板解析
# ---------------------------------------------------------------------------


async def test_parse_env_template_extracts_fields_in_order(tmp_path: Path) -> None:
    """解析 .env 模板：KEY=value 行 + 注释跟踪 + 空行/分隔线重置。"""
    template = tmp_path / "tpl.env"
    template.write_text(
        "# 头部注释\n"
        "# ============\n"
        "SERVER_HOST=127.0.0.1\n"
        "\n"
        "# 端口说明\n"
        "SERVER_PORT=8000\n"
        "# DATABASE_PASSWORD=\n",
        encoding="utf-8",
    )
    fields = parse_env_template(template)
    assert [f.key for f in fields] == ["SERVER_HOST", "SERVER_PORT"]
    assert fields[0].default == "127.0.0.1"
    # 分隔线重置注释 → SERVER_HOST 无注释；端口说明紧邻 key → 命中
    assert fields[0].comment == ""
    assert fields[1].comment == "端口说明"


async def test_parse_env_template_missing_file_raises(tmp_path: Path) -> None:
    """模板不存在 → FileNotFoundError。"""
    with pytest.raises(FileNotFoundError):
        parse_env_template(tmp_path / "nope.env")


async def test_parse_yaml_template_returns_dict() -> None:
    """解析 YAML 模板为顶层 dict。"""
    data = parse_yaml_template(wizard_paths.CONFIG_EXAMPLE)
    assert isinstance(data, dict)
    assert "llm" in data


async def test_parse_yaml_template_invalid_structure_raises(tmp_path: Path) -> None:
    """YAML 顶层非 dict → ValueError。"""
    bad = tmp_path / "bad.yaml"
    bad.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(ValueError, match="expected dict"):
        parse_yaml_template(bad)


async def test_parse_json_template_returns_dict() -> None:
    """解析 JSON 模板为顶层 dict。"""
    data = parse_json_template(wizard_paths.EXTENSIONS_EXAMPLE)
    assert isinstance(data, dict)
    assert "tools" in data


async def test_parse_json_template_invalid_structure_raises(tmp_path: Path) -> None:
    """JSON 顶层非 dict → ValueError。"""
    bad = tmp_path / "bad.json"
    bad.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError, match="expected dict"):
        parse_json_template(bad)


# ---------------------------------------------------------------------------
# wizard_generators 生成与写入
# ---------------------------------------------------------------------------


async def test_generate_env_content_replaces_values_only() -> None:
    """env 内容生成：仅替换命中 key，模板结构（注释/空行）保留。"""
    template = wizard_paths.ENV_EXAMPLE
    values = {"SERVER_PORT": "9000", "DATABASE_TYPE": "sqlite"}
    content = generate_env_content(template, values)
    lines = content.splitlines()
    joined = "\n".join(lines)
    assert "SERVER_PORT=9000" in joined
    assert "DATABASE_TYPE=sqlite" in joined
    assert "SERVER_PORT=8000" not in joined
    # 未命中的 key 保留模板默认
    assert "SERVER_WORKERS=1" in joined
    # 注释保留
    assert "# 服务监听端口" in joined


async def test_generate_env_content_trailing_newline(tmp_path: Path) -> None:
    """生成内容恒以换行结尾（无尾随换行的模板补齐）。"""
    template = tmp_path / "t.env"
    template.write_text("A=1", encoding="utf-8")
    assert generate_env_content(template, {"A": "2"}).endswith("\n")


async def test_mask_sensitive_masks_only_sensitive() -> None:
    """敏感值打码（摘要展示用）；空值敏感字段不打码。"""
    masked = mask_sensitive(
        {
            "DATABASE_PASSWORD": "secret-value",
            "LLM_API_KEY": "",
            "SERVER_PORT": "8000",
        }
    )
    assert masked == {"DATABASE_PASSWORD": "***", "LLM_API_KEY": "", "SERVER_PORT": "8000"}


async def test_mask_sensitive_keeps_env_name_fields_in_clear() -> None:
    """环境变量名字段不是密钥：摘要里明文显示，不打码（真密钥仍打码）。"""
    masked = mask_sensitive(
        {"TELEGRAM_BOT_TOKEN_ENV": "TELEGRAM_BOT_TOKEN", "DATABASE_PASSWORD": "secret-value"}
    )
    assert masked == {"TELEGRAM_BOT_TOKEN_ENV": "TELEGRAM_BOT_TOKEN", "DATABASE_PASSWORD": "***"}


async def test_build_setup_schema_groups_steps() -> None:
    """schema 构建：按步骤分组 + config_files 三件套映射。"""
    schema = build_setup_schema()
    step_names = [step.name for step in schema.steps]
    assert "服务配置" in step_names
    assert "数据库配置" in step_names
    assert "LLM 端点配置" in step_names

    db_step = next(step for step in schema.steps if step.name == "数据库配置")
    keys = {field.key for field in db_step.fields}
    assert "DATABASE_TYPE" in keys
    assert "DATABASE_HOST" in keys

    assert schema.config_files["env"].template == ".env.example"
    assert schema.config_files["config"].output == "config.yaml"
    assert schema.config_files["extensions"].output == "extensions_config.json"


async def test_step_definitions_cover_all_settings_scalar_env_fields() -> None:
    """步骤定义全量覆盖：九个分节配置类的全部标量 env 字段均有步骤承接。"""
    from packages.harness.config.models import (
        AsrSettings,
        DreamScheduleSettings,
        DutySettings,
        QqChannelSettings,
        SchedulerSettings,
        SeekDBSettings,
        TelegramSettings,
        ToolsSandboxSettings,
        TtsSettings,
    )

    classes = (
        TelegramSettings,
        TtsSettings,
        AsrSettings,
        QqChannelSettings,
        SeekDBSettings,
        DutySettings,
        DreamScheduleSettings,
        SchedulerSettings,
        ToolsSandboxSettings,
    )
    all_prefixes = [prefix for _, prefixes in _STEP_DEFINITIONS for prefix in prefixes]
    for cls in classes:
        env_prefix = cls.model_config.get("env_prefix", "")
        for field_name in cls.model_fields:
            env_name = f"{env_prefix}{field_name.upper()}"
            matched = any(env_name.startswith(prefix) for prefix in all_prefixes)
            assert matched, f"{cls.__name__} 的 env 字段 {env_name} 未被任何向导步骤覆盖"


async def test_step_definitions_match_env_example_key_surface() -> None:
    """步骤定义 ↔ .env.example 键面闭环：模板每个 key 均被某步骤承接。"""
    fields = parse_env_template(wizard_paths.ENV_EXAMPLE)
    all_prefixes = [prefix for _, prefixes in _STEP_DEFINITIONS for prefix in prefixes]
    for f in fields:
        matched = any(f.key.startswith(prefix) for prefix in all_prefixes)
        assert matched, f".env.example 的 key {f.key} 未被任何向导步骤覆盖"


async def test_write_config_files_dry_run_no_write(tmp_path: Path) -> None:
    """dry_run：返回内容预览但不落盘。"""
    out_env = tmp_path / "out.env"
    result = write_config_files(
        {"SERVER_PORT": "9000"},
        dry_run=True,
        env_template=wizard_paths.ENV_EXAMPLE,
        config_template=wizard_paths.CONFIG_EXAMPLE,
        extensions_template=wizard_paths.EXTENSIONS_EXAMPLE,
        env_output=out_env,
        config_output=tmp_path / "out.yaml",
        extensions_output=tmp_path / "out.json",
    )
    assert set(result) == {".env", "config.yaml", "extensions_config.json"}
    assert "SERVER_PORT=9000" in result[".env"]
    assert not out_env.exists()


async def test_write_config_files_writes_three_files(tmp_path: Path) -> None:
    """写入三件套：.env 值替换 + yaml/json 模板复制（目标不存在——正常写入）。"""
    out_env = tmp_path / "out.env"
    out_yaml = tmp_path / "out.yaml"
    out_json = tmp_path / "out.json"
    write_config_files(
        {"DATABASE_TYPE": "sqlite"},
        env_template=wizard_paths.ENV_EXAMPLE,
        config_template=wizard_paths.CONFIG_EXAMPLE,
        extensions_template=wizard_paths.EXTENSIONS_EXAMPLE,
        env_output=out_env,
        config_output=out_yaml,
        extensions_output=out_json,
    )
    assert "DATABASE_TYPE=sqlite" in out_env.read_text(encoding="utf-8")
    assert out_yaml.read_text(encoding="utf-8") == wizard_paths.CONFIG_EXAMPLE.read_text(
        encoding="utf-8"
    )
    assert out_json.read_text(encoding="utf-8") == (
        wizard_paths.EXTENSIONS_EXAMPLE.read_text(encoding="utf-8")
    )


async def test_write_config_files_env_key_not_in_template_ignored(tmp_path: Path) -> None:
    """模板中不存在的 key 不注入（白名单语义）。"""
    out_env = tmp_path / "out.env"
    write_config_files(
        {"HACKED_KEY": "x"},
        env_template=wizard_paths.ENV_EXAMPLE,
        config_template=wizard_paths.CONFIG_EXAMPLE,
        extensions_template=wizard_paths.EXTENSIONS_EXAMPLE,
        env_output=out_env,
        config_output=tmp_path / "y.yaml",
        extensions_output=tmp_path / "z.json",
    )
    assert "HACKED_KEY" not in out_env.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# write_config_files 覆写确认（config.yaml / extensions_config.json）
# ---------------------------------------------------------------------------


def _write_outputs_with_existing_config(tmp_path: Path, existing: str) -> tuple[Path, Path]:
    """构造「config.yaml 已存在且内容相异」的输出环境，返回 (env, yaml) 路径。"""
    out_env = tmp_path / "out.env"
    out_yaml = tmp_path / "out.yaml"
    out_yaml.write_text(existing, encoding="utf-8")
    return out_env, out_yaml


async def test_write_config_files_overwrite_confirmed_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """覆写确认放行：既有相异 config.yaml 被模板内容覆写。"""
    existing = "llm:\n  models: []\n  role_bindings:\n    chat: registry-managed-entry\n"
    out_env, out_yaml = _write_outputs_with_existing_config(tmp_path, existing)

    write_config_files(
        {"SERVER_PORT": "9000"},
        env_template=wizard_paths.ENV_EXAMPLE,
        config_template=wizard_paths.CONFIG_EXAMPLE,
        extensions_template=wizard_paths.EXTENSIONS_EXAMPLE,
        env_output=out_env,
        config_output=out_yaml,
        extensions_output=tmp_path / "out.json",
        confirm_overwrite=lambda _path: True,
    )
    captured = capsys.readouterr()
    assert "registry_admin" in captured.out
    assert out_yaml.read_text(encoding="utf-8") == wizard_paths.CONFIG_EXAMPLE.read_text(
        encoding="utf-8"
    )
    assert "registry-managed-entry" not in out_yaml.read_text(encoding="utf-8")


async def test_write_config_files_overwrite_declined_skips(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """覆写确认拒绝：既有相异 config.yaml 原样保留（.env 照常写入）。"""
    existing = "llm:\n  models: []\n  role_bindings:\n    chat: registry-managed-entry\n"
    out_env, out_yaml = _write_outputs_with_existing_config(tmp_path, existing)

    write_config_files(
        {"SERVER_PORT": "9000"},
        env_template=wizard_paths.ENV_EXAMPLE,
        config_template=wizard_paths.CONFIG_EXAMPLE,
        extensions_template=wizard_paths.EXTENSIONS_EXAMPLE,
        env_output=out_env,
        config_output=out_yaml,
        extensions_output=tmp_path / "out.json",
        confirm_overwrite=lambda _path: False,
    )
    captured = capsys.readouterr()
    assert "已跳过覆写" in captured.out
    # 既有管理内容原样保留
    assert "registry-managed-entry" in out_yaml.read_text(encoding="utf-8")
    # .env 保留既有合并语义（无条件写入）
    assert "SERVER_PORT=9000" in out_env.read_text(encoding="utf-8")


async def test_write_config_files_overwrite_default_declines_without_channel(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """确认通道未提供（None）：既有相异文件按拒绝处理（fail-safe）。"""
    existing = "llm:\n  models: []\n"
    out_env, out_yaml = _write_outputs_with_existing_config(tmp_path, existing)

    write_config_files(
        {"SERVER_PORT": "9000"},
        env_template=wizard_paths.ENV_EXAMPLE,
        config_template=wizard_paths.CONFIG_EXAMPLE,
        extensions_template=wizard_paths.EXTENSIONS_EXAMPLE,
        env_output=out_env,
        config_output=out_yaml,
        extensions_output=tmp_path / "out.json",
    )
    assert "已跳过覆写" in capsys.readouterr().out
    assert out_yaml.read_text(encoding="utf-8") == existing


async def test_write_config_files_identical_existing_writes_without_confirm(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """既有文件与模板内容一致：直接写入（无覆写确认交互）。"""
    template_text = wizard_paths.CONFIG_EXAMPLE.read_text(encoding="utf-8")
    out_env, out_yaml = _write_outputs_with_existing_config(tmp_path, template_text)

    write_config_files(
        {"SERVER_PORT": "9000"},
        env_template=wizard_paths.ENV_EXAMPLE,
        config_template=wizard_paths.CONFIG_EXAMPLE,
        extensions_template=wizard_paths.EXTENSIONS_EXAMPLE,
        env_output=out_env,
        config_output=out_yaml,
        extensions_output=tmp_path / "out.json",
        confirm_overwrite=lambda _path: True,
    )
    assert "已跳过覆写" not in capsys.readouterr().out
    assert out_yaml.read_text(encoding="utf-8") == template_text


async def test_plan_config_files_decides_before_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """覆写裁决发生在计划步、写盘只发生在应用步：拒绝与放行都不落盘。"""
    existing = "llm:\n  models: []\n  role_bindings:\n    chat: keep-me\n"
    config_out = tmp_path / "out.yaml"
    config_out.write_text(existing, encoding="utf-8")
    original_bytes = config_out.read_bytes()
    ext_out = tmp_path / "out.json"

    declined = plan_config_files(
        {"SERVER_PORT": "9000"},
        confirm_overwrite=lambda _path: False,
        env_template=wizard_paths.ENV_EXAMPLE,
        config_template=wizard_paths.CONFIG_EXAMPLE,
        extensions_template=wizard_paths.EXTENSIONS_EXAMPLE,
        config_output=config_out,
        extensions_output=ext_out,
    )
    assert declined.write_config is False
    # extensions 目标缺失 → 放行（仅记入计划，盘面仍无此文件）
    assert declined.write_extensions is True
    assert config_out.read_bytes() == original_bytes
    assert not ext_out.exists()
    assert "已跳过覆写" in capsys.readouterr().out

    approved = plan_config_files(
        {"SERVER_PORT": "9000"},
        confirm_overwrite=lambda _path: True,
        env_template=wizard_paths.ENV_EXAMPLE,
        config_template=wizard_paths.CONFIG_EXAMPLE,
        extensions_template=wizard_paths.EXTENSIONS_EXAMPLE,
        config_output=config_out,
        extensions_output=ext_out,
    )
    assert approved.write_config is True
    assert approved.write_extensions is True
    assert config_out.read_bytes() == original_bytes
    assert not ext_out.exists()
    # 计划携带与 write_config_files 返回一致的三份渲染内容
    assert "SERVER_PORT=9000" in approved.env_content
    assert approved.config_content == wizard_paths.CONFIG_EXAMPLE.read_text(encoding="utf-8")
    assert approved.extensions_content == (
        wizard_paths.EXTENSIONS_EXAMPLE.read_text(encoding="utf-8")
    )


async def test_apply_config_files_writes_the_planned_files(tmp_path: Path) -> None:
    """应用步按放行标记落盘：.env 与放行的 extensions 写入、未放行的 config 不动。"""
    config_out = tmp_path / "out.yaml"
    config_out.write_text("keep-me\n", encoding="utf-8")
    plan = ConfigFilePlan(
        env_content="SERVER_PORT=9000\n",
        config_content="template-content\n",
        extensions_content='{"tools": []}\n',
        write_config=False,
        write_extensions=True,
    )

    apply_config_files(
        plan,
        env_output=tmp_path / "out.env",
        config_output=config_out,
        extensions_output=tmp_path / "out.json",
    )
    assert (tmp_path / "out.env").read_text(encoding="utf-8") == "SERVER_PORT=9000\n"
    assert (tmp_path / "out.json").read_text(encoding="utf-8") == '{"tools": []}\n'
    assert config_out.read_text(encoding="utf-8") == "keep-me\n"


async def test_plan_config_files_treats_an_unreadable_file_as_different(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    """既有输出文件不是合法 UTF-8（无法比对）：按「内容相异」走覆写确认——拒绝即不放行、放行即放行，不抛异常。"""
    config_out = tmp_path / "out.yaml"
    original_bytes = b"llm:\n  # \xff\xfe bad utf8\n"
    config_out.write_bytes(original_bytes)
    ext_out = tmp_path / "out.json"

    def plan(approved: bool) -> ConfigFilePlan:
        return plan_config_files(
            {"SERVER_PORT": "9000"},
            confirm_overwrite=lambda _path: approved,
            env_template=wizard_paths.ENV_EXAMPLE,
            config_template=wizard_paths.CONFIG_EXAMPLE,
            extensions_template=wizard_paths.EXTENSIONS_EXAMPLE,
            config_output=config_out,
            extensions_output=ext_out,
        )

    assert plan(approved=False).write_config is False
    assert plan(approved=True).write_config is True
    assert config_out.read_bytes() == original_bytes
    assert not ext_out.exists()
    assert "已跳过覆写" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# _prompt_field 注入式交互
# ---------------------------------------------------------------------------


async def test_prompt_field_non_interactive_returns_current() -> None:
    """非交互模式：直接返回当前值。"""
    field = EnvField(key="SERVER_PORT", default="8000")
    assert _prompt_field(field, "7000", True) == "7000"


async def test_prompt_field_text_input_and_empty_keeps_current() -> None:
    """文本字段：输入新值生效；空输入保留当前值。"""
    field = EnvField(key="SERVER_HOST", default="127.0.0.1")
    assert _prompt_field(field, "old", False, input_fn=lambda _: "new-host") == "new-host"
    assert _prompt_field(field, "old", False, input_fn=lambda _: "") == "old"


async def test_parse_bool_answer_strict_literals() -> None:
    """严格布尔应答解析：合法字面量全形态 + 非法输入返回 None。"""
    for raw in ("y", "Y", "yes", "YES", "true", "TRUE", " true "):
        assert parse_bool_answer(raw) is True, raw
    for raw in ("n", "N", "no", "NO", "false", "False", " false "):
        assert parse_bool_answer(raw) is False, raw
    for raw in ("", "  ", "1", "0", "maybe", "是", "yess", "truthy"):
        assert parse_bool_answer(raw) is None, raw


async def test_prompt_field_boolean_strict_semantics() -> None:
    """布尔字段严格解析：合法字面量精确映射 true/false。"""
    field = EnvField(key="DATABASE_POOL_PRE_PING", default="true")
    assert _prompt_field(field, "true", False, input_fn=lambda _: "y") == "true"
    assert _prompt_field(field, "true", False, input_fn=lambda _: "YES") == "true"
    assert _prompt_field(field, "false", False, input_fn=lambda _: "true") == "true"
    assert _prompt_field(field, "true", False, input_fn=lambda _: "n") == "false"
    assert _prompt_field(field, "true", False, input_fn=lambda _: "NO") == "false"
    assert _prompt_field(field, "true", False, input_fn=lambda _: "false") == "false"
    # 空输入保留当前值（既有契约不变）
    assert _prompt_field(field, "true", False, input_fn=lambda _: "") == "true"
    assert _prompt_field(field, "false", False, input_fn=lambda _: "") == "false"


async def test_prompt_field_boolean_invalid_input_reprompts() -> None:
    """布尔字段非法输入：重新提示（不默认可/否），合法后返回。"""
    field = EnvField(key="DATABASE_POOL_PRE_PING", default="true")
    inputs = iter(["maybe", "1", "y"])
    calls: list[str] = []

    def _input(prompt: str) -> str:
        calls.append(prompt)
        return next(inputs)

    assert _prompt_field(field, "false", False, input_fn=_input) == "true"
    assert len(calls) == _BOOL_PROMPT_MAX_ATTEMPTS, "非法输入应触发重新提示"


async def test_prompt_field_boolean_three_invalid_treated_as_no(
    capsys: pytest.CaptureFixture,
) -> None:
    """布尔字段连续达到重试上限的非法输入：按 n 处理并提示。"""
    field = EnvField(key="DATABASE_POOL_PRE_PING", default="true")
    assert _prompt_field(field, "true", False, input_fn=lambda _: "junk") == "false"
    captured = capsys.readouterr()
    assert "无效输入" in captured.out


async def test_prompt_field_number_rejects_non_numeric() -> None:
    """数字字段：非数字输入被忽略，保留默认值。"""
    field = EnvField(key="SERVER_PORT", default="8000")
    assert _prompt_field(field, "8000", False, input_fn=lambda _: "not-a-num") == "8000"
    assert _prompt_field(field, "8000", False, input_fn=lambda _: "9000") == "9000"


async def test_prompt_field_sensitive_uses_secret_fn_and_masks_display() -> None:
    """敏感字段：secret_fn 注入 + 当前值显示打码。"""
    field = EnvField(key="DATABASE_PASSWORD", default="real-secret")
    prompts: list[str] = []

    def _secret(prompt: str) -> str:
        prompts.append(prompt)
        return "new-secret"

    assert _prompt_field(field, "real-secret", False, secret_fn=_secret) == "new-secret"
    assert prompts, "secret_fn must be invoked"
    assert "real-secret" not in prompts[0]
    assert "***" in prompts[0]


async def test_prompt_field_sensitive_empty_current_no_mask_marker() -> None:
    """敏感字段当前值为空：提示不含 [当前: ***] 段。"""
    field = EnvField(key="DATABASE_PASSWORD", default="")
    prompts: list[str] = []

    def _secret(prompt: str) -> str:
        prompts.append(prompt)
        return ""

    assert _prompt_field(field, "", False, secret_fn=_secret) == ""
    assert "[当前:" not in prompts[0]


# ---------------------------------------------------------------------------
# run_wizard 主流程（注入式应答 / dry-run / 取消）
# ---------------------------------------------------------------------------


async def test_run_wizard_dry_run_previews_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """dry-run：打印预览，不写任何文件。"""
    out_env = tmp_path / "w.env"
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(dry_run=True, non_interactive=True)
    captured = capsys.readouterr()
    assert "dry-run" in captured.out
    assert not out_env.exists()


async def test_run_wizard_non_interactive_writes_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """非交互：按模板默认值写三件套。"""
    out_env = tmp_path / "w.env"
    out_yaml = tmp_path / "w.yaml"
    out_json = tmp_path / "w.json"
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", out_yaml)
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", out_json)

    run_wizard(non_interactive=True)
    env_text = out_env.read_text(encoding="utf-8")
    assert "SERVER_PORT=8000" in env_text
    assert out_yaml.exists()
    assert out_json.exists()


async def test_run_wizard_injected_answers_flow_to_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """注入式应答：answers 中的值流入 .env（测试驱动主路径）。"""
    out_env = tmp_path / "w.env"
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(
        non_interactive=False,
        answers={"DATABASE_TYPE": "mysql", "SERVER_PORT": "9100"},
        confirm="y",
    )
    env_text = out_env.read_text(encoding="utf-8")
    assert "DATABASE_TYPE=mysql" in env_text
    assert "SERVER_PORT=9100" in env_text


async def test_run_wizard_injected_bool_answer_normalized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """注入式布尔应答：合法字面量归一为 true/false 落 .env。"""
    out_env = tmp_path / "w.env"
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(
        non_interactive=False,
        answers={"DATABASE_POOL_PRE_PING": "n", "SEEKDB_ENABLED": "YES"},
        confirm="y",
    )
    env_text = out_env.read_text(encoding="utf-8")
    assert "DATABASE_POOL_PRE_PING=false" in env_text
    assert "SEEKDB_ENABLED=true" in env_text


async def test_run_wizard_injected_invalid_bool_falls_back_with_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """注入式布尔应答非法：按未提供处理（回退当前值）并告警。"""
    out_env = tmp_path / "w.env"
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(
        non_interactive=False,
        answers={"DATABASE_POOL_PRE_PING": "maybe"},
        confirm="y",
    )
    captured = capsys.readouterr()
    assert "非法布尔值" in captured.out
    env_text = out_env.read_text(encoding="utf-8")
    # 回退模板默认值 true
    assert "DATABASE_POOL_PRE_PING=true" in env_text


async def test_run_wizard_existing_env_used_as_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """已有 .env：现有值作为默认值（空应答回退现有值而非模板值）。"""
    existing = tmp_path / "w.env"
    existing.write_text("SERVER_PORT=7777\n", encoding="utf-8")
    monkeypatch.setattr(wizard_paths, "ENV_FILE", existing)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(non_interactive=True)
    env_text = existing.read_text(encoding="utf-8")
    # 已有值保留（非交互模式全部保留当前值）
    assert "SERVER_PORT=7777" in env_text


async def test_run_wizard_confirm_declined_cancels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """确认拒绝：不写入任何文件。"""
    out_env = tmp_path / "w.env"
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(non_interactive=False, answers={}, confirm="n")
    captured = capsys.readouterr()
    assert "已取消" in captured.out
    assert not out_env.exists()


async def test_run_wizard_missing_template_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """模板缺失：sys.exit(1) fail fast。"""
    monkeypatch.setattr(wizard_paths, "ENV_EXAMPLE", tmp_path / "nope.env")
    with pytest.raises(SystemExit) as exc_info:
        run_wizard(non_interactive=True)
    assert exc_info.value.code == 1


async def test_run_wizard_injected_overwrite_confirmed_writes_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """注入式覆写确认：confirm_overwrite=y → 既有相异 config.yaml 被覆写。"""
    out_env = tmp_path / "w.env"
    out_yaml = tmp_path / "w.yaml"
    out_yaml.write_text(
        "llm:\n  models: []\n  role_bindings:\n    chat: keep-me\n", encoding="utf-8"
    )
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", out_yaml)
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(
        non_interactive=False,
        answers={"confirm_overwrite": "y"},
        confirm="y",
    )
    captured = capsys.readouterr()
    assert "已跳过覆写" not in captured.out
    assert "keep-me" not in out_yaml.read_text(encoding="utf-8")


async def test_run_wizard_injected_overwrite_default_declines_skips_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """注入式覆写默认拒绝：confirm_overwrite 缺省 → 跳过 config.yaml 并提示。"""
    out_env = tmp_path / "w.env"
    out_yaml = tmp_path / "w.yaml"
    out_yaml.write_text(
        "llm:\n  models: []\n  role_bindings:\n    chat: keep-me\n", encoding="utf-8"
    )
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", out_yaml)
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(non_interactive=False, answers={}, confirm="y")
    captured = capsys.readouterr()
    assert "已跳过覆写" in captured.out
    # 既有管理内容保留；.env 照常写入（合并语义不受覆写确认影响）
    assert "keep-me" in out_yaml.read_text(encoding="utf-8")
    assert out_env.exists()


async def test_run_wizard_injected_overwrite_invalid_bool_declines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """注入式覆写确认非法布尔值：按未提供处理（拒绝）并告警。"""
    out_yaml = tmp_path / "w.yaml"
    out_yaml.write_text("llm:\n  models: []\n", encoding="utf-8")
    monkeypatch.setattr(wizard_paths, "ENV_FILE", tmp_path / "w.env")
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", out_yaml)
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(
        non_interactive=False,
        answers={"confirm_overwrite": "whatever"},
        confirm="y",
    )
    captured = capsys.readouterr()
    assert "confirm_overwrite" in captured.out
    assert "已跳过覆写" in captured.out
    assert out_yaml.read_text(encoding="utf-8") == "llm:\n  models: []\n"


async def test_run_wizard_non_interactive_never_overwrites_diverged_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """非交互模式：既有相异 config.yaml 一律不覆写（无终端确认通道）。"""
    out_env = tmp_path / "w.env"
    out_yaml = tmp_path / "w.yaml"
    out_yaml.write_text(
        "llm:\n  models: []\n  role_bindings:\n    chat: keep-me\n", encoding="utf-8"
    )
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", out_yaml)
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(non_interactive=True)
    assert "keep-me" in out_yaml.read_text(encoding="utf-8")
    assert "已跳过覆写" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# 环境变量名字段（必填 *_ENV）——明文询问 / 重询 / 写入前拒绝 / 产物可启动
# ---------------------------------------------------------------------------

#: 被测源码根（backend/src——子进程经 sys.path 注入后导入被测模块）。
_WIZARD_SRC_DIR = Path(__file__).resolve().parents[2]

#: 子进程等待上限（秒）——进程级有界等待，无轮询。
_WIZARD_SUBPROCESS_TIMEOUT_SECONDS = 60


async def test_env_name_fields_are_not_sensitive() -> None:
    """必填与可选的名字键均非敏感（明文 text 询问）；真正的密钥键仍是敏感字段。"""
    declared = required_env_name_defaults()
    assert len(declared) == 7
    for key, default in declared.items():
        field = EnvField(key=key, default=default)
        assert field.is_sensitive is False
        assert field.field_type == "text"
    secret = EnvField(key="DATABASE_PASSWORD", default="x")
    assert secret.is_sensitive is True
    assert secret.field_type == "password"
    optional_name = EnvField(key="SEEKDB_PASSWORD_ENV", default="")
    assert optional_name.is_sensitive is False
    assert optional_name.field_type == "text"
    assert optional_name.is_env_name is True
    assert "SEEKDB_PASSWORD_ENV" not in declared


async def test_wizard_refuses_to_write_when_a_required_env_name_is_blank(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """非交互 + 既有 .env 的名字键留空：退出 1、消息点名键与声明默认值、零写盘。"""
    existing = tmp_path / "w.env"
    existing.write_text("TELEGRAM_BOT_TOKEN_ENV=\n", encoding="utf-8")
    original = existing.read_text(encoding="utf-8")
    monkeypatch.setattr(wizard_paths, "ENV_FILE", existing)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    with pytest.raises(SystemExit) as exc_info:
        run_wizard(non_interactive=True)
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "TELEGRAM_BOT_TOKEN_ENV" in captured.out
    assert "（可填 TELEGRAM_BOT_TOKEN）" in captured.out
    assert existing.read_text(encoding="utf-8") == original
    assert not (tmp_path / "w.yaml").exists()
    assert not (tmp_path / "w.json").exists()


@pytest.mark.parametrize(
    "raw_value",
    [
        pytest.param('""', id="double-quoted-empty"),
        pytest.param("''", id="single-quoted-empty"),
        pytest.param('"   "', id="double-quoted-spaces"),
        pytest.param("  # left blank on purpose", id="inline-comment"),
        pytest.param(" #todo", id="todo-comment"),
    ],
)
async def test_wizard_refuses_quoted_and_commented_blank_names(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    raw_value: str,
) -> None:
    """既有 .env 的名字键为引号空值或行内注释：按服务解码值判留空，退出 1 零写盘。"""
    existing = tmp_path / "w.env"
    existing.write_text(f"TELEGRAM_BOT_TOKEN_ENV={raw_value}\n", encoding="utf-8")
    original = existing.read_text(encoding="utf-8")
    monkeypatch.setattr(wizard_paths, "ENV_FILE", existing)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    with pytest.raises(SystemExit) as exc_info:
        run_wizard(non_interactive=True)
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "TELEGRAM_BOT_TOKEN_ENV" in captured.out
    assert "（可填 TELEGRAM_BOT_TOKEN）" in captured.out
    assert existing.read_text(encoding="utf-8") == original
    assert not (tmp_path / "w.yaml").exists()
    assert not (tmp_path / "w.json").exists()


async def test_wizard_refuses_an_injected_quoted_blank_env_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """注入式应答给出带引号的空名字（原始文本非空）：写入前按解码值判留空，退出 1 零写盘。"""
    out_env = tmp_path / "w.env"
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    with pytest.raises(SystemExit) as exc_info:
        run_wizard(answers={'TELEGRAM_BOT_TOKEN_ENV': '""'}, confirm="y")
    assert exc_info.value.code == 1
    assert "（可填 TELEGRAM_BOT_TOKEN）" in capsys.readouterr().out
    assert not out_env.exists()
    assert not (tmp_path / "w.yaml").exists()
    assert not (tmp_path / "w.json").exists()


def _redirect_wizard_outputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """三个输出文件指向临时目录；返回输出的 ``.env`` 路径。"""
    out_env = tmp_path / "w.env"
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")
    return out_env


async def test_wizard_refuses_a_typed_comment_shaped_env_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """既有名字留空、交互输入 #todo（在写注释而不是名字）：重询至上限后拒绝，退出 1 文件不动。"""
    out_env = _redirect_wizard_outputs(tmp_path, monkeypatch)
    out_env.write_text("TELEGRAM_BOT_TOKEN_ENV=\n", encoding="utf-8")
    original = out_env.read_text(encoding="utf-8")
    name_prompts: list[str] = []

    def _typed_input(prompt: str) -> str:
        if "TELEGRAM_BOT_TOKEN_ENV" in prompt:
            name_prompts.append(prompt)
            return "#todo"
        return ""

    monkeypatch.setattr("builtins.input", _typed_input)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: "")
    with pytest.raises(SystemExit) as exc_info:
        run_wizard(non_interactive=False, confirm="y")
    assert exc_info.value.code == 1
    assert len(name_prompts) == _BOOL_PROMPT_MAX_ATTEMPTS
    out = capsys.readouterr().out
    assert "（可填 TELEGRAM_BOT_TOKEN）" in out
    assert repr("#todo") not in out
    assert out_env.read_text(encoding="utf-8") == original


async def test_wizard_keeps_the_current_name_when_a_comment_is_typed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """现值有效时交互输入注释：按「留空 = 保留现值」写回现值，注释永远不落成名字，并提示输入未被采用。"""
    out_env = _redirect_wizard_outputs(tmp_path, monkeypatch)

    def _typed_input(prompt: str) -> str:
        if "TELEGRAM_BOT_TOKEN_ENV" in prompt:
            return "#todo"
        return ""

    monkeypatch.setattr("builtins.input", _typed_input)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: "")
    run_wizard(non_interactive=False, confirm="y")
    written = out_env.read_text(encoding="utf-8")
    assert "TELEGRAM_BOT_TOKEN_ENV=TELEGRAM_BOT_TOKEN" in written
    assert "#todo" not in written
    assert repr("#todo") in capsys.readouterr().out


async def test_wizard_refuses_a_comment_shaped_template_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """手改模板的名字键带行内注释（去空白后成 # 开头）：按解码值判留空，退出 1 零写盘。"""
    template = tmp_path / "tpl.env"
    text = wizard_paths.ENV_EXAMPLE.read_text(encoding="utf-8")
    shipped_line = "TELEGRAM_BOT_TOKEN_ENV=TELEGRAM_BOT_TOKEN"
    assert shipped_line in text
    template.write_text(
        text.replace(shipped_line, "TELEGRAM_BOT_TOKEN_ENV=  # fill me"), encoding="utf-8"
    )
    monkeypatch.setattr(wizard_paths, "ENV_EXAMPLE", template)
    out_env = _redirect_wizard_outputs(tmp_path, monkeypatch)

    with pytest.raises(SystemExit) as exc_info:
        run_wizard(non_interactive=True)
    assert exc_info.value.code == 1
    assert "（可填 TELEGRAM_BOT_TOKEN）" in capsys.readouterr().out
    assert not out_env.exists()


async def test_wizard_refuses_a_multiline_env_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """既有 .env 的名字值跨行（带引号换行）：服务拒绝该文件，向导同样拒绝且文件不动。"""
    out_env = _redirect_wizard_outputs(tmp_path, monkeypatch)
    out_env.write_text('TELEGRAM_BOT_TOKEN_ENV="MY_\nTOKEN"\n', encoding="utf-8")
    original = out_env.read_text(encoding="utf-8")

    with pytest.raises(SystemExit) as exc_info:
        run_wizard(non_interactive=True)
    assert exc_info.value.code == 1
    assert "（可填 TELEGRAM_BOT_TOKEN）" in capsys.readouterr().out
    assert out_env.read_text(encoding="utf-8") == original
    assert not (tmp_path / "w.yaml").exists()


async def test_wizard_writes_an_optional_env_name_as_the_service_reads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """既有可选名字键带行内注释（对服务是空值）：写回空值，不把注释写成名字。"""
    out_env = _redirect_wizard_outputs(tmp_path, monkeypatch)
    out_env.write_text("SEEKDB_PASSWORD_ENV=  # note\n", encoding="utf-8")

    run_wizard(non_interactive=True)
    written = out_env.read_text(encoding="utf-8")
    assert "SEEKDB_PASSWORD_ENV=# note" not in written
    assert "SEEKDB_PASSWORD_ENV=\n" in written


async def test_wizard_says_so_when_a_typed_name_is_discarded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """输入含不可见字符的名字而现值有效：保留现值，并提示该输入未被采用（不静默丢弃）。"""
    out_env = _redirect_wizard_outputs(tmp_path, monkeypatch)
    typed = "ADMIN\u200bTOKEN"

    def _typed_input(prompt: str) -> str:
        if "TELEGRAM_BOT_TOKEN_ENV" in prompt:
            return typed
        return ""

    monkeypatch.setattr("builtins.input", _typed_input)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: "")
    run_wizard(non_interactive=False, confirm="y")
    assert repr(typed) in capsys.readouterr().out
    assert "TELEGRAM_BOT_TOKEN_ENV=TELEGRAM_BOT_TOKEN" in out_env.read_text(encoding="utf-8")


async def test_wizard_says_so_when_a_typed_optional_name_is_discarded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """可选名字现值为空白时输入含不可见字符的名字：只问一次、不重询，提示输入未被采用并保留空白。"""
    out_env = _redirect_wizard_outputs(tmp_path, monkeypatch)
    typed = "ADMIN\u200bPW"
    name_prompts: list[str] = []

    def _typed_input(prompt: str) -> str:
        if "(SEEKDB_PASSWORD_ENV)" in prompt:
            name_prompts.append(prompt)
            return typed
        return ""

    monkeypatch.setattr("builtins.input", _typed_input)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: "")
    run_wizard(non_interactive=False, confirm="y")
    assert repr(typed) in capsys.readouterr().out
    assert len(name_prompts) == 1
    assert "SEEKDB_PASSWORD_ENV=\n" in out_env.read_text(encoding="utf-8")


async def test_wizard_writes_an_optional_env_name_from_the_template_as_the_service_reads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """手改模板里可选名字键带行内注释（对服务是空值）：写回空值，不把注释写成名字。"""
    template = tmp_path / "tpl.env"
    text = wizard_paths.ENV_EXAMPLE.read_text(encoding="utf-8")
    shipped_line = "\nSEEKDB_PASSWORD_ENV=\n"
    assert text.count(shipped_line) == 1
    template.write_text(
        text.replace(shipped_line, "\nSEEKDB_PASSWORD_ENV=  # fill me\n"), encoding="utf-8"
    )
    monkeypatch.setattr(wizard_paths, "ENV_EXAMPLE", template)
    out_env = _redirect_wizard_outputs(tmp_path, monkeypatch)

    run_wizard(non_interactive=True)
    written = out_env.read_text(encoding="utf-8")
    assert "SEEKDB_PASSWORD_ENV=# fill me" not in written
    assert "SEEKDB_PASSWORD_ENV=\n" in written


async def test_wizard_writes_a_decoded_env_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """既有 .env 的名字键带引号：非交互按服务解码值写入（引号不落盘）。"""
    out_env = tmp_path / "w.env"
    out_env.write_text('TELEGRAM_BOT_TOKEN_ENV="MY_TOKEN"\n', encoding="utf-8")
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    run_wizard(non_interactive=True)
    assert "TELEGRAM_BOT_TOKEN_ENV=MY_TOKEN" in out_env.read_text(encoding="utf-8")


async def test_wizard_reasks_a_blank_env_name_then_aborts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """交互注入空应答：名字键恰好问满重询上限后写入前检查退出 1，零写盘。"""
    template = tmp_path / "tpl.env"
    template.write_text(
        "SERVER_HOST=127.0.0.1\nTELEGRAM_BOT_TOKEN_ENV=\n", encoding="utf-8"
    )
    (tmp_path / "tpl.yaml").write_text("server:\n  host: 127.0.0.1\n", encoding="utf-8")
    (tmp_path / "tpl.json").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(wizard_paths, "ENV_EXAMPLE", template)
    monkeypatch.setattr(wizard_paths, "CONFIG_EXAMPLE", tmp_path / "tpl.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_EXAMPLE", tmp_path / "tpl.json")
    monkeypatch.setattr(wizard_paths, "ENV_FILE", tmp_path / "w.env")
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    prompts: list[str] = []

    def _blank_input(prompt: str) -> str:
        prompts.append(prompt)
        return ""

    monkeypatch.setattr("builtins.input", _blank_input)
    with pytest.raises(SystemExit) as exc_info:
        run_wizard(non_interactive=False, confirm="y")
    assert exc_info.value.code == 1
    name_prompts = [p for p in prompts if "TELEGRAM_BOT_TOKEN_ENV" in p]
    assert len(name_prompts) == _BOOL_PROMPT_MAX_ATTEMPTS
    assert not (tmp_path / "w.env").exists()
    assert not (tmp_path / "w.yaml").exists()
    assert not (tmp_path / "w.json").exists()


async def test_wizard_accepts_a_typed_env_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """交互输入非空名字：该值经名字字段分支写进 .env（普通必填文本语义）。"""
    out_env = tmp_path / "w.env"
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    def _typed_input(prompt: str) -> str:
        if "TELEGRAM_BOT_TOKEN_ENV" in prompt:
            return "MY_TELEGRAM_TOKEN"
        return ""

    monkeypatch.setattr("builtins.input", _typed_input)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: "")
    run_wizard(non_interactive=False, confirm="y")
    assert "TELEGRAM_BOT_TOKEN_ENV=MY_TELEGRAM_TOKEN" in out_env.read_text(encoding="utf-8")


async def test_wizard_decodes_a_typed_quoted_env_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """交互输入带引号的名字应答：按服务解码值写入（引号不落盘）。"""
    out_env = tmp_path / "w.env"
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")

    def _typed_input(prompt: str) -> str:
        if "TELEGRAM_BOT_TOKEN_ENV" in prompt:
            return '"MY_TELEGRAM_TOKEN"'
        return ""

    monkeypatch.setattr("builtins.input", _typed_input)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: "")
    run_wizard(non_interactive=False, confirm="y")
    assert "TELEGRAM_BOT_TOKEN_ENV=MY_TELEGRAM_TOKEN" in out_env.read_text(encoding="utf-8")


async def test_the_wizard_output_constructs_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """向导对真实三模板的非交互产物：子进程以最小环境导入单例成功。"""
    for name, source in (
        (".env.example", wizard_paths.ENV_EXAMPLE),
        ("config.example.yaml", wizard_paths.CONFIG_EXAMPLE),
        ("extensions_config.example.json", wizard_paths.EXTENSIONS_EXAMPLE),
    ):
        shutil.copy(source, tmp_path / name)
    monkeypatch.setattr(wizard_paths, "ENV_EXAMPLE", tmp_path / ".env.example")
    monkeypatch.setattr(wizard_paths, "CONFIG_EXAMPLE", tmp_path / "config.example.yaml")
    monkeypatch.setattr(
        wizard_paths, "EXTENSIONS_EXAMPLE", tmp_path / "extensions_config.example.json"
    )
    monkeypatch.setattr(wizard_paths, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "config.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "extensions_config.json")

    run_wizard(non_interactive=True)

    code = (
        "import sys; sys.path.insert(0, r'" + str(_WIZARD_SRC_DIR) + "'); "
        "from packages.harness.config.models import settings; "
        "print(settings.server.admin_token_env)"
    )
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
    }
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=_WIZARD_SUBPROCESS_TIMEOUT_SECONDS,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "ADMIN_AUTH_TOKEN"


# ---------------------------------------------------------------------------
# main CLI 入口
# ---------------------------------------------------------------------------


async def test_main_help_exits_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """CLI --help：正常打印用法并退出 0（非交互 smoke 契约）。"""
    monkeypatch.setattr("sys.argv", ["wizard.py", "--help"])
    with pytest.raises(SystemExit) as exc_info:
        main()
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert "ai_agent_companion 配置向导" in captured.out


async def test_main_dry_run_flag_dispatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """CLI --dry-run 分发到 run_wizard(dry_run=True)。"""
    monkeypatch.setattr("sys.argv", ["wizard.py", "--dry-run"])
    monkeypatch.setattr(wizard_paths, "ENV_FILE", tmp_path / "w.env")
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", tmp_path / "w.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")
    main()
    assert "dry-run" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# wizard_ui 输出辅助
# ---------------------------------------------------------------------------


async def test_print_helpers_output(capsys: pytest.CaptureFixture) -> None:
    """_print_* 输出含预期标记文本。"""
    _print_header()
    _print_step("步骤X")
    _print_info("信息Y")
    _print_success("成功Z")
    _print_error("错误W")
    out = capsys.readouterr().out
    assert "ai_agent_companion — 配置向导" in out
    assert "步骤X" in out
    assert "信息Y" in out
    assert "成功Z" in out
    assert "错误W" in out


async def test_color_constants_non_empty() -> None:
    """ANSI 颜色常量非空（终端输出契约）。"""
    assert _Color.GREEN
    assert _Color.RESET


async def test_field_labels_introspected_from_settings() -> None:
    """字段标签从 BaseSettings Field(description=...) 内省（env 名对齐）。"""
    assert _FIELD_LABELS["SERVER_HOST"] == "服务监听地址"
    assert _FIELD_LABELS["DATABASE_TYPE"] is not None
    assert _FIELD_LABELS["ENV"] is not None


# ---------------------------------------------------------------------------
# 能力字段回填（wizard_limits：缺项检测 / 注入应答 / 中止语义 / 主流程接线）
# ---------------------------------------------------------------------------

_A_LIMITS: dict[str, str] = {
    "main-a.max_context_length": "131072",
    "main-a.max_input_tokens": "122880",
    "main-a.max_output_tokens": "8192",
}
_B_LIMITS: dict[str, str] = {
    "main-b.max_input_tokens": "8192",
    "main-b.max_output_tokens": "0",
}

#: 注入探测收到的目标记录（按调用序追加——B 面用例核对目标构造面）。
_PROBE_TARGETS: list[list[CatalogTarget]] = []


def _no_report(targets: list[CatalogTarget]) -> list[CatalogProbe]:
    """报告「端点未携带 max_model_len」的注入探测（既有回填用例的零出站面）。"""
    _PROBE_TARGETS.append(list(targets))
    return [CatalogProbe(None, CatalogOutcome.NOT_REPORTED, "") for _target in targets]


def _reports(number: int) -> Callable[[list[CatalogTarget]], list[CatalogProbe]]:
    """构造报告给定数值的注入探测（上下文长度预填路径驱动）。"""

    def _probe(targets: list[CatalogTarget]) -> list[CatalogProbe]:
        _PROBE_TARGETS.append(list(targets))
        return [
            CatalogProbe(number, CatalogOutcome.REPORTED, "") for _target in targets
        ]

    return _probe


def _reporting_mixed(
    by_model: dict[str, CatalogProbe],
) -> Callable[[list[CatalogTarget]], list[CatalogProbe]]:
    """构造按目标模型名分派结果的注入探测（逐条目差异结果路径驱动）。"""

    def _probe(targets: list[CatalogTarget]) -> list[CatalogProbe]:
        _PROBE_TARGETS.append(list(targets))
        return [by_model[target.model] for target in targets]

    return _probe


def _config_missing_limits(tmp_path: Path) -> Path:
    """写一份条目缺能力字段的 config.yaml（main-a 缺三个 / main-b 缺两个）。"""
    config = tmp_path / "config.yaml"
    config.write_text(
        "llm:\n"
        "  models:\n"
        "    - name: main-a\n"
        "      base_url: http://a/v1\n"
        "      model: ma\n"
        "      roles: [chat]\n"
        "    - name: main-b\n"
        "      base_url: http://b/v1\n"
        "      model: mb\n"
        "      max_context_length: 8192\n"
        "      roles: [embed]\n",
        encoding="utf-8",
    )
    return config


def _recording_input() -> tuple[object, list[str]]:
    """构造记录提示文本的注入读取器（返回占位空串——应答以 answers 为准）。"""
    prompts: list[str] = []

    def _read(prompt: str) -> str:
        prompts.append(prompt)
        return ""

    return _read, prompts


_DUP_LIMIT_ANSWERS: dict[str, str] = {
    "dup.max_context_length": "131072",
    "dup.max_input_tokens": "122880",
    "dup.max_output_tokens": "8192",
}


def _padded_binding_config(gap_first: bool) -> str:
    """写一份「同名两条 + 带空白绑定」的 config.yaml 文本（gap_first：缺口条目是否在前）。"""
    gap_entry = (
        "    - name: dup\n"
        "      base_url: http://d/v1\n"
        "      model: md\n"
        "      roles: [chat]\n"
    )
    complete_zero_entry = (
        "    - name: dup\n"
        "      base_url: http://c/v1\n"
        "      model: mc\n"
        "      max_context_length: 8192\n"
        "      max_input_tokens: 7168\n"
        "      max_output_tokens: 0\n"
        "      roles: [embed]\n"
    )
    first, second = (
        (gap_entry, complete_zero_entry) if gap_first else (complete_zero_entry, gap_entry)
    )
    return (
        "llm:\n"
        "  models:\n"
        f"{first}{second}"
        "  role_bindings:\n"
        '    chat: " dup "\n'
    )


#: 任务书 §1 形态 A——引号未闭合的文件文本。
_T60_SHAPE_A_TEXT = (
    "llm:\n  models:\n    - name: main\n      base_url: https://h/v1\n"
    '      api_key: "sk-live-SECRET1234567890\n'
)
#: 既有文件无法解析报告的前缀（与实现字面同源——只经常量引用，不在断言内重写）。
_T60_UNPARSEABLE_REPORT_PREFIX = "既有 config.yaml 无法解析："


class TestBackFillModelLimits:
    """back_fill_model_limits / find_entries_missing_limits 直测。"""

    async def test_the_wizard_renders_a_refusal_once(self) -> None:
        """拒绝渲染只出现一次 entries 清单：未重映射时即消息本身，重映射后仍一处点名。"""
        from packages.harness.config.loader import parse_llm_config_section
        from packages.harness.config.wizard_limits import (
            _describe_rejection,
            _remap_rejection_indices,
        )
        from packages.harness.core.errors import BusinessException

        data = yaml.safe_load(
            "llm:\n"
            "  models:\n"
            "    - name: good\n"
            "      base_url: http://g/v1\n"
            "      model: mg\n"
            "      max_context_length: 8192\n"
            "      max_input_tokens: 7168\n"
            "      max_output_tokens: 1024\n"
            "    - name: missing-output\n"
            "      base_url: http://m/v1\n"
            "      model: mm\n"
            "      max_context_length: 8192\n"
            "      max_input_tokens: 7168\n"
            "    - name: good-two\n"
            "      base_url: http://g2/v1\n"
            "      model: mg2\n"
            "      max_context_length: 8192\n"
            "      max_input_tokens: 7168\n"
            "      max_output_tokens: 1024\n"
            "    - name: conflict\n"
            "      base_url: http://c/v1\n"
            "      model: mc\n"
            "      max_context_length: 8192\n"
            "      max_input_tokens: 8000\n"
            "      max_output_tokens: 1024\n"
        )
        with pytest.raises(BusinessException) as exc_info:
            parse_llm_config_section(data, source="config.yaml")
        exc = exc_info.value
        assert _describe_rejection(exc) == exc.message
        _remap_rejection_indices(exc, [0, 2, 3, 4])
        remapped = _describe_rejection(exc)
        assert remapped.count("entries:") == 1
        assert "#2 missing-output" in remapped
        assert "#4 conflict" in remapped

    async def test_find_entries_missing_limits_lists_models_and_fallback(self) -> None:
        """models 缺项条目与回退链 remote 缺项分别成缺口（段标识与 missing 有序）。"""
        from packages.harness.config.wizard_limits import find_entries_missing_limits

        llm_section: dict[str, object] = {
            "models": [
                {
                    "name": "complete",
                    "base_url": "http://ok/v1",
                    "model": "m",
                    "max_context_length": 131072,
                    "max_input_tokens": 122880,
                    "max_output_tokens": 8192,
                },
                {
                    "name": "half",
                    "base_url": "http://h/v1",
                    "model": "m2",
                    "max_context_length": 131072,
                },
            ],
            "multimodal_fallback": {
                "local": None,
                "remote": {
                    "name": "rv",
                    "base_url": "http://rv/v1",
                    "model": "rmv",
                    "max_context_length": 65536,
                },
            },
        }
        gaps = find_entries_missing_limits(llm_section)
        assert len(gaps) == 2
        assert gaps[0].section == "models"
        assert gaps[0].name == "half"
        assert gaps[0].missing == ("max_input_tokens", "max_output_tokens")
        assert gaps[1].section == "multimodal_fallback.remote"
        assert gaps[1].name == "rv"
        assert gaps[1].missing == ("max_input_tokens", "max_output_tokens")

    async def test_find_entries_missing_limits_lists_an_aliased_entry_once(self) -> None:
        """同一 dict 对象横跨 models 与回退链级：缺口清单只列一次（保留 models 段标识）。"""
        from packages.harness.config.wizard_limits import find_entries_missing_limits

        entry: dict[str, object] = {
            "name": "shared",
            "base_url": "http://s/v1",
            "model": "ms",
        }
        llm_section: dict[str, object] = {
            "models": [entry],
            "multimodal_fallback": {"local": entry, "remote": None},
        }
        gaps = find_entries_missing_limits(llm_section)
        assert len(gaps) == 1
        assert gaps[0].section == "models"
        assert gaps[0].name == "shared"
        assert gaps[0].missing == (
            "max_context_length",
            "max_input_tokens",
            "max_output_tokens",
        )

    async def test_the_gap_pairs_are_collected_once_per_entry_object(
        self, tmp_path: Path
    ) -> None:
        """YAML alias（同一 dict 对象出现两次）：恰好问三次、恰好探测一次、两个位置一次写满。"""
        import yaml as yaml_lib

        from packages.harness.config.wizard_limits import back_fill_model_limits

        _PROBE_TARGETS.clear()
        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - &dup\n"
            "      name: dup\n"
            "      base_url: http://d/v1\n"
            "      model: md\n"
            "      roles: [chat]\n"
            "    - *dup\n",
            encoding="utf-8",
        )
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers=_DUP_LIMIT_ANSWERS,
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        assert len(prompts) == 3
        # 保留发现序首次出现：缺口记录携带 models 段的段标识
        assert prompts[0].startswith("models · dup · ")
        assert len(_PROBE_TARGETS) == 1
        assert [target.model for target in _PROBE_TARGETS[0]] == ["md"]
        doc = yaml_lib.safe_load(config.read_text(encoding="utf-8"))
        for position in doc["llm"]["models"]:
            assert (
                position["max_context_length"],
                position["max_input_tokens"],
                position["max_output_tokens"],
            ) == (131072, 122880, 8192)

    async def test_an_alias_across_models_and_a_fallback_level_is_asked_once(
        self, tmp_path: Path
    ) -> None:
        """同一对象横跨 models 与回退链 local 级：只问一次、只探测一次、两级一次写满。"""
        import yaml as yaml_lib

        from packages.harness.config.wizard_limits import back_fill_model_limits

        _PROBE_TARGETS.clear()
        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - &shared\n"
            "      name: shared\n"
            "      base_url: http://s/v1\n"
            "      model: ms\n"
            "      roles: [look_at]\n"
            "  multimodal_fallback:\n"
            "    local: *shared\n",
            encoding="utf-8",
        )
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={
                "shared.max_context_length": "131072",
                "shared.max_input_tokens": "122880",
                "shared.max_output_tokens": "8192",
            },
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        assert len(prompts) == 3
        assert len(_PROBE_TARGETS) == 1
        assert [target.model for target in _PROBE_TARGETS[0]] == ["ms"]
        doc = yaml_lib.safe_load(config.read_text(encoding="utf-8"))
        level = doc["llm"]["multimodal_fallback"]["local"]
        assert (
            level["max_context_length"],
            level["max_input_tokens"],
            level["max_output_tokens"],
        ) == (131072, 122880, 8192)

    async def test_judge_back_fill_refuses_a_fault_outside_the_gap_entries(
        self, tmp_path: Path
    ) -> None:
        """缺口条目之外的缺陷（完整条目破坏和式规则）：裁决拒绝并点名该条目与文件位置。"""
        import yaml as yaml_lib

        from packages.harness.config.wizard_limits import judge_back_fill

        data = yaml_lib.safe_load(
            "llm:\n"
            "  models:\n"
            "    - name: gap\n"
            "      base_url: http://g/v1\n"
            "      model: mg\n"
            "    - name: over\n"
            "      base_url: http://o/v1\n"
            "      model: mo\n"
            "      max_context_length: 9\n"
            "      max_input_tokens: 5\n"
            "      max_output_tokens: 5\n"
        )
        report = judge_back_fill(data, config_path=tmp_path / "config.yaml")
        assert report.ok is False
        assert report.written is False
        assert [gap.name for gap in report.gaps] == ["gap"]
        assert "over" in report.message
        assert "#1" in report.message

    async def test_judge_back_fill_refuses_an_unfixable_entry(self, tmp_path: Path) -> None:
        """无名缺口条目：裁决拒绝并携带未命名占位（应答键与提示定位面失效）。"""
        import yaml as yaml_lib

        from packages.harness.config.wizard_limits import judge_back_fill

        data = yaml_lib.safe_load(
            "llm:\n  models:\n    - base_url: http://a/v1\n      model: ma\n      roles: [chat]\n"
        )
        report = judge_back_fill(data, config_path=tmp_path / "config.yaml")
        assert report.ok is False
        assert report.written is False
        assert "<未命名条目>" in report.message

    async def test_judge_back_fill_accepts_a_file_that_may_be_asked_about(
        self, tmp_path: Path
    ) -> None:
        """可修复缺口：裁决放行（ok=True 携带缺口、恒不写盘、消息为空）。"""
        import yaml as yaml_lib

        from packages.harness.config.wizard_limits import judge_back_fill

        data = yaml_lib.safe_load(
            "llm:\n  models:\n    - name: solo\n      base_url: http://s/v1\n      model: ms\n      roles: [chat]\n"
        )
        report = judge_back_fill(data, config_path=tmp_path / "config.yaml")
        assert report.ok is True
        assert [gap.name for gap in report.gaps] == ["solo"]
        assert report.written is False
        assert report.message == ""

    async def test_judge_back_fill_text_names_the_source_of_an_unparseable_text(
        self, tmp_path: Path
    ) -> None:
        """文本无法解析：拒绝消息以 label 点名来源（待写入的 config.yaml 无法解析）。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(
            "llm: [unclosed", config_path=tmp_path / "config.yaml", label="待写入的"
        )
        assert report.ok is False
        assert report.written is False
        assert report.message.startswith("待写入的 config.yaml 无法解析")

    async def test_judge_back_fill_refuses_a_fallback_gap_entry_that_cannot_generate(
        self, tmp_path: Path
    ) -> None:
        """回退链级缺口条目已有最大输出 0：回填报不出能改变它的数值——首问前拒绝。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(
            "llm:\n  multimodal_fallback:\n    local:\n      name: vis\n"
            "      base_url: http://v/v1\n      model: mv\n      roles: [embed]\n"
            "      max_output_tokens: 0\n",
            config_path=tmp_path / "config.yaml",
            label="probe",
        )
        assert report.ok is False
        assert [gap.missing for gap in report.gaps] == [("max_context_length", "max_input_tokens")]
        assert "multimodal_fallback" in report.message

    async def test_judge_back_fill_refuses_an_aliased_gap_entry_that_cannot_generate_as_a_fallback_level(
        self, tmp_path: Path
    ) -> None:
        """同一个对象既是 models 成员又是回退链级、已有最大输出 0：按它在回退链上的位置拒绝。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(
            "llm:\n  models:\n    - &shared\n      name: vis\n"
            "      base_url: http://v/v1\n      model: mv\n      roles: [embed]\n"
            "      max_output_tokens: 0\n  multimodal_fallback:\n    local: *shared\n",
            config_path=tmp_path / "config.yaml",
            label="probe",
        )
        assert report.ok is False
        assert [gap.section for gap in report.gaps] == ["models"]
        assert "multimodal_fallback" in report.message

    async def test_judge_back_fill_refuses_a_zero_output_gap_entry_bound_to_a_generating_role(
        self, tmp_path: Path
    ) -> None:
        """缺口条目已有最大输出 0 且名字被生成角色绑定所指：补齐后绑定规则仍拒绝——首问前拒绝。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(
            "llm:\n  models:\n    - name: dup\n      base_url: http://d/v1\n      model: md\n"
            "      roles: [embed]\n      max_output_tokens: 0\n"
            '  role_bindings:\n    chat: " dup "\n',
            config_path=tmp_path / "config.yaml",
            label="probe",
        )
        assert report.ok is False
        assert "[('chat', 'dup')]" in report.message

    @pytest.mark.parametrize(
        ("fields", "missing"),
        [
            pytest.param(
                "      roles: [chat]\n      max_output_tokens: 0\n",
                ("max_context_length", "max_input_tokens"),
                id="zero-output-with-a-generating-role",
            ),
            pytest.param(
                "      roles: [embed]\n      max_output_tokens: 0\n"
                "      default_params:\n        max_tokens: 500\n",
                ("max_context_length", "max_input_tokens"),
                id="zero-output-under-a-larger-default-max-tokens",
            ),
            pytest.param(
                "      roles: [chat]\n      max_output_tokens: 100\n      max_context_length: 4\n",
                ("max_input_tokens",),
                id="context-too-small-for-the-present-output",
            ),
        ],
    )
    async def test_judge_back_fill_refuses_a_gap_entry_whose_present_limits_break_a_rule(
        self, tmp_path: Path, fields: str, missing: tuple[str, ...]
    ) -> None:
        """缺口条目已有的数值自身违反规则：回填只问缺项、改不了它们——首问前拒绝。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(
            "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n      model: mp\n"
            + fields,
            config_path=tmp_path / "config.yaml",
            label="probe",
        )
        assert report.ok is False
        assert [gap.missing for gap in report.gaps] == [missing]
        assert "probe" in report.message

    async def test_w1_the_copy_gives_a_chat_serving_gap_entry_the_floor_plus_one(
        self, tmp_path: Path
    ) -> None:
        """W1：承接 chat 的缺口条目补齐拷贝的占位输入取地板 + 1（运维可给的值——原位复判不再判死）；不承接 chat 的条目保持 1。"""
        from packages.harness.config.wizard_limits import EntryLimitsGap, _filled_copy
        from packages.harness.llm.limits import chat_compose_floor

        gap = EntryLimitsGap(section="models", name="probe", missing=("max_input_tokens",))
        raw_entry: dict[str, object] = {
            "name": "probe",
            "base_url": "http://p/v1",
            "model": "mp",
            "roles": ["chat"],
            "max_context_length": 131072,
            "max_output_tokens": 8192,
        }
        chat_copy = _filled_copy(gap, raw_entry, 0, serves_chat=True)
        assert chat_copy["max_input_tokens"] == chat_compose_floor() + 1

        plain = _filled_copy(gap, raw_entry, 0, serves_chat=False)
        assert plain["max_input_tokens"] == 1

    async def test_the_placeholder_copy_follows_the_block_settings(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """占位拷贝随 COMPOSE_BLOCK_ env 变化：核心记忆帽 4400 时承接 chat 的缺口条目取 11703，其余取 1。"""
        from packages.harness.config.wizard_limits import EntryLimitsGap, _filled_copy

        monkeypatch.setenv("COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS", "4400")
        gap = EntryLimitsGap(section="models", name="probe", missing=("max_input_tokens",))
        raw_entry: dict[str, object] = {
            "name": "probe",
            "base_url": "http://p/v1",
            "model": "mp",
            "roles": ["chat"],
            "max_context_length": 131072,
            "max_output_tokens": 8192,
        }
        chat_copy = _filled_copy(gap, raw_entry, 0, serves_chat=True)
        assert chat_copy["max_input_tokens"] == 11703

        plain = _filled_copy(gap, raw_entry, 0, serves_chat=False)
        assert plain["max_input_tokens"] == 1

    async def test_w1_the_judge_asks_about_a_chat_gap_entry(self, tmp_path: Path) -> None:
        """W1：chat 缺口条目的占位复判被地板 + 1 放行——裁决放行进入问询（ok=True 携带缺口、不写盘）。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(
            "llm:\n  models:\n    - name: solo\n      base_url: http://s/v1\n"
            "      model: ms\n      roles: [chat]\n",
            config_path=tmp_path / "config.yaml",
            label="probe",
        )
        assert report.ok is True
        assert [gap.name for gap in report.gaps] == ["solo"]
        assert report.written is False

    async def test_w1_a_chat_gap_entry_with_a_present_input_at_the_floor_is_unfixable(
        self, tmp_path: Path
    ) -> None:
        """W1：已有 max_input_tokens 恰在地板的 chat 缺口条目仍不可修复（回填不覆写已有值——首问前拒绝并点名条目）。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text
        from packages.harness.llm.limits import chat_compose_floor

        report = judge_back_fill_text(
            "llm:\n"
            "  models:\n"
            "    - name: at-floor\n"
            "      base_url: http://a/v1\n"
            "      model: ma\n"
            "      roles: [chat]\n"
            "      max_context_length: 131072\n"
            f"      max_input_tokens: {chat_compose_floor()}\n",
            config_path=tmp_path / "config.yaml",
            label="probe",
        )
        assert report.ok is False
        assert [gap.missing for gap in report.gaps] == [("max_output_tokens",)]
        assert "at-floor" in report.message

    async def test_w1_a_shadowed_earlier_duplicate_of_a_bound_name_keeps_one(
        self, tmp_path: Path
    ) -> None:
        """W1：绑定名的更早同名条目被遮蔽——拷贝占位输入保持 1（裁决放行该缺口、不按绑定面给地板 + 1）。"""
        from packages.harness.config.wizard_limits import (
            EntryLimitsGap,
            _filled_copy,
            judge_back_fill,
        )

        shadowed: dict[str, object] = {
            "name": "dup",
            "base_url": "http://d0/v1",
            "model": "m0",
            "roles": ["duty"],
            "max_context_length": 8192,
            "max_output_tokens": 1024,
        }
        last: dict[str, object] = {
            "name": "dup",
            "base_url": "http://d1/v1",
            "model": "m1",
            "roles": ["duty"],
            "max_context_length": 131072,
            "max_input_tokens": 122880,
            "max_output_tokens": 8192,
        }
        data = {"llm": {"models": [shadowed, last], "role_bindings": {"chat": "dup"}}}
        report = judge_back_fill(data, config_path=tmp_path / "config.yaml")
        assert report.ok is True
        assert [gap.missing for gap in report.gaps] == [("max_input_tokens",)]
        assert report.written is False

        gap = EntryLimitsGap(section="models", name="dup", missing=("max_input_tokens",))
        copy = _filled_copy(gap, shadowed, 1024, serves_chat=False)
        assert copy["max_input_tokens"] == 1

    async def test_w1_the_last_of_a_bound_name_gets_the_floor_plus_one(
        self, tmp_path: Path
    ) -> None:
        """W1：绑定名的最后一个条目由绑定兑现——拷贝占位输入取地板 + 1（裁决照常问询该缺口）。"""
        from packages.harness.config.wizard_limits import (
            EntryLimitsGap,
            _filled_copy,
            judge_back_fill,
        )
        from packages.harness.llm.limits import chat_compose_floor

        first: dict[str, object] = {
            "name": "dup",
            "base_url": "http://d0/v1",
            "model": "m0",
            "roles": ["duty"],
            "max_context_length": 131072,
            "max_input_tokens": 122880,
            "max_output_tokens": 8192,
        }
        bound_last: dict[str, object] = {
            "name": "dup",
            "base_url": "http://d1/v1",
            "model": "m1",
            "roles": ["duty"],
            "max_context_length": 32768,
            "max_output_tokens": 8192,
        }
        data = {"llm": {"models": [first, bound_last], "role_bindings": {"chat": "dup"}}}
        report = judge_back_fill(data, config_path=tmp_path / "config.yaml")
        assert report.ok is True
        assert [gap.missing for gap in report.gaps] == [("max_input_tokens",)]
        assert report.written is False

        gap = EntryLimitsGap(section="models", name="dup", missing=("max_input_tokens",))
        copy = _filled_copy(gap, bound_last, 8192, serves_chat=True)
        assert copy["max_input_tokens"] == chat_compose_floor() + 1

    @pytest.mark.parametrize(
        ("text", "missing"),
        [
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [embed]\n      max_output_tokens: 0\n",
                ("max_context_length", "max_input_tokens"),
                id="zero-output-embed-only-unbound",
            ),
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [chat]\n      max_output_tokens: 100\n",
                ("max_context_length", "max_input_tokens"),
                id="output-present-context-and-input-missing",
            ),
            pytest.param(
                "llm:\n  models:\n    - &shared\n      name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [chat]\n      max_output_tokens: 100\n"
                "  multimodal_fallback:\n    local: *shared\n",
                ("max_context_length", "max_input_tokens"),
                id="alias-under-models-and-fallback",
            ),
        ],
    )
    async def test_judge_back_fill_still_asks_about_present_limits_a_fill_can_satisfy(
        self, tmp_path: Path, text: str, missing: tuple[str, ...]
    ) -> None:
        """已有数值不违反任何规则、缺项补得上：照常放行进入问询（原位复判不误拒）。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(text, config_path=tmp_path / "config.yaml", label="probe")
        assert report.ok is True
        assert [gap.missing for gap in report.gaps] == [missing]

    @pytest.mark.parametrize(
        ("text", "missing"),
        [
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [chat]\n      max_context_length: 1\n",
                ("max_input_tokens", "max_output_tokens"),
                id="context-one-with-a-generating-role",
            ),
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [chat]\n      max_context_length: 4\n"
                "      max_input_tokens: 5\n",
                ("max_output_tokens",),
                id="input-over-context",
            ),
            pytest.param(
                "llm:\n  multimodal_fallback:\n    local:\n      name: probe\n"
                "      base_url: http://v/v1\n      model: mv\n      roles: [embed]\n"
                "      max_context_length: 1\n",
                ("max_input_tokens", "max_output_tokens"),
                id="fallback-level-context-one",
            ),
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [embed]\n      max_context_length: 1\n"
                "  role_bindings:\n    chat: probe\n",
                ("max_input_tokens", "max_output_tokens"),
                id="embed-only-bound-with-context-one",
            ),
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [chat]\n      max_context_length: 100\n"
                "      default_params:\n        max_tokens: 500\n",
                ("max_input_tokens", "max_output_tokens"),
                id="default-max-tokens-over-context",
            ),
        ],
    )
    async def test_judge_back_fill_refuses_a_gap_entry_no_fill_can_satisfy(
        self, tmp_path: Path, text: str, missing: tuple[str, ...]
    ) -> None:
        """任何候选拷贝都被注册表拒绝的缺口条目：首问前拒绝（问询没有可补的数值）。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(text, config_path=tmp_path / "config.yaml", label="probe")
        assert report.ok is False
        assert [gap.missing for gap in report.gaps] == [missing]
        assert "probe" in report.message
        # 报告的原因取最后一个候选的：末位候选能生成，不以候选 0 的零输出 /
        # 绑定 / 回退被拒；本例各案它败于求和规则（点名 max_context_length）。
        assert "max_context_length" in report.message

    @pytest.mark.parametrize(
        ("text", "missing"),
        [
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [chat]\n      max_input_tokens: 2147483648\n",
                ("max_context_length", "max_output_tokens"),
                id="input-at-the-placeholder",
            ),
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [chat]\n"
                "      max_input_tokens: \"2147483648\"\n",
                ("max_context_length", "max_output_tokens"),
                id="quoted-input-at-the-placeholder",
            ),
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [chat]\n      default_params:\n"
                "        max_tokens: 2147483648\n",
                ("max_context_length", "max_input_tokens", "max_output_tokens"),
                id="default-max-tokens-at-the-placeholder",
            ),
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [embed]\n      max_input_tokens: 2147483649\n",
                ("max_context_length", "max_output_tokens"),
                id="input-over-the-placeholder-embed-only",
            ),
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [chat]\n      max_output_tokens: 2147483648\n",
                ("max_context_length", "max_input_tokens"),
                id="output-at-the-placeholder",
            ),
        ],
    )
    async def test_judge_back_fill_asks_when_the_numbers_only_fit_above_the_placeholder(
        self, tmp_path: Path, text: str, missing: tuple[str, ...]
    ) -> None:
        """数值只容于占位数之上的上下文：照常放行进入问询（上下文取较大者不误拒）。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(text, config_path=tmp_path / "config.yaml", label="probe")
        assert report.ok is True
        assert [gap.missing for gap in report.gaps] == [missing]

    async def test_judge_back_fill_reads_a_default_params_model_instance(
        self, tmp_path: Path
    ) -> None:
        """default_params 已是 ChatRequestParams 实例：候选照读（公开裁决与注册表同面）。"""
        from packages.harness.config.wizard_limits import judge_back_fill
        from packages.harness.llm.llm_models import ChatRequestParams

        data = {
            "llm": {
                "models": [
                    {
                        "name": "probe",
                        "base_url": "http://p/v1",
                        "model": "mp",
                        "roles": ["chat"],
                        "default_params": ChatRequestParams(max_tokens=500),
                    }
                ]
            }
        }
        report = judge_back_fill(data, config_path=tmp_path / "config.yaml")
        assert report.ok is True
        assert [gap.missing for gap in report.gaps] == [
            ("max_context_length", "max_input_tokens", "max_output_tokens")
        ]

    @pytest.mark.parametrize(
        ("text", "missing"),
        [
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [embed]\n      max_context_length: 1\n",
                ("max_input_tokens", "max_output_tokens"),
                id="embed-only-context-one",
            ),
            pytest.param(
                "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n"
                "      model: mp\n      roles: [chat]\n      default_params:\n"
                "        max_tokens: 500\n",
                ("max_context_length", "max_input_tokens", "max_output_tokens"),
                id="default-max-tokens-respected",
            ),
        ],
    )
    async def test_judge_back_fill_still_asks_when_a_fill_fits(
        self, tmp_path: Path, text: str, missing: tuple[str, ...]
    ) -> None:
        """存在被接受的候选拷贝的缺口条目：照常放行进入问询（候选搜索不误拒）。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(text, config_path=tmp_path / "config.yaml", label="probe")
        assert report.ok is True
        assert [gap.missing for gap in report.gaps] == [missing]

    async def test_judge_back_fill_refuses_a_present_invalid_limit(self, tmp_path: Path) -> None:
        """已有的能力值非法（回填不会问它）：首问前拒绝，不进入问询。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(
            "llm:\n  models:\n    - name: probe\n      base_url: http://p/v1\n      model: mp\n"
            "      roles: [chat]\n      max_context_length: 0\n",
            config_path=tmp_path / "config.yaml",
            label="probe",
        )
        assert report.ok is False
        assert [gap.missing for gap in report.gaps] == [("max_input_tokens", "max_output_tokens")]
        assert "max_context_length" in report.message

    async def test_judge_back_fill_refuses_a_credentials_base_url(self, tmp_path: Path) -> None:
        """条目携带凭据 base_url 的文本裁决为拒绝，消息点名条目且不回显凭据。"""
        from packages.harness.config.wizard_limits import judge_back_fill_text

        report = judge_back_fill_text(
            "llm:\n  models:\n    - name: cred-entry\n"
            "      base_url: https://alice:s3cret@example.com/v1\n"
            "      model: mp\n      roles: [chat]\n"
            "      max_context_length: 131072\n      max_input_tokens: 122880\n"
            "      max_output_tokens: 8192\n",
            config_path=tmp_path / "config.yaml",
            label="probe",
        )
        assert report.ok is False
        assert "cred-entry" in report.message
        assert "userinfo" in report.message
        assert "alice" not in report.message
        assert "s3cret" not in report.message

    @pytest.mark.parametrize(
        ("dry_run", "non_interactive"),
        [
            pytest.param(True, False, id="dry-run"),
            pytest.param(False, True, id="non-interactive"),
        ],
    )
    async def test_dry_run_and_non_interactive_refuse_an_unfixable_entry(
        self,
        tmp_path: Path,
        dry_run: bool,
        non_interactive: bool,
    ) -> None:
        """三种模式共用同一裁决：dry-run 与非交互同样被无名缺口条目拦下（探测与读取零调用）。"""

        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n  models:\n    - base_url: http://a/v1\n      model: ma\n      roles: [chat]\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        probe_calls: list[list[CatalogTarget]] = []

        def _counting_probe(targets: list[CatalogTarget]) -> list[CatalogProbe]:
            probe_calls.append(list(targets))
            return [
                CatalogProbe(None, CatalogOutcome.NOT_REPORTED, "") for _target in targets
            ]

        _read, prompts = _recording_input()
        # 参照：交互模式在同一文件上首问之前被裁决拦下，其消息即裁决消息。
        reference = back_fill_model_limits(
            config, non_interactive=False, input_fn=_read, answers={}, probe=_counting_probe
        )
        report = back_fill_model_limits(
            config,
            non_interactive=non_interactive,
            dry_run=dry_run,
            input_fn=_read,
            answers={},
            probe=_counting_probe,
        )
        assert reference.ok is False
        assert reference.gaps[0].describe() in reference.message
        assert report.ok is False
        assert report.written is False
        assert report.message == reference.message
        assert probe_calls == []
        assert prompts == []
        assert config.read_bytes() == original_bytes

    async def test_back_fill_writes_the_limits_and_keeps_a_backup(self, tmp_path: Path) -> None:
        """注入应答回填两个条目：文件补齐、其余键值不变、.bak 字节等于写前。"""
        import yaml as yaml_lib

        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = _config_missing_limits(tmp_path)
        original_bytes = config.read_bytes()
        original_doc = yaml_lib.safe_load(original_bytes.decode("utf-8"))

        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={**_A_LIMITS, **_B_LIMITS},
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        after = yaml_lib.safe_load(config.read_text(encoding="utf-8"))
        entry_a = after["llm"]["models"][0]
        assert (entry_a["max_context_length"], entry_a["max_input_tokens"], entry_a["max_output_tokens"]) == (131072, 122880, 8192)
        entry_b = after["llm"]["models"][1]
        assert entry_b["max_input_tokens"] == 8192
        assert entry_b["max_output_tokens"] == 0
        # 其余键与值保持（逐条目剔除补齐键后与原档一致）。
        entry_a_filled = {k: v for k, v in entry_a.items() if k not in ("max_context_length", "max_input_tokens", "max_output_tokens")}
        assert entry_a_filled == dict(original_doc["llm"]["models"][0].items())
        entry_b_filled = {k: v for k, v in entry_b.items() if k not in ("max_input_tokens", "max_output_tokens")}
        assert entry_b_filled == dict(original_doc["llm"]["models"][1].items())
        backup = tmp_path / "config.yaml.bak"
        assert backup.is_file()
        assert backup.read_bytes() == original_bytes

    async def test_back_fill_without_gaps_leaves_the_file_untouched(self, tmp_path: Path) -> None:
        """全部条目完整：ok 成立、未写盘、无 .bak、字节不变。"""
        import yaml as yaml_lib

        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        complete = (
            "llm:\n"
            "  models:\n"
            "    - name: main-a\n"
            "      base_url: http://a/v1\n"
            "      model: ma\n"
            "      max_context_length: 131072\n"
            "      max_input_tokens: 122880\n"
            "      max_output_tokens: 8192\n"
            "      roles: [chat]\n"
        )
        config.write_text(complete, encoding="utf-8")
        original_bytes = config.read_bytes()
        report = back_fill_model_limits(config, non_interactive=False, dry_run=False, answers={})
        assert report.ok is True
        assert report.written is False
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()
        assert yaml_lib.safe_load(config.read_text(encoding="utf-8"))["llm"]["models"][0]["max_context_length"] == 131072

    async def test_back_fill_non_interactive_with_gaps_fails_loud(self, tmp_path: Path) -> None:
        """非交互 + 缺项：失败、不写盘、消息点名条目、零问询。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = _config_missing_limits(tmp_path)
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config, non_interactive=True, dry_run=False, input_fn=_read
        )
        assert report.ok is False
        assert report.written is False
        assert "main-a" in report.message
        assert "main-b" in report.message
        assert prompts == []
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_refuses_a_chat_entry_at_the_compose_floor(
        self, tmp_path: Path
    ) -> None:
        """R2：承接 chat 的条目已有 max_input_tokens 恰在组装地板——裁决拒绝（消息点名条目与地板，零问询、不写盘）。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits
        from packages.harness.llm.limits import chat_compose_floor

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: floor-guard\n"
            "      base_url: http://f/v1\n"
            "      model: mf\n"
            "      roles: [chat]\n"
            "      max_context_length: 131072\n"
            f"      max_input_tokens: {chat_compose_floor()}\n"
            "      max_output_tokens: 8192\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={},
        )
        assert report.ok is False
        assert report.written is False
        assert "floor-guard" in report.message
        assert str(chat_compose_floor()) in report.message
        assert prompts == []
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_dry_run_reports_and_writes_nothing(self, tmp_path: Path) -> None:
        """dry-run：ok 成立、缺口清单入报告、零问询、文件不动、无 .bak。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = _config_missing_limits(tmp_path)
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config, non_interactive=False, dry_run=True, input_fn=_read
        )
        assert report.ok is True
        assert report.written is False
        assert [gap.name for gap in report.gaps] == ["main-a", "main-b"]
        assert prompts == []
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_reasks_a_non_integer_then_aborts(self, tmp_path: Path) -> None:
        """注入应答给非整数：该字段恰好问三次后中止，文件不动、无 .bak。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: night\n"
            "      base_url: http://n/v1\n"
            "      model: mn\n"
            "      max_input_tokens: 16384\n"
            "      max_output_tokens: 1024\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={"night.max_context_length": "abc"},
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        context_prompts = [p for p in prompts if "max_context_length" in p]
        assert len(context_prompts) == 3
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_reasks_an_inconsistent_entry_then_aborts(self, tmp_path: Path) -> None:
        """注入应答 I + O > C：整条目问三轮校验三轮后中止，文件不动。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = _config_missing_limits(tmp_path)
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={
                "main-a.max_context_length": "10",
                "main-a.max_input_tokens": "7",
                "main-a.max_output_tokens": "5",
            },
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        context_prompts = [p for p in prompts if "main-a" in p and "max_context_length" in p]
        assert len(context_prompts) == 3
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_refuses_a_padded_binding_to_a_kept_zero_output_twin(
        self, tmp_path: Path
    ) -> None:
        """带空白的绑定所指的名字最后由保留的零输出条目承载：首问前拒绝（与加载器同形裁决）。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        _PROBE_TARGETS.clear()
        config = tmp_path / "config.yaml"
        config.write_text(_padded_binding_config(gap_first=True), encoding="utf-8")
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers=_DUP_LIMIT_ANSWERS,
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        assert "[('chat', 'dup')]" in report.message
        assert _PROBE_TARGETS == []
        assert prompts == []
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_fills_a_gap_entry_named_by_a_padded_binding(
        self, tmp_path: Path
    ) -> None:
        """带空白的绑定所指的名字最后由缺口条目承载：拷贝内改指空名放行，补齐后绑定成立并写盘。"""
        import yaml as yaml_lib

        from packages.harness.config.wizard_limits import back_fill_model_limits

        _PROBE_TARGETS.clear()
        config = tmp_path / "config.yaml"
        config.write_text(_padded_binding_config(gap_first=False), encoding="utf-8")
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers=_DUP_LIMIT_ANSWERS,
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        assert len(_PROBE_TARGETS) == 1
        assert [target.model for target in _PROBE_TARGETS[0]] == ["md"]
        assert len(prompts) == 3
        after = yaml_lib.safe_load(config.read_text(encoding="utf-8"))
        assert [entry["max_output_tokens"] for entry in after["llm"]["models"]] == [0, 8192]
        assert after["llm"]["role_bindings"] == {"chat": " dup "}

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param("- just\n- a\n- list\n", id="top-list"),
            pytest.param("llm: [1, 2]\n", id="llm-not-map"),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: over\n"
                "      base_url: http://o/v1\n"
                "      model: mo\n"
                "      max_context_length: 9\n"
                "      max_input_tokens: 5\n"
                "      max_output_tokens: 5\n"
                "      roles: [chat]\n",
                id="sum-over",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: alien\n"
                "      base_url: http://a/v1\n"
                "      model: ma\n"
                "      max_context_length: 8192\n"
                "      max_input_tokens: 8192\n"
                "      max_output_tokens: 1024\n"
                "      roles: [vip]\n",
                id="unknown-role",
            ),
        ],
    )
    async def test_back_fill_rejects_a_file_the_loader_rejects(
        self, tmp_path: Path, content: str
    ) -> None:
        """无缺项但加载器拒绝的既有文件（四形态）：失败返回、不写盘、无 .bak、字节不变。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(content, encoding="utf-8")
        original_bytes = config.read_bytes()
        report = back_fill_model_limits(
            config, non_interactive=False, dry_run=False, answers={}
        )
        assert report.ok is False
        assert report.written is False
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_reports_malformed_yaml_cleanly(self, tmp_path: Path) -> None:
        """YAML 语法错误：干净失败返回（不抛裸异常）、文件字节不变。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text("llm: [unclosed", encoding="utf-8")
        original_bytes = config.read_bytes()
        report = back_fill_model_limits(
            config, non_interactive=False, dry_run=False, answers={}
        )
        assert report.ok is False
        assert report.written is False
        assert config.read_bytes() == original_bytes

    async def test_back_fill_yaml_error_reported_by_place_not_the_line(
        self, tmp_path: Path
    ) -> None:
        """Y6：引号未闭合——报告以位置渲染，密钥与出错行不入消息；文件字节不变。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(_T60_SHAPE_A_TEXT, encoding="utf-8")
        original_bytes = config.read_bytes()
        report = back_fill_model_limits(
            config, non_interactive=False, dry_run=False, answers={}
        )
        assert report.ok is False
        assert report.written is False
        assert config.read_bytes() == original_bytes
        assert report.message.startswith(_T60_UNPARSEABLE_REPORT_PREFIX)
        assert "line 5, column 16" in report.message
        assert "sk-live-SECRET1234567890" not in report.message
        assert "api_key" not in report.message

    async def test_back_fill_rejects_a_file_still_invalid_after_the_fill(
        self, tmp_path: Path
    ) -> None:
        """缺口条目补齐后整段再经加载器校验：补齐的条目经角色绑定构成容器级违规 → 失败返回、不写盘。

        缺口条目缺项时不构成容器级违规（绑定指向缺失名按未绑定处理）——
        缺口之外的预检放行、逐项问询补齐后，整段校验才拒绝该文件。
        """
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: gap\n"
            "      base_url: http://g/v1\n"
            "      model: mg\n"
            "      roles: [embed]\n"
            "  role_bindings:\n"
            "    chat: gap\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={
                "gap.max_context_length": "8192",
                "gap.max_input_tokens": "8192",
                "gap.max_output_tokens": "0",
            },
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - base_url: http://a/v1\n"
                "      model: ma\n"
                "      roles: [chat]\n",
                id="nameless",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: alien\n"
                "      base_url: http://a/v1\n"
                "      model: ma\n"
                "      roles: [vip]\n",
                id="unknown-role",
            ),
        ],
    )
    async def test_back_fill_aborts_at_once_on_an_unfixable_entry(
        self, tmp_path: Path, content: str
    ) -> None:
        """不可修复的缺口条目（无名 / 角色非法）：预检即中止、零问询、文件不动。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(content, encoding="utf-8")
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config, non_interactive=False, dry_run=False, input_fn=_read, answers={}
        )
        assert report.ok is False
        assert report.written is False
        assert prompts == []
        assert config.read_bytes() == original_bytes

    async def test_back_fill_refuses_a_fallback_entry_with_an_unknown_role(
        self, tmp_path: Path
    ) -> None:
        """回退链条目角色非法（能力字段之外的缺陷）：预检即中止——零问询、不写盘。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  multimodal_fallback:\n"
            "    local:\n"
            "      name: bad-role\n"
            "      base_url: http://l/v1\n"
            "      model: ml\n"
            "      roles: [boss]\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={
                "bad-role.max_context_length": "8192",
                "bad-role.max_input_tokens": "7168",
                "bad-role.max_output_tokens": "1024",
            },
        )
        assert report.ok is False
        assert report.written is False
        assert prompts == []
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_reasks_only_the_bad_key(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """单字段非整数就地重询：坏键恰好问两次、其余键各一次，成功写盘；查证提示恰好打印一次。"""
        from packages.harness.config.wizard_limits import _LOOKUP_HINT, back_fill_model_limits

        config = _config_missing_limits(tmp_path)
        _read, prompts = _recording_input()

        class _SequencedAnswers(dict):
            """同键按序出队的注入应答字典（重询路径驱动——坏值后接好值）。"""

            def __init__(self, base: dict[str, str], sequences: dict[str, list[str]]) -> None:
                super().__init__(base)
                self._sequences = sequences

            def get(self, key, default=None):
                queue = self._sequences.get(key)
                if queue:
                    return queue.pop(0)
                return super().get(key, default)

        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers=_SequencedAnswers(
                {
                    "main-a.max_input_tokens": "122880",
                    "main-a.max_output_tokens": "8192",
                    "main-b.max_context_length": "8192",
                    "main-b.max_input_tokens": "8192",
                    "main-b.max_output_tokens": "0",
                },
                {"main-a.max_context_length": ["abc", "131072"]},
            ),
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        context_prompts = [p for p in prompts if "main-a" in p and "max_context_length" in p]
        assert len(context_prompts) == 2
        assert len([p for p in prompts if "main-a" in p and "max_input_tokens" in p]) == 1
        assert len([p for p in prompts if "main-a" in p and "max_output_tokens" in p]) == 1
        assert len([p for p in prompts if "main-b" in p]) == 2
        assert capsys.readouterr().out.count(_LOOKUP_HINT) == 1
        doc = yaml.safe_load(config.read_text(encoding="utf-8"))
        entry_a = doc["llm"]["models"][0]
        assert (
            entry_a["max_context_length"],
            entry_a["max_input_tokens"],
            entry_a["max_output_tokens"],
        ) == (131072, 122880, 8192)

    async def test_back_fill_still_reasks_a_fixable_inconsistent_entry(
        self, tmp_path: Path
    ) -> None:
        """可修复的不一致（单缺键触发和式规则）：整条目问三轮后中止，文件不动。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: night\n"
            "      base_url: http://n/v1\n"
            "      model: mn\n"
            "      max_input_tokens: 16384\n"
            "      max_output_tokens: 1024\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={"night.max_context_length": "10000"},
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        context_prompts = [p for p in prompts if "max_context_length" in p]
        assert len(context_prompts) == 3
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_leaves_no_temporary_file(self, tmp_path: Path) -> None:
        """成功回填后目录恰好只有 config.yaml 与 config.yaml.bak（无临时残留）。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = _config_missing_limits(tmp_path)
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={**_A_LIMITS, **_B_LIMITS},
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        assert sorted(path.name for path in tmp_path.iterdir()) == [
            "config.yaml",
            "config.yaml.bak",
        ]

    @pytest.mark.parametrize(
        ("content", "answers", "expected_markers", "expect_source_path"),
        [
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: alien\n"
                "      base_url: http://a/v1\n"
                "      model: ma\n"
                "      max_context_length: 8192\n"
                "      max_input_tokens: 8192\n"
                "      max_output_tokens: 1024\n"
                "      roles: [vip]\n",
                {},
                ("alien", "vip"),
                False,
                id="no-gaps-unknown-role",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: ok\n"
                "      base_url: http://k/v1\n"
                "      model: mk\n"
                "      max_context_length: 8192\n"
                "      max_input_tokens: 7168\n"
                "      max_output_tokens: 1024\n"
                "    - name: over\n"
                "      base_url: http://o/v1\n"
                "      model: mo\n"
                "      max_context_length: 9\n"
                "      max_input_tokens: 5\n"
                "      max_output_tokens: 5\n"
                "    - name: gap\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n",
                {
                    "gap.max_context_length": "8192",
                    "gap.max_input_tokens": "7168",
                    "gap.max_output_tokens": "1024",
                },
                ("over", "#1"),
                False,
                id="outside-fault-index",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: alien\n"
                "      base_url: http://a/v1\n"
                "      model: ma\n"
                "      roles: [vip]\n",
                {},
                ("alien", "vip"),
                False,
                id="pre-check-unknown-role",
            ),
            pytest.param(
                "llm:\n"
                "  models: []\n"
                "  multimodal_fallback:\n"
                "    local:\n"
                "      name: fb\n"
                "      base_url: http://fb/v1\n"
                "      model: mfb\n"
                "      max_context_length: 9\n"
                "      max_input_tokens: 7168\n"
                "      max_output_tokens: 1024\n",
                {},
                ("local", "max_context_length"),
                False,
                id="fallback-rendering",
            ),
            pytest.param(
                "- just\n- a\n- list\n",
                {},
                ("顶层结构非 mapping（实际 list）", "配置解析失败"),
                True,
                id="read-site-source-path",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: ok\n"
                "      base_url: http://o/v1\n"
                "      model: mo\n"
                "      max_context_length: 8192\n"
                "      max_input_tokens: 7168\n"
                "      max_output_tokens: 1024\n"
                "    - not-a-mapping\n",
                {},
                ("index=1", "模型条目必须是 mapping"),
                False,
                id="non-mapping-member",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: ros\n"
                "      base_url: http://r/v1\n"
                "      model: mr\n"
                "      max_context_length: 8192\n"
                "      max_input_tokens: 7168\n"
                "      max_output_tokens: 1024\n"
                "      roles: chat\n",
                {},
                ("roles 必须是列表", "entry=ros"),
                False,
                id="structural-reason",
            ),
        ],
    )
    async def test_back_fill_message_names_the_offending_entry_and_role(
        self,
        tmp_path: Path,
        content: str,
        answers: dict[str, str],
        expected_markers: tuple[str, ...],
        expect_source_path: bool,
    ) -> None:
        """拒绝报告携带写定的拒绝消息：条目名 / 角色名 / 位置序号 / 规则句 / 来源路径进 message（非裸码）。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(content, encoding="utf-8")
        report = back_fill_model_limits(
            config, non_interactive=False, dry_run=False, answers=answers
        )
        assert report.ok is False
        for marker in expected_markers:
            assert marker in report.message
        if expect_source_path:
            assert str(config) in report.message

    @pytest.mark.parametrize(
        ("concurrency_raw", "expected_marker"),
        [
            pytest.param("four", "concurrency: Input should be a valid integer", id="concurrency-string"),
            pytest.param("[4]", "concurrency: Input should be a valid integer", id="concurrency-list"),
        ],
    )
    async def test_back_fill_aborts_at_once_on_a_gap_entry_that_cannot_be_parsed(
        self, tmp_path: Path, concurrency_raw: str, expected_marker: str
    ) -> None:
        """缺口条目 concurrency 不可解析（字符串 / 列表）：预检即中止——零问询、字节不变。

        中止原因指向字段：concurrency 由条目模型按声明类型裁决（不再是
        解析器自身的裸异常），位置在能力字段之外即不可修复。
        """
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: bad-conc\n"
            "      base_url: http://c/v1\n"
            "      model: mc\n"
            f"      concurrency: {concurrency_raw}\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config, non_interactive=False, dry_run=False, input_fn=_read, answers={}
        )
        assert report.ok is False
        assert report.written is False
        assert prompts == []
        assert expected_marker in report.message
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: blank-url\n"
                '      base_url: ""\n'
                "      model: mb\n"
                "      roles: [chat]\n",
                id="models-blank-base-url",
            ),
            pytest.param(
                "llm:\n"
                "  multimodal_fallback:\n"
                "    local:\n"
                "      name: blank-url-fb\n"
                '      base_url: ""\n'
                "      model: mf\n",
                id="fallback-blank-base-url",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: bad-params\n"
                "      base_url: http://p/v1\n"
                "      model: mp\n"
                "      default_params: 5\n"
                "      roles: [chat]\n",
                id="models-bad-default-params",
            ),
        ],
    )
    async def test_back_fill_aborts_at_once_on_a_gap_entry_with_a_non_limit_fault(
        self, tmp_path: Path, content: str
    ) -> None:
        """缺口条目能力字段之外的缺陷（base_url 留空 / 条目级参数形态非契约）：预检即中止——零问询、字节不变。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(content, encoding="utf-8")
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config, non_interactive=False, dry_run=False, input_fn=_read, answers={}
        )
        assert report.ok is False
        assert report.written is False
        assert prompts == []
        assert "https://" not in report.message
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_refuses_the_whole_file_before_any_question(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """全部缺口条目在首问前一遍预检：第二条不可修复时零提问、不打印查证提示、文件不动。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: fine\n"
            "      base_url: http://f/v1\n"
            "      model: mf\n"
            "    - name: alien\n"
            "      base_url: http://a/v1\n"
            "      model: ma\n"
            "      roles: [vip]\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config, non_interactive=False, dry_run=False, input_fn=_read, answers={}
        )
        assert report.ok is False
        assert report.written is False
        assert prompts == []
        assert capsys.readouterr().out == ""
        assert config.read_bytes() == original_bytes

    async def test_back_fill_reports_a_write_failure_and_leaves_no_temp_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """os.replace 注入 OSError：失败报告返回——原文件与旧备份字节不变、无临时残留、换名恰好一次。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = _config_missing_limits(tmp_path)
        original_bytes = config.read_bytes()
        backup = tmp_path / "config.yaml.bak"
        backup.write_bytes(b"sentinel-backup-bytes")
        replace_calls: list[tuple[object, object]] = []

        def raise_replace(src: object, dst: object) -> None:
            replace_calls.append((src, dst))
            raise OSError("forced replace failure")

        monkeypatch.setattr(os, "replace", raise_replace)
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={**_A_LIMITS, **_B_LIMITS},
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        assert len(replace_calls) == 1
        assert config.read_bytes() == original_bytes
        assert backup.read_bytes() == b"sentinel-backup-bytes"
        assert list(tmp_path.glob("config.yaml.tmp-*")) == []
        assert list(tmp_path.glob("config.yaml.bak.tmp-*")) == []

    async def test_back_fill_cleans_its_temp_file_when_the_final_replace_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """备份换名放行、最终换名注入 OSError：失败报告返回——原文件不动、无临时残留。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = _config_missing_limits(tmp_path)
        original_bytes = config.read_bytes()
        real_replace = os.replace
        replace_calls: list[tuple[object, object]] = []

        def fail_second_replace(src: object, dst: object) -> None:
            replace_calls.append((src, dst))
            if len(replace_calls) == 1:
                real_replace(src, dst)
                return
            raise OSError("forced replace failure")

        monkeypatch.setattr(os, "replace", fail_second_replace)
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={**_A_LIMITS, **_B_LIMITS},
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        assert len(replace_calls) == 2
        assert config.read_bytes() == original_bytes
        assert list(tmp_path.glob("config.yaml.tmp-*")) == []
        assert list(tmp_path.glob("config.yaml.bak.tmp-*")) == []

    async def test_back_fill_keeps_an_older_backup_when_the_temp_write_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """临时写失败（os.fsync 注入 OSError）：旧 .bak 哨兵字节原样保留、原文件不动、无临时残留、fsync 恰好一次。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = _config_missing_limits(tmp_path)
        original_bytes = config.read_bytes()
        backup = tmp_path / "config.yaml.bak"
        backup.write_bytes(b"sentinel-backup-bytes")
        fsync_calls: list[int] = []

        def raise_fsync(fd: int) -> None:
            fsync_calls.append(fd)
            raise OSError("forced fsync failure")

        monkeypatch.setattr(os, "fsync", raise_fsync)
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={**_A_LIMITS, **_B_LIMITS},
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        assert len(fsync_calls) == 1
        assert config.read_bytes() == original_bytes
        assert backup.read_bytes() == b"sentinel-backup-bytes"
        assert list(tmp_path.glob("config.yaml.tmp-*")) == []
        assert list(tmp_path.glob("config.yaml.bak.tmp-*")) == []

    async def test_back_fill_offers_the_reported_context_length_and_enter_accepts_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """端点报告 32768 且上下文应答为空串：预填值写入、探测目标携带条目端点与解析密钥。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: solo\n"
            "      base_url: http://solo/v1\n"
            "      model: sm\n"
            "      api_key_env: BACK_FILL_ENTRY_KEY\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        monkeypatch.setenv("BACK_FILL_ENTRY_KEY", "sk-back-fill-entry")
        _PROBE_TARGETS.clear()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={
                "solo.max_context_length": "",
                "solo.max_input_tokens": "24576",
                "solo.max_output_tokens": "8192",
            },
            probe=_reports(32768),
        )
        assert report.ok is True
        assert report.written is True
        doc = yaml.safe_load(config.read_text(encoding="utf-8"))
        entry = doc["llm"]["models"][0]
        assert (
            entry["max_context_length"],
            entry["max_input_tokens"],
            entry["max_output_tokens"],
        ) == (32768, 24576, 8192)
        assert len(_PROBE_TARGETS) == 1
        given = _PROBE_TARGETS[0]
        assert len(given) == 1
        assert given[0].base_url == "http://solo/v1"
        assert given[0].model == "sm"
        assert given[0].api_key == "sk-back-fill-entry"
        context_prompts = [p for p in prompts if "max_context_length" in p]
        assert "32768" in context_prompts[0]

    async def test_back_fill_keeps_a_typed_value_over_the_prefill(
        self, tmp_path: Path
    ) -> None:
        """端点报告 32768 而应答键入 65536：写入键入值而非预填值。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: solo\n"
            "      base_url: http://solo/v1\n"
            "      model: sm\n"
            "      max_input_tokens: 24576\n"
            "      max_output_tokens: 8192\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={"solo.max_context_length": "65536"},
            probe=_reports(32768),
        )
        assert report.ok is True
        assert report.written is True
        doc = yaml.safe_load(config.read_text(encoding="utf-8"))
        assert doc["llm"]["models"][0]["max_context_length"] == 65536

    async def test_back_fill_asks_plainly_when_the_endpoint_does_not_report(
        self, tmp_path: Path
    ) -> None:
        """端点未报告：上下文字段恰好问一次、键入 32768 写入（无预填值提供）。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: night\n"
            "      base_url: http://n/v1\n"
            "      model: mn\n"
            "      max_input_tokens: 16384\n"
            "      max_output_tokens: 1024\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={"night.max_context_length": "32768"},
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        doc = yaml.safe_load(config.read_text(encoding="utf-8"))
        assert doc["llm"]["models"][0]["max_context_length"] == 32768
        context_prompts = [p for p in prompts if "max_context_length" in p]
        assert len(context_prompts) == 1

    async def test_back_fill_probes_once_per_gap_entry_before_the_first_prompt(
        self, tmp_path: Path
    ) -> None:
        """两个缺口条目：探测先于一切问询、一次调用按发现序携带两个目标。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: main-a\n"
            "      base_url: http://a/v1\n"
            "      model: ma\n"
            "      roles: [chat]\n"
            "    - name: main-b\n"
            "      base_url: http://b/v1\n"
            "      model: mb\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        events: list[str] = []
        _PROBE_TARGETS.clear()

        def _event_probe(targets: list[CatalogTarget]) -> list[CatalogProbe]:
            events.append(f"probe:{len(targets)}")
            _PROBE_TARGETS.append(list(targets))
            return [
                CatalogProbe(32768, CatalogOutcome.REPORTED, "") for _target in targets
            ]

        def _read(prompt: str) -> str:
            events.append("prompt")
            return ""

        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={
                "main-a.max_context_length": "",
                "main-a.max_input_tokens": "24576",
                "main-a.max_output_tokens": "8192",
                "main-b.max_context_length": "",
                "main-b.max_input_tokens": "24576",
                "main-b.max_output_tokens": "8192",
            },
            probe=_event_probe,
        )
        assert report.ok is True
        assert report.written is True
        assert events[0] == "probe:2"
        assert all(event == "prompt" for event in events[1:])
        assert [target.model for target in _PROBE_TARGETS[0]] == ["ma", "mb"]

    @pytest.mark.parametrize(
        ("dry_run", "non_interactive"),
        [
            pytest.param(True, False, id="dry-run"),
            pytest.param(False, True, id="non-interactive"),
        ],
    )
    async def test_back_fill_makes_no_query_in_a_dry_run_or_in_the_non_interactive_mode(
        self, tmp_path: Path, dry_run: bool, non_interactive: bool
    ) -> None:
        """dry-run 与非交互模式：有缺口也不发起端点查询（探测零调用）。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: solo\n"
            "      base_url: http://solo/v1\n"
            "      model: sm\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        _PROBE_TARGETS.clear()
        report = back_fill_model_limits(
            config,
            non_interactive=non_interactive,
            dry_run=dry_run,
            probe=_no_report,
        )
        assert _PROBE_TARGETS == []
        if dry_run:
            assert report.ok is True
        else:
            assert report.ok is False

    async def test_back_fill_prints_one_probe_line_per_gap_entry_without_the_key(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """逐条目查证结果行：报告数值与状态码可见、密钥明文不出现在任何输出。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        monkeypatch.setenv("BACK_FILL_ENTRY_KEY", "sk-test-secret-123")
        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: pri\n"
            "      base_url: http://pri/v1\n"
            "      model: sp\n"
            "      api_key_env: BACK_FILL_ENTRY_KEY\n"
            "      roles: [chat]\n"
            "    - name: sec\n"
            "      base_url: http://sec/v1\n"
            "      model: sc\n"
            "      api_key_env: BACK_FILL_ENTRY_KEY\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        probe = _reporting_mixed(
            {
                "sp": CatalogProbe(32768, CatalogOutcome.REPORTED, ""),
                "sc": CatalogProbe(None, CatalogOutcome.HTTP_ERROR, "HTTP 401"),
            }
        )
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={
                "pri.max_context_length": "",
                "pri.max_input_tokens": "24576",
                "pri.max_output_tokens": "8192",
                "sec.max_context_length": "32768",
                "sec.max_input_tokens": "16384",
                "sec.max_output_tokens": "2048",
            },
            probe=probe,
        )
        assert report.ok is True
        assert report.written is True
        out = capsys.readouterr().out
        assert "32768" in out
        assert "401" in out
        assert "sk-test-secret-123" not in out

    async def test_back_fill_is_not_stopped_by_a_raising_probe(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """探测通道抛异常：整轮按未报告降级、问询照常、写盘成功且留降级行。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: solo\n"
            "      base_url: http://solo/v1\n"
            "      model: sm\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )

        def _raising_probe(targets: list[CatalogTarget]) -> list[CatalogProbe]:
            _PROBE_TARGETS.append(list(targets))
            raise RuntimeError("forced probe failure")

        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={
                "solo.max_context_length": "131072",
                "solo.max_input_tokens": "122880",
                "solo.max_output_tokens": "8192",
            },
            probe=_raising_probe,
        )
        assert report.ok is True
        assert report.written is True
        doc = yaml.safe_load(config.read_text(encoding="utf-8"))
        entry = doc["llm"]["models"][0]
        assert (
            entry["max_context_length"],
            entry["max_input_tokens"],
            entry["max_output_tokens"],
        ) == (131072, 122880, 8192)
        assert "RuntimeError" in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("content", "markers"),
        [
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - not-a-mapping\n"
                "    - name: gap\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n",
                ("index=0", "模型条目必须是 mapping"),
                id="non-mapping-member",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: alien\n"
                "      base_url: http://a/v1\n"
                "      model: ma\n"
                "      max_context_length: 8192\n"
                "      max_input_tokens: 8192\n"
                "      max_output_tokens: 1024\n"
                "      roles: [vip]\n"
                "    - name: gap\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n",
                ("alien", "vip"),
                id="unknown-role",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: over\n"
                "      base_url: http://o/v1\n"
                "      model: mo\n"
                "      max_context_length: 9\n"
                "      max_input_tokens: 5\n"
                "      max_output_tokens: 5\n"
                "    - name: gap\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n",
                ("over",),
                id="sum-over",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: gap\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n"
                "  role_bindings: [chat]\n",
                ("role_bindings",),
                id="bindings-not-mapping",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: gap\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n"
                "  route_policies: [bad]\n",
                ("RoutePolicyModel",),
                id="policy-member-shape",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: gap\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n"
                "  multimodal_fallback:\n"
                "    local:\n"
                "      name: fb\n"
                "      base_url: http://fb/v1\n"
                "      model: mfb\n"
                "      max_context_length: 8192\n"
                "      max_input_tokens: 8192\n"
                "      max_output_tokens: 0\n"
                "      roles: [embed]\n",
                ("fb",),
                id="fallback-zero-output",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: gap\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n"
                "  role_bindings:\n"
                "    vip: gap\n",
                ("vip",),
                id="binding-unknown-role-to-gap",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: dup\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n"
                "      roles: [chat]\n"
                "    - name: dup\n"
                "      base_url: http://d/v1\n"
                "      model: md\n"
                "      max_context_length: 8192\n"
                "      max_input_tokens: 7168\n"
                "      max_output_tokens: 0\n"
                "      roles: [embed]\n"
                "  role_bindings:\n"
                "    chat: dup\n",
                ("('chat', 'dup')",),
                id="duplicate-name-gap-first",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: fb\n"
                "      base_url: http://d/v1\n"
                "      model: md\n"
                "      max_context_length: 8192\n"
                "      max_input_tokens: 7168\n"
                "      max_output_tokens: 0\n"
                "      roles: [embed]\n"
                "  multimodal_fallback:\n"
                "    local:\n"
                "      name: fb\n"
                "      base_url: http://fb/v1\n"
                "      model: mfb\n"
                "  role_bindings:\n"
                "    look_at: fb\n",
                ("('look_at', 'fb')",),
                id="fallback-gap-shares-the-name",
            ),
        ],
    )
    async def test_back_fill_aborts_before_any_question_on_a_fault_outside_the_gap_entries(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        content: str,
        markers: tuple[str, ...],
    ) -> None:
        """缺口之外缺陷（九形态）：首问前中止——零问询零探测、文件与备份不动、消息携带加载器定位。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        _PROBE_TARGETS.clear()
        config = tmp_path / "config.yaml"
        config.write_text(content, encoding="utf-8")
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={},
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        assert prompts == []
        assert _PROBE_TARGETS == []
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()
        assert capsys.readouterr().out == ""
        for marker in markers:
            assert marker in report.message

    async def test_back_fill_dry_run_reports_a_fault_outside_the_gap_entries(
        self, tmp_path: Path
    ) -> None:
        """dry-run 同一裁决：缺口之外缺陷 → ok=False、同一原因、文件与备份不动。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        _PROBE_TARGETS.clear()
        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - not-a-mapping\n"
            "    - name: gap\n"
            "      base_url: http://g/v1\n"
            "      model: mg\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        report = back_fill_model_limits(
            config, non_interactive=False, dry_run=True, probe=_no_report
        )
        assert report.ok is False
        assert report.written is False
        assert "index=0" in report.message
        assert _PROBE_TARGETS == []
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_judges_the_rest_without_the_gap_entries(
        self, tmp_path: Path
    ) -> None:
        """绑定指向缺口条目不构成缺口之外缺陷：裁决放行、问询照常发生。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        _PROBE_TARGETS.clear()
        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: main\n"
            "      base_url: http://m/v1\n"
            "      model: mm\n"
            "      roles: [chat]\n"
            "    - name: side\n"
            "      base_url: http://s/v1\n"
            "      model: ms\n"
            "      max_context_length: 8192\n"
            "      max_input_tokens: 7168\n"
            "      max_output_tokens: 1024\n"
            "  role_bindings:\n"
            "    chat: main\n",
            encoding="utf-8",
        )
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={
                "main.max_context_length": "32768",
                "main.max_input_tokens": "16384",
                "main.max_output_tokens": "8192",
            },
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        assert len(_PROBE_TARGETS) == 1
        context_prompts = [p for p in prompts if "max_context_length" in p]
        assert len(context_prompts) == 1

    async def test_back_fill_sees_a_fault_in_a_complete_entry_beside_a_gap_entry(
        self, tmp_path: Path
    ) -> None:
        """缺口旁的完整条目和式违规：缺口之外裁决点名该条目、零问询零探测。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        _PROBE_TARGETS.clear()
        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: over\n"
            "      base_url: http://o/v1\n"
            "      model: mo\n"
            "      max_context_length: 9\n"
            "      max_input_tokens: 5\n"
            "      max_output_tokens: 5\n"
            "    - name: gap\n"
            "      base_url: http://g/v1\n"
            "      model: mg\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={},
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        assert prompts == []
        assert _PROBE_TARGETS == []
        assert "over" in report.message
        assert config.read_bytes() == original_bytes

    async def test_back_fill_asks_again_when_the_prefill_breaks_the_sum(
        self, tmp_path: Path
    ) -> None:
        """预填 32768 与键入 I/O 触发和式违规：整条目重询、第二轮预填再次提供、写盘。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: night\n"
            "      base_url: http://n/v1\n"
            "      model: mn\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        _read, prompts = _recording_input()

        class _SequencedAnswers(dict):
            """同键按序出队的注入应答字典（重询路径驱动——坏组合后接好组合）。"""

            def __init__(self, base: dict[str, str], sequences: dict[str, list[str]]) -> None:
                super().__init__(base)
                self._sequences = sequences

            def get(self, key, default=None):
                queue = self._sequences.get(key)
                if queue:
                    return queue.pop(0)
                return super().get(key, default)

        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers=_SequencedAnswers(
                {},
                {
                    "night.max_context_length": ["", ""],
                    "night.max_input_tokens": ["32768", "16384"],
                    "night.max_output_tokens": ["1024", "1024"],
                },
            ),
            probe=_reports(32768),
        )
        assert report.ok is True
        assert report.written is True
        doc = yaml.safe_load(config.read_text(encoding="utf-8"))
        entry = doc["llm"]["models"][0]
        assert (
            entry["max_context_length"],
            entry["max_input_tokens"],
            entry["max_output_tokens"],
        ) == (32768, 16384, 1024)
        context_prompts = [p for p in prompts if "max_context_length" in p]
        assert len(context_prompts) == 2
        assert "32768" in context_prompts[1]

    async def test_back_fill_reasks_an_empty_answer_when_nothing_is_reported(
        self, tmp_path: Path
    ) -> None:
        """端点未报告时空串应答按非整数处理：该字段问满三轮后中止、文件不动。

        条目只缺上下文长度，且取 1 / 1 / 0 的 embed 专用组合——任何被代入的
        正整数上下文长度都能通过条目校验，中止只能来自「空串不是整数」本身。
        """
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: night\n"
            "      base_url: http://n/v1\n"
            "      model: mn\n"
            "      max_input_tokens: 1\n"
            "      max_output_tokens: 0\n"
            "      roles: [embed]\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={"night.max_context_length": ""},
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        context_prompts = [p for p in prompts if "max_context_length" in p]
        assert len(context_prompts) == 3
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_offers_the_prefill_only_for_the_context_length(
        self, tmp_path: Path
    ) -> None:
        """预填只服务上下文长度：缺输出上限的条目空串应答不取预填、问满三轮中止。

        输入上限取得足够大（16384，高于组装地板）——被误当作预填的 32768
        也能通过条目校验，中止只能来自「该字段没有预填」本身。
        """
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: solo\n"
            "      base_url: http://solo/v1\n"
            "      model: sm\n"
            "      max_context_length: 131072\n"
            "      max_input_tokens: 16384\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={"solo.max_output_tokens": ""},
            probe=_reports(32768),
        )
        assert report.ok is False
        assert report.written is False
        output_prompts = [p for p in prompts if "max_output_tokens" in p]
        assert len(output_prompts) == 3
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_accepts_a_whitespace_only_answer_as_enter(
        self, tmp_path: Path
    ) -> None:
        """交互模式纯空白应答等同回车：上下文长度采用预填 32768 写入。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: solo\n"
            "      base_url: http://solo/v1\n"
            "      model: sm\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )

        def _read(prompt: str) -> str:
            if "max_context_length" in prompt:
                return "   "
            if "max_input_tokens" in prompt:
                return "24576"
            return "8192"

        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            probe=_reports(32768),
        )
        assert report.ok is True
        assert report.written is True
        doc = yaml.safe_load(config.read_text(encoding="utf-8"))
        entry = doc["llm"]["models"][0]
        assert (
            entry["max_context_length"],
            entry["max_input_tokens"],
            entry["max_output_tokens"],
        ) == (32768, 24576, 8192)

    async def test_back_fill_aborts_when_an_injected_answer_is_absent(
        self, tmp_path: Path
    ) -> None:
        """注入应答缺席（空 answers）：端点报告预填亦不适用——一次问询后中止、文件不动。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: night\n"
            "      base_url: http://n/v1\n"
            "      model: mn\n"
            "      max_input_tokens: 16384\n"
            "      max_output_tokens: 1024\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={},
            probe=_reports(32768),
        )
        assert report.ok is False
        assert report.written is False
        context_prompts = [p for p in prompts if "max_context_length" in p]
        assert len(context_prompts) == 1
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_non_interactive_reports_a_fault_outside_the_gap_entries(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """非交互模式同一缺口之外裁决：非 mapping 成员在缺口条目之前——下标 0、探测零调用。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        _PROBE_TARGETS.clear()
        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - not-a-mapping\n"
            "    - name: gap\n"
            "      base_url: http://g/v1\n"
            "      model: mg\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()
        report = back_fill_model_limits(
            config, non_interactive=True, dry_run=False, probe=_no_report
        )
        assert report.ok is False
        assert report.written is False
        assert "index=0" in report.message
        assert _PROBE_TARGETS == []
        assert capsys.readouterr().out == ""
        assert config.read_bytes() == original_bytes

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - base_url: http://a/v1\n"
                "      model: ma\n"
                "      roles: [chat]\n",
                id="nameless",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: alien\n"
                "      base_url: http://a/v1\n"
                "      model: ma\n"
                "      roles: [vip]\n",
                id="unknown-role",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: params\n"
                "      base_url: http://a/v1\n"
                "      model: ma\n"
                "      default_params: 5\n",
                id="default-params-shape",
            ),
        ],
    )
    async def test_back_fill_makes_no_query_for_an_unfixable_entry(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        content: str,
    ) -> None:
        """不可修复的缺口条目在端点查询之前中止：探测与读取零调用、零输出、文件不动。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(content, encoding="utf-8")
        original_bytes = config.read_bytes()
        probe_calls: list[list[CatalogTarget]] = []

        def _counting_probe(targets: list[CatalogTarget]) -> list[CatalogProbe]:
            probe_calls.append(list(targets))
            return [
                CatalogProbe(None, CatalogOutcome.NOT_REPORTED, "") for _target in targets
            ]

        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={},
            probe=_counting_probe,
        )
        assert report.ok is False
        assert report.written is False
        assert probe_calls == []
        assert prompts == []
        assert capsys.readouterr().out == ""
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_treats_a_probe_result_of_another_length_as_not_reported(
        self, tmp_path: Path
    ) -> None:
        """探测结果数量与条目数不符：按全部未报告降级——空串应答为非整数、三轮中止。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: night\n"
            "      base_url: http://n/v1\n"
            "      model: mn\n"
            "      max_input_tokens: 16384\n"
            "      max_output_tokens: 1024\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        original_bytes = config.read_bytes()

        def _extra_result_probe(targets: list[CatalogTarget]) -> list[CatalogProbe]:
            return [
                CatalogProbe(32768, CatalogOutcome.REPORTED, ""),
                CatalogProbe(32768, CatalogOutcome.REPORTED, ""),
            ]

        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={"night.max_context_length": ""},
            probe=_extra_result_probe,
        )
        assert report.ok is False
        assert report.written is False
        context_prompts = [p for p in prompts if "max_context_length" in p]
        assert len(context_prompts) == 3
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_fills_a_fallback_level_gap_entry(
        self, tmp_path: Path
    ) -> None:
        """回退链级缺口条目照常回填：三级值写入、探测目标携带回退条目的端点与模型名。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: main\n"
            "      base_url: http://m/v1\n"
            "      model: mm\n"
            "      max_context_length: 131072\n"
            "      max_input_tokens: 122880\n"
            "      max_output_tokens: 8192\n"
            "      roles: [chat]\n"
            "  multimodal_fallback:\n"
            "    local:\n"
            "      name: fb\n"
            "      base_url: http://fb/v1\n"
            "      model: mfb\n"
            "      roles: [look_at]\n",
            encoding="utf-8",
        )
        _PROBE_TARGETS.clear()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={
                "fb.max_context_length": "",
                "fb.max_input_tokens": "7168",
                "fb.max_output_tokens": "1024",
            },
            probe=_reports(32768),
        )
        assert report.ok is True
        assert report.written is True
        doc = yaml.safe_load(config.read_text(encoding="utf-8"))
        level = doc["llm"]["multimodal_fallback"]["local"]
        assert (
            level["max_context_length"],
            level["max_input_tokens"],
            level["max_output_tokens"],
        ) == (32768, 7168, 1024)
        assert len(_PROBE_TARGETS) == 1
        given = _PROBE_TARGETS[0]
        assert len(given) == 1
        assert given[0].base_url == "http://fb/v1"
        assert given[0].model == "mfb"

    @pytest.mark.parametrize(
        ("api_key_env_line", "expected_key"),
        [
            pytest.param(
                "      api_key_env: BACK_FILL_UNSET_KEY\n",
                "sk-runtime-fallback",
                id="declared-variable-unset",
            ),
            pytest.param("", "", id="keyless"),
        ],
    )
    async def test_back_fill_resolves_the_probe_key_like_the_runtime(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        api_key_env_line: str,
        expected_key: str,
    ) -> None:
        """探测目标密钥与运行时同源：声明的未设变量读运行时兜底、免鉴权条目为空串。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        monkeypatch.setenv("LLM_API_KEY", "sk-runtime-fallback")
        monkeypatch.delenv("BACK_FILL_UNSET_KEY", raising=False)
        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: solo\n"
            "      base_url: http://solo/v1\n"
            "      model: sm\n"
            f"{api_key_env_line}"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        _PROBE_TARGETS.clear()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={
                "solo.max_context_length": "131072",
                "solo.max_input_tokens": "122880",
                "solo.max_output_tokens": "8192",
            },
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        assert len(_PROBE_TARGETS) == 1
        given = _PROBE_TARGETS[0]
        assert len(given) == 1
        assert given[0].api_key == expected_key

    @pytest.mark.parametrize(
        ("content", "markers"),
        [
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: gap\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n"
                "    - not-a-mapping\n",
                ("index=1",),
                id="non-mapping-after-gap",
            ),
            pytest.param(
                "llm:\n"
                "  models:\n"
                "    - name: gap\n"
                "      base_url: http://g/v1\n"
                "      model: mg\n"
                "    - name: gap2\n"
                "      base_url: http://h/v1\n"
                "      model: mh\n"
                "    - name: over\n"
                "      base_url: http://o/v1\n"
                "      model: mo\n"
                "      max_context_length: 9\n"
                "      max_input_tokens: 5\n"
                "      max_output_tokens: 5\n",
                ("#2 over",),
                id="complete-after-gaps",
            ),
        ],
    )
    async def test_back_fill_reports_file_positions_in_the_outside_fault(
        self,
        tmp_path: Path,
        content: str,
        markers: tuple[str, ...],
    ) -> None:
        """缺口之外拒绝的下标为文件位置：缺口条目之后的成员按文件序号报告。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        _PROBE_TARGETS.clear()
        config = tmp_path / "config.yaml"
        config.write_text(content, encoding="utf-8")
        original_bytes = config.read_bytes()
        _read, prompts = _recording_input()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            input_fn=_read,
            answers={},
            probe=_no_report,
        )
        assert report.ok is False
        assert report.written is False
        assert prompts == []
        assert _PROBE_TARGETS == []
        for marker in markers:
            assert marker in report.message
        assert config.read_bytes() == original_bytes
        assert not (tmp_path / "config.yaml.bak").exists()

    async def test_back_fill_judges_duplicate_names_like_the_loader(
        self, tmp_path: Path
    ) -> None:
        """重名条目加指向缺口条目的绑定不构成缺口之外缺陷：裁决放行、补齐后写盘成功。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: dup\n"
            "      base_url: http://d/v1\n"
            "      model: md\n"
            "      max_context_length: 8192\n"
            "      max_input_tokens: 7168\n"
            "      max_output_tokens: 0\n"
            "      roles: [embed]\n"
            "    - name: dup\n"
            "      base_url: http://g/v1\n"
            "      model: mg\n"
            "      roles: [chat]\n"
            "  role_bindings:\n"
            "    chat: dup\n",
            encoding="utf-8",
        )
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={
                "dup.max_context_length": "32768",
                "dup.max_input_tokens": "16384",
                "dup.max_output_tokens": "8192",
            },
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        doc = yaml.safe_load(config.read_text(encoding="utf-8"))
        filled = doc["llm"]["models"][1]
        assert (
            filled["max_context_length"],
            filled["max_input_tokens"],
            filled["max_output_tokens"],
        ) == (32768, 16384, 8192)

    async def test_back_fill_probes_the_endpoint_the_runtime_uses(
        self, tmp_path: Path
    ) -> None:
        """探测目标读取条目规则产出的形态：base_url 与 model 的首尾空白被条目规则去除。"""
        from packages.harness.config.wizard_limits import back_fill_model_limits

        config = tmp_path / "config.yaml"
        config.write_text(
            "llm:\n"
            "  models:\n"
            "    - name: padded\n"
            "      base_url: ' http://padded/v1 '\n"
            "      model: ' mp '\n"
            "      roles: [chat]\n",
            encoding="utf-8",
        )
        _PROBE_TARGETS.clear()
        report = back_fill_model_limits(
            config,
            non_interactive=False,
            dry_run=False,
            answers={
                "padded.max_context_length": "131072",
                "padded.max_input_tokens": "122880",
                "padded.max_output_tokens": "8192",
            },
            probe=_no_report,
        )
        assert report.ok is True
        assert report.written is True
        assert len(_PROBE_TARGETS) == 1
        given = _PROBE_TARGETS[0]
        assert len(given) == 1
        assert given[0].base_url == "http://padded/v1"
        assert given[0].model == "mp"


def _redirect_wizard_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existing_yaml: str
) -> tuple[Path, Path]:
    """把向导的三份模板与三个输出文件都指向临时目录（用例不依赖仓库布局）。

    Args:
        tmp_path: 用例临时目录。
        monkeypatch: 路径属性替换句柄。
        existing_yaml: 事先落盘的既有 config.yaml 内容（覆写被拒时保留）。

    Returns:
        输出的 ``.env`` 路径与输出的 ``config.yaml`` 路径。
    """
    (tmp_path / "tpl.env").write_text(
        "SERVER_HOST=127.0.0.1\nSERVER_PORT=8000\n", encoding="utf-8"
    )
    (tmp_path / "tpl.yaml").write_text("server:\n  host: 127.0.0.1\n", encoding="utf-8")
    (tmp_path / "tpl.json").write_text("{}\n", encoding="utf-8")
    out_env = tmp_path / "w.env"
    out_yaml = tmp_path / "w.yaml"
    out_yaml.write_text(existing_yaml, encoding="utf-8")
    monkeypatch.setattr(wizard_paths, "ENV_EXAMPLE", tmp_path / "tpl.env")
    monkeypatch.setattr(wizard_paths, "CONFIG_EXAMPLE", tmp_path / "tpl.yaml")
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_EXAMPLE", tmp_path / "tpl.json")
    monkeypatch.setattr(wizard_paths, "ENV_FILE", out_env)
    monkeypatch.setattr(wizard_paths, "CONFIG_FILE", out_yaml)
    monkeypatch.setattr(wizard_paths, "EXTENSIONS_FILE", tmp_path / "w.json")
    return out_env, out_yaml


class TestWizardBackFillIntegration:
    """run_wizard 主流程与回填步骤的接线。"""

    async def test_run_wizard_back_fills_the_preserved_config(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """既有 config.yaml（缺字段，覆写默认拒绝被保留）：向导跑完即补齐且留 .bak。"""
        original = (
            "llm:\n"
            "  models:\n"
            "    - name: main-a\n"
            "      base_url: http://a/v1\n"
            "      model: ma\n"
            "      roles: [chat]\n"
            "    - name: main-b\n"
            "      base_url: http://b/v1\n"
            "      model: mb\n"
            "      roles: [embed]\n"
        )
        _out_env, out_yaml = _redirect_wizard_files(tmp_path, monkeypatch, original)

        run_wizard(
            non_interactive=False,
            answers={
                **_A_LIMITS,
                "main-b.max_context_length": "8192",
                "main-b.max_input_tokens": "8192",
                "main-b.max_output_tokens": "0",
            },
            confirm="y",
            probe=_no_report,
        )
        doc = yaml.safe_load(out_yaml.read_text(encoding="utf-8"))
        entry_a = doc["llm"]["models"][0]
        assert (
            entry_a["max_context_length"],
            entry_a["max_input_tokens"],
            entry_a["max_output_tokens"],
        ) == (131072, 122880, 8192)
        entry_b = doc["llm"]["models"][1]
        assert (
            entry_b["max_context_length"],
            entry_b["max_input_tokens"],
            entry_b["max_output_tokens"],
        ) == (8192, 8192, 0)
        assert (tmp_path / "w.yaml.bak").is_file()

    async def test_run_wizard_writes_nothing_when_no_fill_can_satisfy_a_gap_entry(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """既有 config.yaml 携带任何候选拷贝都补不上的条目：首问前拒绝——一个文件都不写。"""
        original = (
            "llm:\n"
            "  models:\n"
            "    - name: main-a\n"
            "      base_url: http://a/v1\n"
            "      model: ma\n"
            "      roles: [chat]\n"
            "      max_context_length: 1\n"
        )
        out_env, out_yaml = _redirect_wizard_files(tmp_path, monkeypatch, original)
        original_bytes = out_yaml.read_bytes()
        _PROBE_TARGETS.clear()

        with pytest.raises(SystemExit) as exc_info:
            run_wizard(non_interactive=False, answers={}, confirm="y", probe=_no_report)

        assert exc_info.value.code == 1
        assert not out_env.exists()
        assert out_yaml.read_bytes() == original_bytes
        assert not (tmp_path / "w.json").exists()
        assert _PROBE_TARGETS == []

    async def test_run_wizard_exits_when_the_back_fill_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """非交互 + 既有缺项 config.yaml（保留不覆写）：回填失败即退出 1。

        退出发生在写盘之后（``.env`` 已写出）——据此区分补填分支的退出 1
        与向导更早的退出 1（模板缺失等）。
        """
        out_env, out_yaml = _redirect_wizard_files(
            tmp_path,
            monkeypatch,
            "llm:\n"
            "  models:\n"
            "    - name: main-a\n"
            "      base_url: http://a/v1\n"
            "      model: ma\n"
            "      roles: [chat]\n",
        )

        with pytest.raises(SystemExit) as exc_info:
            run_wizard(non_interactive=True)
        assert exc_info.value.code == 1
        assert out_env.is_file()
        # 退出 1 且盘面原样（缺项条目未被改写——非交互不回填）。
        assert "main-a" in out_yaml.read_text(encoding="utf-8")
        assert "max_context_length" not in out_yaml.read_text(encoding="utf-8")

    async def test_run_wizard_dry_run_lists_gaps_and_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """dry-run 主流程：既有缺项 config.yaml 的缺口进报告输出，零写盘。"""
        out_env, out_yaml = _redirect_wizard_files(
            tmp_path,
            monkeypatch,
            "llm:\n"
            "  models:\n"
            "    - name: main-a\n"
            "      base_url: http://a/v1\n"
            "      model: ma\n"
            "      roles: [chat]\n",
        )
        original_bytes = out_yaml.read_bytes()

        run_wizard(dry_run=True, non_interactive=True)

        captured = capsys.readouterr()
        assert "max_context_length" in captured.out
        assert not out_env.exists()
        assert out_yaml.read_bytes() == original_bytes
        assert not (tmp_path / "w.yaml.bak").exists()

    async def test_run_wizard_dry_run_exits_on_a_file_the_loader_rejects(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """dry-run 主流程：加载器拒绝的既有 config.yaml → 退出 1，零写盘。"""
        out_env, out_yaml = _redirect_wizard_files(
            tmp_path, monkeypatch, "llm: [unclosed"
        )
        original_bytes = out_yaml.read_bytes()

        with pytest.raises(SystemExit) as exc_info:
            run_wizard(dry_run=True, non_interactive=True)
        assert exc_info.value.code == 1
        assert not out_env.exists()
        assert out_yaml.read_bytes() == original_bytes
        assert not (tmp_path / "w.yaml.bak").exists()

    async def test_run_wizard_writes_nothing_when_the_back_fill_would_abort(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """既有文件带缺口条目与非 mapping 成员（缺口之外缺陷）：裁决即退出 1——三件套一个文件都不写。"""
        original = (
            "llm:\n"
            "  models:\n"
            "    - not-a-mapping\n"
            "    - name: gap\n"
            "      base_url: http://g/v1\n"
            "      model: mg\n"
            "      roles: [chat]\n"
        )
        out_env, out_yaml = _redirect_wizard_files(tmp_path, monkeypatch, original)
        original_bytes = out_yaml.read_bytes()
        _PROBE_TARGETS.clear()

        with pytest.raises(SystemExit) as exc_info:
            run_wizard(non_interactive=False, answers={}, confirm="y", probe=_no_report)
        assert exc_info.value.code == 1
        assert not out_env.exists()
        assert out_yaml.read_bytes() == original_bytes
        assert not (tmp_path / "w.json").exists()
        assert _PROBE_TARGETS == []

    async def test_run_wizard_writes_nothing_when_a_gap_entry_is_unfixable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """既有文件带无名缺口条目（不可修复）：裁决即退出 1——三件套一个文件都不写。"""
        original = (
            "llm:\n"
            "  models:\n"
            "    - base_url: http://a/v1\n"
            "      model: ma\n"
            "      roles: [chat]\n"
        )
        out_env, out_yaml = _redirect_wizard_files(tmp_path, monkeypatch, original)
        original_bytes = out_yaml.read_bytes()
        _PROBE_TARGETS.clear()

        with pytest.raises(SystemExit) as exc_info:
            run_wizard(non_interactive=False, answers={}, confirm="y", probe=_no_report)
        assert exc_info.value.code == 1
        assert not out_env.exists()
        assert out_yaml.read_bytes() == original_bytes
        assert not (tmp_path / "w.json").exists()
        assert _PROBE_TARGETS == []

    async def test_run_wizard_writes_nothing_when_a_present_limit_makes_the_entry_unfixable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """既有文件的回退链级缺口条目已有最大输出 0（回填改变不了）：写盘前裁决即退出 1——一个文件都不写。"""
        original = (
            "llm:\n  multimodal_fallback:\n    local:\n      name: vis\n"
            "      base_url: http://v/v1\n      model: mv\n      roles: [embed]\n"
            "      max_output_tokens: 0\n"
        )
        out_env, out_yaml = _redirect_wizard_files(tmp_path, monkeypatch, original)
        original_bytes = out_yaml.read_bytes()
        _PROBE_TARGETS.clear()

        with pytest.raises(SystemExit) as exc_info:
            run_wizard(non_interactive=False, answers={}, confirm="y", probe=_no_report)
        assert exc_info.value.code == 1
        assert not out_env.exists()
        assert out_yaml.read_bytes() == original_bytes
        assert not (tmp_path / "w.json").exists()
        assert _PROBE_TARGETS == []

    async def test_run_wizard_refuses_cleanly_when_the_existing_config_is_not_utf8(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """既有 config.yaml 不是合法 UTF-8（读不了）：真实运行与 dry-run 同样干净地退出 1，零写盘、不抛异常。"""
        out_env, out_yaml = _redirect_wizard_files(tmp_path, monkeypatch, "placeholder")
        original_bytes = b"llm:\n  # \xff\xfe bad utf8\n"
        out_yaml.write_bytes(original_bytes)

        with pytest.raises(SystemExit) as exc_info:
            run_wizard(non_interactive=True)
        assert exc_info.value.code == 1
        with pytest.raises(SystemExit) as dry_info:
            run_wizard(dry_run=True, non_interactive=True)
        assert dry_info.value.code == 1
        assert not out_env.exists()
        assert out_yaml.read_bytes() == original_bytes
        assert not (tmp_path / "w.json").exists()

    async def test_run_wizard_judges_the_generated_config_before_writing_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """无既有 config.yaml、模板自带非 mapping 成员：写盘前裁决计划渲染文本（拒绝点名模板里的那处缺陷）——零写盘退出 1。"""
        _out_env, out_yaml = _redirect_wizard_files(tmp_path, monkeypatch, "placeholder")
        (tmp_path / "tpl.yaml").write_text(
            "llm:\n  models:\n    - not-a-mapping\nserver:\n  host: 127.0.0.1\n",
            encoding="utf-8",
        )
        out_yaml.unlink()
        _PROBE_TARGETS.clear()

        with pytest.raises(SystemExit) as exc_info:
            run_wizard(non_interactive=False, answers={}, confirm="y", probe=_no_report)
        assert exc_info.value.code == 1
        assert not out_yaml.exists()
        assert not (tmp_path / "w.env").exists()
        assert not (tmp_path / "w.json").exists()
        assert _PROBE_TARGETS == []
        # 拒绝来自模板文本自身（加载器拒绝了它的第 0 个成员），不是「盘上没有文件」
        assert "index=0" in capsys.readouterr().out

    async def test_run_wizard_judges_the_generated_config_when_the_overwrite_is_approved(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """覆写放行且模板自带缺陷：裁决对象是计划渲染文本（既有合法文件原样保留）——零写盘退出 1。"""
        original = "llm:\n  models: []\n  role_bindings:\n    chat: keep-me\n"
        out_env, out_yaml = _redirect_wizard_files(tmp_path, monkeypatch, original)
        original_bytes = out_yaml.read_bytes()
        (tmp_path / "tpl.yaml").write_text(
            "llm:\n  models:\n    - not-a-mapping\nserver:\n  host: 127.0.0.1\n",
            encoding="utf-8",
        )
        _PROBE_TARGETS.clear()

        with pytest.raises(SystemExit) as exc_info:
            run_wizard(
                non_interactive=False,
                answers={"confirm_overwrite": "y"},
                confirm="y",
                probe=_no_report,
            )
        assert exc_info.value.code == 1
        assert not out_env.exists()
        assert out_yaml.read_bytes() == original_bytes
        assert not (tmp_path / "w.json").exists()
        assert _PROBE_TARGETS == []

    async def test_run_wizard_passes_its_probe_to_the_back_fill(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """run_wizard 把 probe 传入真实运行的回填：预填值 32768 写入盘面。"""
        original = (
            "llm:\n"
            "  models:\n"
            "    - name: main-a\n"
            "      base_url: http://a/v1\n"
            "      model: ma\n"
            "      roles: [chat]\n"
        )
        _out_env, out_yaml = _redirect_wizard_files(tmp_path, monkeypatch, original)
        _PROBE_TARGETS.clear()
        run_wizard(
            non_interactive=False,
            answers={
                "main-a.max_context_length": "",
                "main-a.max_input_tokens": "24576",
                "main-a.max_output_tokens": "8192",
            },
            confirm="y",
            probe=_reports(32768),
        )
        assert len(_PROBE_TARGETS) == 1
        doc = yaml.safe_load(out_yaml.read_text(encoding="utf-8"))
        assert doc["llm"]["models"][0]["max_context_length"] == 32768
