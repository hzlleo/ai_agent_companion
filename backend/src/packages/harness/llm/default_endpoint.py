"""默认端点兜底条目装配面——``LLM_*`` env 面到模型注册表条目的转译。

定位：``LlmEndpointConfig``（``LLM_`` env 面）的 base_url / model 此前不进
注册表——未配置 config.yaml 模型注册表的部署没有任何条目，首个请求即
``MODEL_NOT_FOUND``。本模块把配置齐全的默认端点转译为一条声明全部五角色
的注册表条目（``llm-default-endpoint``），由 loader 追加在 config.yaml
注册表条目之后交给解析器：解析器先绑定显式角色绑定、再按注册表顺序接受
条目的角色声明（先注册者胜出），追加的兜底条目因此只承接注册表未绑定的
角色，注册表自己的条目与绑定恒优先。

半配置策略（锁定）：五个必填项（base_url / model + 三个能力字段）全空 =
兜底关闭（零行为变更）；部分非空但缺任一项 = 兜底视为未配置，半配置
warning 每进程一次（:func:`log_incomplete_default_endpoint_once`），点名
缺失的环境变量名——不因半配置抛错。配置齐全但能力字段不一致（输入 +
输出超过上下文、输入帽不高于对话组装地板）属配置错误：
:func:`build_default_endpoint_entry` 就地拒绝 ``CONFIG_INVALID``，点名
env 键。

依赖方向：llm → config（条目模型 / 配置类 / 拒绝文案收敛）+ 本域 limits；
不消费 pools / usage。
"""

from __future__ import annotations

from typing import cast

from loguru import logger
from pydantic import ValidationError

from packages.harness.config.model_entry import LlmModelEntry, ModelRole
from packages.harness.config.models import LlmEndpointConfig
from packages.harness.config.validation_reason import (
    format_validation_reason,
    rejection_cause,
    rejection_reason,
)
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.llm.limits import (
    ComposeBlockSettings,
    affords_chat_compose,
    chat_compose_floor,
)

__all__ = [
    "DEFAULT_ENDPOINT_ENTRY_NAME",
    "build_default_endpoint_entry",
    "build_runtime_endpoint_config",
    "is_partially_configured",
    "log_incomplete_default_endpoint_once",
]

#: 默认端点兜底条目在注册表里的条目名（角色绑定 / 用量面板观测引用）。
DEFAULT_ENDPOINT_ENTRY_NAME: str = "llm-default-endpoint"

#: 兜底条目声明的角色集（全部五角色——承接注册表未绑定的部分）。
_DEFAULT_ENDPOINT_ROLES: tuple[ModelRole, ...] = (
    ModelRole.CHAT,
    ModelRole.DUTY,
    ModelRole.DREAM,
    ModelRole.LOOK_AT,
    ModelRole.EMBED,
)

#: 兜底条目的密钥环境变量名（本地端点可留空该变量本值——非必填项）。
_DEFAULT_ENDPOINT_API_KEY_ENV: str = "LLM_API_KEY"

#: 输入帽组装地板拒绝的 details env 键（点名裁决对象）。
_INPUT_TOKENS_ENV_KEY: str = "LLM_MAX_INPUT_TOKENS"

#: 能力字段一致性拒绝的 details env 键清单（三条规则的裁决对象全集）。
_LIMIT_ENV_KEYS: tuple[str, ...] = (
    "LLM_MAX_CONTEXT_LENGTH",
    "LLM_MAX_INPUT_TOKENS",
    "LLM_MAX_OUTPUT_TOKENS",
)

#: 半配置 warning 的进程级标记（loader / 本模块共用——每进程一次）。
_incomplete_endpoint_warned: bool = False


def build_runtime_endpoint_config() -> LlmEndpointConfig:
    """按进程环境构造默认端点配置（校验失败 → ``CONFIG_INVALID`` 不带提交值）。

    pydantic 的 ``ValidationError`` 自身文本在错误旁重复校验器的输入
    （URL 可能携带凭据）——原因经 :func:`rejection_reason` 收敛为
    「定位: 规则」清单（只含校验器的 msg，不含提交值），且异常链截断
    （:func:`rejection_cause` 对校验异常返 ``None``——uvicorn 启动失败
    traceback 会整条打到终端，留 cause 等于把同一内容再送一遍）。

    Returns:
        进程环境当前值构造的默认端点配置。

    Raises:
        BusinessException: env 值非法（``CONFIG_INVALID``——原因点名字段
            与规则，不携带提交值；如非法 ``LLM_BASE_URL``）。
    """
    try:
        return LlmEndpointConfig()
    except ValidationError as exc:
        reason = rejection_reason(exc)
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            details={"reason": reason},
            message=f"默认端点 env 面校验失败: {reason}",
        ) from rejection_cause(exc)


