"""app/api/search 路由测试——provider CRUD 全端点 + usage-summary（ASGITransport）。

测试策略（镜像 test_models_api）：tmp 配置目录（config.yaml 种子 +
``load_search_config`` 隔离加载——写路径追踪就绪）；本地装配 FastAPI
app（router + 共享异常处理器）；密钥防泄漏断言经 monkeypatch 注入真实
存在的密钥环境变量值（响应面永不出现该值）；usage-summary 经真实
UsageService 落库（共享 SQLite fixture）后聚合断言。

覆盖面：脱敏读取 + 链位次 / 创建→落盘→热重建 round-trip / 部分更新 /
删除守卫（启用 409 + 关闭放行）/ 唯一名 409 / 非法 kind·未知字段·非法
base_url 400 / 404 / usage-summary（零记录全零 + 落库聚合 + 预算上限
透出）/ 处理器直调契约面。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.api.search import (
    list_providers,
    search_registry_admin_service,
)
from app.api.search import router as search_router
from app.middleware.error_handler import register_exception_handlers
from packages.harness.config.model_entry import BASE_URL_USERINFO_MESSAGE
from packages.harness.config.search_registry import (
    SearchProviderCreateDTO,
    SearchProviderUpdateDTO,
    load_search_config,
)
from packages.harness.core.dtos import PageResponse, ResultDTO
from packages.harness.database.engine import db_engine_holder
from packages.harness.usage.dtos import UsageCreateDTO, UsageQueryDTO, UsageRecordDTO
from packages.harness.usage.models import UsagePurpose, UsageStatus
from packages.harness.usage.service import UsageService

#: 密钥环境变量真实值（防泄漏断言真源——响应面出现即失败）。
_SECRET_VALUE = "sk-search-secret-do-not-leak-1a"

#: 种子 config.yaml（单 provider + 关闭形态——删除守卫矩阵双形态驱动）。
_SEED_YAML = """
future_section:
  keep_me: true

search:
  providers:
    - name: bocha-main
      kind: bocha
      base_url: http://bocha.test
      api_key_env: SEARCH_BOCHA_API_KEY
      model: web-search
      max_results: 8
      timeout_seconds: 15
    - name: zhipu-fallback
      kind: zhipu
      base_url: http://zhipu.test
      api_key_env: SEARCH_ZHIPU_API_KEY
      model: search_std
      max_results: 5
  web_search:
    enabled: true
    tool_enabled: true
