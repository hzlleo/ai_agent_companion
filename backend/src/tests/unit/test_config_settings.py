"""harness/config Settings 测试——env 面 / 聚合 / 隔离构造 / 日志映射 / 连接串。

零真实配置：全局单例读取根 conftest 硬覆盖的 env 值；隔离实例经
``build_isolated_settings`` 显式值构造。
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from packages.harness.channels.inbound_workers import (
    INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS,
)
from packages.harness.chat.flow_models import FlowGateSettings
from packages.harness.config.models import (
    AsrSettings,
    DatabaseConfig,
    LlmEndpointConfig,
    LogConfig,
    LookAtSettings,
    PoolsConfig,
    ReminderSettings,
    SchedulerSettings,
    SeekDBSettings,
    ServerConfig,
    Settings,
    TelegramSettings,
    TtsSettings,
    UsageSettings,
    VoiceSettings,
    WebSearchSettings,
    settings,
)
from packages.harness.config.settings import build_isolated_settings
from packages.harness.core.logging_models import LoggingConfig
from packages.harness.intent.intent_models import IntentSettings
from packages.harness.rhythm.rhythm_models import RhythmSettings
from packages.harness.usage.budget_limits import budget_count_page_cap
from packages.harness.voice.realtime_models import RealtimeVoiceSettings
from packages.harness.voice.voiceprint_models import VoiceprintSettings

#: backend 根（config 子进程的工作目录——模板发现的相对路径基准）。
_BACKEND_ROOT = Path(__file__).resolve().parents[3]

#: backend/src（子进程的 PYTHONPATH——包导入入口）。
_SRC_ROOT = Path(__file__).resolve().parents[2]


async def test_settings_singleton_reads_conftest_env() -> None:
    """全局单例捕获根 conftest 硬覆盖的 env 值（防 shell 泄漏语义）。"""
    assert settings.database.type == "sqlite"
    assert settings.database.host == "localhost"
    assert settings.database.port == 2881
    assert settings.database.name == "test_db"
    assert settings.database.user == "test_user"
    assert settings.database.password.get_secret_value() == "test_pass"
    assert settings.env == "test"


async def test_settings_log_section_maps_env() -> None:
    """log 分节字段与 LOG_* env 面对齐（字段名 → env 名映射契约）。"""
    assert settings.log.level == "INFO"
    assert settings.log.file == "logs/test-app.log"
    assert settings.log.json_file == "logs/test-app.json.log"
    assert settings.log.rotation == "1 day"
    assert settings.log.retention == "30 days"
    assert settings.log.module_levels == ""
    assert settings.log.colorize_console is False
    assert settings.log.diagnose_exceptions is False


async def test_settings_pools_section_maps_env() -> None:
    """pools 分节字段与 POOLS_* env 面对齐。"""
    assert settings.pools.thread_pool_size == 10
    assert settings.pools.http_max_connections == 100
    assert settings.pools.http_max_keepalive_connections == 20
    assert settings.pools.http_connect_timeout_seconds == 5.0
    assert settings.pools.http_timeout_seconds == 30.0
    assert settings.pools.llm_semaphore_limit == 5
    assert settings.pools.cb_fail_max == 5
    assert settings.pools.cb_reset_timeout_seconds == 60


async def test_settings_llm_env_section_maps_env() -> None:
    """llm 默认端点分节与 LLM_* env 面对齐（测试值不可触达真实端点）。"""
    assert settings.llm.base_url == "http://127.0.0.1:9/v1"
    assert settings.llm.api_key.get_secret_value() == "test-only-llm-api-key"
    assert settings.llm.model == "test-model"


async def test_settings_seekdb_section_maps_env() -> None:
    """seekdb 分节与 SEEKDB_* env 面对齐（默认关闭——测试恒走回退存储）。"""
    assert settings.seekdb.enabled is False
    assert settings.seekdb.host == "localhost"
    assert settings.seekdb.port == 2881
    assert settings.seekdb.user == "test_user"
    assert settings.seekdb.password_env == "SEEKDB_TEST_PASSWORD"
    assert settings.seekdb.database == "test_seekdb"
    assert settings.seekdb.vector_dim == 1024
    assert settings.seekdb.pool_min == 1
    assert settings.seekdb.pool_max == 2


async def test_seekdb_settings_defaults_and_pool_bounds(monkeypatch) -> None:
    """SeekDBSettings 代码默认值 + 池边界校验（pool_max >= pool_min）。"""
    import pytest
    from pydantic import ValidationError

    for key in (
        "SEEKDB_ENABLED",
        "SEEKDB_HOST",
        "SEEKDB_PORT",
        "SEEKDB_USER",
        "SEEKDB_PASSWORD_ENV",
        "SEEKDB_DATABASE",
        "SEEKDB_VECTOR_DIM",
        "SEEKDB_POOL_MIN",
        "SEEKDB_POOL_MAX",
        "SEEKDB_ANALYZE_ROW_THRESHOLD",
    ):
        monkeypatch.delenv(key, raising=False)
    default = SeekDBSettings(env_file=None)
    assert default.enabled is False
    assert default.host is None
    assert default.port is None
    assert default.user is None
    assert default.password_env is None
    assert default.database == "ai_agent_companion_search"
    assert default.vector_dim == 1024
    assert default.pool_min == 1
    assert default.pool_max == 4
    assert default.analyze_row_threshold == 10_000

    blank = SeekDBSettings(host="", port="", user="", password_env="", env_file=None)
    assert blank.host is None
    assert blank.port is None
    assert blank.user is None
    assert blank.password_env is None

    with pytest.raises(ValidationError):
        SeekDBSettings(pool_min=4, pool_max=1, env_file=None)

    assert SeekDBSettings(analyze_row_threshold=0, env_file=None).analyze_row_threshold == 0
    assert (
        SeekDBSettings(analyze_row_threshold=1000, env_file=None).analyze_row_threshold == 1000
    )
    for value in (1, 999):
        with pytest.raises(ValidationError):
            SeekDBSettings(analyze_row_threshold=value, env_file=None)


async def test_build_isolated_settings_seekdb_passthrough() -> None:
    """隔离构造：seekdb 分节显式透传 + 缺省回退（enabled=False 形态）。"""
    seekdb = SeekDBSettings(enabled=True, host="seek.local", vector_dim=768)
    iso = build_isolated_settings(seekdb=seekdb)
    assert iso.seekdb is seekdb

    default_iso = build_isolated_settings()
    assert default_iso.seekdb.enabled is False


async def test_log_to_core_config_field_mapping() -> None:
    """LogConfig → core LoggingConfig 字段一一映射（接线契约锁定）。"""
    log = LogConfig(
        level="debug",
        file="logs/x.log",
        json_file="logs/x.json.log",
        rotation="2 days",
        retention="7 days",
        module_levels="a.b=DEBUG",
        colorize_console=False,
        diagnose_exceptions=True,
    )
    core: LoggingConfig = log.to_core_config()
    assert core.level == "DEBUG"  # LoggingConfig 校验统一大写
    assert core.log_file == "logs/x.log"
    assert core.log_json_file == "logs/x.json.log"
    assert core.rotation == "2 days"
    assert core.retention == "7 days"
    assert core.module_levels == "a.b=DEBUG"
    assert core.colorize_console is False
    assert core.diagnose_exceptions is True


async def test_log_text_format_empty_maps_to_none() -> None:
    """text_format 空串（env 默认）→ core 默认统一模板（None）。"""
    assert LogConfig(env_file=None).to_core_config().text_format is None


async def test_log_text_format_non_empty_passthrough() -> None:
    """text_format 非空值原样透传给 core 配置。"""
    log = LogConfig(text_format="CUSTOM|{name}|{message}", env_file=None)
    assert log.to_core_config().text_format == "CUSTOM|{name}|{message}"


async def test_database_url_mysql_with_special_chars() -> None:
    """MySQL 连接串：特殊字符 URL 编码 + charset 参数。"""
    config = DatabaseConfig(
        type="mysql",
        host="db.example.com",
        port=3307,
        name="companion",
        user="user@x",
        password="p@ss:word/1",
    )
    url = config.async_sqlalchemy_url
    assert url.startswith("mysql+aiomysql://user%40x:p%40ss%3Aword%2F1@db.example.com:3307/")
    assert url.endswith("/companion?charset=utf8mb4")


async def test_database_url_sqlite_memory_and_file() -> None:
    """SQLite 连接串：内存库与文件库两形态。"""
    assert DatabaseConfig(type="sqlite", name=":memory:").async_sqlalchemy_url == (
        "sqlite+aiosqlite:///:memory:"
    )
    assert DatabaseConfig(type="sqlite", name="/tmp/x.db").async_sqlalchemy_url == (
        "sqlite+aiosqlite:////tmp/x.db"
    )


async def test_database_invalid_type_rejected() -> None:
    """非法数据库类型被 Literal 校验拒绝。"""
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        DatabaseConfig(type="postgres")


async def test_build_isolated_settings_explicit_passthrough() -> None:
    """隔离构造：显式子配置实例原样嵌入，其余分节回退代码默认值。"""
    db = DatabaseConfig(type="sqlite", name=":memory:")
    pools = PoolsConfig(thread_pool_size=3)
    iso = build_isolated_settings(database=db, pools=pools)
    assert iso.database is db
    assert iso.pools is pools
    # 未传入分节回退默认（默认 type=mysql——隔离构造不受 conftest env 影响
    # 的断言点：显式传入才是确定性通道）
    assert iso.server.host == ServerConfig().host
    assert iso.log.level == LogConfig().level


async def test_build_isolated_settings_defaults() -> None:
    """隔离构造：全 None 时全部回退代码默认值。"""
    iso = build_isolated_settings()
    assert isinstance(iso, Settings)
    assert iso.database.name == DatabaseConfig().name
    assert iso.llm.model == LlmEndpointConfig().model


async def test_settings_env_var_priority_over_dotenv_semantics(monkeypatch) -> None:
    """进程环境变量优先于 .env 文件（pydantic-settings 语义实证）。"""
    monkeypatch.setenv("DATABASE_PORT", "3310")
    config = DatabaseConfig(env_file=None)
    assert config.port == 3310


async def test_settings_unknown_env_keys_tolerated() -> None:
    """未知环境变量不崩溃（extra=ignore 容错语义）。"""
    os.environ["AI_COMPANION_UNKNOWN_TEST_VAR"] = "junk"
    try:
        config = ServerConfig(env_file=None)
        assert config.port == 8000
    finally:
        del os.environ["AI_COMPANION_UNKNOWN_TEST_VAR"]


async def test_server_worker_drain_bound_defaults_to_three_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """通道排水上限：字段缺省 3 秒（去掉测试硬覆盖后生效值即缺省）且与共享常量同值。"""
    monkeypatch.delenv("SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS", raising=False)
    effective = ServerConfig(env_file=None).shutdown_channel_worker_drain_seconds
    default = ServerConfig.model_fields["shutdown_channel_worker_drain_seconds"].default
    assert effective == 3.0
    assert default == 3.0
    assert effective == INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS


async def test_server_shutdown_timeout_defaults_and_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """三个停机等待键：缺省 5 / 10 / 10 秒、逐键读 env 面、负值拒绝（ge=0）。"""
    defaults = {
        "shutdown_channels_timeout_seconds": (
            "SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS",
            5.0,
        ),
        "shutdown_scheduler_timeout_seconds": (
            "SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS",
            10.0,
        ),
        "shutdown_background_drain_timeout_seconds": (
            "SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS",
            10.0,
        ),
    }
    for field, (key, default) in defaults.items():
        monkeypatch.delenv(key, raising=False)
        cfg = ServerConfig(env_file=None)
        assert getattr(cfg, field) == default
        assert ServerConfig.model_fields[field].default == default
        monkeypatch.setenv(key, "2.5")
        assert getattr(ServerConfig(env_file=None), field) == 2.5
        monkeypatch.delenv(key, raising=False)
        with pytest.raises(ValidationError):
            ServerConfig(env_file=None, **{field: -0.1})


async def test_the_shutdown_keys_are_registered_and_claimed() -> None:
    """四个停机键在模板与生成的文档分节表都携带声明默认值（登记面闭合）。"""
    from generate_examples_env import render_env_sections_markdown

    from packages.harness.config.wizard_parsers import parse_env_template

    backend_dir = Path(__file__).resolve().parents[3]
    declared = {
        "SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS": "5.0",
        "SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS": "10.0",
        "SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS": "10.0",
        "SCHEDULER_DRAIN_TIMEOUT_SECONDS": "5.0",
    }
    fields = {f.key: f.default for f in parse_env_template(backend_dir / ".env.example")}
    template_text = (backend_dir / ".env.example").read_text(encoding="utf-8")
    docs_table = render_env_sections_markdown()
    for key, default in declared.items():
        assert fields.get(key) == default, f"{key} 模板值不是声明默认值"
        assert f"{key}={default}" in template_text, f"{key} 模板行未携带声明默认值"
        assert f"`{key}`({default})" in docs_table, f"{key} 文档分节表未携带声明默认值"


async def test_llm_retry_defaults_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """传输重试三键：缺省 3 / 0.5 / 30.0、逐键读 LLM_RETRY_* env 面、0 / -1 边界裁决。"""
    fields: tuple[tuple[str, str, object, object], ...] = (
        ("retry_attempts", "LLM_RETRY_ATTEMPTS", 3, 7),
        ("retry_wait_seconds", "LLM_RETRY_WAIT_SECONDS", 0.5, 0.25),
        ("retry_after_max_seconds", "LLM_RETRY_AFTER_MAX_SECONDS", 30.0, 4.5),
    )
    for _field, env_key, _default, _distinct in fields:
        monkeypatch.delenv(env_key, raising=False)
    defaults = LlmEndpointConfig(env_file=None)
    for field, _env_key, default, _distinct in fields:
        assert getattr(defaults, field) == default
        assert LlmEndpointConfig.model_fields[field].default == default

    for field, env_key, _default, distinct in fields:
        monkeypatch.setenv(env_key, str(distinct))
        assert getattr(LlmEndpointConfig(env_file=None), field) == distinct
        monkeypatch.delenv(env_key, raising=False)

    assert LlmEndpointConfig(env_file=None, retry_wait_seconds=0).retry_wait_seconds == 0.0
    for field, _env_key, _default, _distinct in fields:
        if field != "retry_wait_seconds":
            with pytest.raises(ValidationError):
                LlmEndpointConfig(env_file=None, **{field: 0})
        with pytest.raises(ValidationError):
            LlmEndpointConfig(env_file=None, **{field: -1})


async def test_the_llm_retry_keys_are_registered_and_claimed() -> None:
    """三个传输重试键在模板与生成的文档分节表都携带声明默认值（登记面闭合）。"""
    from generate_examples_env import render_env_sections_markdown

    from packages.harness.config.wizard_parsers import parse_env_template

    backend_dir = Path(__file__).resolve().parents[3]
    declared = {
        "LLM_RETRY_ATTEMPTS": "3",
        "LLM_RETRY_WAIT_SECONDS": "0.5",
        "LLM_RETRY_AFTER_MAX_SECONDS": "30.0",
    }
    fields = {f.key: f.default for f in parse_env_template(backend_dir / ".env.example")}
    template_text = (backend_dir / ".env.example").read_text(encoding="utf-8")
    docs_table = render_env_sections_markdown()
    for key, default in declared.items():
        assert fields.get(key) == default, f"{key} 模板值不是声明默认值"
        assert f"{key}={default}" in template_text, f"{key} 模板行未携带声明默认值"
        assert f"`{key}`({default})" in docs_table, f"{key} 文档分节表未携带声明默认值"


async def test_telegram_resend_budget_defaults_and_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """重发预算两键：缺省 2 / 30.0、逐键读 TELEGRAM_RETRY_* env 面。"""
    monkeypatch.delenv("TELEGRAM_RETRY_ATTEMPTS", raising=False)
    monkeypatch.delenv("TELEGRAM_RETRY_BUDGET_SECONDS", raising=False)
    defaults = TelegramSettings(env_file=None)
    assert defaults.retry_attempts == 2
    assert defaults.retry_budget_seconds == 30.0
    assert TelegramSettings.model_fields["retry_attempts"].default == 2
    assert TelegramSettings.model_fields["retry_budget_seconds"].default == 30.0
    monkeypatch.setenv("TELEGRAM_RETRY_ATTEMPTS", "4")
    monkeypatch.setenv("TELEGRAM_RETRY_BUDGET_SECONDS", "12.5")
    overridden = TelegramSettings(env_file=None)
    assert overridden.retry_attempts == 4
    assert overridden.retry_budget_seconds == 12.5


async def test_telegram_retry_attempts_zero_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """次数 0 被拒（ge=1——含首次发送的计数不含 0 形态）；1 合法（即不重发）。"""
    monkeypatch.delenv("TELEGRAM_RETRY_ATTEMPTS", raising=False)
    with pytest.raises(ValidationError):
        TelegramSettings(env_file=None, retry_attempts=0)
    accepted = TelegramSettings(env_file=None, retry_attempts=1)
    assert accepted.retry_attempts == 1


async def test_telegram_retry_budget_below_floor_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """重发预算低于夹取下界：构造拒绝且消息点名两个 env 键；等值合法。"""
    monkeypatch.delenv("TELEGRAM_RETRY_BUDGET_SECONDS", raising=False)
    monkeypatch.delenv("TELEGRAM_RETRY_AFTER_MIN_SECONDS", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        TelegramSettings(env_file=None, retry_budget_seconds=0.5)
    assert "TELEGRAM_RETRY_BUDGET_SECONDS" in str(exc_info.value)
    assert "TELEGRAM_RETRY_AFTER_MIN_SECONDS" in str(exc_info.value)
    accepted = TelegramSettings(
        env_file=None, retry_budget_seconds=1.0, retry_after_min_seconds=1.0
    )
    assert accepted.retry_budget_seconds == 1.0


async def test_backup_keep_default_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """SERVER_CONFIG_BACKUP_KEEP：缺省 10、逐键读 env 面、0 拒绝（0 会让轮换保留全部备份）。"""
    monkeypatch.delenv("SERVER_CONFIG_BACKUP_KEEP", raising=False)
    cfg = ServerConfig(env_file=None)
    assert cfg.config_backup_keep == 10
    assert ServerConfig.model_fields["config_backup_keep"].default == 10

    monkeypatch.setenv("SERVER_CONFIG_BACKUP_KEEP", "7")
    assert ServerConfig(env_file=None).config_backup_keep == 7

    with pytest.raises(ValidationError):
        ServerConfig(env_file=None, config_backup_keep=0)


async def test_analyze_query_timeout_default_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS：缺省 60 秒、逐键读 env 面、0 拒绝（0 会退回引擎默认超时）。"""
    monkeypatch.delenv("SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS", raising=False)
    cfg = SeekDBSettings(env_file=None)
    assert cfg.analyze_query_timeout_seconds == 60.0
    assert SeekDBSettings.model_fields["analyze_query_timeout_seconds"].default == 60.0

    monkeypatch.setenv("SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS", "45")
    assert SeekDBSettings(env_file=None).analyze_query_timeout_seconds == 45.0

    with pytest.raises(ValidationError):
        SeekDBSettings(env_file=None, analyze_query_timeout_seconds=0)


