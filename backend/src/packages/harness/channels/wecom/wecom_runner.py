"""wecom 通道 runner——长连接回调消费（去重 / 归一 / 路由）+ 出站投递适配。

协议依据：企业微信开发者中心《智能机器人长连接》
（https://developer.work.weixin.qq.com/document/path/101463）与《接收消息》
（https://developer.work.weixin.qq.com/document/path/100719）。本模块是通道层
与平台之间的编排面：入站经 :class:`~packages.harness.channels.wecom.wecom_client.WeComLongConnectionClient`
的回调帧接入，出站实现
:class:`~packages.harness.channels.channel_service.ChannelAdapterProtocol`。

入站链路（与 telegram / QQ 共用的路由器语义）::

    长连接回调帧（aibot_msg_callback）
        ↓ ① 事件帧分流（aibot_event_callback 不产出人类回合——事件类型记日志；
               disconnected_event 由客户端状态机消费）
        ↓ ② msgid 去重（官方文档指定的排重键；进程内有界 FIFO 窗口）
        ↓ ③ 回复上下文登记（req_id + 到达时刻——出站 aibot_respond_msg 的寻址原料）
        ↓ ④ map_wecom_callback_to_inbound（会话键 / 附件 / 群聊标记 / 合成来源）
        ↓ ⑤ 入站队列（有界）→ 固定 worker（解耦 LLM 耗时与收帧循环：
              心跳应答 / 后续回调不被一次长回复阻塞）
    ChannelRouter.handle_inbound（会话懒建 / 人格绑定 / ChatService.reply / 兜底）

出站链路（先文本后附件）::

    OutboundMessageModel
        ↓ ① chat_id grammar 解析（single:<userid> / group:<chatid> → chat_type）
        ↓ ② 文本分段（markdown content ≤20480 字节；换行边界优先）
        ↓ ③ 首段：回复上下文新鲜 → aibot_respond_msg（透传回调 req_id）；
        │    上下文缺失 / 过期 → aibot_send_msg（chatid + chat_type）
        │    续段：恒 aibot_send_msg（同一 req_id 多条回复语义官方未文档化）
        ↓ ④ 附件：解析字节（base64 直接 / url 经共享 HTTP 池下载 / path 本地读）
        │    出站守卫：url 仅 http/https；主机归一后解析，全部地址须为公网
        │    （私网 / loopback / link-local / 保留 / 组播 / v4-mapped 均拒绝）；
        │    重定向手动跟随（上限 ``CHANNEL_MEDIA_MAX_REDIRECTS`` 跳且每跳
        │    重新校验）；三种源统一 ``CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES``
        │    字节上限（超限逐附件受控失败，不阻断文本）
        │    → 分片上传取 media_id → aibot_send_msg（image / voice / file）
        ↓ ChannelDeliveryResultModel（message_ids 恒空——平台应答不含消息 ID；
              attachment_results 逐附件结局）

失败语义（与既有适配器同契约）：

    - **文本段失败上抛**（``CHANNEL_API_ERROR`` / ``CHANNEL_TOKEN_MISSING`` /
      ``VALIDATION_ERROR``）——路由器 ``handle_inbound`` 统一兜底隔离；
    - **单附件失败不上抛**：``AttachmentDeliveryResult(ok=False)`` 承载原因，
      文本与其余附件照常投递（语音超 2MB、格式平台不认、URL 下载失败等）；
    - 入站队列满 = 过载：丢弃并记 ERROR——回调即时确认（平台仅对失败回调
      重试），故满队丢弃即最终丢失；不登记去重仅吸收平台偶发重复；
    - 回调处理恒不击穿收帧循环（客户端面已隔离单帧异常）。

引用回复（文档化偏差）：``OutboundMessageModel.reply_to_message_id`` 不透传——
企微消息体无引用字段（引用是入站侧的 ``quote`` 结构），回复与原消息的关联由
``req_id`` 在协议层表达。
"""

from __future__ import annotations

import asyncio
import base64
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Final
from urllib.parse import urljoin

import httpx
from loguru import logger

