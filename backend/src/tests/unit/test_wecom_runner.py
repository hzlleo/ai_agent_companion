"""wecom 通道 runner 测试——fake 客户端 / fake 路由器 / 伪时钟（零真实网络）。

覆盖矩阵：

    - 入站：单聊 / 群聊映射、msgid 去重、事件帧不路由、不可路由形态跳过、
      队列过载丢弃计数、worker 处理异常隔离；
    - 回复上下文：新鲜时走 ``aibot_respond_msg``（透传回调 req_id）、过期 /
      缺失降级为主动推送（chat_type 正确）、访问器暴露；
    - 文本分段：超平台上限时首段回复 + 续段推送；
    - 附件：base64 / 本地路径 / url（共享 HTTP 池）三源上传与推送映射、
      贴纸归图片、上传失败与非法载荷逐附件失败承载、url 无池拒绝；
    - 生命周期：request_stop 只停止接单（在途回复有界做完后客户端才停机）、
      回复超上限被取消并计数、停机后回调丢弃、supervisor 先结束即零等待收口、
      强制取消收干净 worker 与 supervisor、传导客户端停机。
"""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path
from typing import Any

import httpx
import pytest
from loguru import logger

from packages.harness.channels.channel_models import (
    ChannelAttachmentKind,
    ChannelMessageAttachment,
    OutboundMessageModel,
)
from packages.harness.channels.inbound_workers import (
    INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS,
)
from packages.harness.channels.outbound_guard import (
    HostAddressResolver,
)
from packages.harness.channels.wecom.wecom_client import (
    WeComConnectionState,
    WeComLongConnectionClient,
)
from packages.harness.channels.wecom.wecom_models import (
    WECOM_CMD_RESPOND_MSG,
    WECOM_MARKDOWN_MAX_BYTES,
    WeComCallbackFrameModel,
    WeComMediaKind,
)
from packages.harness.channels.wecom.wecom_runner import WeComChannelRunner
from packages.harness.core.errors import BusinessException, ErrorCode
from tests.async_wait import (
    capture_loop_exceptions,
    drain_loop,
    unretrieved_exceptions,
    wait_until,
)
from tests.log_capture import capture_log_records
from tests.wecom_fakes import (
    FakeRouter,
    FakeWeComClient,
    FakeWeComConnector,
    RecordingSleep,
    make_callback_frame,
)


class _Clock:
    """可推进的测试时钟（epoch 毫秒——回复窗口判定输入）。"""

    def __init__(self, now_ms: int = 1_731_000_000_000) -> None:
        """初始化时钟。

        Args:
            now_ms: 初始时刻（epoch 毫秒）。
        """
        self.now_ms = now_ms

    def __call__(self) -> int:
        """读取当前时刻（epoch 毫秒）。"""
        return self.now_ms

    def advance_ms(self, delta_ms: int) -> None:
        """推进时钟。

        Args:
            delta_ms: 推进毫秒数。
        """
        self.now_ms += delta_ms


def _resolver(addresses: dict[str, tuple[str, ...]]) -> HostAddressResolver:
    """构造主机名 → 地址集合的 fake resolver（出站 URL 守卫测试）。

    Args:
        addresses: 主机名到地址元组的映射（未命中返回空元组）。

    Returns:
        异步解析函数。
    """

    async def _resolve(host: str) -> tuple[str, ...]:
        return addresses.get(host, ())

    return _resolve


def _runner(
    *,
    client: Any = None,
    router: Any = None,
    clock: _Clock | None = None,
    http_client: httpx.AsyncClient | None = None,
    host_resolver: HostAddressResolver | None = None,
    reply_window_seconds: float = 86400.0,
    inbound_queue_size: int = 16,
    worker_count: int = 1,
    dedup_capacity: int = 8,
    stats_interval_ms: int = 1_000,
    media_max_redirects: int = 3,
    outbound_attachment_max_bytes: int = 4096,
    worker_drain_timeout_seconds: float = INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS,
) -> WeComChannelRunner:
    """构造测试 runner（fake 客户端 / 路由器——零真实连接）。

    Args:
        client: 客户端替身（None = 新建）。
        router: 路由器替身（None = 新建）。
        clock: 测试时钟（None = 新建）。
        http_client: 共享 HTTP 替身（附件 url 源）。
        host_resolver: 出站附件 URL 主机解析替身（None = 系统解析）。
        reply_window_seconds: 回复窗口秒数。
        inbound_queue_size: 入站队列容量。
        worker_count: 入站 worker 数。
        dedup_capacity: msgid 去重窗口容量。
        stats_interval_ms: 队列观测 INFO 节流间隔毫秒。
        media_max_redirects: 附件 url 源重定向跟随上限（跳）。
        outbound_attachment_max_bytes: 附件字节上限。
        worker_drain_timeout_seconds: 停机等待入站 worker 收尾的上限秒数。

    Returns:
        配置好的 runner。
    """
    return WeComChannelRunner(
        client=client if client is not None else FakeWeComClient(),
        router=router if router is not None else FakeRouter(),
        reply_window_seconds=reply_window_seconds,
        http_client=http_client,
        host_resolver=host_resolver,
        inbound_queue_size=inbound_queue_size,
        worker_count=worker_count,
        dedup_capacity=dedup_capacity,
        stats_interval_ms=stats_interval_ms,
        media_max_redirects=media_max_redirects,
        outbound_attachment_max_bytes=outbound_attachment_max_bytes,
        clock=clock if clock is not None else _Clock(),
        worker_drain_timeout_seconds=worker_drain_timeout_seconds,
    )


def _text_frame(
    *,
    msgid: str = "msg-1",
    userid: str = "u1",
    chattype: str = "single",
    chatid: str | None = None,
    content: str = "你好",
    req_id: str = "cb-req-1",
) -> WeComCallbackFrameModel:
    """构造文本消息回调帧。

    Args:
        msgid: 消息唯一标志（去重键）。
        userid: 发送者 userid。
        chattype: 会话类型（single / group）。
        chatid: 群聊 ID（群聊必填）。
        content: 消息文本。
        req_id: 回调请求标识（回复上下文原料）。

    Returns:
        回调帧模型。
    """
    body: dict[str, Any] = {
        "msgid": msgid,
        "chattype": chattype,
        "from": {"userid": userid},
        "msgtype": "text",
        "text": {"content": content},
    }
    if chatid is not None:
        body["chatid"] = chatid
    return WeComCallbackFrameModel.model_validate(
        {"cmd": "aibot_msg_callback", "headers": {"req_id": req_id}, "body": body}
    )


