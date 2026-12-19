"""心流门控纯函数测试——判定矩阵 / 连发合并 / 缓冲与排程状态。

覆盖：门控关闭直通；机器事件不回复；睡眠窗口延迟；连发合并与静默窗口
重排原料；回复间隔节流；未读积压阶梯延迟与封顶；关系亲近 / 亲密优先
应答；节律拟人延迟；缓冲上限裁剪确定性；入站记录与积压 / 缓冲边界。
全部为纯函数直调（零 I/O / 零真实配置 / 时间全部注入）。
"""

from __future__ import annotations

from packages.harness.chat.flow_gate import (
    clear_backlog,
    clear_pending,
    evaluate_flow_gate,
    mark_pending,
    merge_buffered_texts,
    record_inbound,
    remaining_quiet_ms,
    rhythm_state_from_gate,
)
from packages.harness.chat.flow_models import (
    FlowChatStateModel,
    FlowGateInputModel,
    FlowGateSettings,
    FlowReason,
    FlowVerdict,
)
from packages.harness.chat.persona_rotation_models import GroupPersonaSettings
from packages.harness.persona.relationship_models import (
    RelationshipStage,
    RelationshipSummaryModel,
)

_BASE_MS = 1_700_000_000_000

_DEFAULT_FLOW_LIMITS = FlowGateSettings()


def _settings(**overrides: object) -> FlowGateSettings:
    """构造启用状态的门控配置（测试覆盖值直供）。"""
    payload: dict[str, object] = {"enabled": True}
    payload.update(overrides)
    return FlowGateSettings.model_construct(**payload)


def _relationship(stage: RelationshipStage) -> RelationshipSummaryModel:
    """构造指定阶段的关系摘要（其余字段取空摘要形态）。"""
    return RelationshipSummaryModel(
        stage=stage,
        intimacy_level=3 if stage == RelationshipStage.INTIMATE else 2 if stage == RelationshipStage.CLOSE else 0,
        score=30.0 if stage in (RelationshipStage.CLOSE, RelationshipStage.INTIMATE) else 0.0,
        event_count=2,
        generated_at_ms=_BASE_MS,
    )


def _input(
    *,
    now_ms: int = _BASE_MS,
    arrivals: list[int] | None = None,
    backlog: int = 0,
    allowed: bool = True,
    delay_ms: int = 0,
    synthetic: bool = False,
    relationship: RelationshipSummaryModel | None = None,
) -> FlowGateInputModel:
    """构造门控判定输入（arrivals 是当前消息之前的历史；缺省清醒 / 无积压）。"""
    return FlowGateInputModel(
        now_ms=now_ms,
        is_synthetic=synthetic,
        rhythm=rhythm_state_from_gate(allowed=allowed, suggested_delay_ms=delay_ms),
        relationship=relationship,
        prior_arrivals_ms=list(arrivals or []),
        backlog_count=backlog,
    )


async def test_settings_env_surface_is_hard_overridden() -> None:
    """裸构造读到的门控与群聊配置恒为测试硬覆盖值（本地 .env 不得泄入）。"""
    flow = FlowGateSettings()
    assert flow.enabled is False
    assert flow.burst_window_ms == 4000
    assert flow.burst_count == 3
    assert flow.merge_quiet_ms == 2500
    assert flow.min_reply_gap_ms == 1200
    assert flow.pending_grace_ms == 60000
    group = GroupPersonaSettings()
    assert group.enabled is False
    assert group.max_responders == 1
    assert group.cooldown_ms == 60000


async def test_disabled_gate_always_replies() -> None:
    """门控关闭：恒立即回复且零延迟（直通形态）。"""
    decision = evaluate_flow_gate(
        _input(backlog=99, allowed=False, delay_ms=5000),
        FlowGateSettings(enabled=False),
    )
    assert decision.verdict == FlowVerdict.REPLY
    assert decision.delay_ms == 0
    assert decision.reason == FlowReason.DISABLED


async def test_synthetic_event_is_skipped() -> None:
    """机器生成事件：不进入人类回合式回复。"""
    decision = evaluate_flow_gate(_input(synthetic=True), _settings())
    assert decision.verdict == FlowVerdict.SKIP
    assert decision.reason == FlowReason.SYNTHETIC_EVENT


