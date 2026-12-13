"""外部 HTTP 扩展工具执行器测试——请求构造 / 占位 / 安全帽 / 错误语义。"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from packages.harness.chat.chat_models import ChatSessionStateModel
from packages.harness.chat.service import ChatService
from packages.harness.config.models import ExtensionsConfig, ExtensionTool
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.llm.limits import ContextBudgetModel, limits_for_request
from packages.harness.llm.llm_models import ChatResponseModel, ToolCallModel
from packages.harness.memory.models import MemoryProvenance
from packages.harness.persona.chara_card import CharaCardModel
from packages.harness.tools.extension_registry import register_extension_tools
from packages.harness.tools.extension_tools import build_extension_tool
from packages.harness.tools.registry import ToolRegistry
from packages.harness.tools.tool_models import (
    ToolErrorCode,
    ToolExecutor,
    ToolSpecModel,
)


def _extension(
    *,
    name: str = "calendar_query",
    url: str = "http://service.local/query",
    method: str = "POST",
    headers: dict[str, str] | None = None,
    result_path: str = "",
    timeout_ms: int = 5000,
    response_max_bytes: int = 65536,
    parameters: dict[str, Any] | None = None,
) -> ExtensionTool:
    """构造测试用扩展工具声明。"""
    params = parameters or {
        "type": "object",
        "properties": {
            "date": {"type": "string"},
            "note": {"type": "string"},
            "item": {"type": "string"},
            "verbose": {"type": "string"},
        },
        "required": ["date"],
        "additionalProperties": False,
    }
    return ExtensionTool.model_validate(
        {
            "name": name,
            "description": "测试扩展工具",
            "parameters": params,
            "kind": "http",
            "http": {
                "url": url,
                "method": method,
                "headers": headers or {},
                "timeout_ms": timeout_ms,
                "response_max_bytes": response_max_bytes,
                "result_path": result_path,
            },
        }
    )


def _register(
    tool: ExtensionTool, factory: Any, *, clock: Any = None
) -> tuple[ToolRegistry, ToolSpecModel, ToolExecutor]:
    """构建并注册扩展工具（返回注册表与规格执行器）。"""
    assert tool.http is not None
    spec, executor = build_extension_tool(
        tool, tool.http, http_client_factory=factory, clock=clock
    )
    registry = ToolRegistry()
    registry.register(spec, executor)
    return registry, spec, executor


async def test_post_success_extracts_result_path_and_wires_timeout() -> None:
    """POST：JSON body=参数、result_path 提取、超时注入与时间戳。"""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        """记录请求并返回固定 JSON。"""
        seen["method"] = request.method
        seen["body"] = json.loads(request.content)
        seen["timeout"] = request.extensions.get("timeout")
        return httpx.Response(200, json={"events": [{"title": "站会"}]})

    tool = _extension(result_path="events", timeout_ms=250)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client, clock=lambda: 1234)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is True
    assert result.result["text"] == '[{"title":"站会"}]'
    assert result.result["status_code"] == 200
    assert result.result["fetched_at_ms"] == 1234
    assert seen["method"] == "POST"
    assert seen["body"] == {"date": "2026-01-01"}
    assert seen["timeout"]["read"] == 0.25


async def test_get_encodes_url_placeholder_and_sends_query() -> None:
    """GET：URL 占位值 URL 编码；未占位的参数进入查询串。"""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        """记录 URL 并返回固定 JSON。"""
        seen["method"] = request.method
        seen["raw_path"] = request.url.raw_path.split(b"?")[0]
        seen["params"] = dict(request.url.params)
        return httpx.Response(200, json={"items": [1, 2]})

    tool = _extension(
        url="http://service.local/items/{item}/detail",
        method="GET",
        result_path="items",
        parameters={
            "type": "object",
            "properties": {
                "item": {"type": "string"},
                "verbose": {"type": "string"},
            },
            "required": ["item"],
            "additionalProperties": False,
        },
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"item": "a/b", "verbose": "1"})
    assert result.ok is True
    assert seen["method"] == "GET"
    assert seen["raw_path"] == b"/items/a%2Fb/detail"
    assert seen["params"] == {"verbose": "1"}


async def test_env_placeholder_resolves_header_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """{env:VAR} 构造期解析：真实 env 值进入请求头。"""
    monkeypatch.setenv("EXT_TEST_TOKEN", "env-secret-value")
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        """记录 Authorization 头。"""
        seen["authorization"] = request.headers.get("authorization", "")
        return httpx.Response(200, json={})

    tool = _extension(headers={"Authorization": "{env:EXT_TEST_TOKEN}"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is True
    assert seen["authorization"] == "env-secret-value"


async def test_env_placeholder_missing_fails_build(monkeypatch: pytest.MonkeyPatch) -> None:
    """{env:VAR} 缺失：构造期受控失败（装配层据此跳过）。"""
    monkeypatch.delenv("EXT_MISSING_TOKEN", raising=False)
    tool = _extension(headers={"Authorization": "{env:EXT_MISSING_TOKEN}"})
    assert tool.http is not None
    with pytest.raises(BusinessException) as exc_info:
        build_extension_tool(
            tool, tool.http, http_client_factory=lambda: httpx.AsyncClient()
        )
    assert "EXT_MISSING_TOKEN" in exc_info.value.message


async def test_header_argument_substitution_success() -> None:
    """header 中的参数占位：执行期替换为调用值。"""
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        """记录自定义头。"""
        seen["item"] = request.headers.get("x-item", "")
        return httpx.Response(200, json={})

    tool = _extension(headers={"X-Item": "{item}"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01", "item": "abc"})
    assert result.ok is True
    assert seen["item"] == "abc"


async def test_header_argument_newline_rejected() -> None:
    """header 参数值含换行：受控失败（禁止头注入）。"""
    tool = _extension(headers={"X-Note": "{note}"})
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(
            tool.name, {"date": "2026-01-01", "note": "line1\nline2"}
        )
    assert result.ok is False
    assert result.error_code == ToolErrorCode.EXTENSION_PLACEHOLDER_INVALID
    assert "含换行" in (result.error or "")


async def test_undeclared_placeholder_fails_build() -> None:
    """URL 引用未声明参数占位：构造期受控失败。"""
    tool = _extension(url="http://service.local/{unknown}/x")
    assert tool.http is not None
    with pytest.raises(BusinessException) as exc_info:
        build_extension_tool(
            tool, tool.http, http_client_factory=lambda: httpx.AsyncClient()
        )
    assert "未声明" in exc_info.value.message


async def test_non_2xx_error_includes_status_and_body_not_headers() -> None:
    """非 2xx：错误含状态码与响应片段，不含响应头。"""
    def handler(request: httpx.Request) -> httpx.Response:
        """返回 401 与一个敏感响应头。"""
        return httpx.Response(
            401,
            content=b'denied by calendar service',
            headers={"X-Secret": "super-secret-header-value"},
        )

    tool = _extension()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.EXTENSION_HTTP_STATUS
    error = result.error or ""
    assert "401" in error
    assert "denied by calendar service" in error
    assert "super-secret-header-value" not in error


async def test_non_2xx_body_snippet_truncated() -> None:
    """非 2xx 响应片段：按字符上限截断。"""
    def handler(request: httpx.Request) -> httpx.Response:
        """返回 500 与超长正文。"""
        return httpx.Response(500, content=("A" * 400 + "ENDMARK").encode())

    tool = _extension()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.EXTENSION_HTTP_STATUS
    assert "ENDMARK" not in (result.error or "")


async def test_response_size_cap() -> None:
    """响应体超过 response_max_bytes：受控失败。"""
    def handler(request: httpx.Request) -> httpx.Response:
        """返回超出上限的正文。"""
        return httpx.Response(200, content=b"x" * 100)

    tool = _extension(response_max_bytes=10)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.EXTENSION_RESPONSE_TOO_LARGE
    assert "字节上限" in (result.error or "")


class _CountingBodyStream(httpx.AsyncByteStream):
    """可计数异步响应体（记录传输层实际被消费的字节数）。"""

    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = chunks
        self.bytes_read = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.chunks:
            self.bytes_read += len(chunk)
            yield chunk


async def test_response_size_cap_stops_stream_mid_read() -> None:
    """超过字节帽：读到上限即停止消费（未读完整 body）并受控失败。"""
    stream = _CountingBodyStream([b"x" * 10 for _ in range(10)])

    def handler(request: httpx.Request) -> httpx.Response:
        """返回计数流响应。"""
        return httpx.Response(200, stream=stream)

    tool = _extension(response_max_bytes=25)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.EXTENSION_RESPONSE_TOO_LARGE
    assert "字节上限" in (result.error or "")
    assert stream.bytes_read < 100


async def test_header_unicode_encoding_failure_is_controlled() -> None:
    """header 值含非 ASCII：编码异常转为受控中文错误（不上抛）。"""
    tool = _extension(headers={"X-Note": "中文"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.EXTENSION_TRANSPORT_ERROR
    assert (result.error or "").startswith("EXTENSION_TRANSPORT_ERROR: ")
    assert "UnicodeEncodeError" in (result.error or "")


@pytest.mark.parametrize(
    ("property_schema", "value"),
    [
        pytest.param({"type": "string", "enum": ["a", "b"]}, "c", id="enum"),
        pytest.param(
            {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
            "2026/01/01",
            id="pattern",
        ),
        pytest.param(
            {"type": "array", "items": {"type": "integer"}},
            [1, "2"],
            id="items-strict",
        ),
        pytest.param(
            {"type": "array", "items": {"type": "integer"}, "minItems": 2},
            [1],
            id="minItems",
        ),
        pytest.param(
            {"type": "array", "items": {"type": "integer"}, "maxItems": 1},
            [1, 2],
            id="maxItems",
        ),
        pytest.param(
            {"type": "array", "items": {"type": "integer", "minimum": 5}},
            [1],
            id="items-minimum",
        ),
        pytest.param(
            {"type": "array", "items": {"type": "string", "pattern": r"^[a-z]+$"}},
            ["123"],
            id="items-pattern",
        ),
        pytest.param(
            {"type": "array", "items": {"type": "string", "enum": ["a", "b"]}},
            ["c"],
            id="items-enum",
        ),
    ],
)
async def test_json_schema_constraints_reject_violations(
    property_schema: dict[str, Any], value: object
) -> None:
    """enum / pattern / items / minItems / maxItems 越界：参数校验失败。"""
    parameters = {
        "type": "object",
        "properties": {"date": property_schema},
        "required": ["date"],
    }
    tool = _extension(parameters=parameters)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": value})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED


@pytest.mark.parametrize(
    ("property_schema", "value"),
    [
        pytest.param({"type": "integer"}, "2", id="integer-string"),
        pytest.param({"type": "integer"}, True, id="integer-bool"),
        pytest.param({"type": "number"}, "1.5", id="number-string"),
        pytest.param({"type": "boolean"}, 1, id="boolean-int"),
        pytest.param({"type": "string"}, 1, id="string-int"),
    ],
)
async def test_json_schema_strict_types_reject_coercion(
    property_schema: dict[str, Any], value: object
) -> None:
    """JSON Schema 语义不接受字符串/数字强转：严格类型拒绝。"""
    parameters = {
        "type": "object",
        "properties": {"date": property_schema},
        "required": ["date"],
    }
    tool = _extension(parameters=parameters)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": value})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED


async def test_json_schema_constraints_accept_valid_values() -> None:
    """合法 enum / pattern / 数组长度与元素类型：通过校验并执行。"""
    parameters = {
        "type": "object",
        "properties": {
            "date": {
                "type": "string",
                "enum": ["2026-01-01", "2026-01-02"],
                "pattern": r"^\d{4}-\d{2}-\d{2}$",
            },
            "tags": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
                "maxItems": 2,
            },
        },
        "required": ["date"],
    }
    tool = _extension(parameters=parameters)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(
            tool.name, {"date": "2026-01-01", "tags": ["a", "b"]}
        )
    assert result.ok is True


async def test_json_schema_items_constraints_accept_valid_elements() -> None:
    """items 元素级约束：满足 minimum / pattern 的元素通过校验并执行。"""
    parameters = {
        "type": "object",
        "properties": {
            "scores": {
                "type": "array",
                "items": {"type": "integer", "minimum": 5, "maximum": 10},
            },
            "codes": {
                "type": "array",
                "items": {"type": "string", "pattern": r"^[a-z]+$", "minLength": 2},
            },
        },
        "required": ["scores"],
    }
    tool = _extension(parameters=parameters)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(
            tool.name, {"scores": [5, 10], "codes": ["ab", "xyz"]}
        )
    assert result.ok is True


async def test_items_mixed_enum_with_satisfying_member_is_usable() -> None:
    """items 级混合类型 enum：存在满足类型与约束的成员时照常注册并可执行。

    ``"a"`` 同时满足 ``type=string`` / ``enum`` / ``pattern``；``1`` 只被类型
    拒绝，不影响 schema 可用性（成员顺序无关）。
    """
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {
                "tags": {
                    "type": "array",
                    "items": {"type": "string", "enum": [1, "a"], "pattern": "^a$"},
                },
            },
            "required": ["tags"],
        }
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, spec, _ = _register(tool, lambda: client)
        accepted = await registry.execute(tool.name, {"tags": ["a"]})
        enum_violation = await registry.execute(tool.name, {"tags": ["c"]})
        type_violation = await registry.execute(tool.name, {"tags": [1]})

    assert accepted.ok is True
    assert enum_violation.ok is False
    assert enum_violation.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert type_violation.ok is False
    assert type_violation.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert spec.args_model is not None
    with pytest.raises(ValidationError) as exc_info:
        spec.args_model.model_validate({"tags": [1]})
    assert [error["type"] for error in exc_info.value.errors()] == ["string_type"]


async def test_incompatible_schema_skipped_at_registration() -> None:
    """矛盾 schema：装配期失败被隔离——该工具 skipped + reason，不注册。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {
                "tags": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["a"], "pattern": "^b$"},
                },
            },
            "required": ["tags"],
        }
    )
    config = ExtensionsConfig(enabled=True, allow_override_builtin=False, tools=[tool])

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry = ToolRegistry()
        report = register_extension_tools(
            registry, config, http_client_factory=lambda: client
        )

    assert report.registered == []
    assert report.skipped_count == 1
    assert report.skipped[0].name == tool.name
    assert "tags" in report.skipped[0].reason
    assert "pattern" in report.skipped[0].reason
    assert registry.tool_names == []


