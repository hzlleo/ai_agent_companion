"""性能基线脚本守卫——bench_core / api_smoke 的注册表、基线与失败形态。

覆盖面：

    - 注册表与基线键集双向一致（脚本 ``--self-check`` 的生产实现直接复算）；
    - ``MAX_RATIO`` 与基线 ``max_ratio`` 同源（两脚本各自口径）；
    - ``_write_json_atomic`` 成功落盘，以及目标为目录时的失败形态（抛
      ``OSError``、目标原样、不留 ``.tmp``）；
    - 配置校验错误折叠助手：构造真实 pydantic ``ValidationError``，断言输出
      为单行且含字段路径 / 校验消息 / 错误类型（不启动应用）；
    - ``api_smoke`` 端点表为四项，且标识与 ``docs/backend/performance.md``
      的端点表一致（文档与脚本漂移即红）；
    - ``bench_scale`` 的分块清理失败形态（首块超时 / 缺表 1146 / 删除后残留）
      与索引表重建守卫（含非 bench 数据即拒绝）——替身池与游标，不连真 SeekDB。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载并注册到 ``sys.modules``，
路径由本文件位置推导——不依赖 ``chdir``、不触网、不建库、不等待。
"""

from __future__ import annotations

import importlib.util
import json
import random
import re
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pydantic import BaseModel, Field, ValidationError

#: 仓库根（本文件位于 <repo>/backend/src/tests/unit/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 脚本目录。
SCRIPTS_ROOT = REPO_ROOT / "scripts"

#: 两脚本的基线文件。
BENCH_BASELINE = SCRIPTS_ROOT / ".bench_baseline.json"
SMOKE_BASELINE = SCRIPTS_ROOT / ".api_smoke_baseline.json"

#: 文档中的端点标识形态（反引号包裹的 ``GET /api/v1/...``）。
_DOC_ENDPOINT_PATTERN = re.compile(r"`(GET /api/v1/[^`]+)`")


def _load_script(module_name: str, filename: str) -> ModuleType:
    """从脚本目录加载模块并注册到 ``sys.modules``。

    Args:
        module_name: 注册使用的模块名（与本仓库既有模块不冲突）。
        filename: 脚本文件名。

    Returns:
        已执行完成的模块对象。

    Raises:
        RuntimeError: 文件不存在或无法构造 loader。
    """
    path = SCRIPTS_ROOT / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


#: 被测脚本（模块加载一次，导入期只依赖标准库）。
BENCH_CORE = _load_script("perf_scripts_bench_core", "bench_core.py")
API_SMOKE = _load_script("perf_scripts_api_smoke", "api_smoke.py")
BENCH_SCALE = _load_script("perf_scripts_bench_scale", "bench_scale.py")


class _DriverError(Exception):
    """替身驱动异常（``args[0]`` 承载 MySQL 错误码）。"""


class _FakeSeekDBCursor:
    """脚本化游标：按语句分派预设返回或异常，并记录执行过的语句与参数。"""

    def __init__(self, handler: Callable[[str], tuple[Any, ...] | None]) -> None:
        self.executions: list[tuple[str, Any]] = []
        self._handler = handler
        self._row: tuple[Any, ...] | None = None

    async def __aenter__(self) -> _FakeSeekDBCursor:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    async def execute(self, sql: str, params: Any = None) -> None:
        self.executions.append((sql, params))
        self._row = self._handler(sql)

    async def fetchone(self) -> tuple[Any, ...] | None:
        return self._row


class _FakeSeekDBConnection:
    """只返回同一脚本化游标的连接替身。"""

    def __init__(self, cursor: _FakeSeekDBCursor) -> None:
        self._cursor = cursor

    async def __aenter__(self) -> _FakeSeekDBConnection:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    def cursor(self) -> _FakeSeekDBCursor:
        return self._cursor


class _FakeSeekDBPool:
    """只实现清理与重建路径消费面的连接池替身。"""

    def __init__(self, cursor: _FakeSeekDBCursor) -> None:
        self._cursor = cursor
        self.closed = False

    def acquire(self) -> _FakeSeekDBConnection:
        return _FakeSeekDBConnection(self._cursor)

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        return None


