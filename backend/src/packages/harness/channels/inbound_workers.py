"""通道入站 worker 共享停放面——三个 runner（企微 / QQ / WhatsApp）同一套停机语义。

停机请求之后，一条**未开始**的入站消息不得开始处理，且必须计入丢弃数。消息此刻
只可能在三处：

    1. 仍在队列里；
    2. 已被某个 worker 取离队列、尚未交付给它的处理器；
    3. 已交付——处理器正在生成回复，属于在途，享有有界等待。

``stop_inbound_workers``（停放四步）：

    1. 有界等待在途 worker 收尾（空闲 worker 经 ``next_inbound_or_stop`` 见停机
       即退出；给了 ``abort_on`` 而它先结束，等待随即终止——连接已不在，回复
       送不出去）；
    2. 取消仍在运行的 worker（超过上限即强制收口）；
    3. 收集全部 worker 终态——此刻每个 worker 手里未交付的消息都已登记；
    4. 清空队列并并入账本，一次计数；丢弃大于零时写一条 WARNING。

步骤 2-4 在 ``finally`` 中执行：停放自身被取消（app 层强制取消路径）时 worker
仍被取消并收集、未开始的消息仍被计数。调用方的 worker 列表被清空。

为何第 2 处的消息不放回队列而记入 :class:`InboundStop` 的账本：有界队列可能已满
（放回即丢），放回还会把消息直接交给另一个空闲 worker 的取数——那个 worker 随后
若被取消，消息就没了。账本不经过队列；取数协程在任何退出路径（含被取消）上都对
它负责。

``next_inbound_or_stop`` 是取数侧的对偶：``queue.get()`` 与停机事件竞速；取到
消息之后、交付之前再看一次停机——停机已到就不交付。返回 ``None`` 即 worker 循环
退出。交付与处理器开始之间没有挂起，所以「已交付」等于「已开始」。

``WorkerStopOutcome`` 承载收尾读数（finished / cancelled / dropped），随一条 INFO
写出。三个 runner 的有界等待上限共用 :data:`INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS`
（构造参数缺省值）；运行值来自配置键
``SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS``（两层定义互不导入，由同值测试
锁定）。
"""

from __future__ import annotations

import asyncio
from typing import Any, Final

from loguru import logger

from packages.harness.channels.channel_models import InboundMessageModel

__all__ = [
    "INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS",
    "InboundStop",
    "WorkerStopOutcome",
    "next_inbound_or_stop",
    "stop_inbound_workers",
]

#: 停机时等待入站 worker 收尾的上限秒数——三个 runner 构造参数的缺省值；
#: 须小于 app 层通道停机等待（5 秒），给取消与回收留出余量。
INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS: Final[float] = 3.0


class InboundStop:
    """入站停机请求，以及「取走却未交付」消息的账本（取数侧与停放侧共用）。

    停机请求之后，一条已被取离队列、尚未交付给处理器的消息既不能开始，也不放回
    队列（有界队列可能已满；放回会把消息直接交给另一个空闲 worker 的取数）。
    取数侧把它登记到 ``undelivered``；停放侧在全部 worker 收口之后并入丢弃计数。

    Attributes:
        event: 停机事件（置位即请求停机；只置位不清零）。
        undelivered: 已取走、未交付、未被处理的消息（停放侧计数后清空）。
    """

    __slots__ = (
        "event",
        "undelivered",
    )

    def __init__(self) -> None:
        """初始化：未请求停机、账本为空。"""
        self.event = asyncio.Event()
        self.undelivered: list[InboundMessageModel] = []

    def set(self) -> None:
        """请求停机（此后不再交付任何消息）。"""
        self.event.set()

    def is_set(self) -> bool:
        """是否已请求停机。

        Returns:
            已请求停机为 True。
        """
        return self.event.is_set()

    async def wait(self) -> bool:
        """等待停机请求（已请求时立即返回）。

        Returns:
            恒为 True（与 ``asyncio.Event.wait`` 同形）。
        """
        return await self.event.wait()


async def next_inbound_or_stop(
    queue: asyncio.Queue[InboundMessageModel], stop: InboundStop
) -> InboundMessageModel | None:
    """取一条入站消息交付给 worker；停机请求已到时不交付，返回 ``None``。

    取到消息之后、交付之前再看一次停机：停机已到就不交付，消息登记到账本。
    取数协程若在持有消息期间被取消（任何一个挂起点），同样登记——不存在取走
    却无人负责的消息。被取消时它创建的两个等待只取消、不再收集。

    Args:
        queue: 入站待处理队列（仅承载 :class:`InboundMessageModel`）。
        stop: 停机请求与账本。

    Returns:
        交付给 worker 的消息；停机请求已到时 ``None``。
    """
    if stop.is_set():
        return None
    take: asyncio.Task[InboundMessageModel] = asyncio.create_task(queue.get())
    waiter: asyncio.Task[bool] = asyncio.create_task(stop.wait())
    delivered = False
    try:
        await asyncio.wait({take, waiter}, return_when=asyncio.FIRST_COMPLETED)
        for task in (take, waiter):
            if not task.done():
                task.cancel()
        await asyncio.gather(take, waiter, return_exceptions=True)
        if take.done() and not take.cancelled() and not stop.is_set():
            delivered = True
            return take.result()
        return None
    finally:
        # 取走却未交付的消息登记到账本——含本协程在任何一个挂起点被取消的情形
        if not delivered and take.done() and not take.cancelled():
            stop.undelivered.append(take.result())
        for task in (take, waiter):
            if not task.done():
                task.cancel()