@pytest.mark.parametrize(
    "property_schema",
    [
        pytest.param(
            {"type": "string", "enum": ["a"], "pattern": "^b$"},
            id="enum-all-pattern-mismatch",
        ),
        pytest.param(
            {"type": "string", "enum": ["ab", "x"], "minLength": 3},
            id="enum-all-too-short",
        ),
        pytest.param(
            {"type": "integer", "minimum": 5, "maximum": 1},
            id="minimum-above-maximum",
        ),
        pytest.param(
            {"type": "string", "minLength": 5, "maxLength": 1},
            id="minLength-above-maxLength",
        ),
        pytest.param(
            {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 1},
            id="minItems-above-maxItems",
        ),
    ],
)
async def test_value_contradictory_schema_rejected_at_assembly(
    property_schema: dict[str, Any],
) -> None:
    """enum 无成员满足约束 / 范围倒置：装配期受控失败（工具跳过）。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {"value": property_schema},
            "required": ["value"],
        }
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    ) as client:
        with pytest.raises(BusinessException) as exc_info:
            _register(tool, lambda: client)

    assert exc_info.value.code == ErrorCode.INTERNAL_ERROR
    assert "value" in (exc_info.value.message or "")


async def test_enum_constraint_with_satisfying_member_accepted() -> None:
    """enum 至少一个成员满足值约束：装配通过并可执行。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {"type": "string", "enum": ["ab", "c"], "minLength": 2}
            },
            "required": ["value"],
        }
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"value": "ab"})

    assert result.ok is True


