"""harness/llm limits 测试——上限派生纯函数与 R4 地板常量（A-1 / A-2）。

覆盖：请求 ``max_tokens`` 的派生规则（A-1：调用方值优先、缺省回落输出帽、
截到帽、下限 1）；输入预算（A-2：``min(I, C − m)``）；提示词文本估算
（字符串内容整体 / 文本分块累计 / 图片分块不计）；base64 长度帽公式；
R4 两个常量与聊天组装的真值对账（五个封顶块 + 四个固定模板）；按预算裁剪面
（5% 保留 / 工具面估算 / 最老工具结果清空 / 候选数上限）。
"""

from __future__ import annotations

import json

import pytest

from packages.harness.chat.prompts import (
    DIRECTIVES_MAX_CHARS,
    render_charter,
    render_constitution,
    render_output_protocol,
    render_persona_contract,
)
from packages.harness.core.text_tokens import estimate_text_tokens
from packages.harness.llm.limits import (
    CHAT_FIXED_TEMPLATE_TOKENS,
    CHAT_INJECTION_BLOCK_TOKENS,
    MESSAGE_OVERHEAD_TOKENS,
    TOOL_RESULT_BUDGET_MARKER,
    affords_chat_compose,
    base64_length_cap,
    blank_oldest_tool_results,
    budget_candidate_cap,
    chat_compose_floor,
    input_budget_tokens,
    input_reserve_tokens,
    limits_for_request,
    prompt_text_tokens,
    request_max_tokens,
    tools_schema_tokens,
)
from packages.harness.llm.llm_models import (
    ChatMessageModel,
    ChatMessageRole,
    ChatRequestParams,
    ImageContentPart,
    TextContentPart,
    ToolDefinitionModel,
    ToolParametersSchema,
)
from packages.harness.persona.core_memory_models import CORE_MEMORY_COMPOSE_MAX_CHARS
from packages.harness.persona.facts_models import FACT_COMPOSE_MAX_CHARS
from packages.harness.persona.relationship_models import RELATIONSHIP_BLOCK_MAX_CHARS
from packages.harness.persona.skills_models import SKILL_COMPOSE_MAX_CHARS
from packages.harness.voice.realtime_models import REALTIME_AUDIO_CHUNK_MAX_BASE64_CHARS


async def test_request_max_tokens_derives_from_the_output_cap() -> None:
    """A-1：缺省回落输出帽；显式值生效；超帽截断；下限 1（请求 0 → 1；帽 0 时不缺省也给 1）。"""
    assert request_max_tokens(None, 8192) == 8192
    assert request_max_tokens(64, 8192) == 64
    assert request_max_tokens(99999, 8192) == 8192
    assert request_max_tokens(0, 8192) == 1
    assert request_max_tokens(None, 0) == 1


async def test_limits_for_request_carries_the_caller_params_and_budget() -> None:
    """A-1 + A-2：携带的参数只改 ``max_tokens``，其余字段原样；预算 = min(I, C − m)。

    只嵌入条目（O = 0）是例外：请求 ``max_tokens`` 落到下限 1，A-2 给
    ``C − 1``——C = I 时预算比输入帽低 1；上下文仅 1 token 时预算为 0，
    不报错（A-2 无正值前提）。
    """
    caller = ChatRequestParams(max_tokens=64, temperature=0.7, top_p=0.9)
    budget, carried = limits_for_request(200, 150, 100, caller)
    assert budget.max_context_length == 200
    assert budget.max_input_tokens == 150
    assert budget.max_output_tokens == 100
    assert budget.request_max_tokens == 64
    assert budget.input_budget_tokens == min(150, 200 - 64)
    assert carried == caller

    unset, carried_unset = limits_for_request(200, 150, 100, None)
    assert unset.request_max_tokens == 100
    assert carried_unset.model_dump() == ChatRequestParams(max_tokens=100).model_dump()
    assert unset.input_budget_tokens == min(150, 200 - 100)

    over, carried_over = limits_for_request(200, 150, 100, ChatRequestParams(max_tokens=500))
    assert over.request_max_tokens == 100
    assert carried_over.max_tokens == 100

    assert input_budget_tokens(122880, 131072, 8192) == 122880

    embed_only, carried_embed = limits_for_request(8192, 8192, 0, None)
    assert embed_only.request_max_tokens == 1
    assert embed_only.input_budget_tokens == 8191
    assert carried_embed.max_tokens == 1

    minimal, carried_minimal = limits_for_request(1, 1, 0, None)
    assert minimal.request_max_tokens == 1
    assert minimal.input_budget_tokens == 0
    assert carried_minimal.max_tokens == 1


