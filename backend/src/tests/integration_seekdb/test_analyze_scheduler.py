"""写路径统计刷新在真实引擎上的可观测性（SeekDBStore 生产路径）。

链路：``warm_up``（建表 + 空表统计刷新）→ 灌 1 500 行（低于阈值，统计仍为
0）→ 再灌 1 500 行跨过阈值 → 排空后台刷新任务 → ``SHOW TABLE STATUS`` 的
``Rows`` 变为可观测行数 → dense 检索可用 → 清理。

判别点：空表 ``Rows == 0`` 不能区分「没有行」与「没有统计」；灌入非空数据
后仍读回 ``0`` 才证明统计未刷新（本镜像的 ``INSERT`` 不自动更新统计），
跨阈值后才变为真实行数。断言只读 ``SHOW TABLE STATUS.Rows``——该镜像
``SHOW INDEX.CARDINALITY`` 恒为 ``None``，``EXPLAIN.EST.ROWS`` 是外推估计。

向量索引前提：被排空的统计刷新成功结束时已在 ANALYZE 之后执行过引擎索引
管理器调用——刷新调用前已提交的行在 drain 返回后即可向量检索，dense 检索据此
成立的是引擎契约（向量索引异步维护，该调用是文档化的立即可见手段）；最后
两批是在刷新运行期间写入的，不在该调用覆盖面内，由引擎自身的异步管道补齐。
"""

from __future__ import annotations

import pytest

from packages.harness.memory.retrieval_models import (
    MemoryIndexEntryDTO,
    MemorySearchMode,
    MemorySearchQueryDTO,
    SeekDBStoreConfig,
)
from packages.harness.memory.seekdb_store import SeekDBStore
from tests.integration_seekdb import support
from tests.integration_seekdb.support import SeekDbTestTarget

pytestmark = [pytest.mark.seekdb]

#: 测试人格主键（索引表无外键约束——显式隔离谓词用）。
_PERSONA_ID = 7

#: 灌库批量（与生产索引管道的批量形态一致）。
_BATCH = 500


def _entries(start: int, count: int) -> list[MemoryIndexEntryDTO]:
    """构造连续引用的索引条目（正文 / 时间戳确定，便于复跑比较）。

    Args:
        start: 起始引用主键。
        count: 条目数。

    Returns:
        索引条目列表（persona / 类型 / 信任度固定，ref_id 递增）。
    """
    return [
        MemoryIndexEntryDTO.model_validate(
            {
                "persona_id": _PERSONA_ID,
                "ref_type": "episode",
                "ref_id": index,
                "kind": "chat",
                "provenance": "owner",
                "ts_ms": 1_700_000_000_000 + index,
                "content": f"统计刷新判别切片第 {index} 条",
            }
        )
        for index in range(start, start + count)
    ]


async def _seed(store: SeekDBStore, start: int, count: int) -> None:
    """按批量向索引表写入条目（4 维固定向量——对齐测试存储配置）。

    Args:
        store: SeekDB 存储实例。
        start: 起始引用主键。
        count: 条目总数。
    """
    vector = [0.1, 0.2, 0.3, 0.4]
    for offset in range(0, count, _BATCH):
        batch_count = min(_BATCH, count - offset)
        entries = _entries(start + offset, batch_count)
        await store.upsert(entries, [vector] * batch_count)


async def _read_statistics_rows(target: SeekDbTestTarget) -> int:
    """读取索引表统计行数（``SHOW TABLE STATUS`` 的 ``Rows`` 列）。

    Args:
        target: scratch 库目标。

    Returns:
        统计估计行数（零统计 / 空表为 0）。
    """
    conn = await support.connect_scratch(target)
    try:
        async with conn.cursor() as cursor:
            await cursor.execute("SHOW TABLE STATUS LIKE 'ff_memory_index'")
            row = await cursor.fetchone()
            description = cursor.description or ()
    finally:
        conn.close()
    columns = [str(column[0]).lower() for column in description]
    assert row is not None
    assert "rows" in columns
    return int(row[columns.index("rows")] or 0)


async def _delete_all_rows(target: SeekDbTestTarget) -> None:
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


async def test_write_path_refresh_makes_statistics_observable(
    seekdb_scratch: SeekDbTestTarget,
) -> None:
    """灌库跨阈值后统计可观测（写入路径自动刷新，无需手工 ANALYZE）。

    被排空的刷新成功结束时已同时刷新向量索引——刷新调用前已提交的行在 drain
    返回后即可向量检索（引擎契约，非测试内重试或轮询的成果）；刷新运行期间
    写入的最后两批不在该调用覆盖面内，不影响其检索面。

    Args:
        seekdb_scratch: scratch 库目标（空库起步——索引表由 warm_up 建表）。
    """
    store = SeekDBStore(
        SeekDBStoreConfig(
            host=seekdb_scratch.host,
            port=seekdb_scratch.port,
            user=seekdb_scratch.user,
            password_env="SEEKDB_TEST_PASSWORD",
            database=seekdb_scratch.database,
            vector_dim=4,
            analyze_row_threshold=2000,
        )
    )
    try:
        await store.warm_up()
        assert await _read_statistics_rows(seekdb_scratch) == 0

        await _seed(store, 1, 1500)
        assert await _read_statistics_rows(seekdb_scratch) == 0

        await _seed(store, 1501, 1500)
        await store.drain_statistics()
        assert await _read_statistics_rows(seekdb_scratch) >= 2000

        query = MemorySearchQueryDTO.model_validate(
            {
                "persona_id": _PERSONA_ID,
                "query": "统计刷新",
                "mode": MemorySearchMode.DENSE,
                "limit": 5,
            }
        )
        results = await store.search(query, [0.1, 0.2, 0.3, 0.4])
        assert results

        await _delete_all_rows(seekdb_scratch)
        await store.refresh_statistics()
    finally:
        await store.close()