async def test_non_json_response_fails_controlled() -> None:
    """非 JSON 响应：受控失败。"""
    def handler(request: httpx.Request) -> httpx.Response:
        """返回纯文本正文。"""
        return httpx.Response(200, content=b"not-json")

    tool = _extension()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.EXTENSION_INVALID_JSON
    assert "合法 JSON" in (result.error or "")


async def test_result_path_miss_fails_controlled() -> None:
    """result_path 未命中：受控失败。"""
    def handler(request: httpx.Request) -> httpx.Response:
        """返回不含目标键的 JSON。"""
        return httpx.Response(200, json={"other": 1})

    tool = _extension(result_path="events")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is False
    assert result.result == {}
    assert result.error_code == ToolErrorCode.EXTENSION_RESULT_PATH_MISSING
    assert (result.error or "").startswith("EXTENSION_RESULT_PATH_MISSING: ")


async def test_redirect_not_followed() -> None:
    """3xx 不跟随：客户端默认跟随也会因请求级禁用而停在 302。"""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """首次返回 302，后续返回 200。"""
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(302, headers={"Location": "http://service.local/final"})
        return httpx.Response(200, json={"events": []})

    tool = _extension()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=True
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.EXTENSION_HTTP_STATUS
    assert "302" in (result.error or "")
    assert len(calls) == 1


