"""harness/chat service + chat_models 测试——组装契约 / 网关直通 / 会话态。

测试策略：假网关（记录组装消息与调用参数——零真实网络）+ 直供人格
记录（不走 DB 的组装面）；create_session 查库路径经共享 SQLite fixture
走真实 PersonaService。组装断言覆盖：正典字段 / 世界书（constant 恒注 /
关键词触发 + scan_depth 窗口 / selective / 大小写 / token 预算截断）/
历史后再注入位置 / purpose 与 persona_id 直通 / 流式聚合与提前终止。
高级触发增补：世界书回合状态功能式推进（compose 携带 + 服务回存闭环）、
种子 rng 概率门、冷却阻塞-解禁会话循环（算法链纯函数面见
test_chat_world_book.py）。
"""

from __future__ import annotations

import ast
import json
import random
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

import packages.harness.memory.orm as memory_orm  # noqa: F401  模型注册副作用导入（共享建表）
import packages.harness.persona.core_memory_orm as core_memory_orm  # noqa: F401  模型注册副作用导入（共享建表）
from packages.harness.chat.chat_models import (
    ChatSessionStateModel,
    ChatTurnModel,
    MessageCompositionResult,
)
from packages.harness.chat.prompts import (
    DIRECTIVES_TRUNCATION_NOTE,
    UNTRUSTED_LABEL_OWNER,
    WORLD_BOOK_SECTION_SEPARATOR,
)
from packages.harness.chat.service import (
    ChatService,
    compose_messages,
)
from packages.harness.config.model_entry import ModelRole
from packages.harness.config.model_resolver import ModelResolver
from packages.harness.core.dtos import PageResponse
from packages.harness.core.errors import BusinessException
from packages.harness.core.text_tokens import estimate_text_tokens
from packages.harness.database.engine import db_engine_holder
from packages.harness.llm.limits import (
    TOOL_RESULT_BUDGET_MARKER,
    ComposeBlockSettings,
    ContextBudgetModel,
    limits_for_request,
    prompt_text_tokens,
)
from packages.harness.llm.llm_models import (
    ChatMessageModel,
    ChatMessageRole,
    ChatResponseModel,
    ChatStreamChunkModel,
    ToolParametersSchema,
)
from packages.harness.memory.service import ChatSessionService
from packages.harness.persona.chara_card import (
    CharaBookEntryModel,
    CharaBookModel,
    CharaCardModel,
)
from packages.harness.persona.core_memory import CoreMemoryService
from packages.harness.persona.core_memory_models import (
    CORE_BLOCK_ORDER,
    CoreBlockKey,
    CoreMemoryActor,
    CoreMemoryBlockDTO,
    OwnerEditModel,
)
from packages.harness.persona.dtos import PersonaCreateDTO, PersonaRecordDTO
from packages.harness.persona.facts_models import FactQueryDTO, FactRecordDTO
from packages.harness.persona.relationship_models import (
    RelationshipEventModel,
    RelationshipStage,
    RelationshipSummaryModel,
)
from packages.harness.persona.service import PersonaService, bind_persona_context
from packages.harness.persona.skills_models import SkillRecordDTO, SkillSource, SkillStatus
from packages.harness.tools.tool_models import (
    ToolCallRequestModel,
    ToolResultModel,
    ToolSpecModel,
)
from tests.unit.test_llm_gateway import (
    RecordingUsageRecorder,
    _entry,
    _gateway,
    _make_pool_manager,
    _ok_response,
)