class _FakeSeekDBStore:
    """替身检索存储：只提供空实现的建表入口。"""

    def __init__(self, config: Any, pool: Any) -> None:
        self.config = config
        self.pool = pool

    async def ensure_schema(self) -> None:
        return None


def _load_baseline_payload(path: Path) -> dict[str, object]:
    """读取基线 JSON。

    Args:
        path: 基线文件路径。

    Returns:
        反序列化后的顶层对象。
    """
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


class _BurstProbeModel(BaseModel):
    """折叠用例探针模型（越界字段稳定产生 ``less_than_equal`` 错误）。"""

    burst_count: int = Field(ge=1, le=20)


async def test_self_check_key_sets_match_registries() -> None:
    """两脚本的注册表与基线键集双向一致（生产自检实现复算为 0）。"""
    bench_payload = _load_baseline_payload(BENCH_BASELINE)
    smoke_payload = _load_baseline_payload(SMOKE_BASELINE)
    bench_cases = bench_payload["cases"]
    smoke_endpoints = smoke_payload["endpoints"]
    assert isinstance(bench_cases, dict)
    assert isinstance(smoke_endpoints, dict)

    assert BENCH_CORE._case_names() == sorted(bench_cases)
    assert API_SMOKE._endpoint_names() == sorted(smoke_endpoints)
    assert BENCH_CORE._self_check() == 0
    assert API_SMOKE._self_check() == 0


async def test_max_ratio_matches_baseline() -> None:
    """容忍倍率与基线 ``max_ratio`` 同源（不是两份可漂移的常量）。"""
    for module, baseline_path in (
        (BENCH_CORE, BENCH_BASELINE),
        (API_SMOKE, SMOKE_BASELINE),
    ):
        payload = _load_baseline_payload(baseline_path)
        assert module.MAX_RATIO == payload["max_ratio"] == 10.0


async def test_write_json_atomic_is_all_or_nothing(tmp_path: Path) -> None:
    """原子写：成功落盘；目标为目录时抛 ``OSError`` 且不留临时文件。"""
    payload = {"version": 1, "cases": {"probe": {"median_us": 1.0}}}
    for module in (BENCH_CORE, API_SMOKE):
        target = tmp_path / f"{module.__name__}-baseline.json"
        module._write_json_atomic(target, payload)
        assert json.loads(target.read_text(encoding="utf-8")) == payload
        assert not target.with_name(f"{target.name}.tmp").exists()

        blocked = tmp_path / f"{module.__name__}-as-directory"
        blocked.mkdir()
        with pytest.raises(OSError):
            module._write_json_atomic(blocked, payload)
        assert blocked.is_dir()
        assert list(blocked.iterdir()) == []
        assert not blocked.with_name(f"{blocked.name}.tmp").exists()


async def test_validation_error_folding_is_single_line() -> None:
    """折叠助手对真实 ``ValidationError`` 输出单行受控信息（含 loc/msg/type）。"""
    with pytest.raises(ValidationError) as exc_info:
        _BurstProbeModel(burst_count=99)
    error = exc_info.value

    for module, prefix in ((BENCH_CORE, "[bench_core]"), (API_SMOKE, "[api_smoke]")):
        assert module._is_config_validation_error(error) is True
        assert module._is_config_validation_error(ValueError("别的错误")) is False
        message = module._format_config_validation_error(error)
        assert "\n" not in message
        assert message.startswith(prefix)
        assert "burst_count: Input should be less than or equal to 20" in message
        assert "type=less_than_equal" in message


async def test_api_smoke_endpoints_documented() -> None:
    """端点表为四项，且标识与性能基线文档的端点表一致。"""
    endpoints = API_SMOKE._ENDPOINTS
    assert len(endpoints) == 4
    names = set(API_SMOKE._endpoint_names())
    documented = set(
        _DOC_ENDPOINT_PATTERN.findall(
            (REPO_ROOT / "docs" / "backend" / "performance.md").read_text(
                encoding="utf-8"
            )
        )
    )
    assert documented == names
    for endpoint in endpoints:
        assert any(endpoint.path in name for name in documented)