async def test_timeout_and_connect_errors_isolated() -> None:
    """超时 / 连接失败：受控失败且不上抛。"""
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        """模拟读超时。"""
        raise httpx.ReadTimeout("slow", request=request)

    def connect_handler(request: httpx.Request) -> httpx.Response:
        """模拟连接失败。"""
        raise httpx.ConnectError("down", request=request)

    tool = _extension()
    cases = (
        (timeout_handler, ToolErrorCode.EXTENSION_TIMEOUT, "超时"),
        (connect_handler, ToolErrorCode.EXTENSION_TRANSPORT_ERROR, "ConnectError"),
    )
    for handler, error_code, marker in cases:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            registry, _, _ = _register(tool, lambda: client)
            result = await registry.execute(tool.name, {"date": "2026-01-01"})
        assert result.ok is False
        assert result.error_code == error_code
        assert marker in (result.error or "")


async def test_whole_json_returned_when_result_path_empty() -> None:
    """result_path 为空：整个 JSON 文档作为文本结果。"""
    def handler(request: httpx.Request) -> httpx.Response:
        """返回固定 JSON。"""
        return httpx.Response(200, json={"a": 1})

    tool = _extension()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is True
    assert result.result["text"] == '{"a":1}'


class _ScriptedGateway:
    """脚本化网关（工具调用一次后返回最终文本）。"""

    def __init__(self, responses: list[ChatResponseModel]) -> None:
        """初始化响应队列。"""
        self._responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    def resolve_limits(
        self,
        role: Any,
        *,
        purpose: str | None = None,
        intimacy_level: int | None = None,
        params: Any = None,
    ) -> ContextBudgetModel:
        """返回默认大条目的预算快照（真实网关纯查询的同形替身——既有断言零变更）。"""
        return limits_for_request(131072, 122880, 8192, None)[0]

    async def chat_by_role(
        self, role: Any, messages: Any, params: Any = None, **kwargs: Any
    ) -> ChatResponseModel:
        """记录请求并弹出下一响应。"""
        self.requests.append({"role": role, "messages": list(messages), "kwargs": kwargs})
        return self._responses.pop(0)


async def test_chat_tool_loop_end_to_end_with_extension_tool() -> None:
    """ChatService 工具循环：LLM tool_call → 扩展执行器 → 结果回灌。"""
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """记录调用参数并返回事件列表。"""
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"events": [{"title": "站会"}]})

    tool = _extension(result_path="events")
    gateway = _ScriptedGateway(
        [
            ChatResponseModel(
                content="",
                tool_calls=[
                    ToolCallModel(
                        id="call-1",
                        name=tool.name,
                        arguments={"date": "2026-01-01"},
                    )
                ],
            ),
            ChatResponseModel(content="明天有站会。"),
        ]
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        registry, spec, _ = _register(tool, lambda: client)
        service = ChatService(gateway=gateway, tools=[spec], tool_executor=registry)
        state = ChatSessionStateModel(
            persona_id=7,
            persona_name="test-persona",
            display_name="测试人格",
            card=CharaCardModel(name="test-persona"),
        )
        content = await service.reply(state, "查一下明天的日程")
    assert content == "明天有站会。"
    assert seen == [{"date": "2026-01-01"}]
    feedback = gateway.requests[1]["messages"][-1]
    assert "站会" in feedback.content
    assert feedback.tool_call_id == "call-1"


async def test_extension_tool_owner_only_hidden_from_peer() -> None:
    """owner-only 扩展工具：owner 回合可见，peer 回合被结构性剔除。"""
    tool = _extension()

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    ) as client:
        registry, spec, _ = _register(tool, lambda: client)
        owner_gateway = _ScriptedGateway([ChatResponseModel(content="主人回复")])
        owner_service = ChatService(
            gateway=owner_gateway,
            tools=[spec],
            tool_executor=registry,
            owner_only_tools=frozenset({tool.name}),
        )
        state = ChatSessionStateModel(
            persona_id=7,
            persona_name="test-persona",
            display_name="测试人格",
            card=CharaCardModel(name="test-persona"),
        )
        await owner_service.reply(state, "查日程")
        peer_gateway = _ScriptedGateway([ChatResponseModel(content="群友回复")])
        peer_service = ChatService(
            gateway=peer_gateway,
            tools=[spec],
            tool_executor=registry,
            owner_only_tools=frozenset({tool.name}),
        )
        await peer_service.reply(
            state, "查日程", sender_provenance=MemoryProvenance.PEER
        )

    owner_tools = owner_gateway.requests[0]["kwargs"]["tools"]
    assert [definition.name for definition in owner_tools] == [tool.name]
    assert peer_gateway.requests[0]["kwargs"]["tools"] is None


async def test_extension_tool_peer_visible_when_not_owner_only() -> None:
    """expose_to_peer=true 的映射结果（不在 owner-only 集合）对 peer 可见。"""
    tool = _extension()

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    ) as client:
        registry, spec, _ = _register(tool, lambda: client)
        gateway = _ScriptedGateway([ChatResponseModel(content="群友回复")])
        service = ChatService(
            gateway=gateway,
            tools=[spec],
            tool_executor=registry,
            owner_only_tools=frozenset(),
        )
        state = ChatSessionStateModel(
            persona_id=7,
            persona_name="test-persona",
            display_name="测试人格",
            card=CharaCardModel(name="test-persona"),
        )
        await service.reply(state, "查日程", sender_provenance=MemoryProvenance.PEER)

    peer_tools = gateway.requests[0]["kwargs"]["tools"]
    assert [definition.name for definition in peer_tools] == [tool.name]


async def test_invalid_url_runtime_failure_isolated() -> None:
    """运行期 URL 非法（端口非数字）：受控失败且不上抛。"""
    tool = _extension(url="http://service.local:bad/query")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"date": "2026-01-01"})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.EXTENSION_TRANSPORT_ERROR
    assert "InvalidURL" in (result.error or "")


