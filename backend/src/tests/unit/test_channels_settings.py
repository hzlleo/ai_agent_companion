"""channels 域 Settings 测试——TELEGRAM_ env 面 / 默认值 / 校验 / 隔离构造。

零真实配置：全局单例读取根 conftest 硬覆盖的 env 值；隔离实例经
``build_isolated_settings`` 显式值构造。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from packages.harness.channels.wechat_gui.wechat_gui_models import WechatGuiSettings
from packages.harness.config.models import (
    ChannelCommonSettings,
    ChannelsSettings,
    DouyinChannelSettings,
    QqChannelSettings,
    Settings,
    SmsForwarderChannelSettings,
    TelegramSettings,
    WhatsAppChannelSettings,
    settings,
)
from packages.harness.config.settings import build_isolated_settings
from packages.harness.tools.browser_models import EvaluateArgsModel

#: TelegramSettings 全量 env 面键（S3 硬覆盖一致性 + 默认值测试清理面）。
_TELEGRAM_ENV_KEYS = (
    "TELEGRAM_ENABLED",
    "TELEGRAM_BOT_TOKEN_ENV",
    "TELEGRAM_API_BASE",
    "TELEGRAM_POLL_TIMEOUT_SECONDS",
    "TELEGRAM_OWNER_CHAT_ID",
    "TELEGRAM_BACKOFF_BASE_SECONDS",
    "TELEGRAM_BACKOFF_MAX_SECONDS",
    "TELEGRAM_RETRY_AFTER_MIN_SECONDS",
    "TELEGRAM_RETRY_AFTER_MAX_SECONDS",
    "TELEGRAM_STATE_DIR",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_TEST_BOT_TOKEN",
)

#: 通道公共容量 env 面键 → 字段名（默认值测试清理 + env 映射面）。
_COMMON_ENV_KEYS: tuple[tuple[str, str, int], ...] = (
    ("CHANNEL_DEDUP_WINDOW_SIZE", "dedup_window_size", 5),
    ("CHANNEL_INBOUND_QUEUE_SIZE", "inbound_queue_size", 7),
    ("CHANNEL_INBOUND_WORKER_COUNT", "inbound_worker_count", 3),
    ("CHANNEL_STATS_INTERVAL_MS", "stats_interval_ms", 1000),
    ("CHANNEL_MEDIA_MAX_REDIRECTS", "media_max_redirects", 1),
    ("CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES", "outbound_attachment_max_bytes", 4096),
)

#: 生成的模板与文档分节表（注册面断言的文件定位）。
_REPO_ROOT = Path(__file__).resolve().parents[4]


async def test_settings_channels_section_maps_env() -> None:
    """channels.telegram 分节与 TELEGRAM_* env 面对齐（conftest 硬覆盖值）。"""
    telegram = settings.channels.telegram
    assert telegram.enabled is False
    assert telegram.bot_token_env == "TELEGRAM_TEST_BOT_TOKEN"
    assert telegram.api_base == "https://api.telegram.org"
    assert telegram.poll_timeout_seconds == 25
    assert telegram.owner_chat_id is None
    assert telegram.backoff_base_seconds == 1.0
    assert telegram.backoff_max_seconds == 60.0
    assert telegram.state_dir == "data/channels"


async def test_telegram_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """TelegramSettings 代码默认值（env 面全清——零 env 依赖形态）。"""
    for key in _TELEGRAM_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    default = TelegramSettings(env_file=None)
    assert default.enabled is False
    assert default.bot_token_env == "TELEGRAM_BOT_TOKEN"
    assert default.api_base == "https://api.telegram.org"
    assert default.poll_timeout_seconds == 25
    assert default.owner_chat_id is None
    assert default.backoff_base_seconds == 1.0
    assert default.backoff_max_seconds == 60.0
    assert default.state_dir == "data/channels"


async def test_telegram_settings_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """TELEGRAM_* env 逐键覆写（字段名 → env 名映射契约）。"""
    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_POLL_TIMEOUT_SECONDS", "50")
    monkeypatch.setenv("TELEGRAM_BACKOFF_BASE_SECONDS", "0.5")
    monkeypatch.setenv("TELEGRAM_BACKOFF_MAX_SECONDS", "30")
    monkeypatch.setenv("TELEGRAM_STATE_DIR", "/tmp/tg-state")
    telegram = TelegramSettings(env_file=None)
    assert telegram.enabled is True
    assert telegram.poll_timeout_seconds == 50
    assert telegram.backoff_base_seconds == 0.5
    assert telegram.backoff_max_seconds == 30.0
    assert telegram.state_dir == "/tmp/tg-state"


async def test_telegram_owner_chat_id_empty_string_normalizes_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """owner_chat_id env 空字符串归一 None（未配置语义）。"""
    monkeypatch.setenv("TELEGRAM_OWNER_CHAT_ID", "")
    assert TelegramSettings(env_file=None).owner_chat_id is None
    monkeypatch.setenv("TELEGRAM_OWNER_CHAT_ID", "12345")
    assert TelegramSettings(env_file=None).owner_chat_id == "12345"


async def test_telegram_backoff_bounds_validation() -> None:
    """退避边界校验：backoff_max < backoff_base 拒绝（装配错误面）。"""
    with pytest.raises(ValidationError):
        TelegramSettings(
            backoff_base_seconds=10.0, backoff_max_seconds=1.0, env_file=None
        )


async def test_telegram_poll_timeout_bounds_validation() -> None:
    """长轮询超时边界：Bot API 上限 50 秒（越界拒绝）。"""
    with pytest.raises(ValidationError):
        TelegramSettings(poll_timeout_seconds=51, env_file=None)
    with pytest.raises(ValidationError):
        TelegramSettings(poll_timeout_seconds=0, env_file=None)


async def test_build_isolated_settings_channels_passthrough() -> None:
    """隔离构造：channels 分节显式透传 + 缺省回退（telegram 关闭形态）。"""
    channels = ChannelsSettings(telegram=TelegramSettings(enabled=True))
    isolated = build_isolated_settings(channels=channels)
    assert isolated.channels is channels
    assert isolated.channels.telegram.enabled is True

    default_isolated = build_isolated_settings()
    assert default_isolated.channels.telegram.enabled is False


async def test_settings_nested_delimiter_overrides_channels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``CHANNELS__TELEGRAM__*`` 嵌套覆写形态（Settings env_nested_delimiter）。"""
    monkeypatch.setenv("CHANNELS__TELEGRAM__ENABLED", "true")
    monkeypatch.setenv("CHANNELS__TELEGRAM__POLL_TIMEOUT_SECONDS", "10")
    fresh = Settings(env_file=None)
    assert fresh.channels.telegram.enabled is True
    assert fresh.channels.telegram.poll_timeout_seconds == 10