class WorkerStopOutcome:
    """一次入站 worker 停放的收尾读数（日志与该读数同源）。

    Attributes:
        finished: 自然收尾的 worker 数（已结束且未被取消）。
        cancelled: 超过上限被强制取消的 worker 数。
        dropped: 停机路径丢弃的未开始入站消息数（队列里的 + 取走未交付的）。
    """

    __slots__ = (
        "finished",
        "cancelled",
        "dropped",
    )

    def __init__(self, finished: int, cancelled: int, dropped: int) -> None:
        """初始化收尾读数。

        Args:
            finished: 自然收尾的 worker 数。
            cancelled: 被强制取消的 worker 数。
            dropped: 丢弃的未开始入站消息数。
        """
        self.finished = finished
        self.cancelled = cancelled
        self.dropped = dropped


def _retrieve_cancellation(future: Any) -> None:
    """取走被取消的 gather 包装的终态。

    gather 被取消后以 ``CancelledError`` **异常**收尾（不是「已取消」状态）——没人
    取走它，事件循环会记一笔「异常从未被取回」。

    Args:
        future: 已结束的 gather 包装。
    """
    if not future.cancelled():
        future.exception()


async def _await_inbound_workers(
    workers: list[asyncio.Task[None]],
    *,
    timeout: float,
    abort_on: asyncio.Task[None] | None,
) -> None:
    """有界等待在途 worker 收尾；``abort_on`` 给定且先结束时不再等。

    Args:
        workers: 在途 worker 任务。
        timeout: 有界等待上限秒数（0 = 不等待）。
        abort_on: 先结束即终止等待的任务（None = 只看上限）。
    """
    if abort_on is None:
        if workers:
            await asyncio.wait(workers, timeout=timeout)
        return
    every_worker = asyncio.gather(*workers, return_exceptions=True)
    every_worker.add_done_callback(_retrieve_cancellation)
    try:
        awaited: set[asyncio.Future[Any]] = {every_worker, abort_on}
        await asyncio.wait(awaited, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    finally:
        # 包装未完成即不再等它：gather 被取消时在途 worker 一并收到取消，
        # 由调用方的收集步骤按「已取消」计数
        if not every_worker.done():
            every_worker.cancel()


def _drain_inbound_queue(queue: asyncio.Queue[InboundMessageModel]) -> int:
    """清空入站队列并返回丢弃的消息条数（无人再消费——worker 已收口）。

    Args:
        queue: 入站待处理队列。

    Returns:
        本次清空丢弃的消息条数。
    """
    dropped = 0
    while True:
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            break
        dropped += 1
    return dropped


async def stop_inbound_workers(
    workers: list[asyncio.Task[None]],
    queue: asyncio.Queue[InboundMessageModel],
    *,
    timeout: float,
    channel: str,
    stop: InboundStop,
    abort_on: asyncio.Task[None] | None = None,
) -> WorkerStopOutcome:
    """停放入站 worker 并返回收尾读数（丢弃非零时写一条 WARNING）。

    步骤 2-4（取消仍在运行的 worker / 收集终态 / 清点丢弃）在 ``finally`` 中执行
    ——停放自身被取消（app 层强制取消路径）时 worker 仍被取消并收集、未开始的
    消息仍被计数。``abort_on`` 先于 worker 结束时等待随即终止。调用方的 worker
    列表被清空。

    Args:
        workers: 在运行的入站 worker 任务列表（原地清空）。
        queue: 入站待处理队列（最后清空一次）。
        timeout: 有界等待上限秒数（0 = 不等待，直接取消）。
        channel: 通道名（日志点名用）。
        stop: 停机请求与账本（取走未交付的消息并入丢弃计数）。
        abort_on: 先结束即终止等待的任务（None = 只看上限）。

    Returns:
        收尾读数（finished / cancelled / dropped）。
    """
    try:
        if workers or abort_on is not None:
            await _await_inbound_workers(workers, timeout=timeout, abort_on=abort_on)
    finally:
        for worker in workers:
            if not worker.done():
                worker.cancel()
        if workers:
            await asyncio.gather(*workers, return_exceptions=True)
        finished = sum(1 for worker in workers if worker.done() and not worker.cancelled())
        cancelled = sum(1 for worker in workers if worker.cancelled())
        dropped = _drain_inbound_queue(queue) + len(stop.undelivered)
        stop.undelivered.clear()
        workers.clear()
        if dropped > 0:
            logger.warning(
                "{}通道停机：{} 条未开始的入站消息被丢弃（不再投递）",
                channel,
                dropped,
            )
        logger.info(
            "{}通道入站 worker 已停放: finished={}, cancelled={}, dropped={}",
            channel,
            finished,
            cancelled,
            dropped,
        )
        outcome = WorkerStopOutcome(finished=finished, cancelled=cancelled, dropped=dropped)
    return outcome