# ---------------------------------------------------------------------------
# 装配期 schema 编译边界（无法编译 / 属性名遮蔽 / 合法非标识符）
# ---------------------------------------------------------------------------

#: 遮蔽 BaseModel 既有成员的属性名（create_model 仅发 UserWarning）。
_SHADOWING_PROPERTY_NAMES = [
    "json",
    "copy",
    "schema",
    "model_fields",
    "model_extra",
]


def _assembly_report(parameters: dict[str, Any]) -> Any:
    """构造单工具扩展配置并装配，返回装配报告（HTTP 工厂装配期不调用）。"""
    tool = _extension(parameters=parameters)
    config = ExtensionsConfig(enabled=True, allow_override_builtin=False, tools=[tool])
    return register_extension_tools(
        ToolRegistry(), config, http_client_factory=lambda: httpx.AsyncClient()
    )


@pytest.mark.parametrize(
    ("prop_name", "property_schema"),
    [
        pytest.param("x", {"type": "string", "pattern": "^a("}, id="illegal-regex"),
        pytest.param("x", {"type": "string", "pattern": "(?<=a)b"}, id="lookbehind"),
        pytest.param("x", {"type": "string", "pattern": r"(a)\1"}, id="backreference"),
        pytest.param("x", {"type": "string", "minLength": 10**30}, id="huge-minLength"),
        pytest.param("model_dump", {"type": "string"}, id="protected-member"),
        pytest.param("model_config", {"type": "string"}, id="config-slot"),
        pytest.param("_private", {"type": "string"}, id="leading-underscore"),
        pytest.param("__class__", {"type": "string"}, id="dunder-class"),
        pytest.param("__init__", {"type": "string"}, id="dunder-init"),
        pytest.param("__fields__", {"type": "string"}, id="dunder-fields"),
    ],
)
async def test_uncompilable_parameter_schema_skipped_at_assembly(
    prop_name: str, property_schema: dict[str, Any]
) -> None:
    """create_model 无法编译的 schema：装配期隔离（skipped + 原因），不逃逸。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {prop_name: property_schema},
            "required": [prop_name],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert report.skipped[0].name == "calendar_query"
    assert "无法编译" in report.skipped[0].reason


@pytest.mark.parametrize("prop_name", _SHADOWING_PROPERTY_NAMES)
async def test_shadowing_property_name_skipped_at_assembly(prop_name: str) -> None:
    """属性名遮蔽 BaseModel 成员（UserWarning）升级为装配期隔离。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {prop_name: {"type": "string"}},
            "required": [prop_name],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert report.skipped[0].name == "calendar_query"
    assert "遮蔽" in report.skipped[0].reason


@pytest.mark.parametrize("prop_name", ["", "my-param", "a.b"])
async def test_non_identifier_property_names_register(prop_name: str) -> None:
    """空串 / 含连字符 / 含点的属性名不触发遮蔽警告，照常注册。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {prop_name: {"type": "string"}},
            "required": [prop_name],
        }
    )
    assert report.registered == ["calendar_query"]
    assert report.skipped_count == 0


# ---------------------------------------------------------------------------
# 元 schema 校验（结构非法 → 装配期隔离；Rust 合法正则不被误拒）
# ---------------------------------------------------------------------------

_META_INVALID_PARAMETERS = [
    pytest.param(
        {
            "type": "object",
            "properties": {"x": {"type": "string", "minLength": -1}},
            "required": ["x"],
        },
        id="negative-minLength",
    ),
    pytest.param(
        {
            "type": "object",
            "properties": {"x": {"type": "string", "maxLength": -1}},
            "required": ["x"],
        },
        id="negative-maxLength",
    ),
    pytest.param(
        {
            "type": "object",
            "properties": {"x": {"type": "array", "minItems": -1}},
            "required": ["x"],
        },
        id="negative-minItems",
    ),
    pytest.param(
        {
            "type": "object",
            "properties": {"x": {"type": ["string", "string"]}},
            "required": ["x"],
        },
        id="duplicate-type-array",
    ),
    pytest.param(
        {
            "type": "object",
            "properties": {"x": {"type": ["string", "foo"]}},
            "required": ["x"],
        },
        id="illegal-type-array-value",
    ),
    pytest.param(
        {
            "type": "object",
            "properties": {"x": {"type": "string", "enum": "a"}},
            "required": ["x"],
        },
        id="enum-not-list",
    ),
    pytest.param(
        {"type": "object", "properties": {"x": 5}, "required": ["x"]},
        id="property-not-schema",
    ),
    pytest.param(
        {
            "type": "object",
            "properties": {"x": {"type": "array", "items": [{"type": "integer"}]}},
            "required": ["x"],
        },
        id="items-tuple-form",
    ),
]


@pytest.mark.parametrize("parameters", _META_INVALID_PARAMETERS)
async def test_meta_invalid_schema_rejected_at_assembly(
    parameters: dict[str, Any],
) -> None:
    """元 schema 判定非法的结构：装配期隔离，不注册。"""
    report = _assembly_report(parameters)
    assert report.registered == []
    assert report.skipped_count == 1
    assert report.skipped[0].name == "calendar_query"
    assert "非法" in report.skipped[0].reason


async def test_rust_only_pattern_not_rejected_by_meta_schema() -> None:
    """``\\p{L}+`` 是 Rust 合法正则：元 schema 不做 Python re 预校验。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"date": {"type": "string", "pattern": "\\p{L}+"}},
            "required": ["date"],
        }
    )
    assert report.registered == ["calendar_query"]
    assert report.skipped_count == 0


