"""亲密通道装配面——条目构建 / 半配置告警（配置模型与逻辑分文件）。

执行边界（锁定）：

    - 本模块只消费 :class:`~packages.harness.llm.intimate_models.
      IntimateChannelConfig`，**不读数据库、不读系统时钟、不发请求**；
      条目构建保持无 I/O；内置策略的转译入口（配置 → 策略 + 条目）在
      ``config/model_resolver._assemble_route_state``，其调用本模块的
      :func:`build_intimate_entry` 构建条目；
    - 半配置（开关开启但必填项缺失）视为整通道未启用，半配置 warning
      每进程一次（``config/model_resolver._log_incomplete_once``）；
    - 已配置且被选中的通道不做静默换道：端点调用失败按网关既有错误
      语义上抛，调用方可见（见 :mod:`packages.harness.llm.gateway`）。

依赖方向：llm → config（``LlmModelEntry`` 类型）+ 本域
``intimate_models``；不消费 pools / usage（网关持有）。
"""

from __future__ import annotations

from typing import cast

from loguru import logger
from pydantic import ValidationError

from packages.harness.config.model_entry import LlmModelEntry
from packages.harness.core.diagnostic_limits import ERROR_DETAIL_SNIPPET_LIMIT
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.llm.intimate_models import (
    INTIMATE_CHANNEL_ENTRY_NAME,
    IntimateChannelConfig,
)
from packages.harness.llm.limits import (
    ComposeBlockSettings,
    affords_chat_compose,
    chat_compose_floor,
)

__all__ = [
    "build_intimate_entry",
    "log_incomplete_intimate_config",
]


def build_intimate_entry(config: IntimateChannelConfig) -> LlmModelEntry:
    """由已配置完整的亲密通道构建模型条目（池门控 / 用量归属的条目键）。

    条目承载寻址与观测字段加三个能力字段（上下文总长 / 最大输入 /
    最大输出——来自 ``LLM_INTIMATE_MAX_*`` 三个 env 键，与注册表条目
    同规则裁决；承接 chat 对话组装的条目其 ``max_input_tokens`` 还须
    严格高于组装地板——组装地板规则，与本网关发送前终检同源）：``api_key_env``
    留空（密钥不经环境变量再次解析——调用方用
    :meth:`IntimateChannelConfig.api_key` 的值直接注入 wire 配置），并发
    上限沿用全局默认，多模态关闭（对话通道不消费图像分块）。

    Args:
        config: 亲密通道配置（必须已通过 :attr:`is_configured` 校验）。

    Returns:
        供网关池门控与用量事件使用的模型条目。

    Raises:
        BusinessException: 配置不齐全（``INTERNAL_ERROR``——调用方在
            装配内置策略之前不应构建条目）；三个能力字段不一致
            （``CONFIG_INVALID``——如 I + O > C）；``max_input_tokens``
            不高于对话组装地板（``CONFIG_INVALID``——组装地板规则，通道条目承接
            chat 提示词）。启动路径经 ``loader._rebuild_runtime_resolver``
            调用本函数、位于其 ``CONFIG_INVALID`` 包装 try 之外，故在此处
            就地转换。
    """
    if not config.is_configured:
        raise BusinessException(
            code=ErrorCode.INTERNAL_ERROR,
            message="亲密通道配置不完整，不能构建模型条目",
            details={"missing_env_keys": list(config.missing_env_keys)},
        )
    input_tokens = cast(int, config.max_input_tokens)
    # 组装地板按 COMPOSE_BLOCK_ env 面的生效帽求和——判定与拒绝原因用
    # 同一份配置（构造一次，两处复用）。
    block_settings = ComposeBlockSettings()
    if not affords_chat_compose(input_tokens, block_settings=block_settings):
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message="亲密通道能力字段非法",
            details={
                "reason": (
                    f"max_input_tokens={input_tokens} 不高于对话组装地板 "
                    f"{chat_compose_floor(block_settings)}（组装注入面装不下）"
                )
            },
        )
    try:
        return LlmModelEntry(
            name=INTIMATE_CHANNEL_ENTRY_NAME,
            provider="openai_compatible",
            base_url=config.base_url,
            api_key_env="",
            model=config.model,
            # is_configured 已保证三个能力字段非 None（cast 仅为类型收窄，
            # 残留 None 由声明约束拒绝——下方 ValidationError 兜底）。
            max_context_length=cast(int, config.max_context_length),
            max_input_tokens=cast(int, config.max_input_tokens),
            max_output_tokens=cast(int, config.max_output_tokens),
        )
    except ValidationError as exc:
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message="亲密通道能力字段非法",
            details={"reason": str(exc)[:ERROR_DETAIL_SNIPPET_LIMIT]},
        ) from exc


def log_incomplete_intimate_config(config: IntimateChannelConfig) -> None:
    """记录半配置 warning（开关开启但必填项缺失——整通道视为未启用）。

    由 ``config/model_resolver._log_incomplete_once`` 保证每进程一次
    （避免每回合刷屏）。

    Args:
        config: 亲密通道配置（缺失项来自 :attr:`missing_env_keys`）。
    """
    logger.warning(
        "亲密通道已开启但配置不完整，整通道视为未启用（回退默认通道）:"
        " missing_env_keys={}, threshold={}",
        list(config.missing_env_keys),
        config.min_intimacy_level,
    )
