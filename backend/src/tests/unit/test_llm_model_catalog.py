"""harness/llm model_catalog 测试——模型目录探测（MockTransport 零真实出站）。

全部用例经 ``httpx.MockTransport`` 注入传输或注入探测通道，无真实出站；
vLLM 形态响应体由单一 helper 构建。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest

from packages.harness.config.llm_wire import resolve_entry_api_key
from packages.harness.llm.model_catalog import (
    CatalogOutcome,
    CatalogProbe,
    CatalogTarget,
    fetch_context_lengths,
    probe_context_length,
)

#: MockTransport handler 形态（请求 → 响应；可抛异常）。
_Handler = Callable[[httpx.Request], httpx.Response]


def _vllm_body(cards: list[dict[str, Any]]) -> dict[str, Any]:
    """构建 vLLM 形态的模型列表响应体（object=list + data=模型卡列表）。"""
    return {"object": "list", "data": cards}


def _vllm_card(**fields: Any) -> dict[str, Any]:
    """构建 vLLM 形态的模型卡（附带本项目不读的 object / created / owned_by）。"""
    card: dict[str, Any] = {
        "object": "model",
        "created": 1_767_225_600,
        "owned_by": "test-owner",
    }
    card.update(fields)
    return card


def _mock_client(handler: _Handler) -> httpx.AsyncClient:
    """MockTransport 注入的共享 client（调用方负责关闭）。"""
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def _probe_with(handler: _Handler, target: CatalogTarget) -> CatalogProbe:
    """在一次性 MockTransport client 上探测单个目标（用后即关）。"""
    client = _mock_client(handler)
    try:
        return await probe_context_length(target, client)
    finally:
        await client.aclose()


async def test_reports_max_model_len_for_the_configured_model() -> None:
    """端点报告配置模型的 max_model_len：结果为 REPORTED 且携带该整数。"""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200, json=_vllm_body([_vllm_card(id="glm-5", max_model_len=32768)])
        )

    probe = await _probe_with(
        handler, CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="glm-5")
    )
    assert probe == CatalogProbe(32768, CatalogOutcome.REPORTED, "")
    assert len(requests) == 1


async def test_matches_the_model_id_exactly() -> None:
    """模型卡 id 精确匹配（a 与 a-b 同在）：只取与目标模型名全等的那张卡。"""
    probe = await _probe_with(
        lambda _request: httpx.Response(
            200,
            json=_vllm_body(
                [
                    _vllm_card(id="a", max_model_len=4096),
                    _vllm_card(id="a-b", max_model_len=8192),
                ]
            ),
        ),
        CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="a-b"),
    )
    assert probe.context_length == 8192
    assert probe.outcome is CatalogOutcome.REPORTED


async def test_sends_the_bearer_token_when_a_key_is_resolved() -> None:
    """条目解析出密钥：请求携带 Authorization: Bearer <密钥>（既定的密钥比对面）。"""
    captured: list[httpx.Request] = []
    api_key = "sk-catalog-test-key"

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=_vllm_body([_vllm_card(id="m", max_model_len=8)]))

    probe = await _probe_with(
        handler,
        CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m", api_key=api_key),
    )
    assert probe.outcome is CatalogOutcome.REPORTED
    assert captured[0].headers["Authorization"] == f"Bearer {api_key}"


async def test_sends_no_authorization_header_without_a_key() -> None:
    """免鉴权条目（空密钥）：请求不携带 Authorization 头。"""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=_vllm_body([_vllm_card(id="m", max_model_len=8)]))

    probe = await _probe_with(
        handler, CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m")
    )
    assert probe.outcome is CatalogOutcome.REPORTED
    assert "Authorization" not in captured[0].headers


@pytest.mark.parametrize(
    "base_url",
    [
        pytest.param("http://127.0.0.1:8000/v1/", id="trailing-slash"),
        pytest.param("http://127.0.0.1:8000/v1", id="no-trailing-slash"),
    ],
)
async def test_requests_the_models_route_under_the_base_url(base_url: str) -> None:
    """base_url 去尾斜杠后拼接 /models：路径为 /v1/models、方法为 GET。"""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=_vllm_body([_vllm_card(id="m", max_model_len=8)]))

    probe = await _probe_with(handler, CatalogTarget(base_url=base_url, model="m"))
    assert probe.outcome is CatalogOutcome.REPORTED
    assert captured[0].method == "GET"
    assert captured[0].url.path == "/v1/models"


@pytest.mark.parametrize(
    "card",
    [
        pytest.param(_vllm_card(id="m"), id="absent"),
        pytest.param(_vllm_card(id="m", max_model_len=None), id="null"),
        pytest.param(_vllm_card(id="m", max_model_len="32768"), id="string"),
        pytest.param(_vllm_card(id="m", max_model_len=32768.0), id="float"),
        pytest.param(_vllm_card(id="m", max_model_len=0), id="zero"),
        pytest.param(_vllm_card(id="m", max_model_len=-1), id="negative"),
        pytest.param(_vllm_card(id="m", max_model_len=True), id="bool"),
    ],
)
async def test_treats_a_missing_or_unusable_field_as_not_reported(
    card: dict[str, Any],
) -> None:
    """max_model_len 缺失 / null / 字符串 / 浮点 / 0 / 负数 / 布尔：一律 NOT_REPORTED。"""
    probe = await _probe_with(
        lambda _request: httpx.Response(200, json=_vllm_body([card])),
        CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m"),
    )
    assert probe == CatalogProbe(None, CatalogOutcome.NOT_REPORTED, "")


@pytest.mark.parametrize(
    "card",
    [
        pytest.param(_vllm_card(id="other", max_model_len=8192), id="other-id"),
        pytest.param(_vllm_card(max_model_len=4096), id="card-without-id"),
    ],
)
async def test_treats_a_model_absent_from_the_list_as_not_listed(
    card: dict[str, Any],
) -> None:
    """列表中没有目标模型名的卡片（含缺 id 的卡）：MODEL_NOT_LISTED、无数值。"""
    probe = await _probe_with(
        lambda _request: httpx.Response(200, json=_vllm_body([card])),
        CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m"),
    )
    assert probe == CatalogProbe(None, CatalogOutcome.MODEL_NOT_LISTED, "")


@pytest.mark.parametrize(
    "status",
    [
        pytest.param(401, id="unauthorized"),
        pytest.param(404, id="not-found"),
        pytest.param(429, id="rate-limited"),
        pytest.param(500, id="server-error"),
    ],
)
async def test_an_error_status_is_not_a_prefill(status: int) -> None:
    """错误状态码：HTTP_ERROR、detail 携带状态码、无数值。"""
    probe = await _probe_with(
        lambda _request: httpx.Response(status, json=_vllm_body([])),
        CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m"),
    )
    assert probe.context_length is None
    assert probe.outcome is CatalogOutcome.HTTP_ERROR
    assert probe.detail == f"HTTP {status}"


@pytest.mark.parametrize(
    ("error", "class_name"),
    [
        pytest.param(httpx.ConnectError("refused"), "ConnectError", id="connect-error"),
        pytest.param(httpx.ReadTimeout("slow"), "ReadTimeout", id="read-timeout"),
    ],
)
async def test_an_unreachable_endpoint_is_not_a_prefill(
    error: httpx.HTTPError, class_name: str
) -> None:
    """端点不可达 / 读超时：UNREACHABLE、detail 为异常类名、无数值。"""

    def handler(_request: httpx.Request) -> httpx.Response:
        raise error

    probe = await _probe_with(
        handler, CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m")
    )
    assert probe.context_length is None
    assert probe.outcome is CatalogOutcome.UNREACHABLE
    assert probe.detail == class_name


@pytest.mark.parametrize(
    ("body", "instance"),
    [
        pytest.param(None, "not-json", id="not-json"),
        pytest.param({"object": "list", "data": {"id": "m"}}, "data-mapping", id="data-mapping"),
        pytest.param({"object": "list", "data": ["card"]}, "card-string", id="card-string"),
        pytest.param(
            _vllm_body([_vllm_card(id=7, max_model_len=4096)]),
            "card-id-not-a-string",
            id="card-id-not-a-string",
        ),
    ],
)
async def test_a_malformed_body_is_not_a_prefill(body: Any, instance: str) -> None:
    """响应体非 JSON / data 非 list / 卡片非 mapping / 卡片 id 非字符串：一律 MALFORMED。"""
    if instance == "not-json":

        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="<html>no</html>")

    else:

        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=body)

    probe = await _probe_with(
        handler, CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m")
    )
    assert probe.context_length is None
    assert probe.outcome is CatalogOutcome.MALFORMED


async def test_the_request_carries_the_short_timeout() -> None:
    """探测请求携带五秒超时（client 缺省给 30 秒——请求级超时必须盖过它）。"""
    timeouts: list[object] = []

    def handler(request: httpx.Request) -> httpx.Response:
        timeouts.append(request.extensions["timeout"])
        return httpx.Response(200, json=_vllm_body([_vllm_card(id="m", max_model_len=8)]))

    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), timeout=httpx.Timeout(30.0)
    )
    try:
        probe = await probe_context_length(
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m"), client
        )
    finally:
        await client.aclose()
    assert probe.outcome is CatalogOutcome.REPORTED
    assert len(timeouts) == 1
    timeout_values = timeouts[0]
    assert isinstance(timeout_values, dict)
    assert timeout_values
    assert all(value == 5.0 for value in timeout_values.values())


async def test_an_entry_without_an_endpoint_makes_no_request() -> None:
    """缺 base_url 或缺 model：NO_ENDPOINT 且零请求。"""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=_vllm_body([]))

    client = _mock_client(handler)
    try:
        probe_no_url = await probe_context_length(
            CatalogTarget(base_url="", model="m"), client
        )
        probe_no_model = await probe_context_length(
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model=""), client
        )
    finally:
        await client.aclose()
    assert probe_no_url == CatalogProbe(None, CatalogOutcome.NO_ENDPOINT, "")
    assert probe_no_model == CatalogProbe(None, CatalogOutcome.NO_ENDPOINT, "")
    assert calls == []


async def test_one_client_serves_every_target_and_is_closed() -> None:
    """同步桥在单个 client 上探测全部目标（三请求）并在返回前关闭它。"""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_vllm_body([_vllm_card(id="m", max_model_len=4096)]))

    shared = _mock_client(handler)
    probes = fetch_context_lengths(
        [
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m"),
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m"),
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m"),
        ],
        client_factory=lambda: shared,
    )
    assert [probe.outcome for probe in probes] == [CatalogOutcome.REPORTED] * 3
    assert len(requests) == 3
    assert shared.is_closed


async def test_the_bridge_runs_inside_a_running_loop() -> None:
    """运行中事件循环内调用同步桥（async def 用例）：三个结果照常返回。"""
    client = _mock_client(
        lambda _request: httpx.Response(
            200, json=_vllm_body([_vllm_card(id="m", max_model_len=4096)])
        )
    )
    probes = fetch_context_lengths(
        [
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m"),
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m"),
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m"),
        ],
        client_factory=lambda: client,
    )
    assert [probe.context_length for probe in probes] == [4096, 4096, 4096]
    assert client.is_closed


async def test_a_raising_probe_does_not_stop_the_others() -> None:
    """首目标探测意外异常：该目标 PROBE_FAILED、其余目标照常探测（顺序保持）。"""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/a/models":
            raise RuntimeError("forced probe failure")
        return httpx.Response(200, json=_vllm_body([_vllm_card(id="m", max_model_len=4096)]))

    client = _mock_client(handler)
    probes = fetch_context_lengths(
        [
            CatalogTarget(base_url="http://127.0.0.1:8000/a", model="first"),
            CatalogTarget(base_url="http://127.0.0.1:8000/b", model="m"),
        ],
        client_factory=lambda: client,
    )
    assert [probe.outcome for probe in probes] == [
        CatalogOutcome.PROBE_FAILED,
        CatalogOutcome.REPORTED,
    ]
    assert probes[0].detail == "RuntimeError"
    assert probes[1].context_length == 4096


async def test_no_key_material_in_the_outcome() -> None:
    """密钥不进任何结果：每个分支的 detail 与目标 / 结果 repr 都不含密钥明文。"""
    api_key = "sk-test-secret-123"
    probes: list[CatalogProbe] = []
    probes.append(
        await _probe_with(
            lambda _request: httpx.Response(
                200, json=_vllm_body([_vllm_card(id="m", max_model_len=4096)])
            ),
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m", api_key=api_key),
        )
    )
    probes.append(
        await _probe_with(
            lambda _request: httpx.Response(
                200, json=_vllm_body([_vllm_card(id="other", max_model_len=4096)])
            ),
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m", api_key=api_key),
        )
    )
    probes.append(
        await _probe_with(
            lambda _request: httpx.Response(200, json=_vllm_body([_vllm_card(id="m")])),
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m", api_key=api_key),
        )
    )
    probes.append(
        await _probe_with(
            lambda _request: httpx.Response(401),
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m", api_key=api_key),
        )
    )

    def _raise_transport_error(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    probes.append(
        await _probe_with(
            _raise_transport_error,
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m", api_key=api_key),
        )
    )
    probes.append(
        await _probe_with(
            lambda _request: httpx.Response(200, text="not json"),
            CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m", api_key=api_key),
        )
    )
    probes.append(
        await _probe_with(
            lambda _request: httpx.Response(200, json=_vllm_body([])),
            CatalogTarget(base_url="", model="m", api_key=api_key),
        )
    )

    def _raise_runtime_error(_request: httpx.Request) -> httpx.Response:
        raise RuntimeError("forced")

    probes.extend(
        fetch_context_lengths(
            [
                CatalogTarget(
                    base_url="http://127.0.0.1:8000/v1", model="m", api_key=api_key
                )
            ],
            client_factory=lambda: _mock_client(_raise_runtime_error),
        )
    )
    assert [probe.outcome for probe in probes] == [
        CatalogOutcome.REPORTED,
        CatalogOutcome.MODEL_NOT_LISTED,
        CatalogOutcome.NOT_REPORTED,
        CatalogOutcome.HTTP_ERROR,
        CatalogOutcome.UNREACHABLE,
        CatalogOutcome.MALFORMED,
        CatalogOutcome.NO_ENDPOINT,
        CatalogOutcome.PROBE_FAILED,
    ]
    for probe in probes:
        assert api_key not in probe.detail
        assert api_key not in repr(probe)
    assert api_key not in repr(CatalogTarget(base_url="u", model="m", api_key=api_key))


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        pytest.param("http://[::1:8000/v1", "InvalidURL", id="bad-bracket"),
        pytest.param("http://xn--abc/v1", "InvalidCodepoint", id="bad-idna-label"),
    ],
)
async def test_a_malformed_base_url_is_unreachable(base_url: str, expected: str) -> None:
    """base_url 形态非法（括号残缺的 InvalidURL、主机名 IDNA 编码失败都不是
    HTTPError 子类）：UNREACHABLE 只带类名、零请求抵达传输。
    """
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=_vllm_body([_vllm_card(id="m", max_model_len=8)]))

    probe = await _probe_with(handler, CatalogTarget(base_url=base_url, model="m"))
    assert probe == CatalogProbe(None, CatalogOutcome.UNREACHABLE, expected)
    assert calls == []


@pytest.mark.parametrize(
    ("group", "expected"),
    [
        pytest.param(
            ExceptionGroup(
                "unhandled errors in a TaskGroup",
                [OverflowError("connect(): port must be 0-65535.")],
            ),
            "OverflowError",
            id="one-member",
        ),
        pytest.param(
            ExceptionGroup(
                "unhandled errors in a TaskGroup",
                [OverflowError("first"), RuntimeError("second")],
            ),
            "ExceptionGroup",
            id="two-members",
        ),
    ],
)
async def test_a_transport_error_group_is_unreachable(
    group: ExceptionGroup[Exception], expected: str
) -> None:
    """传输栈在任务组里抛出的异常组是结果：单成员取成员类名，多成员取组的类名。

    真实传输对端口越界的地址就是这样把 connect 的 OverflowError 送达探测函数；
    这里经注入的传输给出同一个异常组，不发起任何连接。
    """

    def handler(_request: httpx.Request) -> httpx.Response:
        raise group

    probe = await _probe_with(
        handler, CatalogTarget(base_url="http://127.0.0.1:99999/v1", model="m")
    )
    assert probe == CatalogProbe(None, CatalogOutcome.UNREACHABLE, expected)


async def test_a_key_that_cannot_be_encoded_in_a_header_is_unreachable() -> None:
    """无法编码进请求头的密钥是结果（UNREACHABLE，只带类名）；密钥与其字符不进任何字段。"""
    api_key = "sk-\u4e2d"
    probe = await _probe_with(
        lambda _request: httpx.Response(
            200, json=_vllm_body([_vllm_card(id="m", max_model_len=8)])
        ),
        CatalogTarget(base_url="http://127.0.0.1:8000/v1", model="m", api_key=api_key),
    )
    assert probe == CatalogProbe(None, CatalogOutcome.UNREACHABLE, "UnicodeEncodeError")
    assert api_key not in repr(probe)
    assert "\u4e2d" not in repr(probe)


@pytest.mark.parametrize(
    ("api_key_env", "env_value", "expected"),
    [
        pytest.param("", None, "", id="keyless-no-fallback"),
        pytest.param("CATALOG_PROBE_KEY", None, "fb", id="unset-var-falls-back"),
        pytest.param(
            "CATALOG_PROBE_KEY", "resolved-value", "resolved-value", id="set-var-wins"
        ),
    ],
)
async def test_a_keyless_entry_gets_no_fallback_key(
    monkeypatch: pytest.MonkeyPatch, api_key_env: str, env_value: str | None, expected: str
) -> None:
    """免鉴权条目不读兜底；已声明条目未设变量时读兜底、已设变量时以变量为准。"""
    monkeypatch.delenv("CATALOG_PROBE_KEY", raising=False)
    if env_value is not None:
        monkeypatch.setenv("CATALOG_PROBE_KEY", env_value)
    assert resolve_entry_api_key(api_key_env, fallback_api_key="fb") == expected