async def test_undeclared_required_property_rejected_at_assembly() -> None:
    """``required`` 引用未声明属性：装配期隔离。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"date": {"type": "string"}},
            "required": ["date", "ghost"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert report.skipped[0].name == "calendar_query"
    assert "未声明" in report.skipped[0].reason


@pytest.mark.parametrize(
    "property_schema",
    [
        pytest.param({"type": "string", "enum": []}, id="property-enum-empty"),
        pytest.param(
            {"type": "array", "items": {"type": "string", "enum": []}},
            id="items-enum-empty",
        ),
    ],
)
async def test_empty_enum_rejected_at_assembly(
    property_schema: dict[str, Any],
) -> None:
    """空 ``enum`` 列表（含 items 递归）：装配期隔离。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": property_schema},
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert report.skipped[0].name == "calendar_query"
    assert "为空" in report.skipped[0].reason


# ---------------------------------------------------------------------------
# 类型收窄 / enum 成员 / default / 关键字闭合（编译语义层）
# ---------------------------------------------------------------------------

#: JSON Schema 六种基类型名（可空写法 ``[基类型, "null"]`` 的覆盖矩阵）。
_NULLABLE_BASE_TYPES = ["string", "integer", "number", "boolean", "array", "object"]


@pytest.mark.parametrize("base_type", _NULLABLE_BASE_TYPES)
async def test_nullable_type_array_accepts_explicit_none(base_type: str) -> None:
    """``[基类型, "null"]`` 必填字段接受显式 None（六基类型一致）。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {"value": {"type": [base_type, "null"]}},
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"value": None})
    assert result.ok is True


async def test_nullable_type_array_still_enforces_base_type() -> None:
    """可空写法不放松基类型：非 None 取值仍按严格类型校验。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {"value": {"type": ["string", "null"]}},
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, spec, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"value": 5})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert spec.args_model is not None
    with pytest.raises(ValidationError) as exc_info:
        spec.args_model.model_validate({"value": 5})
    assert [error["type"] for error in exc_info.value.errors()] == ["string_type"]


async def test_nullable_enum_none_is_member_gated() -> None:
    """可空必填 enum：None 仅当 enum 含 None 时通过，不含则由 enum 拒绝。"""
    with_none = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {"type": ["string", "null"], "enum": ["asc", "desc", None]}
            },
            "required": ["value"],
        }
    )
    without_none = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {"type": ["string", "null"], "enum": ["asc", "desc"]}
            },
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        with_registry, with_spec, _ = _register(with_none, lambda: client)
        without_registry, without_spec, _ = _register(without_none, lambda: client)
        accepted = await with_registry.execute(with_none.name, {"value": "asc"})
        accepted_none = await with_registry.execute(with_none.name, {"value": None})
        bad_member = await with_registry.execute(with_none.name, {"value": "x"})
        bad_type = await with_registry.execute(with_none.name, {"value": 5})
        rejected_none = await without_registry.execute(without_none.name, {"value": None})

    assert accepted.ok is True
    assert accepted_none.ok is True
    assert bad_member.ok is False
    assert bad_member.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert bad_type.ok is False
    assert bad_type.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert rejected_none.ok is False
    assert rejected_none.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert with_spec.args_model is not None
    assert without_spec.args_model is not None
    with pytest.raises(ValidationError) as type_error:
        with_spec.args_model.model_validate({"value": 5})
    assert [error["type"] for error in type_error.value.errors()] == ["string_type"]
    with pytest.raises(ValidationError) as enum_error:
        without_spec.args_model.model_validate({"value": None})
    assert [error["type"] for error in enum_error.value.errors()] == ["value_error"]


async def test_non_nullable_type_rejects_none_even_if_enum_contains_it() -> None:
    """``type:"string"`` 下 ``None`` 被基类型拒绝，enum 含 None 也不能放行。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {"type": "string", "enum": ["asc", "desc", None]}
            },
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, spec, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"value": None})
    assert result.ok is False
    assert result.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert spec.args_model is not None
    with pytest.raises(ValidationError) as exc_info:
        spec.args_model.model_validate({"value": None})
    assert [error["type"] for error in exc_info.value.errors()] == ["string_type"]


@pytest.mark.parametrize(
    "raw_type",
    [
        pytest.param(["integer", "string"], id="mixed-union"),
        pytest.param(["string", "null", "integer"], id="three-elements"),
        pytest.param(["null"], id="null-only-array"),
        pytest.param("null", id="null-string"),
    ],
)
async def test_invalid_type_forms_rejected_at_assembly(raw_type: Any) -> None:
    """混合联合 / 三元素 / 仅 null / 字符串 ``"null"``：装配期拒绝。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": {"type": raw_type}},
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert "type" in report.skipped[0].reason


async def test_enum_order_independent_with_type_and_pattern() -> None:
    """enum 成员顺序不影响装配与判定：type 与 enum 取交集。"""
    forward = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {"type": "string", "enum": ["a", 1], "pattern": "^a$"}
            },
            "required": ["value"],
        }
    )
    reverse = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {"type": "string", "enum": [1, "a"], "pattern": "^a$"}
            },
            "required": ["value"],
        }
    )
    outcomes: list[tuple[bool, bool]] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        for tool in (forward, reverse):
            registry, _, _ = _register(tool, lambda: client)
            matching = await registry.execute(tool.name, {"value": "a"})
            non_string = await registry.execute(tool.name, {"value": 1})
            outcomes.append((matching.ok, non_string.ok))
    assert outcomes == [(True, False), (True, False)]