from packages.harness.channels.channel_models import (
    AttachmentDeliveryResult,
    ChannelDeliveryResultModel,
    ChannelMessageAttachment,
    ChannelType,
    InboundMessageModel,
    OutboundMessageModel,
)
from packages.harness.channels.channel_service import ChannelRouter
from packages.harness.channels.inbound_workers import (
    INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS,
    InboundStop,
    next_inbound_or_stop,
    stop_inbound_workers,
)
from packages.harness.channels.outbound_guard import (
    HostAddressResolver,
    validate_attachment_size,
    validate_http_url,
)
from packages.harness.channels.wecom.wecom_client import WeComLongConnectionClient
from packages.harness.channels.wecom.wecom_models import (
    WECOM_CMD_MSG_CALLBACK,
    WECOM_EVENT_DISCONNECTED,
    WECOM_GROUP_PREFIX,
    WECOM_SINGLE_PREFIX,
    WeComCallbackBodyModel,
    WeComCallbackFrameModel,
    WeComChatTargetModel,
    WeComMediaKind,
    WeComReplyContextModel,
    map_wecom_callback_to_inbound,
    parse_wecom_chat_id,
    split_wecom_markdown_text,
    wecom_media_kind_for_attachment,
)
from packages.harness.core import time_utils
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.core.thread_pool import run_blocking_ops

__all__ = [
    "WeComChannelRunner",
    "WeComMessageDedupWindow",
]

#: 附件上传缺省 MIME 子类型（media_type 缺线索时的文件名后缀）。
_UPLOAD_DEFAULT_SUBTYPE: Final[str] = "bin"
#: 视为重定向的 HTTP 状态码（3xx 无 Location 受控失败）。
_REDIRECT_STATUS_CODES: Final[frozenset[int]] = frozenset({301, 302, 303, 307, 308})


class WeComMessageDedupWindow:
    """msgid 去重窗口（进程内有界 FIFO；重启清零——与 QQ/webhook 同语义）。

    平台的回调重投（网络重试 / 断线重连窗口）由该窗口兜住；窗口之外的重投
    会重消费（重启后尤其如此——企微无等价 offset 游标）。
    """

    def __init__(self, capacity: int) -> None:
        """初始化去重窗口。

        Args:
            capacity: 窗口容量（``CHANNEL_DEDUP_WINDOW_SIZE``；≤0 视为 1）。
        """
        self._capacity = max(1, capacity)
        self._seen: set[str] = set()
        self._order: deque[str] = deque()

    def contains(self, msgid: str) -> bool:
        """判断 msgid 是否已在窗口内（只读——不登记）。

        Args:
            msgid: 回调唯一标志。

        Returns:
            窗口内已登记返回 True。
        """
        return msgid in self._seen

    def remember(self, msgid: str) -> bool:
        """登记 msgid（首见 True / 重复 False；超容淘汰最旧）。

        Args:
            msgid: 回调唯一标志。

        Returns:
            首见返回 True；窗口内重复返回 False。
        """
        if msgid in self._seen:
            return False
        self._seen.add(msgid)
        self._order.append(msgid)
        while len(self._order) > self._capacity:
            self._seen.discard(self._order.popleft())
        return True


