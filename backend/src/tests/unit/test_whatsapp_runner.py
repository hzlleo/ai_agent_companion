"""WhatsApp runner 测试——有界队列 / wamid 去重 / 丢弃计数 / 服务窗 / 生命周期。

零真实网络与零真实等待：路由器为进程内 fake（事件门控），时钟为可推进
伪时钟；断言只依赖队列读数与事件门，不使用固定 sleep。
"""

from __future__ import annotations

import asyncio
from typing import Any

from loguru import logger

from packages.harness.channels.channel_models import (
    ChannelDeliveryResultModel,
    ChannelType,
    InboundMessageModel,
)
from packages.harness.channels.whatsapp.whatsapp_models import WhatsAppServiceWindow
from packages.harness.channels.whatsapp.whatsapp_runner import WhatsAppWebhookRunner
from packages.harness.config.models import ChannelCommonSettings
from tests.async_wait import drain_loop, wait_until
from tests.log_capture import capture_log_records

_WAIT_TIMEOUT: float = 5.0


class _Clock:
    """可推进的测试时钟（epoch 毫秒——观测节流 / 时间戳输入）。"""

    def __init__(self, now_ms: int = 1_731_000_000_000) -> None:
        self.now_ms = now_ms

    def __call__(self) -> int:
        return self.now_ms

    def advance_ms(self, delta_ms: int) -> None:
        self.now_ms += delta_ms


class RecordingRouter:
    """fake 路由器（记录入站；可选闸门阻塞在途处理；记录在途取消）。"""

    def __init__(self, *, hold: asyncio.Event | None = None) -> None:
        self.received: list[InboundMessageModel] = []
        self.started = asyncio.Event()
        self.cancelled = 0
        self._hold = hold

    async def handle_inbound(self, message: InboundMessageModel) -> ChannelDeliveryResultModel:
        self.started.set()
        if self._hold is not None:
            try:
                await self._hold.wait()
            except asyncio.CancelledError:
                self.cancelled += 1
                raise
        self.received.append(message)
        return ChannelDeliveryResultModel(
            channel=ChannelType.WHATSAPP,
            chat_id=message.chat_id,
            message_ids=[],
        )


class _FailOnceRouter:
    """fake 路由器（首条抛异常、后续正常处理——worker 隔离验证）。"""

    def __init__(self) -> None:
        self.attempted: list[str] = []
        self.handled: list[str] = []
        self.second_handled = asyncio.Event()

    async def handle_inbound(self, message: InboundMessageModel) -> ChannelDeliveryResultModel:
        self.attempted.append(message.message_id)
        if len(self.attempted) == 1:
            raise RuntimeError("首条处理失败")
        self.handled.append(message.message_id)
        self.second_handled.set()
        return ChannelDeliveryResultModel(
            channel=ChannelType.WHATSAPP,
            chat_id=message.chat_id,
            message_ids=[],
        )


def _message_entry(
    *,
    wamid: str,
    text: str = "你好",
    sender: str = "15551234567",
    timestamp: str = "1731000000",
) -> dict[str, Any]:
    """构造单条 messages[] 条目（测试直供形态）。"""
    return {
        "from": sender,
        "id": wamid,
        "timestamp": timestamp,
        "type": "text",
        "text": {"body": text},
    }