async def test_the_two_keys_are_registered_and_claimed() -> None:
    """备份保留与统计超时两键在模板与生成的文档分节表都携带声明默认值（登记面闭合）。"""
    from generate_examples_env import render_env_sections_markdown

    from packages.harness.config.wizard_parsers import parse_env_template

    backend_dir = Path(__file__).resolve().parents[3]
    declared = {
        "SERVER_CONFIG_BACKUP_KEEP": "10",
        "SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS": "60.0",
    }
    fields = {f.key: f.default for f in parse_env_template(backend_dir / ".env.example")}
    template_text = (backend_dir / ".env.example").read_text(encoding="utf-8")
    docs_table = render_env_sections_markdown()
    for key, default in declared.items():
        assert fields.get(key) == default, f"{key} 模板值不是声明默认值"
        assert f"{key}={default}" in template_text, f"{key} 模板行未携带声明默认值"
        assert f"`{key}`({default})" in docs_table, f"{key} 文档分节表未携带声明默认值"


async def test_scheduler_wait_below_tick_plus_drain_is_refused() -> None:
    """聚合期跨值校验：调度器停机等待短于 tick + 排水之和拒绝（缺省 10 ≥ 1 + 5 通过；只差浮点误差的相等通过）。"""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            server=ServerConfig(shutdown_scheduler_timeout_seconds=5.9),
            scheduler=SchedulerSettings(tick_seconds=1.0, drain_timeout_seconds=5.0),
        )
    message = str(exc_info.value)
    assert "SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS" in message
    assert "SCHEDULER_TICK_SECONDS" in message
    assert "SCHEDULER_DRAIN_TIMEOUT_SECONDS" in message
    Settings(
        server=ServerConfig(shutdown_scheduler_timeout_seconds=6.0),
        scheduler=SchedulerSettings(tick_seconds=1.0, drain_timeout_seconds=5.0),
    )
    Settings(
        server=ServerConfig(shutdown_scheduler_timeout_seconds=0.3),
        scheduler=SchedulerSettings(tick_seconds=0.1, drain_timeout_seconds=0.2),
    )


