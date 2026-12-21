"""bench_scale 墓碑比值门——同轮跨用例纯函数与交付自检（不连库）。

覆盖面：

    - ``tombstone_ratio_violations``：未超阈值 → 无违规；超阈值（删半后中位数
      为同轮新鲜 50k 的 2.01 倍）→ 恰一条违规行（点名模式与比值）；对照缺成员
      （无 50k 测量或 ``median_ms`` 为 None）→ 违规为空且中位数对为 ``None``
      （门禁层据此打印「比值未判定」——不判红也不算过）；
    - keyword 与 hybrid 各自成对判定，互不混淆；
    - ``_self_check``：对交付注册表与基线键集返回 0（只读注册表与基线文件，
      不连库、不跑计时）。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载并注册到 ``sys.modules``（与
``test_perf_scripts`` 同模式），路径由本文件位置推导——不依赖 ``chdir``、
不触网、不建库、不等待。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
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

#: 墓碑比值门阈值（实测刚删完 1.52× / 1.43×；放置后的 2.0× 平台非其对象）。
TOMBSTONE_RATIO_MAX = BENCH_SCALE._TOMBSTONE_RATIO_MAX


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
    assert TOMBSTONE_RATIO_MAX == 2.0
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
