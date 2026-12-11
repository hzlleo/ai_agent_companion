"""模型目录探测——``GET {base_url}/models`` 读取 ``max_model_len``（只读一面）。

定位：配置向导能力字段回填的**预填来源**——对缺口条目声明的端点发一次
模型列表请求（``base_url`` 已含 ``/v1``，本模块只追加 ``/models`` 路径），
取 ``id`` 与条目 ``model`` 精确相等的模型卡上的 ``max_model_len`` 整数。
这是尽力而为的一面：**地址、请求头或端点造成的**任何失败（URL 形态
非法、主机名无法编码、端口越界、请求头无法编码、不可达、错误状态、
响应体畸形、模型不在列表、字段缺失或形态不可用）都只表现为**一种结果
（outcome）**：请求点的 ``httpx.HTTPError``、``httpx.InvalidURL``、
``ValueError`` 与 ``ExceptionGroup`` 一律结果化，不因这些原因抛出，也
不中断向导；预填只是便利，问询照常进行。会原样离开探测函数的只有探测
通道自身的意外异常——注入的 client 已关闭，或传输实现自己抛出的、不属于
这四类的异常——由同步桥逐条目降级为 ``PROBE_FAILED``。响应体经
:mod:`packages.harness.llm.model_catalog_models`
的 wire 模型类型化解析（Model Classes 优先于裸 dict——传输客户端同例）。

边界（与传输客户端分工）：:class:`packages.harness.llm.client.LlmHttpClient`
是 chat / embeddings 的传输面（重试 / 熔断 / 流式）；读一次模型列表是
另一个职责——无重试、五秒超时、结果即返回，独立成模块。密钥安全：
``CatalogTarget.api_key`` 关闭 repr、``CatalogProbe.detail`` 只携带状态码
与异常类名——密钥明文不进任何结果、日志或异常消息。

共享连接：请求一律走注入的 ``httpx.AsyncClient``（无私建连接）；同步桥
:func:`fetch_context_lengths` 经既定构建器 :func:`build_shared_http_client`
构建**一个**共享 client、跑完全部条目后在 ``finally`` 里关闭，不在向导
里启动任何池管理器。
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final

import httpx

from packages.harness.config.models import PoolsConfig
from packages.harness.llm.model_catalog_models import WireModelList
from packages.harness.pools.http_pool import build_shared_http_client

__all__ = [
    "CatalogOutcome",
    "CatalogProbe",
    "CatalogTarget",
    "fetch_context_lengths",
    "probe_context_length",
]

#: 模型列表路由（条目 ``base_url`` 已含 ``/v1``——本模块只追加这一段路径）。
_CATALOG_PATH: Final[str] = "/models"

#: 单条目探测超时（秒）：``httpx.Timeout(5.0)`` 对 connect / read / write /
#: pool **各步分别限时**——不是整个请求的总上限（响应体缓慢到达时读超时
#: 会被逐步重置）。交互向导中运维在等待；尽力而为，不重试。
_CATALOG_REQUEST_TIMEOUT_SECONDS: Final[float] = 5.0


class CatalogOutcome(StrEnum):
    """单条目探测结果——地址、请求头与端点造成的每一种失败都是其中一种。

    ``probe_failed`` 留给探测通道自身的意外异常（由同步桥降级）。
    """

    REPORTED = "reported"
    MODEL_NOT_LISTED = "model_not_listed"
    NOT_REPORTED = "not_reported"
    HTTP_ERROR = "http_error"
    UNREACHABLE = "unreachable"
    MALFORMED = "malformed"
    NO_ENDPOINT = "no_endpoint"
    PROBE_FAILED = "probe_failed"


@dataclass(frozen=True)
class CatalogTarget:
    """单条目探测目标（端点根路径 + 模型名 + 已解析密钥）。

    Attributes:
        base_url: 端点根路径（含 ``/v1``；空 = 条目未声明端点）。
        model: 模型名（与模型卡 ``id`` 精确匹配）。
        api_key: 已解析的 API Key 明文（repr 关闭——密钥不进任何展示面）。
    """

    base_url: str
    model: str
    api_key: str = field(default="", repr=False)


@dataclass(frozen=True)
class CatalogProbe:
    """单条目探测结果（``context_length`` 仅在 REPORTED 时非 None）。

    Attributes:
        context_length: 端点报告的上下文长度（None = 未取得）。
        outcome: 结果类别。
        detail: 失败细节（状态码 / 异常类名——密钥与响应体不进此字段）。
    """

    context_length: int | None
    outcome: CatalogOutcome
    detail: str = ""


def _failure_class(exc: BaseException) -> str:
    """失败的类名（单成员异常组取成员的类名——传输栈把单个系统错误包进任务组）。"""
    if isinstance(exc, ExceptionGroup) and len(exc.exceptions) == 1:
        return type(exc.exceptions[0]).__name__
    return type(exc).__name__


async def probe_context_length(
    target: CatalogTarget, http_client: httpx.AsyncClient
) -> CatalogProbe:
    """对单个条目端点发一次模型列表请求并读 ``max_model_len``。

    Args:
        target: 探测目标（端点 / 模型名 / 密钥）。
        http_client: 注入的共享 ``httpx.AsyncClient``。

    Returns:
        探测结果——地址、请求头或端点造成的任何失败（URL 形态非法、
        主机名无法编码、端口越界、请求头无法编码、不可达、错误状态、
        响应体畸形、模型不在列表、字段缺失或形态不可用）都是一种结果，
        不是异常。

    Raises:
        Exception: 探测通道自身的意外异常原样上抛（注入的 client 已
            关闭、传输实现自己抛出的 ``httpx.HTTPError`` /
            ``httpx.InvalidURL`` / ``ValueError`` / ``ExceptionGroup``
            之外的异常）——同步桥逐条目降级为 ``PROBE_FAILED``，调用方
            向导不被打断。
    """
    if not target.base_url or not target.model:
        return CatalogProbe(None, CatalogOutcome.NO_ENDPOINT)
    url = f"{target.base_url.rstrip('/')}{_CATALOG_PATH}"
    headers: dict[str, str] = {}
    if target.api_key:
        headers["Authorization"] = f"Bearer {target.api_key}"
    try:
        response = await http_client.get(
            url,
            headers=headers,
            timeout=httpx.Timeout(_CATALOG_REQUEST_TIMEOUT_SECONDS),
        )
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, ExceptionGroup) as exc:
        # 地址与请求头造成的失败同样是结果：InvalidURL 不是 HTTPError 子类
        # （条目模型对 base_url 只做非空校验）；主机名的 IDNA 编码失败与
        # 无法编码进请求头的密钥都是 ValueError；传输栈在任务组里抛出的
        # 系统错误（如端口越界的 OverflowError）被包成 ExceptionGroup 抵达
        # 这里。detail 只取类名——异常原文可能回显密钥的字符。
        return CatalogProbe(None, CatalogOutcome.UNREACHABLE, _failure_class(exc))
    if response.status_code != 200:
        return CatalogProbe(None, CatalogOutcome.HTTP_ERROR, f"HTTP {response.status_code}")
    try:
        wire_list = WireModelList.model_validate_json(response.content)
    except ValueError:
        # ValidationError（ValueError 子类）与 JSON 解码错误同面：响应体
        # 非 JSON、缺 data、data 非 list、卡片非 mapping、卡片 id 非字符串
        # ——一律按畸形结果化（OpenAI schema 要求 id 为字符串）。
        return CatalogProbe(None, CatalogOutcome.MALFORMED)
    for card in wire_list.data:
        if card.id == target.model:
            if card.max_model_len is None or card.max_model_len < 1:
                return CatalogProbe(None, CatalogOutcome.NOT_REPORTED)
            return CatalogProbe(card.max_model_len, CatalogOutcome.REPORTED)
    return CatalogProbe(None, CatalogOutcome.MODEL_NOT_LISTED)


async def _probe_all(
    targets: Sequence[CatalogTarget], http_client: httpx.AsyncClient
) -> list[CatalogProbe]:
    """在同一 client 上逐个探测（探测通道自身的意外异常降级为 PROBE_FAILED）。"""
    probes: list[CatalogProbe] = []
    for target in targets:
        try:
            probes.append(await probe_context_length(target, http_client))
        except Exception as exc:
            probes.append(CatalogProbe(None, CatalogOutcome.PROBE_FAILED, type(exc).__name__))
    return probes


def _run_on_own_thread(
    awaitable: Coroutine[Any, Any, list[CatalogProbe]],
) -> list[CatalogProbe]:
    """在独立线程上跑完协程（调用线程已有事件循环在运行时的桥接路径）。"""
    result: list[CatalogProbe] = []
    error: BaseException | None = None

    def _runner() -> None:
        nonlocal error
        try:
            result.extend(asyncio.run(awaitable))
        except BaseException as exc:
            error = exc

    thread = threading.Thread(target=_runner)
    thread.start()
    thread.join()
    if error is not None:
        raise error
    return result


def fetch_context_lengths(
    targets: Sequence[CatalogTarget],
    *,
    client_factory: Callable[[], httpx.AsyncClient] | None = None,
) -> list[CatalogProbe]:
    """同步桥：构建一个共享 client、探测全部目标、关闭后返回结果。

    Args:
        targets: 探测目标序列（顺序即结果顺序）。
        client_factory: client 构建注入点（测试经 MockTransport 注入；
            缺省用既定的共享 client 构建器与默认池配置）。

    Returns:
        与 ``targets`` 等长的结果列表（调用线程已有事件循环在运行时
        （``async def`` 测试 / 内嵌宿主），协程改在独立线程上跑完）。

    Raises:
        Exception: client 构建失败原样上抛；关闭失败同样上抛（发生在结果
            已取得之后）。两者由调用方按整轮降级处理。
    """
    factory = (
        client_factory
        if client_factory is not None
        else (lambda: build_shared_http_client(PoolsConfig()))
    )

    async def _run() -> list[CatalogProbe]:
        client = factory()
        try:
            return await _probe_all(targets, client)
        finally:
            await client.aclose()

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_run())
    return _run_on_own_thread(_run())