async def test_llm_logprobs_env_surface_and_validation() -> None:
    """LLM logprobs 旋钮：env 面读值、空串归一 None、非正数拒绝。"""
    assert settings.llm.top_logprobs == 20
    assert settings.llm.prompt_logprobs == 20
    assert LlmEndpointConfig(top_logprobs="").top_logprobs is None
    assert LlmEndpointConfig(prompt_logprobs=" none ").prompt_logprobs is None
    assert LlmEndpointConfig(top_logprobs="7").top_logprobs == 7
    with pytest.raises(ValidationError):
        LlmEndpointConfig(top_logprobs=0)
    with pytest.raises(ValidationError):
        LlmEndpointConfig(prompt_logprobs=0)


#: 能力字段 env 键 → 配置字段名（空串归一断言的映射载体）。
_LIMIT_FIELD_BY_ENV_KEY = {
    "LLM_MAX_CONTEXT_LENGTH": "max_context_length",
    "LLM_MAX_INPUT_TOKENS": "max_input_tokens",
    "LLM_MAX_OUTPUT_TOKENS": "max_output_tokens",
}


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


async def test_default_endpoint_limits_default_to_unset_and_map_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """默认端点三个能力字段：缺省未配置；env 键逐键映射；空串读作未配置；0 拒绝。"""
    limit_keys = ("LLM_MAX_CONTEXT_LENGTH", "LLM_MAX_INPUT_TOKENS", "LLM_MAX_OUTPUT_TOKENS")
    for key in limit_keys:
        monkeypatch.delenv(key, raising=False)
    default = LlmEndpointConfig(env_file=None)
    assert default.max_context_length is None
    assert default.max_input_tokens is None
    assert default.max_output_tokens is None

    monkeypatch.setenv("LLM_MAX_CONTEXT_LENGTH", "32768")
    monkeypatch.setenv("LLM_MAX_INPUT_TOKENS", "30720")
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "2048")
    mapped = LlmEndpointConfig(env_file=None)
    assert mapped.max_context_length == 32768
    assert mapped.max_input_tokens == 30720
    assert mapped.max_output_tokens == 2048

    for key in limit_keys:
        monkeypatch.setenv(key, "")
        assert getattr(LlmEndpointConfig(env_file=None), _LIMIT_FIELD_BY_ENV_KEY[key]) is None

    for key in limit_keys:
        monkeypatch.setenv(key, "0")
        with pytest.raises(ValidationError):
            LlmEndpointConfig(env_file=None)