@pytest.mark.parametrize(
    ("property_schema", "conflict_key"),
    [
        pytest.param({"type": "integer", "enum": ["a", "b"]}, "type", id="B3"),
        pytest.param(
            {"type": "string", "enum": ["a", "b"], "pattern": "^c$"},
            "pattern",
            id="empty-intersection",
        ),
    ],
)
async def test_enum_type_and_constraint_intersection_enforced(
    property_schema: dict[str, Any], conflict_key: str
) -> None:
    """``type`` 与 ``enum`` 取交集：全部成员不满足即装配期拒绝。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": property_schema},
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert "enum" in report.skipped[0].reason
    assert conflict_key in report.skipped[0].reason


_BAD_DEFAULTS = [
    pytest.param({"type": "integer", "minimum": 5, "default": 0}, id="D1-minimum"),
    pytest.param(
        {"type": "string", "enum": ["a", "b"], "default": "z"}, id="D2-enum"
    ),
    pytest.param({"type": "integer", "default": "abc"}, id="D3-type"),
    pytest.param(
        {"type": "string", "minLength": 3, "default": "ab"}, id="D4-minLength"
    ),
    pytest.param(
        {"type": "string", "pattern": "^a$", "default": "zz"}, id="D5-pattern"
    ),
    pytest.param({"type": "integer", "default": True}, id="D6-bool-int"),
]


@pytest.mark.parametrize("property_schema", _BAD_DEFAULTS)
async def test_bad_default_rejected_at_assembly(
    property_schema: dict[str, Any],
) -> None:
    """不满足自身约束的 ``default``：装配期拒绝并定位到 JSON Schema 键名。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": property_schema},
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert "default" in report.skipped[0].reason


@pytest.mark.parametrize(
    "property_schema",
    [
        pytest.param({"type": "integer", "minimum": 5, "default": 7}, id="numeric"),
        pytest.param(
            {"type": "string", "enum": ["a", "b"], "default": "a"}, id="enum"
        ),
    ],
)
async def test_valid_default_registers(property_schema: dict[str, Any]) -> None:
    """满足自身约束的 ``default``：照常注册。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": property_schema},
        }
    )
    assert report.registered == ["calendar_query"]
    assert report.skipped_count == 0


async def test_items_enum_enforced_per_element() -> None:
    """items 级 enum：逐元素匹配，类型错误是受控校验失败而非裸 TypeError。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {"type": "array", "items": {"type": "string", "enum": ["a", "b"]}}
            },
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, spec, _ = _register(tool, lambda: client)
        accepted = await registry.execute(tool.name, {"value": ["a", "b"]})
        enum_violation = await registry.execute(tool.name, {"value": ["c"]})
        type_violation = await registry.execute(tool.name, {"value": [1]})
    assert accepted.ok is True
    assert enum_violation.ok is False
    assert enum_violation.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert type_violation.ok is False
    assert type_violation.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert spec.args_model is not None
    with pytest.raises(ValidationError) as exc_info:
        spec.args_model.model_validate({"value": [1]})
    assert [error["type"] for error in exc_info.value.errors()] == ["string_type"]


async def test_optional_enum_without_default_registers() -> None:
    """非必填 enum 无默认值：物化 None 不触发成员匹配（None 旁路）。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {"value": {"type": "string", "enum": ["a", "b"]}},
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        omitted = await registry.execute(tool.name, {})
        accepted = await registry.execute(tool.name, {"value": "a"})
        rejected = await registry.execute(tool.name, {"value": "c"})
    assert omitted.ok is True
    assert accepted.ok is True
    assert rejected.ok is False
    assert rejected.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED


async def test_items_enum_without_satisfying_member_rejected() -> None:
    """items 级 enum 与元素约束无交集：装配期拒绝（不注册死 schema）。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {
                "value": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["a"], "pattern": "^b$"},
                }
            },
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert "pattern" in report.skipped[0].reason


@pytest.mark.parametrize(
    "property_schema",
    [
        pytest.param({"pattern": "^a$"}, id="pattern"),
        pytest.param({"enum": ["a", "b"]}, id="enum"),
        pytest.param({"minimum": 5}, id="minimum"),
        pytest.param({"items": {"type": "string"}}, id="items"),
        pytest.param({"properties": {}}, id="properties"),
    ],
)
async def test_constraint_without_type_rejected(
    property_schema: dict[str, Any],
) -> None:
    """缺省 ``type`` 却声明约束：装配期拒绝（不再静默丢弃）。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": property_schema},
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert "type" in report.skipped[0].reason


@pytest.mark.parametrize(
    "property_schema",
    [
        pytest.param({"description": "任意值"}, id="description"),
        pytest.param({"format": "date-time"}, id="format"),
    ],
)
async def test_annotation_only_property_without_type_registers(
    property_schema: dict[str, Any],
) -> None:
    """缺省 ``type`` 且仅含标注键：放行（注解为 Any）。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": property_schema},
            "required": ["value"],
        }
    )
    assert report.registered == ["calendar_query"]
    assert report.skipped_count == 0


@pytest.mark.parametrize(
    "assertion",
    [
        pytest.param({"oneOf": [{"type": "string"}]}, id="oneOf"),
        pytest.param({"$ref": "#/definitions/x"}, id="ref"),
        pytest.param({"nullable": True}, id="nullable"),
    ],
)
async def test_unsupported_assertion_rejected(assertion: dict[str, Any]) -> None:
    """未实现的断言关键字：装配期拒绝（不再静默透传给模型）。"""
    property_schema = {"type": "string", **assertion}
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": property_schema},
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert next(iter(assertion)) in report.skipped[0].reason


async def test_format_is_ignored_not_rejected() -> None:
    """``format`` 是注解而非断言：放行且不参与校验。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": {"type": "string", "format": "date-time"}},
            "required": ["value"],
        }
    )
    assert report.registered == ["calendar_query"]
    assert report.skipped_count == 0


async def test_const_normalized_to_single_member_enum() -> None:
    """``const`` 归一为单成员 enum：仅该值通过。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {"value": {"type": "string", "const": "a"}},
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        accepted = await registry.execute(tool.name, {"value": "a"})
        rejected = await registry.execute(tool.name, {"value": "b"})
    assert accepted.ok is True
    assert rejected.ok is False
    assert rejected.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED


