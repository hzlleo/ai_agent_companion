"""inbound_workers 模块测试——共享 worker 停放的四步语义与取走未交付的账本。

覆盖矩阵：

    - ``next_inbound_or_stop``：取到消息 / 空队列停机退出 / 停机先于取数时不取 /
      取走之后才停机则不交付 / 持有消息时被取消则登记账本；
    - ``stop_inbound_workers``：在途 worker 有界做完（空闲即退）、队列里的未开始
      消息一次清点、超过上限取消、等待期间入队的消息照旧计入、``abort_on`` 先
      结束即终止等待、停靠自身被取消仍收干净 worker 并计数、无 worker 时只报
      丢弃数、取走未交付的消息并入计数（上限 0 多 worker / 满队列两种形态）；
    - 丢弃非零时恰一条 WARNING（经 loguru sink 按级别与来源函数过滤）。

零真实等待：有界等待以事件门与让出收敛驱动；仅「超过上限被取消」用例以
``timeout=0.0`` 直接触发上限（上限机制本身是被测对象），断言预算为两秒。
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from packages.harness.channels.channel_models import ChannelType, InboundMessageModel
from packages.harness.channels.inbound_workers import (
    InboundStop,
    next_inbound_or_stop,
    stop_inbound_workers,
)
from tests.async_wait import (
    capture_loop_exceptions,
    drain_loop,
    unretrieved_exceptions,
)
from tests.log_capture import capture_log_records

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


class _SignalQueue(asyncio.Queue[InboundMessageModel]):
    """取走一条消息后立刻置位 ``taken`` 的队列（钉住「取走之后、交付之前」的窗口）。"""

    def __init__(self, maxsize: int = 8) -> None:
        super().__init__(maxsize)
        self.taken = asyncio.Event()

    async def get(self) -> InboundMessageModel:
        item = await super().get()
        self.taken.set()
        return item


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
    stop: InboundStop,
    handler: _Handler,
) -> None:
    """被测 worker 循环（停机感知取数——与四个 runner 同一形态）。"""
    while True:
        message = await next_inbound_or_stop(queue, stop)
        if message is None:
            return
        await handler(message)


def _harness(
    handler: _Handler,
    *,
    worker_count: int,
    queue: asyncio.Queue[InboundMessageModel] | None = None,
) -> tuple[asyncio.Queue[InboundMessageModel], InboundStop, list[asyncio.Task[None]]]:
    """构造被测队列 + 停机对象 + worker 任务组。"""
    inbound_queue: asyncio.Queue[InboundMessageModel] = (
        queue if queue is not None else asyncio.Queue(maxsize=8)
    )
    stop = InboundStop()
    workers = [
        asyncio.create_task(_worker_loop(inbound_queue, stop, handler), name=f"worker-{index}")
        for index in range(worker_count)
    ]
    return inbound_queue, stop, workers


def _stop_warnings(records: list[Any]) -> list[Any]:
    """筛出 stop_inbound_workers 写下的 WARNING 记录（按级别 + 来源函数）。"""
    return [
        record
        for record in records
        if record["level"].name == "WARNING"
        and record["function"] == "stop_inbound_workers"
    ]


class TestNextInboundOrStop:
    """停机感知取数的四步语义：有消息即取、空队列停机即退、停机先于取数不动队列、取走后被取消则入账。"""
    async def test_next_returns_the_message_when_the_queue_has_one(self) -> None:
        """队列有一条消息且未停机：取到该消息且队列清空。"""
        queue: asyncio.Queue[InboundMessageModel] = asyncio.Queue(maxsize=8)
        stop = InboundStop()
        await queue.put(_message("m1"))
        message = await asyncio.wait_for(
            next_inbound_or_stop(queue, stop), timeout=_WAIT_TIMEOUT
        )
        assert message is not None
        assert message.message_id == "m1"
        assert queue.empty() is True
        assert stop.undelivered == []

    async def test_next_returns_none_when_a_stop_is_requested_on_an_empty_queue(self) -> None:
        """空队列且已请求停机：返回 ``None``（worker 循环据此退出）。"""
        queue: asyncio.Queue[InboundMessageModel] = asyncio.Queue(maxsize=8)
        stop = InboundStop()
        stop.set()
        message = await asyncio.wait_for(
            next_inbound_or_stop(queue, stop), timeout=_WAIT_TIMEOUT
        )
        assert message is None

    async def test_next_leaves_the_message_when_a_stop_is_requested_first(self) -> None:
        """停机先于取数：不取——返回 ``None``，消息原样留在队列里等停放清点。"""
        queue: asyncio.Queue[InboundMessageModel] = asyncio.Queue(maxsize=8)
        stop = InboundStop()
        await queue.put(_message("m1"))
        stop.set()
        message = await asyncio.wait_for(
            next_inbound_or_stop(queue, stop), timeout=_WAIT_TIMEOUT
        )
        assert message is None
        assert queue.qsize() == 1
        assert stop.undelivered == []

    async def test_a_worker_holding_a_message_hands_it_to_the_stop_when_cancelled(
        self,
    ) -> None:
        """取走之后、交付之前 worker 被取消：消息登记账本，不丢也不开始。"""
        queue = _SignalQueue()
        stop = InboundStop()
        handler = _Handler()
        worker = asyncio.create_task(_worker_loop(queue, stop, handler))
        await queue.put(_message("m1"))
        await asyncio.wait_for(queue.taken.wait(), timeout=_WAIT_TIMEOUT)
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(worker, timeout=_WAIT_TIMEOUT)
        assert handler.handled == []
        assert queue.empty() is True
        assert [item.message_id for item in stop.undelivered] == ["m1"]


class TestStopInboundWorkers:
    """停放收尾的账面纪律：在途有界做完、超限取消、队列与被取走的未交付一律清点计数并告警，收尾读数只记一次。"""
    async def test_stop_lets_an_inflight_worker_finish_and_ends_idle_workers(self) -> None:
        """有界等待：在途 worker 做完、空闲 worker 见停机即退（无人被取消、零丢弃零告警）。"""
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop, workers = _harness(handler, worker_count=2)
        await queue.put(_message("held"))
        await drain_loop()
        stop.set()
        with capture_log_records() as records:
            stop_task = asyncio.create_task(
                stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试", stop=stop)
            )
            await drain_loop()
            gate.set()
            outcome = await asyncio.wait_for(stop_task, timeout=_WAIT_TIMEOUT)
        assert outcome.finished == 2
        assert outcome.cancelled == 0
        assert outcome.dropped == 0
        assert handler.handled == ["held"]
        assert workers == []
        assert _stop_warnings(records) == []

    async def test_stop_drops_a_queued_message_before_an_idle_worker_takes_it(self) -> None:
        """停机后排队未开始的消息不会被空闲 worker 取走，最后计入丢弃。"""
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop, workers = _harness(handler, worker_count=1)
        await queue.put(_message("held"))
        await drain_loop()
        await queue.put(_message("queued"))
        with capture_log_records() as records:
            stop.set()
            idle = asyncio.create_task(_worker_loop(queue, stop, handler), name="worker-idle")
            stop_task = asyncio.create_task(
                stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试", stop=stop)
            )
            gate.set()
            outcome = await asyncio.wait_for(stop_task, timeout=_WAIT_TIMEOUT)
            await asyncio.wait_for(idle, timeout=_WAIT_TIMEOUT)
        assert handler.handled == ["held"]
        assert outcome.dropped == 1
        assert len(_stop_warnings(records)) == 1
        assert workers == []
        assert queue.empty() is True

    async def test_stop_cancels_a_worker_that_exceeds_the_bound(self) -> None:
        """超过上限（0 = 不等待）的在途 worker 被取消，处理器见到取消。"""
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop, workers = _harness(handler, worker_count=1)
        await queue.put(_message("stuck"))
        await drain_loop()
        stop.set()
        outcome = await asyncio.wait_for(
            stop_inbound_workers(workers, queue, timeout=0.0, channel="测试", stop=stop),
            timeout=_WAIT_TIMEOUT,
        )
        assert outcome.cancelled == 1
        assert outcome.finished == 0
        assert handler.cancelled == 1
        assert workers == []

    async def test_stop_counts_what_was_enqueued_during_the_wait(self) -> None:
        """有界等待期间入队的消息不会被做完手上消息的 worker 取走，最后计入丢弃。"""
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop, workers = _harness(handler, worker_count=1)
        await queue.put(_message("held"))
        await drain_loop()
        stop.set()
        stop_task = asyncio.create_task(
            stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试", stop=stop)
        )
        await drain_loop()
        await queue.put(_message("late"))
        gate.set()
        outcome = await asyncio.wait_for(stop_task, timeout=_WAIT_TIMEOUT)
        assert outcome.dropped == 1
        assert handler.handled == ["held"]
        assert handler.cancelled == 0

    async def test_stop_cancelled_during_the_wait_still_cancels_and_counts(self) -> None:
        """停靠自身在等待途中被取消：worker 仍被取消、队列里的消息仍被计数并告警。"""
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop, workers = _harness(handler, worker_count=1)
        await queue.put(_message("held"))
        await drain_loop()
        await queue.put(_message("queued"))
        stop.set()
        worker = workers[0]
        with capture_log_records() as records:
            stop_task = asyncio.create_task(
                stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试", stop=stop)
            )
            await drain_loop()
            stop_task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(stop_task, timeout=_WAIT_TIMEOUT)
        assert worker.done() is True
        assert worker.cancelled() is True
        assert handler.cancelled == 1
        assert queue.empty() is True
        assert len(_stop_warnings(records)) == 1

    async def test_stop_without_workers_reports_the_dropped_count(self) -> None:
        """无 worker：零收尾读数 + 丢弃数如实上报。"""
        queue: asyncio.Queue[InboundMessageModel] = asyncio.Queue(maxsize=8)
        stop = InboundStop()
        await queue.put(_message("only"))
        workers: list[asyncio.Task[None]] = []
        outcome = await asyncio.wait_for(
            stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试", stop=stop),
            timeout=_WAIT_TIMEOUT,
        )
        assert outcome.finished == 0
        assert outcome.cancelled == 0
        assert outcome.dropped == 1
        assert queue.empty() is True

    async def test_a_stop_requested_right_after_the_take_is_not_delivered(self) -> None:
        """取走之后一轮才请求停机：不交付——消息由账本计入丢弃，处理器从未见到它。"""
        queue = _SignalQueue()
        stop = InboundStop()
        handler = _Handler()
        worker = asyncio.create_task(_worker_loop(queue, stop, handler))
        await queue.put(_message("m1"))
        await asyncio.wait_for(queue.taken.wait(), timeout=_WAIT_TIMEOUT)
        stop.set()
        with capture_log_records() as records:
            outcome = await asyncio.wait_for(
                stop_inbound_workers([worker], queue, timeout=_WAIT_TIMEOUT, channel="测试", stop=stop),
                timeout=_WAIT_TIMEOUT,
            )
        assert handler.handled == []
        assert outcome.dropped == 1
        assert outcome.finished == 1
        assert outcome.cancelled == 0
        assert len(_stop_warnings(records)) == 1
        assert queue.empty() is True
        assert stop.undelivered == []

    async def test_bound_zero_with_two_workers_counts_the_taken_message(self) -> None:
        """上限 0 且有两个 worker：刚被取走的消息不转手、不开始，计入丢弃。"""
        queue = _SignalQueue()
        stop = InboundStop()
        handler = _Handler()
        workers = [
            asyncio.create_task(_worker_loop(queue, stop, handler), name=f"worker-{index}")
            for index in range(2)
        ]
        await drain_loop()
        await queue.put(_message("m1"))
        await asyncio.wait_for(queue.taken.wait(), timeout=_WAIT_TIMEOUT)
        stop.set()
        with capture_log_records() as records:
            outcome = await asyncio.wait_for(
                stop_inbound_workers(workers, queue, timeout=0.0, channel="测试", stop=stop),
                timeout=_WAIT_TIMEOUT,
            )
        assert handler.handled == []
        assert outcome.dropped == 1
        assert len(_stop_warnings(records)) == 1
        assert queue.empty() is True
        assert stop.undelivered == []

    async def test_a_taken_message_is_counted_even_when_the_queue_is_full(self) -> None:
        """取走后队列又被填满：取走的那条不回队列（回不去），与队列里的一并计入丢弃。"""
        queue = _SignalQueue(maxsize=2)
        stop = InboundStop()
        handler = _Handler()
        worker = asyncio.create_task(_worker_loop(queue, stop, handler))
        await queue.put(_message("m1"))
        await asyncio.wait_for(queue.taken.wait(), timeout=_WAIT_TIMEOUT)
        await queue.put(_message("m2"))
        await queue.put(_message("m3"))
        stop.set()
        outcome = await asyncio.wait_for(
            stop_inbound_workers([worker], queue, timeout=_WAIT_TIMEOUT, channel="测试", stop=stop),
            timeout=_WAIT_TIMEOUT,
        )
        assert handler.handled == []
        assert outcome.dropped == 3
        assert queue.empty() is True

    async def test_the_abort_task_ends_the_wait(self) -> None:
        """``abort_on`` 先结束：在途 worker 不再等上限，立即取消并计数，且不留未被取回的异常。"""
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop, workers = _harness(handler, worker_count=1)
        await queue.put(_message("held"))
        await drain_loop()
        stop.set()
        abort_gate = asyncio.Event()
        abort_task = asyncio.create_task(abort_gate.wait(), name="supervisor")
        with capture_loop_exceptions() as loop_contexts:
            stop_task = asyncio.create_task(
                stop_inbound_workers(
                    workers, queue, timeout=5.0, channel="测试", stop=stop, abort_on=abort_task
                )
            )
            await drain_loop()
            assert stop_task.done() is False
            abort_gate.set()
            outcome = await asyncio.wait_for(stop_task, timeout=_WAIT_TIMEOUT)
            await drain_loop()
        assert outcome.finished == 0
        assert outcome.cancelled == 1
        assert handler.cancelled == 1
        assert unretrieved_exceptions(loop_contexts) == []

    async def test_the_outcome_is_logged_once_per_stop(self) -> None:
        """收尾读数随恰一条 INFO 写出（来源函数 stop_inbound_workers）。"""
        gate = asyncio.Event()
        handler = _Handler(gate=gate)
        queue, stop, workers = _harness(handler, worker_count=1)
        await queue.put(_message("held"))
        await queue.put(_message("queued"))
        await drain_loop()
        stop.set()
        with capture_log_records() as records:
            stop_task = asyncio.create_task(
                stop_inbound_workers(workers, queue, timeout=_WAIT_TIMEOUT, channel="测试", stop=stop)
            )
            await drain_loop()
            gate.set()
            await asyncio.wait_for(stop_task, timeout=_WAIT_TIMEOUT)
        infos = [
            record
            for record in records
            if record["level"].name == "INFO"
            and record["function"] == "stop_inbound_workers"
        ]
        assert len(infos) == 1