async def test_default_endpoint_base_url_refuses_userinfo_and_non_http_urls() -> None:
    """默认端点 base_url 规则：空串未配置；合法 URL 去首尾空白；
    userinfo 与非 http(s) / 无主机一律拒绝，拒绝信息不携带提交值。"""
    assert LlmEndpointConfig(base_url="").base_url == ""
    assert (
        LlmEndpointConfig(base_url="  http://127.0.0.1:9/v1  ").base_url
        == "http://127.0.0.1:9/v1"
    )
    refused = {
        "https://alice:s3cret@api.example.com/v1": ("alice", "s3cret", "api.example.com"),
        "ftp://api.example.com/v1": ("ftp", "api.example.com"),
        "https://": (),
        "not a url at all": ("not a url",),
    }
    for value, parts in refused.items():
        with pytest.raises(ValidationError) as exc_info:
            LlmEndpointConfig(base_url=value)
        rendered = "".join(
            str(error["msg"]) for error in exc_info.value.errors(include_url=False)
        )
        assert value not in rendered
        for part in parts:
            assert part not in rendered


async def test_default_endpoint_is_configured_needs_the_url_the_model_and_the_limits() -> None:
    """五项必填齐全 = 已配置（`LLM_API_KEY` 不在必填之列）；缺任一必填项即
    missing_env_keys 按固定顺序点名对应键。"""
    complete = _endpoint()
    assert complete.is_configured is True
    assert complete.missing_env_keys == ()

    cases: list[tuple[LlmEndpointConfig, tuple[str, ...]]] = [
        (_endpoint(base_url=""), ("LLM_BASE_URL",)),
        (_endpoint(model=""), ("LLM_MODEL",)),
        (_endpoint(max_context_length=None), ("LLM_MAX_CONTEXT_LENGTH",)),
        (_endpoint(max_input_tokens=None), ("LLM_MAX_INPUT_TOKENS",)),
        (_endpoint(max_output_tokens=None), ("LLM_MAX_OUTPUT_TOKENS",)),
        (
            _endpoint(base_url="", max_output_tokens=None),
            ("LLM_BASE_URL", "LLM_MAX_OUTPUT_TOKENS"),
        ),
        (
            _endpoint(max_context_length=None, max_input_tokens=None, max_output_tokens=None),
            (
                "LLM_MAX_CONTEXT_LENGTH",
                "LLM_MAX_INPUT_TOKENS",
                "LLM_MAX_OUTPUT_TOKENS",
            ),
        ),
    ]
    for partial, expected_missing in cases:
        assert partial.is_configured is False
        assert partial.missing_env_keys == expected_missing


