"""harness/llm limits 测试——上限派生纯函数与 R4 组装地板（A-1 / A-2）。

覆盖：请求 ``max_tokens`` 的派生规则（A-1：调用方值优先、缺省回落输出帽、
截到帽、下限 1）；输入预算（A-2：``min(I, C − m)``）；提示词文本估算
（字符串内容整体 / 文本分块累计 / 图片分块不计）；base64 长度帽公式；
``COMPOSE_BLOCK_`` 配置类与组装地板（五个字符帽常量 + 四个固定模板、
env 覆写与边界、满块组装成本对账、旧居清空）；按预算裁剪面
（5% 保留 / 工具面估算 / 最老工具结果清空 / 候选数上限）。
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from packages.harness.chat.chat_models import ChatSessionStateModel, ChatTurnModel
from packages.harness.chat.prompts import (
    render_charter,
    render_constitution,
    render_output_protocol,
    render_persona_contract,
)
from packages.harness.chat.service import compose_messages
from packages.harness.core.text_tokens import estimate_text_tokens
from packages.harness.llm.limits import (
    CHAT_FIXED_TEMPLATE_TOKENS,
    CORE_MEMORY_COMPOSE_MAX_CHARS,
    DIRECTIVES_MAX_CHARS,
    FACT_COMPOSE_MAX_CHARS,
    MESSAGE_OVERHEAD_TOKENS,
    RELATIONSHIP_BLOCK_MAX_CHARS,
    SKILL_COMPOSE_MAX_CHARS,
    TOOL_RESULT_BUDGET_MARKER,
    ComposeBlockSettings,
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
from packages.harness.persona.chara_card import CharaCardModel
from packages.harness.persona.core_memory_models import (
    CORE_BLOCK_ORDER,
    CoreMemoryActor,
    CoreMemoryBlockDTO,
)
from packages.harness.persona.relationship_models import (
    RelationshipEventModel,
    RelationshipStage,
    RelationshipSummaryModel,
)
from packages.harness.persona.skills_models import SkillRecordDTO, SkillSource, SkillStatus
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


async def test_compose_block_settings_defaults_env_and_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    """配置类：五个字段缺省等于内置常量；env 覆写只动目标字段；0 / 负数 / 非数字在字段边界拒绝且点名该字段。"""
    settings = ComposeBlockSettings()
    assert settings.directives_max_chars == 2000
    assert settings.facts_max_chars == 1500
    assert settings.core_memory_max_chars == 8192
    assert settings.relationship_max_chars == 1200
    assert settings.skills_max_chars == 2000

    monkeypatch.setenv("COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS", "4400")
    raised = ComposeBlockSettings()
    assert raised.core_memory_max_chars == 4400
    assert raised.directives_max_chars == 2000
    assert raised.facts_max_chars == 1500
    assert raised.relationship_max_chars == 1200
    assert raised.skills_max_chars == 2000

    for bad in ("0", "-5", "abc"):
        monkeypatch.setenv("COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS", bad)
        with pytest.raises(ValidationError) as exc_info:
            ComposeBlockSettings()
        assert any(
            error["loc"] == ("core_memory_max_chars",)
            for error in exc_info.value.errors()
        )


async def test_chat_compose_floor_follows_the_block_settings() -> None:
    """组装地板：缺省 15494（配置实例同值）；核心记忆帽 4400 时 11702；两份地板的进出裁决一致。"""
    assert chat_compose_floor() == 15494
    assert chat_compose_floor(ComposeBlockSettings()) == 15494
    raised = ComposeBlockSettings(core_memory_max_chars=4400)
    assert chat_compose_floor(raised) == 11702
    assert affords_chat_compose(chat_compose_floor()) is False
    assert affords_chat_compose(chat_compose_floor() + 1) is True
    assert affords_chat_compose(chat_compose_floor(raised), block_settings=raised) is False
    assert affords_chat_compose(chat_compose_floor(raised) + 1, block_settings=raised) is True


def _brim_state() -> ChatSessionStateModel:
    """满块对账的会话状态（卡名「大肥鱼」+ 单条 user 回合「在吗」）。"""
    return ChatSessionStateModel(
        persona_id=7,
        persona_name="test-persona",
        display_name="测试人格",
        card=CharaCardModel(name="大肥鱼"),
        turns=[ChatTurnModel(role=ChatMessageRole.USER, content="在吗")],
    )


def _brim_directives() -> list[str]:
    """满块长期指令：九条 199 字符 + 180 字符 + 200 字符（第十一条触发截断说明）。"""
    return [f"指{index:02d}" + "令" * 196 for index in range(9)] + ["令" * 180, "令" * 200]


def _brim_facts() -> list[str]:
    """满块人物事实：读取面形态的十二行注入行（【偏好】+ 好NN + 的 × 117）。"""
    return [f"【偏好】好{index:02d}" + "的" * 117 for index in range(12)]


def _brim_core_memory() -> list[CoreMemoryBlockDTO]:
    """满块核心记忆：固定块序四块、每块正文 2000 字符、全部锁定。"""
    return [
        CoreMemoryBlockDTO(
            id=index + 1,
            block=key,
            content="记" * 2000,
            locked=True,
            version=1,
            updated_by=CoreMemoryActor.OWNER,
            last_edited_session_id=None,
            created_at=1,
            updated_at=1,
        )
        for index, key in enumerate(CORE_BLOCK_ORDER)
    ]


def _brim_relationship() -> RelationshipSummaryModel:
    """满块关系摘要：亲近 / 等级 2 / 四十条 99 字符事件 + 80 字符边界。"""
    return RelationshipSummaryModel(
        stage=RelationshipStage.CLOSE,
        intimacy_level=2,
        score=42.0,
        event_count=40,
        recent_events=[
            RelationshipEventModel(
                fact_id=index + 1,
                summary=f"变{index:02d}" + "化" * 96,
                importance=5.0,
                ts_ms=1000 + index,
            )
            for index in range(40)
        ],
        boundaries=["边" * 80],
        generated_at_ms=9999,
    )


def _brim_skills() -> list[SkillRecordDTO]:
    """满块相关技能：两条 3000 字符技能（技能1 / 技能2）。"""

    def _skill(skill_id: int, name: str) -> SkillRecordDTO:
        return SkillRecordDTO(
            id=skill_id,
            name=name,
            slug=f"skill-{skill_id}",
            description="何时使用",
            triggers=["触发"],
            content="能" * 3000,
            status=SkillStatus.ACTIVE,
            source=SkillSource.MANUAL,
            confidence=0.9,
            use_count=1,
            last_used_ms=None,
            version=1,
            created_at=1,
            updated_at=1,
        )

    return [_skill(1, "技能1"), _skill(2, "技能2")]


async def test_chat_compose_constants_match_the_chat_composition() -> None:
    """五个字符帽常量之和构成地板的注入块份额；四个固定模板估算 602；满块组装 15311 token 落在地板之下。"""
    assert chat_compose_floor() - CHAT_FIXED_TEMPLATE_TOKENS == (
        DIRECTIVES_MAX_CHARS
        + FACT_COMPOSE_MAX_CHARS
        + CORE_MEMORY_COMPOSE_MAX_CHARS
        + RELATIONSHIP_BLOCK_MAX_CHARS
        + SKILL_COMPOSE_MAX_CHARS
    )
    fixed_total = (
        estimate_text_tokens(render_charter())
        + estimate_text_tokens(render_constitution())
        + estimate_text_tokens(render_persona_contract("大肥鱼"))
        + estimate_text_tokens(render_output_protocol())
    )
    assert fixed_total == CHAT_FIXED_TEMPLATE_TOKENS
    assert chat_compose_floor() == (
        DIRECTIVES_MAX_CHARS
        + FACT_COMPOSE_MAX_CHARS
        + CORE_MEMORY_COMPOSE_MAX_CHARS
        + RELATIONSHIP_BLOCK_MAX_CHARS
        + SKILL_COMPOSE_MAX_CHARS
        + CHAT_FIXED_TEMPLATE_TOKENS
    )
    assert affords_chat_compose(chat_compose_floor()) is False
    assert affords_chat_compose(chat_compose_floor() + 1) is True

    empty = compose_messages(_brim_state(), wrap_current_message=False)
    assert empty.estimated_system_tokens == 646
    assert len(empty.system_prompt) == 775
    full = compose_messages(
        _brim_state(),
        wrap_current_message=False,
        directives=_brim_directives(),
        facts=_brim_facts(),
        core_memory=_brim_core_memory(),
        relationship=_brim_relationship(),
        skills=_brim_skills(),
    )
    assert full.estimated_system_tokens == 15311
    assert len(full.system_prompt) == 15605
    assert full.estimated_system_tokens < chat_compose_floor()


async def test_the_old_homes_no_longer_export_the_caps() -> None:
    """字符帽常量搬家的旧居清空：五个旧模块不再携带常量，llm.limits 承接五个名字与配置类。"""
    import packages.harness.chat.prompts as chat_prompts
    import packages.harness.llm.limits as llm_limits
    import packages.harness.persona.core_memory_models as core_memory_models
    import packages.harness.persona.facts_models as facts_models
    import packages.harness.persona.relationship_models as relationship_models
    import packages.harness.persona.skills_models as skills_models

    assert not hasattr(chat_prompts, "DIRECTIVES_MAX_CHARS")
    assert not hasattr(core_memory_models, "CORE_MEMORY_COMPOSE_MAX_CHARS")
    assert not hasattr(facts_models, "FACT_COMPOSE_MAX_CHARS")
    assert not hasattr(relationship_models, "RELATIONSHIP_BLOCK_MAX_CHARS")
    assert not hasattr(skills_models, "SKILL_COMPOSE_MAX_CHARS")
    for name in (
        "DIRECTIVES_MAX_CHARS",
        "FACT_COMPOSE_MAX_CHARS",
        "CORE_MEMORY_COMPOSE_MAX_CHARS",
        "RELATIONSHIP_BLOCK_MAX_CHARS",
        "SKILL_COMPOSE_MAX_CHARS",
        "ComposeBlockSettings",
        "ContextBudgetModel",
    ):
        assert name in llm_limits.__all__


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
