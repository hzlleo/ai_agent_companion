"""chat 域流式首段门测试——首段扣留 / 关流重试 / 收尾提醒 / 待发提醒消费。

测试策略：门专用脚本化网关（每次 ``stream_by_role`` 调用按预设分块产出，
记录消息 / 参数 / 关键字，并统计被提前关闭的生成器个数——零真实网络）；
直供人格记录建会话；WARNING 观测经 loguru sink（按级别与来源函数过滤，
不看文案）。覆盖：首句成稿整体放行 / 违规首段关流重试一次 / 重试禁用
直通 / 守卫停用不扣留 / 120 字符帽放行 / 整条回复即首段 / 放行后违规留下
一轮提醒 / 重试流不二次检测 / 待发提醒一次性消费。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

import pytest
from loguru import logger

from packages.harness.chat.chat_models import ChatSessionStateModel
from packages.harness.chat.compliance_models import ComplianceGuardSettings
from packages.harness.chat.prompts import render_compliance_nudge
from packages.harness.chat.service import ChatService
from packages.harness.llm.llm_models import (
    ChatMessageRole,
    ChatResponseModel,
    ChatStreamChunkModel,
)
from packages.harness.persona.chara_card import CharaCardModel
from packages.harness.persona.dtos import PersonaRecordDTO

#: 门用例统一阈值（1.0——单权重信号「道歉开场」即可命中，用例不依赖叠加）。
_GATE_THRESHOLD: float = 1.0


class GateScriptedGateway:
    """门专用脚本化网关——每次流式调用按预设分块产出并记录请求。

    Attributes:
        calls: 流式调用记录（逐调用：消息 / 参数 / 关键字参数）。
        chat_calls: 非流式调用记录（门路径不应发生——供零调用断言）。
        closed_before_exhausted: 被提前关闭（未消费完分块即 ``aclose()``）
            的生成器个数——生成器捕获 ``GeneratorExit`` 递增。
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
        self.closed_before_exhausted: int = 0

    async def stream_by_role(
        self,
        role: Any,
        messages: Sequence[Any],
        params: Any = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatStreamChunkModel]:
        """记录流式请求并按当前调用的分块脚本逐块产出。"""
        plan = self._plans[min(len(self.calls), len(self._plans) - 1)]
        self.calls.append(
            {
                "messages": list(messages),
                "params": params,
                "kwargs": kwargs,
            }
        )
        try:
            for part in plan:
                yield ChatStreamChunkModel(content=part)
        except GeneratorExit:
            self.closed_before_exhausted += 1
            raise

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


