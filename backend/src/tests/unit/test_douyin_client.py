"""douyin 通道客户端测试——浏览器底座调用面 / 页面脚本参数 / 失败归一。

覆盖矩阵：

    - 会话页打开：配置了 URL 经 navigate；未配置零调用；导航失败归一
      CHANNEL_API_ERROR；
    - 采集：脚本携带会话标识与上限 + evaluate 参数（上限 / 超时）；成功解析
      快照；工具失败 / 返回值非对象 / 快照结构非法均归一 CHANNEL_API_ERROR；
    - 发送：脚本携带文本；成功零返回；脚本报告 ok=false / 工具失败归一
      CHANNEL_API_ERROR。
"""

from __future__ import annotations

from typing import Any

import pytest

from packages.harness.channels.douyin.douyin_client import DouyinWebClient
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.tools.tool_models import ToolResultModel
from tests.douyin_fakes import FakeDouyinBrowserInvoker, make_message_payload, make_snapshot_payload

#: 求值旋钮的显式缺省（与设置类默认值同形——非断言面用例统一显式传值）。
_HELPER_EVALUATE_MAX_CHARS = 262144
_HELPER_EVALUATE_TIMEOUT_MS = 15000


def _client(
    invoker: FakeDouyinBrowserInvoker,
    *,
    chat_url: str = "",
    evaluate_max_chars: int = _HELPER_EVALUATE_MAX_CHARS,
    evaluate_timeout_ms: int = _HELPER_EVALUATE_TIMEOUT_MS,
) -> DouyinWebClient:
    """构造被测客户端（显式求值旋钮——不依赖实现内默认值）。"""
    return DouyinWebClient(
        invoker=invoker,
        chat_url=chat_url,
        evaluate_max_chars=evaluate_max_chars,
        evaluate_timeout_ms=evaluate_timeout_ms,
    )


async def test_open_chat_navigates_when_configured() -> None:
    """会话页打开：配置 URL → navigate 调用（无配置零调用）。"""
    invoker = FakeDouyinBrowserInvoker()
    client = _client(invoker, chat_url="https://www.douyin.com/im")
    await client.open_chat()
    assert invoker.invocations == [("navigate", {"url": "https://www.douyin.com/im"})]

    quiet_invoker = FakeDouyinBrowserInvoker()
    quiet_client = _client(quiet_invoker)
    await quiet_client.open_chat()
    assert quiet_invoker.invocations == []


async def test_open_chat_failure_maps_to_channel_api_error() -> None:
    """导航失败（允许清单拒绝 / 私网拒绝 / sidecar 不可达）→ CHANNEL_API_ERROR。"""
    invoker = FakeDouyinBrowserInvoker()
    invoker.navigate_ok = False
    client = _client(invoker, chat_url="https://www.douyin.com/im")
    with pytest.raises(BusinessException) as error:
        await client.open_chat()
    assert error.value.code is ErrorCode.CHANNEL_API_ERROR
    assert invoker.navigate_error in error.value.message


async def test_fetch_snapshot_passes_script_and_limits() -> None:
    """采集：脚本携带会话标识 / 上限；evaluate 参数来自构造传入的旋钮。"""
    invoker = FakeDouyinBrowserInvoker()
    invoker.evaluate_queue.append(
        make_snapshot_payload(messages=[make_message_payload(message_id="m-1")])
    )
    client = _client(invoker, evaluate_max_chars=123456, evaluate_timeout_ms=7777)
    snapshot = await client.fetch_snapshot(conversation_id="c-9", limit=8)
    assert snapshot.conversation_id == "c-1"
    assert [message.message_id for message in snapshot.messages] == ["m-1"]
    assert len(invoker.evaluate_calls) == 1
    call = invoker.evaluate_calls[0]
    assert call["max_chars"] == 123456
    assert call["timeout_ms"] == 7777
    assert '"conversation_id": "c-9"' in call["script"]
    assert '"limit": 8' in call["script"]


