"""harness/tools 沙盒客户端测试——MockTransport 零真实网络。

覆盖矩阵：token 环境变量间接解析（缺失短路 / 变量指向）；鉴权头形状
（Bearer）；请求体 wire 形态；ok / error 映射（wire 成败终态 →
ToolResultModel——恒不抛）；传输异常 / 超时 / 非成功状态 / wire 破坏
四类失败归一；健康探测成功 / 失败矩阵；build_sandbox_client 配置面
构造（face 协议满足）。
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from packages.harness.config.models import ToolsSandboxSettings
from packages.harness.core.diagnostic_limits import ERROR_REASON_SNIPPET_LIMIT
from packages.harness.tools.sandbox import ToolSandboxClient, build_sandbox_client
from packages.harness.tools.sandbox_models import InvokeResponseModel
from packages.harness.tools.tool_models import ToolErrorCode
from tests.log_capture import capture_log_records

#: conftest 硬覆盖的测试专用 token 变量（token_env 缺省指向形态）。
_TEST_TOKEN_ENV = "SANDBOX_TEST_TOKEN"

#: conftest 硬覆盖的测试专用 token 本值。
_TEST_TOKEN = "test-only-sandbox-token"


def _client(
    handler: Any,
    *,
    token_env: str = _TEST_TOKEN_ENV,
    base_url: str = "http://127.0.0.1:8765",
    request_timeout_seconds: float = 15.0,
) -> ToolSandboxClient:
    """构造测试客户端（MockTransport + 测试 token env）。

    Args:
        handler: MockTransport 处理器。
        token_env: token 环境变量名。
        base_url: 沙盒基础 URL。
        request_timeout_seconds: 请求超时秒数。

    Returns:
        客户端实例。
    """
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ToolSandboxClient(
        http,
        base_url=base_url,
        token_env=token_env,
        request_timeout_seconds=request_timeout_seconds,
    )


def _wire_response(payload: InvokeResponseModel) -> httpx.Response:
    """构造 200 携带 wire 契约载荷的响应。

    Args:
        payload: wire 响应模型。

    Returns:
        200 JSON 响应。
    """
    return httpx.Response(200, json=payload.model_dump())


class TestConstruction:
    """沙盒凭证装配：token 从 token_env 命名的变量间接取得，缺失视同未配且 invoke 直短路。"""
    async def test_token_env_indirection(self) -> None:
        """token 环境变量间接：token_env 指向的变量本值生效。"""
        client = _client(lambda request: _wire_response(InvokeResponseModel()))
        assert client.has_token is True
        assert client.base_url == "http://127.0.0.1:8765"

    async def test_token_missing_short_circuits(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """token 变量缺失：has_token=False + invoke 短路失败（零请求发出）。"""
        monkeypatch.delenv(_TEST_TOKEN_ENV, raising=False)
        calls: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            """记录调用的处理器（短路路径不应触达）。"""
            calls.append(request)
            return _wire_response(InvokeResponseModel())

        client = _client(handler)
        assert client.has_token is False
        result = await client.invoke("http_fetch", {"url": "https://example.com/x"})
        assert result.ok is False
        assert result.tool == "http_fetch"
        assert result.error_code == ToolErrorCode.SANDBOX_TOKEN_MISSING
        assert calls == []

    async def test_token_whitespace_normalized(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """token 纯空白：strip 归一后判空（等同缺失）。"""
        monkeypatch.setenv(_TEST_TOKEN_ENV, "   ")
        client = _client(lambda request: _wire_response(InvokeResponseModel()))
        assert client.has_token is False


class TestInvokeWireShape:
    """出站请求形状：鉴权头带 Bearer、工具名入 JSON 体，端点尾斜杠亦拼接干净。"""
    async def test_auth_header_and_body_shape(self) -> None:
        """请求形状：Authorization Bearer 头 + JSON 请求体 wire 形态。"""
        captured: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            """捕获请求头与请求体。"""
            captured["url"] = str(request.url)
            captured["authorization"] = request.headers.get("Authorization")
            captured["json"] = request.read()
            return _wire_response(InvokeResponseModel(ok=True, result={"body": "ok"}))

        client = _client(handler)
        result = await client.invoke("http_fetch", {"url": "https://example.com/x"})
        assert result.ok is True
        assert captured["url"] == "http://127.0.0.1:8765/invoke"
        assert captured["authorization"] == f"Bearer {_TEST_TOKEN}"
        assert b'"tool":"http_fetch"' in captured["json"]

    async def test_base_url_trailing_slash_tolerated(self) -> None:
        """base_url 尾斜杠容错：拼接不产生双斜杠路径。"""
        captured: dict[str, str] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            """捕获请求 URL。"""
            captured["url"] = str(request.url)
            return _wire_response(InvokeResponseModel())

        client = _client(handler, base_url="http://127.0.0.1:8765/")
        await client.invoke("echo", {})
        assert captured["url"] == "http://127.0.0.1:8765/invoke"


class TestInvokeMapping:
    """应答映射契约：成败、超时、连接拒绝与坏契约统统折成结果对象且不抛，超长诊断入日志前裁剪。"""
    async def test_wire_success_maps_to_tool_result(self) -> None:
        """wire ok=True → ToolResultModel ok=True + result 透传 + 沙盒时延。"""
        client = _client(
            lambda request: _wire_response(
                InvokeResponseModel(ok=True, result={"status_code": 200}, latency_ms=42)
            )
        )
        result = await client.invoke("http_fetch", {"url": "https://example.com/x"})
        assert result.ok is True
        assert result.tool == "http_fetch"
        assert result.result == {"status_code": 200}
        assert result.error is None
        assert result.error_code is None
        assert result.latency_ms == 42

    async def test_wire_failure_maps_to_tool_result(self) -> None:
        """wire ok=False → ok=False + error 透传（result 恒空）。"""
        client = _client(
            lambda request: _wire_response(
                InvokeResponseModel(ok=False, error="目标域名不在允许清单: evil.example.org")
            )
        )
        result = await client.invoke("http_fetch", {"url": "https://evil.example.org/x"})
        assert result.ok is False
        assert result.error_code == ToolErrorCode.SANDBOX_TOOL_FAILED
        assert "允许清单" in (result.error or "")
        assert result.result == {}

    async def test_wire_failure_without_error_normalized(self) -> None:
        """wire ok=False 且 error 缺省：归一兜底文案。"""
        client = _client(lambda request: _wire_response(InvokeResponseModel(ok=False)))
        result = await client.invoke("http_fetch", {})
        assert result.ok is False
        assert result.error_code == ToolErrorCode.SANDBOX_TOOL_FAILED

    async def test_non_200_status_mapped(self) -> None:
        """非成功状态（401 鉴权失败）：ok=False + 状态码入文案。"""
        client = _client(lambda request: httpx.Response(401, json={"detail": "鉴权失败"}))
        result = await client.invoke("http_fetch", {})
        assert result.ok is False
        assert result.error_code == ToolErrorCode.SANDBOX_HTTP_STATUS
        assert "401" in (result.error or "")

    async def test_transport_error_mapped(self) -> None:
        """传输异常（连接拒绝）：ok=False 沙盒不可达（恒不抛）。"""

        def handler(request: httpx.Request) -> httpx.Response:
            """抛连接异常的处理器。"""
            raise httpx.ConnectError("connection refused")

        client = _client(handler)
        result = await client.invoke("http_fetch", {})
        assert result.ok is False
        assert result.error_code == ToolErrorCode.SANDBOX_UNREACHABLE

    async def test_timeout_mapped(self) -> None:
        """超时路径（ConnectTimeout）：ok=False 沙盒不可达（恒不抛）。"""

        def handler(request: httpx.Request) -> httpx.Response:
            """抛超时异常的处理器。"""
            raise httpx.ConnectTimeout("timed out")

        client = _client(handler)
        result = await client.invoke("http_fetch", {})
        assert result.ok is False
        assert result.error_code == ToolErrorCode.SANDBOX_UNREACHABLE
        assert "ConnectTimeout" in (result.error or "")

    async def test_malformed_wire_body_mapped(self) -> None:
        """wire 契约破坏（非法 JSON）：ok=False（恒不抛）。"""
        client = _client(lambda request: httpx.Response(200, content=b"not-json{"))
        result = await client.invoke("http_fetch", {"url": "https://example.com/x"})
        assert result.ok is False
        assert result.error_code == ToolErrorCode.SANDBOX_WIRE_INVALID

    async def test_wrong_shape_wire_log_slice_truncated_to_shared_limit(self) -> None:
        """wire 契约破坏（错型长载荷）：日志 errors 字段截断到 ERROR_REASON_SNIPPET_LIMIT。"""
        content = json.dumps({"ok": "x" * 300}).encode("utf-8")
        client = _client(lambda request: httpx.Response(200, content=content))
        with pytest.raises(ValidationError) as validation_error:
            InvokeResponseModel.model_validate_json(content)
        expected = str(validation_error.value)
        assert len(expected) > ERROR_REASON_SNIPPET_LIMIT + 1
        with capture_log_records() as records:
            result = await client.invoke("http_fetch", {"url": "https://example.com/x"})
        assert result.ok is False
        assert result.error_code == ToolErrorCode.SANDBOX_WIRE_INVALID
        messages = [
            record["message"] for record in records if "wire 契约破坏" in record["message"]
        ]
        assert messages
        assert expected[:ERROR_REASON_SNIPPET_LIMIT] in messages[0]
        assert expected[: ERROR_REASON_SNIPPET_LIMIT + 1] not in messages[0]


class TestHealthProbe:
    """存活探测矩阵：仅健康端点 200 且载荷达标判活，坏状态、坏载荷与断连一律判死且不抛。"""
    async def test_probe_success(self) -> None:
        """探测成功：200 + status=ok → True。"""
        client = _client(lambda request: httpx.Response(200, json={"status": "ok"}))
        assert await client.probe_health() is True

    async def test_probe_uses_health_endpoint(self) -> None:
        """探测端点：GET /health（无鉴权头——存活面）。"""
        captured: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            """捕获请求方法 / 路径 / 头。"""
            captured["method"] = request.method
            captured["url"] = str(request.url)
            captured["authorization"] = request.headers.get("Authorization")
            return httpx.Response(200, json={"status": "ok"})

        client = _client(handler)
        assert await client.probe_health() is True
        assert captured["method"] == "GET"
        assert captured["url"] == "http://127.0.0.1:8765/health"
        assert captured["authorization"] is None

    async def test_probe_non_200(self) -> None:
        """探测非 200（503）：False。"""
        client = _client(lambda request: httpx.Response(503))
        assert await client.probe_health() is False

    async def test_probe_transport_error(self) -> None:
        """探测传输异常：False（恒不抛）。"""

        def handler(request: httpx.Request) -> httpx.Response:
            """抛连接异常的处理器。"""
            raise httpx.ConnectError("refused")

        client = _client(handler)
        assert await client.probe_health() is False

    async def test_probe_wrong_body(self) -> None:
        """探测载荷 status 非 ok：False。"""
        client = _client(lambda request: httpx.Response(200, json={"status": "bad"}))
        assert await client.probe_health() is False

    async def test_probe_malformed_body(self) -> None:
        """探测载荷非法 JSON：False。"""
        client = _client(lambda request: httpx.Response(200, content=b"garbage"))
        assert await client.probe_health() is False


class TestFactory:
    """装配入口：build_sandbox_client 以真实沙盒配置实例化客户端并逐项继承。"""
    async def test_build_sandbox_client_from_settings_face(self) -> None:
        """build_sandbox_client：真实 ToolsSandboxSettings（face 协议满足）
        + 配置透传。"""
        settings = ToolsSandboxSettings(
            enabled=True,
            base_url="http://127.0.0.1:9999",
            token_env=_TEST_TOKEN_ENV,
            request_timeout_seconds=7.5,
        )
        http = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"status": "ok"})
            )
        )
        client = build_sandbox_client(http, settings)
        assert client.base_url == "http://127.0.0.1:9999"
        assert client.has_token is True
        assert await client.probe_health() is True
