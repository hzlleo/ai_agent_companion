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
    - **对话组装地板** —— :data:`DIRECTIVES_MAX_CHARS` 等五个注入块
      字符帽常量 / :class:`ComposeBlockSettings`（``COMPOSE_BLOCK_`` env 面）/
      :data:`CHAT_FIXED_TEMPLATE_TOKENS` / :func:`chat_compose_floor` /
      :func:`affords_chat_compose`：承接 chat 的条目其 ``max_input_tokens``
      必须高于组装地板——地板由五个字符帽常量求和派生，字符帽可经
      ``COMPOSE_BLOCK_`` env 面调整、地板随之变化；
    - **按预算裁剪**—— :data:`MESSAGE_OVERHEAD_TOKENS` /
      :func:`input_reserve_tokens` / :func:`tools_schema_tokens` /
      :func:`blank_oldest_tool_results` / :func:`budget_candidate_cap`：
      组装保留历史尾部、两个工具循环逐次发送前清空最老工具结果、梦境
      按预算截候选的消费面共用的纯函数与两个常数。

依赖边界（锁定）：本模块只导入 ``core.text_tokens``、``llm.llm_models``、
pydantic 与 pydantic-settings——不导入 config、不导入 chat（llm 不依赖
chat；五个注入块字符帽常量因此以数字形式在此声明，真值由测试对账——见
``tests/unit/test_llm_limits.py``）。除 :class:`ComposeBlockSettings` 的
构造（配置载体——构造时按 pydantic-settings 惯例读环境，与其余守卫
配置类同形）之外全部函数为纯函数：无 I/O、无时钟、无随机性。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Final

from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from packages.harness.core.text_tokens import estimate_text_tokens
from packages.harness.llm.llm_models import (
    ChatMessageModel,
    ChatMessageRole,
    ChatRequestParams,
    TextContentPart,
    ToolDefinitionModel,
)

__all__ = [
    "CHAT_FIXED_TEMPLATE_TOKENS",
    "ComposeBlockSettings",
    "ContextBudgetModel",
    "CORE_MEMORY_COMPOSE_MAX_CHARS",
    "DIRECTIVES_MAX_CHARS",
    "FACT_COMPOSE_MAX_CHARS",
    "MESSAGE_OVERHEAD_TOKENS",
    "RELATIONSHIP_BLOCK_MAX_CHARS",
    "SKILL_COMPOSE_MAX_CHARS",
    "TOOL_RESULT_BUDGET_MARKER",
    "affords_chat_compose",
    "base64_length_cap",
    "blank_oldest_tool_results",
    "budget_candidate_cap",
    "chat_compose_floor",
    "compose_block_caps",
    "input_budget_tokens",
    "input_reserve_tokens",
    "limits_for_request",
    "prompt_text_tokens",
    "request_max_tokens",
    "tools_schema_tokens",
]

#: 长期指令块（USER.md 式常备指令注入）的 compose 注入总字符上限
#: （含列表符号与换行——
#: ``packages.harness.chat.prompts.render_directives_block`` 截断）。数值
#: 在此声明是因为本模块不能导入 chat 组装（llm 不依赖 chat）；与组装的
#: 真值对账由测试持有（test_llm_limits.py）。
DIRECTIVES_MAX_CHARS: Final[int] = 2000

#: 人物事实块（【关于对方】）的 compose 注入总字符上限（含类别标签与行
#: 符号——
#: ``packages.harness.persona.facts.FactsService.top_facts_for_compose``
#: 读取面截断）。数值在此声明的理由同上。
FACT_COMPOSE_MAX_CHARS: Final[int] = 1500

#: 核心记忆块（【自我认知】）的 compose 注入总字符上限（含标题与分隔——
#: ``packages.harness.chat.prompts.render_core_memory_block`` 截断）。取
#: 8192：固定块序四块满载（每块正文 2000 字符、标题带锁定标识）时渲染
#: worst case 8057 字符，缺省帽须容其全量注入——数值在此声明的理由同上。
CORE_MEMORY_COMPOSE_MAX_CHARS: Final[int] = 8192

#: 关系进展块（【关系进展】）的 compose 注入总字符上限（含标题与行符号——
#: ``packages.harness.chat.prompts.render_relationship_block`` 截断）。数值
#: 在此声明的理由同上。
RELATIONSHIP_BLOCK_MAX_CHARS: Final[int] = 1200

#: 相关技能块（【相关技能】）的 compose 注入总字符上限（含标题与分隔——
#: ``packages.harness.chat.prompts.render_skills_block`` 截断）。数值在此
#: 声明的理由同上。
SKILL_COMPOSE_MAX_CHARS: Final[int] = 2000