#: 各分面日预算面登记——(Settings 构造 kwargs 工厂, 字段名, 运维 env 键)。
#: 工厂把预算值装入对应分节（测试内字面量——不引用生产登记表）。
_BUDGET_FACE_ROWS: list[tuple[Callable[[int], dict[str, Any]], str, str]] = [
    (
        lambda value: {"llm": LlmEndpointConfig(daily_budget_global=value)},
        "daily_budget_global",
        "LLM_DAILY_BUDGET_GLOBAL",
    ),
    (
        lambda value: {"llm": LlmEndpointConfig(daily_budget_persona=value)},
        "daily_budget_persona",
        "LLM_DAILY_BUDGET_PERSONA",
    ),
    (
        lambda value: {"voice": VoiceSettings(tts=TtsSettings(daily_budget_global=value))},
        "daily_budget_global",
        "TTS_DAILY_BUDGET_GLOBAL",
    ),
    (
        lambda value: {"voice": VoiceSettings(tts=TtsSettings(daily_budget_persona=value))},
        "daily_budget_persona",
        "TTS_DAILY_BUDGET_PERSONA",
    ),
    (
        lambda value: {"voice": VoiceSettings(asr=AsrSettings(daily_budget_global=value))},
        "daily_budget_global",
        "ASR_DAILY_BUDGET_GLOBAL",
    ),
    (
        lambda value: {"voice": VoiceSettings(asr=AsrSettings(daily_budget_persona=value))},
        "daily_budget_persona",
        "ASR_DAILY_BUDGET_PERSONA",
    ),
    (
        lambda value: {"voiceprint": VoiceprintSettings(daily_budget_global=value)},
        "daily_budget_global",
        "VOICEPRINT_DAILY_BUDGET_GLOBAL",
    ),
    (
        lambda value: {"voiceprint": VoiceprintSettings(daily_budget_persona=value)},
        "daily_budget_persona",
        "VOICEPRINT_DAILY_BUDGET_PERSONA",
    ),
    (
        lambda value: {"search": WebSearchSettings(daily_budget_per_persona=value)},
        "daily_budget_per_persona",
        "SEARCH_DAILY_BUDGET_PER_PERSONA",
    ),
    (
        lambda value: {"search": WebSearchSettings(daily_budget_global=value)},
        "daily_budget_global",
        "SEARCH_DAILY_BUDGET_GLOBAL",
    ),
]

#: 登记表分节路径 → 分节类（键实读校验的构造载体——测试内字面量）。
_BUDGET_SECTION_CLASSES: dict[str, type] = {
    "llm": LlmEndpointConfig,
    "voice.tts": TtsSettings,
    "voice.asr": AsrSettings,
    "voiceprint": VoiceprintSettings,
    "search": WebSearchSettings,
}


async def test_daily_budget_max_default_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """预算上限键：缺省 10,000、env 键逐键读值、0 / 1,000,001 越界拒绝。"""
    monkeypatch.delenv("USAGE_DAILY_BUDGET_MAX", raising=False)
    assert UsageSettings(env_file=None).daily_budget_max == 10_000
    assert UsageSettings.model_fields["daily_budget_max"].default == 10_000

    monkeypatch.setenv("USAGE_DAILY_BUDGET_MAX", "1500")
    assert UsageSettings(env_file=None).daily_budget_max == 1500
    monkeypatch.delenv("USAGE_DAILY_BUDGET_MAX", raising=False)

    with pytest.raises(ValidationError):
        UsageSettings(env_file=None, daily_budget_max=0)
    with pytest.raises(ValidationError):
        UsageSettings(env_file=None, daily_budget_max=1_000_001)
    assert UsageSettings(env_file=None, daily_budget_max=1).daily_budget_max == 1
    assert (
        UsageSettings(env_file=None, daily_budget_max=1_000_000).daily_budget_max
        == 1_000_000
    )


async def test_the_budget_ceiling_key_is_registered_and_claimed() -> None:
    """预算上限键在模板与生成的文档分节表都携带声明默认值，向导步骤按前缀认领。"""
    from generate_examples_env import render_env_sections_markdown

    from packages.harness.config.wizard_generators import _STEP_DEFINITIONS
    from packages.harness.config.wizard_parsers import parse_env_template

    declared = {"USAGE_DAILY_BUDGET_MAX": "10000"}
    fields = {f.key: f.default for f in parse_env_template(_BACKEND_ROOT / ".env.example")}
    template_text = (_BACKEND_ROOT / ".env.example").read_text(encoding="utf-8")
    docs_table = render_env_sections_markdown()
    for key, default in declared.items():
        assert fields.get(key) == default, f"{key} 模板值不是声明默认值"
        assert f"{key}={default}" in template_text, f"{key} 模板行未携带声明默认值"
        assert f"`{key}`({default})" in docs_table, f"{key} 文档分节表未携带声明默认值"
    assert any(prefixes == ["USAGE_"] for _name, prefixes in _STEP_DEFINITIONS)


async def test_each_budget_above_the_ceiling_is_refused_by_its_env_key() -> None:
    """任一分面预算高于上限键：聚合构造拒绝且消息点名该分面的运维 env 键与两侧值。"""
    for build, _field, env_key in _BUDGET_FACE_ROWS:
        kwargs = build(1_001)
        kwargs["usage"] = UsageSettings(daily_budget_max=1_000)
        with pytest.raises(ValidationError) as exc_info:
            Settings(**kwargs)
        message = str(exc_info.value)
        tokens = re.split(r"[^A-Za-z0-9_]+", message)
        assert env_key in tokens, (env_key, message)
        assert tokens[tokens.index(env_key) + 1] == "1001", (env_key, message)
        assert "USAGE_DAILY_BUDGET_MAX" in tokens, (env_key, message)
        assert tokens[tokens.index("USAGE_DAILY_BUDGET_MAX") + 1] == "1000", (
            env_key,
            message,
        )


async def test_each_budget_at_the_ceiling_is_accepted() -> None:
    """任一分面预算恰等于上限键：聚合构造接受（预算闸恰好可触发的边界）。"""
    for build, _field, _env_key in _BUDGET_FACE_ROWS:
        kwargs = build(1_000)
        kwargs["usage"] = UsageSettings(daily_budget_max=1_000)
        Settings(**kwargs)


async def test_budgets_within_a_raised_ceiling_are_accepted() -> None:
    """上限键抬高后：各分面预算位于上限之下（1,500 < 2,000）全部接受。"""
    for build, _field, _env_key in _BUDGET_FACE_ROWS:
        kwargs = build(1_500)
        kwargs["usage"] = UsageSettings(daily_budget_max=2_000)
        Settings(**kwargs)