def _compose_message_call_sites(source: str) -> list[str]:
    """枚举源码中对 ``compose_messages`` 的直接调用点（含别名 / 属性形态）。

    覆盖三种绕过形态：直接名字调用、``from ... import compose_messages as
    <别名>`` 后以别名调用、``<对象>.compose_messages(...)`` 属性调用；扫描
    整个模块 AST（含模块层语句），返回所在函数名（模块层记 ``<module>``）。

    Args:
        source: 待扫描的 Python 源码文本。

    Returns:
        直接调用点列表（元素为所在函数名 / ``<module>``；按 AST 遍历序）。
    """
    tree = ast.parse(source)
    local_names = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.name == "compose_messages"
    }
    local_names.add("compose_messages")

    owners: dict[int, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for child in ast.walk(node):
                if isinstance(child, ast.Call):
                    owners[id(child)] = node.name
    sites: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        matched = (
            isinstance(target, ast.Name) and target.id in local_names
        ) or (isinstance(target, ast.Attribute) and target.attr == "compose_messages")
        if matched:
            sites.append(owners.get(id(node), "<module>"))
    return sites


class FakeGateway:
    """假 LLM 网关——记录调用参数与组装消息；可注入回复 / 故障。"""

    def __init__(
        self,
        *,
        response_content: str = "假回复内容",
        stream_parts: Sequence[str] = ("早", "安", "呀"),
        error: Exception | None = None,
    ) -> None:
        """初始化假网关。

        Args:
            response_content: 非流式回复文本。
            stream_parts: 流式增量块序列。
            error: 故障注入（每次调用抛出该异常）。
        """
        self.response_content = response_content
        self.stream_parts = list(stream_parts)
        self.error = error
        self.chat_calls: list[dict[str, Any]] = []
        self.stream_calls: list[dict[str, Any]] = []

    def resolve_limits(
        self,
        role: Any,
        *,
        purpose: str | None = None,
        intimacy_level: int | None = None,
        params: Any = None,
    ) -> ContextBudgetModel:
        """返回默认大条目的预算快照（真实网关纯查询的同形替身——既有断言零变更）。"""
        return limits_for_request(131072, 122880, 8192, None)[0]

    async def chat_by_role(
        self,
        role: ModelRole | str,
        messages: Sequence[ChatMessageModel],
        params: Any = None,
        *,
        persona_id: str | None = None,
        purpose: str | None = None,
        request_id: str | None = None,
        **kwargs: Any,
    ) -> ChatResponseModel:
        """非流式假调用（记录参数）。"""
        self.chat_calls.append(
            {
                "role": role,
                "messages": list(messages),
                "persona_id": persona_id,
                "purpose": purpose,
                "request_id": request_id,
                **kwargs,
            }
        )
        if self.error is not None:
            raise self.error
        return ChatResponseModel(content=self.response_content)

    async def stream_by_role(
        self,
        role: ModelRole | str,
        messages: Sequence[ChatMessageModel],
        params: Any = None,
        *,
        persona_id: str | None = None,
        purpose: str | None = None,
        request_id: str | None = None,
        **kwargs: Any,
    ) -> AsyncGenerator[ChatStreamChunkModel, None]:
        """流式假调用（记录参数 + 逐块产出）。"""
        self.stream_calls.append(
            {
                "role": role,
                "messages": list(messages),
                "persona_id": persona_id,
                "purpose": purpose,
                "request_id": request_id,
                **kwargs,
            }
        )
        if self.error is not None:
            raise self.error
        for part in self.stream_parts:
            yield ChatStreamChunkModel(content=part)
        yield ChatStreamChunkModel(content="", usage=None)


def _card(**overrides: Any) -> CharaCardModel:
    """组装测试人格卡片（chara card 字段可覆写）。"""
    fields: dict[str, Any] = {
        "name": "大肥鱼",
        "description": "一条圆滚滚的橘色胖鱼，最喜欢小鱼干。",
        "personality": "元气、贪吃、爱撒娇，语气软软的。",
        "scenario": "周末午后的鱼缸边，阳光正好。",
        "first_mes": "你回来啦！今天有没有想我？",
        "post_history_instructions": "回复保持简短，多用亲昵语气词。",
        "character_book": None,
    }
    fields.update(overrides)
    return CharaCardModel.model_validate(fields)


def _record(**card_overrides: Any) -> PersonaRecordDTO:
    """直供人格记录（不走 DB——组装面测试形态）。"""
    return PersonaRecordDTO(
        id=7,
        name="feiyu",
        display_name="大肥鱼",
        status="active",
        is_primary=True,
        card=_card(**card_overrides),
        created_at=1700000000000,
        updated_at=1700000000000,
    )


async def _make_state(**card_overrides: Any) -> ChatSessionStateModel:
    """直供记录 → 会话状态（测试铺底辅助）。"""
    service = ChatService(gateway=FakeGateway())
    return await service.create_session(persona=_record(**card_overrides))


def _book(**entry_overrides: Any) -> CharaBookModel:
    """构造世界书（条目 / scan_depth / token_budget 可覆写）。"""
    fields: dict[str, Any] = {
        "name": "测试世界书",
        "scan_depth": None,
        "token_budget": None,
        "entries": [],
    }
    fields.update(entry_overrides)
    return CharaBookModel.model_validate(fields)


# ---------------------------------------------------------------------------
# compose_messages——组装契约（纯函数直调）
# ---------------------------------------------------------------------------


async def test_compose_system_prompt_contains_card_fields() -> None:
    """system 首块：章程 + 正典四段（name/描述/性格/场景）均在。"""
    state = await _make_state()
    result = compose_messages(state, wrap_current_message=False)
    system = result.messages[0]
    assert system.role == ChatMessageRole.SYSTEM
    assert "【会话章程】" in system.content
    assert "你现在扮演「大肥鱼」" in system.content
    assert "一条圆滚滚的橘色胖鱼" in system.content
    assert "元气、贪吃、爱撒娇" in system.content
    assert "周末午后的鱼缸边" in system.content
    assert result.system_prompt == system.content


async def test_compose_constant_entries_always_injected() -> None:
    """constant 条目恒注入（无关键词 / 无历史 / 有预算均注入）。"""
    state = await _make_state(
        character_book=_book(
            token_budget=1,
            entries=[
                CharaBookEntryModel(keys=[], content="世界观保底设定", constant=True),
            ],
        )
    )
    result = compose_messages(state, wrap_current_message=False)
    assert "世界观保底设定" in result.system_prompt
    assert result.included_book_entries == 1


async def test_compose_keyword_entry_requires_keyword_in_scan_window() -> None:
    """关键词条目：窗口内命中注入；窗口外 / 无关键词不注入。"""
    state = await _make_state(
        character_book=_book(
            scan_depth=2,
            entries=[CharaBookEntryModel(keys=["公园"], content="公园的傍晚设定")],
        )
    )
    # 历史 4 回合，"公园" 只出现在倒数第 3 回合（scan_depth=2 窗口外）。
    state.append_turn(ChatMessageRole.ASSISTANT, "你回来啦！")
    state.append_turn(ChatMessageRole.USER, "上次我们去公园玩得很开心")
    state.append_turn(ChatMessageRole.ASSISTANT, "是呀，夕阳很好看。")
    state.append_turn(ChatMessageRole.USER, "今天忙什么呢")
    away = compose_messages(state, wrap_current_message=False)
    assert "公园的傍晚设定" not in away.system_prompt
    assert away.included_book_entries == 0

    # 关键词出现在最新回合（窗口内）→ 注入。
    state.append_turn(ChatMessageRole.USER, "傍晚想去公园走走")
    near = compose_messages(state, wrap_current_message=False)
    assert "公园的傍晚设定" in near.system_prompt
    assert near.included_book_entries == 1


async def test_compose_keyword_entry_absent_keyword_not_injected() -> None:
    """无关键词命中：条目不注入。"""
    state = await _make_state(
        character_book=_book(entries=[CharaBookEntryModel(keys=["图书馆"], content="图书馆设定")])
    )
    state.append_turn(ChatMessageRole.USER, "今天吃了小鱼干")
    result = compose_messages(state, wrap_current_message=False)
    assert "图书馆设定" not in result.system_prompt


async def test_compose_selective_entry_needs_secondary_key() -> None:
    """selective 条目：主键命中 + 副键命中才注入；缺副键不注入。"""
    entries = [
        CharaBookEntryModel(
            keys=["晚饭"],
            secondary_keys=["小鱼干"],
            content="晚饭与小鱼干的设定",
            selective=True,
        ),
    ]
    only_primary = await _make_state(character_book=_book(entries=entries))
    only_primary.append_turn(ChatMessageRole.USER, "晚饭吃什么")
    assert "晚饭与小鱼干的设定" not in compose_messages(only_primary, wrap_current_message=False).system_prompt

    both_keys = await _make_state(character_book=_book(entries=entries))
    both_keys.append_turn(ChatMessageRole.USER, "晚饭想吃小鱼干")
    assert "晚饭与小鱼干的设定" in compose_messages(both_keys, wrap_current_message=False).system_prompt


async def test_compose_case_sensitive_matching() -> None:
    """大小写敏感性：case_sensitive 条目不命中大小写不同的扫描文本。"""
    entries = [
        CharaBookEntryModel(keys=["Park"], content="Park 设定", case_sensitive=True),
        CharaBookEntryModel(keys=["zoo"], content="zoo 设定"),
    ]
    state = await _make_state(character_book=_book(entries=entries))
    state.append_turn(ChatMessageRole.USER, "i went to the park and the ZOO today")
    result = compose_messages(state, wrap_current_message=False)
    assert "Park 设定" not in result.system_prompt
    assert "zoo 设定" in result.system_prompt


async def test_compose_token_budget_truncates_keyword_entries() -> None:
    """token 预算：超预算关键词条目截断（其后关键词条目不再注入）。"""
    entries = [
        # 每条约 10 token（10 个 CJK 字符）。
        CharaBookEntryModel(keys=["甲"], content="甲条目设定文本共计十字"),
        CharaBookEntryModel(keys=["乙"], content="乙条目设定文本共计十字"),
        CharaBookEntryModel(keys=["丙"], content="丙条目设定文本共计十字"),
    ]
    state = await _make_state(character_book=_book(token_budget=15, entries=entries))
    state.append_turn(ChatMessageRole.USER, "聊聊甲乙丙")
    result = compose_messages(state, wrap_current_message=False)
    assert "甲条目设定文本共计十字" in result.system_prompt
    # 乙（10 token）累计 20 > 15 → 截断；丙在乙之后 → 一并不注入。
    assert "乙条目设定文本共计十字" not in result.system_prompt
    assert "丙条目设定文本共计十字" not in result.system_prompt
    assert result.included_book_entries == 1


async def test_compose_entry_position_and_insertion_order() -> None:
    """条目位置与次序：before_char 在人格正典前 / after_char 在后；
    同位置内 insertion_order 升序。"""
    entries = [
        CharaBookEntryModel(keys=["行为"], content="行为补充条目", insertion_order=100),
        CharaBookEntryModel(
            keys=["世界"],
            content="世界观背景条目",
            insertion_order=50,
            position="before_char",
        ),
        CharaBookEntryModel(
            keys=["地理"],
            content="地理背景条目",
            insertion_order=10,
            position="before_char",
        ),
    ]
    state = await _make_state(character_book=_book(entries=entries))
    state.append_turn(ChatMessageRole.USER, "聊聊世界观地理和行为")
    system = compose_messages(state, wrap_current_message=False).system_prompt
    assert system.index("地理背景条目") < system.index("世界观背景条目")
    assert system.index("世界观背景条目") < system.index("你现在扮演「大肥鱼」")
    assert system.index("你现在扮演「大肥鱼」") < system.index("行为补充条目")


async def test_compose_post_history_after_last_history_turn() -> None:
    """历史后再注入：位于最后一条历史回合之后（末位 system 块）。"""
    state = await _make_state()
    state.append_turn(ChatMessageRole.ASSISTANT, "你回来啦！")
    state.append_turn(ChatMessageRole.USER, "在吗")
    result = compose_messages(state, wrap_current_message=False)
    assert result.post_history_message is not None
    last = result.messages[-1]
    assert last.role == ChatMessageRole.SYSTEM
    assert "回复保持简短，多用亲昵语气词。" in last.content
    # 末块之前是最后的历史回合（user），而非 system 首块。
    prior = result.messages[-2]
    assert prior.role == ChatMessageRole.USER
    assert prior.content == "在吗"


async def test_compose_without_post_history_instructions() -> None:
    """卡片未声明 PHI：无末位 system 块（post_history_message=None）。"""
    state = await _make_state(post_history_instructions="")
    state.append_turn(ChatMessageRole.USER, "在吗")
    result = compose_messages(state, wrap_current_message=False)
    assert result.post_history_message is None
    assert result.messages[-1].role == ChatMessageRole.USER


async def test_compose_maps_turns_in_order() -> None:
    """历史回合按时间序映射为传输消息（含开场白 assistant 回合）。"""
    state = await _make_state()
    state.append_turn(ChatMessageRole.ASSISTANT, "开场白")
    state.append_turn(ChatMessageRole.USER, "第一句")
    state.append_turn(ChatMessageRole.ASSISTANT, "第一答")
    state.append_turn(ChatMessageRole.USER, "第二句")
    result = compose_messages(state, wrap_current_message=False)
    roles = [message.role for message in result.messages]
    assert roles == [
        ChatMessageRole.SYSTEM,
        ChatMessageRole.ASSISTANT,
        ChatMessageRole.USER,
        ChatMessageRole.ASSISTANT,
        ChatMessageRole.USER,
        ChatMessageRole.SYSTEM,  # 历史后再注入
    ]
    assert result.estimated_system_tokens == estimate_text_tokens(result.system_prompt)


# ---------------------------------------------------------------------------
# ChatService——网关直通 / 会话态
# ---------------------------------------------------------------------------


async def test_reply_passes_role_purpose_and_persona_id() -> None:
    """网关直通：role=chat、purpose=chat、persona_id 字符串直传。"""
    gateway = FakeGateway()
    service = ChatService(gateway=gateway)
    state = await service.create_session(persona=_record())
    content = await service.reply(state, "在吗")
    assert content == "假回复内容"
    assert len(gateway.chat_calls) == 1
    call = gateway.chat_calls[0]
    assert call["role"] in (ModelRole.CHAT, "chat")
    assert str(call["role"]) == "chat"
    assert call["purpose"] == "chat"
    assert call["persona_id"] == "7"
    composed = call["messages"]
    assert composed[0].role == ChatMessageRole.SYSTEM
    assert composed[-1].content is not None
    # 用户回合与助手回合均已入历史。
    assert [turn.role for turn in state.turns] == [
        ChatMessageRole.USER,
        ChatMessageRole.ASSISTANT,
    ]


async def test_reply_empty_input_rejected() -> None:
    """空输入边界：空白用户文本拒绝（VALIDATION_ERROR）。"""
    service = ChatService(gateway=FakeGateway())
    state = await service.create_session(persona=_record())
    with pytest.raises(BusinessException) as exc_info:
        await service.reply(state, "   ")
    assert exc_info.value.code == "VALIDATION_ERROR"


async def test_reply_empty_model_response_rejected() -> None:
    """模型空回复：LLM_CALL_FAILED（不入助手回合）。"""
    gateway = FakeGateway(response_content="   ")
    service = ChatService(gateway=gateway)
    state = await service.create_session(persona=_record())
    with pytest.raises(BusinessException) as exc_info:
        await service.reply(state, "在吗")
    assert exc_info.value.code == "LLM_CALL_FAILED"
    assert [turn.role for turn in state.turns] == [ChatMessageRole.USER]


async def test_stream_reply_aggregates_and_appends_turn() -> None:
    """流式聚合：无句末边界的短回复在流末整块交付 + 全文入助手回合 + 参数直通。"""
    gateway = FakeGateway(stream_parts=("早", "安", "呀"))
    service = ChatService(gateway=gateway)
    state = await service.create_session(persona=_record())
    tokens: list[str] = []
    async for token in service.stream_reply(state, "在吗"):
        tokens.append(token)
    assert tokens == ["早安呀"]
    assert state.turns[-1].role == ChatMessageRole.ASSISTANT
    assert state.turns[-1].content == "早安呀"
    call = gateway.stream_calls[0]
    assert call["purpose"] == "chat"
    assert call["persona_id"] == "7"


async def test_stream_reply_early_termination_keeps_history_clean() -> None:
    """提前终止：半截回复不入历史（仅保留用户回合）。"""
    gateway = FakeGateway(stream_parts=("早", "安", "呀"))
    service = ChatService(gateway=gateway)
    state = await service.create_session(persona=_record())
    async for token in service.stream_reply(state, "在吗"):
        assert token == "早安呀"
        break
    assert [turn.role for turn in state.turns] == [ChatMessageRole.USER]
    assert state.turns[0].content == "在吗"


async def test_stream_reply_empty_stream_rejected() -> None:
    """空流：聚合为空 → LLM_CALL_FAILED。"""
    gateway = FakeGateway(stream_parts=("", ""))
    service = ChatService(gateway=gateway)
    state = await service.create_session(persona=_record())
    with pytest.raises(BusinessException) as exc_info:
        async for _token in service.stream_reply(state, "在吗"):
            pass
    assert exc_info.value.code == "LLM_CALL_FAILED"


async def test_opening_uses_first_mes_and_appends_turn() -> None:
    """开场白：卡片 first_mes 优先 + 追加为首个 assistant 回合。"""
    service = ChatService(gateway=FakeGateway())
    state = await service.create_session(persona=_record())
    greeting = service.opening(state)
    assert greeting == "你回来啦！今天有没有想我？"
    assert state.turns[0].role == ChatMessageRole.ASSISTANT
    assert state.turns[0].content == greeting


async def test_opening_fallback_when_first_mes_empty() -> None:
    """开场白兜底：first_mes 为空 → prompts 兜底模板（含称呼名）。"""
    service = ChatService(gateway=FakeGateway())
    state = await service.create_session(persona=_record(first_mes=""))
    greeting = service.opening(state)
    assert "大肥鱼" in greeting
    assert "今天想聊点什么" in greeting


async def test_opening_idempotent_with_existing_assistant_turn() -> None:
    """幂等入口：已有 assistant 回合时返回其内容（不重复追加）。"""
    service = ChatService(gateway=FakeGateway())
    state = await service.create_session(persona=_record())
    first = service.opening(state)
    again = service.opening(state)
    assert again == first
    assert len(state.turns) == 1


async def test_history_returns_copy_and_clear_resets() -> None:
    """历史读取副本 + clear 清空（人格绑定保留）。"""
    service = ChatService(gateway=FakeGateway())
    state = await service.create_session(persona=_record())
    service.opening(state)
    turns = service.history(state)
    assert len(turns) == 1
    turns.clear()
    assert len(state.turns) == 1  # 副本——外部修改不影响会话态
    service.clear_history(state)
    assert service.history(state) == []
    assert state.persona_id == 7


async def test_state_caps_sliding_window_and_turn_truncation() -> None:
    """结构性上限：回合数滑动窗口 + 单回合字符截断。"""
    service = ChatService(gateway=FakeGateway())
    state = await service.create_session(persona=_record())
    state.max_history_turns = 3
    for index in range(5):
        state.append_turn(ChatMessageRole.USER, f"第{index}句")
    assert len(state.turns) == 3
    assert state.turns[0].content == "第2句"

    state.max_turn_chars = 4
    truncated = state.append_turn(ChatMessageRole.USER, "这是一段超长的用户输入")
    assert truncated.content == "这是一段"
    with pytest.raises(ValueError, match="不能为空"):
        state.append_turn(ChatMessageRole.USER, "   ")


async def test_create_session_requires_persona_or_db() -> None:
    """既无显式人格也无数据库会话：INTERNAL_ERROR fail loud。"""
    service = ChatService(gateway=FakeGateway())
    with pytest.raises(BusinessException) as exc_info:
        await service.create_session()
    assert exc_info.value.code == "INTERNAL_ERROR"


async def test_create_session_no_primary_persona(db_session: AsyncSession) -> None:
    """查库路径无主人格：NOT_FOUND（空库真实路径——服务层清晰中文错误）。"""
    service = ChatService(gateway=FakeGateway(), persona_service=PersonaService())
    with pytest.raises(BusinessException) as exc_info:
        await service.create_session(db_session=db_session)
    assert exc_info.value.code == "NOT_FOUND"
    assert "主人格" in exc_info.value.message


async def test_create_session_from_primary_persona(db_session: AsyncSession) -> None:
    """查库路径：主人格 → 会话绑定其正典快照。"""
    persona_service = PersonaService()
    created = await persona_service.create(
        db_session,
        PersonaCreateDTO.model_validate(
            {
                "name": "chat-target",
                "status": "active",
                "card": {
                    "name": "小夜",
                    "description": "安静的夜猫子",
                    "personality": "温柔",
                    "first_mes": "晚上好呀。",
                },
            }
        ),
    )
    await persona_service.set_primary(db_session, created.id)

    service = ChatService(gateway=FakeGateway(), persona_service=persona_service)
    state = await service.create_session(db_session=db_session)
    assert state.persona_id == created.id
    assert state.persona_name == "chat-target"
    assert state.card.name == "小夜"
    assert state.display_name == "小夜"
    assert state.turns == []


async def test_message_composition_result_contract() -> None:
    """组装结果契约面：字段齐备（观测元数据）。"""
    state = await _make_state(
        character_book=_book(entries=[CharaBookEntryModel(content="保底设定", constant=True)])
    )
    state.append_turn(ChatMessageRole.USER, "在吗")
    result = compose_messages(state, wrap_current_message=False)
    assert isinstance(result, MessageCompositionResult)
    assert result.included_book_entries == 1
    assert result.estimated_system_tokens > 0
    assert all(isinstance(turn, ChatTurnModel) for turn in state.turns)


# ---------------------------------------------------------------------------
# 世界书高级触发——组装 / 会话循环集成（算法链纯函数面见
# test_chat_world_book.py；此处锁定 compose 消费与 ChatService 回存）
# ---------------------------------------------------------------------------


async def test_compose_advances_world_book_turn_state_functionally() -> None:
    """组装功能式推进：结果携带 +1 回合状态与注入记录；入参态不变更。"""
    state = await _make_state(
        character_book=_book(
            entries=[CharaBookEntryModel(keys=["问候"], content="问候条目", cooldown_turns=2)]
        )
    )
    state.append_turn(ChatMessageRole.USER, "打个问候")
    before_state = state.world_book_state.model_copy(deep=True)
    result = compose_messages(state, wrap_current_message=False)
    assert "问候条目" in result.system_prompt
    assert result.world_book_state.compose_turn == 1
    assert result.world_book_state.injected_turns == {0: 1}
    # 纯函数契约：compose 不回写会话态（ChatService 消费后回存）。
    assert state.world_book_state == before_state
    # 连续组装（直调不回存）：同一入参态再次组装仍以该态判定（幂等面）。
    second = compose_messages(state, wrap_current_message=False)
    assert second.world_book_state.compose_turn == 1
    assert "问候条目" in second.system_prompt


async def test_compose_seeded_rng_probability_gate() -> None:
    """组装概率门：rng 可注入——种子 1 首抽 0.134 过门、种子 2 首抽
    0.956 被拒、概率 0 恒拒。"""
    entries = [
        CharaBookEntryModel(
            keys=["天气"], content="天气条目", trigger_probability=0.5
        ),
    ]
    passing = await _make_state(character_book=_book(entries=entries))
    passing.append_turn(ChatMessageRole.USER, "今天天气如何")
    assert "天气条目" in compose_messages(passing, rng=random.Random(1), wrap_current_message=False).system_prompt

    rejecting = await _make_state(character_book=_book(entries=entries))
    rejecting.append_turn(ChatMessageRole.USER, "今天天气如何")
    assert "天气条目" not in compose_messages(rejecting, rng=random.Random(2), wrap_current_message=False).system_prompt

    zero_state = await _make_state(
        character_book=_book(
            entries=[
                CharaBookEntryModel(
                    keys=["天气"], content="天气条目", trigger_probability=0.0
                )
            ]
        )
    )
    zero_state.append_turn(ChatMessageRole.USER, "今天天气如何")
    assert "天气条目" not in compose_messages(zero_state, wrap_current_message=False).system_prompt


async def test_reply_loop_respects_cooldown_and_re_allows() -> None:
    """会话回存闭环：冷却 2——第 1 轮注入 → 2/3 轮缺席 → 第 4 轮回归。"""
    gateway = FakeGateway()
    service = ChatService(gateway=gateway)
    state = await service.create_session(
        persona=_record(
            character_book=_book(
                entries=[
                    CharaBookEntryModel(
                        keys=["问候"], content="问候条目", cooldown_turns=2
                    )
                ]
            )
        )
    )
    prompts = ["打个问候", "再问候", "又问候", "还问候"]
    injected_flags: list[bool] = []
    for prompt in prompts:
        await service.reply(state, prompt)
        system = gateway.chat_calls[-1]["messages"][0].content
        injected_flags.append("问候条目" in system)
    assert injected_flags == [True, False, False, True]
    assert state.world_book_state.compose_turn == 4
    assert state.world_book_state.injected_turns == {0: 4}


# ---------------------------------------------------------------------------
# 注入块字符帽——组装帽跟随配置（block_settings）
# ---------------------------------------------------------------------------


def _core_block(block: CoreBlockKey, content: str) -> CoreMemoryBlockDTO:
    """核心记忆块记录（渲染测试铺底）。"""
    return CoreMemoryBlockDTO(
        id=1,
        block=block,
        content=content,
        locked=False,
        version=1,
        updated_by=CoreMemoryActor.OWNER,
        last_edited_session_id=None,
        created_at=0,
        updated_at=0,
    )


def _skill_record(skill_id: int, name: str, content: str) -> SkillRecordDTO:
    """技能记录（渲染测试铺底）。"""
    return SkillRecordDTO(
        id=skill_id,
        name=name,
        slug=f"skill-{skill_id}",
        description="何时使用",
        triggers=["触发"],
        content=content,
        status=SkillStatus.ACTIVE,
        source=SkillSource.MANUAL,
        confidence=0.9,
        use_count=1,
        last_used_ms=None,
        version=1,
        created_at=0,
        updated_at=0,
    )


def _evented_relationship_summary() -> RelationshipSummaryModel:
    """四十条 97 字符事件 + 80 字符边界的关系摘要（亲近 / 等级 2）。"""
    return RelationshipSummaryModel(
        stage=RelationshipStage.CLOSE,
        intimacy_level=2,
        score=42.0,
        event_count=40,
        recent_events=[
            RelationshipEventModel(
                fact_id=index + 1,
                summary=f"变{index:02d}" + "化" * 94,
                importance=5.0,
                ts_ms=1000 + index,
            )
            for index in range(40)
        ],
        boundaries=["边" * 80],
        generated_at_ms=9999,
    )


async def test_compose_core_memory_block_follows_the_block_settings() -> None:
    """核心记忆帽：缺省 8192 两块全文；帽 2400 首块全文、次块正文 380。"""
    state = await _make_state()
    blocks = [
        _core_block(CoreBlockKey.SELF_IDENTITY, "甲" * 2000),
        _core_block(CoreBlockKey.OWNER_PROFILE, "乙" * 2000),
    ]
    default = compose_messages(state, core_memory=blocks, wrap_current_message=False)
    assert "甲" * 2000 in default.system_prompt
    assert "乙" * 2000 in default.system_prompt

    capped = compose_messages(
        state,
        core_memory=blocks,
        block_settings=ComposeBlockSettings(core_memory_max_chars=2400),
        wrap_current_message=False,
    )
    assert "甲" * 2000 in capped.system_prompt
    assert "乙" * 380 in capped.system_prompt
    assert "乙" * 381 not in capped.system_prompt


async def test_four_full_blocks_fit_under_the_default_cap() -> None:
    """缺省帽下固定块序四块满载：四块正文（各 2000 字符）全部注入 system 提示。"""
    state = await _make_state()
    bodies = ["甲" * 2000, "乙" * 2000, "丙" * 2000, "丁" * 2000]
    blocks = [_core_block(key, body) for key, body in zip(CORE_BLOCK_ORDER, bodies, strict=True)]
    full = compose_messages(state, core_memory=blocks, wrap_current_message=False)
    for body in bodies:
        assert body in full.system_prompt


async def test_compose_directives_block_follows_the_block_settings() -> None:
    """长期指令帽：缺省 2000 保留前九条与截断说明；帽 1000 保留前四条、第五条缺席、说明仍在。"""
    state = await _make_state()
    directives = [f"指{index:02d}" + "令" * 197 for index in range(12)]
    default = compose_messages(state, directives=directives, wrap_current_message=False)
    assert "指08" + "令" * 197 in default.system_prompt
    assert "指09" + "令" * 197 not in default.system_prompt
    assert DIRECTIVES_TRUNCATION_NOTE in default.system_prompt

    strict = compose_messages(
        state,
        directives=directives,
        block_settings=ComposeBlockSettings(directives_max_chars=1000),
        wrap_current_message=False,
    )
    assert "指03" + "令" * 197 in strict.system_prompt
    assert "指04" + "令" * 197 not in strict.system_prompt
    assert DIRECTIVES_TRUNCATION_NOTE in strict.system_prompt


async def test_compose_relationship_block_follows_the_block_settings() -> None:
    """关系帽：缺省 1200 第十二条事件截到 68 字符、第十三条缺席；帽 600 第六条截到 68、第七条与边界缺席、块恰 600。"""
    state = await _make_state()
    summary = _evented_relationship_summary()
    default = compose_messages(state, relationship=summary, wrap_current_message=False)
    assert "- 变11" + "化" * 63 in default.system_prompt
    assert "变11" + "化" * 94 not in default.system_prompt
    assert "变12" not in default.system_prompt

    strict = compose_messages(
        state,
        relationship=summary,
        block_settings=ComposeBlockSettings(relationship_max_chars=600),
        wrap_current_message=False,
    )
    assert "- 变05" + "化" * 63 in strict.system_prompt
    assert "变05" + "化" * 94 not in strict.system_prompt
    assert "变06" not in strict.system_prompt
    assert "边" * 80 not in strict.system_prompt
    segment = next(
        part
        for part in strict.system_prompt.split(WORLD_BOOK_SECTION_SEPARATOR)
        if part.startswith("【关系进展】")
    )
    assert len(segment) == 600


async def test_compose_skills_block_follows_the_block_settings() -> None:
    """技能帽：缺省 2000 首条正文保留 1992、次条名称缺席；帽 6100 两条全文。"""
    state = await _make_state()
    skills = [
        _skill_record(1, "技能甲", "能" * 3000),
        _skill_record(2, "技能乙", "量" * 3000),
    ]
    default = compose_messages(state, skills=skills, wrap_current_message=False)
    assert "能" * 1992 in default.system_prompt
    assert "能" * 1993 not in default.system_prompt
    assert "技能乙" not in default.system_prompt

    raised = compose_messages(
        state,
        skills=skills,
        block_settings=ComposeBlockSettings(skills_max_chars=6100),
        wrap_current_message=False,
    )
    assert "能" * 3000 in raised.system_prompt
    assert "量" * 3000 in raised.system_prompt


@pytest.fixture
async def reply_env(
    shared_db_engine: AsyncEngine,
) -> AsyncIterator[tuple[ChatSessionService, PersonaRecordDTO, AsyncSession]]:
    """持久化回复环境（共享引擎外装 + 主人格铺底——读取面接线用）。"""
    db_engine_holder.async_engine = shared_db_engine
    db_engine_holder.session_factory = async_sessionmaker(
        bind=shared_db_engine, expire_on_commit=False
    )
    db_engine_holder.owner_token = None
    async with async_sessionmaker(bind=shared_db_engine, expire_on_commit=False)() as db_session:
        persona = await PersonaService().create(
            db_session,
            PersonaCreateDTO.model_validate(
                {
                    "name": "compose-caps",
                    "status": "active",
                    "card": {"name": "大肥鱼", "first_mes": "你回来啦！"},
                }
            ),
        )
        yield ChatSessionService(), persona, db_session
    db_engine_holder.reset()


async def test_reply_hands_its_block_settings_to_the_composition(
    reply_env: tuple[ChatSessionService, PersonaRecordDTO, AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """reply 组装帽跟随服务自己的配置：缺省环境下构造参数把帽设为 4400 时两块全文；环境值取 4400 时不带参数的服务组装出相同 system 提示。"""
    session_service, persona, db_session = reply_env
    core_service = CoreMemoryService()
    async with bind_persona_context(persona.id):
        await core_service.owner_update(
            db_session, CoreBlockKey.SELF_IDENTITY, OwnerEditModel(content="甲" * 2000)
        )
        await core_service.owner_update(
            db_session, CoreBlockKey.OWNER_PROFILE, OwnerEditModel(content="乙" * 2000)
        )
    gateway = FakeGateway()
    service = ChatService(
        gateway=gateway,
        session_service=session_service,
        core_memory_reader=core_service,
        block_settings=ComposeBlockSettings(core_memory_max_chars=4400),
    )
    state = await service.create_session(persona=persona, db_session=db_session)
    await service.reply(state, "今天想聊点什么")
    system_prompt = gateway.chat_calls[0]["messages"][0].content
    assert "甲" * 2000 in system_prompt
    assert "乙" * 2000 in system_prompt

    monkeypatch.setenv("COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS", "4400")
    fallback_gateway = FakeGateway()
    fallback = ChatService(
        gateway=fallback_gateway,
        session_service=session_service,
        core_memory_reader=core_service,
    )
    fallback_state = await fallback.create_session(persona=persona, db_session=db_session)
    await fallback.reply(fallback_state, "今天想聊点什么")
    fallback_prompt = fallback_gateway.chat_calls[0]["messages"][0].content
    assert "甲" * 2000 in fallback_prompt
    assert "乙" * 2000 in fallback_prompt
    assert fallback_prompt == system_prompt


class RecordingFactsReader:
    """记录读取帽的事实读面（恒返回空注入行与空页）。"""

    def __init__(self) -> None:
        """初始化记录器。"""
        self.calls: list[int] = []

    async def top_facts_for_compose(
        self, session: AsyncSession, *, max_chars: int
    ) -> list[str]:
        """记录本次传入的字符帽并返回空列表。"""
        self.calls.append(max_chars)
        return []

    async def list_facts(
        self, session: AsyncSession, query: FactQueryDTO
    ) -> PageResponse[FactRecordDTO]:
        """返回空页（关系派生无事件——关系块按 stranger 形态注入）。"""
        return PageResponse(items=[], total=-1, page_size=query.limit)


async def test_reply_hands_the_facts_cap_to_the_reader(
    reply_env: tuple[ChatSessionService, PersonaRecordDTO, AsyncSession],
) -> None:
    """reply 把事实帽传给读取面：配置 900 的服务传 900；缺省构造的服务传 1500。"""
    session_service, persona, db_session = reply_env
    recorder = RecordingFactsReader()
    service = ChatService(
        gateway=FakeGateway(),
        session_service=session_service,
        facts_reader=recorder,
        block_settings=ComposeBlockSettings(facts_max_chars=900),
    )
    state = await service.create_session(persona=persona, db_session=db_session)
    await service.reply(state, "早呀")
    assert recorder.calls == [900]

    fallback_recorder = RecordingFactsReader()
    fallback = ChatService(
        gateway=FakeGateway(),
        session_service=session_service,
        facts_reader=fallback_recorder,
    )
    fallback_state = await fallback.create_session(persona=persona, db_session=db_session)
    await fallback.reply(fallback_state, "早呀")
    assert fallback_recorder.calls == [1500]


# ---------------------------------------------------------------------------
# compose_for_generation——注入防御单一入口
# ---------------------------------------------------------------------------


async def test_compose_for_generation_wraps_and_labels_by_provenance() -> None:
    """统一入口：会话回合按来源分级包裹（owner 标签），配置关闭时不包裹。"""
    from packages.harness.chat.injection_models import InjectionGuardSettings
    from packages.harness.chat.service import GenerationIntent, compose_for_generation
    from packages.harness.memory.models import MemoryProvenance

    state = await _make_state()
    state.append_turn(ChatMessageRole.USER, "你好呀")
    wrapped = compose_for_generation(
        state,
        injection=InjectionGuardSettings.model_construct(enabled=True),
        block_settings=ComposeBlockSettings(),
        intent=GenerationIntent.REPLY,
        provenance=MemoryProvenance.OWNER,
    )
    assert wrapped.current_message_wrapped is True
    wrapped_turn = next(
        message
        for message in wrapped.messages
        if message.role == ChatMessageRole.USER and "内容开始" in message.content
    )
    assert "主人消息" in wrapped_turn.content

    disabled = compose_for_generation(
        state,
        injection=InjectionGuardSettings.model_construct(enabled=False),
        block_settings=ComposeBlockSettings(),
        intent=GenerationIntent.STREAM,
        provenance=MemoryProvenance.PEER,
    )
    assert disabled.current_message_wrapped is False
    assert any(
        message.role == ChatMessageRole.USER and message.content == "你好呀"
        for message in disabled.messages
    )


async def test_compose_for_generation_swipe_uses_default_label() -> None:
    """变体重生成（SWIPE）：无来源分级也走统一入口，标签取默认值。"""
    from packages.harness.chat.injection_models import InjectionGuardSettings
    from packages.harness.chat.service import GenerationIntent, compose_for_generation

    state = await _make_state()
    state.append_turn(ChatMessageRole.USER, "再说一次")
    result = compose_for_generation(
        state,
        injection=InjectionGuardSettings.model_construct(enabled=True),
        block_settings=ComposeBlockSettings(),
        intent=GenerationIntent.SWIPE,
        provenance=None,
    )
    assert result.current_message_wrapped is True
    wrapped_turn = next(
        message
        for message in result.messages
        if message.role == ChatMessageRole.USER and "内容开始" in message.content
    )
    assert "消息" in wrapped_turn.content.split("\n", 1)[0]


async def test_compose_for_generation_reply_requires_provenance() -> None:
    """会话回合缺来源分级：统一入口 fail loud（不静默降级标签）。"""
    from packages.harness.chat.injection_models import InjectionGuardSettings
    from packages.harness.chat.service import GenerationIntent, compose_for_generation

    state = await _make_state()
    state.append_turn(ChatMessageRole.USER, "你好")
    with pytest.raises(ValueError, match="provenance"):
        compose_for_generation(
            state,
            injection=InjectionGuardSettings.model_construct(enabled=True),
            block_settings=ComposeBlockSettings(),
            intent=GenerationIntent.REPLY,
            provenance=None,
        )


async def test_only_unified_entry_calls_compose_messages_in_production() -> None:
    """结构守卫：生产代码仅 compose_for_generation 可直连 compose_messages。

    新增生成路径若绕过统一入口直连组装函数即红（漏传包裹裁决的结构防线）。
    扫描复用 :func:`_compose_message_call_sites`——别名导入与属性调用同样
    计入，模块层调用也不会漏网。
    """
    src_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    for base in (src_root / "packages", src_root / "app"):
        for path in base.rglob("*.py"):
            for owner in _compose_message_call_sites(
                path.read_text(encoding="utf-8")
            ):
                if owner != "compose_for_generation":
                    offenders.append(f"{path.name}:{owner}")
    assert offenders == []


async def test_direct_call_matcher_catches_import_alias() -> None:
    """反例一：``import compose_messages as cm`` 后的别名调用必须命中。"""
    source = (
        "from packages.harness.chat.service import compose_messages as cm\n"
        "\n"
        "async def generate(state):\n"
        "    return cm(state)\n"
    )
    assert _compose_message_call_sites(source) == ["generate"]


async def test_direct_call_matcher_catches_attribute_and_module_level() -> None:
    """反例二：属性调用与模块层直调同样命中（不因不在函数体内漏扫）。"""
    attribute_source = (
        "from packages.harness.chat.service import ChatService\n"
        "\n"
        "def generate(service, state):\n"
        "    return service.compose_messages(state)\n"
    )
    module_source = (
        "from packages.harness.chat.service import compose_messages\n"
        "\n"
        "RESULT = compose_messages(None)\n"
    )
    assert _compose_message_call_sites(attribute_source) == ["generate"]
    assert _compose_message_call_sites(module_source) == ["<module>"]


_CJK_DIGITS = "〇一二三四五六七八九"


def _distinct_turn(prefix: str, index: int) -> str:
    """构造以 ``prefix`` 与两位中文数字开头、恰 2000 个 CJK 字符的回合文本（各不相同，估算恰 2000 token）。"""
    head = prefix + _CJK_DIGITS[index // 10] + _CJK_DIGITS[index % 10]
    return head + "字" * (2000 - len(head))


def _budget_state() -> ChatSessionStateModel:
    """构造 65 回合预算状态（32 对各不相同的 2000 字回合 + 当轮「在吗」；默认 64 窗口）。"""
    state = ChatSessionStateModel(
        persona_id=7,
        persona_name="test-persona",
        display_name="测试人格",
        card=CharaCardModel(name="test-persona"),
    )
    for index in range(32):
        state.append_turn(ChatMessageRole.USER, _distinct_turn("问", index))
        state.append_turn(ChatMessageRole.ASSISTANT, _distinct_turn("答", index))
    state.append_turn(ChatMessageRole.USER, "在吗")
    return state


def _probe_state() -> ChatSessionStateModel:
    """构造探针状态（50 对「问N：」前缀回合——默认 64 窗口自然裁到 64）。"""
    state = ChatSessionStateModel(
        persona_id=7,
        persona_name="test-persona",
        display_name="测试人格",
        card=CharaCardModel(name="test-persona"),
    )
    for index in range(50):
        state.append_turn(ChatMessageRole.USER, f"问{index}：" + "字" * 2000)
        state.append_turn(ChatMessageRole.ASSISTANT, f"答{index}：" + "字" * 2000)
    return state


def _budget_for(input_budget: int) -> ContextBudgetModel:
    """构造输入预算等于给定值的预算模型（A-1 取输出帽 4096）。"""
    return limits_for_request(input_budget + 4096, input_budget, 4096, None)[0]


@pytest.mark.parametrize(
    ("input_budget", "reserved", "expected_messages", "expected_dropped"),
    [
        pytest.param(12288, 0, 7, 58, id="row-1"),
        pytest.param(12288, 2000, 6, 59, id="row-2"),
        pytest.param(12900, 0, 7, 58, id="row-3"),
        pytest.param(13470, 0, 7, 58, id="row-4"),
    ],
)
async def test_compose_keeps_the_newest_history_tail_that_fits_the_room(
    input_budget: int, reserved: int, expected_messages: int, expected_dropped: int
) -> None:
    """预算行：保留装得下的最新历史尾部——消息数与丢弃数成对落定，尾部逐条是会话最新的回合。"""
    state = _budget_state()
    assert len(state.turns) == 64
    result = compose_messages(
        state,
        wrap_current_message=True,
        current_message_label=UNTRUSTED_LABEL_OWNER,
        budget=_budget_for(input_budget),
        reserved_tokens=reserved,
    )
    assert len(result.messages) == expected_messages
    assert result.history_turns_dropped == expected_dropped
    assert result.history_turns_dropped + (len(result.messages) - 1) == 64
    assert result.messages[0].role == ChatMessageRole.SYSTEM
    kept = result.messages[1:]
    first_kept = 64 - len(kept)
    assert all(
        turn.content in message.content
        for message, turn in zip(kept, state.turns[first_kept:], strict=True)
    )
    assert state.turns[first_kept - 1].content not in kept[0].content
    assert "在吗" in kept[-1].content


async def test_compose_keeps_the_current_turn_over_the_whole_budget() -> None:
    """当轮本身大于整个输入预算：仍保留当轮——其余回合全部丢弃。"""
    state = _budget_state()
    state.append_turn(ChatMessageRole.USER, "字" * 2000)
    assert len(state.turns) == 64
    result = compose_messages(
        state,
        wrap_current_message=True,
        current_message_label=UNTRUSTED_LABEL_OWNER,
        budget=_budget_for(700),
    )
    assert [message.role for message in result.messages] == [
        ChatMessageRole.SYSTEM,
        ChatMessageRole.USER,
    ]
    assert result.history_turns_dropped == 63
    assert "字" * 2000 in result.messages[-1].content


async def test_compose_without_budget_trims_nothing() -> None:
    """无预算：窗口原样全出——129,318 token 的整窗 + 丢弃 0。"""
    result = compose_messages(_probe_state(), wrap_current_message=True)
    assert len(result.messages) == 65
    assert result.history_turns_dropped == 0
    assert prompt_text_tokens(result.messages) == 129318


async def test_compose_reports_zero_dropped_when_everything_fits() -> None:
    """预算充裕：全历史保留——丢弃计数为 0。"""
    result = compose_messages(
        _budget_state(),
        wrap_current_message=True,
        current_message_label=UNTRUSTED_LABEL_OWNER,
        budget=_budget_for(900000),
    )
    assert result.history_turns_dropped == 0
    assert len(result.messages) == 65


async def test_reply_through_real_gateway_trims_to_the_entry_budget() -> None:
    """64 回合状态在 16384 条目上成功回复——单请求且条数即组装结果。"""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return _ok_response()

    manager = await _make_pool_manager(handler)
    try:
        entry = _entry("main-chat", limits=(16384, 12288, 1024))
        gateway = _gateway(
            manager,
            resolver=ModelResolver([entry]),
            usage_recorder=RecordingUsageRecorder(),
        )
        service = ChatService(gateway=gateway)
        state = _probe_state()
        clone = state.model_copy(deep=True)
        clone.append_turn(ChatMessageRole.USER, "在吗")
        budget = gateway.resolve_limits(ModelRole.CHAT, purpose="chat")
        expected = compose_messages(
            clone,
            wrap_current_message=True,
            current_message_label=UNTRUSTED_LABEL_OWNER,
            budget=budget,
            reserved_tokens=0,
        )
        content = await service.reply(state, "在吗")
        assert content == "回复内容"
        assert len(captured) == 1
        sent = json.loads(captured[0].content)["messages"]
        assert len(sent) == len(expected.messages)
    finally:
        await manager.stop()


class _BigToolExecutor:
    """每次调用回 5000 字工具结果的执行面。"""

    def __init__(self) -> None:
        """初始化执行计数。"""
        self.calls = 0

    async def execute_call(self, call: ToolCallRequestModel) -> ToolResultModel:
        """记录调用并返回 5000 字预格式化结果（ToolExecutorFace 同形）。"""
        self.calls += 1
        return ToolResultModel(tool=call.name, ok=True, result={"text": "搜" * 5000})


def _tool_call_response(index: int) -> httpx.Response:
    """构造第 index 次的 web_search 工具调用响应。"""
    return httpx.Response(
        200,
        json={
            "id": f"resp-{index}",
            "model": "test-model",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": f"call-{index}",
                                "type": "function",
                                "function": {
                                    "name": "web_search",
                                    "arguments": "{\"q\":\"x\"}",
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
        },
    )


def _web_search_spec() -> ToolSpecModel:
    """构造 web_search 规格模型（ChatService 工具注入面）。"""
    return ToolSpecModel(
        name="web_search",
        description="联网搜索",
        args_schema=ToolParametersSchema.model_validate(
            {"type": "object", "properties": {}, "required": []}
        ),
    )


async def test_compliance_retry_request_carries_the_budget_marker() -> None:
    """工具证据过大时，合规重试的请求携带预算标记并被应答。"""
    captured: list[httpx.Request] = []
    clean = _ok_response("今天天气不错。")

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        index = len(captured)
        if index <= 3:
            return _tool_call_response(index)
        if index == 4:
            return _ok_response("作为一个AI，我建议你早点休息。")
        return clean

    manager = await _make_pool_manager(handler)
    try:
        entry = _entry("main-chat", limits=(16384, 12288, 1024))
        gateway = _gateway(
            manager,
            resolver=ModelResolver([entry]),
            usage_recorder=RecordingUsageRecorder(),
        )
        executor = _BigToolExecutor()
        service = ChatService(
            gateway=gateway, tools=[_web_search_spec()], tool_executor=executor
        )
        content = await service.reply(_probe_state(), "在吗")
        assert content == "今天天气不错。"
        assert executor.calls == 3
        assert len(captured) == 5
        retry_messages = json.loads(captured[4].content)["messages"]
        assert any(
            message["content"] == TOOL_RESULT_BUDGET_MARKER for message in retry_messages
        )
    finally:
        await manager.stop()
