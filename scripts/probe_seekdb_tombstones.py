#!/usr/bin/env python3
"""T2 墓碑测量探针——四协议合一（exploratory / settled / horizon / dose）。

《任务书》``docs/plans/t2-seekdb-delete-tombstones.md`` §2 四跑测量的方法载体
（本脚本**不入门禁链**——由实现者在真容器上手工执行，测量可被重跑；任务书
的数以 /tmp 日志为载体、以本脚本为方法）。在真实 SeekDB 冒烟容器上，借
``scripts/bench_scale.py`` 自己的构造器（``_BenchContext``、
``_seed_memory_seekdb``、``_synthetic_vector``、守卫 ``_assert_bench_only_index``
与 ``_DELETE_CHUNK_ROWS`` 分块）与查询形态（keyword：``store.search(query,
None)``；hybrid / dense：固定种子的合成向量；``query="记忆"``、``limit=10``）
测全文索引墓碑的代价。

前提：本地容器已启动（镜像 ``oceanbase/seekdb:1.4.0-100000172026082615``，
本地 root 空密码）::

    docker start seekdb-smoke

运行方式（锁定，经后端 pixi 环境执行——其 activation 已注入
``PYTHONPATH=<backend>/src``）::

    cd backend && pixi run python ../scripts/probe_seekdb_tombstones.py --protocol exploratory

协议（对应任务书 §2.1–§2.4 的四跑）：

    - ``exploratory``：逐行删到 1% / 5% / 10% / 20% / 50%（生产形态，
      ``SeekDBStore.delete`` 单行语句），逐档量 + ``OPTIMIZE TABLE`` +
      新鲜对照 + 整表删空历史形态的分块 20% 对照（§2.1）；
    - ``settled``：新鲜 100k / 逐行删半 / 新鲜 50k 对照 / 分块删半四状态，
      每 30 秒采样、稳定值取末三次中位数（§2.2）；
    - ``horizon``：逐行删半后每 5 分钟采样至 40 分钟——引擎是否自行回收（§2.3）；
    - ``dose``：分块删到 ``--fraction``（缺省 90%）后采 3 分钟 + 新鲜对照
      2 分钟——近乎整表清空区间的高删除比例点（§2.4）。

旗标：``--rows``（缺省 100000）、``--fraction``（仅 dose 消费，缺省 0.9）、
``--out``（JSON 报告路径，缺省按协议落 ``/tmp/opencode/t2-probe/``）。只读
仓库；bench 上下文在 bench 专属守卫之下重建 ``ff_memory_index``，结束时删除
bench 人格。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from pathlib import Path
from typing import Any

#: 仓库根（本脚本位于 <repo>/scripts/）。
REPO = Path(__file__).resolve().parents[1]

#: bench 模块与其依赖（packages.harness）的导入路径补齐——bench_scale 自身
#: 只在 main() 内补路径，本脚本直接消费其内部构造器，须先行注入。
sys.path.insert(0, str(REPO / "backend" / "src"))
sys.path.insert(0, str(REPO / "scripts"))

import bench_scale as bs

#: 测量模式面（exploratory / settled / dose 三协议；horizon 只测 keyword / hybrid）。
MODES_ALL = ("keyword", "hybrid", "dense")

#: horizon 协议的模式面（回收观测只看受墓碑影响的两类检索）。
MODES_TOMBSTONE = ("keyword", "hybrid")

#: 逐行删除的累计档位（exploratory——生产形态的分剂量表）。
STEPS = (0.01, 0.05, 0.10, 0.20, 0.50)

#: 整表删空历史形态的分块删除比例（exploratory 的对照支——大批量删除的
#: 累积形态，历史记录见 docs/LEDGER.md）。
BULK_FRACTION = 0.20

#: exploratory 分块形态删除后的静置秒数（后台合并是否回收的短时观测）。
SETTLE_SECONDS = 90.0

#: exploratory 的预热轮数（首两次调用含缓存冷启动，不计入样本）。
WARMUP_RUNS = 2

#: exploratory 的取样轮数。
SAMPLES_N = 9

#: settled / horizon / dose 的采样间隔秒数。
INTERVAL = 30.0

#: horizon 的采样间隔秒数（5 分钟一采）。
HORIZON_INTERVAL = 300.0

#: horizon 的总采样时长秒数（40 分钟）。
HORIZON_SPAN = 2400.0

#: settled / horizon / dose 共用的删除比例（50%）。
FRACTION_HALF = 0.50

#: settled 各状态的采样时长秒数（新鲜 5 分钟、其余 3 分钟）。
SETTLED_SPANS: dict[str, float] = {
    "fresh_100k": 300.0,
    "per_row_50": 180.0,
    "control_50k": 180.0,
    "chunked_50": 180.0,
}

#: dose 删后状态的采样时长秒数。
DOSE_SPAN = 180.0

#: dose 对照状态的采样时长秒数。
DOSE_CONTROL_SPAN = 120.0

#: 实测容器镜像（任务书 §2 的事实源——报告里原样记录）。
IMAGE = "oceanbase/seekdb:1.4.0-100000172026082615"

#: JSON 报告缺省目录（/tmp 侧载体——日志与 json 同目录）。
DEFAULT_OUT_DIR = Path("/tmp/opencode/t2-probe")

#: 各协议的缺省报告文件名。
DEFAULT_OUT_NAMES: dict[str, str] = {
    "exploratory": "tombstones.json",
    "settled": "settling-100k.json",
    "horizon": "horizon-100k.json",
    "dose": "dose-90.json",
}


async def timed_exploratory(run: Any) -> tuple[float, float]:
    """exploratory 的采样（预热 2 + 取样 9，median / p95）。

    Args:
        run: 待测异步执行体。

    Returns:
        ``(median_ms, p95_ms)``。
    """
    for _ in range(WARMUP_RUNS):
        await run()
    samples: list[float] = []
    for _ in range(SAMPLES_N):
        started = time.perf_counter()
        await run()
        samples.append((time.perf_counter() - started) * 1000.0)
    return round(statistics.median(samples), 3), round(bs._percentile_ms(samples, 0.95), 3)


async def one_median(run: Any) -> float:
    """settled / horizon / dose 的单点中位数（预热 1 + 取样 5）。

    Args:
        run: 待测异步执行体。

    Returns:
        中位耗时毫秒。
    """
    await run()
    samples: list[float] = []
    for _ in range(5):
        started = time.perf_counter()
        await run()
        samples.append((time.perf_counter() - started) * 1000.0)
    return round(statistics.median(samples), 3)


async def measure(
    store: Any,
    persona_id: int,
    dim: int,
    modes: tuple[str, ...],
    *,
    with_p95: bool = False,
) -> dict[str, Any]:
    """按模式测量检索延迟（bench 的查询形态——合成向量只测索引 / IO）。

    Args:
        store: ``SeekDBStore`` 实例。
        persona_id: bench 人格主键。
        dim: 向量维度。
        modes: 待测模式序列。
        with_p95: True 时走 exploratory 采样并附带 p95（False = 单点中位数）。

    Returns:
        ``{模式: (median[, p95])}``（键序随 ``modes``）。
    """
    from packages.harness.memory.retrieval_models import (
        MemorySearchMode,
        MemorySearchQueryDTO,
    )

    vector = bs._synthetic_vector(random.Random(bs._SEED + 7), dim)
    results: dict[str, Any] = {}
    for mode in modes:
        query = MemorySearchQueryDTO(
            persona_id=persona_id, query="记忆", mode=MemorySearchMode(mode), limit=10
        )
        if mode == "keyword":

            async def run() -> None:
                await store.search(query, None)

        else:

            async def run() -> None:
                await store.search(query, vector)

        results[mode] = (
            await timed_exploratory(run) if with_p95 else await one_median(run)
        )
    return results


async def table_status(pool: Any) -> dict[str, int]:
    """读索引表的膨胀观测量（``SHOW TABLE STATUS`` 的四列）。

    Args:
        pool: SeekDB aiomysql 连接池。

    Returns:
        ``Rows`` / ``Data_length`` / ``Index_length`` / ``Data_free``（缺列省略）。
    """
    async with pool.acquire() as conn, conn.cursor() as cursor:
        await cursor.execute("SHOW TABLE STATUS LIKE 'ff_memory_index'")
        row = await cursor.fetchone()
        if row is None:
            return {}
        columns = [column[0] for column in (cursor.description or ())]
        record = dict(zip(columns, row, strict=False))
        keep = ("Rows", "Data_length", "Index_length", "Data_free")
        return {key: int(record[key]) for key in keep if record.get(key) is not None}


async def rebuild_guarded(pool: Any) -> Any:
    """bench 式整体重建（守卫 DROP 后由新 store 实例 ``ensure_schema`` 建表）。

    ``ensure_schema`` 是每实例一次的守卫——DROP 之后必须换新实例。

    Args:
        pool: SeekDB aiomysql 连接池。

    Returns:
        新建的 ``SeekDBStore`` 实例。
    """
    from packages.harness.memory.retrieval_models import SeekDBStoreConfig
    from packages.harness.memory.seekdb_store import SeekDBStore

    async with pool.acquire() as conn, conn.cursor() as cursor:
        await bs._assert_bench_only_index(cursor)
        await cursor.execute("DROP TABLE IF EXISTS ff_memory_index")
    store = SeekDBStore(SeekDBStoreConfig(), pool=pool)
    await store.ensure_schema()
    return store


async def seed_fresh(pool: Any, persona_id: int, rows: int, dim: int) -> Any:
    """重建 + 灌库 + 排空统计（新鲜对照状态的准备）。

    Args:
        pool: SeekDB aiomysql 连接池。
        persona_id: bench 人格主键。
        rows: 灌入行数。
        dim: 向量维度。

    Returns:
        就绪的 ``SeekDBStore`` 实例。
    """
    store = await rebuild_guarded(pool)
    t0 = time.perf_counter()
    await bs._seed_memory_seekdb(store, persona_id, rows, dim)
    await store.drain_statistics()
    print(f"[seed] rows={rows} in {time.perf_counter() - t0:.1f}s", flush=True)
    return store


async def chunked_delete(pool: Any, persona_id: int, count: int) -> int:
    """按 bench 的 1000 行分块删除低 id 段（整表删空历史的累积形态——对照支）。

    Args:
        pool: SeekDB aiomysql 连接池。
        persona_id: bench 人格主键。
        count: 计划删除的行数。

    Returns:
        实际分块数。
    """
    async with pool.acquire() as conn, conn.cursor() as cursor:
        await cursor.execute(
            "SELECT MIN(id), MAX(id) FROM ff_memory_index WHERE persona_id = %s",
            [persona_id],
        )
        bounds = await cursor.fetchone()
        if bounds is None or bounds[0] is None or bounds[1] is None:
            return 0
        low = int(bounds[0])
        end_all = low + count - 1
        chunks = 0
        while low <= end_all:
            end = min(low + bs._DELETE_CHUNK_ROWS - 1, end_all)
            await cursor.execute(
                "DELETE FROM ff_memory_index WHERE persona_id = %s AND id BETWEEN %s AND %s",
                [persona_id, low, end],
            )
            low = end + 1
            chunks += 1
        return chunks


async def sample_span(
    store: Any,
    persona_id: int,
    dim: int,
    modes: tuple[str, ...],
    span: float,
    report: dict[str, Any],
    state: str,
) -> dict[str, float]:
    """按间隔采样一段时间，稳定值取末三次采样的中位数（settled / dose 口径）。

    Args:
        store: ``SeekDBStore`` 实例。
        persona_id: bench 人格主键。
        dim: 向量维度。
        modes: 待测模式序列。
        span: 采样时长秒数（至少覆盖一次采样）。
        report: JSON 报告（状态样本与稳定值写入 ``report["states"][state]``）。
        state: 状态名。

    Returns:
        ``{模式: 稳定中位数毫秒}``。
    """
    samples: list[dict[str, float]] = []
    started = time.perf_counter()
    while True:
        elapsed = time.perf_counter() - started
        point = await measure(store, persona_id, dim, modes)
        point["t_s"] = round(elapsed, 1)
        samples.append(point)
        print(
            f"  [{state} t+{elapsed:.0f}s] "
            + " | ".join(f"{m}={point[m]:.1f}ms" for m in modes),
            flush=True,
        )
        if elapsed >= span:
            break
        await asyncio.sleep(INTERVAL)
    settled = {
        m: round(statistics.median([s[m] for s in samples[-3:]]), 3) for m in modes
    }
    report["states"][state] = {"samples": samples, "settled": settled}
    print(
        f"[{state}] settled "
        + " | ".join(f"{m}={settled[m]:.1f}ms" for m in modes)
        + f" | samples={len(samples)}",
        flush=True,
    )
    return settled


async def wait_seekdb(context: bs._BenchContext, attempts: int = 30) -> None:
    """等待 SeekDB 可达（容器冷启动重试——退出码仍 fail loud）。

    Args:
        context: bench 上下文。
        attempts: 最大尝试次数（每次间隔 2 秒）。
    """
    for attempt in range(1, attempts + 1):
        try:
            await context.require_seekdb()
            return
        except Exception:
            if attempt == attempts:
                raise
            await asyncio.sleep(2.0)


async def run_exploratory(args: argparse.Namespace) -> None:
    """exploratory 协议（任务书 §2.1 第一跑——逐行删档 + OPTIMIZE + 对照）。

    Args:
        args: 命令行参数（``rows`` / ``out``）。
    """
    from packages.harness.memory.retrieval_models import MemoryRefType

    rows = args.rows
    report: dict[str, object] = {"rows": rows, "image": IMAGE, "points": []}

    def record(
        state: str,
        deleted: int,
        remaining: int,
        results: dict[str, Any],
        status: dict[str, int],
        note: str = "",
    ) -> None:
        """记录一个测量点（JSON + 控制台行）。"""
        point = {
            "state": state,
            "deleted": deleted,
            "remaining": remaining,
            "status": status,
            "note": note,
            **{
                m: {"median_ms": v[0], "p95_ms": v[1]} for m, v in results.items()
            },
        }
        report["points"].append(point)
        print(
            f"[{state}] deleted={deleted} remaining={remaining} "
            + " | ".join(
                f"{m} median={v[0]:.1f}ms p95={v[1]:.1f}ms" for m, v in results.items()
            )
            + f" | status={status}"
            + (f" | {note}" if note else ""),
            flush=True,
        )

    async def point(store: Any, pool: Any, state: str, deleted: int, remaining: int, note: str = "") -> None:
        """排空统计后记录一个测量点。"""
        await store.drain_statistics()
        record(
            state,
            deleted,
            remaining,
            await measure(store, persona_id, dim, MODES_ALL, with_p95=True),
            await table_status(pool),
            note,
        )

    context = bs._BenchContext()
    started = time.perf_counter()
    try:
        await wait_seekdb(context)
        store, pool = await context._ensure_seekdb_memory()
        persona_id = await context._ensure_persona("seekdb")
        dim = context.vector_dim()

        store = await seed_fresh(pool, persona_id, rows, dim)
        await point(store, pool, "fresh 100%", 0, rows)

        deleted = 0
        previous_target = 0
        for fraction in STEPS:
            target = int(rows * fraction)
            t1 = time.perf_counter()
            for ref_id in range(previous_target + 1, target + 1):
                await store.delete(MemoryRefType.EPISODE, ref_id, persona_id)
            elapsed = time.perf_counter() - t1
            deleted = target
            await point(
                store,
                pool,
                f"per-row {fraction:.0%}",
                deleted,
                rows - deleted,
                note=f"{target - previous_target} single-row deletes in {elapsed:.1f}s",
            )
            previous_target = target

        async with pool.acquire() as conn, conn.cursor() as cursor:
            t2 = time.perf_counter()
            try:
                await cursor.execute("SET SESSION ob_query_timeout = 600000000")
                await cursor.execute("OPTIMIZE TABLE ff_memory_index")
                optimize_note = (
                    f"OPTIMIZE in {time.perf_counter() - t2:.1f}s -> "
                    f"{str(await cursor.fetchall())[:160]}"
                )
            except Exception as exc:
                optimize_note = (
                    f"OPTIMIZE failed after {time.perf_counter() - t2:.1f}s: "
                    f"{type(exc).__name__}: {str(exc)[:120]}"
                )
        print(f"[optimize] {optimize_note}", flush=True)
        await point(store, pool, "after optimize", deleted, rows - deleted, note=optimize_note)

        for fraction in STEPS:
            remaining = rows - int(rows * fraction)
            t4 = time.perf_counter()
            store = await seed_fresh(pool, persona_id, remaining, dim)
            await point(
                store,
                pool,
                f"control fresh {remaining}",
                0,
                remaining,
                note=f"rebuild + seed in {time.perf_counter() - t4:.1f}s",
            )

        store = await seed_fresh(pool, persona_id, rows, dim)
        bulk_target = int(rows * BULK_FRACTION)
        t3 = time.perf_counter()
        chunks = await chunked_delete(pool, persona_id, bulk_target)
        await point(
            store,
            pool,
            f"chunked {BULK_FRACTION:.0%} (R4-8 shape)",
            bulk_target,
            rows - bulk_target,
            note=f"{chunks} chunks of <=1000 rows in {time.perf_counter() - t3:.1f}s",
        )
        await asyncio.sleep(SETTLE_SECONDS)
        await point(
            store,
            pool,
            f"chunked {BULK_FRACTION:.0%} after {SETTLE_SECONDS:.0f}s",
            bulk_target,
            rows - bulk_target,
            note="settling wait",
        )
    finally:
        _write_report(args.out, report)
        await context.close()
        print(f"[done] total {time.perf_counter() - started:.1f}s | report {args.out}", flush=True)


async def run_settled(args: argparse.Namespace) -> None:
    """settled 协议（任务书 §2.2 第二跑——四状态带沉降采样）。"""
    rows = args.rows
    half = int(rows * FRACTION_HALF)
    report: dict[str, object] = {
        "rows": rows,
        "image": IMAGE,
        "interval_s": INTERVAL,
        "states": {},
    }
    from packages.harness.memory.retrieval_models import MemoryRefType

    context = bs._BenchContext()
    started = time.perf_counter()
    try:
        await wait_seekdb(context)
        _store, pool = await context._ensure_seekdb_memory()
        persona_id = await context._ensure_persona("seekdb")
        dim = context.vector_dim()

        store = await seed_fresh(pool, persona_id, rows, dim)
        fresh = await sample_span(
            store, persona_id, dim, MODES_ALL, SETTLED_SPANS["fresh_100k"], report, "fresh_100k"
        )

        t1 = time.perf_counter()
        for ref_id in range(1, half + 1):
            await store.delete(MemoryRefType.EPISODE, ref_id, persona_id)
        await store.drain_statistics()
        print(f"[per-row] {half} single-row deletes in {time.perf_counter() - t1:.1f}s", flush=True)
        per_row = await sample_span(
            store, persona_id, dim, MODES_ALL, SETTLED_SPANS["per_row_50"], report, "per_row_50"
        )

        store = await seed_fresh(pool, persona_id, rows - half, dim)
        control = await sample_span(
            store, persona_id, dim, MODES_ALL, SETTLED_SPANS["control_50k"], report, "control_50k"
        )

        store = await seed_fresh(pool, persona_id, rows, dim)
        t3 = time.perf_counter()
        await chunked_delete(pool, persona_id, half)
        await store.drain_statistics()
        print(f"[chunked] {half} rows in 1000-row chunks in {time.perf_counter() - t3:.1f}s", flush=True)
        chunked = await sample_span(
            store, persona_id, dim, MODES_ALL, SETTLED_SPANS["chunked_50"], report, "chunked_50"
        )

        print(
            "[settled summary] "
            + " | ".join(
                f"{m}: fresh100k={fresh[m]:.1f} per_row_50={per_row[m]:.1f} "
                f"control_50k={control[m]:.1f} chunked_50={chunked[m]:.1f}"
                for m in MODES_ALL
            ),
            flush=True,
        )
        print(
            "[ratios vs control_50k] "
            + " | ".join(
                f"{m}: per_row={per_row[m] / control[m]:.2f}x "
                f"chunked={chunked[m] / control[m]:.2f}x"
                for m in MODES_ALL
            ),
            flush=True,
        )
    finally:
        _write_report(args.out, report)
        await context.close()
        print(f"[done] total {time.perf_counter() - started:.1f}s | report {args.out}", flush=True)


async def run_horizon(args: argparse.Namespace) -> None:
    """horizon 协议（任务书 §2.3 第三跑——删半后 5 分钟一采至 40 分钟）。"""
    rows = args.rows
    half = int(rows * FRACTION_HALF)
    report: dict[str, object] = {
        "rows": rows,
        "image": IMAGE,
        "interval_s": HORIZON_INTERVAL,
        "samples": [],
    }
    from packages.harness.memory.retrieval_models import MemoryRefType

    context = bs._BenchContext()
    started = time.perf_counter()
    try:
        await wait_seekdb(context)
        _store, pool = await context._ensure_seekdb_memory()
        persona_id = await context._ensure_persona("seekdb")
        dim = context.vector_dim()

        store = await seed_fresh(pool, persona_id, rows, dim)
        t1 = time.perf_counter()
        for ref_id in range(1, half + 1):
            await store.delete(MemoryRefType.EPISODE, ref_id, persona_id)
        await store.drain_statistics()
        print(f"[per-row] {half} single-row deletes in {time.perf_counter() - t1:.1f}s", flush=True)

        while True:
            elapsed = time.perf_counter() - started
            sample = await measure(store, persona_id, dim, MODES_TOMBSTONE)
            sample["t_s"] = round(elapsed, 1)
            report["samples"].append(sample)
            print(
                f"[horizon t+{elapsed / 60:.1f}min] "
                + " | ".join(f"{m}={sample[m]:.1f}ms" for m in MODES_TOMBSTONE),
                flush=True,
            )
            if elapsed >= HORIZON_SPAN:
                break
            await asyncio.sleep(HORIZON_INTERVAL)
    finally:
        _write_report(args.out, report)
        await context.close()
        print(f"[done] total {time.perf_counter() - started:.1f}s | report {args.out}", flush=True)


async def run_dose(args: argparse.Namespace) -> None:
    """dose 协议（任务书 §2.4 第四跑——分块删到 ``--fraction`` + 新鲜对照）。"""
    rows = args.rows
    deleted = int(rows * args.fraction)
    remaining = rows - deleted
    tag = f"{int(round(args.fraction * 100))}"
    report: dict[str, object] = {
        "rows": rows,
        "fraction": args.fraction,
        "deleted": deleted,
        "remaining": remaining,
        "image": IMAGE,
        "interval_s": INTERVAL,
        "states": {},
    }
    context = bs._BenchContext()
    started = time.perf_counter()
    try:
        await wait_seekdb(context)
        _store, pool = await context._ensure_seekdb_memory()
        persona_id = await context._ensure_persona("seekdb")
        dim = context.vector_dim()

        store = await seed_fresh(pool, persona_id, rows, dim)
        t3 = time.perf_counter()
        chunks = await chunked_delete(pool, persona_id, deleted)
        await store.drain_statistics()
        print(
            f"[chunked] {deleted} rows in {chunks} chunks of <=1000 rows "
            f"in {time.perf_counter() - t3:.1f}s",
            flush=True,
        )
        dose = await sample_span(
            store, persona_id, dim, MODES_ALL, DOSE_SPAN, report, f"chunked_{tag}pct"
        )

        store = await seed_fresh(pool, persona_id, remaining, dim)
        control = await sample_span(
            store,
            persona_id,
            dim,
            MODES_ALL,
            DOSE_CONTROL_SPAN,
            report,
            f"control_fresh_{remaining}",
        )

        print(
            "[settled summary] "
            + " | ".join(
                f"{m}: after_{tag}pct_delete={dose[m]:.1f} "
                f"control_fresh_{remaining}={control[m]:.1f}"
                for m in MODES_ALL
            ),
            flush=True,
        )
        print(
            "[ratios vs control] "
            + " | ".join(f"{m}: {dose[m] / control[m]:.2f}x" for m in MODES_ALL),
            flush=True,
        )
    finally:
        _write_report(args.out, report)
        await context.close()
        print(f"[done] total {time.perf_counter() - started:.1f}s | report {args.out}", flush=True)


def _write_report(out: Path, report: dict[str, object]) -> None:
    """写出 JSON 报告（父目录缺则建）。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """CLI 入口（四协议互斥选择）。"""
    parser = argparse.ArgumentParser(
        description="T2 墓碑测量探针（exploratory / settled / horizon / dose）"
    )
    parser.add_argument(
        "--protocol",
        choices=sorted(DEFAULT_OUT_NAMES),
        required=True,
        help="测量协议（对应任务书 §2.1–§2.4 的四跑）",
    )
    parser.add_argument("--rows", type=int, default=100_000, help="灌入行数（缺省 100000）")
    parser.add_argument(
        "--fraction", type=float, default=0.9, help="删除比例（仅 dose 消费，缺省 0.9）"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="JSON 报告路径（缺省 /tmp/opencode/t2-probe/<协议>.json）",
    )
    args = parser.parse_args(argv)
    if args.out is None:
        args.out = DEFAULT_OUT_DIR / DEFAULT_OUT_NAMES[args.protocol]
    runners = {
        "exploratory": run_exploratory,
        "settled": run_settled,
        "horizon": run_horizon,
        "dose": run_dose,
    }
    asyncio.run(runners[args.protocol](args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
