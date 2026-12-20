"""telegram 出站 429 延迟重发适配器测试——fake 调度器 / 注入休眠 / MockTransport（零真实网络）。

覆盖矩阵（十四例）：

    - 预算算术：多次重发（次数 / 双预算轴内）、时间耗尽（超预算那次不
      开始）、次数 / 时间边界（严格大于）、夹取延迟进排程；
    - 非阻塞：路由器路径首次 429 即返回（注入休眠零调用、作业未触发），
      同批第二聊天照常被路由；
    - 等待面：注入休眠记录延迟后送达 / 耗尽抛最后一次 429（发送次数
      等于次数预算）；
    - 不可重试形态立即上抛且调度器零接触；
    - 调度器缺失 / 排程抛错降级为预算内联等待；
    - 停机后 429 直接上抛、零排程、未决作业到期即丢弃；
    - 附件：附件失败被 runner 收容（零排程）；文本 429 重发全程附件
      只 POST 一次；
    - 剩余段：重发单位是未送达段（首段文字只出现在一次 POST 体）且
      不携带引用回复；
    - 值班与提醒：预算内送达给终态成功；一直限流收敛为 FAILED /
      mark_failed 一次。
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

import packages.harness.persona.orm as persona_orm  # noqa: F401  模型注册副作用导入（共享建表）
import packages.harness.reminders.orm as reminders_orm  # noqa: F401  模型注册副作用导入（共享建表）
from packages.harness.channels.channel_models import (
    ChannelAttachmentKind,
    ChannelDeliveryResultModel,
    ChannelMessageAttachment,
    ChannelType,
    InboundMessageModel,
    OutboundMessageModel,
)
from packages.harness.channels.channel_service import ChannelRouter
from packages.harness.channels.telegram.tg_client import TelegramClient
from packages.harness.channels.telegram.tg_models import (
    TgBotInfoModel,
    TgChatModel,
    TgMessageModel,
    TgSendMessageResult,
    TgUpdateModel,
    TgUserModel,
)
from packages.harness.channels.telegram.tg_resend import TelegramResendAdapter
from packages.harness.channels.telegram.tg_runner import TelegramChannelRunner
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.database.engine import db_engine_holder
from packages.harness.database.session import session_scope
from packages.harness.duty.duty_service import DutyOwnerDelivery, DutyService
from packages.harness.persona.dtos import PersonaCreateDTO
from packages.harness.persona.service import PersonaService, bind_persona_context
from packages.harness.reminders.job import build_reminder_scan_job
from packages.harness.reminders.models import (
    ReminderCreateModel,
    ReminderRecordDTO,
    ReminderStatus,
)
from packages.harness.reminders.service import ReminderService

_TOKEN_ENV = "TELEGRAM_TEST_BOT_TOKEN"

_REMINDER_NOW_MS = 1_000

_REMINDER_OWNER_CHAT_ID = "owner-chat-1"


class RecordingSleep:
    """注入休眠——记录延迟序列（立即返回——零真实等待）。"""

    def __init__(self) -> None:
        """初始化。"""
        self.delays: list[float] = []

    async def __call__(self, seconds: float) -> None:
        """记录延迟秒数。"""
        self.delays.append(seconds)


class FakeScheduler:
    """fake 调度器门面（记录一次性作业——测试手动触发）。"""

    def __init__(self) -> None:
        """初始化。"""
        self.jobs: list[tuple[str, Any, int]] = []

    def schedule_once(self, name: str, factory: Any, *, delay_ms: int) -> str:
        """记录排程请求。"""
        self.jobs.append((name, factory, delay_ms))
        return name


class ExplodingScheduler(FakeScheduler):
    """schedule_once 恒抛错的调度器（降级路径驱动）。"""

    def schedule_once(self, name: str, factory: Any, *, delay_ms: int) -> str:
        """恒抛错。"""
        raise RuntimeError("排程面不可用（测试注入）")


class ScriptedRunner:
    """fake runner 发送面——脚本化结局（异常或结果），耗尽后按需复读末项。"""

    def __init__(self, scripts: list[Any], *, repeat_last: bool = False) -> None:
        """初始化。"""
        self.scripts = list(scripts)
        self.repeat_last = repeat_last
        self.calls: list[OutboundMessageModel] = []
        self._last: Any = None

    async def send_message(self, message: OutboundMessageModel) -> ChannelDeliveryResultModel:
        """弹出下一脚本（异常上抛 / 结果返回；耗尽时复读末项或成功）。"""
        self.calls.append(message)
        if self.scripts:
            script = self.scripts.pop(0)
            self._last = script
        elif self.repeat_last and self._last is not None:
            script = self._last
        else:
            script = None
        if isinstance(script, Exception):
            raise script
        if script is not None:
            return script
        return ChannelDeliveryResultModel(
            channel=ChannelType.TELEGRAM, chat_id=message.chat_id, message_ids=["1"]
        )


def _rate_limited(retry_after: float, **extra: Any) -> BusinessException:
    """构造可重试 429 形态的业务异常（详情携带夹取后的秒数）。"""
    details: dict[str, Any] = {"status_code": 429, "retry_after": retry_after}
    details.update(extra)
    return BusinessException(code=ErrorCode.CHANNEL_API_ERROR, details=details)


def _ok_result(chat_id: str = "10086") -> ChannelDeliveryResultModel:
    """构造送达结果。"""
    return ChannelDeliveryResultModel(
        channel=ChannelType.TELEGRAM, chat_id=chat_id, message_ids=["1"]
    )


def _make_adapter(
    runner: Any,
    *,
    attempts: int = 2,
    budget: float = 30.0,
    scheduler: Any = "default",
    sleep: RecordingSleep | None = None,
) -> TelegramResendAdapter:
    """构造被测适配器（scheduler 缺省给 fake——None 表示真不排程）。"""
    if isinstance(scheduler, str):
        scheduler = FakeScheduler()
    return TelegramResendAdapter(
        runner=runner,
        retry_attempts=attempts,
        retry_budget_seconds=budget,
        scheduler_provider=(lambda: scheduler) if scheduler is not None else None,
        sleep=sleep if sleep is not None else RecordingSleep(),
    )


async def _fire(scheduler: FakeScheduler, index: int) -> None:
    """手动触发第 index 个排程作业（模拟到期）。"""
    _, factory, _ = scheduler.jobs[index]
    await factory()


def _ok_response(message_id: int = 900) -> httpx.Response:
    """构造 sendMessage / 媒体方法 ok 响应。"""
    return httpx.Response(
        200, json={"ok": True, "result": {"message_id": message_id, "chat": {"id": 1, "type": "private"}}}
    )


def _tg_429(retry_after: float) -> httpx.Response:
    """构造 429 JSON 响应。"""
    return httpx.Response(
        429,
        json={
            "ok": False,
            "error_code": 429,
            "description": "Too Many Requests",
            "parameters": {"retry_after": retry_after},
        },
    )


class _PostRecorder:
    """MockTransport 处理器——按脚本弹响应并记录方法计数与 JSON 体。"""

    def __init__(self, responses: list[httpx.Response]) -> None:
        """初始化。"""
        self.responses = responses
        self.counts: dict[str, int] = {}
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """记录一次 POST 并弹出脚本响应。"""
        method = request.url.path.rsplit("/", 1)[-1]
        self.counts[method] = self.counts.get(method, 0) + 1
        if request.content:
            try:
                self.bodies.append(json.loads(request.content))
            except ValueError:
                self.bodies.append({})
        return self.responses.pop(0)


def _make_chain(
    responses: list[httpx.Response],
    tmp_path: Path,
    *,
    attempts: int = 2,
    budget: float = 30.0,
    scheduler: Any = "default",
    sleep: RecordingSleep | None = None,
    bounds: tuple[float, float] = (1.0, 30.0),
) -> tuple[TelegramResendAdapter, _PostRecorder]:
    """构造真实 client + runner + 适配器链（POST 计数与请求体可观测）。"""
    recorder = _PostRecorder(responses)
    client = TelegramClient(
        httpx.AsyncClient(transport=httpx.MockTransport(recorder)),
        bot_token_env=_TOKEN_ENV,
        retry_after_min_seconds=bounds[0],
        retry_after_max_seconds=bounds[1],
    )
    runner = TelegramChannelRunner(
        client=client,
        router=ChannelRouter(chat_service_factory=_noop_chat_service_factory),
        inbound_queue_size=4,
        worker_count=1,
        stats_interval_ms=60000,
        state_dir=str(tmp_path),
        seen_update_cap=8,
    )
    adapter = _make_adapter(
        runner, attempts=attempts, budget=budget, scheduler=scheduler, sleep=sleep
    )
    return adapter, recorder


def _noop_chat_service_factory() -> Any:
    """路由器构造占位工厂（发送面不触 ChatService）。"""
    return object()


def _update(update_id: int, *, chat_id: int) -> TgUpdateModel:
    """构造 message update（指定会话）。"""
    return TgUpdateModel(
        update_id=update_id,
        message=TgMessageModel(
            message_id=update_id * 10,
            chat=TgChatModel(id=chat_id, type="private"),
            from_user=TgUserModel(id=7),
            text="你好",
            date=1731000000,
        ),
    )


class _PollClient:
    """fake 轮询 client——恒空批次；发送面脚本化（首次 429）。"""

    def __init__(self) -> None:
        """初始化。"""
        self.polled = asyncio.Event()
        self.send_calls: list[dict[str, Any]] = []
        self._send_scripts: list[Any] = [_rate_limited(7.0)]

    async def get_me(self) -> TgBotInfoModel:
        """fake getMe。"""
        return TgBotInfoModel(id=42, username="companion_bot", first_name="C")

    async def get_updates(self, *, offset: int | None = None) -> list[TgUpdateModel]:
        """恒空批次（首次取数置事件；让出控制点防饿死事件循环）。"""
        await asyncio.sleep(0)
        self.polled.set()
        return []

    async def send_message(self, **kwargs: Any) -> list[TgSendMessageResult]:
        """发送面脚本化（本用例恒 429）。"""
        self.send_calls.append(kwargs)
        script = self._send_scripts.pop(0) if self._send_scripts else self._send_scripts
        if isinstance(script, Exception):
            raise script
        return [
            TgSendMessageResult(message_id=900, chat=TgChatModel(id=1, type="private"))
        ]


class _ResendRoutingRouter:
    """fake 路由器——首聊天经适配器发送面（429 → deferred），次聊天仅记录。"""

    def __init__(self) -> None:
        """初始化（adapter 由测试回填——构造顺序循环）。"""
        self.adapter: TelegramResendAdapter | None = None
        self.handled: list[str] = []
        self.both_handled = asyncio.Event()

    async def handle_inbound(self, message: InboundMessageModel) -> ChannelDeliveryResultModel:
        """首聊天走出站发送（首次 429 即返回），次聊天仅记录。"""
        if self.adapter is not None and message.chat_id == "10086":
            await self.adapter.send_message(
                OutboundMessageModel(chat_id=message.chat_id, text="回复甲")
            )
        self.handled.append(message.chat_id)
        if {"10086", "20086"} <= set(self.handled):
            self.both_handled.set()
        return ChannelDeliveryResultModel(
            channel=message.channel, chat_id=message.chat_id, message_ids=[]
        )


class TestScheduledBudget:
    """排程预算算术：次数与秒数双轴内放行，超限那次不开始，夹取延迟原样进排程。"""
    async def test_multi_resend_within_count_and_time_budget(self) -> None:
        """次数 4 / 预算 10：429(3) 连续三次全部放行——三次 3000ms 排程、四次发送。"""
        runner = ScriptedRunner(
            [
                _rate_limited(3.0),
                _rate_limited(3.0),
                _rate_limited(3.0),
                _ok_result(),
            ]
        )
        scheduler = FakeScheduler()
        adapter = _make_adapter(runner, attempts=4, budget=10.0, scheduler=scheduler)
        result = await adapter.send_message(OutboundMessageModel(chat_id="10086", text="长话"))
        assert result.deferred is True
        assert result.message_ids == []
        assert [job[2] for job in scheduler.jobs] == [3000]
        assert len(runner.calls) == 1
        await _fire(scheduler, 0)
        assert len(runner.calls) == 2
        assert [job[2] for job in scheduler.jobs] == [3000, 3000]
        await _fire(scheduler, 1)
        assert len(runner.calls) == 3
        assert [job[2] for job in scheduler.jobs] == [3000, 3000, 3000]
        await _fire(scheduler, 2)
        assert len(runner.calls) == 4
        assert len(scheduler.jobs) == 3

    async def test_time_budget_exhaustion_skips_the_last_delay(self) -> None:
        """次数 4 / 预算 10：429(6) 第二次 6+6 超预算——那次重发不开始。"""
        runner = ScriptedRunner([_rate_limited(6.0), _rate_limited(6.0)])
        scheduler = FakeScheduler()
        adapter = _make_adapter(runner, attempts=4, budget=10.0, scheduler=scheduler)
        result = await adapter.send_message(OutboundMessageModel(chat_id="10086", text="长话"))
        assert result.deferred is True
        assert [job[2] for job in scheduler.jobs] == [6000]
        await _fire(scheduler, 0)
        assert len(runner.calls) == 2
        assert len(scheduler.jobs) == 1

    async def test_budget_boundary_is_strictly_greater(self) -> None:
        """预算 6 时 429(3) 两次都放得下（3 次发送）；预算 5.9 第二次被拒。"""
        fitting_runner = ScriptedRunner(
            [_rate_limited(3.0), _rate_limited(3.0), _ok_result()]
        )
        fitting_scheduler = FakeScheduler()
        fitting_adapter = _make_adapter(
            fitting_runner, attempts=4, budget=6.0, scheduler=fitting_scheduler
        )
        await fitting_adapter.send_message(
            OutboundMessageModel(chat_id="10086", text="长话")
        )
        await _fire(fitting_scheduler, 0)
        await _fire(fitting_scheduler, 1)
        assert len(fitting_runner.calls) == 3
        assert len(fitting_scheduler.jobs) == 2

        refused_runner = ScriptedRunner([_rate_limited(3.0), _rate_limited(3.0)])
        refused_scheduler = FakeScheduler()
        refused_adapter = _make_adapter(
            refused_runner, attempts=4, budget=5.9, scheduler=refused_scheduler
        )
        await refused_adapter.send_message(
            OutboundMessageModel(chat_id="10086", text="长话")
        )
        await _fire(refused_scheduler, 0)
        assert len(refused_runner.calls) == 2
        assert len(refused_scheduler.jobs) == 1

    async def test_clamped_delay_reaches_the_scheduler(self, tmp_path: Path) -> None:
        """夹取流（界 2.0/5.0）：120 → 5000ms、1 → 2000ms 进排程。"""
        sleep = RecordingSleep()
        scheduler = FakeScheduler()
        recorder_responses = [
            _tg_429(120),
            _ok_response(1),
            _tg_429(1),
            _ok_response(2),
        ]
        adapter, recorder = _make_chain(
            recorder_responses,
            tmp_path,
            scheduler=scheduler,
            sleep=sleep,
            bounds=(2.0, 5.0),
        )
        first = await adapter.send_message(
            OutboundMessageModel(chat_id="10086", text="一")
        )
        assert first.deferred is True
        assert [job[2] for job in scheduler.jobs] == [5000]
        await _fire(scheduler, 0)
        second = await adapter.send_message(
            OutboundMessageModel(chat_id="10086", text="二")
        )
        assert second.deferred is True
        assert [job[2] for job in scheduler.jobs] == [5000, 2000]
        await _fire(scheduler, 1)
        assert sleep.delays == []
        assert recorder.counts.get("sendMessage") == 4


class TestNonBlockingRouterPath:
    """非阻塞路由路径：首次限流即刻受理返回，后续聊天不受未决重发阻塞。"""
    async def test_router_path_returns_before_the_delay_elapses(self) -> None:
        """路由器路径首次 429 即返回：注入休眠零调用、作业未触发即已受理。"""
        runner = ScriptedRunner([_rate_limited(7.0), _ok_result()])
        scheduler = FakeScheduler()
        sleep = RecordingSleep()
        adapter = _make_adapter(runner, scheduler=scheduler, sleep=sleep)
        result = await adapter.send_message(
            OutboundMessageModel(chat_id="10086", text="回复")
        )
        assert result.deferred is True
        assert sleep.delays == []
        assert len(scheduler.jobs) == 1
        assert len(runner.calls) == 1

    async def test_second_chat_routes_while_first_chat_resend_is_pending(
        self, tmp_path: Path
    ) -> None:
        """首聊天重发未决（作业未触发）时次聊天照常被 worker 路由。"""
        client = _PollClient()
        router = _ResendRoutingRouter()
        scheduler = FakeScheduler()
        sleep = RecordingSleep()
        runner = TelegramChannelRunner(
            client=client,
            router=router,
            inbound_queue_size=4,
            worker_count=2,
            stats_interval_ms=60000,
            state_dir=str(tmp_path),
            seen_update_cap=8,
            sleep=sleep,
        )
        adapter = TelegramResendAdapter(
            runner=runner,
            retry_attempts=2,
            retry_budget_seconds=30.0,
            scheduler_provider=lambda: scheduler,
            sleep=sleep,
        )
        router.adapter = adapter
        task = asyncio.create_task(runner.run())
        try:
            await asyncio.wait_for(client.polled.wait(), timeout=5.0)
            await runner._process_updates([_update(1, chat_id=10086), _update(2, chat_id=20086)])
            await asyncio.wait_for(router.both_handled.wait(), timeout=5.0)
            assert set(router.handled) == {"10086", "20086"}
            assert len(scheduler.jobs) == 1
            assert len(client.send_calls) == 1
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=5.0)


class TestWaitingFace:
    """等待送达面：限流时内联休眠后送达，预算耗尽则原样上抛最后一次限流。"""
    async def test_wait_face_sleeps_inline_then_delivers(self) -> None:
        """等待面 429(7) 后 200：注入休眠记录 7.0、deferred=False、两次发送。"""
        runner = ScriptedRunner([_rate_limited(7.0), _ok_result()])
        scheduler = FakeScheduler()
        sleep = RecordingSleep()
        adapter = _make_adapter(runner, scheduler=scheduler, sleep=sleep)
        result = await adapter.send_message(
            OutboundMessageModel(chat_id="10086", text="回复", wait_delivery=True)
        )
        assert result.deferred is False
        assert result.message_ids == ["1"]
        assert sleep.delays == [7.0]
        assert len(runner.calls) == 2
        assert scheduler.jobs == []

    async def test_wait_face_exhaustion_raises_the_last_429(self, tmp_path: Path) -> None:
        """等待面一直 429：抛 CHANNEL_API_ERROR、发送次数等于次数预算。"""
        responses = [_tg_429(5), _tg_429(5)]
        scheduler = FakeScheduler()
        sleep = RecordingSleep()
        adapter, recorder = _make_chain(
            responses, tmp_path, scheduler=scheduler, sleep=sleep
        )
        with pytest.raises(BusinessException) as exc_info:
            await adapter.send_message(
                OutboundMessageModel(chat_id="10086", text="回复", wait_delivery=True)
            )
        assert exc_info.value.code == ErrorCode.CHANNEL_API_ERROR
        assert exc_info.value.details is not None
        assert exc_info.value.details["status_code"] == 429
        assert exc_info.value.details["retry_after"] == 5.0
        assert recorder.counts.get("sendMessage") == 2
        assert sleep.delays == [5.0]
        assert scheduler.jobs == []


class TestNotRetryable:
    """不可重试形态：缺延迟值的限流与其他故障立即上抛，排程面零接触。"""
    async def test_not_retryable_forms_raise_without_scheduling(self) -> None:
        """无 retry_after 的 429 / 其他状态码 / 令牌缺失：立即上抛且调度器零接触。"""
        scheduler = FakeScheduler()
        cases = [
            BusinessException(
                code=ErrorCode.CHANNEL_API_ERROR, details={"status_code": 429}
            ),
            BusinessException(
                code=ErrorCode.CHANNEL_API_ERROR, details={"status_code": 500}
            ),
            BusinessException(code=ErrorCode.CHANNEL_TOKEN_MISSING, details={}),
        ]
        for script in cases:
            runner = ScriptedRunner([script])
            adapter = _make_adapter(runner, scheduler=scheduler)
            with pytest.raises(BusinessException) as exc_info:
                await adapter.send_message(
                    OutboundMessageModel(chat_id="10086", text="回复")
                )
            assert exc_info.value is script
        assert scheduler.jobs == []


class TestSchedulerDegradation:
    """调度器降级：缺失或排程抛错都退回预算内联等待，送达语义不变。"""
    async def test_missing_scheduler_degrades_to_inline_wait(self) -> None:
        """调度器缺失：降级预算内联等待——注入休眠 7.0、送达、deferred=False。"""
        runner = ScriptedRunner([_rate_limited(7.0), _ok_result()])
        sleep = RecordingSleep()
        adapter = _make_adapter(runner, scheduler=None, sleep=sleep)
        result = await adapter.send_message(
            OutboundMessageModel(chat_id="10086", text="回复")
        )
        assert result.deferred is False
        assert result.message_ids == ["1"]
        assert sleep.delays == [7.0]
        assert len(runner.calls) == 2

    async def test_raising_schedule_once_degrades_to_inline_wait(self) -> None:
        """schedule_once 抛错：同形降级——内联 7.0 后送达。"""
        runner = ScriptedRunner([_rate_limited(7.0), _ok_result()])
        sleep = RecordingSleep()
        adapter = _make_adapter(runner, scheduler=ExplodingScheduler(), sleep=sleep)
        result = await adapter.send_message(
            OutboundMessageModel(chat_id="10086", text="回复")
        )
        assert result.deferred is False
        assert result.message_ids == ["1"]
        assert sleep.delays == [7.0]
        assert len(runner.calls) == 2


class TestStopRequested:
    """停机契约：请求停止后限流直接上抛不排程，未决作业到期即丢弃计数。"""
    async def test_stop_makes_429_raise_and_never_schedules(self) -> None:
        """停机后 429 直接上抛、零排程；已排程的未决作业到期即丢弃。"""
        runner = ScriptedRunner([_rate_limited(7.0), _rate_limited(7.0)])
        scheduler = FakeScheduler()
        adapter = _make_adapter(runner, scheduler=scheduler)
        pending = await adapter.send_message(
            OutboundMessageModel(chat_id="10086", text="回复")
        )
        assert pending.deferred is True
        assert len(scheduler.jobs) == 1
        adapter.request_stop()
        assert adapter._dropped_pending == 1
        calls_after_stop_request = len(runner.calls)
        with pytest.raises(BusinessException) as exc_info:
            await adapter.send_message(
                OutboundMessageModel(chat_id="10086", text="再发一条")
            )
        assert exc_info.value.details is not None
        assert exc_info.value.details["retry_after"] == 7.0
        assert len(runner.calls) == calls_after_stop_request + 1
        assert len(scheduler.jobs) == 1
        await _fire(scheduler, 0)
        assert len(runner.calls) == calls_after_stop_request + 1
        assert adapter._dropped_pending == 1


class TestAttachments:
    """附件语义：附件限流不排程只承载失败结果，文本重发全程附件仅投一次。"""
    async def test_attachment_failure_is_contained_without_scheduling(
        self, tmp_path: Path
    ) -> None:
        """文本好 + 附件 429：逐附件 ok=False 承载、调度器零接触。"""
        responses = [
            _ok_response(1),
            _tg_429(2),
        ]
        scheduler = FakeScheduler()
        adapter, recorder = _make_chain(responses, tmp_path, scheduler=scheduler)
        result = await adapter.send_message(
            OutboundMessageModel(
                chat_id="10086",
                text="图来了",
                attachments=[
                    ChannelMessageAttachment(
                        kind=ChannelAttachmentKind.IMAGE,
                        url="https://example.com/cat.jpg",
                    )
                ],
            )
        )
        assert result.deferred is False
        assert result.attachment_results[0].ok is False
        assert recorder.counts.get("sendPhoto") == 1
        assert scheduler.jobs == []

    async def test_text_429_resend_posts_the_attachment_exactly_once(
        self, tmp_path: Path
    ) -> None:
        """文本 429 后重发送达：附件全程只 POST 一次（随剩余段首投）。"""
        responses = [
            _tg_429(1),
            _ok_response(2),
            _ok_response(3),
        ]
        scheduler = FakeScheduler()
        adapter, recorder = _make_chain(responses, tmp_path, scheduler=scheduler)
        result = await adapter.send_message(
            OutboundMessageModel(
                chat_id="10086",
                text="图来了",
                attachments=[
                    ChannelMessageAttachment(
                        kind=ChannelAttachmentKind.IMAGE,
                        url="https://example.com/cat.jpg",
                    )
                ],
            )
        )
        assert result.deferred is True
        await _fire(scheduler, 0)
        assert recorder.counts.get("sendMessage") == 2
        assert recorder.counts.get("sendPhoto") == 1


class TestRemainderResend:
    """剩余段重发：单位是未送达段，已投首段不重复出现且续投不带引用。"""
    async def test_resend_unit_is_the_undelivered_remainder(self, tmp_path: Path) -> None:
        """三段文本第二段 429：首段文字只出现在一次 POST 体、重发不带引用回复。"""
        segment_a = "甲" * 2500
        segment_b = "乙" * 2500
        segment_c = "丙" * 2500
        text = f"{segment_a}\n{segment_b}\n{segment_c}"
        responses = [
            _ok_response(1),
            _tg_429(1),
            _ok_response(2),
            _ok_response(3),
        ]
        scheduler = FakeScheduler()
        adapter, recorder = _make_chain(responses, tmp_path, scheduler=scheduler)
        result = await adapter.send_message(
            OutboundMessageModel(
                chat_id="10086", text=text, reply_to_message_id="42"
            )
        )
        assert result.deferred is True
        assert recorder.counts.get("sendMessage") == 2
        assert sum(1 for body in recorder.bodies if body.get("text") == segment_a) == 1
        first_body = recorder.bodies[0]
        assert first_body["reply_to_message_id"] == 42
        await _fire(scheduler, 0)
        assert recorder.counts.get("sendMessage") == 4
        assert sum(1 for body in recorder.bodies if body.get("text") == segment_a) == 1
        assert sum(1 for body in recorder.bodies if body.get("text") == segment_c) == 1
        assert all("reply_to_message_id" not in body for body in recorder.bodies[2:])


class TestDutyDelivery:
    """值班投递：预算内送达记成功终态，持续限流收敛为失败终态。"""
    async def test_duty_report_reaches_terminal_state_within_budget(self) -> None:
        """值班：429 后 200 送达给 SENT；一直 429 预算耗尽收敛 FAILED。"""
        delivered_adapter = _make_adapter(
            ScriptedRunner([_rate_limited(1.0), _ok_result()]), scheduler=None
        )
        delivered = await self._deliver_via_duty(delivered_adapter, "值班报告")
        assert delivered is DutyOwnerDelivery.SENT

        exhausted_adapter = _make_adapter(
            ScriptedRunner([_rate_limited(1.0)], repeat_last=True), scheduler=None
        )
        exhausted = await self._deliver_via_duty(exhausted_adapter, "值班报告")
        assert exhausted is DutyOwnerDelivery.FAILED

    @staticmethod
    async def _deliver_via_duty(adapter: TelegramResendAdapter, text: str) -> DutyOwnerDelivery:
        """经值班服务的属主投递面驱动适配器（真实 DutyService + 轻量占位依赖）。"""
        router = ChannelRouter(chat_service_factory=_noop_chat_service_factory)
        router.register_adapter(ChannelType.TELEGRAM, adapter)
        service = DutyService(
            gateway=object(),
            registry=object(),
            memory_service=object(),
            persona_service=object(),
            channel_router=router,
            owner_chat_id="10086",
            report_to_owner=True,
        )
        return await service._deliver_owner_report(text)


@pytest.fixture
async def db_session(shared_db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """共享 SQLite 引擎安装 holder + 逐测试会话（真实回写事务面）。"""
    db_engine_holder.async_engine = shared_db_engine
    db_engine_holder.session_factory = async_sessionmaker(
        bind=shared_db_engine, expire_on_commit=False
    )
    db_engine_holder.owner_token = None
    async with session_scope() as session:
        yield session
    db_engine_holder.reset()


async def _create_primary_persona(db_session: AsyncSession) -> int:
    """创建并设为主人格（扫描作业作用域来源）。"""
    service = PersonaService()
    created = await service.create(
        db_session,
        PersonaCreateDTO.model_validate(
            {
                "name": "tg-resend-primary",
                "status": "active",
                "card": {"name": "大肥鱼", "first_mes": "你回来啦！"},
            }
        ),
    )
    await service.set_primary(db_session, created.id)
    return created.id


async def _seed_reminder(db_session: AsyncSession, persona_id: int) -> int:
    """铺底一条到期待投递提醒（返回主键）。"""
    async with bind_persona_context(persona_id):
        record = await ReminderService().create(
            db_session,
            ReminderCreateModel(title="喝水", due_at_ms=_REMINDER_NOW_MS - 1),
        )
    return record.id


async def _fetch(
    db_session: AsyncSession, persona_id: int, reminder_id: int
) -> ReminderRecordDTO:
    """按人格作用域读取提醒行终态。"""
    async with bind_persona_context(persona_id):
        return await ReminderService().get(db_session, reminder_id)


def _reminder_router(adapter: TelegramResendAdapter) -> ChannelRouter:
    """构造真实路由器并注册被测适配器。"""
    router = ChannelRouter(chat_service_factory=_noop_chat_service_factory)
    router.register_adapter(ChannelType.TELEGRAM, adapter)
    return router


class TestReminderDelivery:
    """提醒投递：预算内标记已发且零失败计数，长期限流只记一次失败仍待下轮。"""
    async def test_reminder_marks_delivered_within_budget(
        self, db_session: AsyncSession
    ) -> None:
        """提醒：429 后 200 预算内送达——标已发、零失败计数。"""
        persona_id = await _create_primary_persona(db_session)
        reminder_id = await _seed_reminder(db_session, persona_id)
        adapter = _make_adapter(
            ScriptedRunner([_rate_limited(1.0), _ok_result()]), scheduler=None
        )
        job = build_reminder_scan_job(
            reminder_service=ReminderService(),
            persona_service=PersonaService(),
            channel_router=_reminder_router(adapter),
            owner_chat_id=_REMINDER_OWNER_CHAT_ID,
            session_factory=session_scope,
            clock=lambda: _REMINDER_NOW_MS,
        )
        await job()
        record = await _fetch(db_session, persona_id, reminder_id)
        assert record.status is ReminderStatus.DELIVERED
        assert record.delivery_attempts == 0

    async def test_reminder_marks_failed_once_when_limited_forever(
        self, db_session: AsyncSession
    ) -> None:
        """提醒：一直 429 预算耗尽——mark_failed 一次（仍 pending 等下轮）。"""
        persona_id = await _create_primary_persona(db_session)
        reminder_id = await _seed_reminder(db_session, persona_id)
        adapter = _make_adapter(
            ScriptedRunner([_rate_limited(1.0)], repeat_last=True), scheduler=None
        )
        job = build_reminder_scan_job(
            reminder_service=ReminderService(),
            persona_service=PersonaService(),
            channel_router=_reminder_router(adapter),
            owner_chat_id=_REMINDER_OWNER_CHAT_ID,
            session_factory=session_scope,
            clock=lambda: _REMINDER_NOW_MS,
        )
        await job()
        record = await _fetch(db_session, persona_id, reminder_id)
        assert record.status is ReminderStatus.PENDING
        assert record.delivery_attempts == 1