async def test_sleep_window_defers_until_wake() -> None:
    """睡眠窗口：延迟采用节律门的距醒来毫秒。"""
    decision = evaluate_flow_gate(
        _input(allowed=False, delay_ms=27_000_000), _settings()
    )
    assert decision.verdict == FlowVerdict.DEFER
    assert decision.delay_ms == 27_000_000
    assert decision.reason == FlowReason.SLEEP_WINDOW


async def test_burst_merges_when_prior_history_plus_current_reaches_threshold() -> None:
    """窗口内历史 + 当前消息达阈值：转合并（静默窗口从当前消息起算）。"""
    arrivals = [_BASE_MS - 800, _BASE_MS - 400]
    decision = evaluate_flow_gate(
        _input(arrivals=arrivals),
        _settings(burst_window_ms=4000, burst_count=3, merge_quiet_ms=2500),
    )
    assert decision.verdict == FlowVerdict.MERGE
    assert decision.delay_ms == 2500
    assert decision.reason == FlowReason.BURST_MERGE


async def test_burst_history_alone_below_threshold_replies() -> None:
    """历史未达阈值（不含当前只有一条）：不合并。"""
    decision = evaluate_flow_gate(
        _input(arrivals=[_BASE_MS - 400]),
        _settings(burst_window_ms=4000, burst_count=3, min_reply_gap_ms=0),
    )
    assert decision.verdict == FlowVerdict.REPLY
    assert decision.reason == FlowReason.NORMAL


async def test_burst_outside_window_does_not_merge() -> None:
    """窗口外的历史入站不参与连发计数。"""
    arrivals = [_BASE_MS - 60_000, _BASE_MS - 50_000]
    decision = evaluate_flow_gate(
        _input(arrivals=arrivals),
        _settings(burst_window_ms=4000, burst_count=3, min_reply_gap_ms=0),
    )
    assert decision.verdict == FlowVerdict.REPLY


async def test_density_pacing_defers_short_gap_follow_up() -> None:
    """显式历史末条即上一条入站：间隔不足最小间隔时补齐剩余毫秒。"""
    decision = evaluate_flow_gate(
        _input(arrivals=[_BASE_MS - 300]),
        _settings(burst_count=3, min_reply_gap_ms=1200),
    )
    assert decision.verdict == FlowVerdict.DEFER
    assert decision.delay_ms == 900
    assert decision.reason == FlowReason.DENSITY_PACING


async def test_density_pacing_history_matches_now_is_literal_prior() -> None:
    """历史末条与 now 同毫秒：按字面参与判定（不做「末条即当前」推断）。"""
    decision = evaluate_flow_gate(
        _input(arrivals=[_BASE_MS - 300, _BASE_MS]),
        _settings(burst_count=10, min_reply_gap_ms=1200),
    )
    assert decision.verdict == FlowVerdict.DEFER
    assert decision.delay_ms == 1200
    assert decision.reason == FlowReason.DENSITY_PACING


async def test_empty_prior_history_replies_immediately() -> None:
    """空历史：当前消息是首条入站，无密度延迟。"""
    decision = evaluate_flow_gate(
        _input(arrivals=[]), _settings(burst_count=3, min_reply_gap_ms=1200)
    )
    assert decision.verdict == FlowVerdict.REPLY
    assert decision.reason == FlowReason.NORMAL


async def test_density_pacing_replies_when_gap_reaches_minimum() -> None:
    """追发间隔达到最小回复间隔：不延迟，落入正常立即回复。"""
    decision = evaluate_flow_gate(
        _input(arrivals=[_BASE_MS - 3500]),
        _settings(burst_count=3, min_reply_gap_ms=1200),
    )
    assert decision.verdict == FlowVerdict.REPLY
    assert decision.delay_ms == 0
    assert decision.reason == FlowReason.NORMAL


