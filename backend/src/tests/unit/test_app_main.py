"""app/main 装配 + app/api/health 测试——工厂 / 生命周期函数对 / HTTP 面。

测试策略：

    - create_app 静态装配（路由注册面断言）；
    - startup/shutdown 函数对直调（真实组件：隔离 Settings + tmp SQLite +
      真实 PoolManager——无需 ASGI lifespan runner）；
    - 停机 LIFO 追踪（background_drain → pools → db → thread_pool 顺序锁定）；
    - health / personas 经 ASGITransport 走真实 app 对象（零真实网络；
      ASGITransport 不触发 lifespan——health 无 DB 依赖契约的实证）。
"""

from __future__ import annotations

import asyncio
from importlib import metadata
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

import app.main as app_main
import packages.harness.persona.trait_library as trait_library
from app.api import health as health_module
from app.api.health import APP_VERSION, health
from app.main import create_app, lifespan, shutdown_app_state, startup_app_state
from packages.harness.config.models import (
    DatabaseConfig,
    DutySettings,
    SchedulerSettings,
    ServerConfig,
    Settings,
)
from packages.harness.config.settings import build_isolated_settings
from packages.harness.database.engine import db_engine_holder
from packages.harness.llm.gateway import LlmGateway
from packages.harness.pools.manager import get_pool_manager
from tests.async_wait import wait_until
from tests.log_capture import capture_log_records


@pytest.fixture
def isolated_settings(tmp_path: Path) -> Settings:
    """隔离 Settings（tmp SQLite 库文件 + 独立后台 drain 等待读数）。"""
    return build_isolated_settings(
        database=DatabaseConfig(type="sqlite", name=str(tmp_path / "app-main.db")),
        server=ServerConfig(shutdown_background_drain_timeout_seconds=4.5),
    )


async def test_create_app_registers_routes() -> None:
    """工厂：路由（personas + health）已注册 + 元数据（标题 / 版本）。"""
    app = create_app()
    # OpenAPI 路径面是注册真源（本 FastAPI 版本 app.routes 为惰性
    # _IncludedRouter 占位——请求期才展开；openapi() 触发同构展开）。
    paths = set(app.openapi()["paths"].keys())
    assert "/api/v1/personas" in paths
    assert "/api/v1/personas/{persona_id}" in paths
    assert "/api/v1/personas/{persona_id}/set-primary" in paths
    assert "/api/v1/health" in paths
    assert app.title == "ai_agent_companion"
    assert app.version == APP_VERSION


async def test_startup_app_state_drives_real_components(isolated_settings, tmp_path: Path) -> None:
    """startup 函数对：真实组件全启（池 / DB / gateway 上挂）。"""
    app = create_app()
    await startup_app_state(app, isolated_settings, config_dir=tmp_path)
    try:
        manager = get_pool_manager()
        assert manager is not None
        assert manager.started is True
        assert manager.http_client is not None
        assert db_engine_holder.async_engine is not None
        assert db_engine_holder.session_factory is not None
        assert isinstance(app.state.gateway, LlmGateway)
        assert trait_library._presets_cache is not None
        assert trait_library._components_cache is not None
    finally:
        await shutdown_app_state(app)