def _payload(
    *,
    wamid: str = "wamid.TEST-1",
    text: str = "你好",
    sender: str = "15551234567",
    timestamp: str = "1731000000",
    statuses: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """构造单消息 webhook 载荷（测试直供形态）。"""
    value: dict[str, Any] = {
        "metadata": {"phone_number_id": "123456"},
        "messages": [
            _message_entry(
                wamid=wamid, text=text, sender=sender, timestamp=timestamp
            )
        ],
    }
    if statuses is not None:
        value["statuses"] = statuses
    return {"entry": [{"changes": [{"field": "messages", "value": value}]}]}


def _runner(
    *,
    router: Any,
    clock: _Clock,
    service_window: WhatsAppServiceWindow | None = None,
    dedup_capacity: int = 8,
    inbound_queue_size: int = 4,
    worker_count: int = 1,
    stats_interval_ms: int = 1_000,
    owner_numbers: frozenset[str] = frozenset(),
    worker_drain_timeout_seconds: float = 3.0,
) -> WhatsAppWebhookRunner:
    """构造被测 runner（小容量队列——过载用例）。"""
    return WhatsAppWebhookRunner(
        router=router,
        service_window=service_window or WhatsAppServiceWindow(),
        owner_numbers=owner_numbers,
        dedup_capacity=dedup_capacity,
        inbound_queue_size=inbound_queue_size,
        worker_count=worker_count,
        stats_interval_ms=stats_interval_ms,
        clock=clock,
        worker_drain_timeout_seconds=worker_drain_timeout_seconds,
    )


class TestQueueBackpressure:
    """入站背压：队列满即丢弃并逐条计数告警且不登记去重，重复推送按首见吸收，状态回执只计数不入队。"""
    async def test_default_queue_and_worker_come_from_settings(self) -> None:
        """Settings 默认值构造：队列容量 64 / worker 2（四 runner 同面）。"""
        default = ChannelCommonSettings(env_file=None)
        runner = _runner(
            router=RecordingRouter(),
            clock=_Clock(),
            dedup_capacity=default.dedup_window_size,
            inbound_queue_size=default.inbound_queue_size,
            worker_count=default.inbound_worker_count,
            stats_interval_ms=default.stats_interval_ms,
        )
        assert runner._inbound_queue.maxsize == 64
        assert runner._worker_count == 2
        assert runner._dedup.cap == 1024

    async def test_queue_overflow_drops_counts_and_logs(self) -> None:
        """队列满：丢弃 + 计数 + ERROR 含 wamid / 深度；不登记去重。"""
        runner = _runner(
            router=RecordingRouter(), clock=_Clock(), inbound_queue_size=2
        )
        assert runner.submit(_payload(wamid="wamid.1")) is True
        assert runner.submit(_payload(wamid="wamid.2")) is True
        captured: list[str] = []
        handler_id = logger.add(lambda message: captured.append(str(message)), level="ERROR")
        try:
            assert runner.submit(_payload(wamid="wamid.3")) is False
        finally:
            logger.remove(handler_id)
        assert runner.dropped_inbound == 1
        assert runner.pending_inbound == 2
        assert any(
            "WhatsApp 入站队列已满" in message
            and "wamid.3" in message
            and "depth=2" in message
            and "dropped=1" in message
            for message in captured
        )

    async def test_batch_overflow_counts_every_remaining_message(self) -> None:
        """批内满队：首条入队，其余每条分别计数 + ERROR（各自 wamid / 累计）。"""
        runner = _runner(
            router=RecordingRouter(), clock=_Clock(), inbound_queue_size=1
        )
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messages": [
                                    _message_entry(wamid="wamid.B1"),
                                    _message_entry(wamid="wamid.B2"),
                                    _message_entry(wamid="wamid.B3"),
                                ]
                            },
                        }
                    ]
                }
            ]
        }
        captured: list[str] = []
        handler_id = logger.add(lambda message: captured.append(str(message)), level="ERROR")
        try:
            assert runner.submit(payload) is False
        finally:
            logger.remove(handler_id)
        assert runner.pending_inbound == 1
        assert runner.dropped_inbound == 2
        assert any(
            "WhatsApp 入站队列已满" in message
            and "wamid.B2" in message
            and "depth=1" in message
            and "dropped=1" in message
            for message in captured
        )
        assert any(
            "WhatsApp 入站队列已满" in message
            and "wamid.B3" in message
            and "depth=1" in message
            and "dropped=2" in message
            for message in captured
        )

    async def test_dropped_message_leaves_dedup_unregistered(self) -> None:
        """丢弃不登记去重：同 wamid 再次到达时不被去重窗拦截。"""
        runner = _runner(
            router=RecordingRouter(), clock=_Clock(), inbound_queue_size=1
        )
        assert runner.submit(_payload(wamid="wamid.10")) is True
        assert runner.submit(_payload(wamid="wamid.11")) is False
        assert runner.dropped_inbound == 1
        runner._inbound_queue.get_nowait()
        assert runner.submit(_payload(wamid="wamid.11")) is True
        assert runner.pending_inbound == 1
        assert runner.dropped_inbound == 1

    async def test_duplicate_wamid_absorbed_by_dedup(self) -> None:
        """同 wamid 重复推送只入队一次（首见登记）。"""
        runner = _runner(router=RecordingRouter(), clock=_Clock())
        assert runner.submit(_payload(wamid="wamid.20")) is True
        assert runner.submit(_payload(wamid="wamid.20")) is True
        assert runner.pending_inbound == 1

    async def test_status_events_counted_without_enqueue(self) -> None:
        """状态回执：只累计 status_events_ignored，不入队。"""
        runner = _runner(router=RecordingRouter(), clock=_Clock())
        status_only = {
            "entry": [
                {
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "statuses": [
                                    {"id": "wamid.A", "status": "delivered"},
                                    {"id": "wamid.B", "status": "read"},
                                ]
                            },
                        }
                    ]
                }
            ]
        }
        assert runner.submit(status_only) is False
        assert runner.pending_inbound == 0
        assert runner.status_events_ignored == 2

    async def test_multi_message_payload_enqueues_all(self) -> None:
        """单次推送含多条消息：全部入队（各自 wamid 独立）。"""
        runner = _runner(router=RecordingRouter(), clock=_Clock(), inbound_queue_size=4)
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messages": [
                                    _message_entry(wamid="wamid.A"),
                                    _message_entry(wamid="wamid.B"),
                                ]
                            },
                        }
                    ]
                }
            ]
        }
        assert runner.submit(payload) is True
        assert runner.pending_inbound == 2


