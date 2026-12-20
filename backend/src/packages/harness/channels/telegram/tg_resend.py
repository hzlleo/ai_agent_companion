"""telegram 出站 429 延迟重发适配器——包住 runner 发送面，注册为路由器适配器。

职责（审计 S7 / 债项 T11）：客户端去掉客户端内的休眠与重试后（429 单请求
上报，夹取后的 ``retry_after`` 入异常详情），本适配器消费该详情在
**可配置的次数 / 时间预算**内裁决延迟重发：

    - **路由器路径**（``wait_delivery=False``——缺省）：首次尝试经 runner
      发送面内联执行；遇可重试 429 即把重发排到中央调度器
      （``schedule_once``，作业名 ``tg-resend:{seq}``）并**立即**返回
      ``deferred=True``（此时 ``message_ids`` 为空——已受理、不是失败）。
      不在轮询 worker 上内联等待：Telegram 的 429 按 bot 计，内联等待
      会卡住 worker 与 per-chat 锁、全部聊天停摆；
    - **等待面**（``wait_delivery=True``——值班报告 / 提醒投递）：延迟
      经注入的 ``sleep`` 内联等待，预算内反复重发，返回最终投递结果或
      在耗尽时抛最后一次 429 异常（值班保持 ``FAILED``、提醒保持
      ``mark_failed`` 语义）；
    - **调度器降级**：provider 返回 ``None`` 或 ``schedule_once`` 抛错
      时降级为等待面（预算内联等待），记一次 WARNING（心流门控的
      fail-safe 同形）；
    - **预算算术**（第 k 次尝试从 1 数、累计计划等待 w、夹取延迟 d）：
      ``k >= retry_attempts`` → 按次数耗尽；``w + d > retry_budget_seconds``
      → 按预算耗尽（那次重发**不开始**——不缩短平台要求的延迟、不早发）；
      否则等 d、``w += d``、``k += 1``、再发。预算只计**计划**延迟，
      不含调度器 tick 的迟到（≤ 1 秒）；
    - **重发单位**：分段消息中途 429 时，客户端异常详情带
      ``segments_sent`` / ``segments_total``——重发的是未送达剩余段
      （``split_tg_message_text(text)[segments_sent:]`` 以换行拼接，
      不带 ``reply_to_message_id``，附件保留——从未尝试过的附件随
      剩余段首次投递，不会重复）；尝试计数与累计等待骑在未决记录上
      ——一条逻辑消息一份预算；
    - **停机**：``request_stop()`` 之后 429 直接上抛（不再排一个永远
      烧不到的重发作业），未决数与停机丢弃数入日志；在途重发作业随
      调度器有界排水，未到期的不再执行（调度器既有停机语义）。

不可重试形态（无 ``retry_after`` 的 429、其他状态码、传输错误、
``CHANNEL_TOKEN_MISSING``）两个面都立即上抛——不排程、不等待。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from loguru import logger

from packages.harness.channels.channel_models import (
    ChannelDeliveryResultModel,
    ChannelType,
    OutboundMessageModel,
)
from packages.harness.channels.channel_service import DelayedJobFactory, DelayedSchedulerFace
from packages.harness.channels.telegram.tg_client import split_tg_message_text
from packages.harness.channels.telegram.tg_runner import TelegramChannelRunner
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.core.time_utils import now_ms

__all__ = [
    "TelegramResendAdapter",
]

#: 休眠函数签名（等待面内联延迟——生产 ``asyncio.sleep``，测试注入记录式伪休眠）。
SleepFn = Callable[[float], Awaitable[None]]

#: 调度器提供者签名（与路由器同形——app 启动顺序中调度器晚于通道层装配，
#: 延迟绑定读取运行期槽位）。
SchedulerProvider = Callable[[], DelayedSchedulerFace | None]


@dataclass
class _PendingResend:
    """一条逻辑消息的未决重发记录（次数与累计等待骑在其上——一份预算）。

    Attributes:
        seq: 重发序号（作业名 ``tg-resend:{seq}`` 的唯一来源）。
        chat_id: 目标会话 ID（日志面）。
        message: 原始出站消息（重发取其剩余段与附件）。
        segments_sent: 已送达段数（失败前——重发单位是其后剩余段）。
        attempts: 已执行（或正在执行）的尝试次数（从 1 数）。
        waited_seconds: 累计**计划**等待秒数（预算的累计轴）。
        created_ms: 未决记录创建时刻（epoch 毫秒——观测面）。
    """

    seq: int
    chat_id: str
    message: OutboundMessageModel
    segments_sent: int
    attempts: int
    waited_seconds: float
    created_ms: int


class TelegramResendAdapter:
    """Telegram 出站 429 延迟重发适配器（``send_message`` 实现适配器面）。

    以 runner 发送面为首次尝试；429（``details.retry_after`` 存在）按
    ``wait_delivery`` 分流为排程重发（路由器路径）或预算内联等待（等待面）。
    附件不参与重发：文本 429 时附件从未尝试（随剩余段首次投递）；附件
    失败在 runner 内收容为逐附件结果（异常到不了本适配器，无重发）。
    """

    def __init__(
        self,
        *,
        runner: TelegramChannelRunner,
        retry_attempts: int,
        retry_budget_seconds: float,
        scheduler_provider: SchedulerProvider | None = None,
        clock: Callable[[], int] = now_ms,
        sleep: SleepFn = asyncio.sleep,
    ) -> None:
        """初始化适配器（不启动任何后台资源——重发作业由调度器承载）。

        Args:
            runner: Telegram 通道 runner（首次尝试与重发都经其发送面——
                与轮询共享同一 client）。
            retry_attempts: 重发总次数上限（``TELEGRAM_RETRY_ATTEMPTS``
                ——含首次发送；1 即不重发）。
            retry_budget_seconds: 单条消息累计**计划**延迟上限秒数
                （``TELEGRAM_RETRY_BUDGET_SECONDS``）。
            scheduler_provider: 延迟调度门面提供者（None 或返回 None =
                排程不可用——降级为预算内联等待；提供者延迟绑定，app
                启动顺序中调度器晚于通道层装配）。
            clock: 时钟（epoch 毫秒——未决记录观测面）。
            sleep: 休眠函数（等待面内联延迟；缺省 ``asyncio.sleep``，
                测试注入记录式伪休眠断言延迟值）。
        """
        self._runner = runner
        self._retry_attempts = max(1, retry_attempts)
        self._retry_budget_seconds = retry_budget_seconds
        self._scheduler_provider = scheduler_provider
        self._clock = clock
        self._sleep = sleep
        self._seq = 0
        self._stop_requested = False
        self._pending: dict[str, _PendingResend] = {}
        self._dropped_pending = 0

    # ------------------------------------------------------------------
    # 适配器面
    # ------------------------------------------------------------------

    async def send_message(self, message: OutboundMessageModel) -> ChannelDeliveryResultModel:
        """发送出站消息（首次尝试内联；429 按预算裁决延迟重发）。

        Args:
            message: 出站消息（``wait_delivery=True`` 时等待最终结局；
                缺省首次 429 即返回 ``deferred=True``）。

        Returns:
            投递结果（送达形态 ``message_ids`` 非空；排程受理形态
            ``deferred=True`` 且 ``message_ids`` 为空）。

        Raises:
            BusinessException: 不可重试失败（``CHANNEL_API_ERROR`` /
                ``CHANNEL_TOKEN_MISSING``——立即上抛）；等待面预算耗尽时
                抛最后一次 429 异常；停机后的 429 直接上抛。
        """
        try:
            return await self._runner.send_message(message)
        except BusinessException as exc:
            delay = self._retryable_delay_seconds(exc)
            if delay is None or self._stop_requested:
                raise
            pending = _PendingResend(
                seq=self._next_seq(),
                chat_id=message.chat_id,
                message=message,
                segments_sent=self._segments_sent(exc),
                attempts=1,
                waited_seconds=0.0,
                created_ms=self._clock(),
            )
            reason = self._exhaustion_reason(pending, delay)
            if reason is not None:
                self._log_exhausted(pending, reason)
                raise
            if message.wait_delivery:
                return await self._deliver_waiting(pending, exc, delay)
            return await self._defer_or_degrade(pending, exc, delay)

    def request_stop(self) -> None:
        """请求停机（此后 429 直接上抛；未决数与停机丢弃数入日志）。

        停机后不再排程重发（排了也永远烧不到）；已排程的在途作业随调度
        器有界排水，未到期的不再执行——本侧把未决记录清点入停机丢弃数。
        """
        self._stop_requested = True
        pending_count = len(self._pending)
        self._dropped_pending += pending_count
        self._pending.clear()
        logger.info(
            "Telegram 出站重发适配器已停机: pending={}, dropped_pending={}",
            pending_count,
            self._dropped_pending,
        )

    # ------------------------------------------------------------------
    # 路由器路径：排程 / 降级
    # ------------------------------------------------------------------

    async def _defer_or_degrade(
        self,
        pending: _PendingResend,
        exc: BusinessException,
        delay: float,
    ) -> ChannelDeliveryResultModel:
        """排程延迟重发并返回受理结果；排程面不可用时降级为内联等待。

        Args:
            pending: 未决重发记录。
            exc: 首次 429 异常（降级路径的等待面从它继续）。
            delay: 首次夹取延迟秒数。

        Returns:
            ``deferred=True`` 的受理结果（排程成功）或最终投递结果（降级
            路径——预算内送达）。

        Raises:
            BusinessException: 降级路径预算耗尽——抛最后一次 429 异常。
        """
        scheduler = self._scheduler_provider() if self._scheduler_provider is not None else None
        if scheduler is not None:
            job_name = f"tg-resend:{pending.seq}"
            try:
                scheduler.schedule_once(
                    job_name,
                    self._scheduled_job_factory(pending, delay),
                    delay_ms=int(delay * 1000),
                )
                self._pending[job_name] = pending
                logger.warning(
                    "Telegram 出站被限流（HTTP 429），{:.1f} 秒后延迟重发: "
                    "chat_id={}, attempt={}/{}, waited={:.1f}/{:.1f}s",
                    delay,
                    pending.chat_id,
                    pending.attempts,
                    self._retry_attempts,
                    pending.waited_seconds,
                    self._retry_budget_seconds,
                )
                return ChannelDeliveryResultModel(
                    channel=ChannelType.TELEGRAM,
                    chat_id=pending.chat_id,
                    message_ids=[],
                    deferred=True,
                )
            except Exception:
                logger.opt(exception=True).warning(
                    "Telegram 出站重发排程失败（降级为预算内联等待）: chat_id={}, job={}",
                    pending.chat_id,
                    job_name,
                )
        else:
            logger.warning(
                "Telegram 出站重发排程不可用（降级为预算内联等待）: chat_id={}",
                pending.chat_id,
            )
        return await self._deliver_waiting(pending, exc, delay)

    def _scheduled_job_factory(self, pending: _PendingResend, delay: float) -> DelayedJobFactory:
        """构造一次性重发作业工厂（到期执行一次——预算内继续裁决）。

        Args:
            pending: 未决重发记录（作业闭包持有——一条逻辑消息一份预算）。
            delay: 本次排程的计划延迟秒数（到期即计入累计等待）。

        Returns:
            零参协程工厂（调度器到期调用一次）。
        """

        async def _resend_job() -> None:
            """延迟重发作业（停机即丢弃计数；预算耗尽放弃并记 ERROR）。"""
            if self._stop_requested:
                self._dropped_pending += 1
                self._pending.pop(f"tg-resend:{pending.seq}", None)
                logger.info(
                    "Telegram 出站重发作业到停机后到期（丢弃）: chat_id={}, seq={}",
                    pending.chat_id,
                    pending.seq,
                )
                return
            await self._resume_scheduled(pending, delay)

        return _resend_job

    async def _resume_scheduled(self, pending: _PendingResend, delay: float) -> None:
        """执行一次排程重发（计划延迟入账 → 发送 → 按结果继续裁决）。

        Args:
            pending: 未决重发记录。
            delay: 到期作业对应的计划延迟秒数（发放送前入累计等待）。
        """
        pending.waited_seconds += delay
        pending.attempts += 1
        self._pending.pop(f"tg-resend:{pending.seq}", None)
        try:
            await self._send_remainder(pending)
        except BusinessException as exc:
            next_delay = self._retryable_delay_seconds(exc)
            if next_delay is None:
                raise
            pending.segments_sent += self._segments_sent(exc)
            reason = self._exhaustion_reason(pending, next_delay)
            if reason is not None:
                self._log_exhausted(pending, reason)
                return
            await self._defer_or_degrade(pending, exc, next_delay)
            return
        logger.info(
            "Telegram 出站延迟重发送达: chat_id={}, attempts={}, waited={:.1f}s",
            pending.chat_id,
            pending.attempts,
            pending.waited_seconds,
        )

    # ------------------------------------------------------------------
    # 等待面（wait_delivery=True 与调度器降级共用）
    # ------------------------------------------------------------------

    async def _deliver_waiting(
        self,
        pending: _PendingResend,
        exc: BusinessException,
        delay: float,
    ) -> ChannelDeliveryResultModel:
        """预算内联等待重发（值班报告 / 提醒投递的终局面）。

        Args:
            pending: 未决重发记录（首次尝试失败后的状态）。
            exc: 触发等待的最后一次 429 异常（耗尽时原样上抛）。
            delay: 下一次尝试前的夹取延迟秒数。

        Returns:
            最终投递结果（预算内送达）。

        Raises:
            BusinessException: 次数 / 预算耗尽——抛 ``exc``；不可重试
                失败——原样上抛。
        """
        while True:
            reason = self._exhaustion_reason(pending, delay)
            if reason is not None:
                raise exc
            self._log_deferral(pending, delay)
            await self._sleep(delay)
            pending.waited_seconds += delay
            pending.attempts += 1
            try:
                result = await self._send_remainder(pending)
            except BusinessException as next_exc:
                next_delay = self._retryable_delay_seconds(next_exc)
                if next_delay is None:
                    raise
                pending.segments_sent += self._segments_sent(next_exc)
                exc = next_exc
                delay = next_delay
                continue
            logger.info(
                "Telegram 出站延迟重发送达: chat_id={}, attempts={}, waited={:.1f}s",
                pending.chat_id,
                pending.attempts,
                pending.waited_seconds,
            )
            return result

    # ------------------------------------------------------------------
    # 内部——发送与裁决
    # ------------------------------------------------------------------

    async def _send_remainder(self, pending: _PendingResend) -> ChannelDeliveryResultModel:
        """重发未送达剩余段（``reply_to_message_id`` 不携带，附件保留）。

        Args:
            pending: 未决重发记录。

        Returns:
            重发的投递结果（剩余段 + 附件的平台消息 ID）。
        """
        remainder = "\n".join(
            split_tg_message_text(pending.message.text)[pending.segments_sent :]
        )
        resend = OutboundMessageModel(
            chat_id=pending.message.chat_id,
            text=remainder,
            reply_to_message_id=None,
            attachments=pending.message.attachments,
            silent=pending.message.silent,
        )
        return await self._runner.send_message(resend)

    def _exhaustion_reason(self, pending: _PendingResend, delay: float) -> str | None:
        """预算裁决（次数优先于时间——两轴任一越界即耗尽）。

        Args:
            pending: 未决重发记录（attempts / waited_seconds 为当前值）。
            delay: 下一次尝试前的夹取延迟秒数。

        Returns:
            ``"count"`` / ``"budget"``（耗尽）或 None（可继续重发）。
        """
        if pending.attempts >= self._retry_attempts:
            return "count"
        if pending.waited_seconds + delay > self._retry_budget_seconds:
            return "budget"
        return None

    @staticmethod
    def _retryable_delay_seconds(exc: BusinessException) -> float | None:
        """从异常详情解析可重试 429 的夹取延迟（其余形态一律不可重试）。

        Args:
            exc: 发送面抛出的业务异常。

        Returns:
            夹取后的延迟秒数；不可重试形态（非 API 错误、429 无
            ``retry_after`` 详情、其他状态码）返回 None。
        """
        if exc.code != ErrorCode.CHANNEL_API_ERROR:
            return None
        details = exc.details
        if not isinstance(details, dict):
            return None
        value = details.get("retry_after")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    @staticmethod
    def _segments_sent(exc: BusinessException) -> int:
        """从异常详情读取已送达段数（缺省 0——整条未送达）。

        Args:
            exc: 发送面抛出的业务异常。

        Returns:
            失败前已送达的段数（详情缺失时 0）。
        """
        details = exc.details
        if not isinstance(details, dict):
            return 0
        value = details.get("segments_sent", 0)
        if isinstance(value, bool) or not isinstance(value, int):
            return 0
        return value

    def _next_seq(self) -> int:
        """分配重发序号（作业名唯一来源——递增计数器）。"""
        self._seq += 1
        return self._seq

    def _log_deferral(self, pending: _PendingResend, delay: float) -> None:
        """记录一次延迟重发等待（WARNING——观测面）。"""
        logger.warning(
            "Telegram 出站被限流（HTTP 429），{:.1f} 秒后延迟重发: "
            "chat_id={}, attempt={}/{}, waited={:.1f}/{:.1f}s",
            delay,
            pending.chat_id,
            pending.attempts,
            self._retry_attempts,
            pending.waited_seconds,
            self._retry_budget_seconds,
        )

    def _log_exhausted(self, pending: _PendingResend, reason: str) -> None:
        """记录重发预算耗尽（ERROR——消息未送达，路由器路径丢弃）。"""
        logger.error(
            "Telegram 出站重发预算耗尽（放弃，消息未送达）: "
            "chat_id={}, attempts={}, waited={:.1f}s, reason={}",
            pending.chat_id,
            pending.attempts,
            pending.waited_seconds,
            reason,
        )