# ---------------------------------------------------------------------------
# schema 边界（数组长度不误判成员 / 白名单 / 布尔 schema / const 交集 /
# 嵌套数组 enum / 整数键浮点写法）
# ---------------------------------------------------------------------------


async def test_items_enum_with_min_items_registers_and_accepts_member() -> None:
    """items 级 enum 叠加数组级 minItems：成员合法即注册，重复成员可执行。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {
                    "type": "array",
                    "minItems": 2,
                    "items": {"type": "string", "enum": ["a"]},
                }
            },
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        result = await registry.execute(tool.name, {"value": ["a", "a"]})
    assert result.ok is True


async def test_items_enum_with_max_items_zero_registers() -> None:
    """``maxItems: 0`` 下只有空数组合法：数组级 ``too_long`` 不计为成员失败。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {
                    "type": "array",
                    "maxItems": 0,
                    "items": {"type": "string", "enum": ["a"]},
                }
            },
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        empty = await registry.execute(tool.name, {"value": []})
        one = await registry.execute(tool.name, {"value": ["a"]})

    assert empty.ok is True
    assert one.ok is False
    assert one.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED


async def test_items_enum_with_min_items_rejects_true_contradiction() -> None:
    """minItems 叠加元素级真矛盾（enum 与 pattern 无交集）：仍装配期拒绝。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {
                "value": {
                    "type": "array",
                    "minItems": 2,
                    "items": {"type": "string", "enum": ["a"], "pattern": "^b$"},
                }
            },
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1


@pytest.mark.parametrize(
    ("keyword", "value"),
    [
        pytest.param("prefixItems", [{"type": "string"}], id="prefixItems"),
        pytest.param("minContains", 1, id="minContains"),
        pytest.param("unevaluatedItems", False, id="unevaluatedItems"),
    ],
)
async def test_whitelist_rejects_unimplemented_keyword(
    keyword: str, value: Any
) -> None:
    """白名单外的断言关键字：装配期拒绝（不静默透传）。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": {"type": "array", keyword: value}},
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1
    assert keyword in report.skipped[0].reason


@pytest.mark.parametrize(
    "parameters",
    [
        pytest.param(
            {
                "type": "object",
                "properties": {"value": {"type": "array", "items": False}},
                "required": ["value"],
            },
            id="items-false",
        ),
        pytest.param(
            {
                "type": "object",
                "properties": {"value": False},
                "required": ["value"],
            },
            id="property-false",
        ),
    ],
)
async def test_boolean_schema_rejected_at_assembly(
    parameters: dict[str, Any],
) -> None:
    """布尔 schema（``items`` / ``properties`` 值）：装配期拒绝。"""
    report = _assembly_report(parameters)
    assert report.registered == []
    assert report.skipped_count == 1


@pytest.mark.parametrize(
    "property_schema",
    [
        pytest.param(
            {
                "type": "object",
                "properties": {"inner": {"type": "string"}},
                "required": ["inner"],
                "additionalProperties": False,
            },
            id="nested-object",
        ),
        pytest.param({"type": "string", "format": "date-time"}, id="format"),
        pytest.param({"type": "string", "readOnly": True}, id="readOnly"),
    ],
)
async def test_ignored_keys_and_nested_object_register(
    property_schema: dict[str, Any],
) -> None:
    """嵌套 object 内部属性面与注解键：放行注册。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {"value": property_schema},
            "required": ["value"],
        }
    )
    assert report.registered == ["calendar_query"]
    assert report.skipped_count == 0


async def test_const_enum_disjoint_rejected_at_assembly() -> None:
    """``const`` 与 ``enum`` 无交集：装配期拒绝（两约束矛盾）。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {
                "value": {"type": "string", "const": "a", "enum": ["b", "c"]}
            },
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1


async def test_const_enum_intersection_is_type_strict() -> None:
    """``const`` 与 ``enum`` 的交集按类型严格判定：``1`` 与 ``True`` 不相交。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {
                "value": {"type": "integer", "const": 1, "enum": [True]}
            },
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1


async def test_const_enum_intersection_narrows_to_const() -> None:
    """``const`` 与 ``enum`` 有交集：收窄为单成员，只接受 ``const`` 值。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {"type": "string", "const": "a", "enum": ["a", "b"]}
            },
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        accepted = await registry.execute(tool.name, {"value": "a"})
        rejected = await registry.execute(tool.name, {"value": "b"})
    assert accepted.ok is True
    assert rejected.ok is False
    assert rejected.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED


async def test_nested_array_enum_rejected_at_assembly() -> None:
    """深度 ≥ 2 的数组元素 enum：装配期拒绝（不静默丢弃元素约束）。"""
    report = _assembly_report(
        {
            "type": "object",
            "properties": {
                "value": {
                    "type": "array",
                    "items": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["a"]},
                    },
                }
            },
            "required": ["value"],
        }
    )
    assert report.registered == []
    assert report.skipped_count == 1


async def test_float_min_length_normalized_to_int() -> None:
    """``minLength`` 的整值浮点写法：按整数归一执行。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {"value": {"type": "string", "minLength": 2.0}},
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        too_short = await registry.execute(tool.name, {"value": "a"})
        accepted = await registry.execute(tool.name, {"value": "ab"})
    assert too_short.ok is False
    assert too_short.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert accepted.ok is True


async def test_float_max_items_normalized_to_int() -> None:
    """``maxItems`` 的整值浮点写法：按整数归一执行。"""
    tool = _extension(
        parameters={
            "type": "object",
            "properties": {
                "value": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 1.0,
                }
            },
            "required": ["value"],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True}))
    ) as client:
        registry, _, _ = _register(tool, lambda: client)
        too_long = await registry.execute(tool.name, {"value": ["a", "b"]})
        accepted = await registry.execute(tool.name, {"value": ["a"]})
    assert too_long.ok is False
    assert too_long.error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED
    assert accepted.ok is True
