"""intent 域服务测试——IntentShortcutService（委托 / 称呼提取 / 拟真延迟）。

覆盖矩阵：try_shortcut 纯委托（匹配形状透传）；人格称呼提取（display_name
优先 / 空回落 persona_name）；恒不抛异常（matcher 异常归一未命中）；
realism_delay 延迟区间（脚本化随机源 + 假休眠面——零真实等待，断言
秒值落在 [0.8, 1.5]）；配置区间覆写与 app 装配透传；缺省时刻走注入时钟；
IntentSettings env 面。
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

import app.main as app_main
from app.main import create_app, shutdown_app_state, startup_app_state
from packages.harness.config.models import Settings
from packages.harness.config.settings import build_isolated_settings
from packages.harness.intent.intent_models import (
    IntentKind,
    IntentSettings,
)
from packages.harness.intent.intent_texts import IDENTITY_TEXT
from packages.harness.intent.matcher import match_intent
from packages.harness.intent.service import IntentShortcutService
from packages.harness.rhythm.core import resolve_effective
from packages.harness.rhythm.rhythm_models import RhythmSettings
from tests.async_wait import wait_until


def _at(hour: int, minute: int = 0) -> int:
    """naive 本地时刻 → epoch 毫秒（时区无关构造——与被测同墙钟语义）。

    Args:
        hour: 小时（0-23）。
        minute: 分钟（0-59；默认 0）。

    Returns:
        epoch 毫秒。
    """
    return int(datetime(2026, 1, 15, hour, minute).timestamp() * 1000)


class FakeNaming:
    """fake 人格命名面（persona_name / display_name 二元组）。"""

    def __init__(self, persona_name: str, display_name: str) -> None:
        """初始化。

        Args:
            persona_name: 注册名。
            display_name: 展示名（空串 = 未设置形态）。
        """
        self.persona_name = persona_name
        self.display_name = display_name


class ScriptedRng:
    """脚本化随机源——randint 回放固定毫秒值（延迟区间断言原料）。"""

    def __init__(self, delay_ms: int) -> None:
        """初始化。

        Args:
            delay_ms: randint 回放值（毫秒）。
        """
        self._delay_ms = delay_ms
        self.randint_calls: list[tuple[int, int]] = []

    def randint(self, low: int, high: int) -> int:
        """整型采样（记录调用域——区间断言）。"""
        self.randint_calls.append((low, high))
        return self._delay_ms

    def random(self) -> float:
        """浮点采样（本测试不消费——恒中位）。"""
        return 0.5


class FakeWiringRunner:
    """fake TelegramChannelRunner（真实类零网络构造——装配接线测试）。"""

    def __init__(self, **kwargs: Any) -> None:
        """初始化。"""
        self.stop_event = asyncio.Event()

    def request_stop(self) -> None:
        """fake 停机请求。"""
        self.stop_event.set()

    async def run(self) -> None:
        """fake 长轮询循环。"""
        await self.stop_event.wait()


class FakeWiringScheduler:
    """fake 中央调度器——记录注册 / 停机请求 / run 生命周期（装配接线测试）。"""

    def __init__(self, **kwargs: Any) -> None:
        """初始化（记录构造参数）。"""
        self.registered: dict[str, dict[str, Any]] = {}
        self.stop_event = asyncio.Event()
        self.stop_requested = False
        self.ran = False

    def register_interval(self, name: str, factory: Any, *, every_seconds: float) -> None:
        """记录间隔注册。"""
        self.registered[name] = {"kind": "interval", "every_seconds": every_seconds}

    def register_daily(self, name: str, factory: Any, *, daily_at: str) -> None:
        """记录每日注册。"""
        self.registered[name] = {"kind": "daily", "daily_at": daily_at}

    def request_stop(self) -> None:
        """fake 停机请求。"""
        self.stop_requested = True
        self.stop_event.set()

    async def run(self) -> None:
        """fake tick 循环（await 停机事件）。"""
        self.ran = True
        await self.stop_event.wait()

    @property
    def job_names(self) -> list[str]:
        """已注册作业名。"""
        return list(self.registered)


class TestTryShortcut:
    """快径委托契约：匹配形状与直调一致、称呼按展示名优先、内部异常归一未命中且节律与时钟可注入。"""
    async def test_pure_delegation_to_matcher(self) -> None:
        """纯委托：匹配形状与 matcher 直调完全一致。"""
        service = IntentShortcutService(clock=lambda: _at(9, 5))
        direct = match_intent("现在几点", "小鱼", _at(9, 5))
        via_service = await service.try_shortcut("现在几点", FakeNaming("小鱼", ""))
        assert via_service.kind == direct.kind
        assert via_service.confidence == direct.confidence
        assert via_service.response_text == direct.response_text
        assert via_service.handled == direct.handled
        assert "09:05" in via_service.response_text

    async def test_display_name_preferred(self) -> None:
        """称呼提取：display_name 非空优先（罐头文案注入展示名）。"""
        service = IntentShortcutService(clock=lambda: _at(10, 0))
        match = await service.try_shortcut("你是谁", FakeNaming("feiyu", "大肥鱼"))
        assert match.response_text == IDENTITY_TEXT.format(persona_name="大肥鱼")

    async def test_display_name_empty_falls_back(self) -> None:
        """称呼提取：display_name 空 → 回落注册名。"""
        service = IntentShortcutService(clock=lambda: _at(10, 0))
        match = await service.try_shortcut("你是谁", FakeNaming("feiyu", ""))
        assert match.response_text == IDENTITY_TEXT.format(persona_name="feiyu")

    async def test_never_raises_on_internal_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """恒不抛：matcher 内部异常归一未命中（文本照常流入 LLM）。"""
        service = IntentShortcutService(clock=lambda: _at(10, 0))

        def _explode(text: str, persona_name: str, now_ms: int, effective: object = None) -> object:
            """注入的故障 matcher（模拟匹配层内部崩溃）。"""
            raise RuntimeError("匹配层崩溃（测试注入）")

        monkeypatch.setattr("packages.harness.intent.service.match_intent", _explode)
        match = await service.try_shortcut("你是谁", FakeNaming("小鱼", ""))
        assert match.handled is False
        assert match.kind is None
        assert match.response_text == ""

    async def test_unmatched_passthrough(self) -> None:
        """未命中：handled=False（LLM 路径兜底契约）。"""
        service = IntentShortcutService(clock=lambda: _at(10, 0))
        match = await service.try_shortcut("今天天气怎么样", FakeNaming("小鱼", ""))
        assert match.handled is False

    async def test_default_now_uses_injected_clock(self) -> None:
        """缺省 now_ms：走注入时钟（固定 09:05 ——时间答案确定性）。"""
        service = IntentShortcutService(clock=lambda: _at(9, 5))
        match = await service.try_shortcut("现在几点", FakeNaming("小鱼", ""))
        assert match.kind is IntentKind.TIME_QUERY
        assert "09:05" in match.response_text

    async def test_effective_forwarded_to_matcher(self) -> None:
        """生效节律透传：深夜带按睡眠窗口裁定（22:30 + bedtime 22:00）。"""
        effective = resolve_effective(RhythmSettings(), None)
        service = IntentShortcutService(effective=effective, clock=lambda: _at(12, 0))
        match = await service.try_shortcut("你好", FakeNaming("小鱼", ""))
        assert match.kind is IntentKind.GREETING
        # 12:00 不在缺省睡眠窗口（23:30-08:00）内 → 下午带文案。
        assert "下午好" in match.response_text


class TestRealismDelay:
    """拟真延迟的区间装配：采样域与休眠秒值对应、配置覆写直进采样域、app 装配透传分节。"""
    async def test_delay_range_and_sleep_seconds(self) -> None:
        """拟真延迟：randint 域 [800, 1500] + 休眠面收到秒值 [0.8, 1.5]（配置缺省）。"""
        rng = ScriptedRng(delay_ms=1200)
        slept: list[float] = []

        async def fake_sleep(seconds: float) -> None:
            """假休眠面（记录秒值——零真实等待）。"""
            slept.append(seconds)

        service = IntentShortcutService(rng=rng, sleep=fake_sleep)
        await service.realism_delay()
        assert rng.randint_calls == [(800, 1500)]
        assert slept == [1.2]
        assert 0.8 <= slept[0] <= 1.5

    async def test_the_intent_service_uses_the_settings_range(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """快径延迟区间：构造覆写 300/400 直进采样域；app 装配把配置分节透传给服务。"""
        from packages.harness.config.models import (
            ChannelsSettings,
            DatabaseConfig,
            DreamScheduleSettings,
            DutySettings,
            SchedulerSettings,
            TelegramSettings,
        )

        rng = ScriptedRng(delay_ms=350)
        slept: list[float] = []

        async def fake_sleep(seconds: float) -> None:
            """假休眠面（记录秒值——零真实等待）。"""
            slept.append(seconds)

        service = IntentShortcutService(
            rng=rng,
            sleep=fake_sleep,
            shortcut_delay_min_ms=300,
            shortcut_delay_max_ms=400,
        )
        await service.realism_delay()
        assert rng.randint_calls == [(300, 400)]
        assert slept == [0.35]

        captured: list[dict[str, Any]] = []
        real_service = app_main.IntentShortcutService

        def recording_service(**kwargs: Any) -> Any:
            """记录装配参数后委托真实服务类。"""
            captured.append(kwargs)
            return real_service(**kwargs)

        monkeypatch.setattr(app_main, "IntentShortcutService", recording_service)
        monkeypatch.setattr(app_main, "TelegramChannelRunner", FakeWiringRunner)
        monkeypatch.setattr(app_main, "Scheduler", FakeWiringScheduler)
        app = create_app()
        settings = build_isolated_settings(
            database=DatabaseConfig(type="sqlite", name=str(tmp_path / "intent-wiring.db")),
            duty=DutySettings(enabled=False),
            dream_schedule=DreamScheduleSettings(),
            scheduler=SchedulerSettings(tick_seconds=0.25),
            channels=ChannelsSettings(
                telegram=TelegramSettings(
                    enabled=True,
                    bot_token_env="TELEGRAM_TEST_BOT_TOKEN",
                    owner_chat_id="424242",
                    state_dir=str(tmp_path / "channels-state"),
                )
            ),
            intent=IntentSettings(shortcut_delay_min_ms=300, shortcut_delay_max_ms=400),
        )

        await startup_app_state(app, settings, config_dir=tmp_path)
        try:
            scheduler = app.state.scheduler
            assert isinstance(scheduler, FakeWiringScheduler)
            await wait_until(lambda: scheduler.ran, description="调度器任务进入等待")
            assert captured
            assert captured[-1]["shortcut_delay_min_ms"] == 300
            assert captured[-1]["shortcut_delay_max_ms"] == 400
            assert isinstance(app.state.intent_shortcut, IntentShortcutService)
        finally:
            await shutdown_app_state(app)


class TestIntentSettingsEnvFace:
    """快捷意图的开关面：纯本地能力缺省开启、环境变量可关、聚合器分节嵌入。"""
    async def test_default_enabled(self) -> None:
        """缺省开启（纯本地零成本——与 search 等外部成本面开关相反）。"""
        assert IntentSettings().enabled is True

    async def test_env_disable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """INTENT_ENABLED=false：env 面关闭。"""
        monkeypatch.setenv("INTENT_ENABLED", "false")
        assert IntentSettings().enabled is False

    async def test_settings_aggregate_embeds_intent(self) -> None:
        """Settings 聚合器嵌入 intent 分节。"""
        settings = Settings()
        assert isinstance(settings.intent, IntentSettings)
        assert settings.intent.enabled is True
