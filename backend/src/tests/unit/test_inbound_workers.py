"""inbound_workers 模块测试——共享 worker 停放的五步语义（零真实等待）。

覆盖矩阵：

    - ``next_inbound_or_stop``：取到消息 / 空队列停机退出 / 消息与停机同时
      就绪时停机胜出（已取出的消息放回队列）；
    - ``stop_inbound_workers``：在途 worker 有界做完（空闲即退）、未开始的
      先清即弃并计数、超上限取消、等待期间入队的漏网消息被二次清空兜住、
      停靠自身被取消仍收干净 worker、无 worker 时只报丢弃数；
    - 丢弃非零时恰一条 WARNING（经 loguru sink 按级别与来源函数过滤）。

零真实等待：有界等待以事件门与让出收敛驱动；仅「超过上限被取消」用例以
``timeout=0.0`` 直接触发上限（上限机制本身是被测对象），断言预算为两秒。
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from loguru import logger

from packages.harness.channels.channel_models import ChannelType, InboundMessageModel
from packages.harness.channels.inbound_workers import (
    WorkerStopOutcome,
    next_inbound_or_stop,
    stop_inbound_workers,
)
from tests.async_wait import drain_loop

_WAIT_TIMEOUT: float = 2.0


def _message(message_id: str) -> InboundMessageModel:
    """构造通道中立入站消息（最小形态）。"""
    return InboundMessageModel(
        channel=ChannelType.QQ,
        chat_id="chat-1",
        message_id=message_id,
        sender_id="u1",
        text="你好",
    )


class _Handler:
    """入站处理器替身（可选闸门阻塞在途处理；记录处理与取消）。"""

    def __init__(self, *, gate: asyncio.Event | None = None) -> None:
        self.handled: list[str] = []
        self.cancelled = 0
        self._gate = gate

    async def __call__(self, message: InboundMessageModel) -> None:
        if self._gate is not None:
            try:
                await self._gate.wait()
            except asyncio.CancelledError:
                self.cancelled += 1
                raise
        self.handled.append(message.message_id)


async def _worker_loop(
    queue: asyncio.Queue[InboundMessageModel],
    stop_event: asyncio.Event,
    handler: _Handler,
) -> None:
    """被测 worker 循环（停机感知取数——与三个 runner 同一形态）。"""
    while True:
        message = await next_inbound_or_stop(queue, stop_event)
        if message is None:
            return
        await handler(message)


def _harness(
    handler: _Handler,
    *,
    worker_count: int,
) -> tuple[asyncio.Queue[InboundMessageModel], asyncio.Event, list[asyncio.Task[None]]]:
    """构造被测队列 + 停机事件 + worker 任务组。"""
    queue: asyncio.Queue[InboundMessageModel] = asyncio.Queue(maxsize=8)
    stop_event = asyncio.Event()
    workers = [
        asyncio.create_task(_worker_loop(queue, stop_event, handler), name=f"worker-{index}")
        for index in range(worker_count)
    ]
    return queue, stop_event, workers


def _capture_records() -> tuple[list[Any], Any]:
    """挂 loguru sink（捕获每一级别，保留 ``message.record``）。"""
    records: list[Any] = []
    sink_id = logger.add(lambda message: records.append(message.record), level="DEBUG")
    return records, sink_id


def _stop_warnings(records: list[Any]) -> list[Any]:
    """筛出 stop_inbound_workers 写下的 WARNING 记录（按级别 + 来源函数）。"""
    return [
        record
        for record in records
        if record["level"].name == "WARNING"
        and record["function"] == "stop_inbound_workers"
    ]


class TestNextInboundOrStop:
    async def test_next_returns_the_message_when_the_queue_has_one(self) -> None:
        """队列有一条消息且未停机：取到该消息且队列清空。"""
        queue: asyncio.Queue[InboundMessageModel] = asyncio.Queue(maxsize=8)
        stop_event = asyncio.Event()
        await queue.put(_message("m1"))
        message = await asyncio.wait_for(
            next_inbound_or_stop(queue, stop_event), timeout=_WAIT_TIMEOUT
        )
        assert message is not None
        assert message.message_id == "m1"
        assert queue.empty() is True

    async def test_next_returns_none_when_a_stop_is_requested_on_an_empty_queue(self) -> None:
        """空队列且已请求停机：返回 ``None``（worker 循环据此退出）。"""
        queue: asyncio.Queue[InboundMessageModel] = asyncio.Queue(maxsize=8)
        stop_event = asyncio.Event()
        stop_event.set()
        message = await asyncio.wait_for(
            next_inbound_or_stop(queue, stop_event), timeout=_WAIT_TIMEOUT
        )
        assert message is None

    async def test_next_returns_none_when_a_stop_is_requested_and_a_message_is_queued(
        self,
    ) -> None:
        """消息与停机同时就绪：停机胜出（返回 ``None``），已取出的消息放回队列。"""
        queue: asyncio.Queue[InboundMessageModel] = asyncio.Queue(maxsize=8)
        stop_event = asyncio.Event()
        await queue.put(_message("m1"))
        stop_event.set()
        message = await asyncio.wait_for(
            next_inbound_or_stop(queue, stop_event), timeout=_WAIT_TIMEOUT
        )
        assert message is None
        assert queue.qsize() == 1


class TestStopInboundWorkers:
    async def test_stop_lets_an_inflight_worker_finish_and_ends_idle_workers(self) -> None:
        """有界等待：在途 worker 做完、空闲 worker 见停机即退（无人被取消、零丢弃零告警）。"""
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop_event, workers = _harness(handler, worker_count=2)
        await queue.put(_message("held"))
        await drain_loop()
        stop_event.set()
        records, sink_id = _capture_records()
        stop_task = asyncio.create_task(
            stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试")
        )
        try:
            await drain_loop()
            gate.set()
            outcome = await asyncio.wait_for(stop_task, timeout=_WAIT_TIMEOUT)
        finally:
            logger.remove(sink_id)
        assert outcome.finished == 2
        assert outcome.cancelled == 0
        assert outcome.dropped == 0
        assert handler.handled == ["held"]
        assert workers == []
        assert _stop_warnings(records) == []

    async def test_stop_drops_a_queued_message_before_an_idle_worker_takes_it(self) -> None:
        """停机后排队未开始的消息在等待前被丢弃（空闲 worker 不会取走它）。

        消息在无取数者注册的窗口入队（在途 worker 已被闸门占住、空闲 worker
        尚未启动），随后同一同步块内启动空闲 worker 与停靠任务——首次清空
        在停靠任务第一步同步执行，先于空闲 worker 的取数轮转。
        """
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop_event, workers = _harness(handler, worker_count=1)
        await queue.put(_message("held"))
        await drain_loop()
        await queue.put(_message("queued"))
        records, sink_id = _capture_records()
        try:
            stop_event.set()
            idle = asyncio.create_task(_worker_loop(queue, stop_event, handler), name="worker-idle")
            stop_task = asyncio.create_task(
                stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试")
            )
            gate.set()
            outcome = await asyncio.wait_for(stop_task, timeout=_WAIT_TIMEOUT)
            await asyncio.wait_for(idle, timeout=_WAIT_TIMEOUT)
        finally:
            logger.remove(sink_id)
        assert handler.handled == ["held"]
        assert outcome.dropped == 1
        assert len(_stop_warnings(records)) == 1
        assert workers == []

    async def test_stop_cancels_a_worker_that_exceeds_the_bound(self) -> None:
        """超过上限（0 = 不等待）的在途 worker 被取消，处理器见到取消。"""
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop_event, workers = _harness(handler, worker_count=1)
        await queue.put(_message("stuck"))
        await drain_loop()
        stop_event.set()
        outcome = await asyncio.wait_for(
            stop_inbound_workers(workers, queue, timeout=0.0, channel="测试"),
            timeout=_WAIT_TIMEOUT,
        )
        assert outcome.cancelled == 1
        assert outcome.finished == 0
        assert handler.cancelled == 1
        assert workers == []

    async def test_stop_counts_what_was_enqueued_during_the_wait(self) -> None:
        """有界等待期间入队的漏网消息被第二次清空兜住并计数。

        在途 worker 在等待期间做完（闸门放开）后回到取数：停机已到，它不再
        开始这条新消息而是退出；消息留在队列里，由第二次清空计数。
        """
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop_event, workers = _harness(handler, worker_count=1)
        await queue.put(_message("held"))
        await drain_loop()
        stop_event.set()
        stop_task = asyncio.create_task(
            stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试")
        )
        await drain_loop()
        await queue.put(_message("late"))
        gate.set()
        outcome = await asyncio.wait_for(stop_task, timeout=_WAIT_TIMEOUT)
        assert outcome.dropped == 1
        assert handler.handled == ["held"]
        assert handler.cancelled == 0

    async def test_stop_cancelled_during_the_wait_still_cancels_the_worker(self) -> None:
        """停靠自身在等待途中被取消：``finally`` 仍取消并收集 worker（不留悬空任务）。"""
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop_event, workers = _harness(handler, worker_count=1)
        await queue.put(_message("held"))
        await drain_loop()
        stop_event.set()
        stop_task = asyncio.create_task(
            stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试")
        )
        await drain_loop()
        stop_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(stop_task, timeout=_WAIT_TIMEOUT)
        worker = workers[0]
        assert worker.done() is True
        assert worker.cancelled() is True
        assert handler.cancelled == 1

    async def test_stop_without_workers_reports_the_dropped_count(self) -> None:
        """无 worker：零收尾读数 + 丢弃数如实上报。"""
        queue: asyncio.Queue[InboundMessageModel] = asyncio.Queue(maxsize=8)
        await queue.put(_message("only"))
        workers: list[asyncio.Task[None]] = []
        outcome = await asyncio.wait_for(
            stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试"),
            timeout=_WAIT_TIMEOUT,
        )
        assert isinstance(outcome, WorkerStopOutcome)
        assert outcome.finished == 0
        assert outcome.cancelled == 0
        assert outcome.dropped == 1
        assert workers == []
