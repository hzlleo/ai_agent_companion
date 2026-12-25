"""删半助手（``_halve_seekdb_memory`` / 区间分块删除）在真实引擎上的确定性断言。

链路：``warm_up`` 建表 → 灌 40 行（ref_id 连续）→ 区间助手删掉 id 低半段 →
活行数与最小 id 的两条确定性断言通过（COUNT = 一半、``MIN(id) = mid + 1``）→
错位形态：只删四分之一后再断言期望一半 → 活行数断言抛 ``RuntimeError``（同
一断言在正确期望下放行）→ 清空收尾。

在此闭环：删半比例或区间错位在断言上立即可见，不靠时序门。

连接形态：断言助手吃「``acquire()`` → 异步 CM 连接」的池形态，测试自建一个
``aiomysql`` 池传入（不触碰 ``SeekDBStore`` 的私有池）；store 自持池仅用于
``warm_up`` / ``upsert`` / ``refresh_statistics``。行数取 40（几十行量级）——
断言只看 COUNT / ``MIN(id)``，与规模无关；1000 行分块上限在 40 行上单块完成。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import aiomysql
import pytest

from packages.harness.memory.retrieval_models import (
    MemoryIndexEntryDTO,
    SeekDBStoreConfig,
)
from packages.harness.memory.seekdb_store import SeekDBStore
from tests.integration_seekdb import support
from tests.integration_seekdb.support import SeekDbTestTarget

pytestmark = [pytest.mark.seekdb]

#: 仓库根（本文件位于 <repo>/backend/src/tests/integration_seekdb/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 脚本目录（bench 助手的物理位置）。
SCRIPTS_ROOT = REPO_ROOT / "scripts"

#: 测试人格主键（索引表无外键约束——显式隔离谓词用）。
_PERSONA_ID = 7

#: 灌入行数（几十行量级——断言只看 COUNT / MIN(id)）。
_ROW_COUNT = 40


def _load_bench_scale() -> Any:
    """从仓库 ``scripts/`` 加载 bench 模块（删半助手的事实源）。

    Returns:
        已执行完成的 ``bench_scale`` 模块对象。

    Raises:
        RuntimeError: 无法构造 loader。
    """
    path = SCRIPTS_ROOT / "bench_scale.py"
    spec = importlib.util.spec_from_file_location(
        "integration_seekdb_bench_scale", path
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["integration_seekdb_bench_scale"] = module
    spec.loader.exec_module(module)
    return module


#: 被测 bench 模块（区间删除 / 删半 / 断言助手）。
BENCH_SCALE = _load_bench_scale()


async def _seed_rows(store: SeekDBStore, count: int) -> None:
    """灌入 ref_id 连续的索引行（4 维固定向量——对齐测试存储配置）。

    Args:
        store: SeekDB 存储实例。
        count: 行数（ref_id = 1..count）。
    """
    vector = [0.1, 0.2, 0.3, 0.4]
    entries = [
        MemoryIndexEntryDTO.model_validate(
            {
                "persona_id": _PERSONA_ID,
                "ref_type": "episode",
                "ref_id": index,
                "kind": "chat",
                "provenance": "owner",
                "ts_ms": 1_700_000_000_000 + index,
                "content": f"删半确定性断言第 {index} 条",
            }
        )
        for index in range(1, count + 1)
    ]
    await store.upsert(entries, [vector] * count)


async def _read_live(target: SeekDbTestTarget) -> tuple[int, int | None]:
    """读索引表的（活行数, 最小 id）。

    Args:
        target: scratch 库目标。

    Returns:
        ``(COUNT, MIN(id))``——表空时 ``MIN(id)`` 为 None。
    """
    conn = await support.connect_scratch(target)
    try:
        async with conn.cursor() as cursor:
            await cursor.execute(
                "SELECT COUNT(*), MIN(id) FROM ff_memory_index WHERE persona_id = %s",
                [_PERSONA_ID],
            )
            row = await cursor.fetchone()
    finally:
        conn.close()
    assert row is not None
    return int(row[0]), (int(row[1]) if row[1] is not None else None)


async def _clear_rows(target: SeekDbTestTarget) -> None:
    """清空索引表行（scratch 库模块级重建前的收尾）。

    Args:
        target: scratch 库目标。
    """
    conn = await support.connect_scratch(target)
    try:
        async with conn.cursor() as cursor:
            await cursor.execute("DELETE FROM ff_memory_index")
    finally:
        conn.close()


async def _read_bounds(target: SeekDbTestTarget) -> tuple[int, int]:
    """读 bench 人格在索引表的 id 区间界（删除范围的输入）。

    Args:
        target: scratch 库目标。

    Returns:
        ``(MIN(id), MAX(id))``。
    """
    conn = await support.connect_scratch(target)
    try:
        async with conn.cursor() as cursor:
            await cursor.execute(
                "SELECT MIN(id), MAX(id) FROM ff_memory_index WHERE persona_id = %s",
                [_PERSONA_ID],
            )
            row = await cursor.fetchone()
    finally:
        conn.close()
    assert row is not None and row[0] is not None and row[1] is not None
    return int(row[0]), int(row[1])


async def test_half_delete_lands_exact_half_and_min_id(
    seekdb_scratch: SeekDbTestTarget,
) -> None:
    """删半助手落在恰好一半活行且 ``MIN(id) = mid + 1``；错位区间使断言变红。

    Args:
        seekdb_scratch: scratch 库目标（空库起步——索引表由 ``warm_up`` 建表）。
    """
    store = SeekDBStore(
        SeekDBStoreConfig(
            host=seekdb_scratch.host,
            port=seekdb_scratch.port,
            user=seekdb_scratch.user,
            password_env="SEEKDB_TEST_PASSWORD",
            database=seekdb_scratch.database,
            vector_dim=4,
        )
    )
    pool = await aiomysql.create_pool(
        host=seekdb_scratch.host,
        port=seekdb_scratch.port,
        user=seekdb_scratch.user,
        password=seekdb_scratch.password,
        db=seekdb_scratch.database,
        autocommit=True,
    )
    try:
        await store.warm_up()
        await _seed_rows(store, _ROW_COUNT)

        # 正确形态：删低半段 → 恰好一半活行、最小 id 越过删除区间上界。
        await BENCH_SCALE._halve_seekdb_memory(pool, _PERSONA_ID, _ROW_COUNT // 2)
        live, min_id = await _read_live(seekdb_scratch)
        mid = _ROW_COUNT // 2
        assert live == _ROW_COUNT // 2
        assert min_id == mid + 1

        # 错位形态：区间助手只删四分之一 → 期望一半的活行数断言抛 RuntimeError。
        await _clear_rows(seekdb_scratch)
        await _seed_rows(store, _ROW_COUNT)
        low, high = await _read_bounds(seekdb_scratch)
        quarter_end = low + (high - low + 1) // 4 - 1
        async with pool.acquire() as conn, conn.cursor() as cursor:
            await BENCH_SCALE._delete_seekdb_memory_range(
                cursor, _PERSONA_ID, low, quarter_end
            )
        with pytest.raises(RuntimeError, match="活行数不符"):
            await BENCH_SCALE._assert_seekdb_half_deleted(
                pool, _PERSONA_ID, _ROW_COUNT // 2, mid + 1
            )
        # 同一断言在正确期望（四分之一已删）下放行——断言本身无罪。
        await BENCH_SCALE._assert_seekdb_half_deleted(
            pool,
            _PERSONA_ID,
            _ROW_COUNT - (quarter_end - low + 1),
            quarter_end + 1,
        )
        await _clear_rows(seekdb_scratch)
        await store.refresh_statistics()
    finally:
        pool.close()
        await pool.wait_closed()
        await store.close()