def _text_body(
    *,
    msgid: str = "msg-1",
    userid: str = "u1",
    content: str = "你好",
) -> dict[str, Any]:
    """构造单聊文本回调 body（wire 字段名——经 fake 连接 push 进真实客户端）。"""
    return {
        "msgid": msgid,
        "chattype": "single",
        "from": {"userid": userid},
        "msgtype": "text",
        "text": {"content": content},
    }


def _stop_warnings(records: list[Any]) -> list[Any]:
    """筛出 stop_inbound_workers 写下的 WARNING 记录（按级别 + 来源函数）。"""
    return [
        record
        for record in records
        if record["level"].name == "WARNING"
        and record["function"] == "stop_inbound_workers"
    ]


class _ReplyRouter:
    """真实客户端回复链路的路由器替身（在途回复闸门 + 三向计数）。

    每条消息先在闸门上等待（模拟 LLM 生成在途），随后经真实长连接客户端
    发送 ``aibot_respond_msg``——发送、发送失败与处理被取消分别计数。
    """

    def __init__(self, *, client: WeComLongConnectionClient, gate: asyncio.Event) -> None:
        self.client = client
        self.gate = gate
        self.entered = asyncio.Event()
        self.sent = 0
        self.send_failures = 0
        self.cancelled = 0

    async def handle_inbound(self, message: Any) -> Any:
        self.entered.set()
        try:
            await self.gate.wait()
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        try:
            await self.client.send_markdown_reply(callback_req_id="cb-req-1", content="回复")
            self.sent += 1
        except Exception:
            self.send_failures += 1
        return ""


class _CountingRouter(FakeRouter):
    """在 :class:`FakeRouter` 上补一个在途取消计数（supervisor 先结束用例）。"""

    def __init__(self) -> None:
        super().__init__()
        self.cancelled = 0

    async def handle_inbound(self, message: Any) -> Any:
        self.entered.set()
        if self.hold is not None:
            try:
                await self.hold.wait()
            except asyncio.CancelledError:
                self.cancelled += 1
                raise
        return await super().handle_inbound(message)


def _real_client(connector: FakeWeComConnector) -> WeComLongConnectionClient:
    """构造真实长连接客户端（fake 传输面——零真实网络；测试参数与客户端用例一致）。"""
    return WeComLongConnectionClient(
        bot_id="test-bot-id",
        secret_env="WECOM_TEST_SECRET",
        endpoint="wss://fake.example.com",
        connector=connector,
        sleep=RecordingSleep(),
        heartbeat_interval_seconds=30.0,
        heartbeat_timeout_seconds=0.05,
        request_timeout_seconds=2.0,
        backoff_base_seconds=1.0,
        backoff_max_seconds=60.0,
        backoff_jitter_ratio=0.0,
    )


class TestInbound:
    """入站链路：回调折成路由回合并按消息号去重，事件与未知形态不投递，队列溢出丢弃计数且不误锁后续重投。"""
    async def test_single_chat_message_routed(self) -> None:
        """单聊文本 → 路由器收到 single: 会话键的入站消息。"""
        router = FakeRouter()
        client = FakeWeComClient()
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame())
            await wait_until(lambda: len(router.received) == 1)
            inbound = router.received[0]
            assert inbound.chat_id == "single:u1"
            assert inbound.text == "你好"
            assert inbound.message_id == "msg-1"
            assert inbound.is_group_chat is False
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_group_message_marked_group(self) -> None:
        """群聊回调 → group: 会话键 + 群聊标记（来源分级）。"""
        router = FakeRouter()
        client = FakeWeComClient()
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(
                _text_frame(chattype="group", chatid="chat-1", userid="u9")
            )
            await wait_until(lambda: len(router.received) == 1)
            assert router.received[0].chat_id == "group:chat-1"
            assert router.received[0].is_group_chat is True
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_duplicate_msgid_deduplicated(self) -> None:
        """同 msgid 重投只路由一次（官方文档指定 msgid 为排重键）。"""
        router = FakeRouter()
        client = FakeWeComClient()
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            frame = _text_frame(msgid="dup-1")
            await client.emit_frame(frame)
            await wait_until(lambda: len(router.received) == 1)
            await client.emit_frame(frame)
            await drain_loop()
            assert len(router.received) == 1
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_event_frame_not_routed(self) -> None:
        """事件回调不产出回合（enter_chat 仅观测）。"""
        router = FakeRouter()
        client = FakeWeComClient()
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            event = WeComCallbackFrameModel.model_validate(
                {
                    "cmd": "aibot_event_callback",
                    "headers": {"req_id": "ev-1"},
                    "body": {
                        "msgid": "ev-msg-1",
                        "msgtype": "event",
                        "event": {"eventtype": "enter_chat"},
                    },
                }
            )
            await client.emit_frame(event)
            await drain_loop()
            assert router.received == []
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_unroutable_frame_skipped(self) -> None:
        """未知消息类型不可路由（不投递到路由器）。"""
        router = FakeRouter()
        client = FakeWeComClient()
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            frame = WeComCallbackFrameModel.model_validate_json(
                make_callback_frame(
                    {
                        "msgid": "m-unknown",
                        "chattype": "single",
                        "from": {"userid": "u1"},
                        "msgtype": "location",
                    }
                )
            )
            await client.emit_frame(frame)
            await drain_loop()
            assert router.received == []
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_queue_overflow_drops_and_counts(self) -> None:
        """队列过载丢弃并计数（单 worker 被闸门占住时第二条入队、第三条丢弃）。"""
        router = FakeRouter()
        router.hold = asyncio.Event()
        client = FakeWeComClient()
        runner = _runner(client=client, router=router, inbound_queue_size=1, worker_count=1)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame(msgid="q1"))
            # 等 worker 取走第一条（队列空）后 worker 被闸门占住——此时容量 1 的
            # 队列可容纳 q2，q3 必然丢弃。
            await wait_until(lambda: runner.pending_inbound == 0)
            await client.emit_frame(_text_frame(msgid="q2"))
            await client.emit_frame(_text_frame(msgid="q3"))
            assert runner.dropped_inbound == 1
            router.hold.set()
            await wait_until(lambda: len(router.received) == 2)
        finally:
            router.hold.set()
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_queue_overflow_does_not_register_dropped_msgid(self) -> None:
        """丢弃不登记去重：同 msgid 再次到达仍可消费（仅吸收平台偶发重复）。"""
        router = FakeRouter()
        router.hold = asyncio.Event()
        client = FakeWeComClient()
        runner = _runner(client=client, router=router, inbound_queue_size=1, worker_count=1)
        captured: list[str] = []
        handler_id = logger.add(lambda message: captured.append(str(message)), level="ERROR")
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame(msgid="q1"))
            await wait_until(lambda: runner.pending_inbound == 0)
            await client.emit_frame(_text_frame(msgid="q2"))
            await client.emit_frame(_text_frame(msgid="q3"))
            assert runner.dropped_inbound == 1
            assert any(
                "企微入站队列已满" in message
                and "未登记去重" in message
                and "msgid=q3" in message
                and "dropped=1" in message
                for message in captured
            )
            router.hold.set()
            await wait_until(lambda: len(router.received) == 2 and runner.pending_inbound == 0)
            await client.emit_frame(_text_frame(msgid="q3"))
            await wait_until(lambda: len(router.received) == 3)
            assert [message.message_id for message in router.received] == ["q1", "q2", "q3"]
            assert runner.dropped_inbound == 1
        finally:
            router.hold.set()
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)
            logger.remove(handler_id)

    async def test_router_failure_isolated(self) -> None:
        """路由器异常不终止 worker（后续消息照常处理）。"""
        router = FakeRouter()
        router.fail_next = True
        client = FakeWeComClient()
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame(msgid="f1"))
            await client.emit_frame(_text_frame(msgid="f2"))
            await wait_until(lambda: len(router.received) == 1)
            assert router.received[0].message_id == "f2"
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)


