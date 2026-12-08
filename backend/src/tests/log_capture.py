"""日志捕获共享助手——挂接 loguru sink 并保留每条记录的 ``message.record``。

用例按 ``record["level"].name`` 与 ``record["function"]`` 筛选来源与级别，
断言的是条数与来源函数，不是日志文案。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from loguru import logger


@contextmanager
def capture_log_records(*, level: str = "DEBUG") -> Iterator[list[Any]]:
    """在 ``with`` 块内捕获不低于 ``level`` 的全部日志记录。

    Args:
        level: 捕获的最低级别名（``DEBUG`` = 每一级别）。

    Yields:
        记录列表（每项是 loguru 的 ``message.record``；块结束时 sink 已摘除）。
    """
    records: list[Any] = []
    sink_id = logger.add(lambda message: records.append(message.record), level=level)
    try:
        yield records
    finally:
        logger.remove(sink_id)