def _record() -> PersonaRecordDTO:
    """直供人格记录（不走 DB）。"""
    return PersonaRecordDTO(
        id=7,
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


async def _make_service(
    gateway: GateScriptedGateway,
    settings: ComplianceGuardSettings | None = None,
) -> tuple[ChatService, ChatSessionStateModel]:
    """按给定网关构造服务与会话状态（守卫配置显式注入）。"""
    service = ChatService(
        gateway=gateway,
        compliance_settings=settings if settings is not None else _gate_settings(),
    )
    state = await service.create_session(persona=_record())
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


def _spy_first_stream(service: ChatService, gateway: GateScriptedGateway) -> None:
    """把首条流的关停计数挂到服务与网关之间的流缝隙上。

    网关侧生成器的关停计数需上游 ``stream_by_role`` 的生成器注解面配合
    （白名单内不可改）——本辅助在服务缝隙包一层计数生成器（增量于
    ``except GeneratorExit``，门命中的 ``aclose()`` 直达此处），关停语义
    的观测等价：门未关流时计数不增。
    """
    original = service._stream_visible_text

    async def counting(
        messages: Sequence[Any],
        *,
        persona_id: str,
        intimacy_level: int | None,
        params: Any = None,
    ) -> AsyncIterator[str]:
        stream = original(
            messages,
            persona_id=persona_id,
            intimacy_level=intimacy_level,
            params=params,
        )
        try:
            async for piece in stream:
                yield piece
        except GeneratorExit:
            gateway.closed_before_exhausted += 1
            raise

    service._stream_visible_text = counting


@contextmanager
def _capture_stream_reply_warnings() -> Iterator[list[Any]]:
    """收集 stream_reply 来源的 WARNING 记录（按级别与来源函数过滤，不看文案）。"""
    records: list[Any] = []
    handler_id = logger.add(
        lambda message: records.append(message.record)
        if message.record["level"].name == "WARNING"
        and message.record["function"] == "stream_reply"
        else None,
        level="WARNING",
    )
    try:
        yield records
    finally:
        logger.remove(handler_id)


async def test_clean_opening_is_released_at_the_first_sentence() -> None:
    """首句成稿即整体放行：首个交付块是完整首句，其后增量逐块透传。"""
    gateway = GateScriptedGateway([["今天", "过得", "怎么样", "？", "想你了"]])
    service, state = await _make_service(gateway)

    pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["今天过得怎么样？", "想你了"]
    assert len(gateway.calls) == 1
    assert gateway.calls[0]["messages"][-1].content != render_compliance_nudge("大肥鱼")
    assert gateway.calls[0]["params"] is None
    assert state.pending_compliance_nudge is False


async def test_violating_opening_closes_the_stream_and_retries_once() -> None:
    """违规首段：首流在放行任何文本前被关闭，带提醒块与提升温度重开一次。"""
    gateway = GateScriptedGateway(
        [["作为", "一个AI", "，你好"], ["今天", "也很想你。"]]
    )
    service, state = await _make_service(gateway)
    _spy_first_stream(service, gateway)

    pieces = await _run_stream(service, state, "在吗")

    assert "".join(pieces) == "今天也很想你。"
    assert len(gateway.calls) == 2
    assert gateway.chat_calls == []
    assert gateway.closed_before_exhausted == 1
    retry_call = gateway.calls[1]
    assert retry_call["messages"][-1].role == ChatMessageRole.SYSTEM
    assert retry_call["messages"][-1].content == render_compliance_nudge("大肥鱼")
    assert retry_call["params"] is not None
    assert retry_call["params"].temperature == pytest.approx(1.0)
    assert state.pending_compliance_nudge is False
    assert state.turns[-1].role == ChatMessageRole.ASSISTANT
    assert state.turns[-1].content == "今天也很想你。"


async def test_violating_opening_with_retries_disabled_is_delivered() -> None:
    """重试禁用（max_retries=0）：违规首段照常交付，不重试、不留提醒，只记一条告警。"""
    gateway = GateScriptedGateway([["作为", "一个AI。"]])
    service, state = await _make_service(gateway, _gate_settings(max_retries=0))

    with _capture_stream_reply_warnings() as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert "".join(pieces) == "作为一个AI。"
    assert len(gateway.calls) == 1
    assert len(warnings) == 1
    assert state.pending_compliance_nudge is False


async def test_disabled_guard_holds_nothing() -> None:
    """守卫停用：全部增量原样逐块放行（无扣留、无判定）。"""
    gateway = GateScriptedGateway([["作为", "一个AI", "，你好。"]])
    service, state = await _make_service(gateway, _gate_settings(enabled=False))

    pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["作为", "一个AI", "，你好。"]
    assert len(gateway.calls) == 1


async def test_opening_without_terminator_is_released_at_the_cap() -> None:
    """无句末边界的首段在字符帽放行：帽前零交付，帽到即整体放行。"""
    gateway = GateScriptedGateway([["一" * 119, "二", "三"]])
    service, state = await _make_service(gateway)

    pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["一" * 119 + "二", "三"]
    assert len(gateway.calls) == 1


async def test_whole_reply_held_at_stream_end_is_judged_whole() -> None:
    """整条回复即首段（无句末边界、低于帽）：命中即重试——消费方零首流文本。"""
    gateway = GateScriptedGateway([["抱歉", "打扰了"], ["来啦。"]])
    service, state = await _make_service(gateway)

    pieces = await _run_stream(service, state, "在吗")

    assert pieces == ["来啦。"]
    assert len(gateway.calls) == 2
    assert gateway.chat_calls == []


async def test_clean_opening_with_violating_rest_leaves_a_reminder() -> None:
    """首段干净 + 放行后违规：文本照常全量交付，流末命中留下轮一次性提醒。"""
    gateway = GateScriptedGateway([["今天", "忙完了。", "作为", "一个AI", "我帮你"]])
    service, state = await _make_service(gateway)

    with _capture_stream_reply_warnings() as warnings:
        pieces = await _run_stream(service, state, "在吗")

    assert "".join(pieces) == "今天忙完了。作为一个AI我帮你"
    assert len(gateway.calls) == 1
    assert len(warnings) == 1
    assert state.pending_compliance_nudge is True


async def test_retried_stream_is_not_checked_again() -> None:
    """重试流无条件采用：即便重试文本同样违规，也不二次检测、不留提醒。"""
    gateway = GateScriptedGateway(
        [["作为", "一个AI", "，你好"], ["作为", "一个AI。"]]
    )
    service, state = await _make_service(gateway)

    with _capture_stream_reply_warnings() as warnings:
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
    assert gateway.calls[0]["messages"][-1].content == render_compliance_nudge("大肥鱼")
    assert state.pending_compliance_nudge is False

    second_pieces = await _run_stream(service, state, "又来了")

    assert "".join(second_pieces) == "好。"
    assert len(gateway.calls) == 2
    assert gateway.calls[1]["messages"][-1].content != render_compliance_nudge("大肥鱼")