class TestReplyContext:
    """回复上下文登记：回调号与会话挂钩并具时限，过窗即隐——降级走主动推送。"""
    async def test_context_registered_and_exposed(self) -> None:
        """消息回调登记回复上下文（req_id + 到达时刻）。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame(req_id="cb-42"))
            context = runner.reply_context("single:u1")
            assert context is not None
            assert context.req_id == "cb-42"
            assert runner.reply_context("single:nobody") is None
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_expired_context_hidden(self) -> None:
        """超过回复窗口的上下文不可见（降级主动推送）。"""
        clock = _Clock()
        client = FakeWeComClient()
        runner = _runner(client=client, clock=clock, reply_window_seconds=60.0)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame(req_id="cb-9"))
            assert runner.reply_context("single:u1") is not None
            clock.advance_ms(61_000)
            assert runner.reply_context("single:u1") is None
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)


class TestOutboundText:
    """文本出站择路：新鲜上下文走回复命令，缺席或过期改主动推送，超帽文本分首续两段投递。"""
    async def test_reply_uses_fresh_context(self) -> None:
        """新鲜上下文 → 首段走回复命令（透传回调 req_id）。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame(req_id="cb-77"))
            result = await runner.send_message(
                OutboundMessageModel(chat_id="single:u1", text="好的", silent=True)
            )
            assert client.markdown_replies == [("cb-77", "好的")]
            assert client.markdown_pushes == []
            assert result.message_ids == []
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_push_when_context_missing(self) -> None:
        """无上下文 → 主动推送（群聊 chat_type=2）。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await runner.send_message(
                OutboundMessageModel(chat_id="group:chat-9", text="播报")
            )
            assert client.markdown_replies == []
            target, content = client.markdown_pushes[0]
            assert target.target_id == "chat-9"
            assert target.chat_type == 2
            assert content == "播报"
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_push_when_context_expired(self) -> None:
        """上下文过期 → 主动推送（不误用陈旧 req_id）。"""
        clock = _Clock()
        client = FakeWeComClient()
        runner = _runner(client=client, clock=clock, reply_window_seconds=60.0)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame(req_id="cb-old"))
            clock.advance_ms(120_000)
            await runner.send_message(OutboundMessageModel(chat_id="single:u1", text="迟到"))
            assert client.markdown_replies == []
            assert len(client.markdown_pushes) == 1
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_long_text_segmented(self) -> None:
        """超平台上限文本分段：首段回复、续段推送。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        long_text = "a" * (WECOM_MARKDOWN_MAX_BYTES + 5)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame(req_id="cb-long"))
            await runner.send_message(
                OutboundMessageModel(chat_id="single:u1", text=long_text)
            )
            assert len(client.markdown_replies) == 1
            assert len(client.markdown_pushes) == 1
            assert len(client.markdown_replies[0][1]) == WECOM_MARKDOWN_MAX_BYTES
            assert client.markdown_pushes[0][1] == "aaaaa"
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_invalid_chat_id_rejected(self) -> None:
        """非法 chat_id grammar → VALIDATION_ERROR。"""
        runner = _runner()
        with pytest.raises(BusinessException) as exc_info:
            await runner.send_message(OutboundMessageModel(chat_id="user", text="hi"))
        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR


