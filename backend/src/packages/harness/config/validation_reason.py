"""pydantic ``ValidationError`` 的原因收敛（公共纯函数）。

``format_validation_reason`` 把校验异常收敛为「定位: 原因」分号清单（有界
截断）。消费方：loader 自身的 ``details`` 渲染、配置聚合器构造期的启动拒绝
（``models`` 的单例守卫）与配置向导的能力字段回填（中止 / 重询原因面）——
models 不能反向导入 loader（loader 导入 models），故物理定义落在本模块，
loader 经导入转出保持既有 ``loader.format_validation_reason`` 解析路径。
"""

from __future__ import annotations

from pydantic import ValidationError

__all__ = [
    "format_validation_reason",
]


def format_validation_reason(exc: ValidationError, limit: int) -> str:
    """把 pydantic ``ValidationError`` 收敛为「定位: 原因」分号清单（有界截断）。

    逐条取 ``exc.errors()`` 的 ``loc``（点号拼接——模型级规则 loc 为空元组，
    记为「条目」）与 ``msg``——不携带 pydantic 的说明 URL，缺失字段与规则
    违反的每个位置都逐一命名。公共纯函数：loader 自身的 ``details`` 渲染
    与非运行时消费方（配置向导的能力字段回填——中止 / 重询原因面）共用，
    保证两处拒绝文案同源不漂移。

    Args:
        exc: pydantic 校验异常。
        limit: 结果字符串上限（字符数）。

    Returns:
        有界的原因清单文本。
    """
    return "; ".join(
        f"{'.'.join(str(part) for part in error['loc']) or '条目'}: {error['msg']}"
        for error in exc.errors()
    )[:limit]