async def test_startup_wires_memory_store_warm_up(
    isolated_settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """启动装配：build_memory_store 之后调用 warm_memory_store（预热接线）。"""
    calls: list[object] = []

    async def _fake_warm(store: object) -> None:
        calls.append(store)

    monkeypatch.setattr(app_main, "warm_memory_store", _fake_warm)
    app = create_app()
    await startup_app_state(app, isolated_settings, config_dir=tmp_path)
    try:
        assert calls == [app.state.memory_store]
    finally:
        await shutdown_app_state(app)


async def test_shutdown_app_state_lifo_order(
    isolated_settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """shutdown 函数对：LIFO 停机（后台任务 drain → pools → db → thread_pool）+ 全复位。

    后台任务 drain 经 stub 管理器追踪（不触真实单例——shutdown 会将其
    is_shutting_down 永久置位；真实 drain 语义由 test_core_background_tasks
    覆盖）；断言 drain 先于池关闭（在途 fire-and-forget 任务消费池资源），
    且 drain 等待透传 SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS
    的生效值（隔离 Settings 注入独立读数）。
    """
    app = create_app(isolated_settings)
    await startup_app_state(app, isolated_settings, config_dir=tmp_path)
    manager = get_pool_manager()
    assert manager is not None

    order: list[str] = []
    drain_timeouts: list[float] = []

    class _TracedBackgroundManager:
        """stub 后台任务管理器（仅追踪 shutdown 调用序与超时参数）。"""

        async def shutdown(self, timeout: float) -> None:
            order.append("background_drain")
            drain_timeouts.append(timeout)

    monkeypatch.setattr(
        app_main, "background_task_manager", _TracedBackgroundManager()
    )

    real_stop = manager.stop

    async def traced_stop() -> None:
        order.append("pools")
        await real_stop()

    manager.stop = traced_stop

    real_close = app_main.close_database

    async def traced_close() -> None:
        order.append("db")
        await real_close()

    monkeypatch.setattr(app_main, "close_database", traced_close)

    real_thread_pool = app_main.shutdown_shared_thread_pool

    def traced_thread_pool(wait: bool = True) -> None:
        order.append("thread_pool")
        real_thread_pool(wait)

    monkeypatch.setattr(app_main, "shutdown_shared_thread_pool", traced_thread_pool)

    await shutdown_app_state(app)

    assert order == ["background_drain", "pools", "db", "thread_pool"]
    assert drain_timeouts == [isolated_settings.server.shutdown_background_drain_timeout_seconds]
    assert manager.started is False
    assert db_engine_holder.async_engine is None
    assert app.state.gateway is None


class _TracedScheduler:
    """stub 中央调度器（构造参数必填镜像 + run 生命周期——停机等待与排水接线面）。"""

    def __init__(self, *, tick_seconds: float, drain_timeout_seconds: float) -> None:
        """初始化（drain_timeout_seconds 必填——生产装配缺传即 TypeError）。"""
        self.tick_seconds = tick_seconds
        self.drain_timeout_seconds = drain_timeout_seconds
        self.stop_event = asyncio.Event()
        self.stop_requested = False
        self.ran = False

    def register_interval(self, name: str, factory: Any, *, every_seconds: float) -> None:
        """记录间隔注册（本组用例的作业面零消费——no-op）。"""

    def register_daily(self, name: str, factory: Any, *, daily_at: str) -> None:
        """记录每日注册（本组用例的作业面零消费——no-op）。"""

    @property
    def job_names(self) -> list[str]:
        """已注册作业名（注册面 no-op——恒空）。"""
        return []

    def request_stop(self) -> None:
        """优雅停机请求（放行 run 等待）。"""
        self.stop_requested = True
        self.stop_event.set()

    async def run(self) -> None:
        """fake tick 循环（await 停机事件）。"""
        self.ran = True
        await self.stop_event.wait()


class _HangingScheduler(_TracedScheduler):
    """无视停机请求的 stub 变体（停机等待超时路径——cancel 兜底）。"""

    def request_stop(self) -> None:
        """只登记停机请求，不放行 run 等待（模拟排水悬挂）。"""
        self.stop_requested = True


class _StubBackgroundManager:
    """stub 后台任务管理器（register / shutdown 零副作用——不触真实单例）。"""

    def register(self, task: object) -> None:
        """登记为 no-op（托管面由用例直驱任务句柄观测）。"""

    async def shutdown(self, timeout: float) -> None:
        """停机为 no-op（等待值透传面由 LIFO 用例单独追踪）。"""


def _duty_enabled_settings(tmp_path: Path, *, name: str) -> Settings:
    """构造 duty 启用的隔离 Settings（tmp SQLite + 调度器与停机等待测试值）。"""
    return build_isolated_settings(
        database=DatabaseConfig(type="sqlite", name=str(tmp_path / name)),
        duty=DutySettings(enabled=True, daily_at="21:30"),
        scheduler=SchedulerSettings(tick_seconds=0.01, drain_timeout_seconds=2.5),
        server=ServerConfig(shutdown_background_drain_timeout_seconds=4.5),
    )


async def test_the_scheduler_receives_the_configured_drain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """装配透传：app 启动的调度器携带 SCHEDULER_DRAIN_TIMEOUT_SECONDS 的生效值。"""
    settings = _duty_enabled_settings(tmp_path, name="app-main-drain.db")
    monkeypatch.setattr(app_main, "Scheduler", _TracedScheduler)
    monkeypatch.setattr(app_main, "background_task_manager", _StubBackgroundManager())
    app = create_app(settings)
    await startup_app_state(app, settings, config_dir=tmp_path)
    try:
        scheduler = app.state.scheduler
        assert isinstance(scheduler, _TracedScheduler)
        assert scheduler.drain_timeout_seconds == settings.scheduler.drain_timeout_seconds
    finally:
        await shutdown_app_state(app)


async def test_a_hanging_scheduler_task_is_cancelled_after_the_configured_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """调度器任务悬挂：SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS 生效值内超时 cancel + 告警。"""
    settings = build_isolated_settings(
        database=DatabaseConfig(type="sqlite", name=str(tmp_path / "app-main-hang.db")),
        duty=DutySettings(enabled=True, daily_at="21:30"),
        scheduler=SchedulerSettings(tick_seconds=0.01, drain_timeout_seconds=0.01),
        server=ServerConfig(
            shutdown_background_drain_timeout_seconds=4.5,
            shutdown_scheduler_timeout_seconds=0.05,
        ),
    )
    monkeypatch.setattr(app_main, "Scheduler", _HangingScheduler)
    monkeypatch.setattr(app_main, "background_task_manager", _StubBackgroundManager())
    app = create_app(settings)
    await startup_app_state(app, settings, config_dir=tmp_path)
    scheduler = app.state.scheduler
    task = app.state.scheduler_task
    assert isinstance(scheduler, _HangingScheduler)
    assert task is not None
    await wait_until(lambda: scheduler.ran, description="调度器任务进入等待")
    with capture_log_records() as records:
        await asyncio.wait_for(shutdown_app_state(app), timeout=2.0)
    assert scheduler.stop_requested is True
    assert task.cancelled() is True
    warnings = [
        record
        for record in records
        if record["level"].name == "WARNING" and "中央调度器停机等待超时" in record["message"]
    ]
    assert len(warnings) == 1
    assert app.state.scheduler_task is None


async def test_shutdown_app_state_idempotent_without_startup() -> None:
    """shutdown 幂等：未 startup 直接 shutdown 为 no-op（不抛异常）。"""
    app = create_app()
    await shutdown_app_state(app)
    assert db_engine_holder.async_engine is None


async def test_lifespan_context_full_cycle(
    isolated_settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """lifespan 上下文：startup → 就绪窗口 → shutdown（隔离 settings 驱动）。"""
    monkeypatch.setattr(app_main, "global_settings", isolated_settings)
    app = create_app()
    async with app.router.lifespan_context(app):
        manager = get_pool_manager()
        assert manager is not None and manager.started is True
        assert isinstance(app.state.gateway, LlmGateway)
        assert db_engine_holder.async_engine is not None
    assert get_pool_manager() is None or get_pool_manager().started is False
    assert db_engine_holder.async_engine is None


async def test_health_endpoint_via_asgitransport() -> None:
    """health HTTP 面：真实 app 对象零 lifespan 即 200（无 DB 依赖实证）。"""
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["code"] == "200"
    data = body["data"]
    assert data["status"] == "ok"
    assert data["version"] == APP_VERSION
    assert isinstance(data["ts_ms"], int)
    assert data["ts_ms"] > 0


async def test_health_direct_call_contract() -> None:
    """health 直调契约：ResultDTO 包裹 HealthStatusDTO（liveness 字段齐备）。"""
    result = await health()
    assert result.success is True
    assert result.code == "200"
    assert result.data is not None
    assert result.data.status == "ok"
    assert result.data.version == APP_VERSION
    assert result.data.ts_ms > 0


async def test_app_version_fallback_when_not_installed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """版本回落：发行元数据缺失时回落固定版本（pythonpath 直跑形态）。"""

    def raise_missing(name: str) -> str:
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(health_module.metadata, "version", raise_missing)
    assert health_module._resolve_app_version() == "0.1.0"


async def test_personas_route_reachable_through_assembled_app(
    shared_db_engine: AsyncEngine,
) -> None:
    """personas 路由：经装配完成的 app 可达（外部安装共享引擎）。"""
    db_engine_holder.async_engine = shared_db_engine
    db_engine_holder.session_factory = async_sessionmaker(
        bind=shared_db_engine, expire_on_commit=False
    )
    db_engine_holder.owner_token = None
    app = create_app()
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/personas")
        assert response.status_code == 200
        body = response.json()
        assert body["success"] is True
        assert body["data"]["items"] == []
    finally:
        db_engine_holder.reset()


async def test_lifespan_is_async_context_manager_factory() -> None:
    """lifespan 导出面：asynccontextmanager 工厂（异步上下文协议齐备）。"""
    ctx = lifespan(create_app())
    assert hasattr(ctx, "__aenter__")
    assert hasattr(ctx, "__aexit__")


async def test_shutdown_app_state_preserves_external_engine(
    shared_db_engine: AsyncEngine,
) -> None:
    """外部安装引擎治理：shutdown 不 dispose 外部引擎（仅槽位复位）。"""
    db_engine_holder.async_engine = shared_db_engine
    db_engine_holder.session_factory = async_sessionmaker(
        bind=shared_db_engine, expire_on_commit=False
    )
    db_engine_holder.owner_token = None
    app = create_app()
    await shutdown_app_state(app)
    assert db_engine_holder.async_engine is None
    # 外部引擎仍可正常出连接（生命周期归共享 fixture）。
    async with shared_db_engine.connect() as conn:
        assert conn is not None