class TestServiceWindowRecord:
    """服务窗原料：入队成功即记录发送者最近入站时刻，供出站窗判定取用。"""
    async def test_submit_records_last_inbound_for_outbound_window(self) -> None:
        """入队成功后记录会话最近入站毫秒（出站服务窗判定原料）。"""
        window = WhatsAppServiceWindow()
        clock = _Clock()
        runner = _runner(router=RecordingRouter(), clock=clock, service_window=window)
        assert runner.submit(_payload(timestamp="1731000000")) is True
        assert runner.service_window is window
        assert window.last_inbound_ms("15551234567") == 1_731_000_000_000


class TestOwnerRouting:
    """属主识别：命中属主清单的发送者在入站消息上打标记，会话键带前缀成形。"""
    async def test_owner_number_marked_on_inbound(self) -> None:
        """属主清单命中时入站消息 is_owner=True（worker 消费面可见）。"""
        router = RecordingRouter()
        runner = _runner(
            router=router,
            clock=_Clock(),
            owner_numbers=frozenset({"15551234567"}),
        )
        task = asyncio.create_task(runner.run())
        try:
            assert runner.submit(_payload(wamid="wamid.40")) is True
            await wait_until(lambda: len(router.received) == 1)
            assert router.received[0].is_owner is True
            assert router.received[0].chat_id == "wa:15551234567"
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=_WAIT_TIMEOUT)