async def test_common_caps_defaults_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """公共容量六键：默认值、env 逐键覆写、零值拒绝（ge=1 下界）。"""
    for env_key, _field_name, _value in _COMMON_ENV_KEYS:
        monkeypatch.delenv(env_key, raising=False)
    default = ChannelCommonSettings(env_file=None)
    assert default.dedup_window_size == 1024
    assert default.inbound_queue_size == 64
    assert default.inbound_worker_count == 2
    assert default.stats_interval_ms == 60_000
    assert default.media_max_redirects == 3
    assert default.outbound_attachment_max_bytes == 8_388_608

    for env_key, field_name, value in _COMMON_ENV_KEYS:
        monkeypatch.setenv(env_key, str(value))
        assert getattr(ChannelCommonSettings(env_file=None), field_name) == value

    for field_name in ("dedup_window_size", "inbound_queue_size", "inbound_worker_count",
                       "stats_interval_ms", "media_max_redirects",
                       "outbound_attachment_max_bytes"):
        with pytest.raises(ValidationError):
            ChannelCommonSettings(env_file=None, **{field_name: 0})


async def test_channels_settings_embeds_the_common_face(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ChannelsSettings 挂载 common 分节；嵌套 env 覆写可达该分节。"""
    assert isinstance(ChannelsSettings().common, ChannelCommonSettings)
    monkeypatch.setenv("CHANNELS__COMMON__DEDUP_WINDOW_SIZE", "5")
    monkeypatch.setenv("CHANNELS__COMMON__INBOUND_QUEUE_SIZE", "7")
    fresh = Settings(env_file=None)
    assert fresh.channels.common.dedup_window_size == 5
    assert fresh.channels.common.inbound_queue_size == 7


async def test_the_common_keys_are_registered_and_claimed() -> None:
    """生成的模板与文档分节表登记全部公共容量键（含默认值）。"""
    template = (_REPO_ROOT / "backend" / ".env.example").read_text(encoding="utf-8")
    for env_key, _field_name, _value in _COMMON_ENV_KEYS:
        assert f"{env_key}=" in template
    assert "CHANNEL_DEDUP_WINDOW_SIZE=1024" in template
    assert "CHANNEL_INBOUND_QUEUE_SIZE=64" in template
    assert "CHANNEL_INBOUND_WORKER_COUNT=2" in template
    assert "CHANNEL_STATS_INTERVAL_MS=60000" in template
    assert "CHANNEL_MEDIA_MAX_REDIRECTS=3" in template
    assert "CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES=8388608" in template
    config_doc = (_REPO_ROOT / "docs" / "backend" / "config.md").read_text(encoding="utf-8")
    assert "CHANNELS.COMMON" in config_doc
    assert "`CHANNEL_DEDUP_WINDOW_SIZE`(1024)" in config_doc
    assert "`CHANNEL_INBOUND_QUEUE_SIZE`(64)" in config_doc
    assert "`CHANNEL_INBOUND_WORKER_COUNT`(2)" in config_doc
    assert "`CHANNEL_STATS_INTERVAL_MS`(60000)" in config_doc
    assert "`CHANNEL_MEDIA_MAX_REDIRECTS`(3)" in config_doc
    assert "`CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES`(8388608)" in config_doc
    for env_key, _field_name, _value in _COMMON_ENV_KEYS:
        assert f"`{env_key}`" in config_doc


#: 六个通道设置类的十个体量键：env 键 → 字段名 → 代码默认值（默认值 / env
#: 映射 / 注册面三张断言表共用；默认值均为既有通道行为的等价值）。
_CHANNEL_CAP_FIELDS: tuple[tuple[type, str, str, object], ...] = (
    (QqChannelSettings, "max_body_bytes", "QQ_MAX_BODY_BYTES", 8_388_608),
    (SmsForwarderChannelSettings, "max_body_bytes", "SMS_FORWARDER_MAX_BODY_BYTES", 65_536),
    (
        SmsForwarderChannelSettings,
        "content_dedup_window_ms",
        "SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS",
        120_000,
    ),
    (WhatsAppChannelSettings, "max_body_bytes", "WHATSAPP_MAX_BODY_BYTES", 65_536),
    (WhatsAppChannelSettings, "request_timeout_seconds", "WHATSAPP_REQUEST_TIMEOUT_SECONDS", 15.0),
    (DouyinChannelSettings, "evaluate_max_chars", "DOUYIN_EVALUATE_MAX_CHARS", 262_144),
    (DouyinChannelSettings, "evaluate_timeout_ms", "DOUYIN_EVALUATE_TIMEOUT_MS", 15_000),
    (TelegramSettings, "retry_after_min_seconds", "TELEGRAM_RETRY_AFTER_MIN_SECONDS", 1.0),
    (TelegramSettings, "retry_after_max_seconds", "TELEGRAM_RETRY_AFTER_MAX_SECONDS", 30.0),
    (WechatGuiSettings, "title_mismatch_disable_after", "WECHAT_GUI_TITLE_MISMATCH_DISABLE_AFTER", 3),
)

#: env 覆写面的独特值（逐键互异且不等于任何默认值——env 映射断言可失败于错键）。
_CAP_ENV_OVERRIDES: dict[str, int | float] = {
    "QQ_MAX_BODY_BYTES": 4096,
    "SMS_FORWARDER_MAX_BODY_BYTES": 8192,
    "SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS": 45_000,
    "WHATSAPP_MAX_BODY_BYTES": 16_384,
    "WHATSAPP_REQUEST_TIMEOUT_SECONDS": 7.5,
    "DOUYIN_EVALUATE_MAX_CHARS": 123_456,
    "DOUYIN_EVALUATE_TIMEOUT_MS": 7777,
    "TELEGRAM_RETRY_AFTER_MIN_SECONDS": 2.5,
    "TELEGRAM_RETRY_AFTER_MAX_SECONDS": 45.0,
    "WECHAT_GUI_TITLE_MISMATCH_DISABLE_AFTER": 5,
}


async def test_the_ten_channel_caps_defaults_and_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """十个体量键：默认值、env 逐键覆写、下界拒绝（0 / 越界形态）。"""
    for _cls, _field_name, env_key, _default in _CHANNEL_CAP_FIELDS:
        monkeypatch.delenv(env_key, raising=False)
    for cls, field_name, _env_key, default in _CHANNEL_CAP_FIELDS:
        assert getattr(cls(env_file=None), field_name) == default

    for env_key, override_value in _CAP_ENV_OVERRIDES.items():
        monkeypatch.setenv(env_key, str(override_value))
    for cls, field_name, env_key, _default in _CHANNEL_CAP_FIELDS:
        assert getattr(cls(env_file=None), field_name) == _CAP_ENV_OVERRIDES[env_key]

    zero_rejected_classes = {
        (QqChannelSettings, "max_body_bytes"),
        (SmsForwarderChannelSettings, "max_body_bytes"),
        (WhatsAppChannelSettings, "max_body_bytes"),
        (WhatsAppChannelSettings, "request_timeout_seconds"),
        (TelegramSettings, "retry_after_min_seconds"),
        (TelegramSettings, "retry_after_max_seconds"),
        (WechatGuiSettings, "title_mismatch_disable_after"),
    }
    for cls, field_name in zero_rejected_classes:
        with pytest.raises(ValidationError):
            cls(env_file=None, **{field_name: 0})
    with pytest.raises(ValidationError):
        SmsForwarderChannelSettings(env_file=None, content_dedup_window_ms=-1)
    with pytest.raises(ValidationError):
        DouyinChannelSettings(env_file=None, evaluate_max_chars=1023)
    with pytest.raises(ValidationError):
        DouyinChannelSettings(env_file=None, evaluate_max_chars=1_048_577)
    with pytest.raises(ValidationError):
        DouyinChannelSettings(env_file=None, evaluate_timeout_ms=99)
    with pytest.raises(ValidationError):
        DouyinChannelSettings(env_file=None, evaluate_timeout_ms=120_001)
    assert SmsForwarderChannelSettings(
        env_file=None, content_dedup_window_ms=0
    ).content_dedup_window_ms == 0


def _bound_of(model: type, field_name: str, attribute: str) -> int:
    """从模型字段元数据读取单边数值约束（ge / le——两模型比对面）。"""
    for constraint in model.model_fields[field_name].metadata:
        value = getattr(constraint, attribute, None)
        if value is not None:
            return value
    raise AssertionError(f"{model.__name__}.{field_name} 缺少 {attribute} 约束")


async def test_the_douyin_evaluate_bounds_equal_the_wire_contract() -> None:
    """抖音两个求值旋钮的上下界与浏览器 evaluate 工具 wire 契约一致（不漂移）。"""
    for settings_field, wire_field in (
        ("evaluate_max_chars", "max_chars"),
        ("evaluate_timeout_ms", "timeout_ms"),
    ):
        for side in ("ge", "le"):
            assert _bound_of(DouyinChannelSettings, settings_field, side) == _bound_of(
                EvaluateArgsModel, wire_field, side
            )


async def test_telegram_retry_after_floor_above_ceiling_is_refused() -> None:
    """429 重试延迟下界高于上界：构造拒绝且消息点名两个 env 键；等值合法。"""
    with pytest.raises(ValidationError) as exc_info:
        TelegramSettings(retry_after_min_seconds=31.0, env_file=None)
    assert "TELEGRAM_RETRY_AFTER_MIN_SECONDS" in str(exc_info.value)
    assert "TELEGRAM_RETRY_AFTER_MAX_SECONDS" in str(exc_info.value)
    accepted = TelegramSettings(
        retry_after_min_seconds=30.0, retry_after_max_seconds=30.0, env_file=None
    )
    assert accepted.retry_after_min_seconds == 30.0
    assert accepted.retry_after_max_seconds == 30.0


async def test_the_ten_channel_caps_are_registered_and_claimed() -> None:
    """生成的模板与文档分节表登记全部十个体量键（含默认值）。"""
    template = (_REPO_ROOT / "backend" / ".env.example").read_text(encoding="utf-8")
    config_doc = (_REPO_ROOT / "docs" / "backend" / "config.md").read_text(encoding="utf-8")
    for _cls, _field_name, env_key, _default in _CHANNEL_CAP_FIELDS:
        assert f"{env_key}=" in template
        assert f"`{env_key}`" in config_doc
    for env_key, default in (
        ("QQ_MAX_BODY_BYTES", 8388608),
        ("SMS_FORWARDER_MAX_BODY_BYTES", 65536),
        ("SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS", 120000),
        ("WHATSAPP_MAX_BODY_BYTES", 65536),
        ("WHATSAPP_REQUEST_TIMEOUT_SECONDS", 15.0),
        ("DOUYIN_EVALUATE_MAX_CHARS", 262144),
        ("DOUYIN_EVALUATE_TIMEOUT_MS", 15000),
        ("TELEGRAM_RETRY_AFTER_MIN_SECONDS", 1.0),
        ("TELEGRAM_RETRY_AFTER_MAX_SECONDS", 30.0),
        ("WECHAT_GUI_TITLE_MISMATCH_DISABLE_AFTER", 3),
    ):
        assert f"{env_key}={_stringify_default_for_claim(default)}" in template
        assert f"`{env_key}`({_stringify_default_for_claim(default)})" in config_doc


def _stringify_default_for_claim(default: object) -> str:
    """默认值的模板字符串化（int 原样；float 保留小数位——与生成器同形）。"""
    if isinstance(default, float):
        return repr(default)
    return str(default)