"""


@pytest.fixture
async def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Path]:
    """tmp 配置目录（种子 config.yaml + 隔离加载 + 密钥环境变量注入）。

    Args:
        tmp_path: pytest 一次性目录。
        monkeypatch: 测试内 monkeypatch（环境变量注入）。

    Yields:
        已完成 ``load_search_config`` 的配置目录（写路径追踪就绪；复位由
        conftest autouse fixture 承担）。
    """
    directory = tmp_path / "search-config"
    directory.mkdir()
    (directory / "config.yaml").write_text(_SEED_YAML, encoding="utf-8")
    monkeypatch.setenv("SEARCH_BOCHA_API_KEY", _SECRET_VALUE)
    load_search_config(directory / "config.yaml")
    yield directory


@pytest.fixture
async def search_app(
    config_dir: Path, shared_db_engine: AsyncEngine
) -> AsyncIterator[FastAPI]:
    """本地装配的最小 FastAPI app（本路由 + 异常处理器；usage-summary
    经 engine holder 挂共享 SQLite——UsageService 自持 session_scope）。

    Args:
        config_dir: 已隔离加载的配置目录。
        shared_db_engine: 共享 SQLite 引擎（usage-summary 落库断言面）。

    Yields:
        已注册路由与异常处理器的 :class:`FastAPI` 实例（holder 用后复位）。
    """
    db_engine_holder.async_engine = shared_db_engine
    db_engine_holder.session_factory = async_sessionmaker(
        bind=shared_db_engine, expire_on_commit=False
    )
    db_engine_holder.owner_token = None
    app = FastAPI(docs_url=None, redoc_url=None)
    app.include_router(search_router)
    register_exception_handlers(app)
    try:
        yield app
    finally:
        db_engine_holder.reset()


@pytest.fixture
async def client(search_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """ASGITransport 客户端（零真实网络 / 零真实服务器）。

    Args:
        search_app: 本地装配的 FastAPI app。

    Yields:
        :class:`httpx.AsyncClient`（base_url=http://test）。
    """
    transport = ASGITransport(app=search_app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


def _read_search_section(directory: Path) -> dict:
    """读取落盘 yaml 的 search 段。"""
    data = yaml.safe_load((directory / "config.yaml").read_text(encoding="utf-8"))
    return data["search"]


class TestListProviders:
    """列表读取契约：脱敏状态携链位次，密钥值永不出现在响应，直调同形态。"""
    async def test_masked_state_with_chain_positions(self, client: AsyncClient) -> None:
        """脱敏读取：条目 + 链位次 + 运营子块；密钥值永不出现。"""
        response = await client.get("/api/v1/search/providers")
        assert response.status_code == 200
        payload = response.json()
        assert payload["success"] is True
        state = payload["data"]
        assert [entry["name"] for entry in state["providers"]] == [
            "bocha-main",
            "zhipu-fallback",
        ]
        assert state["providers"][0]["chain_position"] == 1
        assert state["providers"][1]["chain_position"] == 2
        assert state["web_search"]["enabled"] is True
        assert _SECRET_VALUE not in response.text

    async def test_handler_direct_call_contract(self, config_dir: Path) -> None:
        """处理器直调契约面（绕过 HTTP 层——ResultDTO 形态）。"""
        result = await list_providers()
        assert isinstance(result, ResultDTO)
        assert result.success is True
        assert [entry.name for entry in result.data.providers] == [
            "bocha-main",
            "zhipu-fallback",
        ]


class TestCreateProvider:
    """创建链路：成功落盘且保留未知顶层键，重名冲突、未知类别与字段均拒收。"""
    async def test_create_roundtrip(self, client: AsyncClient, config_dir: Path) -> None:
        """创建：200 + 写后状态 + 落盘 + 未知顶层键保留。"""
        body = {"name": "zhipu-2", "kind": "zhipu"}
        response = await client.post("/api/v1/search/providers", json=body)
        assert response.status_code == 200
        payload = response.json()
        assert payload["message"] == "搜索 provider 已创建"
        assert [e["name"] for e in payload["data"]["providers"]] == [
            "bocha-main",
            "zhipu-fallback",
            "zhipu-2",
        ]
        on_disk = _read_search_section(config_dir)
        assert on_disk["providers"][-1]["api_key_env"] == "SEARCH_ZHIPU_API_KEY"
        data = yaml.safe_load((config_dir / "config.yaml").read_text(encoding="utf-8"))
        assert data["future_section"] == {"keep_me": True}

    async def test_create_duplicate_conflict(self, client: AsyncClient) -> None:
        """唯一名：409（错误处理器映射 CONFLICT）。"""
        response = await client.post(
            "/api/v1/search/providers", json={"name": "bocha-main", "kind": "bocha"}
        )
        assert response.status_code == 409
        assert response.json()["code"] == "CONFLICT"

    async def test_create_unknown_kind_rejected(self, client: AsyncClient) -> None:
        """未知 kind：400（DTO 值域校验）。"""
        response = await client.post(
            "/api/v1/search/providers", json={"name": "x", "kind": "bing"}
        )
        assert response.status_code == 400

    async def test_create_invalid_base_url_rejected(self, client: AsyncClient) -> None:
        """非法 base_url（非 http(s)）：400。"""
        response = await client.post(
            "/api/v1/search/providers",
            json={"name": "x", "kind": "bocha", "base_url": "ftp://bad.test"},
        )
        assert response.status_code == 400

    async def test_create_unknown_field_rejected(self, client: AsyncClient) -> None:
        """未知字段（含密钥明文字段）：400（DTO extra=forbid——密钥不变式）。"""
        response = await client.post(
            "/api/v1/search/providers",
            json={"name": "x", "kind": "bocha", "api_key": "sk-leak"},
        )
        assert response.status_code == 400


@pytest.mark.parametrize(
    ("case_id", "field", "value", "msg"),
    [
        pytest.param(
            "create-base-url",
            "base_url",
            "ftp://bob:hunter2@example.com/v1",
            "Value error, base_url 必须为 http(s) URL",
            id="create-base-url",
        ),
        pytest.param(
            "update-base-url",
            "base_url",
            "ftp://bob:hunter2@example.com/v1",
            "Value error, base_url 必须为 http(s) URL",
            id="update-base-url",
        ),
        pytest.param(
            "create-kind",
            "kind",
            "ALICE-S3CRET",
            "Value error, 未知搜索 provider kind（合法值: ['bocha', 'zhipu']）",
            id="create-kind",
        ),
        pytest.param(
            "update-kind",
            "kind",
            "ALICE-S3CRET",
            "Value error, 未知搜索 provider kind（合法值: ['bocha', 'zhipu']）",
            id="update-kind",
        ),
        pytest.param(
            "create-https-with-credentials",
            "base_url",
            "https://alice:s3cret@example.com/v1",
            f"Value error, {BASE_URL_USERINFO_MESSAGE}",
            id="create-https-with-credentials",
        ),
        pytest.param(
            "update-https-with-credentials",
            "base_url",
            "https://bob:hunter2@example.com/v1",
            f"Value error, {BASE_URL_USERINFO_MESSAGE}",
            id="update-https-with-credentials",
        ),
    ],
    ids=[
        "create-base-url",
        "update-base-url",
        "create-kind",
        "update-kind",
        "create-https-with-credentials",
        "update-https-with-credentials",
    ],
)
async def test_a_rejected_provider_field_is_not_echoed_in_the_400_body(
    client: AsyncClient, case_id: str, field: str, value: str, msg: str
) -> None:
    """拒绝的 provider 字段值不回显进 400 响应体（URL 可携带凭据）。"""
    if case_id.startswith("create"):
        body: dict[str, str] = {"name": "x", "kind": "bocha"}
        body[field] = value
        response = await client.post("/api/v1/search/providers", json=body)
    else:
        response = await client.put(
            "/api/v1/search/providers/bocha-main", json={field: value}
        )
    assert response.status_code == 400
    payload = response.json()
    assert payload["code"] == "VALIDATION_ERROR"
    assert payload["data"]["errors"] == [
        {"loc": ["body", field], "msg": msg, "type": "value_error"}
    ]
    # 提交值（含凭据）不得出现在响应全文。
    assert value not in response.text
    for token in ("alice", "s3cret", "bob", "hunter2"):
        assert token not in response.text


async def test_search_dtos_refuse_base_url_userinfo() -> None:
    """两个搜索 DTO 拒绝携带凭据的 base_url（None 透传更新面）。"""
    with pytest.raises(ValidationError) as create_exc:
        SearchProviderCreateDTO(
            name="p", kind="bocha", base_url="https://alice:s3cret@example.com/v1"
        )
    create_errors = create_exc.value.errors()
    assert len(create_errors) == 1
    assert create_errors[0]["loc"] == ("base_url",)
    assert create_errors[0]["type"] == "value_error"
    assert "userinfo" in create_errors[0]["msg"]
    assert "s3cret" not in create_errors[0]["msg"]

    with pytest.raises(ValidationError) as update_exc:
        SearchProviderUpdateDTO.model_validate(
            {"base_url": "https://alice:s3cret@example.com/v1"}
        )
    update_errors = update_exc.value.errors()
    assert len(update_errors) == 1
    assert update_errors[0]["loc"] == ("base_url",)
    assert update_errors[0]["type"] == "value_error"
    assert "userinfo" in update_errors[0]["msg"]
    assert "s3cret" not in update_errors[0]["msg"]

    assert SearchProviderUpdateDTO.model_validate({}).base_url is None


@pytest.mark.parametrize(
    "base_url",
    [
        pytest.param("https://example.com/users/@me", id="at-in-path"),
        pytest.param("https://example.com/v1?a=b@c.com", id="at-in-query"),
    ],
)
async def test_search_create_dto_accepts_an_at_sign_outside_the_authority(base_url: str) -> None:
    """路径 / 查询串携带 @ 的 base_url 通过搜索创建面 DTO。"""
    create = SearchProviderCreateDTO(name="p", kind="bocha", base_url=base_url)
    assert create.base_url == base_url


async def test_a_credentials_url_never_reaches_the_registry_or_the_disk(
    client: AsyncClient, config_dir: Path
) -> None:
    """搜索创建与更新携带凭据 URL 均 400；文件字节不变、目录零新文件、列表不回显。"""
    yaml_path = config_dir / "config.yaml"
    original_bytes = yaml_path.read_bytes()

    create_response = await client.post(
        "/api/v1/search/providers",
        json={
            "name": "cred",
            "kind": "bocha",
            "base_url": "https://alice:s3cret@example.com/v1",
        },
    )
    assert create_response.status_code == 400
    assert create_response.json()["code"] == "VALIDATION_ERROR"

    update_response = await client.put(
        "/api/v1/search/providers/bocha-main",
        json={"base_url": "https://bob:hunter2@example.com/v1"},
    )
    assert update_response.status_code == 400
    assert update_response.json()["code"] == "VALIDATION_ERROR"

    assert yaml_path.read_bytes() == original_bytes
    assert list(config_dir.iterdir()) == [yaml_path]

    list_response = await client.get("/api/v1/search/providers")
    assert list_response.status_code == 200
    for token in ("alice", "s3cret", "bob", "hunter2"):
        assert token not in list_response.text


class TestUpdateProvider:
    """部分更新语义：仅提交字段生效并落盘，改名不可、未知条目报缺失。"""
    async def test_update_partial(self, client: AsyncClient, config_dir: Path) -> None:
        """部分更新：仅出现字段生效 + 落盘。"""
        response = await client.put(
            "/api/v1/search/providers/bocha-main",
            json={"max_results": 20},
        )
        assert response.status_code == 200
        assert response.json()["data"]["providers"][0]["max_results"] == 20
        assert _read_search_section(config_dir)["providers"][0]["max_results"] == 20

    async def test_update_name_field_rejected(self, client: AsyncClient) -> None:
        """name 不可变：请求体携带 name → 400（DTO extra=forbid）。"""
        response = await client.put(
            "/api/v1/search/providers/bocha-main",
            json={"name": "renamed", "max_results": 1},
        )
        assert response.status_code == 400

    async def test_update_unknown_not_found(self, client: AsyncClient) -> None:
        """未知条目：404。"""
        response = await client.put(
            "/api/v1/search/providers/ghost", json={"max_results": 1}
        )
        assert response.status_code == 404
        assert response.json()["code"] == "NOT_FOUND"


class TestDeleteProvider:
    """删除守卫：能力启用时最后一条不可删空，关闭后放行清空，未知条目报缺失。"""
    async def test_delete_guard_enabled_conflict(self, client: AsyncClient) -> None:
        """唯一 provider 守卫：能力启用 + 删最后一条 → 409 + fix 指引。

        铺底：先把两条目删到只剩一条（能力开启下合法——非最后一条），
        再删最后一条触发守卫。
        """
        response = await client.delete("/api/v1/search/providers/zhipu-fallback")
        assert response.status_code == 200
        response = await client.delete("/api/v1/search/providers/bocha-main")
        assert response.status_code == 409
        payload = response.json()
        assert payload["code"] == "CONFLICT"
        assert "fix" in payload["data"]

    async def test_delete_guard_disabled_allows_empty(
        self, client: AsyncClient, config_dir: Path
    ) -> None:
        """守卫解除路径：能力关闭（yaml 改写 + 重载）后删最后一条放行。"""
        section = _read_search_section(config_dir)
        section["web_search"]["enabled"] = False
        data = yaml.safe_load((config_dir / "config.yaml").read_text(encoding="utf-8"))
        data["search"] = section
        (config_dir / "config.yaml").write_text(
            yaml.safe_dump(data, allow_unicode=True), encoding="utf-8"
        )
        load_search_config(config_dir / "config.yaml")

        response = await client.delete("/api/v1/search/providers/zhipu-fallback")
        assert response.status_code == 200
        response = await client.delete("/api/v1/search/providers/bocha-main")
        assert response.status_code == 200
        assert response.json()["data"]["providers"] == []

    async def test_delete_unknown_not_found(self, client: AsyncClient) -> None:
        """未知条目删除：404。"""
        response = await client.delete("/api/v1/search/providers/ghost")
        assert response.status_code == 404


class TestUsageSummary:
    """用量总览：零记录全零并透出预算上限，聚合只计今日搜索行按人格降序。"""
    async def test_empty_summary_zeroes(self, client: AsyncClient) -> None:
        """零记录：全零 + 空明细 + 预算上限透出（运营子块生效值）。"""
        response = await client.get("/api/v1/search/usage-summary")
        assert response.status_code == 200
        summary = response.json()["data"]
        assert summary["global_used"] == 0
        assert summary["global_limit"] == 200
        assert summary["persona_usage"] == []
        assert summary["day_start_ms"] % 86_400_000 == 0

    async def test_summary_aggregates_today_rows(self, client: AsyncClient) -> None:
        """落库聚合：今日 search 行（成功 + 失败 + 双人格）→ 全局计数 +
        per-persona 明细降序。"""
        from packages.harness.core.time_utils import now_ms

        service = UsageService()
        day_start = (now_ms() // 86_400_000) * 86_400_000
        rows = [
            UsageCreateDTO(
                ts_ms=day_start + 1000,
                persona_id="7",
                model_entry="bocha-main",
                provider="bocha",
                purpose=UsagePurpose.SEARCH,
                latency_ms=10,
                status=UsageStatus.SUCCESS,
            ),
            UsageCreateDTO(
                ts_ms=day_start + 2000,
                persona_id="7",
                model_entry="bocha-main",
                provider="bocha",
                purpose=UsagePurpose.SEARCH,
                latency_ms=5,
                status=UsageStatus.ERROR,
                error_code="LLM_CALL_FAILED",
            ),
            UsageCreateDTO(
                ts_ms=day_start + 3000,
                persona_id="9",
                model_entry="zhipu-fallback",
                provider="zhipu",
                purpose=UsagePurpose.SEARCH,
                latency_ms=7,
                status=UsageStatus.SUCCESS,
            ),
            UsageCreateDTO(  # 昨日行——不计入今日口径
                ts_ms=day_start - 1000,
                persona_id="7",
                model_entry="bocha-main",
                provider="bocha",
                purpose=UsagePurpose.SEARCH,
                latency_ms=1,
                status=UsageStatus.SUCCESS,
            ),
            UsageCreateDTO(  # 他用途行——不计入 search 口径
                ts_ms=day_start + 4000,
                persona_id="7",
                model_entry="chat-entry",
                provider="openai_compatible",
                purpose=UsagePurpose.CHAT,
                latency_ms=1,
                status=UsageStatus.SUCCESS,
            ),
        ]
        await service.create_batch(rows)

        response = await client.get("/api/v1/search/usage-summary")
        assert response.status_code == 200
        summary = response.json()["data"]
        assert summary["global_used"] == 3
        persona_rows = summary["persona_usage"]
        assert [(row["persona_id"], row["used"]) for row in persona_rows] == [
            ("7", 2),
            ("9", 1),
        ]
        assert all(row["limit"] == 50 for row in persona_rows)


class TestSharedServiceInstance:
    """共享服务实例：模块级单例写路径同样落盘，直调与路由消费同一把锁。"""
    async def test_module_service_writable_via_state(self, config_dir: Path) -> None:
        """模块级服务实例：处理器直调链路（写路径走同一锁——共享安全）。"""
        from app.api.search import SearchProviderCreateDTO

        state = await search_registry_admin_service.create_provider(
            SearchProviderCreateDTO(name="direct-call", kind="bocha")
        )
        assert "direct-call" in [entry.name for entry in state.providers]
        assert "direct-call" in [
            entry["name"] for entry in _read_search_section(config_dir)["providers"]
        ]


#: summary 计数日桶起点（UTC 零点——汇总窗口透传入参）。
_SUMMARY_DAY_START: int = 1_731_000_000_000 // 86_400_000 * 86_400_000


class _PagingUsageService:
    """按游标分页吐行的 fake 用量服务（模块级 usage_service 的替换面）。"""

    def __init__(self, total_rows: int, *, persona_id: str | None) -> None:
        """初始化总行数与固定归属人格。"""
        self._remaining = total_rows
        self._persona_id = persona_id

    async def query(self, query: UsageQueryDTO) -> PageResponse[UsageRecordDTO]:
        """按查询顺序吐出下一页（200 行；余量未尽时携带续读游标）。"""
        if self._remaining <= 0:
            return PageResponse.of_cursor([], page_size=200, next_cursor=None)
        take = min(200, self._remaining)
        self._remaining -= take
        rows = [
            UsageRecordDTO(
                id=index + 1,
                persona_id=self._persona_id,
                ts_ms=query.start_ms or 0,
                model_entry="seed",
                provider="bocha",
                purpose=query.purpose,
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                latency_ms=1,
                status="success",
                request_id=None,
                error_code=None,
                created_at=0,
            )
            for index in range(take)
        ]
        return PageResponse.of_cursor(
            rows, page_size=200, next_cursor="more" if self._remaining else None
        )


class TestUsageSummaryPageCap:
    """页帽口径：汇总计数随传入帽截断，端点页帽自预算上限键现派生而非字面量。"""
    async def test_the_search_summary_follows_the_page_cap(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """summary 页帽随传入值收放：50 帽把 10,200 行截断为 10,000；51 帽全额计出。"""
        import app.api.search as search_api

        monkeypatch.setattr(
            search_api, "usage_service", _PagingUsageService(10_200, persona_id="42")
        )
        capped = await search_api.summarize_search_usage(page_cap=50)
        assert capped.global_used == 10_000

        monkeypatch.setattr(
            search_api, "usage_service", _PagingUsageService(10_200, persona_id="42")
        )
        raised = await search_api.summarize_search_usage(page_cap=51)
        assert raised.global_used == 10_200
        assert raised.day_start_ms % 86_400_000 == 0

    async def test_the_search_summary_endpoint_derives_its_page_cap_from_the_ceiling_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """usage-summary 端点的页帽在调用点从上限键现派生（20,000 → 100），并非字面量。"""
        import app.api.search as search_api
        from packages.harness.config import models as config_models
        from packages.harness.config.models import UsageSettings
        from packages.harness.config.settings import build_isolated_settings

        monkeypatch.setattr(
            config_models,
            "settings",
            build_isolated_settings(usage=UsageSettings(daily_budget_max=20_000)),
            raising=False,
        )
        recorded: list[dict[str, int]] = []

        async def stub(*, page_cap: int) -> search_api.SearchUsageSummaryDTO:
            """记录页帽关键字并返回最小总览 DTO。"""
            recorded.append({"page_cap": page_cap})
            return search_api.SearchUsageSummaryDTO(day_start_ms=0)

        monkeypatch.setattr(search_api, "summarize_search_usage", stub)
        await search_api.search_usage_summary()
        assert recorded == [{"page_cap": 100}]