async def test_prompt_text_tokens_counts_text_parts_and_skips_images() -> None:
    """提示词估算：字符串内容整体计；文本分块累计；图片分块不计；空列表为 0。"""
    plain = [ChatMessageModel(role=ChatMessageRole.USER, content="你好")]
    assert prompt_text_tokens(plain) == 2

    parts = [
        ChatMessageModel(
            role=ChatMessageRole.USER,
            content=[
                TextContentPart(text="你好"),
                ImageContentPart(image_url={"url": "https://h.test/i.png"}),
            ],
        )
    ]
    assert prompt_text_tokens(parts) == 2

    assert prompt_text_tokens([]) == 0


async def test_base64_length_cap_rounds_up() -> None:
    """base64 长度帽 = 4 × ceil(字节 / 3)（声纹 / 表情包 / 实时音频三处同式）。"""
    assert base64_length_cap(10485760) == 13981016
    assert base64_length_cap(5242880) == 6990508
    assert base64_length_cap(65536) == REALTIME_AUDIO_CHUNK_MAX_BASE64_CHARS
    assert base64_length_cap(3) == 4
    assert base64_length_cap(4) == 8


async def test_chat_compose_constants_match_the_chat_composition() -> None:
    """R4 两个常量与聊天组装真值对账：五个封顶块之和 + 四个固定模板估算。"""
    assert (
        DIRECTIVES_MAX_CHARS
        + FACT_COMPOSE_MAX_CHARS
        + CORE_MEMORY_COMPOSE_MAX_CHARS
        + RELATIONSHIP_BLOCK_MAX_CHARS
        + SKILL_COMPOSE_MAX_CHARS
    ) == CHAT_INJECTION_BLOCK_TOKENS
    fixed_total = (
        estimate_text_tokens(render_charter())
        + estimate_text_tokens(render_constitution())
        + estimate_text_tokens(render_persona_contract("大肥鱼"))
        + estimate_text_tokens(render_output_protocol())
    )
    assert fixed_total == CHAT_FIXED_TEMPLATE_TOKENS
    assert chat_compose_floor() == CHAT_INJECTION_BLOCK_TOKENS + CHAT_FIXED_TEMPLATE_TOKENS
    assert affords_chat_compose(chat_compose_floor()) is False
    assert affords_chat_compose(chat_compose_floor() + 1) is True


def _tool_definition(name: str, description: str) -> ToolDefinitionModel:
    """构造工具定义（空 properties 的 object 形参面）。"""
    return ToolDefinitionModel(
        name=name,
        description=description,
        parameters=ToolParametersSchema.model_validate(
            {"type": "object", "properties": {}, "required": []}
        ),
    )


