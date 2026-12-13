"""LLM 上限派生纯函数（能力字段 → 请求预算——审计 A-1 / A-2 与对话组装地板）。

模型条目携带三个能力字段（``max_context_length`` / ``max_input_tokens``
/ ``max_output_tokens``），本模块是它们在请求路径上的唯一读法：

    - **A-1** :func:`request_max_tokens` —— 本次请求携带的 ``max_tokens``：
      调用方显式值优先，缺省回落输出帽，永不越过输出帽，下限 1；
    - **A-2** :func:`input_budget_tokens` —— 输入预算：
      ``min(max_input, max_context − request_max_tokens)``——给本次
      生成的 ``max_tokens`` 留足上下文余量后的输入上限；
    - :func:`limits_for_request` —— 两式合流：返回
      :class:`ContextBudgetModel` 五数与请求应携带的
      :class:`ChatRequestParams`（只改 ``max_tokens``，其余字段原样）；
    - :func:`prompt_text_tokens` —— 提示词文本估算（消费 core 的估算器：
      字符串内容整体计、文本分块累计、图片分块不计）；
    - :func:`base64_length_cap` —— 字节帽 → base64 字符长度帽
      （``4 × ceil(n / 3)``）的公共公式（声纹 / 表情包 / 实时音频同式）；
    - **对话组装地板** —— :data:`CHAT_INJECTION_BLOCK_TOKENS` /
      :data:`CHAT_FIXED_TEMPLATE_TOKENS` / :func:`chat_compose_floor` /
      :func:`affords_chat_compose`：承接 chat 的条目其 ``max_input_tokens``
      必须高于组装地板。

依赖边界（锁定）：本模块只导入 ``core.text_tokens``、``llm.llm_models``
与 pydantic——不导入 config、不导入 chat（llm 不依赖 chat；地板的两个
常量因此以数字形式在此声明，真值由测试对账——见
``tests/unit/test_llm_limits.py``）。全部函数为纯函数：无 I/O、无时钟、
无随机性。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

from packages.harness.core.text_tokens import estimate_text_tokens
from packages.harness.llm.llm_models import (
    ChatMessageModel,
    ChatRequestParams,
    TextContentPart,
)

__all__ = [
    "CHAT_FIXED_TEMPLATE_TOKENS",
    "CHAT_INJECTION_BLOCK_TOKENS",
    "ContextBudgetModel",
    "affords_chat_compose",
    "base64_length_cap",
    "chat_compose_floor",
    "input_budget_tokens",
    "limits_for_request",
    "prompt_text_tokens",
    "request_max_tokens",
]

#: 对话组装五个带字符帽的注入块（长期指令 2000 / 人物事实 1500 / 核心记忆
#: 2400 / 关系进展 1200 / 相关技能 2000）按 CJK 最坏情况（1 字 1 token）
#: 折算的 token 预算总和。数值在此声明是因为本模块不能导入 chat 组装
#: （llm 不依赖 chat）；与组装的真值对账由测试持有（L5）。
CHAT_INJECTION_BLOCK_TOKENS: Final[int] = 9100

#: 对话组装四个固定模板（会话章程 + 宪章 + 人格输出契约 + 输出格式协议，
#: 人格名按三字 CJK 计）经 token 估算器的**四个估算之和**（每个模板的
#: 拉丁尾部各自向上取整——和是四者中的较大者，地板取保守值；四串拼接
#: 后只估一次得 600，不是地板用的口径）。数值在此声明的理由同上——本
#: 模块不能导入 chat 组装；真值对账由测试持有（L5）。
CHAT_FIXED_TEMPLATE_TOKENS: Final[int] = 602


class ContextBudgetModel(BaseModel):
    """单次请求的上下文预算（能力字段三数 + 派生两数，只读快照）。

    Attributes:
        max_context_length: 条目上下文总长（提示 + 补全的上限）。
        max_input_tokens: 条目最大输入 token 数（提示侧上限）。
        max_output_tokens: 条目最大输出 token 数（生成侧上限）。
        request_max_tokens: 本次请求携带的 ``max_tokens``（A-1 派生——
            调用方值 / 条目缺省回落后的值，永不越过输出帽）。
        input_budget_tokens: 输入预算（A-2 派生——
            ``min(max_input, max_context − request_max_tokens)``；永不为
            负，0 仅当条目不可生成（``max_output_tokens = 0``）且上下文
            仅 1 token——调用面无需保证正值）。
    """

    model_config = ConfigDict(frozen=True)

    max_context_length: int = Field(ge=1, description="上下文总长（提示 + 补全的上限）")
    max_input_tokens: int = Field(ge=1, description="最大输入 token 数（提示侧上限）")
    max_output_tokens: int = Field(ge=0, description="最大输出 token 数（生成侧上限）")
    request_max_tokens: int = Field(ge=1, description="本次请求携带的 max_tokens（A-1）")
    input_budget_tokens: int = Field(ge=0, description="输入预算（A-2，永不为负）")


def request_max_tokens(requested: int | None, output_cap: int) -> int:
    """派生本次请求携带的 ``max_tokens``（审计 A-1）。

    规则（锁定）：调用方显式值优先；未设置（None）回落输出帽；结果永不
    越过输出帽、下限 1（0 与负数按 1 计——请求至少允许生成 1 token）。
    输出帽本身为 0 时同样给 1：无法生成的条目由条目规则（最大输出为 0
    仅限 embed 专用）挡在 chat 路径之外，若仍有一条到达此处，请求也允许
    生成 1 token——上限派生不产出非法的零。

    Args:
        requested: 调用方请求的 ``max_tokens``（None = 未设置）。
        output_cap: 条目 ``max_output_tokens``（生成侧上限）。

    Returns:
        本次请求应携带的 ``max_tokens``（1 ≤ 值 ≤ max(output_cap, 1)）。
    """
    cap = max(output_cap, 1)
    if requested is None:
        return cap
    return min(max(requested, 1), cap)


def input_budget_tokens(max_input: int, max_context: int, request_max_tokens: int) -> int:
    """派生输入预算（审计 A-2）：``min(max_input, max_context − max_tokens)``。

    给本次生成预留 ``request_max_tokens`` 后，输入侧可用的上限再与条目
    声明的输入帽取小——两个上界同时成立。

    Args:
        max_input: 条目 ``max_input_tokens``。
        max_context: 条目 ``max_context_length``。
        request_max_tokens: 本次请求携带的 ``max_tokens``（A-1 派生值）。

    Returns:
        输入预算（永不为负——条目不可生成且上下文仅 1 token 时为 0，
        即 ``min(max_input, max_context − request_max_tokens)`` 的下界；
        调用面无需保证正值）。
    """
    return min(max_input, max_context - request_max_tokens)


def limits_for_request(
    max_context: int,
    max_input: int,
    max_output: int,
    params: ChatRequestParams | None,
) -> tuple[ContextBudgetModel, ChatRequestParams]:
    """派生单次请求的预算五数与应携带的采样参数（A-1 + A-2 合流）。

    携带规则：调用方 ``params`` 有 ``max_tokens`` 时按 A-1 截到输出帽后
    原样携带（其余字段不动）；未携带时以输出帽补上；``params`` 为 None
    时构建只含该 ``max_tokens`` 的参数。预算按派生后的 ``max_tokens`` 计。

    Args:
        max_context: 条目 ``max_context_length``。
        max_input: 条目 ``max_input_tokens``。
        max_output: 条目 ``max_output_tokens``。
        params: 合并条目缺省后的调用方参数（None = 全默认）。

    Returns:
        ``(预算模型, 请求应携带的参数)`` 二元组。
    """
    resolved = request_max_tokens(
        params.max_tokens if params is not None else None, max_output
    )
    budget = ContextBudgetModel(
        max_context_length=max_context,
        max_input_tokens=max_input,
        max_output_tokens=max_output,
        request_max_tokens=resolved,
        input_budget_tokens=input_budget_tokens(max_input, max_context, resolved),
    )
    if params is None:
        carried = ChatRequestParams(max_tokens=resolved)
    elif params.max_tokens == resolved:
        carried = params
    else:
        carried = params.model_copy(update={"max_tokens": resolved})
    return budget, carried


def prompt_text_tokens(messages: Sequence[ChatMessageModel]) -> int:
    """估算提示词文本 token 数（core 估算器在消息序列上的折叠）。

    计数口径：``content`` 为字符串时整体估算；为内容分块列表时累计
    ``TextContentPart.text``；``ImageContentPart`` 不计（图片对估算零
    贡献——重图片请求仍可能被端点拒绝，估算面如实不覆盖）。

    Args:
        messages: 聊天消息序列。

    Returns:
        全部文本的近似 token 总和。
    """
    total = 0
    for message in messages:
        content = message.content
        if isinstance(content, str):
            total += estimate_text_tokens(content)
        else:
            for part in content:
                if isinstance(part, TextContentPart):
                    total += estimate_text_tokens(part.text)
    return total


def base64_length_cap(byte_cap: int) -> int:
    """字节上限对应的 base64 字符长度上限（``4 × ceil(n / 3)``）。

    Args:
        byte_cap: 解码后的字节上限（非负）。

    Returns:
        base64 编码字符串的字符长度上限（含填充）。
    """
    return 4 * ((byte_cap + 2) // 3)


def chat_compose_floor() -> int:
    """承接 chat 的条目 ``max_input_tokens`` 的组装地板（对话组装规则）。

    Returns:
        五个注入块预算与四个固定模板估算之和（严格高于该值才承载对话
        组装的注入面）。
    """
    return CHAT_INJECTION_BLOCK_TOKENS + CHAT_FIXED_TEMPLATE_TOKENS


def affords_chat_compose(max_input_tokens: int) -> bool:
    """判断条目输入帽是否承载得了对话组装（严格高于地板）。

    Args:
        max_input_tokens: 条目 ``max_input_tokens``。

    Returns:
        True = 高于组装地板（可承接 chat）。
    """
    return max_input_tokens > chat_compose_floor()
