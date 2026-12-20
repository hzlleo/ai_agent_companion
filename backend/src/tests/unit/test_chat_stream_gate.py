"""chat 域流式首段门测试——首段扣留 / 关流重试 / 收尾提醒 / 待发提醒消费。

测试策略：门专用脚本化网关（每次 ``stream_by_role`` 调用按预设分块产出，
记录消息 / 参数 / 关键字与该调用生成器被拉取的分块个数——零真实网络）；
直供人格记录建会话；WARNING 观测经 loguru sink（按级别与来源函数过滤；
读文案的用例只断言机器字段在场、回复正文不在场，不钉措辞）。违规首段
重试用例以真实持久化会话 + 脚本化关系事实读面验证路由输入一致（亲近
等级 2）——其余用例纯内存形态。覆盖（按文件顺序）：
首句成稿整体放行 / 违规首段关流重试一次 /
重试禁用且命中：截至命中块的缓冲整体放行、其后逐块透传 /
重试禁用时干净首段仍扣留到成稿 / 重试禁用且全文超 300 字豁免总结腔：
门仍在命中处记日志 / 守卫停用不扣留 / 120 字符帽放行 /
字符帽恰在 120 时触发放行 / 短违规回复（无句末边界）重试 /
放行后违规留下一轮提醒 / 收尾检测按配置阈值判定 /
重试禁用且放行后违规：仅收尾记一条日志、不留提醒 / 重试流不二次检测 /
待发提醒一次性消费 / 待发提醒在重试中不双重出现 /
非生成器流替身经真实包装在早退时被关闭 / 三个流式面的返回标注是异步生成器。
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from typing import Any, get_type_hints

import pytest
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from packages.harness.chat.chat_models import ChatSessionStateModel
from packages.harness.chat.compliance_guard import detect_assistant_violation
from packages.harness.chat.compliance_models import (
    ComplianceGuardSettings,
    ComplianceKind,
)
from packages.harness.chat.prompts import render_compliance_nudge
from packages.harness.chat.service import ChatService
from packages.harness.config.model_entry import ModelRole
from packages.harness.core.dtos import PageResponse
from packages.harness.core.time_utils import now_ms
from packages.harness.database.engine import db_engine_holder
from packages.harness.llm.client import LlmHttpClient
from packages.harness.llm.gateway import LlmGateway
from packages.harness.llm.limits import ContextBudgetModel, limits_for_request
from packages.harness.llm.llm_models import (
    ChatMessageModel,
    ChatMessageRole,
    ChatResponseModel,
    ChatStreamChunkModel,
)
from packages.harness.memory.models import MemoryProvenance
from packages.harness.memory.service import ChatSessionService
from packages.harness.persona.chara_card import CharaCardModel
from packages.harness.persona.dtos import PersonaCreateDTO, PersonaRecordDTO
from packages.harness.persona.facts_models import (
    FactQueryDTO,
    FactRecordDTO,
    PersonaFactCategory,
    PersonaFactSource,
    PersonaFactStatus,
)
from packages.harness.persona.service import PersonaService

#: 门用例统一阈值（1.0——单权重信号「道歉开场」即可命中，用例不依赖叠加）。
_GATE_THRESHOLD: float = 1.0


class GateScriptedGateway:
    """门专用脚本化网关——每次流式调用按预设分块产出并记录请求。

    Attributes:
        calls: 流式调用记录（逐调用：角色 / 消息 / 参数 / 关键字参数 / 该调用的
            生成器被拉取的分块个数——提前关停时小于脚本分块总数；``closed``：
            该调用的生成器已被关闭——读完或被上层关停）。
        events: 调用与关闭的先后顺序记录（逐条 ``("call", 序号)`` /
            ``("closed", 序号)``——关闭先于重试开流的时序证明面）。
        chat_calls: 非流式调用记录（门路径不应发生——供零调用断言）。
    """

    def __init__(self, plans: Sequence[Sequence[str]]) -> None:
        """初始化分块脚本与请求记录。

        Args:
            plans: 每次 ``stream_by_role`` 调用产出的分块列表（按调用序
                取用；耗尽后重复最后一份）。
        """
        self._plans: list[list[str]] = [list(plan) for plan in plans] or [[]]
        self.calls: list[dict[str, Any]] = []
        self.chat_calls: list[dict[str, Any]] = []
        self.events: list[tuple[str, int]] = []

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

    async def stream_by_role(
        self,
        role: Any,
        messages: Sequence[Any],
        params: Any = None,
        **kwargs: Any,
    ) -> AsyncGenerator[ChatStreamChunkModel, None]:
        """记录流式请求并按当前调用的分块脚本逐块产出（调用 / 关闭事件入 ``events``）。"""
        plan = self._plans[min(len(self.calls), len(self._plans) - 1)]
        record: dict[str, Any] = {
            "role": role,
            "messages": list(messages),
            "params": params,
            "kwargs": kwargs,
            "pulled": 0,
            "closed": False,
        }
        self.calls.append(record)
        call_index = len(self.calls) - 1
        self.events.append(("call", call_index))
        try:
            for part in plan:
                record["pulled"] += 1
                yield ChatStreamChunkModel(content=part)
        finally:
            record["closed"] = True
            self.events.append(("closed", call_index))

    async def chat_by_role(
        self,
        role: Any,
        messages: Sequence[Any],
        params: Any = None,
        **kwargs: Any,
    ) -> ChatResponseModel:
        """记录非流式请求并返回空正文（门路径不应发生——记录供断言）。"""
        self.chat_calls.append(
            {"messages": list(messages), "params": params, "kwargs": kwargs}
        )
        return ChatResponseModel(content="")


class GateRelationshipLookup:
    """脚本化关系事实读面——两条满置信近期事实（亲近，等级 2）。

    服务端派生确定性给出 ``intimacy_level == 2``（得分 20：亲近下限
    10 之上、亲密下限 24 之下）——流式路由输入一致性用例的摘要源。
    """

    async def top_facts_for_compose(
        self, session: AsyncSession, *, max_chars: int
    ) -> list[str]:
        """人物事实注入行（门用例不关心——空列表）。"""
        return []

    async def list_facts(
        self, session: AsyncSession, query: FactQueryDTO
    ) -> PageResponse[FactRecordDTO]:
        """返回脚本分页（两条满置信现行关系事实——读取面不触库）。"""
        ts = now_ms()
        facts = [
            FactRecordDTO(
                id=fact_id,
                category=PersonaFactCategory.RELATIONSHIP,
                content=content,
                confidence=1.0,
                status=PersonaFactStatus.ACTIVE,
                provenance=MemoryProvenance.OWNER,
                source=PersonaFactSource.MANUAL,
                evidence=[],
                superseded_by_id=None,
                version=1,
                created_at=ts,
                updated_at=ts,
            )
            for fact_id, content in (
                (1, "主人开始叫我小鱼"),
                (2, "我们约定难过的时候要先抱一下"),
            )
        ]
        return PageResponse(items=facts, total=-1, page_size=query.limit)


def _card() -> CharaCardModel:
    """组装测试人格卡片（门用例共用）。"""
    return CharaCardModel.model_validate(
        {
            "name": "大肥鱼",
            "description": "一条圆滚滚的橘色胖鱼。",
            "personality": "元气、贪吃、爱撒娇。",
            "scenario": "周末午后的鱼缸边。",
            "first_mes": "你回来啦！",
        }
    )


def _record(persona_id: int = 7) -> PersonaRecordDTO:
    """直供人格记录（不走 DB）。

    Args:
        persona_id: 人格 ID（缺省 7；读告警文案的用例以取值不同的两个人格号
            钉住「告警里的人格号出自会话」）。
    """
    return PersonaRecordDTO(
        id=persona_id,
        name="feiyu",
        display_name="大肥鱼",
        status="active",
        is_primary=True,
        card=_card(),
        created_at=1700000000000,
        updated_at=1700000000000,
    )


def _gate_settings(**overrides: Any) -> ComplianceGuardSettings:
    """门用例守卫配置（阈值 1.0 基座 + 逐用例覆写）。"""
    return ComplianceGuardSettings(_env_file=None, threshold=_GATE_THRESHOLD, **overrides)


@pytest.fixture
async def persisted_env(
    shared_db_engine: AsyncEngine,
) -> AsyncIterator[tuple[AsyncSession, PersonaRecordDTO]]:
    """持久化注入环境（共享引擎外部安装到 holder；人格铺底）。

    门用例缺省纯内存形态；需要真实关系摘要派生的用例经此环境落库人格，
    满足关系读取面的运行判定（持久化会话 + 读取面已接线）。
    """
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
                    "name": "gate-rel",
                    "status": "active",
                    "card": {"name": "大肥鱼", "first_mes": "你回来啦！"},
                }
            ),
        )
        yield db_session, persona
    db_engine_holder.reset()


async def _make_service(
    gateway: GateScriptedGateway,
    settings: ComplianceGuardSettings | None = None,
    relationship_lookup: GateRelationshipLookup | None = None,
    *,
    db_session: AsyncSession | None = None,
    persona: PersonaRecordDTO | None = None,
) -> tuple[ChatService, ChatSessionStateModel]:
    """按给定网关构造服务与会话状态（守卫配置 / 关系读面显式注入）。

    Args:
        gateway: 门专用脚本化网关。
        settings: 合规守卫配置（None = 阈值 1.0 基座）。
        relationship_lookup: 关系事实读面（None = 不接线——路由输入为
            None，既有形态；传入时关系摘要经真实读取面派生）。
        db_session: 持久化会话（与 ``relationship_lookup`` 成对传入——
            关系摘要派生的运行判定要求会话已落库）。
        persona: 会话建在其上的人格记录。与 ``db_session`` 成对传入时必须是
            已落库记录（并与 ``relationship_lookup`` 成对传入），会话随之
            落库；不带 ``db_session`` 时会话建在内存。None 表示 ``_record``
            的缺省记录。

    Returns:
        服务与会话状态。
    """
    service = ChatService(
        gateway=gateway,
        compliance_settings=settings if settings is not None else _gate_settings(),
        session_service=ChatSessionService() if relationship_lookup is not None else None,
        facts_reader=relationship_lookup,
    )
    if db_session is not None and persona is not None:
        state = await service.create_session(persona=persona, db_session=db_session)
    else:
        state = await service.create_session(
            persona=persona if persona is not None else _record()
        )
    return service, state


async def _run_stream(
    service: ChatService,
    state: ChatSessionStateModel,
    text: str,
) -> list[str]:
    """跑一次流式回复并收集交付块（重试与否由网关的调用记录观测）。"""
    pieces: list[str] = []
    async for piece in service.stream_reply(state, text):
        pieces.append(piece)
    return pieces


@contextmanager
def _capture_stream_warnings(
    *origins: str, messages: list[str] | None = None
) -> Iterator[list[str]]:
    """收集指定来源函数的 WARNING 记录（按级别与来源函数过滤；文案只经可选收集面交给用例）。

    Args:
        origins: 观测的来源函数名（缺省 ``("stream_reply",)``——既有用例
            的计数断言在缺省下语义不变）。
        messages: 可选文案收集面（传入列表时，每条命中记录的消息文本追加
            其中——只供「机器字段在场 / 回复正文不在场」的断言，不钉措辞）。

    Yields:
        命中 WARNING 记录的来源函数名列表（按记录顺序；不含文案）。
    """
    watched = origins or ("stream_reply",)
    names: list[str] = []
    handler_id = logger.add(
        lambda message: (
            (
                names.append(message.record["function"]),
                None
                if messages is None
                else messages.append(message.record["message"]),
            )
            if message.record["level"].name == "WARNING"
            and message.record["function"] in watched
            else None
        ),
        level="WARNING",
    )
    try:
        yield names
    finally:
        logger.remove(handler_id)


async def test_clean_opening_is_released_at_the_first_sentence() -> None:
    """首句成稿即整体放行：首个交付块是截至成稿那一块的缓冲整体（含跨过句末的块尾），其后增量逐块透传。"""
    gateway = GateScriptedGateway([["今天", "过得怎么样？想", "你了"]])
    service, state = await _make_service(gateway)

    pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["今天过得怎么样？想", "你了"]
    assert len(gateway.calls) == 1
    assert gateway.calls[0]["closed"] is True
    assert gateway.events.index(("closed", 0)) == len(gateway.events) - 1
    assert gateway.calls[0]["messages"][-1].content != render_compliance_nudge("大肥鱼")
    assert gateway.calls[0]["params"] is None
    assert state.pending_compliance_nudge is False


async def test_violating_opening_closes_the_stream_and_retries_once(
    persisted_env: tuple[AsyncSession, PersonaRecordDTO],
) -> None:
    """违规首段：首流在放行任何文本前被关闭，带提醒块与按配置提升的温度重开一次。

    首流在第 2/3 个分块处被门关停（其 ``stream_by_role`` 生成器随
    ``aclose()`` 同步关闭——关闭与重试开流之间没有挂起点，同一轮事件循环
    内完成）。时序断言是真正的证明：``closed`` 标记
    只证明「最终关闭」——门的即时关停若缺席，解释器的异步生成器终结钩子
    会在 ``stream_reply`` 后续 await 期间补关底层流，标记同样会变真。
    门在重试开始之际记一条告警（``_stream_with_gate`` 来源）；收尾检测对
    已重试的流不再运行——两来源合计恰一条 WARNING。告警只带机器字段
    （persona_id、命中种类与加权总分）：被弃首段的回复正文不入任何
    WARNING 文案。重试温度增量来自配置（基线 0.8 + 配置增量 0.5）。
    会话经真实关系摘要派生携带亲近等级（2）：两条流的路由输入一致且非
    None——``persona_id`` / ``purpose`` 同样原样透传，不换通道。
    """
    db_session, persona = persisted_env
    gateway = GateScriptedGateway(
        [["作为", "一个AI", "，你好"], ["今天", "也很想你。"]]
    )
    service, state = await _make_service(
        gateway,
        _gate_settings(temperature_bump=0.5),
        relationship_lookup=GateRelationshipLookup(),
        db_session=db_session,
        persona=persona,
    )

    captured_messages: list[str] = []
    with _capture_stream_warnings(
        "stream_reply", "_stream_with_gate", messages=captured_messages
    ) as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert "".join(pieces) == "今天也很想你。"
    assert len(gateway.calls) == 2
    assert gateway.chat_calls == []
    assert warnings == ["_stream_with_gate"]
    first_call, retry_call = gateway.calls
    assert first_call["role"] == ModelRole.CHAT
    assert retry_call["role"] == ModelRole.CHAT
    assert first_call["pulled"] == 2
    assert retry_call["pulled"] == 2
    assert first_call["closed"] is True
    assert retry_call["closed"] is True
    assert gateway.events.index(("closed", 0)) < gateway.events.index(("call", 1))
    assert retry_call["messages"][-1].role == ChatMessageRole.SYSTEM
    assert retry_call["messages"][-1].content == render_compliance_nudge("大肥鱼")
    assert retry_call["params"] is not None
    assert retry_call["params"].temperature == pytest.approx(1.3)
    first_kwargs = first_call["kwargs"]
    retry_kwargs = retry_call["kwargs"]
    assert first_kwargs["intimacy_level"] == 2
    assert retry_kwargs["intimacy_level"] == 2
    assert retry_kwargs["persona_id"] == first_kwargs["persona_id"]
    assert retry_kwargs["purpose"] == first_kwargs["purpose"]
    score = detect_assistant_violation("作为一个AI", threshold=_GATE_THRESHOLD).score
    assert len(captured_messages) == 1
    gate_message = captured_messages[0]
    assert str(state.persona_id) in gate_message
    assert ComplianceKind.AI_DISCLAIMER.value in gate_message
    assert f"{score:.2f}" in gate_message
    assert all("作为一个AI" not in text for text in captured_messages)
    assert state.pending_compliance_nudge is False
    assert state.turns[-1].role == ChatMessageRole.ASSISTANT
    assert state.turns[-1].content == "今天也很想你。"


async def test_violating_opening_with_retries_disabled_is_delivered() -> None:
    """重试禁用（max_retries=0）：违规首段照常交付，不重试、不留提醒。

    告警由门在命中处记（``_stream_with_gate`` 来源）——收尾检测对已判
    失守的流不再运行，同一次失守不重复记日志。该告警只带机器字段
    （persona_id、命中种类与加权总分）：命中缓冲的回复正文不入
    WARNING 文案。会话建在人格 ID 为 8 的直供记录上——与读这条告警的
    另一条用例（人格号 7）取值不同，人格号因此钉的是会话自己的值，
    而不是某个恰好在场的数字。
    """
    gateway = GateScriptedGateway([["作为", "一个AI。", "后面", "还有。"]])
    service, state = await _make_service(
        gateway, _gate_settings(max_retries=0), persona=_record(persona_id=8)
    )

    captured_messages: list[str] = []
    with _capture_stream_warnings(
        "stream_reply", "_stream_with_gate", messages=captured_messages
    ) as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["作为一个AI。", "后面", "还有。"]
    assert len(gateway.calls) == 1
    assert warnings == ["_stream_with_gate"]
    score = detect_assistant_violation("作为一个AI。", threshold=_GATE_THRESHOLD).score
    assert len(captured_messages) == 1
    gate_message = captured_messages[0]
    assert str(state.persona_id) in gate_message
    assert ComplianceKind.AI_DISCLAIMER.value in gate_message
    assert f"{score:.2f}" in gate_message
    assert all("作为一个AI" not in text for text in captured_messages)
    assert state.pending_compliance_nudge is False


async def test_retries_disabled_clean_opening_is_still_held_until_complete() -> None:
    """重试禁用不等于守卫停用：干净首段仍扣留到首句成稿，逐块判定照常。"""
    gateway = GateScriptedGateway([["今天", "过得", "怎么样", "？", "想你了"]])
    service, state = await _make_service(gateway, _gate_settings(max_retries=0))

    with _capture_stream_warnings("stream_reply", "_stream_with_gate") as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["今天过得怎么样？", "想你了"]
    assert len(gateway.calls) == 1
    assert warnings == []


async def test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches() -> None:
    """重试禁用且全文超 300 字：总结腔软化规则只对至多 300 字的文本生效。

    首段（``总的来说`` 开头）在命中块即判失守——若把告警留给流末的全文
    收尾检测，超长全文会豁免总结腔规则、对这次失守零可见；日志由门在
    命中处写，收尾检测对已置 ``opening_violated`` 的流不再运行。首段在
    命中块整体放行，其后增量照常逐块透传。门的这条告警不带回复正文
    （只含人格、命中种类与总分——文案本身不钉）。
    """
    gateway = GateScriptedGateway(
        [["总的来说", "需要说明的是", "我再讲讲。", "好" * 320]]
    )
    service, state = await _make_service(gateway, _gate_settings(max_retries=0))
    captured_messages: list[str] = []

    with _capture_stream_warnings(
        "stream_reply", "_stream_with_gate", messages=captured_messages
    ) as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["总的来说", "需要说明的是", "我再讲讲。", "好" * 320]
    assert len(gateway.calls) == 1
    assert warnings == ["_stream_with_gate"]
    score = detect_assistant_violation("总的来说", threshold=_GATE_THRESHOLD).score
    assert len(captured_messages) == 1
    gate_message = captured_messages[0]
    assert str(state.persona_id) in gate_message
    assert ComplianceKind.HEDGE_SOFTENING.value in gate_message
    assert f"{score:.2f}" in gate_message
    assert all("总的来说" not in message for message in captured_messages)
    assert state.pending_compliance_nudge is False


async def test_disabled_guard_holds_nothing() -> None:
    """守卫停用：全部增量原样逐块放行（无扣留、无判定，收尾检测不运行）。"""
    gateway = GateScriptedGateway([["作为", "一个AI", "，你好。"]])
    service, state = await _make_service(gateway, _gate_settings(enabled=False))

    with _capture_stream_warnings() as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["作为", "一个AI", "，你好。"]
    assert len(gateway.calls) == 1
    assert gateway.calls[0]["closed"] is True
    assert gateway.events.index(("closed", 0)) == len(gateway.events) - 1
    assert warnings == []
    assert state.pending_compliance_nudge is False


async def test_opening_without_terminator_is_released_at_the_cap() -> None:
    """无句末边界的首段在字符帽放行：帽前零交付，把缓冲推到 120 字符及以上的首个分块整体放行（此处 126 字符——不截断）。"""
    gateway = GateScriptedGateway([["一" * 119, "二" * 7, "三"]])
    service, state = await _make_service(gateway)

    pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["一" * 119 + "二" * 7, "三"]
    assert len(gateway.calls) == 1


async def test_cap_is_reached_at_exactly_120_characters() -> None:
    """字符帽恰在 120：第 120 字符所在的分块触发放行（帽是 120 而非 121——不截断）。"""
    gateway = GateScriptedGateway([["一" * 119, "二", "三"]])
    service, state = await _make_service(gateway)

    pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["一" * 119 + "二", "三"]
    assert len(gateway.calls) == 1


async def test_short_violating_reply_without_sentence_end_is_retried() -> None:
    """无句末边界的短违规回复整段判罚：命中即在流末重试——消费方零首流文本。

    门在重试开始之际记恰一条告警：告警只带机器字段（persona_id、命中
    种类与加权总分），不带回复正文。
    """
    gateway = GateScriptedGateway([["抱", "歉打扰了"], ["来啦。"]])
    service, state = await _make_service(gateway)

    captured_messages: list[str] = []
    with _capture_stream_warnings(
        "stream_reply", "_stream_with_gate", messages=captured_messages
    ) as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["来啦。"]
    assert len(gateway.calls) == 2
    assert gateway.chat_calls == []
    assert warnings == ["_stream_with_gate"]
    score = detect_assistant_violation("抱歉打扰了", threshold=_GATE_THRESHOLD).score
    assert len(captured_messages) == 1
    gate_message = captured_messages[0]
    assert str(state.persona_id) in gate_message
    assert ComplianceKind.APOLOGY_OPENING.value in gate_message
    assert f"{score:.2f}" in gate_message
    assert all("抱歉打扰了" not in text for text in captured_messages)
    assert state.pending_compliance_nudge is False


async def test_clean_opening_with_violating_rest_leaves_a_reminder() -> None:
    """首段干净 + 放行后违规：文本照常全量交付，流末命中留下轮一次性提醒。

    收尾告警只带机器字段（persona_id、命中种类与加权总分）：违规收尾与
    已交付正文均不入 WARNING 文案。
    """
    gateway = GateScriptedGateway([["今天", "忙完了。", "作为", "一个AI", "我帮你"]])
    service, state = await _make_service(gateway)

    captured_messages: list[str] = []
    with _capture_stream_warnings(messages=captured_messages) as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert "".join(pieces) == "今天忙完了。作为一个AI我帮你"
    assert len(gateway.calls) == 1
    assert len(warnings) == 1
    assert state.pending_compliance_nudge is True

    score = detect_assistant_violation("作为一个AI", threshold=_GATE_THRESHOLD).score
    assert len(captured_messages) == 1
    closing_message = captured_messages[0]
    assert str(state.persona_id) in closing_message
    assert ComplianceKind.AI_DISCLAIMER.value in closing_message
    assert f"{score:.2f}" in closing_message
    assert all("作为一个AI" not in text for text in captured_messages)
    assert all("今天忙完了" not in text for text in captured_messages)


async def test_closing_check_uses_the_configured_threshold() -> None:
    """收尾检测按配置阈值判定：单条总结腔（得分 1.0）恰在基座阈值 1.0 下命中。

    首段干净照常在句末成稿处放行，其后增量逐块透传；流末对全文的收尾
    检测以配置阈值判定——单条总结腔缺省阈值（2.0）之下不命中，此处命中
    留下一轮一次性提醒。告警由 ``stream_reply`` 的收尾检测记一条
    （``_stream_with_gate`` 对首段干净的流零告警——两来源合计恰一条）。
    该告警只带机器字段（persona_id、命中种类与加权总分），不带回复正文。
    会话建在人格 ID 为 8 的直供记录上——与读这条告警的另一条用例
    （人格号 7）取值不同，人格号因此钉的是会话自己的值，而不是某个
    恰好在场的数字。
    """
    gateway = GateScriptedGateway([["今天", "忙完了。", "总的来说", "我再讲讲"]])
    service, state = await _make_service(gateway, persona=_record(persona_id=8))

    captured_messages: list[str] = []
    with _capture_stream_warnings(
        "stream_reply", "_stream_with_gate", messages=captured_messages
    ) as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["今天忙完了。", "总的来说", "我再讲讲"]
    assert len(gateway.calls) == 1
    assert warnings == ["stream_reply"]
    score = detect_assistant_violation("今天忙完了。总的来说我再讲讲", threshold=_GATE_THRESHOLD).score
    assert len(captured_messages) == 1
    gate_message = captured_messages[0]
    assert str(state.persona_id) in gate_message
    assert ComplianceKind.HEDGE_SOFTENING.value in gate_message
    assert f"{score:.2f}" in gate_message
    assert all("总的来说" not in text for text in captured_messages)
    assert state.pending_compliance_nudge is True


async def test_violation_after_a_clean_opening_with_retries_disabled_logs_once_and_leaves_no_reminder() -> None:
    """重试禁用 + 首段干净 + 放行后违规：收尾检测记恰一条告警、不留待发提醒。

    干净首段在句末成稿处整体放行，其后违规分块照常逐块透传（门不再判定）；
    失守由 ``stream_reply`` 的收尾检测在流末记一条告警——``max_retries=0``
    下收尾提醒不适用（``reminders_enabled`` 为假），``_stream_with_gate``
    全程零告警。
    """
    gateway = GateScriptedGateway([["今天", "忙完了。", "作为", "一个AI", "我帮你"]])
    service, state = await _make_service(gateway, _gate_settings(max_retries=0))

    with _capture_stream_warnings("stream_reply", "_stream_with_gate") as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["今天忙完了。", "作为", "一个AI", "我帮你"]
    assert len(gateway.calls) == 1
    assert warnings == ["stream_reply"]
    assert state.pending_compliance_nudge is False


async def test_retried_stream_is_not_checked_again() -> None:
    """重试流无条件采用：即便重试文本同样违规，也不二次检测、不留提醒。"""
    gateway = GateScriptedGateway(
        [["作为", "一个AI", "，你好"], ["作为", "一个AI。"]]
    )
    service, state = await _make_service(gateway)

    with _capture_stream_warnings() as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert "".join(pieces) == "作为一个AI。"
    assert len(gateway.calls) == 2
    assert gateway.chat_calls == []
    assert warnings == []
    assert state.pending_compliance_nudge is False


async def test_pending_reminder_is_added_to_the_next_stream_once() -> None:
    """待发角色提醒：下一轮流式首次尝试携带一次，消费后不再出现。"""
    gateway = GateScriptedGateway([["来啦。"], ["好。"]])
    service, state = await _make_service(gateway)
    state.pending_compliance_nudge = True

    pieces = await _run_stream(service, state, "在吗")

    assert "".join(pieces) == "来啦。"
    assert len(gateway.calls) == 1
    assert gateway.calls[0]["messages"][-1].role == ChatMessageRole.SYSTEM
    assert gateway.calls[0]["messages"][-1].content == render_compliance_nudge("大肥鱼")
    assert state.pending_compliance_nudge is False

    second_pieces = await _run_stream(service, state, "又来了")

    assert "".join(second_pieces) == "好。"
    assert len(gateway.calls) == 2
    assert gateway.calls[1]["messages"][-1].content != render_compliance_nudge("大肥鱼")


async def test_pending_reminder_is_not_duplicated_on_stream_retry() -> None:
    """待发提醒 + 首段门重试：首流与重试流各恰一个提醒块（不双重提醒）。"""
    gateway = GateScriptedGateway(
        [["作为", "一个AI", "，你好"], ["来啦。"]]
    )
    service, state = await _make_service(gateway)
    state.pending_compliance_nudge = True

    pieces = await _run_stream(service, state, "在吗")

    assert "".join(pieces) == "来啦。"
    nudge = render_compliance_nudge("大肥鱼")
    first_messages = gateway.calls[0]["messages"]
    assert first_messages[-1].content == nudge
    assert sum(1 for message in first_messages if message.content == nudge) == 1
    retry_messages = gateway.calls[1]["messages"]
    assert retry_messages[-1].content == nudge
    assert sum(1 for message in retry_messages if message.content == nudge) == 1
    assert state.pending_compliance_nudge is False


class PlainIteratorStreamDouble:
    """非生成器流替身——裸迭代器对象（``__anext__`` 逐块产出、``aclose`` 记关闭标记，无终结钩子）。"""

    def __init__(self, plan: Sequence[str]) -> None:
        """初始化分块脚本与拉取 / 关闭标记。

        Args:
            plan: 本流产出的分块列表（按序取用）。
        """
        self._plan: list[str] = list(plan)
        self.pulled: int = 0
        self.closed: bool = False

    def stream_by_role(
        self,
        role: Any,
        messages: Sequence[Any],
        params: Any = None,
        **kwargs: Any,
    ) -> PlainIteratorStreamDouble:
        """返回流替身本身（``def`` 返回裸迭代器——网关替身与流对象同一实例）。"""
        return self

    def __aiter__(self) -> PlainIteratorStreamDouble:
        """返回自身（裸迭代器形态——非异步生成器）。"""
        return self

    async def __anext__(self) -> ChatStreamChunkModel:
        """产出下一个分块并计数拉取（脚本耗尽即停止迭代）。"""
        if self.pulled >= len(self._plan):
            raise StopAsyncIteration
        part = self._plan[self.pulled]
        self.pulled += 1
        return ChatStreamChunkModel(content=part)

    async def aclose(self) -> None:
        """记录关闭标记（裸迭代器没有终结钩子——只有包装的 ``finally`` 能到达）。"""
        self.closed = True


async def test_non_generator_stream_is_closed_by_the_wrapper_on_early_exit() -> None:
    """非生成器流替身经真实包装在早退时被关闭：裸迭代器没有终结钩子，只有包装的 ``finally`` 能置关闭标记。"""
    gateway = PlainIteratorStreamDouble(["今天", "也很想你。"])
    service, state = await _make_service(gateway)
    messages: list[ChatMessageModel] = [
        ChatMessageModel(role=ChatMessageRole.USER, content="在吗")
    ]

    wrapper = service._stream_visible_text(
        messages, persona_id=str(state.persona_id), intimacy_level=None
    )
    pieces: list[str] = []
    async for piece in wrapper:
        pieces.append(piece)
        break
    await wrapper.aclose()

    assert gateway.closed is True
    assert gateway.pulled == 1


#: (b) 用例的三个流式面（键即 pytest 参数化 id 与报告名；值 = 定义类与方法名）。
_GATE_STREAM_FACES: dict[str, tuple[type[Any], str]] = {
    "LlmGateway.stream_by_role": (LlmGateway, "stream_by_role"),
    "LlmGateway._stream_for_entry": (LlmGateway, "_stream_for_entry"),
    "LlmHttpClient.stream": (LlmHttpClient, "stream"),
}


@pytest.mark.parametrize("face_id", _GATE_STREAM_FACES)
async def test_stream_faces_are_annotated_as_async_generators(face_id: str) -> None:
    """流式面标注为异步生成器：解析后的返回类型对象等于 ``AsyncGenerator[ChatStreamChunkModel, None]``（不比字符串形态）。"""
    owner, method_name = _GATE_STREAM_FACES[face_id]
    resolved = get_type_hints(getattr(owner, method_name))["return"]

    assert resolved == AsyncGenerator[ChatStreamChunkModel, None]
