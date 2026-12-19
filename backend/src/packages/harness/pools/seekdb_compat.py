"""aiomysql 类型化访问面——SeekDB 连接池装配 / 密码解析 / 错误基类。

工程约定（文档化决策）：

    - aiomysql 0.3.2 未随包发布 ``py.typed`` 标记——静态
      ``import aiomysql`` 在 mypy 严格模式下属 import-untyped。工程约定
      在 ``backend/pyproject.toml`` 的 ``[tool.mypy]`` overrides 中为
      aiomysql 单模块开启 ``ignore_missing_imports``（配置级豁免，代码
      零 ``type: ignore`` / 无运行期动态导入）；驱动对象经 Protocol
      类型面收口：真实池 / 连接 / 游标对象为鸭子类型，本模块声明的
      Protocol 即调用方依赖的全部表面；
    - SeekDB（v1.4.0）官方仅文档化 PyMySQL / mysqlclient 驱动，**aiomysql
      无官方背书**（MySQL 线协议标准，大概率可用）——原生 async 符合
      本工程约束（I/O 全 async），选定 aiomysql 为默认驱动并文档化
      风险；真实实例可用性经 ``src/tests/integration_seekdb/``
      （真引擎强制套件——缺 env 即 fail 不跳过）验证，不兼容时的回
      退路径为 PyMySQL + ``run_blocking_ops`` 下沉（见
      docs/backend/memory.md 检索层）。

连接形态：autocommit（单语句自决事务）——索引层的写路径全部为单
语句 upsert / delete / DDL，无跨语句事务需求（文档化决策）。

统计刷新例外：刷新在同一连接上执行「读取会话超时 → 抬升 → ``ANALYZE`` →
向量索引刷新 → 恢复」，这是会话状态而非事务。池会跨 ``acquire`` 复用连接、
会话变量随之残留，因此恢复语句必须放在 ``finally``；任务被取消时先关闭
连接再抛出，避免带在途结果的连接归还共享池。
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any, Final, NamedTuple, Protocol, cast

import aiomysql
from loguru import logger

from packages.harness.config.models import Settings
from packages.harness.core.errors import BusinessException, ErrorCode

__all__ = [
    "AUTHORITY_PASSWORD_ENV",
    "SeekDbCursorProtocol",
    "SeekDbConnectionProtocol",
    "SeekDbPoolProtocol",
    "SeekDbResolvedConfig",
    "create_seekdb_pool",
    "resolve_seekdb_config",
    "resolve_seekdb_password",
    "seekdb_error_base",
]

#: 权威库密码环境变量名（单栈继承口径——``SeekDBSettings.password_env``
#: 留空时检索池使用与权威库相同的密码变量）。
AUTHORITY_PASSWORD_ENV: Final[str] = "DATABASE_PASSWORD"


class SeekDbResolvedConfig(NamedTuple):
    """单栈 SeekDB 解析产物（检索池 / 存储装配的唯一连接真源）。

    Attributes:
        host: 检索池主机（继承权威库或显式一致覆盖）。
        port: 检索池端口（继承权威库或显式一致覆盖）。
        user: 检索池用户名（继承权威库或显式覆盖）。
        password_env: 密码环境变量名（留空继承 `DATABASE_PASSWORD`）。
        database: 检索库名（与权威库同实例、不同库名）。
        vector_dim: 向量维度。
        pool_min: 连接池常驻连接数。
        pool_max: 连接池连接上限。
        analyze_row_threshold: 写路径累计变更行触发索引统计刷新的阈值
            （0 = 仅启动刷新）。
        analyze_query_timeout_seconds: 统计刷新抬升的会话语句超时秒数
            （与捕获值取大后生效；下限 1——0 会让抬升退化回引擎默认）。
    """

    host: str
    port: int
    user: str
    password_env: str
    database: str
    vector_dim: int
    pool_min: int
    pool_max: int
    analyze_row_threshold: int
    analyze_query_timeout_seconds: float


def resolve_seekdb_config(settings: Settings) -> SeekDbResolvedConfig:
    """解析并校验单栈 SeekDB 连接目标（权威库与检索池同实例不变式）。

    检索池字段留空即继承权威库（`DatabaseConfig`）；显式设置 host / port
    时必须与权威库一致——单栈决策不允许两个实例，拆分需另立决策。开发与
    生产同口径 fail loud（不变式一致）。

    Args:
        settings: 生效 Settings（权威库 + 检索池配置）。

    Returns:
        检索池连接目标（host / port / user / 密码变量名 / 库名 / 池边界）。

    Raises:
        BusinessException: `seekdb.enabled=True` 且检索池显式 host / port
            与权威库不一致（`CONFIG_INVALID`）。
    """
    seekdb = settings.seekdb
    authority = settings.database
    host = seekdb.host if seekdb.host is not None else authority.host
    port = seekdb.port if seekdb.port is not None else authority.port
    if seekdb.enabled and (host != authority.host or port != authority.port):
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message=(
                "单栈 SeekDB：权威库与检索池必须同实例；拆分需另立决策"
                f"（检索池 {host}:{port} / 权威库 {authority.host}:{authority.port}）"
            ),
            details={
                "seekdb_host": host,
                "seekdb_port": port,
                "authority_host": authority.host,
                "authority_port": authority.port,
            },
        )
    return SeekDbResolvedConfig(
        host=host,
        port=port,
        user=seekdb.user if seekdb.user is not None else authority.user,
        password_env=seekdb.password_env or AUTHORITY_PASSWORD_ENV,
        database=seekdb.database,
        vector_dim=seekdb.vector_dim,
        pool_min=seekdb.pool_min,
        pool_max=seekdb.pool_max,
        analyze_row_threshold=seekdb.analyze_row_threshold,
        analyze_query_timeout_seconds=seekdb.analyze_query_timeout_seconds,
    )


class SeekDbCursorProtocol(Protocol):
    """aiomysql 游标的最小依赖面（类型化收口）。"""

    @property
    def description(self) -> Sequence[Sequence[Any]] | None:
        """结果列描述（非 SELECT 语句为 None——列名取自每项首元素）。"""
        ...

    async def execute(self, query: str, args: Sequence[Any] | None = None) -> int:
        """执行单条语句。

        Args:
            query: 语句字符串。
            args: 按序绑定参数序列（None = 无参语句）。

        Returns:
            受影响行数（驱动回传值——DDL / 写语句面）。
        """
        ...

    async def fetchall(self) -> Sequence[Sequence[Any]]:
        """取回全部结果行。

        Returns:
            行值序列列表（与 description 列序一致）。
        """
        ...


class SeekDbConnectionProtocol(Protocol):
    """aiomysql 连接的最小依赖面（游标经 async with 获取 / 归还）。"""

    def cursor(self) -> AbstractAsyncContextManager[SeekDbCursorProtocol]:
        """获取游标。

        Returns:
            游标异步上下文管理器（退出即关闭游标）。
        """
        ...

    def close(self) -> None:
        """立即关闭连接（取消在途语句后的脏连接收口）。

        池的归还路径不检查在途结果；在途语句被取消时先关闭连接，避免把
        未读完结果的连接归还给共享池。
        """
        ...


class SeekDbPoolProtocol(Protocol):
    """aiomysql 连接池的最小依赖面（连接经 async with 获取 / 归还）。"""

    def acquire(self) -> AbstractAsyncContextManager[SeekDbConnectionProtocol]:
        """获取连接。

        Returns:
            连接异步上下文管理器（退出即归还池）。
        """
        ...

    def close(self) -> None:
        """标记关闭（拒绝新连接获取）。"""
        ...

    async def wait_closed(self) -> None:
        """等待在途连接全部归还后完成关闭。"""
        ...


async def create_seekdb_pool(
    *,
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
    pool_min: int,
    pool_max: int,
) -> SeekDbPoolProtocol:
    """创建 SeekDB aiomysql 连接池（autocommit——单语句自决事务）。

    连接参数全部显式传入（配置映射归调用方——PoolManager 读
    ``Settings.seekdb``，独立场景读自建配置）。

    Args:
        host: SeekDB 服务地址。
        port: MySQL 线协议端口（server 模式 2881）。
        user: 连接用户名。
        password: 连接密码（经 :func:`resolve_seekdb_password` 解析）。
        database: 连接库名。
        pool_min: 常驻连接数（启动期即建立——SeekDB 不可达时 fail loud）。
        pool_max: 连接数上限。

    Returns:
        符合 :class:`SeekDbPoolProtocol` 的连接池（生命周期归调用方——
        ``close`` + ``wait_closed`` 收口）。
    """
    pool = await aiomysql.create_pool(
        minsize=pool_min,
        maxsize=pool_max,
        host=host,
        port=port,
        user=user,
        password=password,
        db=database,
        autocommit=True,
    )
    logger.info(
        "SeekDB aiomysql 连接池已创建: host={}, port={}, db={}, pool=({}-{})",
        host,
        port,
        database,
        pool_min,
        pool_max,
    )
    return cast(SeekDbPoolProtocol, pool)


def resolve_seekdb_password(password_env: str) -> str:
    """按环境变量名读取 SeekDB 密码（env 间接——密码永不落 yaml / 配置树）。

    Args:
        password_env: 密码环境变量名（如 ``SEEKDB_PASSWORD``）。

    Returns:
        密码明文（变量未设置 / 为空时返回空串并告警——本地开发零密码
        形态合法；生产部署应显式设置）。
    """
    password = os.environ.get(password_env, "")
    if not password:
        logger.warning(
            "SeekDB 密码环境变量未设置或为空: env={}（空密码连接——本地开发形态）",
            password_env,
        )
    return password


def seekdb_error_base() -> type[Exception]:
    """取 SeekDB 驱动异常基类（aiomysql re-export 的 ``pymysql.err.Error``）。

    Returns:
        驱动异常基类（存储层 except 子句的捕获面——运行期 TypeError /
        OperationalError / ProgrammingError 等皆为其子类）。
    """
    return cast("type[Exception]", aiomysql.Error)
