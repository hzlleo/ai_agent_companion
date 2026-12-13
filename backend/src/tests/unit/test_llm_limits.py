"""harness/llm limits 测试——上限派生纯函数与 R4 地板常量（A-1 / A-2）。

覆盖：请求 ``max_tokens`` 的派生规则（A-1：调用方值优先、缺省回落输出帽、
截到帽、下限 1）；输入预算（A-2：``min(I, C − m)``）；提示词文本估算
（字符串内容整体 / 文本分块累计 / 图片分块不计）；base64 长度帽公式；
R4 两个常量与聊天组装的真值对账（五个封顶块 + 四个固定模板）。
"""

from __future__ import annotations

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
    affords_chat_compose,
    base64_length_cap,
    chat_compose_floor,
    input_budget_tokens,
    limits_for_request,
    prompt_text_tokens,
    request_max_tokens,
)
from packages.harness.llm.llm_models import (
    ChatMessageModel,
    ChatMessageRole,
    ChatRequestParams,
    ImageContentPart,
    TextContentPart,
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
