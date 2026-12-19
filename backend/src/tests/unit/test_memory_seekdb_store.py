"""harness/memory SeekDBStore 测试——假 aiomysql 池（零真实连接）。

覆盖面：upsert 参数形态（行展开 + 向量 JSON 字符串 + 维度校验）/
ensure_schema 惰性 once 守卫（DDL 只发一次）/ search 行映射
（description 列名 → 结果 DTO）/ delete 三谓词参数 / 错误映射（驱动
异常 → INTERNAL_ERROR）/ 池所有权（注入池 close 不关闭池但先取消在途
统计刷新任务；自持池 close 关闭——monkeypatch 池创建工厂）/ 统计信息
维护（阈值触发 / 单飞 / 失败隔离（含向量索引刷新失败）/ 关停取消 /
会话超时捕获恢复 / 向量索引刷新序列 / 启动预热（含索引刷新失败吞没）/
阈值 0 禁用 / 存储器分派）。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import pytest

from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.memory.retrieval_models import (
    MemoryIndexEntryDTO,
    MemoryRefType,
    MemorySearchMode,
    MemorySearchQueryDTO,
    SeekDBStoreConfig,
)
from packages.harness.memory.seekdb_store import SeekDBStore
from packages.harness.memory.sqlite_store import SQLiteFallbackStore
from packages.harness.memory.store import (
    build_analyze_sql,
    build_ensure_schema_sql,
    build_index_refresh_sql,
    build_query_timeout_read_sql,
    build_set_query_timeout_sql,
    build_upsert_sql,
)
from packages.harness.pools import seekdb_compat

#: 假 SELECT 列（build_search_sql 的 SELECT 列序）。
_RESULT_COLUMNS: tuple[str, ...] = (
    "id",
    "ref_type",
    "ref_id",
    "kind",
    "provenance",
    "ts_ms",
    "content",
    "score",
)


class FakeCursor:
    """假 aiomysql 游标（捕获 (sql, args)；SELECT 回放罐装行）。"""

    def __init__(self, pool: FakeSeekDbPool) -> None:
        """初始化游标（绑定所属池——捕获面共享）。"""
        self._pool = pool
        self.description: Sequence[Sequence[Any]] | None = None
        self._rows: list[Sequence[Any]] = []

    async def execute(self, query: str, args: Sequence[Any] | None = None) -> int:
        """执行语句（捕获；支持按前缀注错 / 阻塞；SELECT 装配罐装行）。"""
        self._pool.executed.append((query, list(args) if args is not None else None))
        upper = query.lstrip().upper()
        for prefix, exc in self._pool.error_prefixes.items():
            if upper.startswith(prefix.upper()):
                raise exc
        if self._pool.error_on_execute is not None:
            raise self._pool.error_on_execute
        if self._pool.block_prefix is not None and upper.startswith(
            self._pool.block_prefix.upper()
        ):
            self._pool.blocked_started.set()
            try:
                await self._pool.block_release.wait()
            except asyncio.CancelledError:
                self._pool.waiter_cancelled = True
                raise
        if upper.startswith("SELECT"):
            self.description = tuple((name,) for name in _RESULT_COLUMNS)
            self._rows = list(self._pool.rows)
        return 0

    async def fetchall(self) -> list[Sequence[Any]]:
        """取回全部行（SELECT 路径）。"""
        return self._rows


class FakeConnection:
    """假 aiomysql 连接（cursor 经 async with 获取）。"""

    def __init__(self, pool: FakeSeekDbPool) -> None:
        """初始化连接（绑定所属池）。"""
        self._pool = pool

    def cursor(self) -> AbstractAsyncContextManager[FakeCursor]:
        """获取游标（异步上下文管理器）。"""

        @asynccontextmanager
        async def _cm() -> AsyncIterator[FakeCursor]:
            yield FakeCursor(self._pool)

        return _cm()

    def close(self) -> None:
        """标记连接已关闭（取消在途语句后的脏连接收口面）。"""
        self._pool.connection_closed = True


class FakeSeekDbPool:
    """假 aiomysql 池（鸭子类型协议面——捕获 (sql, params)）。

    除捕获面外提供三类注入口：按 SQL 前缀注错（``error_prefixes``）/
    按前缀阻塞（``block_prefix`` + ``block_release``）/ 罐装 SELECT 行
    （``rows``——统计刷新按位置读取会话超时值）。
    """

    def __init__(self) -> None:
        """初始化池（捕获清单 + 罐装行 + 注错 / 阻塞面）。"""
        self.executed: list[tuple[str, list[Any] | None]] = []
        self.rows: list[Sequence[Any]] = []
        self.error_on_execute: Exception | None = None
        self.error_prefixes: dict[str, Exception] = {}
        self.block_prefix: str | None = None
        self.blocked_started = asyncio.Event()
        self.block_release = asyncio.Event()
        self.waiter_cancelled = False
        self.connection_closed = False
        self.closed = False
        self.wait_closed_called = False

    def acquire(self) -> AbstractAsyncContextManager[FakeConnection]:
        """获取连接（异步上下文管理器——退出即归还）。"""

        @asynccontextmanager
        async def _cm() -> AsyncIterator[FakeConnection]:
            yield FakeConnection(self)

        return _cm()

    def close(self) -> None:
        """标记关闭。"""
        self.closed = True

    async def wait_closed(self) -> None:
        """等待关闭（记录调用）。"""
        self.wait_closed_called = True


def _config(**overrides: Any) -> SeekDBStoreConfig:
    """构造存储配置（默认 1024 维；测试铺底辅助）。

    行为用例用 1/2/4 级小阈值压低灌入行数；生产配置校验拒绝 1..999，故
    仅在小阈值场景经 ``model_construct`` 绕过（阈值校验本身由构建器测试
    覆盖），其余走正常校验。
    """
    payload: dict[str, Any] = {"vector_dim": 4}
    payload.update(overrides)
    if "analyze_row_threshold" in overrides:
        return SeekDBStoreConfig.model_construct(**payload)
    return SeekDBStoreConfig.model_validate(payload)


def _entry(**overrides: Any) -> MemoryIndexEntryDTO:
    """构造索引条目（默认人格 7 / episode:11；测试铺底辅助）。"""
    payload: dict[str, Any] = {
        "persona_id": 7,
        "ref_type": "episode",
        "ref_id": 11,
        "kind": "chat",
        "provenance": "owner",
        "ts_ms": 1000,
        "content": "今天吃了小鱼干",
    }
    payload.update(overrides)
    return MemoryIndexEntryDTO.model_validate(payload)


def _search_query(**overrides: Any) -> MemorySearchQueryDTO:
    """构造检索查询（默认 dense / 人格 7；测试铺底辅助）。"""
    payload: dict[str, Any] = {
        "persona_id": 7,
        "query": "小鱼干",
        "mode": MemorySearchMode.DENSE,
        "limit": 10,
    }
    payload.update(overrides)
    return MemorySearchQueryDTO.model_validate(payload)


async def test_upsert_lazy_ensure_schema_once_then_params() -> None:
    """upsert：首写前惰性发 DDL（一次）+ 批量占位符参数（向量 JSON 字符串）。"""
    pool = FakeSeekDbPool()
    store = SeekDBStore(_config(), pool=pool)
    vec = [0.1, 0.2, 0.3, 0.4]

    await store.upsert([_entry(), _entry(ref_id=12)], [vec, [0.5, 0.6, 0.7, 0.8]])

    assert len(pool.executed) == 2
    first_sql, first_params = pool.executed[0]
    assert first_sql == build_ensure_schema_sql(4)
    assert first_params is None

    second_sql, second_params = pool.executed[1]
    assert second_sql == build_upsert_sql(2)
    assert second_params == [
        7,
        "episode",
        11,
        "chat",
        "owner",
        1000,
        "今天吃了小鱼干",
        "[0.1,0.2,0.3,0.4]",
        7,
        "episode",
        12,
        "chat",
        "owner",
        1000,
        "今天吃了小鱼干",
        "[0.5,0.6,0.7,0.8]",
    ]

    # 惰性 once：第二次 upsert 不再发 DDL
    await store.upsert([_entry(ref_id=13)], [vec])
    assert len(pool.executed) == 3
    assert pool.executed[2][0] == build_upsert_sql(1)


async def test_upsert_contract_violations() -> None:
    """upsert 契约：条目 / 向量数量不一致 + 维度不符均 VALIDATION_ERROR。"""
    pool = FakeSeekDbPool()
    store = SeekDBStore(_config(), pool=pool)
    vec = [0.1, 0.2, 0.3, 0.4]

    with pytest.raises(BusinessException) as count_exc:
        await store.upsert([_entry()], [vec, vec])
    assert count_exc.value.code == ErrorCode.VALIDATION_ERROR

    with pytest.raises(BusinessException) as dim_exc:
        await store.upsert([_entry()], [[0.1, 0.2]])
    assert dim_exc.value.code == ErrorCode.VALIDATION_ERROR
    assert pool.executed == []  # 校验先于 DDL / 写入


async def test_search_row_mapping_and_params() -> None:
    """search：行映射（列名 dict → 结果 DTO）+ SQL / 参数经构建器产出。"""
    pool = FakeSeekDbPool()
    pool.rows = [
        (1, "episode", 11, "chat", "owner", 1000, "今天吃了小鱼干", 0.25),
        (2, "curated", 21, "memory", "agent", 2000, "主人喜欢小鱼干", 0.75),
    ]
    store = SeekDBStore(_config(), pool=pool)

    results = await store.search(_search_query(), [0.1, 0.2, 0.3, 0.4])

    sql, params = pool.executed[0]
    assert sql.startswith("SELECT id, ref_type")
    assert params == ["[0.1,0.2,0.3,0.4]", 7, 10]
    assert len(results) == 2
    first = results[0]
    assert first.ref_type == MemoryRefType.EPISODE
    assert first.ref_id == 11
    assert first.kind == "chat"
    assert first.provenance.value == "owner"
    assert first.ts_ms == 1000
    assert first.content == "今天吃了小鱼干"
    assert first.score == pytest.approx(0.25)
    second = results[1]
    assert second.ref_type == MemoryRefType.CURATED
    assert second.score == pytest.approx(0.75)


async def test_delete_params_order() -> None:
    """delete：参数序 persona / ref_type / ref_id（三谓词隔离面）。"""
    pool = FakeSeekDbPool()
    store = SeekDBStore(_config(), pool=pool)

    await store.delete(MemoryRefType.EPISODE, 11, 7)

    sql, params = pool.executed[0]
    assert sql.startswith("DELETE FROM ff_memory_index")
    assert params == [7, "episode", 11]


async def test_driver_error_mapped_to_internal() -> None:
    """错误映射：驱动异常（pymysql.err.Error 族）→ INTERNAL_ERROR。"""
    import pymysql

    pool = FakeSeekDbPool()
    pool.error_on_execute = pymysql.err.OperationalError(1042, "conn fail")
    store = SeekDBStore(_config(), pool=pool)

    with pytest.raises(BusinessException) as exc_info:
        await store.search(_search_query(), [0.1, 0.2, 0.3, 0.4])
    assert exc_info.value.code == ErrorCode.INTERNAL_ERROR
    assert "SeekDB" in exc_info.value.message


async def test_close_injected_pool_does_not_close_pool() -> None:
    """池所有权：注入池 close 不关闭池（生命周期归注入方——PoolManager 收口）。"""
    pool = FakeSeekDbPool()
    store = SeekDBStore(_config(), pool=pool)
    await store.close()
    assert pool.closed is False
    assert pool.wait_closed_called is False


async def test_close_own_pool_closes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """池所有权：自持池（惰性创建）close 关闭 + wait_closed（monkeypatch 池工厂）。"""
    fake_pool = FakeSeekDbPool()

    async def _fake_create_pool(**kwargs: Any) -> FakeSeekDbPool:
        """假池工厂（记录创建参数）。"""
        fake_pool.executed.append(("__create_pool__", list(kwargs.values())))
        return fake_pool

    monkeypatch.setattr(
        "packages.harness.memory.seekdb_store.create_seekdb_pool", _fake_create_pool
    )
    monkeypatch.setenv("SEEKDB_TEST_PASSWORD", "secret-pass")

    store = SeekDBStore(SeekDBStoreConfig(password_env="SEEKDB_TEST_PASSWORD", vector_dim=4))
    await store.upsert([_entry()], [[0.1, 0.2, 0.3, 0.4]])

    create_call = fake_pool.executed[0]
    assert create_call[0] == "__create_pool__"
    assert fake_pool.closed is False

    await store.close()
    assert fake_pool.closed is True
    assert fake_pool.wait_closed_called is True


async def test_compat_error_base_is_pymysql_error() -> None:
    """兼容层错误基类：aiomysql re-export 的 pymysql.err.Error。"""
    import pymysql

    assert seekdb_compat.seekdb_error_base() is pymysql.err.Error


# ---------------------------------------------------------------------------
# 统计信息维护（写路径阈值触发 / 单飞 / 失败隔离 / 关停取消 / 超时恢复 / 预热）
# ---------------------------------------------------------------------------


async def test_refresh_statistics_captures_and_restores_query_timeout() -> None:
    """统计刷新：读取当前会话超时 → 抬升到 60s → ANALYZE → 向量索引刷新 → 恢复原值。"""
    pool = FakeSeekDbPool()
    pool.rows = [(10_000_000,)]
    store = SeekDBStore(_config(), pool=pool)

    await store.refresh_statistics()

    assert pool.executed == [
        (build_query_timeout_read_sql(), None),
        (build_set_query_timeout_sql(60_000_000), None),
        (build_analyze_sql(), None),
        (build_index_refresh_sql(), None),
        (build_set_query_timeout_sql(10_000_000), None),
    ]


async def test_the_store_raises_to_the_configured_timeout_when_the_read_yields_nothing() -> None:
    """读取无行时抬升到配置的语句超时（120 秒 → 120000000 微秒），抬升与恢复同值。"""
    pool = FakeSeekDbPool()
    pool.rows = []
    store = SeekDBStore(_config(analyze_query_timeout_seconds=120.0), pool=pool)

    await store.refresh_statistics()

    assert pool.executed == [
        (build_query_timeout_read_sql(), None),
        (build_set_query_timeout_sql(120_000_000), None),
        (build_analyze_sql(), None),
        (build_index_refresh_sql(), None),
        (build_set_query_timeout_sql(120_000_000), None),
    ]


async def test_the_store_raises_to_the_configured_timeout_above_the_captured_one() -> None:
    """捕获 10 秒、配置 120 秒：抬升 120000000 微秒，恢复捕获的 10000000 微秒。"""
    pool = FakeSeekDbPool()
    pool.rows = [(10_000_000,)]
    store = SeekDBStore(_config(analyze_query_timeout_seconds=120.0), pool=pool)

    await store.refresh_statistics()

    assert pool.executed == [
        (build_query_timeout_read_sql(), None),
        (build_set_query_timeout_sql(120_000_000), None),
        (build_analyze_sql(), None),
        (build_index_refresh_sql(), None),
        (build_set_query_timeout_sql(10_000_000), None),
    ]


async def test_refresh_statistics_restores_timeout_when_analyze_fails() -> None:
    """统计刷新：ANALYZE 驱动失败 → INTERNAL_ERROR(analyze)，恢复语句仍执行。"""
    import pymysql

    pool = FakeSeekDbPool()
    pool.rows = [(10_000_000,)]
    pool.error_prefixes = {"ANALYZE": pymysql.err.OperationalError(1105, "analyze fail")}
    store = SeekDBStore(_config(), pool=pool)

    with pytest.raises(BusinessException) as exc_info:
        await store.refresh_statistics()

    assert exc_info.value.code == ErrorCode.INTERNAL_ERROR
    assert exc_info.value.details["operation"] == "analyze"
    assert (build_set_query_timeout_sql(10_000_000), None) in pool.executed
    assert build_index_refresh_sql() not in [sql for sql, _ in pool.executed]


async def test_refresh_statistics_restores_timeout_when_index_refresh_fails() -> None:
    """统计刷新：向量索引刷新驱动失败 → INTERNAL_ERROR(index_refresh)，恢复语句仍执行。"""
    import pymysql

    pool = FakeSeekDbPool()
    pool.rows = [(10_000_000,)]
    pool.error_prefixes = {"CALL": pymysql.err.OperationalError(1105, "refresh fail")}
    store = SeekDBStore(_config(), pool=pool)

    with pytest.raises(BusinessException) as exc_info:
        await store.refresh_statistics()

    assert exc_info.value.code == ErrorCode.INTERNAL_ERROR
    assert exc_info.value.details["operation"] == "index_refresh"
    assert (build_analyze_sql(), None) in pool.executed
    assert (build_set_query_timeout_sql(10_000_000), None) in pool.executed


async def test_refresh_statistics_closes_connection_when_restore_fails() -> None:
    """统计刷新：恢复语句驱动失败 → 不抛出，脏连接关闭后归还（防污染同池）。"""
    import pymysql

    pool = FakeSeekDbPool()
    pool.rows = [(10_000_000,)]
    pool.error_prefixes = {
        "SET SESSION OB_QUERY_TIMEOUT = 10000000": pymysql.err.OperationalError(
            1105, "restore fail"
        )
    }
    store = SeekDBStore(_config(), pool=pool)

    await store.refresh_statistics()

    assert pool.connection_closed is True
    assert build_analyze_sql() in [sql for sql, _ in pool.executed]


async def test_refresh_statistics_rejects_unreadable_timeout() -> None:
    """统计刷新：会话超时读数为 0 时关闭连接并抛 INTERNAL_ERROR，不发 SET / ANALYZE。"""
    pool = FakeSeekDbPool()
    pool.rows = [(0,)]
    store = SeekDBStore(_config(), pool=pool)

    with pytest.raises(BusinessException) as exc_info:
        await store.refresh_statistics()

    assert exc_info.value.code == ErrorCode.INTERNAL_ERROR
    assert "≤0" in exc_info.value.message
    assert pool.connection_closed is True
    assert len(pool.executed) == 1
    assert pool.executed[0] == (build_query_timeout_read_sql(), None)


async def test_upsert_below_threshold_does_not_refresh_statistics() -> None:
    """写路径：低于阈值不触发统计刷新（drain 后无 ANALYZE）。"""
    pool = FakeSeekDbPool()
    store = SeekDBStore(_config(analyze_row_threshold=4), pool=pool)

    await store.upsert(
        [_entry(), _entry(ref_id=12)],
        [[0.1, 0.2, 0.3, 0.4], [0.5, 0.6, 0.7, 0.8]],
    )
    await store.drain_statistics()

    assert not [sql for sql, _ in pool.executed if sql.startswith("ANALYZE")]


async def test_upsert_crossing_threshold_refreshes_once() -> None:
    """写路径：跨阈值只调度一次；再积满阈值产生第二次（单飞 + 计数复位）。"""
    pool = FakeSeekDbPool()
    store = SeekDBStore(_config(analyze_row_threshold=2), pool=pool)
    vec = [0.1, 0.2, 0.3, 0.4]

    await store.upsert([_entry()], [vec])
    await store.upsert([_entry(ref_id=12)], [vec])
    await store.drain_statistics()

    analyses = [sql for sql, _ in pool.executed if sql.startswith("ANALYZE")]
    assert len(analyses) == 1
    assert store._stats_task is None

    await store.upsert([_entry(ref_id=13)], [vec])
    await store.upsert([_entry(ref_id=14)], [vec])
    await store.drain_statistics()

    analyses = [sql for sql, _ in pool.executed if sql.startswith("ANALYZE")]
    assert len(analyses) == 2


async def test_statistics_failure_does_not_break_upsert() -> None:
    """失败隔离：ANALYZE 失败不拖垮写入 / drain 不抛；下次跨阈值重试。"""
    import pymysql

    pool = FakeSeekDbPool()
    pool.error_prefixes = {"ANALYZE": pymysql.err.OperationalError(1105, "analyze fail")}
    store = SeekDBStore(_config(analyze_row_threshold=1), pool=pool)
    vec = [0.1, 0.2, 0.3, 0.4]

    await store.upsert([_entry()], [vec])
    await store.drain_statistics()
    assert store._stats_task is None

    await store.upsert([_entry(ref_id=12)], [vec])
    await store.drain_statistics()

    analyses = [sql for sql, _ in pool.executed if sql.startswith("ANALYZE")]
    assert len(analyses) == 2


async def test_statistics_index_refresh_failure_does_not_break_upsert() -> None:
    """失败隔离：向量索引刷新失败不拖垮写入；后台任务吞没并告警，下次跨阈值重试。"""
    import pymysql
    from loguru import logger

    pool = FakeSeekDbPool()
    pool.error_prefixes = {"CALL": pymysql.err.OperationalError(1105, "refresh fail")}
    store = SeekDBStore(_config(analyze_row_threshold=1), pool=pool)
    vec = [0.1, 0.2, 0.3, 0.4]

    await store.upsert([_entry()], [vec])
    task = store._stats_task
    assert task is not None
    records: list[dict[str, Any]] = []
    handler_id = logger.add(
        lambda message: records.append(message.record), level="WARNING"
    )
    try:
        await store.drain_statistics()
    finally:
        logger.remove(handler_id)
    assert task.exception() is None
    assert store._stats_task is None
    assert any(
        record["level"].name == "WARNING"
        and record["function"] == "_refresh_statistics_quietly"
        for record in records
    )

    await store.upsert([_entry(ref_id=12)], [vec])
    await store.drain_statistics()

    analyses = [sql for sql, _ in pool.executed if sql.startswith("ANALYZE")]
    assert len(analyses) == 2
    refreshes = [sql for sql, _ in pool.executed if sql == build_index_refresh_sql()]
    assert len(refreshes) == 2


async def test_delete_counts_toward_threshold() -> None:
    """写路径：删除计入累计变更行（两次删除跨阈值触发一次刷新）。"""
    pool = FakeSeekDbPool()
    store = SeekDBStore(_config(analyze_row_threshold=2), pool=pool)

    await store.delete(MemoryRefType.EPISODE, 11, 7)
    await store.delete(MemoryRefType.EPISODE, 12, 7)
    await store.drain_statistics()

    analyses = [sql for sql, _ in pool.executed if sql.startswith("ANALYZE")]
    assert len(analyses) == 1


async def test_close_cancels_inflight_statistics_refresh() -> None:
    """关停：注入池形态下 close 取消在途刷新、关闭脏连接且不再补调度。"""
    pool = FakeSeekDbPool()
    pool.block_prefix = "ANALYZE"
    store = SeekDBStore(_config(analyze_row_threshold=1), pool=pool)

    await store.upsert([_entry()], [[0.1, 0.2, 0.3, 0.4]])
    await asyncio.wait_for(pool.blocked_started.wait(), timeout=5)
    task = store._stats_task
    assert task is not None

    # 阻塞期间再写一行：累计计数再次达到阈值，但任务在途——只累计不新建。
    await store.upsert([_entry(ref_id=12)], [[0.1, 0.2, 0.3, 0.4]])
    assert store._mutated_rows >= 1

    await store.close()
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    assert task.cancelled() is True
    assert pool.waiter_cancelled is True
    assert pool.connection_closed is True
    assert pool.closed is False
    analyses = [sql for sql, _ in pool.executed if sql.startswith("ANALYZE")]
    assert len(analyses) == 1
    # rows 为空走 60M 回退：抬升与恢复同值，取消路径必须恰一条 SET（无恢复）。
    raised_sets = [
        sql for sql, _ in pool.executed if sql == build_set_query_timeout_sql(60_000_000)
    ]
    assert len(raised_sets) == 1


async def test_threshold_zero_disables_write_path_refresh() -> None:
    """阈值 0：写路径完全不触发统计刷新（仅启动预热路径负责刷新）。"""
    pool = FakeSeekDbPool()
    store = SeekDBStore(_config(analyze_row_threshold=0), pool=pool)

    await store.upsert(
        [_entry(), _entry(ref_id=12), _entry(ref_id=13)],
        [[0.1, 0.2, 0.3, 0.4], [0.5, 0.6, 0.7, 0.8], [0.9, 0.1, 0.2, 0.3]],
    )
    await store.drain_statistics()

    assert not [sql for sql, _ in pool.executed if sql.startswith("ANALYZE")]


async def test_warm_up_ensures_schema_then_refreshes() -> None:
    """启动预热：先建表（DDL）再刷新统计（ANALYZE 与向量索引刷新都在 DDL 之后）。"""
    pool = FakeSeekDbPool()
    store = SeekDBStore(_config(), pool=pool)

    await store.warm_up()

    sqls = [sql for sql, _ in pool.executed]
    assert sqls[0] == build_ensure_schema_sql(4)
    assert build_analyze_sql() in sqls
    assert sqls.index(build_ensure_schema_sql(4)) < sqls.index(build_analyze_sql())
    assert build_index_refresh_sql() in sqls
    assert sqls.index(build_analyze_sql()) < sqls.index(build_index_refresh_sql())


async def test_warm_up_swallows_analyze_failure() -> None:
    """启动预热：ANALYZE 失败只告警不抛出（DDL 仍已执行）。"""
    import pymysql

    pool = FakeSeekDbPool()
    pool.error_prefixes = {"ANALYZE": pymysql.err.OperationalError(1105, "analyze fail")}
    store = SeekDBStore(_config(), pool=pool)

    await store.warm_up()

    assert build_ensure_schema_sql(4) in [sql for sql, _ in pool.executed]


async def test_warm_up_swallows_index_refresh_failure() -> None:
    """启动预热：向量索引刷新失败只告警不抛出（DDL 与索引刷新调用仍已执行）。"""
    import pymysql

    pool = FakeSeekDbPool()
    pool.error_prefixes = {"CALL": pymysql.err.OperationalError(1105, "refresh fail")}
    store = SeekDBStore(_config(), pool=pool)

    await store.warm_up()

    executed_sqls = [sql for sql, _ in pool.executed]
    assert build_ensure_schema_sql(4) in executed_sqls
    assert build_index_refresh_sql() in executed_sqls


async def test_warm_memory_store_noop_on_sqlite_and_dispatches_on_seekdb() -> None:
    """存储器分派：SQLite 回退 no-op；SeekDB 收到建表 + 统计刷新。"""
    from packages.harness.memory.retrieval import warm_memory_store

    await warm_memory_store(SQLiteFallbackStore())

    pool = FakeSeekDbPool()
    store = SeekDBStore(_config(), pool=pool)
    await warm_memory_store(store)

    sqls = [sql for sql, _ in pool.executed]
    assert build_ensure_schema_sql(4) in sqls
    assert build_analyze_sql() in sqls


async def test_single_flight_and_tail_recheck() -> None:
    """单飞 + 尾部补偿：在途刷新期间跨阈值不新建任务，完成后补分析尾部数据。"""
    pool = FakeSeekDbPool()
    pool.block_prefix = "ANALYZE"
    store = SeekDBStore(_config(analyze_row_threshold=2), pool=pool)
    vec = [0.1, 0.2, 0.3, 0.4]

    await store.upsert([_entry()], [vec])
    await store.upsert([_entry(ref_id=12)], [vec])
    await asyncio.wait_for(pool.blocked_started.wait(), timeout=5)
    task_a = store._stats_task
    assert task_a is not None

    await store.upsert([_entry(ref_id=13)], [vec])
    await store.upsert([_entry(ref_id=14)], [vec])
    assert store._stats_task is task_a

    pool.block_release.set()
    await store.drain_statistics()
    await store.drain_statistics()

    analyses = [sql for sql, _ in pool.executed if sql.startswith("ANALYZE")]
    assert len(analyses) == 2