class TestLifecycle:
    """运行与收摊：消费异常不致停机，停机时在途做完、排队丢弃并告警，越限者被取消计数。"""
    async def test_worker_consumes_and_stop_leaves_no_residue(self) -> None:
        """worker 正常消费；停机后队列清空且 submit 拒绝新事件。"""
        router = RecordingRouter()
        runner = _runner(router=router, clock=_Clock(), inbound_queue_size=4)
        task = asyncio.create_task(runner.run())
        try:
            assert runner.submit(_payload(wamid="wamid.50")) is True
            await wait_until(lambda: len(router.received) == 1)
            assert runner.pending_inbound == 0
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=_WAIT_TIMEOUT)
        assert runner.pending_inbound == 0
        assert runner.stopping is True
        assert runner.submit(_payload(wamid="wamid.51")) is False

    async def test_worker_isolates_handler_exception_and_continues(self) -> None:
        """worker 记录首条异常后继续消费第二条，runner 不停机。"""
        router = _FailOnceRouter()
        runner = _runner(router=router, clock=_Clock(), inbound_queue_size=4)
        captured: list[str] = []
        handler_id = logger.add(lambda message: captured.append(str(message)), level="ERROR")
        task = asyncio.create_task(runner.run())
        try:
            assert runner.submit(_payload(wamid="wamid.70")) is True
            assert runner.submit(_payload(wamid="wamid.71")) is True
            await asyncio.wait_for(router.second_handled.wait(), timeout=_WAIT_TIMEOUT)
            assert router.attempted == ["wamid.70", "wamid.71"]
            assert router.handled == ["wamid.71"]
            assert any(
                "WhatsApp 入站消息处理异常" in message and "wamid.70" in message
                for message in captured
            )
            assert runner.stopping is False
            assert task.done() is False
        finally:
            logger.remove(handler_id)
            runner.request_stop()
            await asyncio.wait_for(task, timeout=_WAIT_TIMEOUT)

    async def test_stop_lets_the_inflight_message_finish_and_drops_the_queued(self) -> None:
        """停机：在途消息有界做完、排队未开始的丢弃并计数（队列清空、丢弃一条 WARNING）。"""
        hold = asyncio.Event()
        router = RecordingRouter(hold=hold)
        runner = _runner(router=router, clock=_Clock(), inbound_queue_size=4)
        task = asyncio.create_task(runner.run())
        with capture_log_records() as records:
            try:
                assert runner.submit(_payload(wamid="wamid.60")) is True
                await wait_until(lambda: router.started.is_set())
                assert runner.submit(_payload(wamid="wamid.61")) is True
                assert runner.pending_inbound == 1
                runner.request_stop()
                await drain_loop()
                hold.set()
                await asyncio.wait_for(task, timeout=_WAIT_TIMEOUT)
            finally:
                hold.set()
        assert [message.message_id for message in router.received] == ["wamid.60"]
        assert runner.pending_inbound == 0
        stop_warnings = [
            record
            for record in records
            if record["level"].name == "WARNING"
            and record["function"] == "stop_inbound_workers"
        ]
        assert len(stop_warnings) == 1

    async def test_stop_cancels_a_handler_that_exceeds_the_bound(self) -> None:
        """超过排水上限（0）的在途 handler 被取消（取消计数可见），队列清空。"""
        hold = asyncio.Event()
        router = RecordingRouter(hold=hold)
        runner = _runner(router=router, clock=_Clock(), worker_drain_timeout_seconds=0.0)
        task = asyncio.create_task(runner.run())
        try:
            assert runner.submit(_payload(wamid="wamid.62")) is True
            await wait_until(lambda: router.started.is_set())
            runner.request_stop()
            await asyncio.wait_for(task, timeout=_WAIT_TIMEOUT)
        finally:
            hold.set()
        assert router.received == []
        assert router.cancelled == 1
        assert runner.pending_inbound == 0


class TestPeriodicObservation:
    """队列观测节流：伪时钟推进到间隔且有积压才落一条，空转保持静默。"""
    async def test_stats_logged_after_interval_with_backlog(self) -> None:
        """推进到间隔点且有积压时输出 INFO（999 毫秒静默、1000 毫秒落一条）。"""
        clock = _Clock()
        runner = _runner(
            router=RecordingRouter(), clock=clock, stats_interval_ms=1_000
        )
        assert runner.submit(_payload(wamid="wamid.80")) is True
        captured: list[str] = []
        handler_id = logger.add(lambda message: captured.append(str(message)), level="INFO")
        try:
            clock.advance_ms(999)
            runner._maybe_log_stats()
            assert not any("WhatsApp 入站队列观测" in message for message in captured)
            clock.advance_ms(1)
            runner._maybe_log_stats()
        finally:
            logger.remove(handler_id)
        assert any(
            "WhatsApp 入站队列观测" in message
            and "pending=1" in message
            and "dropped_delta=0" in message
            for message in captured
        )

    async def test_stats_silent_without_backlog_or_drop(self) -> None:
        """无积压且无丢弃时不输出（间隔到达也静默）。"""
        clock = _Clock()
        runner = _runner(
            router=RecordingRouter(), clock=clock, stats_interval_ms=1_000
        )
        captured: list[str] = []
        handler_id = logger.add(lambda message: captured.append(str(message)), level="INFO")
        try:
            clock.advance_ms(1_000)
            runner._maybe_log_stats()
        finally:
            logger.remove(handler_id)
        assert not any("WhatsApp 入站队列观测" in message for message in captured)


class TestConfiguredCommonCaps:
    """通用帽承接：去重窗、队列容量、工作协程与观测间隔四项构造值各归其位。"""
    async def test_the_whatsapp_runner_carries_the_configured_common_caps(self) -> None:
        """构造参数逐项落位：去重窗 / 队列 / worker / 观测间隔各自承载配置值。"""
        runner = _runner(
            router=RecordingRouter(),
            clock=_Clock(),
            dedup_capacity=5,
            inbound_queue_size=7,
            worker_count=3,
            stats_interval_ms=1_000,
        )
        assert runner._dedup.cap == 5
        assert runner._inbound_queue.maxsize == 7
        assert runner._worker_count == 3
        assert runner._stats_interval_ms == 1_000
