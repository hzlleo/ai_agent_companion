"""app 通道装配测试——lifespan 通道层启停（enabled / disabled / fail-fast）。

覆盖矩阵：

    - disabled（缺省）：零通道对象构造（runner / task / router 槽位 None）；
    - enabled + fake runner：任务启动 + background_task_manager 托管 +
      优雅停机（request_stop → 任务收尾）+ 槽位复位；
    - 停机顺序：通道停机先于公共池（LIFO——runner 消费共享 HTTP client）；
    - enabled + 真实类 + token 缺失：启动期 fail fast（CHANNEL_TOKEN_MISSING）；
    - runner 任务异常终止：停机不抛（异常经管理器终态回调恰一条 ERROR）；
    - 排水上限达到通道停机等待：装配期跨值校验 fail loud（CONFIG_INVALID）；
    - runner 无视停机请求：bounded 等待超时后 cancel 兜底。

零真实网络：fake runner 类注入（真实 client/router 构造无网络副作用）；
token 缺失路径用真实类（构造期本地 env 解析，零网络）。
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

import app.main as app_main
from app.main import create_app, shutdown_app_state, startup_app_state
from packages.harness.channels.channel_models import (
    ChannelDeliveryResultModel,
    ChannelType,
    OutboundMessageModel,
)
from packages.harness.channels.channel_service import ChannelRouter
from packages.harness.channels.douyin.douyin_runner import DouyinChannelRunner
from packages.harness.channels.inbound_workers import INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS
from packages.harness.channels.qq.qq_models import Ob11LoginInfoModel
from packages.harness.channels.qq.qq_runner import QqWebhookRunner
from packages.harness.channels.sms_forwarder.sms_runner import SmsForwarderWebhookRunner
from packages.harness.channels.telegram.tg_client import TelegramClient
from packages.harness.channels.telegram.tg_models import TgBotInfoModel
from packages.harness.channels.telegram.tg_runner import TelegramChannelRunner
from packages.harness.channels.wechat_gui.wechat_gui_models import WechatGuiSettings
from packages.harness.channels.wechat_gui.wechat_gui_runner import WechatGuiChannelRunner
from packages.harness.channels.wecom.wecom_runner import WeComChannelRunner
from packages.harness.channels.whatsapp.whatsapp_runner import WhatsAppWebhookRunner
from packages.harness.config.models import (
    ChannelCommonSettings,
    ChannelsSettings,
    DatabaseConfig,
    DouyinChannelSettings,
    QqChannelSettings,
    ServerConfig,
    Settings,
    SmsForwarderChannelSettings,
    TelegramSettings,
    ToolsBrowserSidecarSettings,
    WecomChannelSettings,
    WhatsAppChannelSettings,
)
from packages.harness.config.settings import build_isolated_settings
from packages.harness.core.background_tasks import background_task_manager
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.intent.intent_models import IntentSettings
from packages.harness.intent.service import IntentShortcutService
from packages.harness.rhythm.service import RhythmService
from packages.harness.tools.tool_models import ToolResultModel
from tests.async_wait import drain_loop, wait_until
from tests.log_capture import capture_log_records


def _settings(
    tmp_path: Path,
    *,
    telegram_enabled: bool,
    worker_drain_seconds: float = 3.0,
    channels_timeout_seconds: float = 5.0,
) -> Settings:
    """构造隔离 Settings（tmp SQLite + 可选启用 telegram 通道 + 两个停机键）。"""
    return build_isolated_settings(
        database=DatabaseConfig(type="sqlite", name=str(tmp_path / "app-channels.db")),
        server=ServerConfig(
            shutdown_channel_worker_drain_seconds=worker_drain_seconds,
            shutdown_channels_timeout_seconds=channels_timeout_seconds,
        ),
        channels=ChannelsSettings(
            telegram=TelegramSettings(
                enabled=telegram_enabled,
                bot_token_env="TELEGRAM_TEST_BOT_TOKEN",
                state_dir=str(tmp_path / "channels-state"),
            )
        ),
    )


class FakeRunner:
    """fake TelegramChannelRunner——记录构造参数 / 停机请求 / run 生命周期。"""

    instances: list[FakeRunner] = []

    def __init__(
        self,
        *,
        client: TelegramClient,
        router: ChannelRouter,
        inbound_queue_size: int,
        worker_count: int,
        stats_interval_ms: int,
        worker_drain_timeout_seconds: float = INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS,
        backoff_base_seconds: float,
        backoff_max_seconds: float,
        state_dir: str,
        seen_update_cap: int,
    ) -> None:
        self.client = client
        self.router = router
        self.inbound_queue_size = inbound_queue_size
        self.worker_count = worker_count
        self.stats_interval_ms = stats_interval_ms
        self.worker_drain_timeout_seconds = worker_drain_timeout_seconds
        self.kwargs = {
            "backoff_base_seconds": backoff_base_seconds,
            "backoff_max_seconds": backoff_max_seconds,
            "state_dir": state_dir,
            "seen_update_cap": seen_update_cap,
        }
        self.stop_event = asyncio.Event()
        self.stop_requested = False
        self.ran = False
        FakeRunner.instances.append(self)

    def request_stop(self) -> None:
        """fake 停机请求。"""
        self.stop_requested = True
        self.stop_event.set()

    async def run(self) -> None:
        """fake 长轮询循环（await 停机事件——模拟在途轮询窗口）。"""
        self.ran = True
        await self.stop_event.wait()

    async def send_message(self, message: OutboundMessageModel) -> ChannelDeliveryResultModel:
        """fake 发送面（适配器协议满足）。"""
        return ChannelDeliveryResultModel(
            channel=ChannelType.TELEGRAM, chat_id=message.chat_id, message_ids=["1"]
        )


class ExplodingRunner(FakeRunner):
    """run() 即抛错的 fake（异常终态收割路径）。"""

    async def run(self) -> None:
        """模拟启动即崩溃（如 getMe 之后的致命错误）。"""
        self.ran = True
        raise RuntimeError("runner 崩溃（测试注入）")


class DelayedCrashRunner(FakeRunner):
    """run() 短暂运行后抛错的 fake（停机等待窗口内异常收尾路径）。"""

    async def run(self) -> None:
        """模拟在途崩溃（停机 wait_for 等待期间死亡）。"""
        self.ran = True
        await asyncio.sleep(0.05)  # 真时间语义：模拟停机窗口内在途执行
        raise RuntimeError("在途崩溃（测试注入）")


class GatedCrashRunner(FakeRunner):
    """run() 等到放行事件才抛错的 fake（崩溃时刻由用例掌握——零真实时间）。"""

    def __init__(self, **kwargs: Any) -> None:
        """初始化（放行事件未置位）。"""
        super().__init__(**kwargs)
        self.release = asyncio.Event()

    async def run(self) -> None:
        """等到放行后在途崩溃（崩溃落在用例选定的观察窗内）。"""
        self.ran = True
        await self.release.wait()
        raise RuntimeError("在途崩溃（测试注入）")


class HangingRunner(FakeRunner):
    """无视停机请求的 fake（cancel 兜底路径）。"""

    def request_stop(self) -> None:
        """记录请求但不置位事件（模拟长轮询悬挂）。"""
        self.stop_requested = True

    async def run(self) -> None:
        """永不退出（只有 cancel 能终止）。"""
        self.ran = True
        await asyncio.Event().wait()


@pytest.fixture(autouse=True)
def _reset_fake_runner_instances() -> None:
    """每测试清理 fake runner 类级实例登记。"""
    FakeRunner.instances = []


class TestDisabledByDefault:
    """通道默认关：装配全程零对象构造，三槽位恒空且停机幂等。"""
    async def test_disabled_config_is_noop(self, tmp_path: Path) -> None:
        """disabled：零通道对象构造 + 停机幂等（槽位恒 None）。"""
        app = create_app()
        settings = _settings(tmp_path, telegram_enabled=False)
        await startup_app_state(app, settings, config_dir=tmp_path)
        try:
            assert app.state.channels_runner is None
            assert app.state.channels_task is None
            assert app.state.channels_router is None
        finally:
            await shutdown_app_state(app)
        assert app.state.channels_runner is None
        assert app.state.channels_task is None


class TestEnabledWiring:
    """启用装配：托管的 runner 任务接真实客户端与路由器，停机按通道先行、池库随后收口。"""
    async def test_enabled_starts_managed_runner_task(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """enabled：runner 任务启动 + 托管注册 + 适配器注册 + 真实 client/router。"""
        monkeypatch.setattr(app_main, "TelegramChannelRunner", FakeRunner)
        app = create_app()
        settings = _settings(tmp_path, telegram_enabled=True)
        await startup_app_state(app, settings, config_dir=tmp_path)
        try:
            runner = app.state.channels_runner
            task = app.state.channels_task
            assert isinstance(runner, FakeRunner)
            # create_task 尚未调度——让出控制点等 run() 进入在途等待
            await wait_until(lambda: runner.ran, description="通道 runner 进入等待")
            assert runner.ran is True
            assert task is not None and not task.done()
            assert task in background_task_manager.tasks
            # 真实 client / router 构造 + 适配器注册（发送面可达）
            assert isinstance(runner.client, TelegramClient)
            assert isinstance(runner.router, ChannelRouter)
            assert app.state.channels_router is runner.router
            assert runner.router.active_channels == [ChannelType.TELEGRAM]
            assert runner.kwargs["state_dir"] == str(tmp_path / "channels-state")
        finally:
            await shutdown_app_state(app)
        # 停机：request_stop 已调用 + 任务收尾 + 槽位复位
        assert app.state.channels_runner is None
        assert app.state.channels_task is None
        assert app.state.channels_router is None
        assert runner.stop_requested is True
        assert task is not None and task.done() and task.exception() is None

    async def test_shutdown_order_channels_before_pools(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """停机顺序：channels → pools → db → thread_pool（LIFO 锁定）。"""
        monkeypatch.setattr(app_main, "TelegramChannelRunner", FakeRunner)
        app = create_app()
        settings = _settings(tmp_path, telegram_enabled=True)
        await startup_app_state(app, settings, config_dir=tmp_path)

        order: list[str] = []
        real_channels_stop = app_main._shutdown_channels

        async def traced_channels_stop(app_obj: Any) -> None:
            order.append("channels")
            await real_channels_stop(app_obj)

        monkeypatch.setattr(app_main, "_shutdown_channels", traced_channels_stop)

        manager = app_main.get_pool_manager()
        assert manager is not None
        real_stop = manager.stop

        async def traced_stop() -> None:
            order.append("pools")
            await real_stop()

        manager.stop = traced_stop

        real_close = app_main.close_database

        async def traced_close() -> None:
            order.append("db")
            await real_close()

        monkeypatch.setattr(app_main, "close_database", traced_close)

        real_thread_pool = app_main.shutdown_shared_thread_pool

        def traced_thread_pool(wait: bool = True) -> None:
            order.append("thread_pool")
            real_thread_pool(wait)

        monkeypatch.setattr(app_main, "shutdown_shared_thread_pool", traced_thread_pool)

        await shutdown_app_state(app)
        assert order == ["channels", "pools", "db", "thread_pool"]


class TestFailurePaths:
    """故障路径：缺池 / 缺 token 启动即拒绝，runner 崩溃与悬挂在停机窗内收割且只报一次。"""
    async def test_channels_startup_requires_started_pools(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """装配顺序契约：公共池未启动时 enabled 装配 fail loud（INTERNAL_ERROR）。"""
        monkeypatch.setattr(app_main, "get_pool_manager", lambda: None)
        app = create_app()
        settings = _settings(tmp_path, telegram_enabled=True)
        with pytest.raises(BusinessException) as exc_info:
            await app_main._startup_channels(app, settings)
        assert exc_info.value.code == ErrorCode.INTERNAL_ERROR

    async def test_token_missing_fails_fast_at_startup(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """enabled + token env 缺失：启动期 CHANNEL_TOKEN_MISSING（真实类零网络）。"""
        monkeypatch.delenv("TELEGRAM_TEST_BOT_TOKEN", raising=False)
        app = create_app()
        settings = _settings(tmp_path, telegram_enabled=True)
        with pytest.raises(BusinessException) as exc_info:
            await startup_app_state(app, settings, config_dir=tmp_path)
        assert exc_info.value.code == ErrorCode.CHANNEL_TOKEN_MISSING
        assert "TELEGRAM_TEST_BOT_TOKEN" in exc_info.value.message
        # 前置组件已启动——停机收尾必须幂等可用
        await shutdown_app_state(app)
        assert app.state.channels_runner is None

    async def test_task_termination_harvested_on_shutdown(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """runner 异常终止：停机收割终态不抛（异常只在日志面）。"""
        monkeypatch.setattr(app_main, "TelegramChannelRunner", ExplodingRunner)
        app = create_app()
        settings = _settings(tmp_path, telegram_enabled=True)
        await startup_app_state(app, settings, config_dir=tmp_path)
        task = app.state.channels_task
        assert task is not None
        # 收割终态（return_exceptions——异常只进日志面，不向测试抛出）
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=5.0)
        await shutdown_app_state(app)
        assert app.state.channels_task is None

    async def test_inflight_crash_harvested_during_shutdown_wait(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """停机等待窗口内任务崩溃：异常收割不抛（warning 日志面）。"""
        monkeypatch.setattr(app_main, "TelegramChannelRunner", DelayedCrashRunner)
        app = create_app()
        settings = _settings(tmp_path, telegram_enabled=True)
        await startup_app_state(app, settings, config_dir=tmp_path)
        task = app.state.channels_task
        runner = app.state.channels_runner
        assert task is not None and runner is not None
        await shutdown_app_state(app)
        assert task.done()
        assert task.cancelled() is False
        assert app.state.channels_task is None

    async def test_worker_drain_bound_not_below_the_channel_stop_wait_is_rejected(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """排水上限达到通道停机等待：装配期 CONFIG_INVALID（fail loud）；低于上限照常装配；通道等待为 0 不校验。"""
        monkeypatch.setattr(app_main, "TelegramChannelRunner", FakeRunner)
        app = create_app()
        settings = _settings(
            tmp_path,
            telegram_enabled=True,
            worker_drain_seconds=6.0,
            channels_timeout_seconds=5.0,
        )
        with pytest.raises(BusinessException) as exc_info:
            await startup_app_state(app, settings, config_dir=tmp_path)
        assert exc_info.value.code == ErrorCode.CONFIG_INVALID
        assert "SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS" in exc_info.value.message
        assert (
            f"{settings.server.shutdown_channels_timeout_seconds:g}"
            in exc_info.value.message
        )
        await shutdown_app_state(app)
        assert app.state.channels_runner is None

        below = _settings(
            tmp_path,
            telegram_enabled=True,
            worker_drain_seconds=4.9,
            channels_timeout_seconds=5.0,
        )
        app_below = create_app(below)
        await startup_app_state(app_below, below, config_dir=tmp_path)
        try:
            assert app_below.state.channels_task is not None
            assert app_below.state.channels_runner is not None
        finally:
            await shutdown_app_state(app_below)
        assert app_below.state.channels_task is None

        zero_wait = _settings(
            tmp_path,
            telegram_enabled=True,
            worker_drain_seconds=3.0,
            channels_timeout_seconds=0.0,
        )
        app_zero = create_app(zero_wait)
        await startup_app_state(app_zero, zero_wait, config_dir=tmp_path)
        try:
            assert app_zero.state.channels_task is not None
        finally:
            await shutdown_app_state(app_zero)
        assert app_zero.state.channels_task is None

    async def test_a_crashed_channel_task_is_reported_once(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """runner 在途崩溃：终态回调恰落一条 ERROR（重复注册钩子已删除）。

        sink 在 startup 之后挂接（startup 内 ``setup_logging`` 会重置全部
        handler）；崩溃由用例在 sink 挂好之后放行，ERROR 因此必落在观察窗内。
        """
        monkeypatch.setattr(app_main, "TelegramChannelRunner", GatedCrashRunner)
        app = create_app()
        settings = _settings(tmp_path, telegram_enabled=True)
        await startup_app_state(app, settings, config_dir=tmp_path)
        task = app.state.channels_task
        runner = app.state.channels_runner
        assert task is not None and runner is not None
        with capture_log_records() as records:
            runner.release.set()
            await wait_until(lambda: task.done())
            await drain_loop()
            await shutdown_app_state(app)
        assert task.cancelled() is False
        errors = [record for record in records if record["level"].name == "ERROR"]
        assert len(errors) == 1
        assert errors[0]["function"] == "_log_task_termination"

    async def test_hanging_task_cancelled_after_bounded_wait(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """runner 无视停机请求：bounded 等待超时 → cancel 兜底（任务被取消）。"""
        monkeypatch.setattr(app_main, "TelegramChannelRunner", HangingRunner)
        settings = _settings(
            tmp_path,
            telegram_enabled=True,
            worker_drain_seconds=0.0,
            channels_timeout_seconds=0.05,
        )
        app = create_app(settings)
        await startup_app_state(app, settings, config_dir=tmp_path)
        runner = app.state.channels_runner
        task = app.state.channels_task
        assert runner is not None and task is not None
        await asyncio.wait_for(shutdown_app_state(app), timeout=2.0)
        assert runner.stop_requested is True
        assert task.cancelled() is True
        assert app.state.channels_task is None


class TestRhythmIntentSlots:
    """rhythm / intent 会话性组件装配（通道层槽位契约）。"""

    async def test_disabled_channels_leaves_slots_none(self, tmp_path: Path) -> None:
        """通道全关：rhythm / intent 槽位 None（消费面是通道工厂）。"""
        app = create_app()
        settings = _settings(tmp_path, telegram_enabled=False)
        await startup_app_state(app, settings, config_dir=tmp_path)
        try:
            assert app.state.rhythm_service is None
            assert app.state.intent_shortcut is None
        finally:
            await shutdown_app_state(app)

    async def test_enabled_channels_assembly_and_shared_rng(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """通道启用（INTENT 默认开）：双服务装配 + 单一随机源共享。"""
        monkeypatch.setattr(app_main, "TelegramChannelRunner", FakeRunner)
        app = create_app()
        settings = _settings(tmp_path, telegram_enabled=True)
        await startup_app_state(app, settings, config_dir=tmp_path)
        try:
            rhythm = app.state.rhythm_service
            intent = app.state.intent_shortcut
            assert isinstance(rhythm, RhythmService)
            assert isinstance(intent, IntentShortcutService)
            # 单一随机源共享：intent 拟真延迟与 rhythm 延迟采样同源。
            assert intent._rng is rhythm._rng
        finally:
            await shutdown_app_state(app)
        assert app.state.rhythm_service is None
        assert app.state.intent_shortcut is None

    async def test_intent_disabled_shortcut_slot_none(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """INTENT_ENABLED=false：快径槽位 None（工厂零注入——快径接入前行为）。"""
        monkeypatch.setattr(app_main, "TelegramChannelRunner", FakeRunner)
        app = create_app()
        settings = build_isolated_settings(
            database=DatabaseConfig(type="sqlite", name=str(tmp_path / "app-intent-off.db")),
            channels=ChannelsSettings(
                telegram=TelegramSettings(
                    enabled=True,
                    bot_token_env="TELEGRAM_TEST_BOT_TOKEN",
                    state_dir=str(tmp_path / "channels-state"),
                )
            ),
            intent=IntentSettings(enabled=False),
        )
        await startup_app_state(app, settings, config_dir=tmp_path)
        try:
            assert isinstance(app.state.rhythm_service, RhythmService)
            assert app.state.intent_shortcut is None
        finally:
            await shutdown_app_state(app)


class _CommonCapsTelegramClient:
    """fake TelegramClient——getMe / getUpdates 全本地（装配真实 runner 用）。"""

    def __init__(
        self,
        http_client: Any,
        *,
        bot_token_env: str = "TELEGRAM_TEST_BOT_TOKEN",
        api_base: str = "https://api.telegram.org",
        poll_timeout_seconds: float = 25.0,
        retry_after_min_seconds: float = 1.0,
        retry_after_max_seconds: float = 30.0,
    ) -> None:
        self.bot_token_env = bot_token_env
        self.api_base = api_base
        self.polls: list[int | None] = []

    async def get_me(self) -> TgBotInfoModel:
        """fake 启动校验（恒通过——真实 runner 的 run() 可进入轮询）。"""
        return TgBotInfoModel(id=1, is_bot=True, username="common_caps_bot")

    async def get_updates(self, offset: int | None = None) -> list[Any]:
        """fake 长轮询（空批 + 让出控制点——runner 循环可被停机请求收口）。"""
        await asyncio.sleep(0)
        self.polls.append(offset)
        return []


class _CommonCapsNapCatClient:
    """fake NapCatOneBotClient——get_login_info 全本地（QQ 启动校验用）。"""

    def __init__(self, http_client: Any, **kwargs: Any) -> None:
        self.login_calls = 0

    async def get_login_info(self) -> Ob11LoginInfoModel:
        """fake 登录校验（恒通过——warn-and-continue 面不触发）。"""
        self.login_calls += 1
        return Ob11LoginInfoModel(user_id=10086, nickname="公共容量装配")


class _CommonCapsWeComClient:
    """fake WeComLongConnectionClient——run 等待停机（真实 runner 装配用）。"""

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.stop_event = asyncio.Event()

    def set_callback_handler(self, handler: Any) -> None:
        """fake 回调登记（真实 runner run() 第一步）。"""

    def request_stop(self) -> None:
        """fake 停机请求（放行 run）。"""
        self.stop_event.set()

    async def run(self) -> None:
        """fake supervisor 循环（await 停机事件）。"""
        await self.stop_event.wait()


class _CommonCapsSidecarClient:
    """fake 浏览器 sidecar 客户端——探测 / invoke 全本地（抖音底座注入）。"""

    @property
    def has_token(self) -> bool:
        """fake 持有 token（装配前判据）。"""
        return True

    async def probe_health(self) -> bool:
        """fake 健康探测（恒 True）。"""
        return True

    async def invoke(self, tool: str, arguments: dict[str, Any]) -> ToolResultModel:
        """fake 工具调用（evaluate → 空快照；navigate → ok）。"""
        return ToolResultModel(tool=tool, ok=True, result={"result": {"messages": []}})


class TestCommonCapsWiring:
    """公共容量配置面：六通道装配逐 runner 携带 settings.channels.common。"""

    async def test_the_startup_passes_the_common_caps_to_every_runner(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """全通道启用 + 公共容量独特值：app state 持有的每个 runner 逐项承载。"""
        monkeypatch.setattr(app_main, "TelegramClient", _CommonCapsTelegramClient)
        monkeypatch.setattr(app_main, "NapCatOneBotClient", _CommonCapsNapCatClient)
        monkeypatch.setattr(app_main, "WeComLongConnectionClient", _CommonCapsWeComClient)
        monkeypatch.setattr(
            app_main,
            "build_browser_sidecar_client",
            lambda http_client, settings_face: _CommonCapsSidecarClient(),
        )
        app = create_app()
        settings = build_isolated_settings(
            database=DatabaseConfig(
                type="sqlite", name=str(tmp_path / "app-common-caps.db")
            ),
            server=ServerConfig(
                shutdown_channel_worker_drain_seconds=3.0,
                shutdown_channels_timeout_seconds=5.0,
            ),
            channels=ChannelsSettings(
                telegram=TelegramSettings(
                    enabled=True,
                    bot_token_env="TELEGRAM_TEST_BOT_TOKEN",
                    state_dir=str(tmp_path / "channels-state"),
                ),
                qq=QqChannelSettings(
                    enabled=True,
                    access_token_env="QQ_TEST_ACCESS_TOKEN",
                    webhook_token_env="QQ_TEST_WEBHOOK_TOKEN",
                ),
                sms_forwarder=SmsForwarderChannelSettings(
                    enabled=True,
                    token="test-only-sms-forwarder-token",
                ),
                whatsapp=WhatsAppChannelSettings(
                    enabled=True,
                    verify_token="test-only-verify-token",
                    app_secret="test-only-app-secret",
                    access_token="test-only-access-token",
                    phone_number_id="123456",
                    api_base="http://127.0.0.1:9",
                ),
                wecom=WecomChannelSettings(
                    enabled=True,
                    bot_id="bot-common-caps",
                    secret_env="WECOM_TEST_SECRET",
                ),
                douyin=DouyinChannelSettings(
                    enabled=True,
                    chat_url="",
                    conversation_id="c-common",
                    poll_interval_seconds=0.5,
                ),
                common=ChannelCommonSettings(
                    dedup_window_size=5,
                    inbound_queue_size=7,
                    inbound_worker_count=3,
                    stats_interval_ms=1_000,
                    media_max_redirects=1,
                    outbound_attachment_max_bytes=4096,
                ),
            ),
            tools_browser_sidecar=ToolsBrowserSidecarSettings(
                enabled=True,
                token_env="BROWSER_SIDECAR_TEST_TOKEN",
            ),
        )
        await startup_app_state(app, settings, config_dir=tmp_path)
        try:
            telegram_runner = app.state.channels_runner
            assert isinstance(telegram_runner, TelegramChannelRunner)
            assert telegram_runner._seen_update_cap == 5
            assert telegram_runner._inbound_queue.maxsize == 7
            assert telegram_runner._worker_count == 3
            assert telegram_runner._stats_interval_ms == 1_000

            qq_runner = app.state.channels_qq_runner
            assert isinstance(qq_runner, QqWebhookRunner)
            assert qq_runner._dedup.cap == 5
            assert qq_runner._inbound_queue.maxsize == 7
            assert qq_runner._worker_count == 3
            assert qq_runner._stats_interval_ms == 1_000

            sms_runner = app.state.channels_sms_forwarder_runner
            assert isinstance(sms_runner, SmsForwarderWebhookRunner)
            assert sms_runner._dedup.cap == 5
            assert sms_runner._inbound_queue.maxsize == 7
            assert sms_runner._worker_count == 3
            assert sms_runner._stats_interval_ms == 1_000

            whatsapp_runner = app.state.channels_whatsapp_runner
            assert isinstance(whatsapp_runner, WhatsAppWebhookRunner)
            assert whatsapp_runner._dedup.cap == 5
            assert whatsapp_runner._inbound_queue.maxsize == 7
            assert whatsapp_runner._worker_count == 3
            assert whatsapp_runner._stats_interval_ms == 1_000

            wecom_runner = app.state.channels_wecom_runner
            assert isinstance(wecom_runner, WeComChannelRunner)
            assert wecom_runner._dedup._capacity == 5
            assert wecom_runner._inbound_queue.maxsize == 7
            assert wecom_runner._worker_count == 3
            assert wecom_runner._stats_interval_ms == 1_000
            assert wecom_runner._media_max_redirects == 1
            assert wecom_runner._outbound_attachment_max_bytes == 4096

            douyin_runner = app.state.channels_douyin_runner
            assert isinstance(douyin_runner, DouyinChannelRunner)
            assert douyin_runner._dedup.size == 0
            assert douyin_runner._dedup._capacity == 5
        finally:
            await shutdown_app_state(app)


class TestResendBudgetWiring:
    """重发预算接线：重试次数与预算秒数自配置面传入延迟重发适配器。"""
    async def test_the_startup_passes_the_resend_budget_to_the_adapter(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """装配把两个重发预算键从 TelegramSettings 交给延迟重发适配器。"""
        monkeypatch.setattr(app_main, "TelegramClient", _CommonCapsTelegramClient)
        monkeypatch.setattr(app_main, "NapCatOneBotClient", _CommonCapsNapCatClient)
        monkeypatch.setattr(app_main, "WeComLongConnectionClient", _CommonCapsWeComClient)
        monkeypatch.setattr(
            app_main,
            "build_browser_sidecar_client",
            lambda http_client, settings_face: _CommonCapsSidecarClient(),
        )
        app = create_app()
        settings = build_isolated_settings(
            database=DatabaseConfig(
                type="sqlite", name=str(tmp_path / "app-resend-budget.db")
            ),
            server=ServerConfig(
                shutdown_channel_worker_drain_seconds=3.0,
                shutdown_channels_timeout_seconds=5.0,
            ),
            channels=ChannelsSettings(
                telegram=TelegramSettings(
                    enabled=True,
                    bot_token_env="TELEGRAM_TEST_BOT_TOKEN",
                    state_dir=str(tmp_path / "channels-state"),
                    retry_attempts=4,
                    retry_budget_seconds=12.5,
                ),
                qq=QqChannelSettings(
                    enabled=True,
                    access_token_env="QQ_TEST_ACCESS_TOKEN",
                    webhook_token_env="QQ_TEST_WEBHOOK_TOKEN",
                ),
                sms_forwarder=SmsForwarderChannelSettings(
                    enabled=True,
                    token="test-only-sms-forwarder-token",
                ),
                whatsapp=WhatsAppChannelSettings(
                    enabled=True,
                    verify_token="test-only-verify-token",
                    app_secret="test-only-app-secret",
                    access_token="test-only-access-token",
                    phone_number_id="123456",
                    api_base="http://127.0.0.1:9",
                ),
                wecom=WecomChannelSettings(
                    enabled=True,
                    bot_id="bot-resend-budget",
                    secret_env="WECOM_TEST_SECRET",
                ),
                douyin=DouyinChannelSettings(
                    enabled=True,
                    chat_url="",
                    conversation_id="c-resend-budget",
                    poll_interval_seconds=0.5,
                ),
                common=ChannelCommonSettings(
                    dedup_window_size=5,
                    inbound_queue_size=7,
                    inbound_worker_count=3,
                    stats_interval_ms=1_000,
                    media_max_redirects=1,
                    outbound_attachment_max_bytes=4096,
                ),
            ),
            tools_browser_sidecar=ToolsBrowserSidecarSettings(
                enabled=True,
                token_env="BROWSER_SIDECAR_TEST_TOKEN",
            ),
        )
        await startup_app_state(app, settings, config_dir=tmp_path)
        try:
            adapter = app.state.channels_resend_adapter
            assert adapter._retry_attempts == 4
            assert adapter._retry_budget_seconds == 12.5
        finally:
            await shutdown_app_state(app)


class _CapsTelegramClient:
    """fake TelegramClient——getMe / getUpdates 全本地（记录重试延迟边界）。"""

    def __init__(
        self,
        http_client: Any,
        *,
        bot_token_env: str = "TELEGRAM_TEST_BOT_TOKEN",
        api_base: str = "https://api.telegram.org",
        poll_timeout_seconds: float = 25.0,
        retry_after_min_seconds: float = 1.0,
        retry_after_max_seconds: float = 30.0,
    ) -> None:
        self.retry_after_min_seconds = retry_after_min_seconds
        self.retry_after_max_seconds = retry_after_max_seconds
        self.polls: list[int | None] = []

    async def get_me(self) -> TgBotInfoModel:
        """fake 启动校验（恒通过——真实 runner 的 run() 可进入轮询）。"""
        return TgBotInfoModel(id=1, is_bot=True, username="channel_caps_bot")

    async def get_updates(self, offset: int | None = None) -> list[Any]:
        """fake 长轮询（空批 + 让出控制点——runner 循环可被停机请求收口）。"""
        await asyncio.sleep(0)
        self.polls.append(offset)
        return []


class TestChannelCapsWiring:
    """各通道容量旋钮逐消费面承载：轮询边界 / 去重窗 / 超时 / 求值上限各归其主。"""
    async def test_the_startup_passes_the_channel_caps_to_every_consumer(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """体帽 / 内容窗 / 请求超时 / 求值旋钮 / 重试边界 / 停采阈值逐消费面承载。"""
        monkeypatch.setattr(app_main, "TelegramClient", _CapsTelegramClient)
        monkeypatch.setattr(
            app_main,
            "build_browser_sidecar_client",
            lambda http_client, settings_face: _CommonCapsSidecarClient(),
        )

        async def _healthy_probe(self: Any) -> bool:
            """fake 沙盒健康探测（恒 True——真实客户端构造保留）。"""
            return True

        monkeypatch.setattr(
            app_main.WechatGuiSandboxClient, "probe_health", _healthy_probe
        )
        app = create_app()
        settings = build_isolated_settings(
            database=DatabaseConfig(
                type="sqlite", name=str(tmp_path / "app-channel-caps.db")
            ),
            server=ServerConfig(
                shutdown_channel_worker_drain_seconds=3.0,
                shutdown_channels_timeout_seconds=5.0,
            ),
            channels=ChannelsSettings(
                telegram=TelegramSettings(
                    enabled=True,
                    bot_token_env="TELEGRAM_TEST_BOT_TOKEN",
                    state_dir=str(tmp_path / "channels-state"),
                    retry_after_min_seconds=2.5,
                    retry_after_max_seconds=45.0,
                ),
                sms_forwarder=SmsForwarderChannelSettings(
                    enabled=True,
                    token="test-only-sms-forwarder-token",
                    content_dedup_window_ms=45_000,
                ),
                whatsapp=WhatsAppChannelSettings(
                    enabled=True,
                    verify_token="test-only-verify-token",
                    app_secret="test-only-app-secret",
                    access_token="test-only-access-token",
                    phone_number_id="123456",
                    api_base="http://127.0.0.1:9",
                    request_timeout_seconds=7.5,
                ),
                douyin=DouyinChannelSettings(
                    enabled=True,
                    chat_url="",
                    conversation_id="c-caps",
                    poll_interval_seconds=0.5,
                    evaluate_max_chars=123_456,
                    evaluate_timeout_ms=7_777,
                ),
                wechat_gui=WechatGuiSettings(
                    enabled=True,
                    token="test-only-wechat-gui-token",
                    contacts_json='[{"remark_name": "小林"}]',
                    title_mismatch_disable_after=2,
                ),
            ),
            tools_browser_sidecar=ToolsBrowserSidecarSettings(
                enabled=True,
                token_env="BROWSER_SIDECAR_TEST_TOKEN",
            ),
        )
        await startup_app_state(app, settings, config_dir=tmp_path)
        try:
            telegram_runner = app.state.channels_runner
            assert isinstance(telegram_runner, TelegramChannelRunner)
            assert telegram_runner._client.retry_after_min_seconds == 2.5
            assert telegram_runner._client.retry_after_max_seconds == 45.0

            sms_runner = app.state.channels_sms_forwarder_runner
            assert isinstance(sms_runner, SmsForwarderWebhookRunner)
            assert sms_runner._content_dedup_window_ms == 45_000

            whatsapp_adapter = app.state.channels_router.get_adapter(
                ChannelType.WHATSAPP
            )
            assert whatsapp_adapter.client._timeout == httpx.Timeout(7.5)

            douyin_runner = app.state.channels_douyin_runner
            assert isinstance(douyin_runner, DouyinChannelRunner)
            assert douyin_runner._client._evaluate_max_chars == 123_456
            assert douyin_runner._client._evaluate_timeout_ms == 7_777

            gui_runner = app.state.channels_wechat_gui_runner
            assert isinstance(gui_runner, WechatGuiChannelRunner)
            assert gui_runner._title_mismatch_disable_after == 2
        finally:
            await shutdown_app_state(app)