class TestOutboundAttachments:
    """附件出站链：三种来源取字节后上传推送，重定向逐跳复审守卫，任何一环失败都逐附件承载不拖累文本。"""
    async def test_base64_image_uploaded_and_pushed(self) -> None:
        """base64 图片 → 上传（image 类型）+ 附件推送（image 消息）。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        payload = b"image-bytes"
        attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.IMAGE,
            media_type="image/png",
            base64=base64.b64encode(payload).decode("ascii"),
        )
        result = await runner.send_message(
            OutboundMessageModel(chat_id="single:u1", text="看图", attachments=[attachment])
        )
        assert client.uploaded_content == [payload]
        assert client.uploads[0][1] is WeComMediaKind.IMAGE
        assert client.uploads[0][2] == "image.png"
        assert client.media_pushes[0][1] is WeComMediaKind.IMAGE
        assert result.attachment_results[0].ok is True

    async def test_sticker_maps_to_image(self) -> None:
        """贴纸归图片素材类型（企微无独立贴纸消息）。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.STICKER, base64=base64.b64encode(b"sticker").decode("ascii")
        )
        await runner.send_message(
            OutboundMessageModel(chat_id="single:u1", text="表情", attachments=[attachment])
        )
        assert client.uploads[0][1] is WeComMediaKind.IMAGE
        assert client.uploads[0][2] == "image.bin"

    async def test_audio_maps_to_voice(self) -> None:
        """音频附件 → voice 素材类型。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.AUDIO,
            media_type="audio/amr",
            base64=base64.b64encode(b"voice-bytes").decode("ascii"),
        )
        await runner.send_message(
            OutboundMessageModel(chat_id="single:u1", text="语音", attachments=[attachment])
        )
        assert client.uploads[0][1] is WeComMediaKind.VOICE
        assert client.media_pushes[0][1] is WeComMediaKind.VOICE

    async def test_local_path_attachment_read(self, tmp_path: Path) -> None:
        """path 源 → 本地文件读取（阻塞 I/O 经共享线程池下沉）后上传。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        file_path = tmp_path / "note.txt"
        file_path.write_bytes(b"file-content")
        attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.FILE, path=str(file_path)
        )
        result = await runner.send_message(
            OutboundMessageModel(chat_id="single:u1", text="文件", attachments=[attachment])
        )
        assert client.uploaded_content == [b"file-content"]
        assert result.attachment_results[0].ok is True

    async def test_url_attachment_downloaded_via_shared_client(self) -> None:
        """url 源 → 共享 HTTP 客户端下载后上传（不私建连接）。"""
        requests: list[str] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            requests.append(str(request.url))
            return httpx.Response(status_code=200, content=b"remote-bytes")

        transport = httpx.MockTransport(_handler)
        resolver = _resolver({"cdn.example.com": ("93.184.216.34",)})
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client, http_client=http_client, host_resolver=resolver
            )
            attachment = ChannelMessageAttachment(
                kind=ChannelAttachmentKind.IMAGE, url="https://cdn.example.com/a.png"
            )
            result = await runner.send_message(
                OutboundMessageModel(chat_id="single:u1", text="远程图", attachments=[attachment])
            )
        assert requests == ["https://cdn.example.com/a.png"]
        assert client.uploaded_content == [b"remote-bytes"]
        assert result.attachment_results[0].ok is True

    async def test_url_redirect_chain_follows_and_revalidates_each_hop(self) -> None:
        """重定向链：每跳重新过守卫（公网→公网）后跟随，最终下载成功。"""
        requests: list[str] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            requests.append(str(request.url))
            if request.url.host == "cdn.example.com":
                return httpx.Response(
                    status_code=302,
                    headers={"location": "https://cdn2.example.com/b.png"},
                )
            return httpx.Response(status_code=200, content=b"redirected-bytes")

        resolver = _resolver(
            {
                "cdn.example.com": ("93.184.216.34",),
                "cdn2.example.com": ("93.184.216.35",),
            }
        )
        transport = httpx.MockTransport(_handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client, http_client=http_client, host_resolver=resolver
            )
            result = await runner.send_message(
                OutboundMessageModel(
                    chat_id="single:u1",
                    text="远程图",
                    attachments=[
                        ChannelMessageAttachment(
                            kind=ChannelAttachmentKind.IMAGE,
                            url="https://cdn.example.com/a.png",
                        )
                    ],
                )
            )
        assert requests == [
            "https://cdn.example.com/a.png",
            "https://cdn2.example.com/b.png",
        ]
        assert client.uploaded_content == [b"redirected-bytes"]
        assert result.attachment_results[0].ok is True

    async def test_url_redirect_to_private_rejected_before_second_request(self) -> None:
        """重定向到私网：第二跳守卫拒绝，不发出第二次请求。"""
        requests: list[str] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            requests.append(str(request.url))
            return httpx.Response(
                status_code=307,
                headers={"location": "http://internal.example.com/secret.png"},
            )

        resolver = _resolver(
            {
                "cdn.example.com": ("93.184.216.34",),
                "internal.example.com": ("10.0.0.7",),
            }
        )
        transport = httpx.MockTransport(_handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client, http_client=http_client, host_resolver=resolver
            )
            result = await runner.send_message(
                OutboundMessageModel(
                    chat_id="single:u1",
                    text="远程图",
                    attachments=[
                        ChannelMessageAttachment(
                            kind=ChannelAttachmentKind.IMAGE,
                            url="https://cdn.example.com/a.png",
                        )
                    ],
                )
            )
        assert requests == ["https://cdn.example.com/a.png"]
        assert result.attachment_results[0].ok is False
        assert "私网" in (result.attachment_results[0].error or "")

    async def test_url_redirect_without_location_fails_controlled(self) -> None:
        """3xx 缺少 Location：受控失败（不无限循环 / 不整包读）。"""
        transport = httpx.MockTransport(
            lambda request: httpx.Response(status_code=302)
        )
        resolver = _resolver({"cdn.example.com": ("93.184.216.34",)})
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client, http_client=http_client, host_resolver=resolver
            )
            result = await runner.send_message(
                OutboundMessageModel(
                    chat_id="single:u1",
                    text="远程图",
                    attachments=[
                        ChannelMessageAttachment(
                            kind=ChannelAttachmentKind.IMAGE,
                            url="https://cdn.example.com/a.png",
                        )
                    ],
                )
            )
        assert result.attachment_results[0].ok is False
        assert "Location" in (result.attachment_results[0].error or "")

    async def test_url_redirect_exceeds_max_hops_fails_controlled(self) -> None:
        """重定向超过 3 跳：受控失败（初始请求 + 3 跳后第 4 个 3xx 触发）。"""
        requests: list[str] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            requests.append(str(request.url))
            return httpx.Response(
                status_code=302, headers={"location": "/next.png"}
            )

        resolver = _resolver({"cdn.example.com": ("93.184.216.34",)})
        transport = httpx.MockTransport(_handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client, http_client=http_client, host_resolver=resolver
            )
            result = await runner.send_message(
                OutboundMessageModel(
                    chat_id="single:u1",
                    text="远程图",
                    attachments=[
                        ChannelMessageAttachment(
                            kind=ChannelAttachmentKind.IMAGE,
                            url="https://cdn.example.com/a.png",
                        )
                    ],
                )
            )
        assert len(requests) == 4
        assert result.attachment_results[0].ok is False
        assert "重定向超过" in (result.attachment_results[0].error or "")

    async def test_url_resolver_failure_fails_closed_per_attachment(self) -> None:
        """resolver 失败：逐附件受控失败（fail-closed），文本照常投递。"""
        async def _boom(host: str) -> tuple[str, ...]:
            raise OSError("dns down")

        transport = httpx.MockTransport(
            lambda request: httpx.Response(status_code=200, content=b"never")
        )
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client, http_client=http_client, host_resolver=_boom
            )
            result = await runner.send_message(
                OutboundMessageModel(
                    chat_id="single:u1",
                    text="远程图",
                    attachments=[
                        ChannelMessageAttachment(
                            kind=ChannelAttachmentKind.IMAGE,
                            url="https://cdn.example.com/a.png",
                        )
                    ],
                )
            )
        assert result.attachment_results[0].ok is False
        assert "fail-closed" in (result.attachment_results[0].error or "")
        assert len(client.markdown_pushes) == 1

    async def test_url_without_http_client_fails_per_attachment(self) -> None:
        """未装配共享 HTTP 客户端 → 该附件 ok=False（文本照常投递）。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.IMAGE, url="https://cdn.example.com/a.png"
        )
        result = await runner.send_message(
            OutboundMessageModel(chat_id="single:u1", text="远程图", attachments=[attachment])
        )
        assert result.attachment_results[0].ok is False
        assert "HTTP" in (result.attachment_results[0].error or "")
        assert client.uploads == []
        assert len(client.markdown_pushes) == 1

    async def test_upload_failure_reported_per_attachment(self) -> None:
        """上传失败 → 逐附件 ok=False 承载原因；文本与其他附件照常投递。"""
        client = FakeWeComClient()
        client.upload_error = BusinessException(
            code=ErrorCode.VALIDATION_ERROR, message="企微附件超出上限"
        )
        runner = _runner(client=client)
        attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.IMAGE, base64=base64.b64encode(b"x").decode("ascii")
        )
        result = await runner.send_message(
            OutboundMessageModel(chat_id="single:u1", text="文本照发", attachments=[attachment])
        )
        assert len(client.markdown_pushes) == 1
        assert result.attachment_results[0].ok is False
        assert result.attachment_results[0].error == "企微附件超出上限"

    async def test_invalid_base64_reported_per_attachment(self) -> None:
        """非法 base64 载荷 → 逐附件失败承载（不漏到文本面）。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.IMAGE, base64="not-base64!!"
        )
        result = await runner.send_message(
            OutboundMessageModel(chat_id="single:u1", text="带附件", attachments=[attachment])
        )
        assert result.attachment_results[0].ok is False
        assert "base64" in (result.attachment_results[0].error or "")

    async def test_multiple_attachments_partial_success(self) -> None:
        """多附件部分成功：索引对齐且成败独立。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        ok_attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.IMAGE, base64=base64.b64encode(b"ok").decode("ascii")
        )
        bad_attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.FILE, url="https://cdn.example.com/f.bin"
        )
        result = await runner.send_message(
            OutboundMessageModel(
                chat_id="single:u1", text="混合", attachments=[ok_attachment, bad_attachment]
            )
        )
        assert [item.index for item in result.attachment_results] == [0, 1]
        assert [item.ok for item in result.attachment_results] == [True, False]


class TestLifecycle:
    """停机编排：先停接单、在途回复收尾后客户端才停，越限即取消，强制取消把协程全部收干净不留残任务。"""
    async def test_stop_keeps_the_client_until_inflight_replies_finish(self) -> None:
        """停机三步：接单即停、在途回复做完（连接与收帧循环仍在服务）、客户端随后才停机。"""
        connector = FakeWeComConnector()
        gate = asyncio.Event()
        client = _real_client(connector)
        router = _ReplyRouter(client=client, gate=gate)
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        try:
            await asyncio.wait_for(connector.connected_event.wait(), timeout=2.0)
            connection = connector.connections[0]
            await asyncio.wait_for(connection.subscribed_event.wait(), timeout=2.0)
            connection.push(make_callback_frame(_text_body(msgid="msg-1")))
            await wait_until(lambda: runner.pending_inbound == 1, description="回调已入队")
            await asyncio.wait_for(router.entered.wait(), timeout=2.0)
            connection.push(
                make_callback_frame(_text_body(msgid="msg-2"), req_id="cb-req-2")
            )
            await wait_until(lambda: runner.pending_inbound == 1, description="第二条消息已排队")
            runner.request_stop()
            await drain_loop()
            assert client.stop_requested is False
            assert connection.closed is False
            assert task.done() is False
            gate.set()
            await asyncio.wait_for(task, timeout=2.0)
            assert len(connection.commands_for(WECOM_CMD_RESPOND_MSG)) == 1
            assert router.sent == 1
            assert router.cancelled == 0
            assert runner.pending_inbound == 0
            assert client.stop_requested is True
            assert connection.closed is True
            assert client.state is WeComConnectionState.STOPPED
        finally:
            gate.set()
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_stop_cancels_a_reply_that_exceeds_the_bound(self) -> None:
        """回复超过排水上限（0）：在途 worker 被取消并计数，排队的消息丢弃，客户端随后才停机。"""
        connector = FakeWeComConnector()
        gate = asyncio.Event()
        client = _real_client(connector)
        router = _ReplyRouter(client=client, gate=gate)
        runner = _runner(
            client=client,
            router=router,
            worker_drain_timeout_seconds=0.0,
        )
        with (
            capture_log_records() as records,
            capture_loop_exceptions() as loop_contexts,
        ):
            task = asyncio.create_task(runner.run())
            try:
                await asyncio.wait_for(connector.connected_event.wait(), timeout=2.0)
                connection = connector.connections[0]
                await asyncio.wait_for(connection.subscribed_event.wait(), timeout=2.0)
                connection.push(make_callback_frame(_text_body(msgid="msg-1")))
                await wait_until(lambda: runner.pending_inbound == 1, description="回调已入队")
                await asyncio.wait_for(router.entered.wait(), timeout=2.0)
                connection.push(
                    make_callback_frame(_text_body(msgid="msg-2"), req_id="cb-req-2")
                )
                await wait_until(lambda: runner.pending_inbound == 1, description="第二条消息已排队")
                runner.request_stop()
                await asyncio.wait_for(task, timeout=2.0)
                assert len(connection.commands_for(WECOM_CMD_RESPOND_MSG)) == 0
                assert router.cancelled == 1
                assert client.stop_requested is True
                assert connection.closed is True
                assert client.state is WeComConnectionState.STOPPED
                assert len(_stop_warnings(records)) == 1
            finally:
                gate.set()
                runner.request_stop()
                await asyncio.wait_for(task, timeout=2.0)
            await drain_loop()
            assert unretrieved_exceptions(loop_contexts) == []

    async def test_stop_drops_callbacks_arriving_after_the_stop(self) -> None:
        """停机后到达的回调不再入队（不再接单——不去重、不登记回复上下文）。"""
        client = FakeWeComClient()
        router = FakeRouter()
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            runner.request_stop()
            await drain_loop()
            await client.emit_frame(_text_frame(msgid="after-stop"))
            await asyncio.wait_for(task, timeout=2.0)
            assert router.received == []
            assert runner.pending_inbound == 0
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)

    async def test_supervisor_failure_stops_workers_at_once(self) -> None:
        """supervisor 先结束（失败）：worker 以 0 上限立即取消，异常原样上抛且客户端未被停机。"""
        client = FakeWeComClient()
        client.run_error = RuntimeError("boom")
        router = _CountingRouter()
        router.hold = asyncio.Event()
        runner = _runner(
            client=client,
            router=router,
            worker_drain_timeout_seconds=5.0,
        )
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame())
            await asyncio.wait_for(router.entered.wait(), timeout=2.0)
            client.fail_now.set()
            with pytest.raises(RuntimeError, match="boom"):
                await asyncio.wait_for(task, timeout=2.0)
            assert router.cancelled == 1
            assert client.stop_requested is False
        finally:
            router.hold.set()
            runner.request_stop()

    async def test_a_supervisor_that_ends_during_the_drain_ends_the_wait(self) -> None:
        """停机收尾期间 supervisor 先结束：不再等上限，在途回复立即取消，异常原样上抛。"""
        client = FakeWeComClient()
        client.run_error = RuntimeError("boom")
        router = _CountingRouter()
        router.hold = asyncio.Event()
        runner = _runner(
            client=client,
            router=router,
            worker_drain_timeout_seconds=5.0,
        )
        with capture_loop_exceptions() as loop_contexts:
            task = asyncio.create_task(runner.run())
            try:
                await wait_until(lambda: client.run_started)
                await client.emit_frame(_text_frame())
                await asyncio.wait_for(router.entered.wait(), timeout=2.0)
                runner.request_stop()
                await drain_loop()
                assert task.done() is False
                client.fail_now.set()
                with pytest.raises(RuntimeError, match="boom"):
                    await asyncio.wait_for(task, timeout=2.0)
                assert router.cancelled == 1
            finally:
                router.hold.set()
                runner.request_stop()
            await drain_loop()
        assert unretrieved_exceptions(loop_contexts) == []

    async def test_cancel_without_a_stop_collects_inflight_workers(self) -> None:
        """未请求停机时 runner 任务被强制取消：在途 worker 见到取消，连接关闭，supervisor 不残留。"""
        connector = FakeWeComConnector()
        gate = asyncio.Event()
        client = _real_client(connector)
        router = _ReplyRouter(client=client, gate=gate)
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        try:
            await asyncio.wait_for(connector.connected_event.wait(), timeout=2.0)
            connection = connector.connections[0]
            await asyncio.wait_for(connection.subscribed_event.wait(), timeout=2.0)
            connection.push(make_callback_frame(_text_body(msgid="msg-1")))
            await asyncio.wait_for(router.entered.wait(), timeout=2.0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=2.0)
            assert runner.stop_requested is False
            assert router.cancelled == 1
            assert connection.closed is True
            supervisors = [
                t for t in asyncio.all_tasks() if t.get_name() == "wecom-supervisor"
            ]
            assert supervisors == []
        finally:
            gate.set()
            runner.request_stop()

    async def test_forced_cancel_during_the_drain_collects_workers_and_supervisor(self) -> None:
        """强制取消落在有界排水途中：worker 与 supervisor 都被收干净、连接关闭。"""
        connector = FakeWeComConnector()
        gate = asyncio.Event()
        client = _real_client(connector)
        router = _ReplyRouter(client=client, gate=gate)
        runner = _runner(client=client, router=router)
        with capture_loop_exceptions() as loop_contexts:
            task = asyncio.create_task(runner.run())
            try:
                await asyncio.wait_for(connector.connected_event.wait(), timeout=2.0)
                connection = connector.connections[0]
                await asyncio.wait_for(connection.subscribed_event.wait(), timeout=2.0)
                connection.push(make_callback_frame(_text_body(msgid="msg-1")))
                await wait_until(lambda: runner.pending_inbound == 1, description="回调已入队")
                await asyncio.wait_for(router.entered.wait(), timeout=2.0)
                runner.request_stop()
                await drain_loop()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await asyncio.wait_for(task, timeout=2.0)
                assert router.cancelled == 1
                assert connection.closed is True
                supervisors = [
                    t for t in asyncio.all_tasks() if t.get_name() == "wecom-supervisor"
                ]
                assert supervisors == []
            finally:
                gate.set()
                runner.request_stop()
            await drain_loop()
        assert unretrieved_exceptions(loop_contexts) == []

    async def test_stop_propagates_to_client(self) -> None:
        """request_stop 只停止接单；在途收尾完成后客户端才停机（传导保留）。"""
        client = FakeWeComClient()
        router = FakeRouter()
        router.hold = asyncio.Event()
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        await wait_until(lambda: client.run_started)
        await client.emit_frame(_text_frame())
        await asyncio.wait_for(router.entered.wait(), timeout=2.0)
        runner.request_stop()
        await drain_loop()
        assert client.stop_requested is False
        router.hold.set()
        await asyncio.wait_for(task, timeout=2.0)
        assert client.stop_requested is True
        assert runner.stop_requested is True


class TestDedupWindow:
    """去重窗口容量：超容按先进先出淘汰，被淘汰的旧消息号重新放行。"""
    async def test_window_eviction_allows_old_msgid_again(self) -> None:
        """窗口超容按 FIFO 淘汰（淘汰后的旧 msgid 可以再次通过）。"""
        router = FakeRouter()
        client = FakeWeComClient()
        runner = _runner(client=client, router=router, dedup_capacity=1)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            await client.emit_frame(_text_frame(msgid="old-1"))
            await client.emit_frame(_text_frame(msgid="new-1"))
            await client.emit_frame(_text_frame(msgid="old-1"))
            await wait_until(lambda: len(router.received) == 3)
            assert [message.message_id for message in router.received] == [
                "old-1",
                "new-1",
                "old-1",
            ]
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)


class TestObservationSurface:
    """观测面与事件边界：底层客户端可被检视，断开事件帧只归状态机消费不产回合。"""
    async def test_client_property_exposes_connection_client(self) -> None:
        """client 属性暴露底层长连接客户端（装配观测面）。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        assert runner.client is client

    async def test_disconnected_event_frame_not_routed(self) -> None:
        """断开事件帧不产出回合（客户端状态机消费）。"""
        router = FakeRouter()
        client = FakeWeComClient()
        runner = _runner(client=client, router=router)
        task = asyncio.create_task(runner.run())
        try:
            await wait_until(lambda: client.run_started)
            frame = WeComCallbackFrameModel.model_validate(
                {
                    "cmd": "aibot_event_callback",
                    "headers": {"req_id": "ev-2"},
                    "body": {
                        "msgid": "ev-msg-2",
                        "msgtype": "event",
                        "event": {"eventtype": "disconnected_event"},
                    },
                }
            )
            await client.emit_frame(frame)
            await drain_loop()
            assert router.received == []
        finally:
            runner.request_stop()
            await asyncio.wait_for(task, timeout=2.0)