class ComposeBlockSettings(BaseSettings):
    """对话组装注入块字符帽配置（env_prefix=``COMPOSE_BLOCK_``——llm 域本地设置）。

    五个字符帽（长期指令 / 人物事实 / 核心记忆 / 关系进展 / 相关技能）的
    运营调整面：缺省等于内置常量（行为零变更），调高调低由组装链与地板
    共同跟随——组装注入面按配置裁剪，承接 chat 的组装地板按同一组配置
    求和派生。与 ``INJECTION_`` / ``COMPLIANCE_`` 两个守卫配置同形：不在
    :class:`~packages.harness.config.models.Settings` 内聚合，由使用方在
    需要处构造。

    帽的下界为 1（``ge=1``）：帽为 0 会把对应块静默清空（渲染面返回空串、
    组装链跳过空块）——那是一个无人要求要的开关，声明边界直接拒绝。

    Attributes:
        directives_max_chars: 长期指令块总字符上限（含列表符号与换行）。
        facts_max_chars: 人物事实块总字符上限（含类别标签与行符号）。
        core_memory_max_chars: 核心记忆块总字符上限（含标题与分隔）。
        relationship_max_chars: 关系进展块总字符上限（含标题与行符号）。
        skills_max_chars: 相关技能块总字符上限（含标题与分隔）。
    """

    directives_max_chars: int = Field(
        default=DIRECTIVES_MAX_CHARS, ge=1, description="长期指令块注入总字符上限（含列表符号与换行）"
    )
    facts_max_chars: int = Field(
        default=FACT_COMPOSE_MAX_CHARS, ge=1, description="人物事实块注入总字符上限（含类别标签与行符号）"
    )
    core_memory_max_chars: int = Field(
        default=CORE_MEMORY_COMPOSE_MAX_CHARS, ge=1, description="核心记忆块注入总字符上限（含标题与分隔）"
    )
    relationship_max_chars: int = Field(
        default=RELATIONSHIP_BLOCK_MAX_CHARS, ge=1, description="关系进展块注入总字符上限（含标题与行符号）"
    )
    skills_max_chars: int = Field(
        default=SKILL_COMPOSE_MAX_CHARS, ge=1, description="相关技能块注入总字符上限（含标题与分隔）"
    )

    model_config = SettingsConfigDict(
        env_prefix="COMPOSE_BLOCK_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


def compose_block_caps(settings: ComposeBlockSettings | None) -> tuple[int, int, int, int, int]:
    """注入块字符帽的生效值（给定时取配置、None 时取内置常量——不读环境）。

    组装面（:func:`packages.harness.chat.service.compose_messages`）与地板
    （:func:`chat_compose_floor`）共用的唯一回落点：``None`` 语义是「内置
    缺省」而非「读环境」，故回落直接取常量，保持调用面无 I/O。

    Args:
        settings: 注入块字符帽配置（None = 内置缺省）。

    Returns:
        五个字符帽的生效值，按（长期指令 / 人物事实 / 核心记忆 / 关系进展
        / 相关技能）顺序排列。
    """
    if settings is None:
        return (
            DIRECTIVES_MAX_CHARS,
            FACT_COMPOSE_MAX_CHARS,
            CORE_MEMORY_COMPOSE_MAX_CHARS,
            RELATIONSHIP_BLOCK_MAX_CHARS,
            SKILL_COMPOSE_MAX_CHARS,
        )
    return (
        settings.directives_max_chars,
        settings.facts_max_chars,
        settings.core_memory_max_chars,
        settings.relationship_max_chars,
        settings.skills_max_chars,
    )

#: 对话组装四个固定模板（会话章程 + 宪章 + 人格输出契约 + 输出格式协议，
#: 人格名按三字 CJK 计）经 token 估算器的**四个估算之和**（每个模板的
#: 拉丁尾部各自向上取整——和是四者中的较大者，地板取保守值；四串拼接
#: 后只估一次得 600，不是地板用的口径）。数值在此声明的理由同上——本
#: 模块不能导入 chat 组装；真值对账由测试持有（test_llm_limits.py）。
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


def chat_compose_floor(block_settings: ComposeBlockSettings | None = None) -> int:
    """承接 chat 的条目 ``max_input_tokens`` 的组装地板（对话组装规则）。

    地板由五个注入块字符帽（给定时按配置、缺省按内置常量——
    :func:`compose_block_caps`）与四个固定模板估算求和派生：字符帽经
    ``COMPOSE_BLOCK_`` env 面调整后地板随之变化，配置容器 / 向导占位 /
    亲密通道三处裁决共用同一口径。

    Args:
        block_settings: 注入块字符帽配置（None = 内置缺省——行为与既有
            形态一致）。

    Returns:
        五个注入块字符帽与四个固定模板估算之和（严格高于该值才承载对话
        组装的注入面）。
    """
    caps = compose_block_caps(block_settings)
    return sum(caps) + CHAT_FIXED_TEMPLATE_TOKENS


def affords_chat_compose(
    max_input_tokens: int, block_settings: ComposeBlockSettings | None = None
) -> bool:
    """判断条目输入帽是否承载得了对话组装（严格高于地板）。

    Args:
        max_input_tokens: 条目 ``max_input_tokens``。
        block_settings: 注入块字符帽配置（None = 内置缺省——与地板同一
            回落口径）。

    Returns:
        True = 高于组装地板（可承接 chat）。
    """
    return max_input_tokens > chat_compose_floor(block_settings)


#: 逐消息固定开销（估算器对 ``content`` 之外的序列化与角色结构的每条
#: 补助——审计的每消息口径；组装历史裁剪与工具循环守卫同式计费）。
MESSAGE_OVERHEAD_TOKENS: Final[int] = 8

#: 工具结果超预算后的占位正文（:func:`blank_oldest_tool_results` 的替换
#: 标记——chat / duty 两个工具循环与合规重试共用；标记落在两域共有的
#: 本模块——duty 导入 chat 的 prompts 与 injection_guard、从不导 chat 的 service）。
TOOL_RESULT_BUDGET_MARKER: Final[str] = "〔工具结果超出上下文预算，已省略〕"


def input_reserve_tokens(input_budget: int) -> int:
    """输入预算的 5% 保留（向上取整——审计的预留口径）。

    Args:
        input_budget: 输入预算（A-2 派生值；0 给 0）。

    Returns:
        ``ceil(5% × input_budget)``（预算 0 时为 0）。
    """
    return (input_budget * 5 + 99) // 100


def tools_schema_tokens(tools: Sequence[ToolDefinitionModel] | None) -> int:
    """估算工具定义数组在请求体里的 token 数（体载形态的唯一读法）。

    序列化口径锁定：与 ``llm_models.build_chat_request_body`` 的
    ``tools`` 数组逐键同形（``{"type": "function", "function":
    {name, description, parameters}}``，``parameters`` 经
    ``model_dump(exclude_none=True)``），紧凑分隔符 + ``ensure_ascii=False``
    后整体过估算器。

    Args:
        tools: 工具定义列表（None / 空 = 请求不携带工具面）。

    Returns:
        工具数组 JSON 的近似 token 数（无工具面时为 0）。
    """
    if not tools:
        return 0
    payload = [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters.model_dump(exclude_none=True),
            },
        }
        for tool in tools
    ]
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return estimate_text_tokens(text)