async def test_backlog_defers_with_step_and_cap() -> None:
    """未读积压：阶梯延迟并按上限封顶。"""
    decision = evaluate_flow_gate(
        _input(backlog=9),
        _settings(
            backlog_defer_threshold=6,
            backlog_defer_step_ms=8000,
            backlog_defer_max_ms=90000,
        ),
    )
    assert decision.verdict == FlowVerdict.DEFER
    assert decision.delay_ms == 32000
    assert decision.reason == FlowReason.BACKLOG_DEFER
    capped = evaluate_flow_gate(
        _input(backlog=100),
        _settings(
            backlog_defer_threshold=6,
            backlog_defer_step_ms=8000,
            backlog_defer_max_ms=90000,
        ),
    )
    assert capped.delay_ms == 90000


async def test_close_relationship_bypasses_throttles() -> None:
    """亲近 / 亲密关系：跳过密度与积压节流，优先应答。"""
    decision = evaluate_flow_gate(
        _input(
            backlog=20,
            arrivals=[_BASE_MS - 200],
            relationship=_relationship(RelationshipStage.CLOSE),
        ),
        _settings(backlog_defer_threshold=6, min_reply_gap_ms=1200),
    )
    assert decision.verdict == FlowVerdict.REPLY
    assert decision.reason == FlowReason.RELATIONSHIP_PRIORITY
    stranger = evaluate_flow_gate(
        _input(backlog=20, relationship=_relationship(RelationshipStage.STRANGER)),
        _settings(backlog_defer_threshold=6),
    )
    assert stranger.verdict == FlowVerdict.DEFER


async def test_sleep_window_outranks_relationship_priority() -> None:
    """睡眠窗口优先于关系优先（人睡了，关系再近也不叫醒）。"""
    decision = evaluate_flow_gate(
        _input(
            allowed=False,
            delay_ms=3600_000,
            backlog=20,
            relationship=_relationship(RelationshipStage.INTIMATE),
        ),
        _settings(),
    )
    assert decision.verdict == FlowVerdict.DEFER
    assert decision.reason == FlowReason.SLEEP_WINDOW


async def test_rhythm_delay_defers_awake_reply() -> None:
    """清醒时段的拟人延迟：转延迟批次，不做即时回复。"""
    decision = evaluate_flow_gate(_input(delay_ms=2500), _settings())
    assert decision.verdict == FlowVerdict.DEFER
    assert decision.delay_ms == 2500
    assert decision.reason == FlowReason.RHYTHM_DELAY


async def test_plain_awake_message_replies_immediately() -> None:
    """无特殊信号：立即回复。"""
    decision = evaluate_flow_gate(_input(), _settings())
    assert decision.verdict == FlowVerdict.REPLY
    assert decision.reason == FlowReason.NORMAL


async def test_merge_keeps_newest_messages_and_reports_drops() -> None:
    """合并超出上限：保留最近条目、按入站顺序连接并报告丢弃条数。"""
    merged = merge_buffered_texts(
        ["m1", "m2", "m3", "m4"], _settings(merge_max_messages=2)
    )
    assert merged.text == "m3\nm4"
    assert merged.used_count == 2
    assert merged.dropped_count == 2
    empty = merge_buffered_texts([], _settings())
    assert empty.text == ""
    assert empty.used_count == 0
    assert empty.dropped_count == 0


async def test_record_inbound_caps_history_and_buffer() -> None:
    """入站记录：到达历史与缓冲均按门控配置上限保留最近条目。"""
    flow = FlowGateSettings()
    state = FlowChatStateModel()
    for index in range(flow.buffered_text_limit + 5):
        state = record_inbound(
            state,
            f"m{index}",
            _BASE_MS + index,
            arrival_history_limit=flow.arrival_history_limit,
            buffered_text_limit=flow.buffered_text_limit,
        )
    assert len(state.recent_arrival_ms) == flow.arrival_history_limit
    assert len(state.buffered_texts) == flow.buffered_text_limit
    assert state.buffered_texts[-1] == f"m{flow.buffered_text_limit + 4}"
    assert state.backlog_count == flow.buffered_text_limit + 5