async def test_the_douyin_client_passes_the_configured_evaluate_limits() -> None:
    """采集与发送的 evaluate 参数携带构造传入的规模帽与超时（配置面旋钮）。"""
    fetch_invoker = FakeDouyinBrowserInvoker()
    fetch_invoker.evaluate_queue.append(
        make_snapshot_payload(messages=[make_message_payload(message_id="m-cap")])
    )
    fetch_client = DouyinWebClient(
        invoker=fetch_invoker, evaluate_max_chars=123456, evaluate_timeout_ms=7777
    )
    await fetch_client.fetch_snapshot(conversation_id="c-cap", limit=3)
    assert fetch_invoker.evaluate_calls[0]["max_chars"] == 123456
    assert fetch_invoker.evaluate_calls[0]["timeout_ms"] == 7777

    send_invoker = FakeDouyinBrowserInvoker()
    send_invoker.evaluate_queue.append({"ok": True, "text": "你好"})
    send_client = DouyinWebClient(
        invoker=send_invoker, evaluate_max_chars=123456, evaluate_timeout_ms=7777
    )
    await send_client.send_text(text="你好")
    assert send_invoker.evaluate_calls[0]["max_chars"] == 123456
    assert send_invoker.evaluate_calls[0]["timeout_ms"] == 7777


async def test_fetch_snapshot_tool_failure_maps_to_channel_api_error() -> None:
    """采集工具失败（sidecar 不可达 / 求值超时）→ CHANNEL_API_ERROR。"""
    invoker = FakeDouyinBrowserInvoker()
    invoker.evaluate_ok = False
    client = _client(invoker)
    with pytest.raises(BusinessException) as error:
        await client.fetch_snapshot(conversation_id="", limit=5)
    assert error.value.code is ErrorCode.CHANNEL_API_ERROR
    assert invoker.evaluate_error in error.value.message


async def test_fetch_snapshot_rejects_non_object_result() -> None:
    """采集返回值不是 JSON 对象（脚本被改坏）→ CHANNEL_API_ERROR。"""
    invoker = FakeDouyinBrowserInvoker()
    invoker.evaluate_queue.append({"messages": []})
    client = _client(invoker)
    await client.fetch_snapshot(conversation_id="", limit=5)

    class _ScalarInvoker(FakeDouyinBrowserInvoker):
        """返回标量脚本结果的 fake（结构破坏面）。"""

        async def invoke(self, tool: str, arguments: dict[str, Any]) -> ToolResultModel:
            """返回 ``result`` 为字符串的工具结果（非对象载荷）。"""
            return ToolResultModel(tool=tool, ok=True, result={"result": "text"})

    scalar_client = _client(_ScalarInvoker())
    with pytest.raises(BusinessException) as error:
        await scalar_client.fetch_snapshot(conversation_id="", limit=5)
    assert error.value.code is ErrorCode.CHANNEL_API_ERROR
    assert "期望 JSON 对象" in error.value.message


async def test_fetch_snapshot_rejects_broken_wire_shape() -> None:
    """快照结构非法（messages 非数组）→ CHANNEL_API_ERROR（可重试面）。"""
    invoker = FakeDouyinBrowserInvoker()
    invoker.evaluate_queue.append({"conversation_id": "c-1", "messages": "oops"})
    client = _client(invoker)
    with pytest.raises(BusinessException) as error:
        await client.fetch_snapshot(conversation_id="", limit=5)
    assert error.value.code is ErrorCode.CHANNEL_API_ERROR
    assert "结构非法" in error.value.message


async def test_send_text_success_and_failure() -> None:
    """发送：成功零返回；脚本报告失败 → CHANNEL_API_ERROR（携带原因）。"""
    invoker = FakeDouyinBrowserInvoker()
    invoker.evaluate_queue.append({"ok": True, "text": "你好"})
    client = _client(invoker)
    await client.send_text(text="你好")
    assert '"text": "\\u4f60\\u597d"' in invoker.evaluate_calls[0]["script"]

    failing_invoker = FakeDouyinBrowserInvoker()
    failing_invoker.evaluate_queue.append({"ok": False, "error": "未找到输入框"})
    failing_client = _client(failing_invoker)
    with pytest.raises(BusinessException) as error:
        await failing_client.send_text(text="你好")
    assert error.value.code is ErrorCode.CHANNEL_API_ERROR
    assert "未找到输入框" in error.value.message
