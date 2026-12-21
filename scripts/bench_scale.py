#!/usr/bin/env python3
"""规模基准（bench scale）——真 SeekDB + 真 SQLite 上的长会话与万级记忆耗时基线。

用途：为两处规模化读取面建立**可重复、可回归**的耗时基线：

    - 长会话恢复（``ChatService.resume_session``——只回放窗口内的历史）；
    - 万级记忆检索（``MemoryStore.search`` 的 keyword / dense / hybrid 三模式，
      含 SQLite 回退存储对照）。

与 ``bench_core.py`` 的差异（测量边界必须先读）：

    - ``bench_core`` 是纯函数微基准，不碰数据库；``bench_scale`` **需要真引擎**：
      SeekDB 面前置本地容器 ``docker start seekdb-smoke``（root 空密码），容器
      不可达时 **fail loud 退出非 0**（与 ``tests-seekdb`` 同口径，不静默跳过，
      提示信息指明启动命令）。SQLite 面用临时库（进程内 ``tempfile`` 目录），
      不需要容器。
    - 绝对耗时跨机无意义：同一份源码在共享 CI、容器 CPU 限流、笔记本省电
      模式下的数字可以相差数倍，只以同机复跑为准。``max_ratio`` 默认 3.0
      （比 ``bench_core`` 的 10.0 严——数据库路径噪声小于纯函数但仍存在）。
    - 合成向量是固定种子高斯噪声归一化，**不反映召回质量**——只用于让向量
      索引 / IO 路径真实执行；dense / hybrid 的分数没有语义。

模式（互斥）：

    - 默认（无旗标）：测量并报告，写出 JSON + Markdown 证据，恒 exit 0；
    - ``--gate``：任何用例 median 超过基线 median × ``max_ratio`` 即红，打印
      实测 / 基线比值；注册表与基线键集不一致同样红（防静默漏测）；另设墓碑
      比值门——``100k-after-half-delete`` 两例与同轮新鲜 50k 比，中位数超过
      ``_TOMBSTONE_RATIO_MAX``（2.0）倍即红（对照缺成员记「比值未判定」、同样红）。
    - ``--update``：按本轮测量重建基线（人工评审后提交）；
    - ``--self-check``：只校验注册表与基线键集合双向一致，不连库、不跑计时
      （供门禁链快速校验基线完整性）。

合成数据与清理：

    - 会话：user / assistant 交替，正文取自固定词表按种子生成 40-80 字，
      元数据带一个固定键，让 ``_message_dto`` 的 ``meta`` 归一真跑；
    - 记忆：``MemoryIndexEntryDTO`` 按 ``episode_to_index_entry`` 的条目形态
      构造，向量维度取自 ``SeekDBStoreConfig.vector_dim``（不硬编码），
      ``upsert`` 每批 500 条，灌库耗时不计入用例；
    - 每个规模点在灌数前按 bench 人格清理既有行，脚本结束删除该人格
      （含 SeekDB 原始索引表与回退表），不残留跨规模数据；SeekDB 索引表在
      本轮开始前整体重建，避免上一轮大批量删除留下的全文索引（keyword /
      hybrid 路径）墓碑拖慢本轮首批检索（同一轮内各规模点的墓碑分布对复跑
      一致，门禁比值可比）。
      灌库后等待存储自身触发的统计刷新任务排空（``drain_statistics``，
      不计时）——生产写路径在累计变更行达到阈值时自动刷新统计，基准不手工
      执行 ANALYZE。50k 记忆点是统计退化的回归守卫：移除写路径刷新后该点
      dense 延迟会超出基线倍率。
      两条接受行为：清理用原始 ``DELETE``（不经 ``store.delete``），因此不
      计入写路径计数、也不触发刷新；自动 ANALYZE 与灌库并发进行（单飞，
      100k 规模约十次调用），落在不计时的灌库阶段。写路径变更计数跨规模点
      累积，进入下一规模点时带低于阈值的余量（非从零）。

基线文件 ``scripts/.scale_baseline.json`` 记录每用例的 median / p95 毫秒、
峰值内存与 ``max_ratio``。证据文件写入 ``docs/evidence/scale/``（被
``.gitignore`` 覆盖，不入仓）。

用法::

    cd backend && pixi run bench-scale
    cd backend && pixi run bench-scale --self-check
    cd backend && pixi run bench-scale --gate
    cd backend && pixi run bench-scale --update

Exit:
    0 = 报告 / 门禁通过 / 自检通过 / 基线更新成功；
    1 = 门禁超限或自检键集不一致；
    2 = 参数错误、基线缺失或损坏、SeekDB 不可达、索引表含非 bench 数据（拒绝重建）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import os
import random
import statistics
import sys
import tempfile
import time
import tracemalloc
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

#: 仓库根（本脚本位于 <repo>/scripts/）。
REPO_ROOT = Path(__file__).resolve().parents[1]

#: 后端源码根（直接执行本脚本时补齐导入路径；pixi 任务已注入 PYTHONPATH）。
BACKEND_SRC = REPO_ROOT / "backend" / "src"

#: 基线文件（与其它棘轮基线同目录，随仓库提交）。
BASELINE_PATH = Path(__file__).resolve().parent / ".scale_baseline.json"

#: 证据输出目录（整目录被 .gitignore 覆盖——本地产物不入仓）。
EVIDENCE_DIR = REPO_ROOT / "docs" / "evidence" / "scale"

#: 基线 schema 版本（口径变化时递增）。
_BASELINE_VERSION = 1

#: 环境容忍倍率：实测中位数超过基线该倍数才判回归。
MAX_RATIO = 3.0

#: 墓碑比值门阈值：同轮 ``100k-after-half-delete`` 的 median 超过同轮新鲜 50k
#: 的该倍数即红（实测刚删完 1.52× / 1.43×——只钉刚删完的状态；放置后 9–34
#: 分钟的 2.0× 平台与引擎回收不是它的对象，见 T2 任务书）。
_TOMBSTONE_RATIO_MAX = 2.0

#: 预热轮数（首发调用含连接 / 缓存冷启动，不计入样本）。
_WARMUP = 1

#: 取样轮数（每轮单次操作——数据库路径单次调用即有可观耗时）。
_SAMPLES = 5

#: 全部合成数据的固定种子。
_SEED = 20261130

#: bench 人格注册名（每个真引擎库内一份；结束删除）。
_PERSONA_NAME = "scale-bench"

#: bench 合成记忆行统一携带的 content 前缀（重建守卫据此区分真实数据）。
_BENCH_CONTENT_PREFIX = "记忆片段："

#: 合成数据批量写入大小。
_BATCH = 500

#: 单块删除的 id 区间行数上限（整表一次删除会触发服务端语句超时）。
_DELETE_CHUNK_ROWS = 1000

#: SQLite 回退存储单次检索超时秒数（超时即记「超时」并跳过该用例）。
_SQLITE_TIMEOUT_SECONDS = 30.0

#: 真实嵌入器（Ollama）地址与模型名。
_OLLAMA_BASE = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
_OLLAMA_MODEL = "bge-m3"

#: 本脚本日志（清理失败等非致命路径需要可观测）。
_LOGGER = logging.getLogger("bench_scale")

#: 会话规模点 → 回合数（每回合一对 user / assistant 消息）。
_RESUME_TURNS: dict[str, int] = {"1k": 1000, "10k": 10000}

#: 记忆规模点 → 条目数（``100k-after-half-delete`` 为删半后的**活行数**——
#: 灌库仍按 ``100k`` 灌满，低半段由 ``_halve_seekdb_memory`` 删除）。
_MEMORY_COUNTS: dict[str, int] = {
    "1k": 1000,
    "10k": 10000,
    "50k": 50000,
    "100k": 100000,
    "100k-after-half-delete": 50000,
}

#: 合成正文词表（固定顺序；`random.Random` 按种子选取）。
_VOCAB = (
    "清晨",
    "窗边",
    "热茶",
    "旧照片",
    "雨声",
    "笑闹",
    "长街",
    "晚风",
    "信笺",
    "温柔",
    "仓促",
    "安静",
    "远行",
    "记忆",
    "拥抱",
    "目光",
    "书页",
    "烟火",
    "四季",
    "归途",
)


@dataclass(frozen=True)
class ScaleCase:
    """单个规模用例登记。

    Attributes:
        name: 用例唯一标识（基线键 / 报告行标识，含规模点后缀）。
        description: 用例说明（测量面 + 合成规模）。
        dataset: 数据面标识（``resume.sqlite`` / ``resume.seekdb`` /
            ``memory.sqlite`` / ``memory.seekdb`` / ``embedder``）。
        scale: 规模点标签（``1k`` / ``10k`` / ``100k`` / ``single``）。
        mode: 检索模式（记忆检索用例专用；其余为 None）。
        timeout_s: 单次执行超时秒数（None = 不设超时）。
    """

    name: str
    description: str
    dataset: str
    scale: str
    mode: str | None = None
    timeout_s: float | None = None


@dataclass(frozen=True)
class ScaleMeasurement:
    """单用例测量结果（报告、证据与基线写入的中间形态）。

    Attributes:
        name: 用例标识。
        description: 用例说明。
        scale: 规模点标签。
        median_ms: 中位耗时毫秒（None = 未测 / 超时 / 依赖未就绪）。
        p95_ms: 95 分位耗时毫秒（None 语义同上）。
        peak_rss_mb: 采样期 Python 追踪峰值内存（MiB；None 语义同上）。
        samples: 实际纳入统计的样本数。
        note: 非测量结果说明（超时 / 模型未就绪等）。
    """

    name: str
    description: str
    scale: str
    median_ms: float | None
    p95_ms: float | None
    peak_rss_mb: float | None
    samples: int
    note: str | None = None


class _SeekDbUnavailable(RuntimeError):
    """SeekDB 真引擎不可达（fail loud——不静默跳过）。"""


class _BenchDataConflict(RuntimeError):
    """检索索引表含非 bench 数据（拒绝整体重建）。"""


#: MySQL「表不存在」错误码：1146 = ER_NO_SUCH_TABLE，1051 = ER_BAD_TABLE_ERROR。
_MISSING_TABLE_ERROR_CODES = frozenset({1051, 1146})


def _mysql_error_code(error: BaseException) -> int | None:
    """提取数据库驱动异常携带的 MySQL 错误码。

    Args:
        error: 驱动抛出的异常。

    Returns:
        首个参数为整数时返回该错误码，否则返回 None。
    """
    args = getattr(error, "args", ())
    if args and isinstance(args[0], int):
        return args[0]
    return None


def _terminal_hint() -> str:
    """返回 SeekDB 不可达时的本地启动与检查提示。

    Returns:
        多行提示文本（容器启动命令 + 端口检查）。
    """
    config = _seekdb_config()
    return (
        "SeekDB 真引擎不可达，规模基准不静默跳过。\n"
        "本地启动容器（root 空密码）：\n"
        "    docker start seekdb-smoke\n"
        "或首次创建：\n"
        "    docker run -d --name seekdb-smoke -p 2881:2881 "
        "oceanbase/seekdb:1.4.0-100000172026082615\n"
        f"当前连接目标：{config.host}:{config.port}/{config.database}"
    )


def _seekdb_config() -> Any:
    """构造 SeekDB 存储配置（连接与向量维度的事实源）。

    Returns:
        ``SeekDBStoreConfig`` 实例（字段取模型声明的默认值）。
    """
    from packages.harness.memory.retrieval_models import SeekDBStoreConfig

    return SeekDBStoreConfig()


def _register_orm_models() -> tuple[type[Any], ...]:
    """导入全部域 ORM / 服务模块以把表注册进 ``Base.metadata``。

    建表前必须先注册：SQLite 临时库与 SeekDB 权威库都经
    ``Base.metadata.create_all`` 落表，缺注册会得到空库。

    Returns:
        已导入模型 / 服务类元组（仅用于保证导入不被静态检查判为未使用）。
    """
    from packages.harness.memory.orm import ChatMessageRow, ChatSessionRow
    from packages.harness.memory.sqlite_store import MemoryIndexLiteRow
    from packages.harness.persona.service import PersonaService

    return (ChatMessageRow, ChatSessionRow, MemoryIndexLiteRow, PersonaService)


def _mysql_url(config: Any) -> str:
    """把 SeekDB 存储配置拼成 SQLAlchemy MySQL 线协议 URL。

    Args:
        config: ``SeekDBStoreConfig`` 实例。

    Returns:
        ``mysql+aiomysql`` 方言 URL（密码经 URL 转义）。
    """
    password = os.environ.get(config.password_env, "")
    return (
        f"mysql+aiomysql://{quote_plus(config.user)}:{quote_plus(password)}"
        f"@{config.host}:{config.port}/{config.database}?charset=utf8mb4"
    )


def _synthetic_text(rng: random.Random, minimum: int, maximum: int) -> str:
    """按种子从固定词表拼接一段正文。

    Args:
        rng: 固定种子随机源。
        minimum: 目标最短字符数。
        maximum: 目标最长字符数（超出截断）。

    Returns:
        长度落在 ``[minimum, maximum]`` 内的合成正文。
    """
    parts: list[str] = []
    size = 0
    while size < minimum:
        word = rng.choice(_VOCAB)
        parts.append(word)
        size += len(word)
    return "".join(parts)[:maximum]


def _synthetic_vector(rng: random.Random, dim: int) -> list[float]:
    """生成归一化高斯噪声向量（只测索引 / IO，不反映召回质量）。

    Args:
        rng: 固定种子随机源。
        dim: 向量维度。

    Returns:
        单位长度的浮点向量（长度 = ``dim``）。
    """
    raw = [rng.gauss(0.0, 1.0) for _ in range(dim)]
    norm = math.sqrt(sum(value * value for value in raw)) or 1.0
    return [value / norm for value in raw]


def _build_cases() -> tuple[ScaleCase, ...]:
    """构造规模用例注册表（顺序即报告顺序）。

    顺序按规模点分组：同一规模点的数据面相邻，复用缓存的数据集；进入下一
    规模点前的清理会移除上一规模点的行，故只允许单向前进。

    Returns:
        用例登记元组。
    """
    cases: list[ScaleCase] = []
    for scale in ("1k", "10k"):
        turns = _RESUME_TURNS[scale]
        messages = turns * 2
        cases.append(
            ScaleCase(
                name=f"resume_session.sqlite.{scale}",
                description=f"长会话恢复（SQLite / {turns} 回合 = {messages} 行）",
                dataset="resume.sqlite",
                scale=scale,
            )
        )
        cases.append(
            ScaleCase(
                name=f"resume_session.seekdb.{scale}",
                description=f"长会话恢复（SeekDB 权威库 / {turns} 回合 = {messages} 行）",
                dataset="resume.seekdb",
                scale=scale,
            )
        )
        for mode in ("keyword", "dense", "hybrid"):
            cases.append(
                ScaleCase(
                    name=f"memory_search.{mode}.seekdb.{scale}",
                    description=f"记忆检索 {mode}（SeekDB / {_MEMORY_COUNTS[scale]} 条）",
                    dataset="memory.seekdb",
                    scale=scale,
                    mode=mode,
                )
            )
        cases.append(
            ScaleCase(
                name=f"memory_search.keyword.sqlite.{scale}",
                description=f"记忆检索 keyword（SQLite 回退 / {_MEMORY_COUNTS[scale]} 条）",
                dataset="memory.sqlite",
                scale=scale,
                mode="keyword",
            )
        )
    for mode in ("keyword", "dense", "hybrid"):
        cases.append(
            ScaleCase(
                name=f"memory_search.{mode}.seekdb.50k",
                description=f"记忆检索 {mode}（SeekDB / {_MEMORY_COUNTS['50k']} 条）",
                dataset="memory.seekdb",
                scale="50k",
                mode=mode,
            )
        )
    for mode in ("keyword", "dense", "hybrid"):
        cases.append(
            ScaleCase(
                name=f"memory_search.{mode}.seekdb.100k",
                description=f"记忆检索 {mode}（SeekDB / {_MEMORY_COUNTS['100k']} 条）",
                dataset="memory.seekdb",
                scale="100k",
                mode=mode,
            )
        )
    #: 墓碑代价用例的记录比值（T2 四跑实测——写进用例说明便于复核）。
    _tombstone_record_ratios = {"keyword": "1.52×", "hybrid": "1.43×"}
    for mode in ("keyword", "hybrid"):
        cases.append(
            ScaleCase(
                name=f"memory_search.{mode}.seekdb.100k-after-half-delete",
                description=(
                    f"记忆检索 {mode}（SeekDB / 守卫下重建后灌 "
                    f"{_MEMORY_COUNTS['100k']} 条删低半段，"
                    f"活行 {_MEMORY_COUNTS['100k-after-half-delete']} 条）——只钉刚删完的"
                    f"状态（删后约一分钟内量；实测对新鲜 50k {_tombstone_record_ratios[mode]}），"
                    "不钉放置后 9–34 分钟的 2.0× 平台与引擎回收；删除按 1000 行分块，"
                    "与逐行单删同数，见 T2 任务书"
                ),
                dataset="memory.seekdb",
                scale="100k-after-half-delete",
                mode=mode,
            )
        )
    cases.append(
        ScaleCase(
            name="memory_search.keyword.sqlite.100k",
            description=f"记忆检索 keyword（SQLite 回退 / {_MEMORY_COUNTS['100k']} 条）",
            dataset="memory.sqlite",
            scale="100k",
            mode="keyword",
            timeout_s=_SQLITE_TIMEOUT_SECONDS,
        )
    )
    cases.append(
        ScaleCase(
            name="embedder.bge-m3.single",
            description="真实嵌入器单条延迟（Ollama bge-m3 / 模型未就绪记 null）",
            dataset="embedder",
            scale="single",
        )
    )
    return tuple(cases)


#: 用例注册表（name 即基线键；顺序即报告顺序）。
_CASES: tuple[ScaleCase, ...] = _build_cases()


def _case_names() -> list[str]:
    """返回注册表用例名（排序后——键集比较用）。

    Returns:
        用例名列表。
    """
    return sorted(case.name for case in _CASES)


def _percentile_ms(samples_ms: list[float], ratio: float) -> float:
    """按最近秩法计算分位耗时（样本已按毫秒记录）。

    Args:
        samples_ms: 单次耗时样本（毫秒）。
        ratio: 分位比例（0-1）。

    Returns:
        对应分位耗时毫秒。
    """
    ordered = sorted(samples_ms)
    index = max(0, min(len(ordered) - 1, math.ceil(ratio * len(ordered)) - 1))
    return ordered[index]


class _BenchContext:
    """规模基准的引擎 / 存储 / 合成数据生命周期载体。

    数据面按需惰性建立：SQLite 用进程内临时库并安装到共享引擎持有器（回退
    存储经持有器取引擎）；SeekDB 权威库与检索池分别连接本地容器。每类合成
    数据集按 ``(dataset, scale)`` 缓存——同一规模点的多条用例复用同一批已灌
    数据，避免重复灌库。
    """

    def __init__(self) -> None:
        """初始化空上下文（所有资源惰性建立）。"""
        self._tmpdir: tempfile.TemporaryDirectory[str] | None = None
        self._sqlite_engine: Any = None
        self._seekdb_engine: Any = None
        self._seekdb_store: Any = None
        self._seekdb_pool: Any = None
        self._sqlite_store: Any = None
        self._httpx_client: Any = None
        self._sqlite_pid: int | None = None
        self._seekdb_pid: int | None = None
        self._resume_cache: dict[tuple[str, str], int] = {}
        self._memory_cache: dict[tuple[str, str], Any] = {}

    async def require_seekdb(self) -> None:
        """探测 SeekDB 可达性（不可达即抛 fail-loud 异常）。

        Raises:
            _SeekDbUnavailable: 连接失败（容器未启动 / 端口不通 / 库缺失）。
        """
        import aiomysql

        config = _seekdb_config()
        try:
            conn = await aiomysql.connect(
                host=config.host,
                port=config.port,
                user=config.user,
                password=os.environ.get(config.password_env, ""),
                db=config.database,
                connect_timeout=5,
            )
        except Exception as exc:
            raise _SeekDbUnavailable(_terminal_hint()) from exc
        conn.close()

    async def _authority_engine(self, backend: str) -> Any:
        """取指定后端的权威库异步引擎（惰性建立）。

        Args:
            backend: ``sqlite`` 或 ``seekdb``。

        Returns:
            已建表、可承载会话 / 人格表的异步引擎。
        """
        if backend == "sqlite":
            return await self._ensure_sqlite_authority()
        return await self._ensure_seekdb_authority()

    async def _ensure_sqlite_authority(self) -> Any:
        """建立临时 SQLite 权威库（建全部 ORM 表并安装到共享引擎持有器）。

        Returns:
            临时 SQLite 异步引擎。
        """
        if self._sqlite_engine is not None:
            return self._sqlite_engine
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from packages.harness.database.base import Base
        from packages.harness.database.engine import db_engine_holder

        self._tmpdir = tempfile.TemporaryDirectory(prefix="bench-scale-")
        db_path = Path(self._tmpdir.name) / "scale.db"
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{db_path}",
            connect_args={"check_same_thread": False},
        )
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        db_engine_holder.async_engine = engine
        db_engine_holder.session_factory = async_sessionmaker(
            bind=engine, expire_on_commit=False
        )
        db_engine_holder.owner_token = None
        self._sqlite_engine = engine
        return engine

    async def _ensure_seekdb_authority(self) -> Any:
        """建立 SeekDB 权威库异步引擎（MySQL 线协议；建全部 ORM 表）。

        Returns:
            SeekDB 上的 SQLAlchemy 异步引擎。
        """
        if self._seekdb_engine is not None:
            return self._seekdb_engine
        from sqlalchemy.ext.asyncio import create_async_engine

        from packages.harness.database.base import Base

        engine = create_async_engine(_mysql_url(_seekdb_config()))
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self._seekdb_engine = engine
        return engine

    async def _rebuild_seekdb_index(self) -> tuple[Any, Any]:
        """守卫下整体重建检索索引表，返回新 store 与池（进程起点与删半分支共用）。

        ``DROP`` 之后 ``ensure_schema`` 的 once 守卫按实例生效——必须换新
        store 实例。已有旧池时先关闭（旧 ``(dataset, scale)`` 缓存条目持有
        旧 store，本轮内不再被测量——新用例在 ``memory.seekdb`` 注册序的
        最后），再走「数据归属守卫 → DROP → 新实例建表」，守卫失败即关闭
        新池并 fail loud。

        Returns:
            ``(store, pool)`` 二元组（已写回 ``self._seekdb_store`` /
            ``self._seekdb_pool``——重绑到新实例）。

        Raises:
            _BenchDataConflict: 索引表含非 bench 数据。
        """
        from packages.harness.memory.retrieval_models import SeekDBStoreConfig
        from packages.harness.memory.seekdb_store import SeekDBStore
        from packages.harness.pools.seekdb_compat import create_seekdb_pool

        if self._seekdb_pool is not None:
            old_pool = self._seekdb_pool
            old_pool.close()
            await old_pool.wait_closed()
            self._seekdb_pool = None
            self._seekdb_store = None
        config = SeekDBStoreConfig()
        pool = await create_seekdb_pool(
            host=config.host,
            port=config.port,
            user=config.user,
            password=os.environ.get(config.password_env, ""),
            database=config.database,
            pool_min=config.pool_min,
            pool_max=config.pool_max,
        )
        try:
            async with pool.acquire() as conn, conn.cursor() as cursor:
                await _assert_bench_only_index(cursor)
                await cursor.execute("DROP TABLE IF EXISTS ff_memory_index")
        except BaseException:
            pool.close()
            await pool.wait_closed()
            raise
        store = SeekDBStore(config, pool=pool)
        await store.ensure_schema()
        self._seekdb_store = store
        self._seekdb_pool = pool
        return store, pool

    async def _ensure_seekdb_memory(self) -> tuple[Any, Any]:
        """建立 SeekDB 检索存储与连接池（首次调用确保索引表就绪）。

        重建索引表前先做数据归属守卫：表中含非 bench 签名的行或现存非 bench
        人格的行即拒绝，避免基准指向真实库时丢掉真实索引；表不存在则跳过守卫
        直接建表。

        Returns:
            ``(store, pool)`` 二元组（存储生命周期归本上下文，池由本上下文关闭）。

        Raises:
            _BenchDataConflict: 索引表含非 bench 数据。
        """
        if self._seekdb_store is not None:
            return self._seekdb_store, self._seekdb_pool
        return await self._rebuild_seekdb_index()

    async def _ensure_sqlite_memory(self) -> tuple[Any, Any]:
        """建立 SQLite 回退检索存储（共享临时库引擎）。

        Returns:
            ``(store, engine)`` 二元组。
        """
        if self._sqlite_store is not None:
            return self._sqlite_store, self._sqlite_engine
        from packages.harness.memory.sqlite_store import SQLiteFallbackStore

        engine = await self._ensure_sqlite_authority()
        store = SQLiteFallbackStore()
        await store.ensure_schema()
        self._sqlite_store = store
        return store, engine

    async def _ensure_persona(self, backend: str) -> int:
        """建立（或复用）bench 人格并返回主键。

        Args:
            backend: ``sqlite`` 或 ``seekdb``。

        Returns:
            该后端库内 bench 人格主键。
        """
        existing = self._sqlite_pid if backend == "sqlite" else self._seekdb_pid
        if existing is not None:
            return existing
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from packages.harness.persona.dtos import PersonaCreateDTO
        from packages.harness.persona.service import PersonaService

        engine = await self._authority_engine(backend)
        await _purge_persona_by_name(engine)
        factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        async with factory() as db:
            persona = await PersonaService().create(
                db,
                PersonaCreateDTO.model_validate(
                    {
                        "name": _PERSONA_NAME,
                        "status": "active",
                        "card": {
                            "name": "规模基准",
                            "description": "合成数据承载人格",
                            "personality": "安静稳定",
                            "first_mes": "开始测量",
                        },
                    }
                ),
            )
        if backend == "sqlite":
            self._sqlite_pid = persona.id
        else:
            self._seekdb_pid = persona.id
        return persona.id

    def persona_id(self, backend: str) -> int:
        """返回已建立的 bench 人格主键。

        Args:
            backend: ``sqlite`` 或 ``seekdb``。

        Returns:
            人格主键。

        Raises:
            RuntimeError: 人格尚未建立（调用顺序错误）。
        """
        pid = self._sqlite_pid if backend == "sqlite" else self._seekdb_pid
        if pid is None:
            raise RuntimeError(f"bench 人格尚未建立: backend={backend}")
        return pid

    def vector_dim(self) -> int:
        """返回 SeekDB 配置声明的向量维度（不硬编码）。

        Returns:
            向量维度。
        """
        return int(_seekdb_config().vector_dim)

    async def prepare_resume(self, dataset: str, scale: str) -> int:
        """准备指定后端与规模点的会话数据集（幂等缓存）。

        Args:
            dataset: ``resume.sqlite`` 或 ``resume.seekdb``。
            scale: 规模点标签。

        Returns:
            已灌数据的会话主键。
        """
        key = (dataset, scale)
        if key in self._resume_cache:
            return self._resume_cache[key]
        backend = dataset.split(".", 1)[1]
        engine = await self._authority_engine(backend)
        pid = await self._ensure_persona(backend)
        await _clear_sessions(engine, pid)
        session_id = await _seed_resume_session(engine, pid, _RESUME_TURNS[scale], _SEED)
        self._resume_cache[key] = session_id
        return session_id

    async def prepare_memory(self, dataset: str, scale: str) -> Any:
        """准备指定后端与规模点的记忆数据集（幂等缓存）。

        Args:
            dataset: ``memory.sqlite`` 或 ``memory.seekdb``。
            scale: 规模点标签。

        Returns:
            已灌数据的检索存储。
        """
        key = (dataset, scale)
        if key in self._memory_cache:
            return self._memory_cache[key]
        backend = dataset.split(".", 1)[1]
        count = _MEMORY_COUNTS[scale]
        if backend == "seekdb":
            if scale == "100k-after-half-delete":
                # 半删状态：守卫下重建（清掉轮内累积墓碑——DROP 每进程一次，
                # 其余规模点清库走 DELETE 会留墓碑），使删半用例压住的墓碑
                # 只有本次删半；重建换新 store 实例并重绑（once 守卫按实例），
                # 旧缓存条目不再被测量。旧表随重建整表丢弃，不先清一遍。灌满
                # 100k → 删低半段（活行 50000），独立缓存条目，不碰 100k 的。
                store, pool = await self._rebuild_seekdb_index()
                pid = await self._ensure_persona("seekdb")
                await _seed_memory_seekdb(
                    store, pid, _MEMORY_COUNTS["100k"], self.vector_dim()
                )
                await _halve_seekdb_memory(pool, pid, count)
            else:
                store, pool = await self._ensure_seekdb_memory()
                pid = await self._ensure_persona("seekdb")
                await _delete_seekdb_memory(pool, pid)
                await _seed_memory_seekdb(store, pid, count, self.vector_dim())
            await store.drain_statistics()
            threshold = _seekdb_config().analyze_row_threshold
            if threshold > 0 and count >= threshold:
                await _assert_statistics_observable(pool)
        else:
            store, engine = await self._ensure_sqlite_memory()
            pid = await self._ensure_persona("sqlite")
            await _clear_sqlite_memory(engine, pid)
            await _seed_memory_sqlite(store, pid, count)
        self._memory_cache[key] = store
        return store

    async def httpx_client(self) -> Any:
        """返回共享 httpx 异步客户端（惰性建立）。

        Returns:
            可复用的 ``httpx.AsyncClient``。
        """
        if self._httpx_client is None:
            import httpx

            self._httpx_client = httpx.AsyncClient(timeout=30.0)
        return self._httpx_client

    async def close(self) -> None:
        """删除 bench 人格、关闭存储 / 引擎 / 客户端并重置共享持有器。"""
        from packages.harness.database.engine import db_engine_holder

        try:
            if self._seekdb_pool is not None:
                await _delete_seekdb_memory(self._seekdb_pool, self._seekdb_pid)
            if self._seekdb_engine is not None:
                await _purge_persona_by_name(self._seekdb_engine)
            if self._sqlite_engine is not None:
                await _purge_persona_by_name(self._sqlite_engine)
        finally:
            if self._seekdb_pool is not None:
                self._seekdb_pool.close()
                await self._seekdb_pool.wait_closed()
            if self._seekdb_engine is not None:
                await self._seekdb_engine.dispose()
            if self._httpx_client is not None:
                await self._httpx_client.aclose()
            if self._sqlite_engine is not None:
                await self._sqlite_engine.dispose()
            db_engine_holder.reset()
            if self._tmpdir is not None:
                self._tmpdir.cleanup()


async def _purge_persona_by_name(engine: Any) -> None:
    """按 bench 人格注册名删除残留数据与人格行（幂等）。

    先删消息（经会话子查询）再删会话行，最后删人格行；回退检索表按数值
    人格轴清理。

    Args:
        engine: 权威库异步引擎。
    """
    from sqlalchemy import text

    async with engine.begin() as conn:
        rows = (
            await conn.execute(
                text("SELECT id FROM ff_personas WHERE name = :name"),
                {"name": _PERSONA_NAME},
            )
        ).scalars().all()
        for persona_id in rows:
            pid_text = str(persona_id)
            pid_int = int(persona_id)
            await conn.execute(
                text(
                    "DELETE FROM ff_chat_messages WHERE session_id IN "
                    "(SELECT id FROM ff_chat_sessions WHERE persona_id = :pid)"
                ),
                {"pid": pid_text},
            )
            await conn.execute(
                text("DELETE FROM ff_chat_sessions WHERE persona_id = :pid"),
                {"pid": pid_text},
            )
            await conn.execute(
                text("DELETE FROM ff_memory_index_lite WHERE persona_id = :pid"),
                {"pid": pid_int},
            )
            await conn.execute(
                text("DELETE FROM ff_personas WHERE id = :pid"),
                {"pid": pid_int},
            )


async def _clear_sessions(engine: Any, persona_id: int) -> None:
    """清理某人格的全部会话与消息（规模点开始前的隔离）。

    Args:
        engine: 权威库异步引擎。
        persona_id: 人格主键。
    """
    from sqlalchemy import text

    async with engine.begin() as conn:
        await conn.execute(
            text(
                "DELETE FROM ff_chat_messages WHERE session_id IN "
                "(SELECT id FROM ff_chat_sessions WHERE persona_id = :pid)"
            ),
            {"pid": str(persona_id)},
        )
        await conn.execute(
            text("DELETE FROM ff_chat_sessions WHERE persona_id = :pid"),
            {"pid": str(persona_id)},
        )


async def _seed_resume_session(engine: Any, persona_id: int, turns: int, seed: int) -> int:
    """按规模灌入一段合成会话（user / assistant 交替，批量插入）。

    Args:
        engine: 权威库异步引擎。
        persona_id: 人格主键（人格上下文作用域）。
        turns: 回合数（消息数 = 回合数 × 2）。
        seed: 固定种子。

    Returns:
        灌入后的会话主键。
    """
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from packages.harness.memory.orm import ChatMessageRow, ChatSessionRow
    from packages.harness.memory.service import ChatSessionService
    from packages.harness.persona.service import bind_persona_context

    factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    rng = random.Random(seed + turns)
    started_ms = 1_700_000_000_000
    async with factory() as db, bind_persona_context(str(persona_id)):
        summary = await ChatSessionService().create_session(db, title=f"scale-{turns}")
        session_id = summary.id
        rows: list[Any] = []
        for index in range(turns * 2):
            rows.append(
                ChatMessageRow(
                    session_id=session_id,
                    seq=index + 1,
                    role="user" if index % 2 == 0 else "assistant",
                    content=_synthetic_text(rng, 40, 80),
                    ts_ms=started_ms + index * 1000,
                    meta={"thought": "合成回合"},
                )
            )
        for start in range(0, len(rows), _BATCH):
            db.add_all(rows[start : start + _BATCH])
            await db.commit()
        session_row = (
            await db.execute(select(ChatSessionRow).where(ChatSessionRow.id == session_id))
        ).scalar_one()
        session_row.message_count = turns * 2
        session_row.last_active_at = started_ms + (turns * 2 - 1) * 1000
        await db.commit()
    return session_id


def _memory_entry(
    index: int, persona_id: int, rng: random.Random, started_ms: int
) -> Any:
    """构造单条合成记忆索引条目（``episode_to_index_entry`` 的条目形态）。

    Args:
        index: 条目序号（从 0 起；ref_id = index + 1）。
        persona_id: 人格主键（数值形态）。
        rng: 固定种子随机源。
        started_ms: 事件时间基准（epoch 毫秒）。

    Returns:
        ``MemoryIndexEntryDTO`` 实例。
    """
    from packages.harness.memory.models import MemoryProvenance
    from packages.harness.memory.retrieval_models import (
        MemoryIndexEntryDTO,
        MemoryRefType,
    )

    return MemoryIndexEntryDTO(
        persona_id=persona_id,
        ref_type=MemoryRefType.EPISODE,
        ref_id=index + 1,
        kind="chat",
        provenance=MemoryProvenance.OWNER,
        ts_ms=started_ms + index * 1000,
        content=f"{_BENCH_CONTENT_PREFIX}{_synthetic_text(rng, 30, 60)}",
    )


async def _seed_memory_seekdb(store: Any, persona_id: int, count: int, dim: int) -> None:
    """向 SeekDB 灌入合成记忆与向量（分批 500，耗时不计入用例）。

    Args:
        store: ``SeekDBStore`` 实例。
        persona_id: 人格主键。
        count: 条目数。
        dim: 向量维度（取自存储配置）。
    """
    rng = random.Random(_SEED + count)
    started_ms = 1_700_000_000_000
    for start in range(0, count, _BATCH):
        end = min(start + _BATCH, count)
        entries = [
            _memory_entry(index, persona_id, rng, started_ms) for index in range(start, end)
        ]
        vectors = [_synthetic_vector(rng, dim) for _ in entries]
        await store.upsert(entries, vectors)


async def _seed_memory_sqlite(store: Any, persona_id: int, count: int) -> None:
    """向 SQLite 回退存储灌入合成记忆（keyword-only，无向量）。

    Args:
        store: ``SQLiteFallbackStore`` 实例。
        persona_id: 人格主键。
        count: 条目数。
    """
    rng = random.Random(_SEED + count)
    started_ms = 1_700_000_000_000
    for start in range(0, count, _BATCH):
        end = min(start + _BATCH, count)
        entries = [
            _memory_entry(index, persona_id, rng, started_ms) for index in range(start, end)
        ]
        await store.upsert(entries, None)


async def _assert_statistics_observable(pool: Any) -> None:
    """校验写路径统计刷新已生效（``SHOW TABLE STATUS`` 的 ``Rows`` > 0）。

    达到阈值的规模点在灌库后统计应可观测：``Rows`` 是优化器统计估计的行数，
    零统计时为 0（空表或从未刷新）；这是与延迟无关的确定性信号。

    Args:
        pool: SeekDB aiomysql 连接池。

    Raises:
        RuntimeError: 统计行数缺失或仍为 0（写路径刷新未生效）。
    """
    async with pool.acquire() as conn, conn.cursor() as cursor:
        await cursor.execute("SHOW TABLE STATUS LIKE 'ff_memory_index'")
        row = await cursor.fetchone()
        description = cursor.description or ()
    columns = [str(column[0]).lower() for column in description]
    if row is None or "rows" not in columns:
        raise RuntimeError(f"SHOW TABLE STATUS 未返回 Rows 列: columns={columns}")
    estimated_rows = int(row[columns.index("rows")] or 0)
    if estimated_rows <= 0:
        raise RuntimeError("写路径统计刷新未生效：SHOW TABLE STATUS.Rows = 0")


async def _assert_bench_only_index(cursor: Any) -> None:
    """整体重建索引表前的数据归属守卫（按合成行签名 fail-closed）。

    第一道按合成行签名判定：bench 记忆行的 ``content`` 统一以
    ``_BENCH_CONTENT_PREFIX`` 开头，任何不带该前缀的索引行都视为真实数据并
    拒绝重建。该判据不依赖 ``ff_personas`` 与索引表是否同库，孤儿 bench 行
    （人格已删）仍可识别，真实行在任何拓扑下都拒绝。第二道保留人格归属复核：
    索引表含现存非 bench 人格的行同样拒绝。两道任一命中即拒绝。表不存在（含
    人格表尚未建立）时跳过对应检查，交给 ``ensure_schema`` 建表。

    Args:
        cursor: SeekDB 连接游标。

    Raises:
        _BenchDataConflict: 索引表含非 bench 签名的行或非 bench 现存人格的行。
    """
    try:
        await cursor.execute(
            "SELECT COUNT(*) FROM ff_memory_index WHERE content NOT LIKE %s",
            [f"{_BENCH_CONTENT_PREFIX}%"],
        )
    except Exception as exc:
        if _mysql_error_code(exc) in _MISSING_TABLE_ERROR_CODES:
            return
        raise
    row = await cursor.fetchone()
    foreign_rows = int(row[0]) if row is not None else 0
    if foreign_rows:
        raise _BenchDataConflict(
            f"索引表含非 bench 数据（{foreign_rows} 行），拒绝重建 {_PERSONA_NAME}"
        )
    try:
        await cursor.execute(
            "SELECT COUNT(*) FROM ff_memory_index "
            "WHERE persona_id IN (SELECT id FROM ff_personas WHERE name <> %s)",
            [_PERSONA_NAME],
        )
    except Exception as exc:
        if _mysql_error_code(exc) in _MISSING_TABLE_ERROR_CODES:
            return
        raise
    row = await cursor.fetchone()
    foreign_rows = int(row[0]) if row is not None else 0
    if foreign_rows:
        raise _BenchDataConflict(
            f"索引表含非 bench 数据（{foreign_rows} 行），拒绝重建 {_PERSONA_NAME}"
        )


async def _delete_seekdb_memory_range(
    cursor: Any, persona_id: int, low: int, high: int
) -> None:
    """按 id 区间分块删除某人格的索引行，逐块核对块内余量（整表清空与删半共用）。

    单块覆盖 ``_DELETE_CHUNK_ROWS`` 行上限；每块删除后核对块内余量为零，非零
    即抛出（不靠下一轮重建掩盖）。

    Args:
        cursor: 已在池连接上打开的游标。
        persona_id: 人格主键。
        low: 区间下界（含）。
        high: 区间上界（含）。

    Raises:
        RuntimeError: 某块删除后仍有残留。
    """
    start = low
    while start <= high:
        end = min(start + _DELETE_CHUNK_ROWS - 1, high)
        await cursor.execute(
            "DELETE FROM ff_memory_index WHERE persona_id = %s "
            "AND id BETWEEN %s AND %s",
            [persona_id, start, end],
        )
        await cursor.execute(
            "SELECT COUNT(*) FROM ff_memory_index WHERE persona_id = %s "
            "AND id BETWEEN %s AND %s",
            [persona_id, start, end],
        )
        remaining = await cursor.fetchone()
        if remaining is None or int(remaining[0]) != 0:
            residual = remaining[0] if remaining is not None else "未知"
            raise RuntimeError(
                f"分块删除后仍有残留: persona_id={persona_id} "
                f"id∈[{start},{end}] 剩余={residual}"
            )
        start = end + 1


async def _delete_seekdb_memory(pool: Any, persona_id: int | None) -> None:
    """按人格分块清空 SeekDB 原始索引表行，并校验归零。

    单条 ``DELETE`` 覆盖十万行会在服务端触发语句超时（``ob_query_timeout``），
    清理异常若被吞掉，残留就只能靠下一轮开头的整体重建掩盖。这里按 id 区间
    分块删除（:func:`_delete_seekdb_memory_range`），每块后核对块内余量，全部
    块完成后核对该人格余量，任一非零即抛出。

    Args:
        pool: SeekDB aiomysql 连接池。
        persona_id: 人格主键（None = 无数据可清）。

    Raises:
        RuntimeError: 分块删除后仍有残留。
        BaseException: 非「表不存在」的驱动异常原样上抛。
    """
    if persona_id is None:
        return
    try:
        async with pool.acquire() as conn, conn.cursor() as cursor:
            await cursor.execute(
                "SELECT MIN(id), MAX(id) FROM ff_memory_index WHERE persona_id = %s",
                [persona_id],
            )
            bounds = await cursor.fetchone()
            if bounds is None or bounds[0] is None or bounds[1] is None:
                return
            await _delete_seekdb_memory_range(
                cursor, persona_id, int(bounds[0]), int(bounds[1])
            )
            await cursor.execute(
                "SELECT COUNT(*) FROM ff_memory_index WHERE persona_id = %s",
                [persona_id],
            )
            residual_row = await cursor.fetchone()
            if residual_row is None or int(residual_row[0]) != 0:
                residual = residual_row[0] if residual_row is not None else "未知"
                raise RuntimeError(
                    f"索引行清理未归零: persona_id={persona_id} 剩余={residual}"
                )
    except Exception as exc:
        error_code = _mysql_error_code(exc)
        if error_code in _MISSING_TABLE_ERROR_CODES:
            return
        _LOGGER.warning(
            "SeekDB 索引行清理失败（persona_id=%s 错误码=%s）：%s",
            persona_id,
            error_code,
            exc,
        )
        raise


async def _halve_seekdb_memory(pool: Any, persona_id: int, expected_live: int) -> None:
    """灌满后删掉 bench 人格 id 区间的低半段，并以两条确定性断言钉住半删形态。

    删除范围是 id 区间 ``[MIN(id), mid]``（``mid = (MIN + MAX) // 2``）；断言
    活行数等于 ``expected_live`` 且 ``MIN(id) = mid + 1``——删半比例或区间错位
    （变异矩阵的分块 25% / 75% 行）在这两条上立即可见，时序门看不见它们。

    Args:
        pool: SeekDB aiomysql 连接池。
        persona_id: 人格主键。
        expected_live: 期望活行数（半删规模点的登记值）。

    Raises:
        RuntimeError: 删前索引表为空、活行数不符或最小 id 不符。
    """
    async with pool.acquire() as conn, conn.cursor() as cursor:
        await cursor.execute(
            "SELECT MIN(id), MAX(id) FROM ff_memory_index WHERE persona_id = %s",
            [persona_id],
        )
        bounds = await cursor.fetchone()
        if bounds is None or bounds[0] is None or bounds[1] is None:
            raise RuntimeError(f"删半前索引表为空: persona_id={persona_id}")
        low = int(bounds[0])
        high = int(bounds[1])
        mid = (low + high) // 2
        await _delete_seekdb_memory_range(cursor, persona_id, low, mid)
    await _assert_seekdb_half_deleted(pool, persona_id, expected_live, mid + 1)


async def _assert_seekdb_half_deleted(
    pool: Any, persona_id: int, expected_live: int, expected_min_id: int
) -> None:
    """半删状态的两条确定性断言：活行数与最小 id（任一不符即 RuntimeError）。

    Args:
        pool: SeekDB aiomysql 连接池。
        persona_id: 人格主键。
        expected_live: 期望活行数。
        expected_min_id: 期望最小 id（删半区间上界 + 1）。

    Raises:
        RuntimeError: 活行数或最小 id 与期望不符。
    """
    async with pool.acquire() as conn, conn.cursor() as cursor:
        await cursor.execute(
            "SELECT COUNT(*) FROM ff_memory_index WHERE persona_id = %s",
            [persona_id],
        )
        count_row = await cursor.fetchone()
        live = int(count_row[0]) if count_row is not None else -1
        if live != expected_live:
            raise RuntimeError(
                f"半删后活行数不符: persona_id={persona_id} "
                f"期望={expected_live} 实际={live}"
            )
        await cursor.execute(
            "SELECT MIN(id) FROM ff_memory_index WHERE persona_id = %s",
            [persona_id],
        )
        min_row = await cursor.fetchone()
        min_id = int(min_row[0]) if min_row is not None and min_row[0] is not None else -1
        if min_id != expected_min_id:
            raise RuntimeError(
                f"半删后最小 id 不符: persona_id={persona_id} "
                f"期望={expected_min_id} 实际={min_id}"
            )


async def _assert_seekdb_live_count(pool: Any, persona_id: int, case: ScaleCase) -> None:
    """量前核对 ``memory.seekdb`` 用例的活行数等于登记规模（一条查询的确定性钉子）。

    时序门只判慢：删除步骤被去掉（照灌 10 万）与半删落在缓存的 ``100k`` 条目上
    都只会让用例**变快**——活行数核对是这两类变异唯一可见的信号（见 T2 任务书
    §3.4 断言层（1））。

    Args:
        pool: SeekDB aiomysql 连接池。
        persona_id: 人格主键。
        case: 用例登记（``memory.seekdb`` 数据面）。

    Raises:
        RuntimeError: 活行数与 ``_MEMORY_COUNTS[case.scale]`` 不等。
    """
    expected = _MEMORY_COUNTS[case.scale]
    async with pool.acquire() as conn, conn.cursor() as cursor:
        await cursor.execute(
            "SELECT COUNT(*) FROM ff_memory_index WHERE persona_id = %s",
            [persona_id],
        )
        row = await cursor.fetchone()
    actual = int(row[0]) if row is not None else -1
    if actual != expected:
        raise RuntimeError(
            f"用例 {case.name} 量前活行数不符: 期望 {expected} 实际 {actual}"
        )


async def _clear_sqlite_memory(engine: Any, persona_id: int) -> None:
    """按人格清空 SQLite 回退检索表行。

    Args:
        engine: 临时 SQLite 异步引擎。
        persona_id: 人格主键（数值形态）。
    """
    from sqlalchemy import text

    async with engine.begin() as conn:
        await conn.execute(
            text("DELETE FROM ff_memory_index_lite WHERE persona_id = :pid"),
            {"pid": persona_id},
        )


async def _ollama_model_ready(client: Any) -> bool:
    """探测 Ollama 是否已加载目标嵌入模型。

    Args:
        client: httpx 异步客户端。

    Returns:
        True = ``/api/tags`` 中存在该模型（含标签后缀）。
    """
    try:
        response = await client.get(f"{_OLLAMA_BASE}/api/tags", timeout=5.0)
        response.raise_for_status()
    except Exception:
        return False
    models = response.json().get("models", [])
    for item in models:
        name = str(item.get("name", ""))
        if name == _OLLAMA_MODEL or name.startswith(f"{_OLLAMA_MODEL}:"):
            return True
    return False


async def _build_runner(
    context: _BenchContext, case: ScaleCase
) -> tuple[Callable[[], Awaitable[None]] | None, str | None]:
    """为单个用例准备可重复执行体（数据面已灌好时直接复用缓存）。

    Args:
        context: 基准上下文。
        case: 用例登记。

    Returns:
        ``(run, note)``：``run`` 为 None 时由 ``note`` 说明未测原因。
    """
    if case.dataset == "embedder":
        client = await context.httpx_client()
        if not await _ollama_model_ready(client):
            return None, "待补（Ollama bge-m3 未就绪）"
        payload = {"model": _OLLAMA_MODEL, "prompt": "规模基准单条嵌入"}

        async def run_embedder() -> None:
            response = await client.post(f"{_OLLAMA_BASE}/api/embeddings", json=payload)
            response.raise_for_status()

        return run_embedder, None

    if case.dataset.startswith("resume."):
        backend = case.dataset.split(".", 1)[1]
        session_id = await context.prepare_resume(case.dataset, case.scale)
        persona_id = context.persona_id(backend)
        engine = await context._authority_engine(backend)
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from packages.harness.chat.service import ChatService
        from packages.harness.llm.gateway import LlmGateway
        from packages.harness.memory.service import ChatSessionService
        from packages.harness.persona.service import bind_persona_context

        factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        chat_service = ChatService(gateway=LlmGateway(), session_service=ChatSessionService())

        async def run_resume() -> None:
            async with factory() as db, bind_persona_context(str(persona_id)):
                await chat_service.resume_session(session_id, db_session=db)

        return run_resume, None

    backend = case.dataset.split(".", 1)[1]
    store = await context.prepare_memory(case.dataset, case.scale)
    persona_id = context.persona_id(backend)
    if backend == "seekdb":
        _, pool = await context._ensure_seekdb_memory()
        await _assert_seekdb_live_count(pool, persona_id, case)
    from packages.harness.memory.retrieval_models import (
        MemorySearchMode,
        MemorySearchQueryDTO,
    )

    mode = MemorySearchMode(case.mode or MemorySearchMode.KEYWORD.value)
    query = MemorySearchQueryDTO(
        persona_id=persona_id, query="记忆", mode=mode, limit=10
    )
    if mode == MemorySearchMode.KEYWORD:

        async def run_keyword() -> None:
            await store.search(query, None)

        return run_keyword, None

    query_vector = _synthetic_vector(random.Random(_SEED + 7), context.vector_dim())

    async def run_vector() -> None:
        await store.search(query, query_vector)

    return run_vector, None


async def _measure_case(context: _BenchContext, case: ScaleCase) -> ScaleMeasurement:
    """测量单个用例的 median / p95 毫秒与采样期峰值内存。

    Args:
        context: 基准上下文。
        case: 用例登记。

    Returns:
        测量结果；依赖未就绪 / 超时时 median 与 p95 为 None。
    """
    run, note = await _build_runner(context, case)
    if run is None:
        return ScaleMeasurement(
            name=case.name,
            description=case.description,
            scale=case.scale,
            median_ms=None,
            p95_ms=None,
            peak_rss_mb=None,
            samples=0,
            note=note,
        )

    async def invoke() -> None:
        if case.timeout_s is None:
            await run()
        else:
            await asyncio.wait_for(run(), timeout=case.timeout_s)

    timeout_note = (
        f"超时（单次 > {case.timeout_s:.0f}s 已跳过）"
        if case.timeout_s is not None
        else "超时"
    )
    try:
        for _ in range(_WARMUP):
            await invoke()
    except TimeoutError:
        return ScaleMeasurement(
            name=case.name,
            description=case.description,
            scale=case.scale,
            median_ms=None,
            p95_ms=None,
            peak_rss_mb=None,
            samples=0,
            note=timeout_note,
        )

    samples_ms: list[float] = []
    peaks_mb: list[float] = []
    for _ in range(_SAMPLES):
        tracemalloc.start()
        started = time.perf_counter()
        try:
            await invoke()
        except TimeoutError:
            tracemalloc.stop()
            return ScaleMeasurement(
                name=case.name,
                description=case.description,
                scale=case.scale,
                median_ms=None,
                p95_ms=None,
                peak_rss_mb=None,
                samples=0,
                note=timeout_note,
            )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        samples_ms.append(elapsed_ms)
        peaks_mb.append(peak_bytes / (1024 * 1024))
    return ScaleMeasurement(
        name=case.name,
        description=case.description,
        scale=case.scale,
        median_ms=round(statistics.median(samples_ms), 3),
        p95_ms=round(_percentile_ms(samples_ms, 0.95), 3),
        peak_rss_mb=round(max(peaks_mb), 3),
        samples=len(samples_ms),
        note=None,
    )


async def _measure_all(context: _BenchContext) -> list[ScaleMeasurement]:
    """测量全部注册用例。

    Args:
        context: 基准上下文。

    Returns:
        按注册顺序排列的测量结果。
    """
    return [await _measure_case(context, case) for case in _CASES]


def _load_baseline(*, required: bool) -> dict[str, dict[str, Any]] | None:
    """读取基线文件并校验 schema。

    Args:
        required: True 时基线缺失 / 损坏直接退出 2；False 时返回 None。

    Returns:
        ``{用例名: {median_ms, p95_ms, peak_rss_mb, note}}``；无基线时返回 None。

    Raises:
        SystemExit: 基线缺失 / 损坏 / 版本不符且 ``required``（退出码 2）。
    """
    if not BASELINE_PATH.is_file():
        if required:
            print(
                f"[bench_scale] 基线缺失: {BASELINE_PATH}（先运行 --update）",
                file=sys.stderr,
            )
            raise SystemExit(2)
        return None
    try:
        payload = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[bench_scale] 基线损坏: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    if payload.get("version") != _BASELINE_VERSION:
        print(
            f"[bench_scale] 基线版本不兼容（{payload.get('version')}）——重新 --update",
            file=sys.stderr,
        )
        raise SystemExit(2)
    raw_cases = payload.get("cases", {})
    if not isinstance(raw_cases, dict):
        print("[bench_scale] 基线 cases 字段不是对象", file=sys.stderr)
        raise SystemExit(2)
    cases: dict[str, dict[str, Any]] = {}
    for name, raw in raw_cases.items():
        if not isinstance(raw, dict):
            print(f"[bench_scale] 基线用例 {name} 结构非法", file=sys.stderr)
            raise SystemExit(2)
        cases[str(name)] = {
            "median_ms": raw.get("median_ms"),
            "p95_ms": raw.get("p95_ms"),
            "peak_rss_mb": raw.get("peak_rss_mb"),
            "note": raw.get("note"),
        }
    return cases


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    """原子写入 JSON 文件（同目录临时文件 + ``os.replace``）。

    Args:
        path: 目标 JSON 文件路径。
        payload: 待序列化对象（UTF-8 / 两空格缩进 / 末尾换行）。
    """
    tmp_path = path.with_name(f"{path.name}.tmp")
    try:
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _measurement_payload(measurement: ScaleMeasurement) -> dict[str, Any]:
    """把测量结果折叠为基线 / 证据的持久化形态。

    Args:
        measurement: 测量结果。

    Returns:
        可 JSON 序列化的映射。
    """
    return {
        "median_ms": measurement.median_ms,
        "p95_ms": measurement.p95_ms,
        "peak_rss_mb": measurement.peak_rss_mb,
        "samples": measurement.samples,
        "note": measurement.note,
    }


def _write_baseline(measurements: list[ScaleMeasurement]) -> None:
    """按本轮测量写入基线文件（人工评审后提交）。

    Args:
        measurements: 全部用例测量结果。
    """
    payload = {
        "version": _BASELINE_VERSION,
        "max_ratio": MAX_RATIO,
        "note": (
            "规模基准基线——median/p95 上限毫秒与采样期峰值内存；门禁只按 "
            "median × max_ratio 判定；再生成: cd backend && pixi run bench-scale --update"
        ),
        "cases": {
            item.name: _measurement_payload(item)
            for item in measurements
        },
    }
    _write_json_atomic(BASELINE_PATH, payload)
    print(
        f"[bench_scale] 基线已写入 {BASELINE_PATH}（用例 {len(measurements)} 项，"
        f"max_ratio={MAX_RATIO:g}）"
    )


def _write_evidence(measurements: list[ScaleMeasurement]) -> Path:
    """写出本轮测量的 JSON + Markdown 证据（本地产物，不入仓）。

    Args:
        measurements: 全部用例测量结果。

    Returns:
        JSON 证据文件路径。
    """
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    json_path = EVIDENCE_DIR / f"{stamp}.json"
    markdown_path = EVIDENCE_DIR / f"{stamp}.md"
    payload = {
        "generated_at": stamp,
        "max_ratio": MAX_RATIO,
        "note": "绝对耗时跨机无意义；合成向量不反映召回质量。",
        "cases": [
            {
                "name": item.name,
                "description": item.description,
                "scale": item.scale,
                **_measurement_payload(item),
            }
            for item in measurements
        ],
    }
    _write_json_atomic(json_path, payload)
    lines = [
        "# 规模基准结果",
        "",
        f"- 生成时间（UTC）：{stamp}",
        f"- 容忍倍率：{MAX_RATIO:g}",
        "- 绝对耗时跨机无意义；合成向量不反映召回质量。",
        "",
        "| 用例 | 规模 | median ms | p95 ms | 峰值内存 MiB | 样本 | 说明 |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in measurements:
        median = "—" if item.median_ms is None else f"{item.median_ms:.3f}"
        p95 = "—" if item.p95_ms is None else f"{item.p95_ms:.3f}"
        peak = "—" if item.peak_rss_mb is None else f"{item.peak_rss_mb:.3f}"
        note = item.note or ""
        lines.append(
            f"| {item.name} | {item.scale} | {median} | {p95} | {peak} | "
            f"{item.samples} | {note} |"
        )
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[bench_scale] 证据已写入 {json_path}（+ {markdown_path.name}）")
    return json_path


def _print_table(
    measurements: list[ScaleMeasurement],
    baseline: dict[str, dict[str, Any]] | None,
) -> None:
    """打印测量表（含基线与比值列）。

    Args:
        measurements: 测量结果。
        baseline: 基线（None = 无对照）。
    """
    header = (
        f"{'用例':<44} {'median ms':>12} {'p95 ms':>12} "
        f"{'峰值 MiB':>10} {'基线 median ms':>16} {'比值':>8}"
    )
    print("[bench_scale] 本机实测（同机复跑为准，跨机绝对耗时不可比）")
    print(header)
    print("-" * len(header))
    for item in measurements:
        median = "—" if item.median_ms is None else f"{item.median_ms:.3f}"
        p95 = "—" if item.p95_ms is None else f"{item.p95_ms:.3f}"
        peak = "—" if item.peak_rss_mb is None else f"{item.peak_rss_mb:.3f}"
        base_median_raw = None if baseline is None else baseline.get(item.name, {}).get("median_ms")
        if item.median_ms is None or base_median_raw is None:
            print(
                f"{item.name:<44} {median:>12} {p95:>12} {peak:>10} {'—':>16} {'—':>8}"
            )
            continue
        base_median = float(base_median_raw)
        ratio = item.median_ms / base_median if base_median > 0 else float("inf")
        print(
            f"{item.name:<44} {median:>12} {p95:>12} {peak:>10} "
            f"{base_median:>16.3f} {ratio:>8.2f}"
        )


def _self_check() -> int:
    """校验注册表与基线键集合双向一致（不连库、不跑计时）。

    Returns:
        0 = 一致；1 = 键集不一致；基线问题由 :func:`_load_baseline` 退出 2。
    """
    baseline = _load_baseline(required=True)
    assert baseline is not None
    registry = set(_case_names())
    baseline_keys = set(baseline)
    missing = sorted(registry - baseline_keys)
    extra = sorted(baseline_keys - registry)
    if missing or extra:
        print("[bench_scale] 基线键集与用例注册表不一致:", file=sys.stderr)
        for name in missing:
            print(f"  - 注册表有、基线缺: {name}", file=sys.stderr)
        for name in extra:
            print(f"  - 基线有、注册表缺: {name}", file=sys.stderr)
        return 1
    print(
        f"[bench_scale] 自检通过：注册表 {len(registry)} 项与基线键集一致"
        f"（max_ratio={MAX_RATIO:g}）"
    )
    print(f"[bench_scale] 完成模式=self-check 用例={len(registry)}")
    return 0


def _tombstone_pair_medians(
    measurements: list[ScaleMeasurement], mode: str
) -> tuple[float | None, float | None]:
    """取某模式的（删半后, 新鲜 50k）同轮中位数对（任一成员缺失为 None）。

    Args:
        measurements: 本轮测量结果（同轮——绝不取基线值）。
        mode: 检索模式（``keyword`` / ``hybrid``）。

    Returns:
        ``(删半后 median, 新鲜 50k median)``；对照非正或任一成员为 None 时
        返回 ``(None, None)``——门禁层据此记「比值未判定」并判红。
    """
    by_name = {item.name: item.median_ms for item in measurements}
    after = by_name.get(f"memory_search.{mode}.seekdb.100k-after-half-delete")
    control = by_name.get(f"memory_search.{mode}.seekdb.50k")
    if after is None or control is None or control <= 0:
        return None, None
    return after, control


def tombstone_ratio_violations(measurements: list[ScaleMeasurement]) -> list[str]:
    """墓碑比值门（纯函数）：返回超过阈值的同轮跨用例违规行。

    keyword 与 hybrid 各判一对——``median(删半后) ≤ median(新鲜 50k) ×
    ``_TOMBSTONE_RATIO_MAX``；只用同轮中位数（基线是在灌库瞬态里冻结的，
    不能进对照）。对照缺成员的对不产生违规，由 :func:`tombstone_undetermined`
    报告「比值未判定」并在门禁层判红。

    Args:
        measurements: 本轮测量结果。

    Returns:
        违规描述行列表（每行点名模式与实测比值）。
    """
    violations: list[str] = []
    for mode in ("keyword", "hybrid"):
        after, control = _tombstone_pair_medians(measurements, mode)
        if after is None or control is None:
            continue
        ratio = after / control
        if ratio > _TOMBSTONE_RATIO_MAX:
            violations.append(
                f"memory_search.{mode}.seekdb.100k-after-half-delete: "
                f"median {after:.3f} ms > 同轮新鲜 50k {control:.3f} ms × "
                f"{_TOMBSTONE_RATIO_MAX:g}（比值 {ratio:.2f}）"
            )
    return violations


def tombstone_undetermined(measurements: list[ScaleMeasurement]) -> list[str]:
    """墓碑比值门的未判定对（纯函数）：返回同轮 median 缺失、无法判比值的模式行。

    删半后或新鲜 50k 的任一成员为 ``None`` 即未判定——门禁不接受「没量到」
    当作「没超」：未判定的对并入回归，``--gate`` 返回 1。

    Args:
        measurements: 本轮测量结果。

    Returns:
        未判定描述行列表（每行点名模式）。
    """
    pending: list[str] = []
    for mode in ("keyword", "hybrid"):
        after, control = _tombstone_pair_medians(measurements, mode)
        if after is None or control is None:
            pending.append(
                f"memory_search.{mode}.seekdb.100k-after-half-delete: "
                "比值未判定（同轮缺 100k-after-half-delete 或 50k 的 median）"
            )
    return pending


def _gate_result(
    measurements: list[ScaleMeasurement],
    baseline: dict[str, dict[str, Any]],
) -> int:
    """对照基线判定回归并返回退出码。

    Args:
        measurements: 本轮测量结果。
        baseline: 基线。

    Returns:
        0 = 全部在容忍倍率内且墓碑比值门无违规、无未判定；1 = 存在超限（含比值
        门的违规与未判定的对）或键集不一致。
    """
    registry = set(_case_names())
    baseline_keys = set(baseline)
    if registry != baseline_keys:
        print("[bench_scale] 基线键集与用例注册表不一致（门禁拒绝静默漏测）:", file=sys.stderr)
        for name in sorted(registry - baseline_keys):
            print(f"  - 注册表有、基线缺: {name}", file=sys.stderr)
        for name in sorted(baseline_keys - registry):
            print(f"  - 基线有、注册表缺: {name}", file=sys.stderr)
        return 1
    _print_table(measurements, baseline)
    regressions: list[str] = []
    for item in measurements:
        base_median_raw = baseline[item.name].get("median_ms")
        if item.median_ms is None or base_median_raw is None:
            continue
        base_median = float(base_median_raw)
        if base_median <= 0:
            continue
        threshold = base_median * MAX_RATIO
        if item.median_ms > threshold:
            regressions.append(
                f"{item.name}: median {item.median_ms:.3f} ms > 基线 {base_median:.3f} ms × "
                f"{MAX_RATIO:g}（比值 {item.median_ms / base_median:.2f}）"
            )
    for mode in ("keyword", "hybrid"):
        after, control = _tombstone_pair_medians(measurements, mode)
        if after is None or control is None:
            print(
                f"[bench_scale] 墓碑比值门 {mode}: 比值未判定"
                "（同轮缺 100k-after-half-delete 或 50k 的 median——判红）"
            )
        else:
            print(
                f"[bench_scale] 墓碑比值门 {mode}: 删半后 {after:.3f} ms / "
                f"新鲜 50k {control:.3f} ms = {after / control:.2f}"
                f"（阈值 {_TOMBSTONE_RATIO_MAX:g}）"
            )
    regressions.extend(tombstone_ratio_violations(measurements))
    regressions.extend(tombstone_undetermined(measurements))
    if regressions:
        print(f"[bench_scale] 性能回归（容忍倍率 {MAX_RATIO:g}）:", file=sys.stderr)
        for line in regressions:
            print(f"  - {line}", file=sys.stderr)
        print("[bench_scale] 完成模式=gate 结果=FAIL", file=sys.stderr)
        return 1
    print(f"[bench_scale] 门禁通过（{len(measurements)} 项均在 median × {MAX_RATIO:g} 内）")
    print(f"[bench_scale] 完成模式=gate 用例={len(measurements)} 结果=PASS")
    return 0


async def _run_mode(args: argparse.Namespace) -> int:
    """按模式执行测量（需要 SeekDB 真引擎的分支）。

    Args:
        args: 命令行参数。

    Returns:
        进程退出码。
    """
    _register_orm_models()
    context = _BenchContext()
    try:
        await context.require_seekdb()
        if args.update:
            measurements = await _measure_all(context)
            _print_table(measurements, None)
            _write_baseline(measurements)
            _write_evidence(measurements)
            print(f"[bench_scale] 完成模式=update 用例={len(measurements)}")
            return 0
        if args.gate:
            baseline = _load_baseline(required=True)
            assert baseline is not None
            measurements = await _measure_all(context)
            return _gate_result(measurements, baseline)
        baseline = _load_baseline(required=False)
        measurements = await _measure_all(context)
        _print_table(measurements, baseline)
        _write_evidence(measurements)
        if baseline is None:
            print("[bench_scale] 未找到基线（仅报告，不判定）——需要门禁时先 --update")
        print(f"[bench_scale] 完成模式=report 用例={len(measurements)}")
        return 0
    finally:
        await context.close()


def main(argv: list[str] | None = None) -> int:
    """CLI 入口（模式互斥）。

    Args:
        argv: 命令行参数（None 取 ``sys.argv[1:]``）。

    Returns:
        进程退出码（见模块文档）。

    Raises:
        SystemExit: argparse 参数错误或基线不可用。
    """
    if str(BACKEND_SRC) not in sys.path:
        sys.path.insert(0, str(BACKEND_SRC))
    parser = argparse.ArgumentParser(description="规模基准（真 SeekDB + 真 SQLite）")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--gate", action="store_true", help="门禁：median 超过基线 × max_ratio 即红")
    group.add_argument("--update", action="store_true", help="按本轮测量重建基线")
    group.add_argument("--self-check", action="store_true", help="只校验注册表与基线键集一致（不连库）")
    args = parser.parse_args(argv)
    if args.self_check:
        return _self_check()
    try:
        return asyncio.run(_run_mode(args))
    except _SeekDbUnavailable as exc:
        print(f"[bench_scale] {exc}", file=sys.stderr)
        return 2
    except _BenchDataConflict as exc:
        print(f"[bench_scale] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
