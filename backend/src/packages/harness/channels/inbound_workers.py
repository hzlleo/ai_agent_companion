"""通道入站 worker 共享停放面——三个 runner（企微 / QQ / WhatsApp）同一套停机语义。

停机五步（``stop_inbound_workers``）：

    1. 清空入站队列并计数丢弃（未开始的消息不得因停机而开始）；
    2. ``asyncio.wait(workers, timeout=timeout)`` 有界等待在途 worker 收尾
       （空闲 worker 经 ``next_inbound_or_stop`` 见停机即退出）；
    3. 取消仍在运行的 worker（超过上限即强制收口）；
    4. ``gather(return_exceptions=True)`` 收集全部 worker 终态；
    5. 再次清空队列并计数（等待期间 ``submit`` 过了停机检查才入队的漏网消息）。

为何先清队列再等待：停机后一条未开始的消息不应开始处理——否则空闲 worker
会在有界等待期内取走它并开启新的生成回合；先清队列使「未开始的照旧丢弃并
计数」成为确定性行为。为何再清一次：``submit`` 在入队前检查停机事件，但一次
刚好越过检查的调用可能落在首次清空之后、有界等待期间；第二次清空兜住该窗口。

``next_inbound_or_stop`` 是取数侧的对偶：``queue.get()`` 与 ``stop_event.wait()``
竞速，停机请求已到即返回 ``None``（worker 循环以此退出）；二者同时就绪时停机
胜出——停机之后不再开始新的消息，已取出的消息放回队列交给第二次清空计数。

丢弃计数大于零时写一条 WARNING（点名通道与条数）；``WorkerStopOutcome`` 承载
收尾读数（finished / cancelled / dropped）。三个 runner 的有界等待上限共用
:data:`INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS`（构造参数缺省值）；运行值来自
配置键 ``SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS``（同值三层定义——
配置层与本模块互不导入，由同值测试锁定）。
"""

from __future__ import annotations

import asyncio
from typing import Final

from loguru import logger

from packages.harness.channels.channel_models import InboundMessageModel

__all__ = [
    "INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS",
    "WorkerStopOutcome",
    "next_inbound_or_stop",
    "stop_inbound_workers",
]

#: 停机时等待入站 worker 收尾的上限秒数——三个 runner 构造参数的缺省值；
#: 须小于 app 层通道停机等待（5 秒），给取消与回收留出余量。
INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS: Final[float] = 3.0


async def next_inbound_or_stop(
    queue: asyncio.Queue[InboundMessageModel], stop_event: asyncio.Event
) -> InboundMessageModel | None:
    """取一条入站消息或在停机请求时返回 ``None``。

    worker 循环以 ``None`` 作为退出信号（不使用 ``None`` 哨兵——队列只承载
    真实消息）。停机与消息同时就绪时停机胜出——停机之后不再开始新的消息；
    此刻若取数已完成，取出的消息被放回队列，留给停机收尾的第二次清空计数。

    Args:
        queue: 入站待处理队列（仅承载 :class:`InboundMessageModel`）。
        stop_event: 停机事件（置位即请求停机）。

    Returns:
        取到的入站消息；停机请求已到时 ``None``。
    """
    get_task: asyncio.Task[InboundMessageModel] = asyncio.create_task(queue.get())
    stop_task: asyncio.Task[bool] = asyncio.create_task(stop_event.wait())
    try:
        done, _pending = await asyncio.wait(
            {get_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
        )
    finally:
        for task in (get_task, stop_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(get_task, stop_task, return_exceptions=True)
    if stop_task in done:
        # 停机优先：取数若已完成，把取出的消息放回队列——留给停机收尾的第二次
        # 清空计数，不在停机之后开始一条新的消息。
        if get_task.done() and not get_task.cancelled():
            try:
                queue.put_nowait(get_task.result())
            except asyncio.QueueFull:
                logger.warning("停机竞速中取到的一条入站消息无法放回已满的队列——按丢弃计")
        return None
    return get_task.result()


class WorkerStopOutcome:
    """一次入站 worker 停放的收尾读数（日志与该读数同源）。

    Attributes:
        finished: 自然收尾的 worker 数（已结束且未被取消）。
        cancelled: 超过上限被强制取消的 worker 数。
        dropped: 停机路径丢弃的未开始入站消息数（先后两次清空计数之和）。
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


def _drain_inbound_queue(queue: asyncio.Queue[InboundMessageModel]) -> int:
    """清空入站队列并返回丢弃的消息条数（worker 已收口或尚未开始——无人再消费）。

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
) -> WorkerStopOutcome:
    """按五步停放入站 worker 并返回收尾读数（丢弃非零时写一条 WARNING）。

    步骤 2-4（有界等待 / 取消仍在运行的 worker / 收集终态）位于 ``try`` 的
    ``finally`` 中执行——停靠自身被取消（app 层强制取消路径）时 worker 仍被
    取消并收集，不留下悬空任务。调用方的 worker 列表被清空。

    Args:
        workers: 在运行的入站 worker 任务列表（原地清空）。
        queue: 入站待处理队列（先后两次清空）。
        timeout: 有界等待上限秒数（0 = 不等待，直接取消）。
        channel: 通道名（WARNING 日志面点名用）。

    Returns:
        收尾读数（finished / cancelled / dropped）。
    """
    dropped = _drain_inbound_queue(queue)
    if workers:
        try:
            await asyncio.wait(workers, timeout=timeout)
        finally:
            for worker in workers:
                if not worker.done():
                    worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
        dropped += _drain_inbound_queue(queue)
    finished = sum(1 for worker in workers if worker.done() and not worker.cancelled())
    cancelled = sum(1 for worker in workers if worker.cancelled())
    workers.clear()
    if dropped > 0:
        logger.warning(
            "{}通道停机：{} 条未开始的入站消息被丢弃（不再投递）",
            channel,
            dropped,
        )
    return WorkerStopOutcome(finished=finished, cancelled=cancelled, dropped=dropped)