async def test_record_inbound_keeps_the_settings_limits() -> None:
    """入站记录按调用方给定的配置上限裁剪（到达 5 条 / 缓冲 7 条）。"""
    state = FlowChatStateModel()
    for index in range(12):
        state = record_inbound(
            state,
            f"m{index}",
            _BASE_MS + index,
            arrival_history_limit=5,
            buffered_text_limit=7,
        )
    assert len(state.recent_arrival_ms) == 5
    assert len(state.buffered_texts) == 7
    assert state.buffered_texts[-1] == "m11"
    assert state.backlog_count == 12


async def test_record_inbound_without_user_text_keeps_arrival_only() -> None:
    """仅附件入站（has_user_text=False）：只记录到达时刻，不计未读、不追加缓冲。"""
    state = record_inbound(
        FlowChatStateModel(),
        "旧文本",
        _BASE_MS,
        arrival_history_limit=_DEFAULT_FLOW_LIMITS.arrival_history_limit,
        buffered_text_limit=_DEFAULT_FLOW_LIMITS.buffered_text_limit,
    )
    state = record_inbound(
        state,
        "",
        _BASE_MS + 10,
        has_user_text=False,
        arrival_history_limit=_DEFAULT_FLOW_LIMITS.arrival_history_limit,
        buffered_text_limit=_DEFAULT_FLOW_LIMITS.buffered_text_limit,
    )
    assert state.buffered_texts == ["旧文本"]
    assert state.backlog_count == 1
    assert state.recent_arrival_ms == [_BASE_MS, _BASE_MS + 10]


async def test_record_inbound_counts_only_user_text_backlog() -> None:
    """积压只统计用户文本入站：纯媒体序列后接文本，积压为文本条数。"""
    state = FlowChatStateModel()
    for index in range(3):
        state = record_inbound(
            state,
            "[图片]",
            _BASE_MS + index,
            has_user_text=False,
            arrival_history_limit=_DEFAULT_FLOW_LIMITS.arrival_history_limit,
            buffered_text_limit=_DEFAULT_FLOW_LIMITS.buffered_text_limit,
        )
    assert state.backlog_count == 0
    state = record_inbound(
        state,
        "第一句",
        _BASE_MS + 10,
        arrival_history_limit=_DEFAULT_FLOW_LIMITS.arrival_history_limit,
        buffered_text_limit=_DEFAULT_FLOW_LIMITS.buffered_text_limit,
    )
    state = record_inbound(
        state,
        "第二句",
        _BASE_MS + 20,
        arrival_history_limit=_DEFAULT_FLOW_LIMITS.arrival_history_limit,
        buffered_text_limit=_DEFAULT_FLOW_LIMITS.buffered_text_limit,
    )
    assert state.backlog_count == 2
    assert state.buffered_texts == ["第一句", "第二句"]
    assert len(state.recent_arrival_ms) == 5


async def test_pending_and_backlog_state_transitions() -> None:
    """排程标记 / 清除与积压清空的状态迁移保持显式。"""
    state = record_inbound(
        FlowChatStateModel(),
        "你好",
        _BASE_MS,
        arrival_history_limit=_DEFAULT_FLOW_LIMITS.arrival_history_limit,
        buffered_text_limit=_DEFAULT_FLOW_LIMITS.buffered_text_limit,
    )
    pending = mark_pending(state, due_ms=_BASE_MS + 2000)
    assert pending.pending is True
    assert pending.pending_due_ms == _BASE_MS + 2000
    cleared = clear_pending(pending)
    assert cleared.pending is False
    assert cleared.pending_due_ms is None
    drained = clear_backlog(cleared)
    assert drained.backlog_count == 0
    assert drained.buffered_texts == []
    assert drained.recent_arrival_ms == [_BASE_MS]


async def test_remaining_quiet_window_is_deterministic() -> None:
    """静默窗口剩余毫秒：按最后入站与注入时刻确定性计算。"""
    state = FlowChatStateModel(recent_arrival_ms=[_BASE_MS - 500])
    settings = _settings(merge_quiet_ms=2500)
    assert remaining_quiet_ms(state, _BASE_MS, settings) == 2000
    assert remaining_quiet_ms(state, _BASE_MS + 5000, settings) == 0
    assert remaining_quiet_ms(FlowChatStateModel(), _BASE_MS, settings) == 0