def _body_shape_payloads(tools: list[ToolDefinitionModel]) -> list[dict]:
    """工具定义 → 请求体载形态的数组（build_chat_request_body 同形）。"""
    return [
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


def _guard_fixture(tool_texts: list[str]) -> list[ChatMessageModel]:
    """构造守卫消息列表（system + user + assistant + 逐条 tool 反馈轮）。"""
    messages = [
        ChatMessageModel(role=ChatMessageRole.SYSTEM, content="字" * 600),
        ChatMessageModel(role=ChatMessageRole.USER, content="在吗"),
        ChatMessageModel(role=ChatMessageRole.ASSISTANT, content=""),
    ]
    for index, text in enumerate(tool_texts):
        messages.append(
            ChatMessageModel(
                role=ChatMessageRole.TOOL, content=text, tool_call_id=f"call-{index}"
            )
        )
    return messages


def _guard_cost(messages: list[ChatMessageModel], tools_tokens: int = 0) -> int:
    """整列估算成本（估算器 + 每消息固定开销 + 工具面）。"""
    return (
        prompt_text_tokens(messages)
        + MESSAGE_OVERHEAD_TOKENS * len(messages)
        + tools_tokens
    )


async def test_tools_schema_tokens_estimates_the_wire_shape() -> None:
    """工具面估算：无工具面为 0；单定义 = 体载 JSON 的估算；两定义可加。"""
    assert tools_schema_tokens(None) == 0
    assert tools_schema_tokens([]) == 0

    first = _tool_definition("web_search", "联网搜索")
    expected_first = estimate_text_tokens(
        json.dumps(
            _body_shape_payloads([first]), ensure_ascii=False, separators=(",", ":")
        )
    )
    assert tools_schema_tokens([first]) == expected_first

    second = _tool_definition("read_text", "读取网页正文")
    assert tools_schema_tokens([first, second]) == expected_first + tools_schema_tokens(
        [second]
    )


@pytest.mark.parametrize(
    ("input_budget", "expected"),
    [
        pytest.param(12288, 615, id="12288"),
        pytest.param(32768, 1639, id="32768"),
        pytest.param(122880, 6144, id="122880"),
        pytest.param(100, 5, id="100"),
        pytest.param(101, 6, id="101"),
        pytest.param(0, 0, id="0"),
    ],
)
async def test_input_reserve_tokens(input_budget: int, expected: int) -> None:
    """5% 保留：向上取整——12288→615 / 32768→1639 / 122880→6144 / 100→5 / 101→6 / 0→0。"""
    assert input_reserve_tokens(input_budget) == expected


@pytest.mark.parametrize(
    ("input_budget", "fixed", "per_event", "expected"),
    [
        pytest.param(12288, 537, 500, 22, id="small-entry-defaults"),
        pytest.param(12288, 1278, 500, 20, id="small-entry-probe-fixed"),
        pytest.param(32768, 537, 500, 61, id="mid-entry"),
        pytest.param(122880, 537, 500, 232, id="large-entry-caps-nothing"),
        pytest.param(5000, 537, 500, 8, id="tight-entry"),
        pytest.param(1000, 537, 500, 1, id="floor-at-one"),
    ],
)
async def test_budget_candidate_cap_table(
    input_budget: int, fixed: int, per_event: int, expected: int
) -> None:
    """候选数上限：``max(1, (输入预算 − 5% 保留 − 固定段) // 单事件)``。"""
    assert budget_candidate_cap(input_budget, fixed, per_event) == expected


@pytest.mark.parametrize(
    "case",
    [
        pytest.param("under-budget", id="under-budget"),
        pytest.param("oldest-blanked-input-unmutated", id="oldest-blanked-input-unmutated"),
        pytest.param("until-it-fits", id="until-it-fits"),
        pytest.param("only-tool-messages", id="only-tool-messages"),
        pytest.param("newest-last", id="newest-last"),
        pytest.param("tools-tokens-counted", id="tools-tokens-counted"),
        pytest.param("all-blanked-still-over", id="all-blanked-still-over"),
    ],
)
async def test_blank_oldest_tool_results(case: str) -> None:
    """发送前守卫：预算内不动 / 超预算清最老（输入不突变）/ 逐条清到落预算 /
    只动 tool 轮 / 最新最后清 / 工具面计入成本 / 清空仍超即全清并返回计数。"""
    marker = TOOL_RESULT_BUDGET_MARKER
    big = ["果" * 5000, "实" * 5000, "据" * 5000]
    messages = _guard_fixture(big)
    full_cost = _guard_cost(messages)
    if case == "under-budget":
        guarded, count = blank_oldest_tool_results(messages, full_cost)
        assert count == 0
        assert guarded == messages
    elif case == "oldest-blanked-input-unmutated":
        guarded, count = blank_oldest_tool_results(messages, full_cost - 1)
        assert count == 1
        assert guarded[3].content == marker
        assert guarded[4].content == big[1]
        assert guarded[5].content == big[2]
        assert messages[3].content == big[0]
    elif case == "until-it-fits":
        guarded, count = blank_oldest_tool_results(messages, full_cost // 2)
        assert count == 2
        assert _guard_cost(guarded) <= full_cost // 2
        assert guarded[3].content == marker
        assert guarded[4].content == marker
        assert guarded[5].content == big[2]
    elif case == "only-tool-messages":
        guarded, count = blank_oldest_tool_results(messages, 200)
        assert count == 3
        assert guarded[0].role == ChatMessageRole.SYSTEM
        assert guarded[0].content == "字" * 600
        assert guarded[1].content == "在吗"
        assert guarded[2].role == ChatMessageRole.ASSISTANT
        assert guarded[2].content == ""
        assert all(message.role == ChatMessageRole.TOOL for message in guarded[3:])
    elif case == "newest-last":
        guarded, count = blank_oldest_tool_results(messages, 6000)
        assert count == 2
        assert guarded[3].content == marker
        assert guarded[4].content == marker
        assert guarded[5].content == big[2]
    elif case == "tools-tokens-counted":
        single = _guard_fixture(big[:1])
        tools_tokens = 37
        cost_with_tools = _guard_cost(single, tools_tokens)
        guarded, count = blank_oldest_tool_results(
            single, cost_with_tools - 1, tools_tokens=tools_tokens
        )
        assert count == 1
        untouched, count_untouched = blank_oldest_tool_results(
            single, cost_with_tools - 1, tools_tokens=0
        )
        assert count_untouched == 0
        assert untouched == single
    else:
        guarded, count = blank_oldest_tool_results(messages, 10)
        assert count == 3
        assert all(message.content == marker for message in guarded[3:])
        assert guarded[3].tool_call_id == "call-0"
        assert guarded[5].tool_call_id == "call-2"
