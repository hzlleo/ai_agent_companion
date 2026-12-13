"""harness/config Settings 测试——env 面 / 聚合 / 隔离构造 / 日志映射 / 连接串。

零真实配置：全局单例读取根 conftest 硬覆盖的 env 值；隔离实例经
``build_isolated_settings`` 显式值构造。
"""

from __future__ import annotations

import os

import pytest
from pydantic import ValidationError

from packages.harness.channels.inbound_workers import (
    INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS,
)
from packages.harness.config.models import (
    DatabaseConfig,
    LlmEndpointConfig,
    LogConfig,
    PoolsConfig,
    SeekDBSettings,
    ServerConfig,
    Settings,
    settings,
)
from packages.harness.config.settings import build_isolated_settings
from packages.harness.core.logging_models import LoggingConfig
from packages.harness.usage.budget_limits import DAILY_BUDGET_MAX, budget_count_capacity
from packages.harness.voice.voiceprint_models import VoiceprintSettings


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


async def test_llm_daily_budget_effective_ceiling_validation() -> None:
    """LLM 日预算上限：单源常量通过，常量 + 1 拒绝。"""
    assert (
        LlmEndpointConfig(daily_budget_global=DAILY_BUDGET_MAX).daily_budget_global
        == DAILY_BUDGET_MAX
    )
    assert (
        LlmEndpointConfig(daily_budget_persona=DAILY_BUDGET_MAX).daily_budget_persona
        == DAILY_BUDGET_MAX
    )
    with pytest.raises(ValidationError):
        LlmEndpointConfig(daily_budget_global=DAILY_BUDGET_MAX + 1)
    with pytest.raises(ValidationError):
        LlmEndpointConfig(daily_budget_persona=DAILY_BUDGET_MAX + 1)


async def test_daily_budget_limit_is_single_source_across_config_and_counters() -> None:
    """配置 le 上限与两处预算计数器的页容量同源（单一常量）。"""
    from packages.harness.config.models import AsrSettings, TtsSettings
    from packages.harness.llm import gateway
    from packages.harness.voice import voice_budget

    assert gateway.BUDGET_COUNT_PAGE_LIMIT == voice_budget.BUDGET_COUNT_PAGE_LIMIT
    assert gateway.BUDGET_COUNT_PAGE_CAP == voice_budget.BUDGET_COUNT_PAGE_CAP
    assert (
        gateway.BUDGET_COUNT_PAGE_LIMIT * gateway.BUDGET_COUNT_PAGE_CAP
        == DAILY_BUDGET_MAX
    )
    assert budget_count_capacity() == DAILY_BUDGET_MAX

    checked = 0
    for model in (LlmEndpointConfig, TtsSettings, AsrSettings, VoiceprintSettings):
        for name, field in model.model_fields.items():
            if not name.startswith("daily_budget_"):
                continue
            le_values = [
                getattr(meta, "le", None)
                for meta in field.metadata
                if getattr(meta, "le", None) is not None
            ]
            assert le_values == [DAILY_BUDGET_MAX], (model.__name__, name, le_values)
            checked += 1
    assert checked == 8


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
    assert defaults["COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS"] == "2400"
    assert defaults["COMPOSE_BLOCK_RELATIONSHIP_MAX_CHARS"] == "1200"
    assert defaults["COMPOSE_BLOCK_SKILLS_MAX_CHARS"] == "2000"
    assert any(
        prefixes == ["COMPOSE_BLOCK_"] for _name, prefixes in _STEP_DEFINITIONS
    )
