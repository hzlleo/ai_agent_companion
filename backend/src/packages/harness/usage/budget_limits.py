"""日预算计数分页参数——预算计数分页口径与页数上限派生的唯一真源。

预算计数按 usage 行游标分页累加（LLM / 语音 / 搜索分面共用同一分页
口径）：每页取 ``BUDGET_COUNT_PAGE_LIMIT`` 行、最多翻
``budget_count_page_cap(USAGE_DAILY_BUDGET_MAX)`` 页。页数上限不是常量：
调用方从配置键 ``USAGE_DAILY_BUDGET_MAX``（各分面每日预算的统一上限，
``packages.harness.config.models`` 的 ``UsageSettings``）经本模块的换算
函数在装配点派生页帽后传给计数循环——计数器单日可数到的行数容量因此
始终覆盖配置允许的预算值，避免「配置允许的预算高于计数器实际能数到的
行数」这类预算闸永不触发的静默截断。

依赖方向：本模块只依赖标准库；usage 域、config 域、voice 域、search 域
与 app 装配均可安全引用，不引入循环导入。本模块不读配置——上限值一律
经参数传入。
"""

from __future__ import annotations

from typing import Final

__all__ = [
    "BUDGET_COUNT_PAGE_LIMIT",
    "budget_count_page_cap",
]

#: 预算计数单页行数（usage 查询分页上限）。
BUDGET_COUNT_PAGE_LIMIT: Final[int] = 200


def budget_count_page_cap(daily_budget_max: int) -> int:
    """返回覆盖给定日预算上限所需的翻页数上限（向上取整）。

    页数 = 预算上限 ÷ 单页行数，向上取整——预算值不是单页行数整数倍时
    多出的尾行仍需一页才能数到，向下取整会让尾段预算永不触发（上限键
    的下限为 1，本函数返回值因此至少为 1 页）。

    Args:
        daily_budget_max: 单日预算上限（``USAGE_DAILY_BUDGET_MAX`` 的
            生效值；调用方从 ``Settings`` 读取后传入——本模块不读配置）。

    Returns:
        预算计数器需要的最大翻页数（≥1）。
    """
    return -(-daily_budget_max // BUDGET_COUNT_PAGE_LIMIT)