class TestAttachmentFailureSurfaces:
    """附件故障面：上传、下载、读盘与越帽的失败统统折进逐附件结果，异常不上抛、文本投递不受累。"""
    async def test_unexpected_upload_error_reported_per_attachment(self) -> None:
        """非业务异常（传输中断等）同样逐附件承载，不上抛。"""

        class _ExplodingClient(FakeWeComClient):
            async def upload_media(
                self, content: bytes, *, media_kind: WeComMediaKind, filename: str
            ) -> str:
                raise RuntimeError("fake 连接中断")

        client = _ExplodingClient()
        runner = _runner(client=client)
        attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.IMAGE, base64=base64.b64encode(b"x").decode("ascii")
        )
        result = await runner.send_message(
            OutboundMessageModel(chat_id="single:u1", text="文本", attachments=[attachment])
        )
        assert result.attachment_results[0].ok is False
        assert "fake 连接中断" in (result.attachment_results[0].error or "")

    async def test_url_http_error_reported_per_attachment(self) -> None:
        """下载非 200 → 逐附件失败承载（文本照常投递）。"""

        def _handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status_code=404, content=b"missing")

        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client, http_client=http_client, host_resolver=_resolver({"cdn.example.com": ("93.184.216.34",)})
            )
            attachment = ChannelMessageAttachment(
                kind=ChannelAttachmentKind.IMAGE, url="https://cdn.example.com/gone.png"
            )
            result = await runner.send_message(
                OutboundMessageModel(chat_id="single:u1", text="远程", attachments=[attachment])
            )
        assert result.attachment_results[0].ok is False
        assert "404" in (result.attachment_results[0].error or "")

    async def test_url_transport_error_reported_per_attachment(self) -> None:
        """传输异常 → 逐附件失败承载。"""

        def _handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("fake 连接失败", request=request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client, http_client=http_client, host_resolver=_resolver({"cdn.example.com": ("93.184.216.34",)})
            )
            attachment = ChannelMessageAttachment(
                kind=ChannelAttachmentKind.IMAGE, url="https://cdn.example.com/x.png"
            )
            result = await runner.send_message(
                OutboundMessageModel(chat_id="single:u1", text="远程", attachments=[attachment])
            )
        assert result.attachment_results[0].ok is False
        assert "传输异常" in (result.attachment_results[0].error or "")

    async def test_missing_local_path_reported_per_attachment(self, tmp_path: Path) -> None:
        """本地路径不存在 → 逐附件失败承载。"""
        client = FakeWeComClient()
        runner = _runner(client=client)
        attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.FILE, path=str(tmp_path / "absent.bin")
        )
        result = await runner.send_message(
            OutboundMessageModel(chat_id="single:u1", text="文件", attachments=[attachment])
        )
        assert result.attachment_results[0].ok is False
        assert "读取失败" in (result.attachment_results[0].error or "")

    async def test_url_response_over_size_cap_fails_per_attachment(self) -> None:
        """url 响应超配置字节帽：逐附件受控失败（不阻断文本投递）。"""
        cap = 16

        def _handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status_code=200, content=b"x" * (cap + 1))

        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client,
                http_client=http_client,
                host_resolver=_resolver({"cdn.example.com": ("93.184.216.34",)}),
                outbound_attachment_max_bytes=cap,
            )
            attachment = ChannelMessageAttachment(
                kind=ChannelAttachmentKind.IMAGE, url="https://cdn.example.com/big.png"
            )
            result = await runner.send_message(
                OutboundMessageModel(chat_id="single:u1", text="远程大图", attachments=[attachment])
            )
        assert result.attachment_results[0].ok is False
        assert "超过大小上限" in (result.attachment_results[0].error or "")
        assert client.uploads == []
        assert len(client.markdown_pushes) == 1

    async def test_local_file_over_size_cap_fails_per_attachment(self, tmp_path: Path) -> None:
        """本地 path 文件超配置字节帽：逐附件受控失败。"""
        cap = 16
        big_file = tmp_path / "big.bin"
        big_file.write_bytes(b"y" * (cap + 1))
        client = FakeWeComClient()
        runner = _runner(client=client, outbound_attachment_max_bytes=cap)
        attachment = ChannelMessageAttachment(
            kind=ChannelAttachmentKind.FILE, path=str(big_file)
        )
        result = await runner.send_message(
            OutboundMessageModel(chat_id="single:u1", text="大文件", attachments=[attachment])
        )
        assert result.attachment_results[0].ok is False
        assert "超过大小上限" in (result.attachment_results[0].error or "")

    async def test_url_private_ip_literal_rejected_per_attachment(self) -> None:
        """url 指向私网 IP 字面量：受控失败且不发起下载请求。"""
        requests: list[str] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            requests.append(str(request.url))
            return httpx.Response(status_code=200, content=b"private")

        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as http_client:
            client = FakeWeComClient()
            runner = _runner(client=client, http_client=http_client)
            attachment = ChannelMessageAttachment(
                kind=ChannelAttachmentKind.IMAGE, url="http://127.0.0.1/secret.png"
            )
            result = await runner.send_message(
                OutboundMessageModel(chat_id="single:u1", text="私网图", attachments=[attachment])
            )
        assert result.attachment_results[0].ok is False
        assert "私网" in (result.attachment_results[0].error or "")
        assert requests == []


