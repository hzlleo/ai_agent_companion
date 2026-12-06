"""chat 域人格输出合规守卫——强化重试单一实现（非流式返回面 Unit）。

契约（``reply`` 与 swipe 变体两个返回面共用）：守卫停用
→ 原文返回；``detect_assistant_violation`` 未越过阈值 → 原文返回；命中即记
一条 warning（人格 + 命中种类 + 总分，不含回复正文——可重试时记「触发强化
重试」，``max_retries < 1`` 时记「重试已禁用，仅记日志」并原文返回）；否则
在组装对话末尾追加【角色提醒】system 块
（``render_compliance_nudge``）、采样参数经 ``build_retry_params`` 构建
（请求未携带参数时以 ``COMPLIANCE_RETRY_BASELINE_TEMPERATURE`` 为基线叠加
``temperature_bump``，结果夹取 2.0 上限），重试结果**无条件返回**——不再
检测、不循环；重试后仍失守的文本照常进入调用方的协议解析与落回合；
``max_retries=0`` 等价于只记日志不重试。

消费面：``ChatService.reply``（含工具循环分支——重试基底由调用方拼接工具
尾部轮次）与 ``SwipeService.regenerate_variants``（每个候选独立过守卫）。
流式首段门不经过本单元（它逐块产出且要关停在途流——见 ``chat.service`` 的
``_stream_with_gate``），但命中后的重试语义与本单元一致。
"""

from __future__ import annotations

from collections.abc import Sequence

from loguru import logger

from packages.harness.chat.compliance_guard import (
    build_retry_params,
    detect_assistant_violation,
)
from packages.harness.chat.compliance_models import ComplianceGuardSettings
from packages.harness.chat.prompts import render_compliance_nudge
from packages.harness.config.model_entry import ModelRole
from packages.harness.llm.gateway import LlmGateway
from packages.harness.llm.llm_models import (
    ChatMessageModel,
    ChatMessageRole,
    ChatResponseModel,
)

__all__ = ["chat_with_compliance_retry"]


async def chat_with_compliance_retry(
    gateway: LlmGateway,
    messages: Sequence[ChatMessageModel],
    raw_content: str,
    *,
    settings: ComplianceGuardSettings,
    persona_name: str,
    persona_id: str,
    purpose: str,
    intimacy_level: int | None,
) -> str:
    """人格输出合规守卫：命中助手腔时做一次强化重试（``reply`` 与 swipe 变体
    两个返回面共用）。

    Args:
        gateway: LLM 网关（chat 角色调用面）。
        messages: 重试请求的基底消息序列（组装结果；工具循环分支为
            组装消息 + 工具循环尾部轮次）。
        raw_content: 网关返回的原始回复文本（含可能的协议标签）。
        settings: 合规守卫配置（开关 / 阈值 / 温度增量 / 重试次数）。
        persona_name: 人格称呼名（进提醒块——与角色契约同名）。
        persona_id: 人格 ID（日志与请求参数）。
        purpose: 用量用途（重试请求与首次调用同用途落账）。
        intimacy_level: 亲密通道路由输入（0-3；None = 摘要不可用）——
            重试请求沿用同一路由输入，避免重试回合被换到另一条通道。

    Returns:
        最终采用的原始回复文本（未命中 / 守卫关闭 / 重试禁用时为入参
        原样；命中且重试时为重试请求的回复文本）。
    """
    if not settings.enabled:
        return raw_content
    signal = detect_assistant_violation(raw_content, threshold=settings.threshold)
    if not signal.violated:
        return raw_content
    retries_enabled = settings.max_retries >= 1
    logger.warning(
        "人格输出失守（助手腔），{}: persona_id={}, score={:.2f}, kinds={}",
        "触发强化重试" if retries_enabled else "重试已禁用，仅记日志",
        persona_id,
        signal.score,
        [reason.kind.value for reason in signal.reasons],
    )
    if not retries_enabled:
        return raw_content
    retry_messages = [
        *messages,
        ChatMessageModel(
            role=ChatMessageRole.SYSTEM,
            content=render_compliance_nudge(persona_name),
        ),
    ]
    response: ChatResponseModel = await gateway.chat_by_role(
        ModelRole.CHAT,
        retry_messages,
        build_retry_params(None, temperature_bump=settings.temperature_bump),
        persona_id=persona_id,
        purpose=purpose,
        intimacy_level=intimacy_level,
    )
    return response.content
