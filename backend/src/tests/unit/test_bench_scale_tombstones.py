"""bench_scale 墓碑比值门——同轮跨用例纯函数与交付自检（不连库）。

覆盖面：

    - ``tombstone_ratio_violations``：未超阈值 → 无违规；超阈值（删半后中位数
      为同轮新鲜 50k 的 2.01 倍）→ 恰一条违规行（点名模式与比值）；对照缺成员
      （无 50k 测量或 ``median_ms`` 为 None）→ 违规为空且中位数对为 ``None``；
    - keyword 与 hybrid 各自成对判定，互不混淆；
    - ``tombstone_undetermined`` 与 ``_gate_result``：缺成员的一对记「比值未
      判定」并让门禁返回 1（没量到不算没超）；两对都在阈值内返回 0；
    - ``_assert_seekdb_live_count``（替身池）：活行数等于登记规模放行，不符时
      点名用例与期望 / 实际；
    - ``_self_check``：对交付注册表与基线键集返回 0（只读注册表与基线文件，
      不连库、不跑计时），键集漂移双向返回 1。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载并注册到 ``sys.modules``（与
``test_perf_scripts`` 同模式），路径由本文件位置推导——不依赖 ``chdir``、
不触网、不建库、不等待。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import TracebackType
from typing import Any

import pytest

#: 仓库根（本文件位于 <repo>/backend/src/tests/unit/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 脚本目录。
SCRIPTS_ROOT = REPO_ROOT / "scripts"


def _load_script(module_name: str, filename: str) -> Any:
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


#: 被测脚本（模块加载一次；比值门未实现时在导入期即红——红先于实现的守卫）。
BENCH_SCALE = _load_script("bench_scale_tombstones_bench_scale", "bench_scale.py")


def _measurement(name: str, median_ms: float | None) -> Any:
    """构造最小测量对象（只携带名字与中位数）。

    Args:
        name: 用例名（比值门按用例名取成员）。
        median_ms: 中位耗时毫秒（None 模拟未测）。

    Returns:
        ``ScaleMeasurement`` 实例。
    """
    return BENCH_SCALE.ScaleMeasurement(
        name=name,
        description="墓碑比值门单测",
        scale="单测",
        median_ms=median_ms,
        p95_ms=None,
        peak_rss_mb=None,
        samples=5,
    )


async def test_ratio_gate_under_threshold_has_no_violation() -> None:
    """记录的 1.52× / 1.43× 落在 2.0 阈值内——无违规行。"""
    measurements = [
        _measurement("memory_search.keyword.seekdb.100k-after-half-delete", 108.4),
        _measurement("memory_search.keyword.seekdb.50k", 71.3),
        _measurement("memory_search.hybrid.seekdb.100k-after-half-delete", 133.7),
        _measurement("memory_search.hybrid.seekdb.50k", 93.5),
    ]
    assert BENCH_SCALE.tombstone_ratio_violations(measurements) == []


async def test_ratio_gate_over_threshold_reports_one_violation() -> None:
    """删半后中位数为对照 2.01 倍即红——恰一条违规行点名模式与比值。"""
    measurements = [
        _measurement("memory_search.keyword.seekdb.100k-after-half-delete", 143.4),
        _measurement("memory_search.keyword.seekdb.50k", 71.3),
        _measurement("memory_search.hybrid.seekdb.100k-after-half-delete", 133.7),
        _measurement("memory_search.hybrid.seekdb.50k", 93.5),
    ]
    violations = BENCH_SCALE.tombstone_ratio_violations(measurements)
    assert len(violations) == 1
    assert "keyword" in violations[0]
    assert "2.01" in violations[0]


async def test_ratio_gate_missing_member_is_undetermined_not_violation() -> None:
    """对照缺成员（缺 50k 用例或 median 为 None）→ 无违规且中位数对为 None。"""
    missing_name = [
        _measurement("memory_search.keyword.seekdb.100k-after-half-delete", 108.4),
        _measurement("memory_search.hybrid.seekdb.100k-after-half-delete", 133.7),
        _measurement("memory_search.hybrid.seekdb.50k", 93.5),
    ]
    assert BENCH_SCALE.tombstone_ratio_violations(missing_name) == []
    assert BENCH_SCALE._tombstone_pair_medians(missing_name, "keyword") == (None, None)

    none_median = [
        _measurement("memory_search.keyword.seekdb.100k-after-half-delete", 108.4),
        _measurement("memory_search.keyword.seekdb.50k", None),
        _measurement("memory_search.hybrid.seekdb.100k-after-half-delete", 133.7),
        _measurement("memory_search.hybrid.seekdb.50k", 93.5),
    ]
    assert BENCH_SCALE.tombstone_ratio_violations(none_median) == []
    assert BENCH_SCALE._tombstone_pair_medians(none_median, "keyword") == (None, None)


async def test_ratio_gate_judges_keyword_and_hybrid_separately() -> None:
    """keyword 与 hybrid 各自成对判定——keyword 超阈值不连坐 hybrid。"""
    measurements = [
        _measurement("memory_search.keyword.seekdb.100k-after-half-delete", 200.0),
        _measurement("memory_search.keyword.seekdb.50k", 71.3),
        _measurement("memory_search.hybrid.seekdb.100k-after-half-delete", 133.7),
        _measurement("memory_search.hybrid.seekdb.50k", 93.5),
    ]
    violations = BENCH_SCALE.tombstone_ratio_violations(measurements)
    assert len(violations) == 1
    assert "keyword" in violations[0]
    assert "hybrid" not in violations[0]


async def test_self_check_returns_zero_on_delivered_registry() -> None:
    """交付注册表与基线键集双向一致——``_self_check`` 返回 0（不连库）。"""
    assert BENCH_SCALE._self_check() == 0


async def test_self_check_refuses_a_drifted_keyset_both_ways(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """基线缺一个注册键或多一个注册表没有的键——``_self_check`` 都返回 1。"""
    real = BENCH_SCALE._load_baseline(required=True)
    assert real is not None
    drifted = dict(real)
    drifted.pop("memory_search.keyword.seekdb.50k")
    monkeypatch.setattr(BENCH_SCALE, "_load_baseline", lambda **_: drifted)
    assert BENCH_SCALE._self_check() == 1
    monkeypatch.setattr(
        BENCH_SCALE, "_load_baseline", lambda **_: {**real, "ghost.case": {}}
    )
    assert BENCH_SCALE._self_check() == 1


def _gate_measurements(**pair_medians: float | None) -> list[Any]:
    """注册表每个用例一条测量：墓碑两对按参数给中位数，其余为 None（逐例循环跳过）。

    Args:
        **pair_medians: 以用例名去掉 ``memory_search.`` 前缀后的短名为键的中位数
            （如 ``keyword.seekdb.50k``）；未给出的用例中位数为 None。

    Returns:
        ``ScaleMeasurement`` 列表（覆盖交付基线的全部键）。
    """
    baseline = BENCH_SCALE._load_baseline(required=True)
    assert baseline is not None
    medians = {
        name: pair_medians.get(name.removeprefix("memory_search."))
        for name in baseline
    }
    return [_measurement(name, median) for name, median in medians.items()]


async def test_gate_result_is_red_when_a_ratio_pair_is_undetermined() -> None:
    """同轮缺 50k 的 keyword 测量——比值未判定、点名模式，``_gate_result`` 返回 1。"""
    measurements = _gate_measurements(
        **{
            "keyword.seekdb.100k-after-half-delete": 108.4,
            "hybrid.seekdb.100k-after-half-delete": 133.7,
            "hybrid.seekdb.50k": 93.5,
        }
    )
    pending = BENCH_SCALE.tombstone_undetermined(measurements)
    assert len(pending) == 1
    assert "keyword" in pending[0]
    baseline = BENCH_SCALE._load_baseline(required=True)
    assert baseline is not None
    assert BENCH_SCALE._gate_result(measurements, baseline) == 1


async def test_gate_result_is_green_when_both_pairs_are_under_the_threshold() -> None:
    """两对都在阈值内（记录的 1.52× / 1.43×）——``_gate_result`` 返回 0。"""
    measurements = _gate_measurements(
        **{
            "keyword.seekdb.100k-after-half-delete": 108.4,
            "keyword.seekdb.50k": 71.3,
            "hybrid.seekdb.100k-after-half-delete": 133.7,
            "hybrid.seekdb.50k": 93.5,
        }
    )
    assert BENCH_SCALE.tombstone_undetermined(measurements) == []
    baseline = BENCH_SCALE._load_baseline(required=True)
    assert baseline is not None
    assert BENCH_SCALE._gate_result(measurements, baseline) == 0


async def test_gate_result_refuses_a_drifted_keyset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """注册表多出一个基线没有的键——``_gate_result`` 在逐例比较之前就返回 1。"""
    measurements = _gate_measurements(
        **{
            "keyword.seekdb.100k-after-half-delete": 108.4,
            "keyword.seekdb.50k": 71.3,
            "hybrid.seekdb.100k-after-half-delete": 133.7,
            "hybrid.seekdb.50k": 93.5,
        }
    )
    baseline = BENCH_SCALE._load_baseline(required=True)
    assert baseline is not None
    monkeypatch.setattr(
        BENCH_SCALE, "_case_names", lambda: [*baseline, "ghost.case"]
    )
    assert BENCH_SCALE._gate_result(measurements, baseline) == 1


class _StubCursor:
    """按给定单行应答的游标替身（只实现预量核对用到的那一面）。"""

    def __init__(self, row: tuple[int, ...]) -> None:
        self._row = row

    async def __aenter__(self) -> _StubCursor:
        return self

    async def __aexit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        return None

    async def execute(self, _sql: str, _params: list[object]) -> None:
        return None

    async def fetchone(self) -> tuple[int, ...]:
        return self._row


class _StubConnection:
    """``async with`` 直接放行的连接替身，``cursor()`` 交出同一个游标替身。"""

    def __init__(self, cursor: _StubCursor) -> None:
        self._cursor = cursor

    async def __aenter__(self) -> _StubConnection:
        return self

    async def __aexit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        return None

    def cursor(self) -> _StubCursor:
        return self._cursor


class _StubPool:
    """``acquire()`` 交出替身连接的池替身。"""

    def __init__(self, row: tuple[int, ...]) -> None:
        self._connection = _StubConnection(_StubCursor(row))

    def acquire(self) -> _StubConnection:
        return self._connection


def _live_count_case() -> Any:
    """100k 规模的记忆用例登记（预量核对按它取期望行数）。"""
    return BENCH_SCALE.ScaleCase(
        name="memory_search.keyword.seekdb.100k",
        description="单测",
        dataset="memory.seekdb",
        scale="100k",
        mode="keyword",
    )


async def test_live_count_check_passes_on_the_registered_count() -> None:
    """活行数等于登记规模——预量核对放行。"""
    await BENCH_SCALE._assert_seekdb_live_count(
        _StubPool((100_000,)), 7, _live_count_case()
    )


async def test_live_count_check_names_the_case_on_a_mismatch() -> None:
    """活行数与登记规模不符（半删污染了缓存的 100k 条目）——点名用例与期望 / 实际。"""
    with pytest.raises(
        RuntimeError,
        match=r"memory_search\.keyword\.seekdb\.100k 量前活行数不符: 期望 100000 实际 50000",
    ):
        await BENCH_SCALE._assert_seekdb_live_count(
            _StubPool((50_000,)), 7, _live_count_case()
        )