class WeComChannelRunner:
    """企微长连接通道 runner（回调消费 + 出站投递 + 生命周期）。

    一个对象承担三个面：

        - **入站面**：``run()`` 内注册回调处理器，把消息回调经去重 / 归一 /
          队列交给 ``ChannelRouter``；
        - **出站面**：``send_message`` 实现
          :class:`~packages.harness.channels.channel_service.ChannelAdapterProtocol`
          （文本分段 + 附件上传投递）；
        - **生命周期面**：``request_stop`` 停止接单（在途回复的有界收尾与
          连接关闭由 ``run()`` 按三步完成）。
    """

    def __init__(
        self,
        *,
        client: WeComLongConnectionClient,
        router: ChannelRouter,
        reply_window_seconds: float = 86400.0,
        http_client: httpx.AsyncClient | None = None,
        host_resolver: HostAddressResolver | None = None,
        dedup_capacity: int,
        inbound_queue_size: int,
        worker_count: int,
        stats_interval_ms: int,
        media_max_redirects: int,
        outbound_attachment_max_bytes: int,
        clock: Callable[[], int] = time_utils.now_ms,
        worker_drain_timeout_seconds: float = INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS,
    ) -> None:
        """初始化 runner（未启动——``run()`` 由装配方以后台任务驱动）。

        Args:
            client: 长连接客户端（共享同一对象承担发送面）。
            router: 通道路由器（入站消费面；本对象由装配方注册为其适配器）。
            reply_window_seconds: 回复上下文有效期秒数（官方文档：收到消息回调
                后 24 小时内可回复该会话——超期降级为主动推送）。
            http_client: 共享 HTTP 客户端（附件 ``url`` 源下载；None = 不支持
                url 源——逐附件失败承载）。
            host_resolver: 出站附件 URL 的主机解析面（None = 系统
                ``socket.getaddrinfo``；测试注入 fake——逐跳重定向同样使用）。
            dedup_capacity: msgid 去重窗口容量（``CHANNEL_DEDUP_WINDOW_SIZE``）。
            inbound_queue_size: 入站队列容量（``CHANNEL_INBOUND_QUEUE_SIZE``）。
            worker_count: 入站 worker 数（``CHANNEL_INBOUND_WORKER_COUNT``；
                ≤0 视为 1）。
            stats_interval_ms: 队列观测 INFO 节流间隔毫秒
                （``CHANNEL_STATS_INTERVAL_MS``）。
            media_max_redirects: 附件 ``url`` 源重定向跟随上限
                （``CHANNEL_MEDIA_MAX_REDIRECTS``）。
            outbound_attachment_max_bytes: 附件字节上限
                （``CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES``）。
            clock: 时钟（epoch 毫秒——回复窗口判定，测试注入固定值）。
            worker_drain_timeout_seconds: 停机等待入站 worker 收尾的上限秒数
                （在途回复有界做完，超时才取消——须小于 app 层通道停机等待；
                测试置 0 覆盖取消路径）。
        """
        self._client = client
        self._router = router
        self._reply_window_ms = int(reply_window_seconds * 1000)
        self._http = http_client
        self._host_resolver = host_resolver
        self._dedup = WeComMessageDedupWindow(dedup_capacity)
        self._inbound_queue: asyncio.Queue[InboundMessageModel] = asyncio.Queue(
            maxsize=max(1, inbound_queue_size)
        )
        self._worker_count = max(1, worker_count)
        self._stats_interval_ms = stats_interval_ms
        self._media_max_redirects = media_max_redirects
        self._outbound_attachment_max_bytes = outbound_attachment_max_bytes
        self._worker_drain_timeout_seconds = worker_drain_timeout_seconds
        self._clock = clock
        self._reply_contexts: dict[str, WeComReplyContextModel] = {}
        self._stop = InboundStop()
        self._workers: list[asyncio.Task[None]] = []
        self._dropped_inbound = 0
        self._last_stats_ms = self._clock()
        self._last_dropped_at_stats = 0

    # ------------------------------------------------------------------
    # 观测面（装配 / 测试）
    # ------------------------------------------------------------------

    @property
    def client(self) -> WeComLongConnectionClient:
        """底层长连接客户端（装配观测面）。"""
        return self._client

    @property
    def dropped_inbound(self) -> int:
        """因队列过载丢弃的入站条数（观测面）。"""
        return self._dropped_inbound

    @property
    def pending_inbound(self) -> int:
        """队列中待处理的入站条数（观测面——过载判定的即时读数）。"""
        return self._inbound_queue.qsize()

    @property
    def worker_drain_timeout_seconds(self) -> float:
        """停机等待入站 worker 收尾的上限秒数（装配观测面）。"""
        return self._worker_drain_timeout_seconds

    def reply_context(self, chat_id: str) -> WeComReplyContextModel | None:
        """读取会话的回复上下文（未登记 / 过期返回 None——观测面）。

        Args:
            chat_id: 会话键（``single:`` / ``group:`` grammar）。

        Returns:
            有效期内的回复上下文；否则 None。
        """
        context = self._reply_contexts.get(chat_id)
        if context is None:
            return None
        if self._clock() - context.ts_ms > self._reply_window_ms:
            return None
        return context

    # ------------------------------------------------------------------
    # 生命周期面
    # ------------------------------------------------------------------

    def request_stop(self) -> None:
        """停止接单——在途回复的有界收尾与连接关闭由 ``run()`` 完成。"""
        self._stop.set()

    @property
    def stop_requested(self) -> bool:
        """是否已请求停机。"""
        return self._stop.is_set()

    async def run(self) -> None:
        """启动入站消费与长连接 supervisor（长生命周期——装配方托管后台任务）。

        停机三步（本方法掌控顺序）：

            1. 停止接单——``request_stop()`` 只置停机请求；``_handle_callback``
               丢弃此后到达的回调，worker 不再开始新的消息；
            2. 连接与收帧循环保留到 worker 收尾完成——以配置的上限等在途回复
               做完（收帧循环仍在解析应答）；supervisor 若在此期间先结束（被踢 /
               重连被拒 / 其它失败），等待随即终止；
            3. 关连接——请求客户端停机，等 supervisor 结束，其异常原样上抛。

        停机请求之前 supervisor 先结束（被踢 / 订阅被拒 / 其它失败）不走三步：
        worker 以 0 上限立即取消收口。强制取消路径（app 层 ``cancel`` 兜底落在
        有界等待途中）：``finally`` 收干净 stop waiter / supervisor / worker。
        """
        self._client.set_callback_handler(self._handle_callback)
        for index in range(self._worker_count):
            self._workers.append(
                asyncio.create_task(
                    self._worker_loop(), name=f"wecom-inbound-worker-{index}"
                )
            )
        logger.info(
            "企微通道 runner 启动: workers={}, reply_window_ms={}",
            self._worker_count,
            self._reply_window_ms,
        )
        supervisor = asyncio.create_task(self._client.run(), name="wecom-supervisor")
        stop_waiter = asyncio.create_task(self._stop.wait())
        try:
            await asyncio.wait(
                {supervisor, stop_waiter}, return_when=asyncio.FIRST_COMPLETED
            )
            if stop_waiter.done() and not supervisor.done():
                await stop_inbound_workers(  # 步骤 2——客户端不动
                    self._workers,
                    self._inbound_queue,
                    timeout=self._worker_drain_timeout_seconds,
                    channel="企微",
                    stop=self._stop,
                    abort_on=supervisor,
                )
                self._client.request_stop()  # 步骤 3
                await supervisor
            supervisor.result()  # supervisor 异常原样上抛（订阅被拒等）
        finally:
            stop_waiter.cancel()
            if not supervisor.done():
                supervisor.cancel()
            await asyncio.gather(stop_waiter, supervisor, return_exceptions=True)
            if self._workers:
                await stop_inbound_workers(  # supervisor 先结束 / 强制取消
                    self._workers,
                    self._inbound_queue,
                    timeout=0.0,
                    channel="企微",
                    stop=self._stop,
                )
            logger.info(
                "企微通道 runner 已停止: dropped_inbound={}", self._dropped_inbound
            )

    # ------------------------------------------------------------------
    # 入站面
    # ------------------------------------------------------------------

    async def _handle_callback(self, frame: WeComCallbackFrameModel) -> None:
        """回调帧处理器（立即返回——耗时回复在 worker 内执行）。

        已请求停机时本处理器不再接单：回调帧不入队、不去重、不登记回复
        上下文（一条 DEBUG 即弃）。

        Args:
            frame: 回调帧（消息 / 事件）。
        """
        if self._stop.is_set():
            logger.debug(
                "企微 runner 已请求停机（丢弃该回调——不再接单）: cmd={}", frame.cmd
            )
            return
        if frame.cmd != WECOM_CMD_MSG_CALLBACK:
            self._log_event_frame(frame)
            return
        body = frame.body
        if body.msgid and self._dedup.contains(body.msgid):
            logger.debug("企微回调重复投递（msgid 去重跳过）: {}", body.msgid)
            return
        chat_id = self._chat_id_for_body(body)
        if chat_id is not None and frame.headers.req_id:
            self._reply_contexts[chat_id] = WeComReplyContextModel(
                req_id=frame.headers.req_id, chat_id=chat_id, ts_ms=self._clock()
            )
        inbound = map_wecom_callback_to_inbound(frame, ts_ms=self._clock())
        if inbound is None:
            logger.debug(
                "企微回调不可路由（跳过）: msgid={}, msgtype={}, chattype={}",
                body.msgid,
                body.msgtype,
                body.chattype,
            )
            return
        try:
            self._inbound_queue.put_nowait(inbound)
        except asyncio.QueueFull:
            self._dropped_inbound += 1
            logger.error(
                "企微入站队列已满（丢弃该消息——回调即时确认，满队丢弃即最终丢失；未登记去重仅吸收偶发重复）: "
                "chat_id={}, msgid={}, dropped={}",
                inbound.chat_id,
                inbound.message_id,
                self._dropped_inbound,
            )
            self._maybe_log_stats()
            return
        if body.msgid:
            self._dedup.remember(body.msgid)
        self._maybe_log_stats()

    def _maybe_log_stats(self) -> None:
        """按注入时钟节流输出队列深度 / 丢弃增量（仅在有积压或丢弃时）。"""
        now = self._clock()
        if now - self._last_stats_ms < self._stats_interval_ms:
            return
        self._last_stats_ms = now
        dropped_delta = self._dropped_inbound - self._last_dropped_at_stats
        self._last_dropped_at_stats = self._dropped_inbound
        pending = self.pending_inbound
        if pending <= 0 and dropped_delta <= 0:
            return
        logger.info(
            "企微入站队列观测: pending={}, capacity={}, dropped_delta={}, dropped_total={}",
            pending,
            self._inbound_queue.maxsize,
            dropped_delta,
            self._dropped_inbound,
        )

    @staticmethod
    def _log_event_frame(frame: WeComCallbackFrameModel) -> None:
        """记录事件帧（事件不产出人类回合——仅观测）。

        Args:
            frame: 事件回调帧。
        """
        event = frame.body.event
        eventtype = event.eventtype if event is not None else ""
        if eventtype == WECOM_EVENT_DISCONNECTED:
            return  # 客户端状态机已记录（被踢下线）
        logger.debug(
            "企微事件回调（不路由——仅观测）: eventtype={}, msgid={}",
            eventtype or "(空)",
            frame.body.msgid,
        )

    @staticmethod
    def _chat_id_for_body(body: WeComCallbackBodyModel) -> str | None:
        """按回调 body 推导会话键（与入站映射同一 grammar）。

        Args:
            body: 回调 body。

        Returns:
            会话键；会话类型 / 目标缺失时返回 None。
        """
        if body.chattype == WECOM_GROUP_PREFIX:
            return f"{WECOM_GROUP_PREFIX}:{body.chatid}" if body.chatid else None
        if body.chattype == WECOM_SINGLE_PREFIX:
            userid = body.sender.userid
            return f"{WECOM_SINGLE_PREFIX}:{userid}" if userid else None
        return None

    async def _worker_loop(self) -> None:
        """入站 worker（停机感知取数；路由器自身恒不抛——双重隔离）。"""
        while True:
            inbound = await next_inbound_or_stop(self._inbound_queue, self._stop)
            if inbound is None:
                return
            try:
                await self._router.handle_inbound(inbound)
            except Exception:  # 路由器契约恒不抛——防御性隔离仍在
                logger.opt(exception=True).error(
                    "企微入站消息处理异常（丢弃）: chat_id={}, msgid={}",
                    inbound.chat_id,
                    inbound.message_id,
                )

    # ------------------------------------------------------------------
    # 出站面（ChannelAdapterProtocol 实现）
    # ------------------------------------------------------------------

    async def send_message(self, message: OutboundMessageModel) -> ChannelDeliveryResultModel:
        """发送出站消息（文本分段 + 附件上传投递；先文本后附件）。

        Args:
            message: 出站消息（通道中立形态；``chat_id`` 须为 ``single:`` /
                ``group:`` grammar）。

        Returns:
            投递结果（``message_ids`` 恒空——企微应答不含消息 ID；
            ``attachment_results`` 按附件序对齐，部分成功可见）。

        Raises:
            BusinessException: chat_id grammar 非法（``VALIDATION_ERROR``）；
                **文本段**投递失败（``CHANNEL_API_ERROR`` /
                ``CHANNEL_TOKEN_MISSING``——路由器负责兜底隔离）。
        """
        target = parse_wecom_chat_id(message.chat_id)
        await self._deliver_text(message.chat_id, target, message.text)
        attachment_results: list[AttachmentDeliveryResult] = []
        for index, attachment in enumerate(message.attachments):
            outcome = await self._deliver_attachment(target, attachment, index)
            attachment_results.append(outcome)
        # 平台应答只有 errcode / errmsg——不返回消息 ID（文档化：message_ids 恒空）。
        return ChannelDeliveryResultModel(
            channel=ChannelType.WECOM,
            chat_id=message.chat_id,
            message_ids=[],
            attachment_results=attachment_results,
        )

    async def _deliver_text(
        self, chat_id: str, target: WeComChatTargetModel, text: str
    ) -> None:
        """投递文本（分段；首段优先回复上下文，其余主动推送）。

        Args:
            chat_id: 会话键（回复上下文检索键）。
            target: 解析后的会话目标。
            text: 回复文本。

        Returns:
            无（投递成功即返回；平台应答不含消息 ID）。

        Raises:
            BusinessException: 任一分段投递失败（文本段失败按 v1 语义上抛）。
        """
        segments = split_wecom_markdown_text(text)
        if not segments:
            raise BusinessException(
                code=ErrorCode.VALIDATION_ERROR,
                message="企微出站消息文本不能为空",
                details={"chat_id": chat_id},
            )
        context = self.reply_context(chat_id)
        for index, segment in enumerate(segments):
            if index == 0 and context is not None:
                await self._client.send_markdown_reply(
                    callback_req_id=context.req_id, content=segment
                )
            else:
                await self._client.send_markdown_push(target=target, content=segment)
        if len(segments) > 1:
            logger.info(
                "企微出站文本按平台上限分段投递: chat_id={}, segments={}",
                chat_id,
                len(segments),
            )

    async def _deliver_attachment(
        self,
        target: WeComChatTargetModel,
        attachment: ChannelMessageAttachment,
        index: int,
    ) -> AttachmentDeliveryResult:
        """上传并投递单个附件（失败不上抛——逐附件结果承载）。

        Args:
            target: 解析后的会话目标。
            attachment: 出站附件（base64 / url / path 三源恰其一）。
            index: 附件序（结果对齐用）。

        Returns:
            该附件投递结局（失败时 ``ok=False`` + 原因；成功时携带
            ``provider_message_id=None``——企微应答不含消息 ID）。
        """
        media_kind = wecom_media_kind_for_attachment(attachment)
        try:
            content = await self._attachment_bytes(attachment)
            media_id = await self._client.upload_media(
                content,
                media_kind=media_kind,
                filename=self._upload_filename(attachment, media_kind),
            )
            await self._client.send_media_push(
                target=target, media_kind=media_kind, media_id=media_id
            )
        except BusinessException as exc:
            logger.warning(
                "企微附件投递失败（逐附件结果承载）: kind={}, media_kind={}, error={}",
                attachment.kind.value,
                media_kind.value,
                exc.message,
            )
            return AttachmentDeliveryResult(index=index, ok=False, error=exc.message)
        except Exception as exc:  # 非业务异常（下载中断等）同样逐附件承载
            logger.opt(exception=True).warning(
                "企微附件投递异常（逐附件结果承载）: kind={}", attachment.kind.value
            )
            return AttachmentDeliveryResult(index=index, ok=False, error=str(exc))
        return AttachmentDeliveryResult(index=index, ok=True)

    async def _attachment_bytes(self, attachment: ChannelMessageAttachment) -> bytes:
        """解析附件内容字节（base64 直接 / url 下载 / path 本地读）。

        Args:
            attachment: 出站附件。

        Returns:
            明文文件字节。

        Raises:
            BusinessException: base64 非法（``VALIDATION_ERROR``）；url 源但未
                装配共享 HTTP 客户端 / 下载非 200 / 传输失败（``CHANNEL_API_ERROR``）；
                本地路径读取失败（``CHANNEL_API_ERROR``）。
        """
        if attachment.base64 is not None:
            try:
                return base64.b64decode("".join(attachment.base64.split()), validate=True)
            except ValueError as exc:
                raise BusinessException(
                    code=ErrorCode.VALIDATION_ERROR,
                    message="企微附件 base64 载荷不可解码（合法 base64 形态 required）",
                ) from exc
        if attachment.url is not None:
            return await self._fetch_url(attachment.url)
        path = attachment.path
        if path is None:
            raise BusinessException(
                code=ErrorCode.VALIDATION_ERROR,
                message="企微附件缺少媒体源（url / base64 / path 恰其一）",
            )
        return await run_blocking_ops(
            lambda: _read_local_file(path, max_bytes=self._outbound_attachment_max_bytes)
        )

    async def _fetch_url(self, url: str) -> bytes:
        """经共享 HTTP 客户端下载附件内容（无私有连接、手动重定向循环）。

        每一跳都先过出站守卫（http/https + 主机归一 + 解析后全地址私网
        拒绝）；重定向由本方法手动跟随（上限为构造期配置的
        ``media_max_redirects``——``CHANNEL_MEDIA_MAX_REDIRECTS``），
        客户端侧自动跟随关闭——避免第一跳校验后由 httpx 直接跳到私网。
        3xx 缺少 ``Location`` / 超过跳数上限均受控失败；响应按字节流累积
        并在超过 ``CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES`` 的配置值时立即
        受控失败（不把超大响应完整读入内存）。

        Args:
            url: 媒体 URL（外部载荷来源）。

        Returns:
            下载字节（不超过大小上限）。

        Raises:
            BusinessException: URL 形态违规 / 解析失败 / 重定向异常
                （``VALIDATION_ERROR``）；HTTP 客户端未装配 / 下载失败 /
                超出大小上限（``CHANNEL_API_ERROR``）。
        """
        if self._http is None:
            raise BusinessException(
                code=ErrorCode.CHANNEL_API_ERROR,
                message="企微附件 url 源需要共享 HTTP 客户端（装配缺失）",
                details={"url": url},
            )
        current_url = url
        redirects = 0
        try:
            while True:
                await validate_http_url(current_url, resolver=self._host_resolver)
                async with self._http.stream(
                    "GET", current_url, follow_redirects=False
                ) as response:
                    if response.status_code in _REDIRECT_STATUS_CODES:
                        location = response.headers.get("location", "").strip()
                        if not location:
                            raise BusinessException(
                                code=ErrorCode.CHANNEL_API_ERROR,
                                message=(
                                    "企微附件下载失败（重定向缺少 Location）: "
                                    f"{current_url}"
                                ),
                                details={
                                    "url": current_url,
                                    "status_code": response.status_code,
                                },
                            )
                        if redirects >= self._media_max_redirects:
                            raise BusinessException(
                                code=ErrorCode.CHANNEL_API_ERROR,
                                message=(
                                    "企微附件下载失败（重定向超过 "
                                    f"{self._media_max_redirects} 跳）: {url}"
                                ),
                                details={"url": url, "redirects": redirects},
                            )
                        redirects += 1
                        current_url = urljoin(current_url, location)
                        continue
                    if response.status_code != 200:
                        raise BusinessException(
                            code=ErrorCode.CHANNEL_API_ERROR,
                            message=(
                                "企微附件下载失败"
                                f"（HTTP {response.status_code}）: {current_url}"
                            ),
                            details={
                                "url": current_url,
                                "status_code": response.status_code,
                            },
                        )
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        validate_attachment_size(
                            total,
                            source="url",
                            max_bytes=self._outbound_attachment_max_bytes,
                        )
                        chunks.append(chunk)
                    return b"".join(chunks)
        except httpx.HTTPError as exc:
            raise BusinessException(
                code=ErrorCode.CHANNEL_API_ERROR,
                message=f"企微附件下载失败（传输异常）: {url}",
                details={"url": url, "error": str(exc)},
            ) from exc

    @staticmethod
    def _upload_filename(attachment: ChannelMessageAttachment, media_kind: WeComMediaKind) -> str:
        """合成上传文件名（kind + MIME 子类型派生）。

        Args:
            attachment: 出站附件。
            media_kind: 上传素材类型。

        Returns:
            文件名（如 ``image.jpeg``；无 MIME 线索时 ``<kind>.bin``）。
        """
        subtype = (attachment.media_type or "").partition("/")[2]
        extension = subtype if subtype else _UPLOAD_DEFAULT_SUBTYPE
        return f"{media_kind.value}.{extension}"


def _read_local_file(path: str, *, max_bytes: int) -> bytes:
    """读取本地附件文件（阻塞 I/O——经共享线程池下沉调用）。

    ``path`` 源仅由**内部生产者**构造（调度器报告 / 工具产物等），不是
    外部消息载荷；本函数仍施加与 url 源一致的字节上限，避免单个大文件
    把共享线程池与上传链路拖垮。

    Args:
        path: 本地文件路径（内部生产者来源）。
        max_bytes: 字节上限（``CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES``）。

    Returns:
        文件字节（不超过该上限）。

    Raises:
        BusinessException: 文件不存在 / 不可读（``CHANNEL_API_ERROR``）；
            文件超过大小上限（同码）。
    """
    try:
        with Path(path).open("rb") as handle:
            content = handle.read(max_bytes + 1)
    except OSError as exc:
        raise BusinessException(
            code=ErrorCode.CHANNEL_API_ERROR,
            message=f"企微附件本地路径读取失败: {path}",
            details={"path": path, "error": str(exc)},
        ) from exc
    validate_attachment_size(len(content), source="path", max_bytes=max_bytes)
    return content