def _seekdb_pool(
    handler: Callable[[str], tuple[Any, ...] | None],
) -> tuple[_FakeSeekDBPool, _FakeSeekDBCursor]:
    """构造替身连接池并返回其脚本化游标（便于断言执行记录）。"""
    cursor = _FakeSeekDBCursor(handler)
    return _FakeSeekDBPool(cursor), cursor


async def test_delete_seekdb_memory_deletes_in_bounded_chunks() -> None:
    """大表清理按常量上限分块执行，且每块端点连续覆盖全范围。"""
    chunk = BENCH_SCALE._DELETE_CHUNK_ROWS

    def handler(sql: str) -> tuple[Any, ...] | None:
        if sql.startswith("SELECT MIN"):
            return (1, 12000)
        if sql.startswith("DELETE"):
            return None
        return (0,)

    pool, cursor = _seekdb_pool(handler)
    await BENCH_SCALE._delete_seekdb_memory(pool, 42)

    deletes = [
        params for sql, params in cursor.executions if sql.startswith("DELETE")
    ]
    expected: list[list[int]] = []
    start = 1
    while start <= 12000:
        end = min(start + chunk - 1, 12000)
        expected.append([start, end])
        start = end + 1
    assert len(deletes) == len(expected)
    assert [params[1:] for params in deletes] == expected
    for params in deletes:
        assert params[0] == 42
        assert params[2] - params[1] + 1 <= chunk


async def test_delete_seekdb_memory_fails_loud_on_first_chunk_timeout() -> None:
    """首块删除超时不再被吞掉——异常带原始错误码上抛。"""

    def handler(sql: str) -> tuple[Any, ...] | None:
        if sql.startswith("SELECT MIN"):
            return (1, 20000)
        if sql.startswith("DELETE"):
            raise _DriverError(4012, "Timeout")
        return (0,)

    pool, _ = _seekdb_pool(handler)
    with pytest.raises(_DriverError) as exc_info:
        await BENCH_SCALE._delete_seekdb_memory(pool, 42)
    assert exc_info.value.args[0] == 4012


async def test_delete_seekdb_memory_is_silent_only_when_table_missing() -> None:
    """仅「表不存在」（1146）静默放行，且不再下发 DELETE。"""

    def handler(sql: str) -> tuple[Any, ...] | None:
        raise _DriverError(1146, "Table 'ff_memory_index' doesn't exist")

    pool, cursor = _seekdb_pool(handler)
    await BENCH_SCALE._delete_seekdb_memory(pool, 42)
    assert len(cursor.executions) == 1
    assert cursor.executions[0][0].startswith("SELECT MIN")


async def test_delete_seekdb_memory_fails_loud_on_residual_chunk_rows() -> None:
    """分块删除后块内仍有残留即抛出（不靠下一轮重建掩盖）。"""

    def handler(sql: str) -> tuple[Any, ...] | None:
        if sql.startswith("SELECT MIN"):
            return (1, 10000)
        if sql.startswith("DELETE"):
            return None
        if "BETWEEN" in sql:
            return (5,)
        return (0,)

    pool, _ = _seekdb_pool(handler)
    with pytest.raises(RuntimeError, match="分块删除后仍有残留"):
        await BENCH_SCALE._delete_seekdb_memory(pool, 42)


async def test_delete_seekdb_memory_fails_loud_on_nonzero_total() -> None:
    """全部块清完但人格总余量非零即抛出。"""

    def handler(sql: str) -> tuple[Any, ...] | None:
        if sql.startswith("SELECT MIN"):
            return (1, 10000)
        if sql.startswith("DELETE"):
            return None
        if "BETWEEN" in sql:
            return (0,)
        return (3,)

    pool, _ = _seekdb_pool(handler)
    with pytest.raises(RuntimeError, match="未归零"):
        await BENCH_SCALE._delete_seekdb_memory(pool, 42)


async def test_index_rebuild_guard_rejects_foreign_rows() -> None:
    """即使人格复核会放行，非 bench 签名的行仍拒绝整体重建。"""

    def handler(sql: str) -> tuple[Any, ...] | None:
        if "NOT LIKE" in sql:
            return (1,)
        return (0,)

    _, cursor = _seekdb_pool(handler)
    with pytest.raises(BENCH_SCALE._BenchDataConflict, match="非 bench 数据"):
        await BENCH_SCALE._assert_bench_only_index(cursor)
    sql, params = cursor.executions[0]
    assert "NOT LIKE" in sql
    assert params == [f"{BENCH_SCALE._BENCH_CONTENT_PREFIX}%"]
    assert len(cursor.executions) == 1


