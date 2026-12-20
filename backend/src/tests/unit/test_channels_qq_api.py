"""app/api/channels_qq 路由测试——QQ webhook 端点（ASGITransport 零真实网络）。

测试策略：本地装配 FastAPI app（QQ webhook 路由 + 共享异常处理器）；
通道路由器经 ``app.state.channels_router`` 注入 fake（真实 webhook 处理器
承载展平 / 去重 / 隔离面）；token 矩阵经 conftest 硬覆盖的全局 settings
（webhook_token_env → QQ_TEST_WEBHOOK_TOKEN）+ monkeypatch env 驱动。

覆盖面：恒 200 确认形状 ``{"status": "ok"}``；鉴权矩阵（token 配置时
缺失 / scheme 不符 / 不匹配 → 401；正确 → 200；env 为空 → 鉴权关闭）；
请求体校验（非 JSON / 非 JSON 对象 → 400）；路由器未装配（通道关闭
形态）确认丢弃不 5xx；事件经真实处理器路由到 fake 路由器。
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.channels_qq import receive_qq_webhook
from app.api.channels_qq import router as qq_channels_router
from app.middleware.error_handler import register_exception_handlers
from packages.harness.channels.channel_models import (
    ChannelDeliveryResultModel,
    ChannelType,
    InboundMessageModel,
)
from packages.harness.channels.qq.qq_runner import QqWebhookRunner
from packages.harness.config.models import (
    ChannelsSettings,
    QqChannelSettings,
    Settings,
)
from packages.harness.config.settings import build_isolated_settings
from packages.harness.core.errors import BusinessException, ErrorCode
from tests.async_wait import wait_until
from tests.request_fakes import ReceiveRecorder, chunked_messages, raw_request

#: conftest 硬覆盖的测试专用 webhook token 变量（webhook_token_env 指向形态）。
_TEST_WEBHOOK_TOKEN_ENV = "QQ_TEST_WEBHOOK_TOKEN"


def _qq_settings(max_body_bytes: int) -> Settings:
    """构造隔离 Settings（QQ 体帽显式值；token 指向 conftest 的测试专用变量）。"""
    return build_isolated_settings(
        channels=ChannelsSettings(
            qq=QqChannelSettings(
                max_body_bytes=max_body_bytes,
                webhook_token_env=_TEST_WEBHOOK_TOKEN_ENV,
            )
        )
    )


class FakeChannelRouter:
    """fake ChannelRouter——记录入站消息（webhook 处理器路由目标）。"""

    def __init__(self) -> None:
        self.handled: list[InboundMessageModel] = []

    async def handle_inbound(self, message: InboundMessageModel) -> ChannelDeliveryResultModel:
        """fake 路由（记录入站——恒成功投递形态）。"""
        self.handled.append(message)
        return ChannelDeliveryResultModel(
            channel=ChannelType.QQ, chat_id=message.chat_id, message_ids=["1"]
        )


def _message_event(message_id: int = 1001) -> dict[str, Any]:
    """构造 message 事件上报 wire dict（测试直供形态）。

    Args:
        message_id: 消息 ID（逐测试错开——webhook 处理器进程内去重）。

    Returns:
        事件 wire dict。
    """
    return {
        "post_type": "message",
        "time": 1731000000,
        "message_type": "private",
        "sub_type": "friend",
        "message_id": message_id,
        "user_id": 10086,
        "message": [{"type": "text", "data": {"text": "你好"}}],
    }


def _auth_headers() -> dict[str, str]:
    """构造正确的鉴权头（conftest 硬覆盖的测试专用 token）。"""
    return {"Authorization": f"Bearer {os.environ.get(_TEST_WEBHOOK_TOKEN_ENV, '')}"}


@pytest.fixture
async def qq_app() -> AsyncIterator[tuple[FastAPI, FakeChannelRouter]]:
    """本地装配的最小 FastAPI app（QQ webhook 路由 + 异常处理器 + fake 路由器）。"""
    fake_router = FakeChannelRouter()
    app = FastAPI(docs_url=None, redoc_url=None)
    app.include_router(qq_channels_router)
    register_exception_handlers(app)
    app.state.channels_router = fake_router
    yield app, fake_router


@pytest.fixture
async def client(qq_app: tuple[FastAPI, FakeChannelRouter]) -> AsyncIterator[AsyncClient]:
    """ASGITransport 客户端（零真实网络 / 零真实服务器）。"""
    transport = ASGITransport(app=qq_app[0])
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


@pytest.fixture(autouse=True)
def _reset_webhook_dedup() -> None:
    """每测试复位 webhook 处理器进程内去重窗口（隔离铁律）。"""
    from packages.harness.channels.qq.qq_webhook import reset_qq_webhook_state

    reset_qq_webhook_state()


class TestHappyPath:
    """webhook 正常收单：接受与忽略类事件一律即时确认，仅消息体进路由。"""
    async def test_accepted_event_returns_ok_shape(
        self, client: AsyncClient, qq_app: tuple[FastAPI, FakeChannelRouter]
    ) -> None:
        """接受路径：200 + 恒确认形状 ``{"status": "ok"}`` + 事件已路由。"""
        response = await client.post(
            "/api/v1/channels/qq/webhook", json=_message_event(), headers=_auth_headers()
        )
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        fake_router = qq_app[1]
        assert len(fake_router.handled) == 1
        assert fake_router.handled[0].chat_id == "private:10086"

    async def test_ignored_event_still_returns_ok(
        self, client: AsyncClient, qq_app: tuple[FastAPI, FakeChannelRouter]
    ) -> None:
        """忽略类事件（notice）：同样 200 确认（上报方重投防线）。"""
        response = await client.post(
            "/api/v1/channels/qq/webhook",
            json=_message_event(message_id=2002) | {"post_type": "notice"},
            headers=_auth_headers(),
        )
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert qq_app[1].handled == []


class TestAuthMatrix:
    """推送鉴权矩阵：缺头 / 错 scheme / 值不匹配皆 401 且不触路由，空环境变量整体放行。"""
    async def test_missing_authorization_header_401(self, client: AsyncClient) -> None:
        """token 配置时缺失 Authorization 头：401（UNAUTHORIZED ResultDTO）。"""
        response = await client.post(
            "/api/v1/channels/qq/webhook", json=_message_event(message_id=3003)
        )
        assert response.status_code == 401
        body = response.json()
        assert body["success"] is False
        assert body["code"] == "UNAUTHORIZED"

    async def test_wrong_scheme_401(self, client: AsyncClient) -> None:
        """scheme 不符（非 Bearer）：401。"""
        response = await client.post(
            "/api/v1/channels/qq/webhook",
            json=_message_event(message_id=4004),
            headers={"Authorization": "Basic dXNlcjpwd2Q="},
        )
        assert response.status_code == 401

    async def test_bare_token_without_scheme_401(self, client: AsyncClient) -> None:
        """裸 token（无 Bearer scheme）：401（头形态契约）。"""
        response = await client.post(
            "/api/v1/channels/qq/webhook",
            json=_message_event(message_id=5005),
            headers={"Authorization": os.environ.get(_TEST_WEBHOOK_TOKEN_ENV, "")},
        )
        assert response.status_code == 401

    async def test_token_mismatch_401(self, client: AsyncClient) -> None:
        """Bearer 值不匹配：401（恒时比较面）。"""
        response = await client.post(
            "/api/v1/channels/qq/webhook",
            json=_message_event(message_id=6006),
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert response.status_code == 401

    async def test_auth_disabled_when_env_empty(
        self, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """token 环境变量为空：鉴权关闭（无头亦 200——可信内网形态）。"""
        monkeypatch.delenv(_TEST_WEBHOOK_TOKEN_ENV, raising=False)
        response = await client.post(
            "/api/v1/channels/qq/webhook", json=_message_event(message_id=7007)
        )
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

    async def test_rejected_request_does_not_reach_router(
        self, client: AsyncClient, qq_app: tuple[FastAPI, FakeChannelRouter]
    ) -> None:
        """鉴权拒绝在体解析之前：路由器零调用（鉴权先行顺序锁定）。"""
        await client.post("/api/v1/channels/qq/webhook", json=_message_event(message_id=8008))
        assert qq_app[1].handled == []


class TestBodyValidation:
    """体合法性分界：非对象 / 烂 JSON / 超深嵌套归一 400，字段畸形仍确认不进 4xx。"""
    async def test_non_object_json_body_400(
        self, client: AsyncClient, qq_app: tuple[FastAPI, FakeChannelRouter]
    ) -> None:
        """JSON 非对象（数组 / 字面量）：400（BAD_REQUEST）+ 路由器零调用。"""
        for payload in ([1, 2], "hello", 42):
            response = await client.post(
                "/api/v1/channels/qq/webhook",
                json=payload,
                headers=_auth_headers(),
            )
            assert response.status_code == 400
            body = response.json()
            assert body["success"] is False
            assert body["code"] == "BAD_REQUEST"
        assert qq_app[1].handled == []

    async def test_malformed_json_body_400(self, client: AsyncClient) -> None:
        """请求体非合法 JSON：400。"""
        response = await client.post(
            "/api/v1/channels/qq/webhook",
            content="not-json",
            headers={**_auth_headers(), "Content-Type": "application/json"},
        )
        assert response.status_code == 400

    async def test_empty_body_400(self, client: AsyncClient) -> None:
        """空请求体：400（非法 JSON 形态）。"""
        response = await client.post(
            "/api/v1/channels/qq/webhook",
            content="",
            headers={**_auth_headers(), "Content-Type": "application/json"},
        )
        assert response.status_code == 400

    async def test_deeply_nested_json_body_400(
        self, client: AsyncClient, qq_app: tuple[FastAPI, FakeChannelRouter]
    ) -> None:
        """极深嵌套 JSON（json.loads 递归上限）：400 归一（不 500——
        恒 200/4xx 契约的 RecursionError 破口回归锚）。"""
        deep_json = "[" * 200000 + "]" * 200000
        response = await client.post(
            "/api/v1/channels/qq/webhook",
            content=deep_json,
            headers={**_auth_headers(), "Content-Type": "application/json"},
        )
        assert response.status_code == 400
        body = response.json()
        assert body["success"] is False
        assert body["code"] == "BAD_REQUEST"
        assert qq_app[1].handled == []

    async def test_malformed_object_isolated_ack(
        self, client: AsyncClient, qq_app: tuple[FastAPI, FakeChannelRouter]
    ) -> None:
        """JSON 对象但字段非法：200 隔离确认（处理器容错——不进 4xx）。"""
        response = await client.post(
            "/api/v1/channels/qq/webhook",
            json={"post_type": "message", "message_id": "not-an-int"},
            headers=_auth_headers(),
        )
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert qq_app[1].handled == []


class TestQueueFullAck:
    """满队丢弃后端点仍 200（丢弃即最终丢失——上报方不会因队列满重试）。"""

    async def test_queue_full_drop_still_returns_ok(self) -> None:
        """队列满丢弃：端点仍 200 + dropped_inbound 计数。"""
        runner = QqWebhookRunner(
            router=FakeChannelRouter(),
            dedup_capacity=8,
            inbound_queue_size=1,
            worker_count=1,
            stats_interval_ms=1_000,
        )
        app = FastAPI(docs_url=None, redoc_url=None)
        app.include_router(qq_channels_router)
        register_exception_handlers(app)
        app.state.channels_qq_runner = runner
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            first = await client.post(
                "/api/v1/channels/qq/webhook",
                json=_message_event(message_id=9201),
                headers=_auth_headers(),
            )
            second = await client.post(
                "/api/v1/channels/qq/webhook",
                json=_message_event(message_id=9202),
                headers=_auth_headers(),
            )
        assert first.status_code == 200
        assert second.status_code == 200
        assert second.json() == {"status": "ok"}
        assert runner.pending_inbound == 1
        assert runner.dropped_inbound == 1


class TestBoundedBodyRead:
    """QQ 公开入站体有界（隔离 Settings 的体帽——base64 段余量面）。"""

    async def test_chunked_oversize_stops_reading_after_limit(self) -> None:
        """端点 chunked 超限：400 且后续块未被索取（提前中止）。"""
        cap = _qq_settings(8 * 1024 * 1024).channels.qq.max_body_bytes
        megabyte = 1024 * 1024
        chunks = [b"a" * (5 * megabyte), b"b" * (5 * megabyte), b"c"]
        receive = ReceiveRecorder(chunked_messages(chunks))
        app = FastAPI(docs_url=None, redoc_url=None)
        app.state.settings = _qq_settings(cap)
        request = raw_request(
            receive=receive,
            headers=[(b"authorization", _auth_headers()["Authorization"].encode("ascii"))],
            path="/api/v1/channels/qq/webhook",
            app=app,
        )
        with pytest.raises(BusinessException) as exc_info:
            await receive_qq_webhook(request)
        assert exc_info.value.code is ErrorCode.BAD_REQUEST
        assert receive.calls == 2

    async def test_declared_oversize_rejected_without_reading_stream(self) -> None:
        """声明 Content-Length 超限：400 且 ASGI 流一次都不读。"""
        cap = _qq_settings(8 * 1024 * 1024).channels.qq.max_body_bytes
        reads: list[str] = []

        async def receive() -> dict[str, Any]:
            reads.append("read")
            raise AssertionError("声明超限时不应读取请求体")

        app = FastAPI(docs_url=None, redoc_url=None)
        request = raw_request(
            receive=receive,
            headers=[
                (b"authorization", _auth_headers()["Authorization"].encode("ascii")),
                (b"content-length", str(cap + 1).encode("ascii")),
            ],
            path="/api/v1/channels/qq/webhook",
            app=app,
        )
        with pytest.raises(BusinessException) as exc_info:
            await receive_qq_webhook(request)
        assert exc_info.value.code is ErrorCode.BAD_REQUEST
        assert reads == []

    async def test_base64_segment_within_limit_accepted(self) -> None:
        """体帽内 base64 媒体段：通过并路由（合法图片段不被短文本帽误拒）。"""
        cap = _qq_settings(8 * 1024 * 1024).channels.qq.max_body_bytes
        fake_router = FakeChannelRouter()
        app = FastAPI(docs_url=None, redoc_url=None)
        app.include_router(qq_channels_router)
        register_exception_handlers(app)
        app.state.settings = _qq_settings(cap)
        app.state.channels_router = fake_router
        event = _message_event(message_id=8101)
        event["message"] = [
            {
                "type": "image",
                "data": {
                    "file": "base64://" + "A" * (cap - 64 * 1024)
                },
            }
        ]
        body = json.dumps(event).encode("utf-8")
        assert len(body) <= cap
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/channels/qq/webhook", content=body, headers=_auth_headers()
            )
        assert response.status_code == 200
        assert len(fake_router.handled) == 1

    async def test_base64_segment_over_limit_rejected(self) -> None:
        """超过体帽的 base64 体：400（通道上限拒绝）。"""
        cap = _qq_settings(8 * 1024 * 1024).channels.qq.max_body_bytes
        fake_router = FakeChannelRouter()
        app = FastAPI(docs_url=None, redoc_url=None)
        app.include_router(qq_channels_router)
        register_exception_handlers(app)
        app.state.settings = _qq_settings(cap)
        app.state.channels_router = fake_router
        event = _message_event(message_id=8102)
        event["message"] = [
            {"type": "image", "data": {"file": "base64://" + "A" * cap}}
        ]
        body = json.dumps(event).encode("utf-8")
        assert len(body) > cap
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/channels/qq/webhook", content=body, headers=_auth_headers()
            )
        assert response.status_code == 400
        assert response.json()["code"] == "BAD_REQUEST"
        assert fake_router.handled == []


class TestConfiguredWebhookCap:
    """体帽自配置面生效：帽内整收，声明超限一字节即拒且零字节读取。"""
    async def test_the_qq_webhook_cap_comes_from_settings(self) -> None:
        """体帽来自隔离 Settings：帽内体通过；声明超帽一个字节即拒（零读取）。"""
        cap = 4096
        app = FastAPI(docs_url=None, redoc_url=None)
        app.state.settings = _qq_settings(cap)
        event: dict[str, Any] = {"post_type": "message", "message_id": 4100, "pad": ""}
        event["pad"] = "a" * (cap - len(json.dumps(event)))
        body = json.dumps(event).encode("utf-8")
        assert len(body) == cap
        receive = ReceiveRecorder(
            [({"type": "http.request", "body": body, "more_body": False})]
        )
        request = raw_request(
            receive=receive,
            headers=[(b"authorization", _auth_headers()["Authorization"].encode("ascii"))],
            path="/api/v1/channels/qq/webhook",
            app=app,
        )
        ack = await receive_qq_webhook(request)
        assert ack.status == "ok"

        reads: list[str] = []

        async def refuse_receive() -> dict[str, Any]:
            reads.append("read")
            raise AssertionError("声明超限时不应读取请求体")

        over_request = raw_request(
            receive=refuse_receive,
            headers=[
                (b"authorization", _auth_headers()["Authorization"].encode("ascii")),
                (b"content-length", str(cap + 1).encode("ascii")),
            ],
            path="/api/v1/channels/qq/webhook",
            app=app,
        )
        with pytest.raises(BusinessException) as exc_info:
            await receive_qq_webhook(over_request)
        assert exc_info.value.code is ErrorCode.BAD_REQUEST
        assert reads == []


class TestRouterNotAssembled:
    """未装配形态：端点照常确认丢弃，配置缺失不演变成服务端错误。"""
    async def test_router_missing_acks_and_drops(self) -> None:
        """通道路由器未装配（通道关闭形态）：确认丢弃（不 5xx——webhook
        端点不因配置缺失而失败）。"""
        app = FastAPI(docs_url=None, redoc_url=None)
        app.include_router(qq_channels_router)
        register_exception_handlers(app)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as bare_client:
            response = await bare_client.post(
                "/api/v1/channels/qq/webhook",
                json=_message_event(message_id=9009),
                headers=_auth_headers(),
            )
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


class _BlockingRouter:
    """fake 路由器——入站处理被闸门占住（验证 ack 不等待路由完成）。"""

    def __init__(self) -> None:
        self.handled: list[InboundMessageModel] = []
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def handle_inbound(self, message: InboundMessageModel) -> ChannelDeliveryResultModel:
        self.started.set()
        await self.release.wait()
        self.handled.append(message)
        return ChannelDeliveryResultModel(
            channel=ChannelType.QQ, chat_id=message.chat_id, message_ids=["1"]
        )


class TestQueuedAck:
    """runner 装配形态：端点只入队并立即确认（不等待 LLM 回合）。"""

    async def test_ack_returned_before_slow_route_completes(self) -> None:
        """慢路由器占住 worker 时 POST 仍立即 200，随后后台完成路由。"""
        from packages.harness.channels.qq.qq_runner import QqWebhookRunner

        router = _BlockingRouter()
        runner = QqWebhookRunner(
            router=router,
            dedup_capacity=8,
            inbound_queue_size=4,
            worker_count=1,
            stats_interval_ms=1_000,
        )
        app = FastAPI(docs_url=None, redoc_url=None)
        app.include_router(qq_channels_router)
        register_exception_handlers(app)
        app.state.channels_qq_runner = runner
        task = asyncio.create_task(runner.run())
        transport = ASGITransport(app=app)
        try:
            async with AsyncClient(transport=transport, base_url="http://test") as async_client:
                response = await async_client.post(
                    "/api/v1/channels/qq/webhook",
                    json=_message_event(message_id=7001),
                    headers=_auth_headers(),
                )
            assert response.status_code == 200
            assert response.json() == {"status": "ok"}
            assert router.handled == []
            await asyncio.wait_for(router.started.wait(), timeout=5.0)
            router.release.set()
            await wait_until(lambda: len(router.handled) == 1)
            assert router.handled[0].chat_id == "private:10086"
        finally:
            router.release.set()
            runner.request_stop()
            await asyncio.wait_for(task, timeout=5.0)