class TestPeriodicObservation:
    """队列观测 INFO（伪时钟驱动；仅积压或丢弃增量时输出）。"""

    async def test_stats_logged_after_interval_with_backlog(self) -> None:
        """推进到间隔点且有积压：999 毫秒静默、1000 毫秒落 INFO（深度与增量）。"""
        clock = _Clock()
        runner = _runner(
            client=FakeWeComClient(),
            router=FakeRouter(),
            clock=clock,
            stats_interval_ms=1_000,
        )
        await runner._handle_callback(_text_frame(msgid="obs-1"))
        captured: list[str] = []
        handler_id = logger.add(lambda message: captured.append(str(message)), level="INFO")
        try:
            clock.advance_ms(999)
            await runner._handle_callback(_text_frame(msgid="obs-1b"))
            assert not any("企微入站队列观测" in message for message in captured)
            clock.advance_ms(1)
            await runner._handle_callback(_text_frame(msgid="obs-2"))
        finally:
            logger.remove(handler_id)
        assert any(
            "企微入站队列观测" in message
            and "pending=3" in message
            and "dropped_delta=0" in message
            for message in captured
        )

    async def test_stats_silent_without_backlog_or_drop(self) -> None:
        """空队列且无丢弃：间隔到达也静默。"""
        clock = _Clock()
        runner = _runner(
            client=FakeWeComClient(),
            router=FakeRouter(),
            clock=clock,
            stats_interval_ms=1_000,
        )
        captured: list[str] = []
        handler_id = logger.add(lambda message: captured.append(str(message)), level="INFO")
        try:
            clock.advance_ms(1_000)
            runner._maybe_log_stats()
        finally:
            logger.remove(handler_id)
        assert not any("企微入站队列观测" in message for message in captured)