def is_partially_configured(config: LlmEndpointConfig) -> bool:
    """判断默认端点是否处于半配置（部分必填项已设、未齐全）。

    Args:
        config: 默认端点配置。

    Returns:
        True = 至少一个必填项非空但未全部就绪（兜底视为未配置 + 半配置
        告警）；False = 全空（兜底关闭）或配置齐全。
    """
    if config.is_configured:
        return False
    return (
        bool(config.base_url.strip())
        or bool(config.model.strip())
        or config.max_context_length is not None
        or config.max_input_tokens is not None
        or config.max_output_tokens is not None
    )


def log_incomplete_default_endpoint_once(config: LlmEndpointConfig) -> None:
    """记录半配置 warning（部分必填项已设——兜底视为未配置）。

    进程级标记保证每进程只记一次（不随热重建刷屏）。

    Args:
        config: 默认端点配置（缺失项来自 :attr:`missing_env_keys`）。
    """
    global _incomplete_endpoint_warned
    if _incomplete_endpoint_warned:
        return
    logger.warning(
        "默认端点部分配置但未齐全，兜底条目视为未配置: missing_env_keys={}",
        list(config.missing_env_keys),
    )
    _incomplete_endpoint_warned = True


def build_default_endpoint_entry(config: LlmEndpointConfig) -> LlmModelEntry | None:
    """由配置齐全的默认端点构建兜底条目（未配置返回 ``None``）。

    条目声明全部五角色、``provider="openai_compatible"``、密钥经
    ``LLM_API_KEY`` 环境变量解析（本值可留空——本地免鉴权端点）；三个
    能力字段来自 ``LLM_MAX_*`` 三键，与注册表条目同规则裁决——输入帽
    须严格高于对话组装地板（承接 chat 组装注入面），输入 + 输出不得超过
    上下文总长。拒绝一律 ``CONFIG_INVALID`` 并点名 env 键：地板规则由本
    函数直接裁决，条目模型自身的一致性规则（``ValidationError``）转译
    自条目构建处（原因经 :func:`format_validation_reason` 收敛——只含
    「定位: 规则」，提交值不入拒绝文本）。

    Args:
        config: 默认端点配置（配置不齐全时返回 ``None``——调用方先经
            :attr:`is_configured` 区分）。

    Returns:
        兜底模型条目；任一必填项为空时 ``None``。

    Raises:
        BusinessException: 三个能力字段不一致（``CONFIG_INVALID``——
            details 点名 ``LLM_MAX_*`` env 键）。
    """
    if not config.is_configured:
        return None
    input_tokens = cast(int, config.max_input_tokens)
    # 组装地板按 COMPOSE_BLOCK_ env 面的生效帽求和——判定与拒绝原因用
    # 同一份配置（构造一次，两处复用）。
    block_settings = ComposeBlockSettings()
    if not affords_chat_compose(input_tokens, block_settings=block_settings):
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message="默认端点能力字段非法",
            details={
                "reason": (
                    f"max_input_tokens={input_tokens} 不高于对话组装地板 "
                    f"{chat_compose_floor(block_settings)}（组装注入面装不下）"
                ),
                "env_key": _INPUT_TOKENS_ENV_KEY,
            },
        )
    try:
        return LlmModelEntry(
            name=DEFAULT_ENDPOINT_ENTRY_NAME,
            provider="openai_compatible",
            base_url=config.base_url,
            api_key_env=_DEFAULT_ENDPOINT_API_KEY_ENV,
            model=config.model,
            # is_configured 已保证三个能力字段非 None（cast 仅为类型收窄，
            # 残留 None 由声明约束拒绝——下方 ValidationError 兜底）。
            max_context_length=cast(int, config.max_context_length),
            max_input_tokens=input_tokens,
            max_output_tokens=cast(int, config.max_output_tokens),
            roles=list(_DEFAULT_ENDPOINT_ROLES),
        )
    except ValidationError as exc:
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message="默认端点能力字段非法",
            details={
                "reason": format_validation_reason(exc, 2000),
                "env_keys": list(_LIMIT_ENV_KEYS),
            },
        ) from None