def blank_oldest_tool_results(
    messages: Sequence[ChatMessageModel],
    budget_tokens: int,
    *,
    tools_tokens: int = 0,
    marker: str = TOOL_RESULT_BUDGET_MARKER,
) -> tuple[list[ChatMessageModel], int]:
    """发送前守卫：清空最老的工具结果直到估算成本落入预算（纯函数）。

    计费口径：一条消息的成本是估算器对 ``content`` 的读数 +
    :data:`MESSAGE_OVERHEAD_TOKENS`，整列成本再叠加 ``tools_tokens``
    （工具面 JSON 的估算——末次无工具面调用传 0）。成本超预算且尚有未
    清空的消息时，最老一条未被清空的消息（role=``tool``）正文被替换为
    ``marker``，重复直到成本落预算或再无未清空项——清空全部仍超预算时
    原样返回全清空形态与计数。其余字段（角色 / ``tool_call_id`` /
    ``tool_calls``）逐条保持，输入序列从不被改写（新列表返回）；最新的
    工具结果最后才被清空。

    Args:
        messages: 待发送的消息序列（组装结果 + 工具循环尾部轮次）。
        budget_tokens: 本列允许的估算成本上限（输入预算 − 5% 保留）。
        tools_tokens: 随请求携带的工具面估算 token 数（无工具面为 0）。
        marker: 清空占位正文（缺省 :data:`TOOL_RESULT_BUDGET_MARKER`）。

    Returns:
        ``(守卫后的消息列表, 被清空的消息数)`` 二元组（输入不被修改）。
    """
    guarded = list(messages)

    def _cost_of(items: list[ChatMessageModel]) -> int:
        """整列估算成本（逐消息正文 + 每消息固定开销 + 工具面）。"""
        return prompt_text_tokens(items) + MESSAGE_OVERHEAD_TOKENS * len(items) + tools_tokens

    blanked = 0
    while _cost_of(guarded) > budget_tokens:
        target = next(
            (
                index
                for index, message in enumerate(guarded)
                if message.role == ChatMessageRole.TOOL and message.content != marker
            ),
            None,
        )
        if target is None:
            break
        guarded[target] = guarded[target].model_copy(update={"content": marker})
        blanked += 1
    return guarded, blanked


def budget_candidate_cap(input_budget_tokens: int, fixed_tokens: int, per_event_tokens: int) -> int:
    """按预算派生单次可容纳的事件数上限（``max(1, ⌊(预算−保留−固定)/单事件⌋)``）。

    Args:
        input_budget_tokens: 输入预算（A-2 派生值）。
        fixed_tokens: 固定段成本（模板渲染空壳的估算——不随事件数变化）。
        per_event_tokens: 单事件的估算 token 数（由调用方传入——本模块
            不导入事件常量，与地板常量同模式）。

    Returns:
        事件数上限（下限 1——预算再小也至少送一个候选；装不下由发送面
        的终检兜底）。
    """
    room = input_budget_tokens - input_reserve_tokens(input_budget_tokens) - fixed_tokens
    return max(1, room // per_event_tokens)