class TestConfiguredCommonCaps:
    """构造帽逐项落位：队列、工作线程、去重容量与观测间隔各就各位，附件字节帽与重定向上限经下载面实证。"""
    async def test_the_wecom_runner_carries_the_configured_common_caps(self) -> None:
        """构造参数逐项落位；附件字节帽经 url 下载面真实生效（恰帽过、超帽拒）。"""
        cap = 4096

        def _handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status_code=200, content=b"z" * cap)

        transport = httpx.MockTransport(_handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client,
                router=FakeRouter(),
                clock=_Clock(),
                http_client=http_client,
                host_resolver=_resolver({"cdn.example.com": ("93.184.216.34",)}),
                dedup_capacity=5,
                inbound_queue_size=7,
                worker_count=3,
                stats_interval_ms=1_000,
                media_max_redirects=1,
                outbound_attachment_max_bytes=cap,
            )
            assert runner._dedup._capacity == 5
            assert runner._inbound_queue.maxsize == 7
            assert runner._worker_count == 3
            assert runner._stats_interval_ms == 1_000
            assert runner._media_max_redirects == 1
            assert runner._outbound_attachment_max_bytes == cap
            ok_attachment = ChannelMessageAttachment(
                kind=ChannelAttachmentKind.IMAGE, url="https://cdn.example.com/a.png"
            )
            ok_result = await runner.send_message(
                OutboundMessageModel(chat_id="single:u1", text="恰帽", attachments=[ok_attachment])
            )
            assert ok_result.attachment_results[0].ok is True
            assert client.uploaded_content == [b"z" * cap]

        over_client = FakeWeComClient()

        def _over_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status_code=200, content=b"z" * (cap + 1))

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(_over_handler)
        ) as http_client:
            over_runner = _runner(
                client=over_client,
                router=FakeRouter(),
                clock=_Clock(),
                http_client=http_client,
                host_resolver=_resolver({"cdn.example.com": ("93.184.216.34",)}),
                outbound_attachment_max_bytes=cap,
            )
            over_attachment = ChannelMessageAttachment(
                kind=ChannelAttachmentKind.IMAGE, url="https://cdn.example.com/big.png"
            )
            over_result = await over_runner.send_message(
                OutboundMessageModel(
                    chat_id="single:u1", text="超帽", attachments=[over_attachment]
                )
            )
        assert over_result.attachment_results[0].ok is False
        assert "超过大小上限" in (over_result.attachment_results[0].error or "")

    async def test_redirect_hops_capped_at_the_configured_value(self) -> None:
        """配置重定向上限 1 跳：跟随一跳后第二个 3xx 受控失败（共 2 次请求）。"""
        requests: list[str] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            requests.append(str(request.url))
            return httpx.Response(status_code=302, headers={"location": "/next.png"})

        resolver = _resolver({"cdn.example.com": ("93.184.216.34",)})
        transport = httpx.MockTransport(_handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = FakeWeComClient()
            runner = _runner(
                client=client,
                http_client=http_client,
                host_resolver=resolver,
                media_max_redirects=1,
            )
            result = await runner.send_message(
                OutboundMessageModel(
                    chat_id="single:u1",
                    text="远程图",
                    attachments=[
                        ChannelMessageAttachment(
                            kind=ChannelAttachmentKind.IMAGE,
                            url="https://cdn.example.com/a.png",
                        )
                    ],
                )
            )
        assert len(requests) == 2
        assert result.attachment_results[0].ok is False
        assert "重定向超过" in (result.attachment_results[0].error or "")