async def test_index_rebuild_guard_rejects_foreign_persona_rows() -> None:
    """签名通过后仍以人格归属复核拒绝现存非 bench 人格的行。"""

    def handler(sql: str) -> tuple[Any, ...] | None:
        if "NOT LIKE" in sql:
            return (0,)
        return (2,)

    _, cursor = _seekdb_pool(handler)
    with pytest.raises(BENCH_SCALE._BenchDataConflict, match="非 bench 数据"):
        await BENCH_SCALE._assert_bench_only_index(cursor)
    assert len(cursor.executions) == 2
    assert "name <> %s" in cursor.executions[1][0]


async def test_index_rebuild_guard_allows_bench_only_rows() -> None:
    """索引表只有 bench 签名的行且人格归属复核通过时放行。"""

    _, cursor = _seekdb_pool(lambda _sql: (0,))
    await BENCH_SCALE._assert_bench_only_index(cursor)
    assert len(cursor.executions) == 2
    content_sql, content_params = cursor.executions[0]
    assert "NOT LIKE" in content_sql
    assert content_params == [f"{BENCH_SCALE._BENCH_CONTENT_PREFIX}%"]
    persona_sql, persona_params = cursor.executions[1]
    assert "name <> %s" in persona_sql
    assert persona_params == [BENCH_SCALE._PERSONA_NAME]
    assert "NOT IN" not in persona_sql


async def test_index_rebuild_guard_skips_missing_table() -> None:
    """索引表或人格表不存在（1146）时跳过守卫。"""

    def handler(sql: str) -> tuple[Any, ...] | None:
        raise _DriverError(1146, "Table 'ff_memory_index' doesn't exist")

    _, cursor = _seekdb_pool(handler)
    await BENCH_SCALE._assert_bench_only_index(cursor)


async def test_index_rebuild_guard_propagates_other_errors() -> None:
    """非缺表异常不再被守卫吞掉。"""

    def handler(sql: str) -> tuple[Any, ...] | None:
        raise _DriverError(4012, "Timeout")

    _, cursor = _seekdb_pool(handler)
    with pytest.raises(_DriverError) as exc_info:
        await BENCH_SCALE._assert_bench_only_index(cursor)
    assert exc_info.value.args[0] == 4012


async def test_ensure_seekdb_memory_refuses_rebuild_before_drop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """重建入口先过守卫：含非 bench 行即失败、关闭池，且不下发 DROP。"""
    from packages.harness.memory import seekdb_store as seekdb_store_module
    from packages.harness.pools import seekdb_compat

    cursor = _FakeSeekDBCursor(lambda _sql: (7,))
    pool = _FakeSeekDBPool(cursor)

    async def _fake_create_pool(**_kwargs: Any) -> _FakeSeekDBPool:
        return pool

    monkeypatch.setattr(seekdb_compat, "create_seekdb_pool", _fake_create_pool)
    monkeypatch.setattr(seekdb_store_module, "SeekDBStore", _FakeSeekDBStore)

    context = BENCH_SCALE._BenchContext()
    with pytest.raises(BENCH_SCALE._BenchDataConflict, match="非 bench 数据"):
        await context._ensure_seekdb_memory()
    assert pool.closed is True
    assert len(cursor.executions) == 1
    assert "DROP" not in cursor.executions[0][0]


async def test_memory_entry_carries_bench_signature() -> None:
    """合成记忆条目的 content 必带 bench 签名前缀——重建守卫的 fail-closed 判据。

    ``_assert_bench_only_index`` 以「不带前缀即真实数据」拒绝重建；若本函数
    不再加前缀，崩溃遗留的孤儿 bench 行会被永久判为真实数据（exit 2）。
    """
    entry = BENCH_SCALE._memory_entry(0, 7, random.Random(BENCH_SCALE._SEED), 0)

    assert entry.content.startswith(BENCH_SCALE._BENCH_CONTENT_PREFIX)