async def test_a_ceiling_below_the_search_defaults_is_refused_naming_the_search_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """上限键低于搜索缺省预算：拒绝点名 SEARCH_DAILY_BUDGET_GLOBAL（不隐式收窄预算）。"""
    monkeypatch.delenv("USAGE_DAILY_BUDGET_MAX", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        Settings(usage=UsageSettings(daily_budget_max=100))
    message = str(exc_info.value)
    tokens = re.split(r"[^A-Za-z0-9_]+", message)
    assert "SEARCH_DAILY_BUDGET_GLOBAL" in tokens, message
    assert tokens[tokens.index("SEARCH_DAILY_BUDGET_GLOBAL") + 1] == "200", message
    assert "USAGE_DAILY_BUDGET_MAX" in tokens, message
    assert tokens[tokens.index("USAGE_DAILY_BUDGET_MAX") + 1] == "100", message

    Settings(
        usage=UsageSettings(daily_budget_max=100),
        search=WebSearchSettings(daily_budget_per_persona=50, daily_budget_global=50),
    )


async def test_the_budget_table_holds_exactly_the_ten_real_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """生产登记表恰含十字面键，且逐键写入 env 后对应分节类读出该值。"""
    from packages.harness.config.models import _DAILY_BUDGET_ROWS

    literal_keys = {row[2] for row in _BUDGET_FACE_ROWS}
    assert len(_BUDGET_FACE_ROWS) == 10
    assert len(_DAILY_BUDGET_ROWS) == 10
    assert {row[2] for row in _DAILY_BUDGET_ROWS} == literal_keys
    for path, field, env_key in _DAILY_BUDGET_ROWS:
        assert env_key in literal_keys
        monkeypatch.setenv(env_key, "7")
        section = _BUDGET_SECTION_CLASSES[path](env_file=None)
        assert getattr(section, field) == 7, (path, field, env_key)


async def test_the_nested_override_path_accepts_a_raised_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """嵌套覆盖键（LLM__DAILY_BUDGET_GLOBAL）抬升预算：上限键同步抬高时聚合构造接受。"""
    monkeypatch.setenv("LLM__DAILY_BUDGET_GLOBAL", "15000")
    instance = Settings(usage=UsageSettings(daily_budget_max=20_000))
    assert instance.llm.daily_budget_global == 15000
    assert instance.usage.daily_budget_max == 20000


async def test_budget_count_page_cap_derives_from_the_ceiling() -> None:
    """页帽 = 上限 ÷ 每页 200 向上取整：整除持平、余一进位、下限一页、上界五千。"""
    assert budget_count_page_cap(10_000) == 50
    assert budget_count_page_cap(10_001) == 51
    assert budget_count_page_cap(1) == 1
    assert budget_count_page_cap(1_000_000) == 5_000


_SUBPROCESS_ENV_BASE: dict[str, str] = {
    "PATH": "/usr/bin:/bin",
    "PYTHONPATH": str(_SRC_ROOT),
    "PYTHONDONTWRITEBYTECODE": "1",
}


async def test_a_raised_ceiling_with_a_raised_budget_imports_and_builds(
    tmp_path: Path,
) -> None:
    """抬高后的上限键与预算键并存：模块照常导入，单例携带抬高后的两值。"""
    script = (
        "import json\n"
        "from packages.harness.config import models\n"
        "singleton = models.settings\n"
        "print(json.dumps({'ceiling': singleton.usage.daily_budget_max, "
        "'budget': singleton.llm.daily_budget_global}))\n"
    )
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        script,
        cwd=_BACKEND_ROOT,
        env={
            **_SUBPROCESS_ENV_BASE,
            "HOME": str(tmp_path),
            "USAGE_DAILY_BUDGET_MAX": "20000",
            "LLM_DAILY_BUDGET_GLOBAL": "15000",
        },
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
    assert proc.returncode == 0, stderr.decode("utf-8", errors="replace")
    assert json.loads(stdout.decode("utf-8")) == {"ceiling": 20000, "budget": 15000}


async def test_a_budget_above_the_ceiling_does_not_fail_the_import(
    tmp_path: Path,
) -> None:
    """预算高于上限键：导入本身不失败，单例首次访问以 CONFIG_INVALID 拒绝并点名键。"""
    script = (
        "import json\n"
        "from packages.harness.config import models\n"
        "print(json.dumps({'imported': True}))\n"
        "try:\n"
        "    _unused = models.settings\n"
        "    print(json.dumps({'refused': False}))\n"
        "except models.BusinessException as exc:\n"
        "    print(json.dumps({'refused': True, 'code': str(exc.code), "
        "'message': exc.message}))\n"
    )
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        script,
        cwd=_BACKEND_ROOT,
        env={
            **_SUBPROCESS_ENV_BASE,
            "HOME": str(tmp_path),
            "USAGE_DAILY_BUDGET_MAX": "1000",
            "LLM_DAILY_BUDGET_GLOBAL": "1500",
        },
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
    assert proc.returncode == 0, stderr.decode("utf-8", errors="replace")
    lines = [line for line in stdout.decode("utf-8").splitlines() if line.startswith("{")]
    payload_first = json.loads(lines[0])
    payload_second = json.loads(lines[1])
    assert payload_first == {"imported": True}
    assert payload_second["refused"] is True
    assert payload_second["code"] == "CONFIG_INVALID"
    assert "LLM_DAILY_BUDGET_GLOBAL" in payload_second["message"]
    assert "USAGE_DAILY_BUDGET_MAX" in payload_second["message"]


async def test_llm_endpoint_env_has_no_route_policies_surface() -> None:
    """env 面不解析 route_policies（结构化路由只在 config.yaml llm 段）。"""
    assert "route_policies" not in LlmEndpointConfig.model_fields


async def test_the_block_keys_are_registered_and_claimed() -> None:
    """组装注入块帽：示例模板携带五个键（缺省等于内置值），向导步骤按前缀认领。"""
    from packages.harness.config import wizard_paths
    from packages.harness.config.wizard_generators import _STEP_DEFINITIONS
    from packages.harness.config.wizard_parsers import parse_env_template

    defaults = {field.key: field.default for field in parse_env_template(wizard_paths.ENV_EXAMPLE)}
    assert defaults["COMPOSE_BLOCK_DIRECTIVES_MAX_CHARS"] == "2000"
    assert defaults["COMPOSE_BLOCK_FACTS_MAX_CHARS"] == "1500"
    assert defaults["COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS"] == "8192"
    assert defaults["COMPOSE_BLOCK_RELATIONSHIP_MAX_CHARS"] == "1200"
    assert defaults["COMPOSE_BLOCK_SKILLS_MAX_CHARS"] == "2000"
    assert any(
        prefixes == ["COMPOSE_BLOCK_"] for _name, prefixes in _STEP_DEFINITIONS
    )


async def test_reminder_settings_defaults_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """提醒投递三键：缺省 3 / 100 / 60.0、env 键逐键读值、0 逐键拒绝。"""
    monkeypatch.delenv("REMINDER_DELIVERY_FAILURE_LIMIT", raising=False)
    monkeypatch.delenv("REMINDER_SCAN_BATCH_LIMIT", raising=False)
    monkeypatch.delenv("REMINDER_SCAN_INTERVAL_SECONDS", raising=False)
    assert ReminderSettings(env_file=None).delivery_failure_limit == 3
    assert ReminderSettings(env_file=None).scan_batch_limit == 100
    assert ReminderSettings(env_file=None).scan_interval_seconds == 60.0
    assert ReminderSettings.model_fields["delivery_failure_limit"].default == 3
    assert ReminderSettings.model_fields["scan_batch_limit"].default == 100
    assert ReminderSettings.model_fields["scan_interval_seconds"].default == 60.0

    monkeypatch.setenv("REMINDER_DELIVERY_FAILURE_LIMIT", "7")
    monkeypatch.setenv("REMINDER_SCAN_BATCH_LIMIT", "90")
    monkeypatch.setenv("REMINDER_SCAN_INTERVAL_SECONDS", "300.0")
    section = ReminderSettings(env_file=None)
    assert section.delivery_failure_limit == 7
    assert section.scan_batch_limit == 90
    assert section.scan_interval_seconds == 300.0

    monkeypatch.delenv("REMINDER_DELIVERY_FAILURE_LIMIT", raising=False)
    monkeypatch.delenv("REMINDER_SCAN_BATCH_LIMIT", raising=False)
    monkeypatch.delenv("REMINDER_SCAN_INTERVAL_SECONDS", raising=False)
    with pytest.raises(ValidationError):
        ReminderSettings(env_file=None, delivery_failure_limit=0)
    with pytest.raises(ValidationError):
        ReminderSettings(env_file=None, scan_batch_limit=0)
    with pytest.raises(ValidationError):
        ReminderSettings(env_file=None, scan_interval_seconds=0)


async def test_reminder_settings_are_registered_and_claimed() -> None:
    """提醒投递三键在模板与生成的文档分节表都携带声明默认值，向导步骤按前缀认领。"""
    from generate_examples_env import render_env_sections_markdown

    from packages.harness.config.wizard_generators import _STEP_DEFINITIONS
    from packages.harness.config.wizard_parsers import parse_env_template

    declared = {
        "REMINDER_DELIVERY_FAILURE_LIMIT": "3",
        "REMINDER_SCAN_BATCH_LIMIT": "100",
        "REMINDER_SCAN_INTERVAL_SECONDS": "60.0",
    }
    fields = {f.key: f.default for f in parse_env_template(_BACKEND_ROOT / ".env.example")}
    template_text = (_BACKEND_ROOT / ".env.example").read_text(encoding="utf-8")
    docs_table = render_env_sections_markdown()
    for key, default in declared.items():
        assert fields.get(key) == default, f"{key} 模板值不是声明默认值"
        assert f"{key}={default}" in template_text, f"{key} 模板行未携带声明默认值"
        assert f"`{key}`({default})" in docs_table, f"{key} 文档分节表未携带声明默认值"
    assert any(prefixes == ["REMINDER_"] for _name, prefixes in _STEP_DEFINITIONS)


async def test_look_at_settings_defaults_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """看图两键：缺省 10485760 / 200、env 键逐键读值、0 逐键拒绝。"""
    monkeypatch.delenv("LOOK_AT_IMAGE_MAX_BYTES", raising=False)
    monkeypatch.delenv("LOOK_AT_QUESTION_MAX_CHARS", raising=False)
    assert LookAtSettings(env_file=None).image_max_bytes == 10_485_760
    assert LookAtSettings(env_file=None).question_max_chars == 200
    assert LookAtSettings.model_fields["image_max_bytes"].default == 10_485_760
    assert LookAtSettings.model_fields["question_max_chars"].default == 200

    monkeypatch.setenv("LOOK_AT_IMAGE_MAX_BYTES", "100")
    monkeypatch.setenv("LOOK_AT_QUESTION_MAX_CHARS", "5")
    section = LookAtSettings(env_file=None)
    assert section.image_max_bytes == 100
    assert section.question_max_chars == 5

    monkeypatch.delenv("LOOK_AT_IMAGE_MAX_BYTES", raising=False)
    monkeypatch.delenv("LOOK_AT_QUESTION_MAX_CHARS", raising=False)
    with pytest.raises(ValidationError):
        LookAtSettings(env_file=None, image_max_bytes=0)
    with pytest.raises(ValidationError):
        LookAtSettings(env_file=None, question_max_chars=0)


async def test_look_at_settings_are_registered_and_claimed() -> None:
    """看图两键在模板与生成的文档分节表都携带声明默认值，向导步骤按前缀认领。"""
    from generate_examples_env import render_env_sections_markdown

    from packages.harness.config.wizard_generators import _STEP_DEFINITIONS
    from packages.harness.config.wizard_parsers import parse_env_template

    declared = {
        "LOOK_AT_IMAGE_MAX_BYTES": "10485760",
        "LOOK_AT_QUESTION_MAX_CHARS": "200",
    }
    fields = {f.key: f.default for f in parse_env_template(_BACKEND_ROOT / ".env.example")}
    template_text = (_BACKEND_ROOT / ".env.example").read_text(encoding="utf-8")
    docs_table = render_env_sections_markdown()
    for key, default in declared.items():
        assert fields.get(key) == default, f"{key} 模板值不是声明默认值"
        assert f"{key}={default}" in template_text, f"{key} 模板行未携带声明默认值"
        assert f"`{key}`({default})" in docs_table, f"{key} 文档分节表未携带声明默认值"
    assert any(prefixes == ["LOOK_AT_"] for _name, prefixes in _STEP_DEFINITIONS)


async def test_tts_text_max_chars_default_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """TTS 文本帽键：缺省 500、env 键读值、0 拒绝（0 与请求面 min_length=1 冲突）。"""
    monkeypatch.delenv("VOICE_TTS_TEXT_MAX_CHARS", raising=False)
    assert TtsSettings(env_file=None).text_max_chars == 500
    assert TtsSettings.model_fields["text_max_chars"].default == 500

    monkeypatch.setenv("VOICE_TTS_TEXT_MAX_CHARS", "10")
    assert TtsSettings(env_file=None).text_max_chars == 10

    monkeypatch.delenv("VOICE_TTS_TEXT_MAX_CHARS", raising=False)
    with pytest.raises(ValidationError):
        TtsSettings(env_file=None, text_max_chars=0)


async def test_asr_stream_keys_defaults_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """流式两键：缺省 32 / 1.0、env 键逐键读值、0 逐键拒绝。"""
    monkeypatch.delenv("VOICE_ASR_STREAM_SEND_QUEUE_MAX", raising=False)
    monkeypatch.delenv("VOICE_ASR_STREAM_CLOSE_TIMEOUT_SECONDS", raising=False)
    assert AsrSettings(env_file=None).stream_send_queue_max == 32
    assert AsrSettings(env_file=None).stream_close_timeout_seconds == 1.0
    assert AsrSettings.model_fields["stream_send_queue_max"].default == 32
    assert AsrSettings.model_fields["stream_close_timeout_seconds"].default == 1.0

    monkeypatch.setenv("VOICE_ASR_STREAM_SEND_QUEUE_MAX", "1")
    monkeypatch.setenv("VOICE_ASR_STREAM_CLOSE_TIMEOUT_SECONDS", "0.05")
    section = AsrSettings(env_file=None)
    assert section.stream_send_queue_max == 1
    assert section.stream_close_timeout_seconds == 0.05

    monkeypatch.delenv("VOICE_ASR_STREAM_SEND_QUEUE_MAX", raising=False)
    monkeypatch.delenv("VOICE_ASR_STREAM_CLOSE_TIMEOUT_SECONDS", raising=False)
    with pytest.raises(ValidationError):
        AsrSettings(env_file=None, stream_send_queue_max=0)
    with pytest.raises(ValidationError):
        AsrSettings(env_file=None, stream_close_timeout_seconds=0)


async def test_realtime_stream_connect_buffer_frames_default_and_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """握手缓冲键：缺省 50、env 键读值、0 拒绝（0 会播种整个 preroll）。"""
    monkeypatch.delenv("REALTIME_VOICE_STREAM_CONNECT_BUFFER_FRAMES", raising=False)
    assert RealtimeVoiceSettings(env_file=None).stream_connect_buffer_frames == 50
    assert RealtimeVoiceSettings.model_fields["stream_connect_buffer_frames"].default == 50

    monkeypatch.setenv("REALTIME_VOICE_STREAM_CONNECT_BUFFER_FRAMES", "7")
    assert RealtimeVoiceSettings(env_file=None).stream_connect_buffer_frames == 7

    monkeypatch.delenv("REALTIME_VOICE_STREAM_CONNECT_BUFFER_FRAMES", raising=False)
    with pytest.raises(ValidationError):
        RealtimeVoiceSettings(env_file=None, stream_connect_buffer_frames=0)


async def test_a_realtime_sentence_above_the_tts_cap_is_refused() -> None:
    """单句帽高于 TTS 文本帽：聚合器拒绝并点名两键；文本帽抬到 1000 时同值通过。"""
    with pytest.raises(ValidationError) as exc_info:
        build_isolated_settings(
            realtime_voice=RealtimeVoiceSettings(env_file=None, sentence_max_chars=600)
        )
    message = str(exc_info.value)
    assert "REALTIME_VOICE_SENTENCE_MAX_CHARS" in message
    assert "VOICE_TTS_TEXT_MAX_CHARS" in message

    raised = build_isolated_settings(
        voice=VoiceSettings(tts=TtsSettings(env_file=None, text_max_chars=1000)),
        realtime_voice=RealtimeVoiceSettings(env_file=None, sentence_max_chars=600),
    )
    assert raised.realtime_voice.sentence_max_chars == 600
    assert raised.voice.tts.text_max_chars == 1000


async def test_intent_shortcut_delay_defaults_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """快径延迟两键：缺省 800 / 1500、env 键逐键读值。"""
    monkeypatch.delenv("INTENT_SHORTCUT_DELAY_MIN_MS", raising=False)
    monkeypatch.delenv("INTENT_SHORTCUT_DELAY_MAX_MS", raising=False)
    assert IntentSettings(env_file=None).shortcut_delay_min_ms == 800
    assert IntentSettings(env_file=None).shortcut_delay_max_ms == 1500

    monkeypatch.setenv("INTENT_SHORTCUT_DELAY_MIN_MS", "300")
    monkeypatch.setenv("INTENT_SHORTCUT_DELAY_MAX_MS", "400")
    section = IntentSettings(env_file=None)
    assert section.shortcut_delay_min_ms == 300
    assert section.shortcut_delay_max_ms == 400


async def test_intent_shortcut_delay_max_below_min_is_refused() -> None:
    """快径延迟：max < min 拒绝并点名两键；相等接受。"""
    with pytest.raises(ValidationError) as exc_info:
        IntentSettings(env_file=None, shortcut_delay_min_ms=400, shortcut_delay_max_ms=300)
    tokens = re.split(r"[^A-Za-z0-9_]+", str(exc_info.value))
    assert "shortcut_delay_min_ms" in tokens, str(exc_info.value)
    assert "400" in tokens, str(exc_info.value)
    assert "shortcut_delay_max_ms" in tokens, str(exc_info.value)
    assert "300" in tokens, str(exc_info.value)

    equal = IntentSettings(env_file=None, shortcut_delay_min_ms=500, shortcut_delay_max_ms=500)
    assert equal.shortcut_delay_min_ms == 500
    assert equal.shortcut_delay_max_ms == 500


async def test_rhythm_typing_duration_cap_default_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """打字帽键：缺省 8000、env 键读值、0 拒绝（0 会静音模拟）。"""
    monkeypatch.delenv("RHYTHM_TYPING_DURATION_CAP_MS", raising=False)
    assert RhythmSettings(env_file=None).typing_duration_cap_ms == 8000
    assert RhythmSettings.model_fields["typing_duration_cap_ms"].default == 8000

    monkeypatch.setenv("RHYTHM_TYPING_DURATION_CAP_MS", "5000")
    assert RhythmSettings(env_file=None).typing_duration_cap_ms == 5000

    monkeypatch.delenv("RHYTHM_TYPING_DURATION_CAP_MS", raising=False)
    with pytest.raises(ValidationError):
        RhythmSettings(env_file=None, typing_duration_cap_ms=0)


async def test_flow_history_limits_defaults_and_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    """心流两上限键：缺省 32 / 32、env 键逐键读值、0 逐键拒绝。"""
    monkeypatch.delenv("FLOW_ARRIVAL_HISTORY_LIMIT", raising=False)
    monkeypatch.delenv("FLOW_BUFFERED_TEXT_LIMIT", raising=False)
    assert FlowGateSettings(env_file=None).arrival_history_limit == 32
    assert FlowGateSettings(env_file=None).buffered_text_limit == 32

    monkeypatch.setenv("FLOW_ARRIVAL_HISTORY_LIMIT", "5")
    monkeypatch.setenv("FLOW_BUFFERED_TEXT_LIMIT", "7")
    section = FlowGateSettings(env_file=None)
    assert section.arrival_history_limit == 5
    assert section.buffered_text_limit == 7

    monkeypatch.delenv("FLOW_ARRIVAL_HISTORY_LIMIT", raising=False)
    monkeypatch.delenv("FLOW_BUFFERED_TEXT_LIMIT", raising=False)
    with pytest.raises(ValidationError):
        FlowGateSettings(env_file=None, arrival_history_limit=0)
    with pytest.raises(ValidationError):
        FlowGateSettings(env_file=None, buffered_text_limit=0)


async def test_flow_buffered_limit_below_merge_max_is_refused() -> None:
    """心流缓冲上限：低于 merge_max_messages 拒绝并点名两键；相等接受。"""
    with pytest.raises(ValidationError) as exc_info:
        FlowGateSettings(env_file=None, buffered_text_limit=3, merge_max_messages=5)
    tokens = re.split(r"[^A-Za-z0-9_]+", str(exc_info.value))
    assert "buffered_text_limit" in tokens, str(exc_info.value)
    assert "3" in tokens, str(exc_info.value)
    assert "merge_max_messages" in tokens, str(exc_info.value)
    assert "5" in tokens, str(exc_info.value)

    accepted = FlowGateSettings(env_file=None, buffered_text_limit=5, merge_max_messages=5)
    assert accepted.buffered_text_limit == 5
    assert accepted.merge_max_messages == 5
