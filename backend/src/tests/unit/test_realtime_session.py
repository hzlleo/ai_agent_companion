"""实时语音会话引擎测试——协议端到端（内存双工 / 脚本 fake / 伪时钟）。

覆盖面：会话建立与拒绝面、VAD 切段 → 转写 → 回复 → 逐句音频的完整链路、
中途转写节流、强制切段、手动 / VAD 打断（任务取消无泄漏）、打断关闭态、
背压丢最旧块、空闲 / 最大时长、客户端结束（尾段冲刷）、ASR / 生成 / TTS
失败的可恢复语义、TTS 关闭降级、传输断开、心跳应答。

全部用例零真实网络、零固定等待：出站消息经事件谓词等待，超时判定经
伪时钟 + 注入休眠面驱动。
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
from collections.abc import Iterator
from typing import Any

import pytest
from loguru import logger
from pydantic import ValidationError

from packages.harness.chat.chat_models import ChatSessionStateModel
from packages.harness.chat.service import ChatService
from packages.harness.config.models import VoiceSettings
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.llm.limits import ContextBudgetModel, limits_for_request
from packages.harness.llm.llm_models import ChatResponseModel, ChatStreamChunkModel
from packages.harness.persona.dtos import PersonaRecordDTO
from packages.harness.voice.realtime_models import (
    REALTIME_AUDIO_CHUNK_MAX_BYTES,
    REALTIME_OUTBOUND_ADAPTER,
    RealtimeCloseReason,
    RealtimeVoiceSettings,
)
from packages.harness.voice.realtime_session import (
    ChatSessionStreamAdapter,
    RealtimeVoiceSession,
)
from packages.harness.voice.realtime_vad import EnergyVad, VadFeedResultModel, build_vad_config
from tests.realtime_fakes import (
    FakeClock,
    FakeRealtimeTransport,
    FakeVoiceService,
    ScriptedChatStream,
    SteppedSleeper,
    asr_failure,
    audio_message,
    instant_sleeper,
    loud_frame,
    parked_sleeper,
    persona_record,
    realtime_settings,
    silence_frame,
    start_message,
    tts_failure,
    voice_settings,
    wait_until,
)

#: 测试等待预算秒数（只用于兜底，不参与业务时序）。
_WAIT_TIMEOUT: float = 5.0


class SessionHarness:
    """会话测试装配体（传输 / 语音 / 聊天 / 时钟 / 会话任务一体）。"""

    def __init__(self, **settings_overrides: Any) -> None:
        self.clock = FakeClock()
        self.transport = FakeRealtimeTransport()
        self.voice = FakeVoiceService()
        self.chat = ScriptedChatStream()
        self.persona: PersonaRecordDTO | None = persona_record()
        self.settings: RealtimeVoiceSettings = realtime_settings(**settings_overrides)
        self.voice_config: VoiceSettings = voice_settings()
        self.session: RealtimeVoiceSession | None = None
        self.task: asyncio.Task[None] | None = None

    async def boot(
        self,
        *,
        sleeper: Any = parked_sleeper,
        asr_enabled: bool = True,
        tts_enabled: bool = True,
        push_start: bool = True,
    ) -> None:
        """创建会话并推入 start（缺省直到 ready 返回）。"""
        self.voice_config = voice_settings(asr=asr_enabled, tts=tts_enabled)
        self.session = RealtimeVoiceSession(
            transport=self.transport,
            realtime_settings=self.settings,
            voice_settings=self.voice_config,
            chat=self.chat,
            voice_service=self.voice,
            persona=self.persona,
            clock=self.clock,
            sleeper=sleeper,
            watchdog_tick_seconds=0.01,
        )
        self.task = asyncio.create_task(self.session.run())
        if push_start:
            await self.transport.push(start_message())
            await self.wait_for_type("ready")

    async def push(self, message: dict[str, Any]) -> None:
        """投递上行消息。"""
        await self.transport.push(message)

    async def push_frames(self, frames: list[bytes], start_seq: int = 0) -> None:
        """按序投递音频帧。"""
        for offset, frame in enumerate(frames):
            await self.transport.push(audio_message(start_seq + offset, frame))

    async def wait_for_type(self, message_type: str, *, count: int = 1) -> list[dict[str, Any]]:
        """等待指定类型下行消息累计出现 count 条。"""

        def _predicate(sent: list[dict[str, Any]]) -> bool:
            return sum(1 for message in sent if message.get("type") == message_type) >= count

        return await self.transport.wait_for(_predicate, timeout=_WAIT_TIMEOUT)

    def messages(self, message_type: str) -> list[dict[str, Any]]:
        """按类型取已下行消息。"""
        return self.transport.messages_of(message_type)

    def types(self) -> list[str]:
        """已下行消息类型序列。"""
        return self.transport.types()

    async def finish_chat(self, deltas: list[str]) -> None:
        """投喂一轮回复增量并结束生成。"""
        for delta in deltas:
            await self.chat.push(delta)
        await self.chat.finish()

    async def request_end(self) -> None:
        """请求客户端结束并等待会话任务收尾。"""
        if self.task is None:
            return
        if not self.task.done():
            await self.push({"type": "end", "ts_ms": 0})
        await asyncio.wait_for(self.task, timeout=_WAIT_TIMEOUT)

    async def await_close(self) -> None:
        """等待会话自主关闭（超时 / 断开 / 拒绝路径）。"""
        assert self.task is not None
        await asyncio.wait_for(self.task, timeout=_WAIT_TIMEOUT)


class _ExplodingVad(EnergyVad):
    """首次 feed 即抛内部异常的伪 VAD（音频工人防御面故障注入）。"""

    def __init__(self) -> None:
        """以测试缺省 VAD 配置初始化（仅覆写 feed 行为）。"""
        super().__init__(build_vad_config(realtime_settings()))

    def feed(self, pcm16: bytes, now_ms: int) -> VadFeedResultModel:
        """模拟 VAD 内部故障。"""
        raise RuntimeError("vad boom")


def _last_state(sent: list[dict[str, Any]]) -> str | None:
    """取最后一条 state 消息的相位值。"""
    states = [message["state"] for message in sent if message.get("type") == "state"]
    return states[-1] if states else None


async def _wait_state(harness: SessionHarness, phase: str) -> None:
    """等待指定相位的 state 消息出现。"""

    def _predicate(sent: list[dict[str, Any]]) -> bool:
        return any(
            message.get("type") == "state" and message.get("state") == phase
            for message in sent
        )

    await harness.transport.wait_for(_predicate, timeout=_WAIT_TIMEOUT)


def _mark(harness: SessionHarness) -> int:
    """记录当前出站记录长度（后续等待只看新消息——避免历史的 listening 误命中）。"""
    return len(harness.transport.sent)


async def _wait_type_after(
    harness: SessionHarness, message_type: str, mark: int, *, count: int = 1
) -> None:
    """等待标记之后出现指定类型的 count 条下行消息。"""

    def _predicate(sent: list[dict[str, Any]]) -> bool:
        return sum(1 for message in sent[mark:] if message.get("type") == message_type) >= count

    await harness.transport.wait_for(_predicate, timeout=_WAIT_TIMEOUT)


async def _wait_state_after(harness: SessionHarness, phase: str, mark: int) -> None:
    """等待标记之后出现指定相位的 state 消息。"""

    def _predicate(sent: list[dict[str, Any]]) -> bool:
        return any(
            message.get("type") == "state" and message.get("state") == phase
            for message in sent[mark:]
        )

    await harness.transport.wait_for(_predicate, timeout=_WAIT_TIMEOUT)


# ---------------------------------------------------------------------------
# 会话建立 / 拒绝面
# ---------------------------------------------------------------------------


async def test_start_ready_declares_capabilities_and_limits() -> None:
    """start → ready：能力 / 协议版本 / VAD 参数 / 资源上限 / listening 相位。"""
    harness = SessionHarness()
    await harness.boot()
    ready = harness.messages("ready")[0]
    assert ready["protocol_version"] == "1"
    assert ready["sample_rate_hz"] == 16000
    assert ready["channels"] == 1
    assert ready["audio_format"] == "wav"
    assert ready["asr_enabled"] is True
    assert ready["tts_enabled"] is True
    assert ready["barge_in_enabled"] is True
    assert ready["vad"]["min_speech_ms"] == 100
    assert ready["limits"]["audio_queue_max_chunks"] == 8
    assert _last_state(harness.transport.sent) == "listening"
    assert harness.session is not None
    assert harness.session.session_id == ready["session_id"]
    await harness.request_end()
    assert harness.session.metrics.closed_reason is not None
    assert harness.session.active_task_count == 0


async def test_start_rejected_when_asr_disabled() -> None:
    """ASR 未启用 → error(CONFLICT) + closed(session_rejected)。"""
    harness = SessionHarness()
    await harness.boot(asr_enabled=False, push_start=False)
    await harness.push(start_message())
    await harness.await_close()
    errors = harness.messages("error")
    assert errors and errors[0]["code"] == "CONFLICT"
    assert errors[0]["recoverable"] is False
    assert harness.messages("closed")[0]["reason"] == "session_rejected"
    assert harness.transport.closed is not None
    # ready 未下发（能力不足直接拒绝）。
    assert harness.messages("ready") == []


async def test_start_rejects_sample_rate_mismatch() -> None:
    """客户端采集采样率与服务端不一致 → 拒绝（避免转写音高错乱）。"""
    harness = SessionHarness()
    await harness.boot(push_start=False)
    await harness.push(start_message(sample_rate_hz=8000))
    await harness.await_close()
    errors = harness.messages("error")
    assert errors and errors[0]["code"] == "VALIDATION_ERROR"
    assert harness.messages("closed")[0]["reason"] == "session_rejected"


async def test_start_rejects_persona_mismatch() -> None:
    """start.persona_id 与连接绑定人格不一致 → 拒绝。"""
    harness = SessionHarness()
    await harness.boot(push_start=False)
    await harness.push(start_message(persona_id=42))
    await harness.await_close()
    errors = harness.messages("error")
    assert errors and errors[0]["code"] == "VALIDATION_ERROR"
    assert harness.messages("closed")[0]["reason"] == "session_rejected"


async def test_second_start_is_recoverable_error() -> None:
    """重复 start（单连接单会话）→ 可恢复 error，会话继续可用。"""
    harness = SessionHarness()
    await harness.boot()
    await harness.push(start_message())
    await harness.wait_for_type("error")
    error = harness.messages("error")[-1]
    assert error["recoverable"] is True
    assert "单连接单会话" in error["message"]
    await harness.request_end()
    assert len(harness.messages("ready")) == 1


async def test_message_before_start_and_invalid_json_are_recoverable() -> None:
    """未 start 的音频 / 非法 JSON → 可恢复 error；start 之后会话照常可用。"""
    harness = SessionHarness()
    await harness.boot(push_start=False)
    await harness.push(audio_message(0, loud_frame()))
    await harness.transport.push_raw("{not json")
    await harness.wait_for_type("error", count=2)
    assert all(message["recoverable"] for message in harness.messages("error"))
    await harness.push(start_message())
    await harness.wait_for_type("ready")
    await harness.request_end()


async def test_ping_is_answered_with_state() -> None:
    """心跳 ping → state（当前相位）应答。"""
    harness = SessionHarness()
    await harness.boot()
    before = len(harness.messages("state"))
    await harness.push({"type": "ping", "ts_ms": 0})
    await harness.transport.wait_for(
        lambda sent: len([m for m in sent if m.get("type") == "state"]) > before
    )
    assert harness.messages("state")[-1]["state"] == "listening"


# ---------------------------------------------------------------------------
# 完整链路（VAD → ASR → 生成 → 句切 → TTS 下行）
# ---------------------------------------------------------------------------


async def test_full_duplex_turn_produces_transcript_text_and_audio() -> None:
    """完整链路：切段转写 → 生成增量 → 逐句音频分片 → 回合收尾回聆听。"""
    harness = SessionHarness()
    await harness.boot()
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("final_transcript")
    transcript = harness.messages("final_transcript")[0]
    assert transcript["text"] == "你好呀"
    assert transcript["segment_id"].startswith("seg-")
    assert harness.voice.asr_calls
    await harness.finish_chat(["你好。今天", "怎么样？"])
    await harness.wait_for_type("assistant_text", count=3)
    await _wait_state(harness, "speaking")
    await _wait_state(harness, "listening")
    audio = harness.messages("audio_chunk")
    assert audio, "逐句 TTS 应产生音频分片"
    assert audio[0]["content_type"] == "audio/wav"
    assert audio[0]["total_chunks"] >= 1
    assert all(
        harness.messages("audio_chunk")[0]["turn_id"] == chunk["turn_id"] for chunk in audio
    )
    finals = [m for m in harness.messages("assistant_text") if m["final"]]
    assert finals and finals[-1]["text"] == "你好。今天怎么样？"
    await harness.request_end()
    assert harness.session is not None
    metrics = harness.session.metrics
    assert metrics.final_transcripts == 1
    assert metrics.generations == 1
    assert metrics.tts_sentences == 2
    assert metrics.audio_chunks_sent == len(audio)
    assert metrics.interruptions == 0
    assert harness.messages("closed")[0]["reason"] == "client_end"
    assert harness.session.active_task_count == 0


async def test_tts_sentence_indexes_are_per_turn_monotonic() -> None:
    """同轮多句的 sentence_index 必须单调递增（客户端按该键聚合分片）。"""
    harness = SessionHarness()
    await harness.boot()
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("final_transcript")
    mark = _mark(harness)
    await harness.finish_chat(["第一句话。", "第二句话。", "第三句话？"])
    await _wait_state_after(harness, "listening", mark)
    chunks = harness.messages("audio_chunk")
    indexes = sorted({int(chunk["sentence_index"]) for chunk in chunks})
    assert indexes == [0, 1, 2]
    # 同一句的分片总数与实际分片数一致（客户端据此判断收齐）。
    for index in indexes:
        parts = [chunk for chunk in chunks if chunk["sentence_index"] == index]
        assert len(parts) == int(parts[0]["total_chunks"])
        assert sorted(int(part["seq"]) for part in parts) == list(range(len(parts)))
    await harness.request_end()


async def test_short_burst_is_discarded_without_asr_call() -> None:
    """短语音（低于最短门槛）丢弃：不调 ASR、不下发 final transcript。"""
    harness = SessionHarness(vad_min_speech_ms=500, vad_max_segment_ms=1000)
    await harness.boot()
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.push({"type": "ping", "ts_ms": 0})
    await harness.wait_for_type("state", count=2)
    assert harness.messages("final_transcript") == []
    assert harness.voice.asr_calls == []
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.metrics.segments_discarded == 1


async def test_empty_transcript_returns_to_listening_without_generation() -> None:
    """空转写（端点无识别结果）：不下发 final、不生成回复、相位回聆听。"""
    harness = SessionHarness()
    await harness.boot()
    harness.voice.asr_text = "   "
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    # state 序：listening（建立）→ thinking（切段）→ listening（空转写收尾）。
    await harness.wait_for_type("state", count=3)
    assert _last_state(harness.transport.sent) == "listening"
    assert harness.messages("final_transcript") == []
    assert harness.voice.asr_calls != []
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.metrics.generations == 0


async def test_audio_worker_failure_emits_error_and_closes() -> None:
    """音频工人内部异常：下行可恢复 error → 会话 internal_error 关闭、任务清零。"""
    harness = SessionHarness()
    await harness.boot()
    assert harness.session is not None
    harness.session._vad = _ExplodingVad()
    await harness.push(audio_message(0, loud_frame()))
    await harness.await_close()
    errors = harness.messages("error")
    assert errors
    assert errors[-1]["code"] == "INTERNAL_ERROR"
    assert errors[-1]["recoverable"] is True
    assert harness.messages("closed")[0]["reason"] == "internal_error"
    assert harness.session.active_task_count == 0
    assert harness.session.task_failure_count == 1


async def test_transcribe_segment_tolerates_empty_and_short_pcm() -> None:
    """空 / 不足一帧的 PCM：WAV 封装失败被防御捕获（error，会话不抛）。"""
    harness = SessionHarness()
    await harness.boot()
    assert harness.session is not None
    before = len(harness.messages("error"))
    await harness.session._transcribe_segment(
        "seg-empty", b"", 0, interrupt_seq=1, segment_seq=1
    )
    await harness.session._transcribe_segment(
        "seg-short", b"\x01", 0, interrupt_seq=1, segment_seq=1
    )
    errors = harness.messages("error")[before:]
    assert len(errors) == 2
    assert all(error["code"] == "INTERNAL_ERROR" for error in errors)
    assert harness.voice.asr_calls == []
    await harness.request_end()


async def test_forced_segment_on_speech_ceiling() -> None:
    """长独白达到单段上限强制切段并送 ASR（无需静音窗口）。"""
    harness = SessionHarness(
        vad_max_segment_ms=500, vad_silence_end_ms=5000, vad_min_speech_ms=100
    )
    await harness.boot()
    await harness.push_frames([loud_frame() for _ in range(5)])
    await harness.wait_for_type("final_transcript")
    assert harness.messages("final_transcript")[0]["text"] == "你好呀"
    await harness.finish_chat(["收到。"])
    await _wait_state(harness, "listening")
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.metrics.segments_forced == 1


async def test_partial_transcript_is_throttled_and_shares_segment_id() -> None:
    """中途转写：节流后下发 partial，语段标识与 final 一致。"""
    harness = SessionHarness(
        partial_transcript_interval_ms=50,
        partial_min_speech_ms=100,
        vad_silence_end_ms=300,
        vad_max_segment_ms=5000,
    )
    await harness.boot()
    await harness.push_frames([loud_frame(), loud_frame()])
    await harness.push_frames([loud_frame()], start_seq=2)
    await harness.wait_for_type("partial_transcript")
    partial = harness.messages("partial_transcript")[0]
    assert partial["text"] == "你好呀"
    await harness.push_frames([silence_frame() for _ in range(3)], start_seq=3)
    await harness.wait_for_type("final_transcript")
    assert harness.messages("final_transcript")[0]["segment_id"] == partial["segment_id"]
    mark = _mark(harness)
    await harness.finish_chat(["嗯。"])
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.metrics.partial_transcripts >= 1


async def test_end_flushes_pending_segment_before_close() -> None:
    """客户端 end：冲刷在途语段（转写 + 回复）后优雅关闭。"""
    harness = SessionHarness(vad_silence_end_ms=5000)
    await harness.boot()
    await harness.push_frames([loud_frame(), loud_frame(), loud_frame()])
    await harness.push({"type": "end", "ts_ms": 0})
    await harness.wait_for_type("final_transcript")
    await harness.finish_chat(["我在。"])
    assert harness.task is not None
    await asyncio.wait_for(harness.task, timeout=_WAIT_TIMEOUT)
    assert harness.messages("final_transcript")[0]["text"] == "你好呀"
    assert harness.messages("closed")[0]["reason"] == "client_end"
    assert harness.transport.closed == (1000, "client_end")


async def test_tts_disabled_yields_text_only_turn() -> None:
    """TTS 关闭：ready 声明 tts_enabled=false，回合只下行文本（无音频分片）。"""
    harness = SessionHarness()
    await harness.boot(tts_enabled=False)
    assert harness.messages("ready")[0]["tts_enabled"] is False
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("final_transcript")
    mark = _mark(harness)
    await harness.finish_chat(["晚安。"])
    await _wait_type_after(harness, "assistant_text", mark, count=2)
    await _wait_state_after(harness, "listening", mark)
    assert harness.messages("audio_chunk") == []
    assert harness.messages("assistant_text")
    assert harness.voice.tts_calls == []
    await harness.request_end()


# ---------------------------------------------------------------------------
# 打断
# ---------------------------------------------------------------------------


async def test_manual_barge_in_cancels_inflight_generation() -> None:
    """手动打断：取消在途生成 + 下行 interrupted + state(listening)，任务回收。"""
    harness = SessionHarness()
    await harness.boot()
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("final_transcript")
    mark = _mark(harness)
    # 生成已启动但尚未产出增量（脚本队列为空 → 生成器阻塞）。
    await harness.push({"type": "barge_in", "ts_ms": 0, "reason": "manual"})
    await harness.wait_for_type("interrupted")
    interrupted = harness.messages("interrupted")[0]
    assert interrupted["reason"] == "manual"
    assert interrupted["turn_id"].startswith("turn-")
    await _wait_state_after(harness, "listening", mark)
    assert _last_state(harness.transport.sent) == "listening"
    assert harness.chat.finished is True
    assert harness.session is not None
    assert harness.session.metrics.interruptions == 1
    await harness.request_end()
    assert harness.session.active_task_count == 0


async def test_vad_barge_in_during_playback_cancels_tts() -> None:
    """VAD 检测到新语音打断播报：取消 TTS 在途任务、清空未合成句、回到聆听。"""
    harness = SessionHarness()
    await harness.boot()
    await harness.chat.push("第一句话。")
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("audio_chunk")
    await _wait_state(harness, "speaking")
    # 阻塞后续合成（第二句在途中），再制造新语音。
    harness.voice.tts_gate = asyncio.Event()
    harness.voice.tts_started.clear()
    await harness.chat.push("第二句话。")
    await asyncio.wait_for(harness.voice.tts_started.wait(), timeout=_WAIT_TIMEOUT)
    mark = _mark(harness)
    await harness.push_frames([loud_frame(), loud_frame()], start_seq=10)
    await harness.wait_for_type("interrupted")
    interrupted = harness.messages("interrupted")[0]
    assert interrupted["reason"] == "vad"
    assert harness.session is not None
    assert harness.session.metrics.interruptions == 1
    await _wait_state_after(harness, "listening", mark)
    assert _last_state(harness.transport.sent) == "listening"
    # 在途 TTS 已被取消：第二句在合成门闩上被打断（不会产出音频分片）。
    assert harness.voice.tts_calls == ["第一句话。", "第二句话。"]
    # 打断后新语段的生成轮次在收尾时消费预置脚本（end 会等待轮次播完）；
    # 释放合成门闩——第二句已在打断时被取消，新轮合成照常完成。
    harness.voice.tts_gate = None
    await harness.chat.push("好的，你说。")
    await harness.chat.finish()
    await harness.request_end()
    assert harness.session.active_task_count == 0


async def test_barge_in_disabled_keeps_playback_and_turn_completes() -> None:
    """打断开关关闭：播放中检测到新语音不打断，回合照常收尾。"""
    harness = SessionHarness(barge_in_enabled=False)
    await harness.boot()
    assert harness.messages("ready")[0]["barge_in_enabled"] is False
    await harness.chat.push("第一句话。")
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("audio_chunk")
    mark = _mark(harness)
    await harness.push_frames([loud_frame(), loud_frame()], start_seq=10)
    await harness.chat.finish()
    await _wait_state_after(harness, "listening", mark)
    assert harness.messages("interrupted") == []
    await harness.chat.push("第二句回复。")
    await harness.chat.finish()
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.metrics.interruptions == 0


async def test_session_leaves_no_orphan_tasks_after_barge_in_and_close() -> None:
    """打断 + 关闭后除测试自身外无遗留任务（事件循环级泄漏断言）。"""
    baseline = asyncio.all_tasks()
    harness = SessionHarness()
    await harness.boot()
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("final_transcript")
    await harness.push({"type": "barge_in", "ts_ms": 0})
    await harness.wait_for_type("interrupted")
    await harness.chat.push("收到。")
    await harness.chat.finish()
    await harness.request_end()
    current = asyncio.current_task()
    await asyncio.sleep(0)
    leaked = [
        task
        for task in asyncio.all_tasks()
        if task is not current and task not in baseline and not task.done()
    ]
    assert leaked == [], f"会话遗留任务: {[task.get_coro() for task in leaked]}"
    assert harness.session is not None
    assert harness.session.active_task_count == 0


async def test_barge_in_ack_is_counted() -> None:
    """客户端播放清空确认计入指标（不改变会话相位）。"""
    harness = SessionHarness()
    await harness.boot()
    await harness.push({"type": "barge_in_ack", "ts_ms": 0, "interruption_id": "intr-9"})
    await harness.push({"type": "ping", "ts_ms": 0})
    await harness.wait_for_type("state", count=2)
    assert harness.session is not None
    assert harness.session.metrics.barge_in_acks == 1
    await harness.request_end()


# ---------------------------------------------------------------------------
# 背压 / 超时 / 断开
# ---------------------------------------------------------------------------


async def test_audio_backpressure_drops_oldest_chunks() -> None:
    """背压：队列满时丢最旧块并计数（收帧循环不被下游处理阻塞）。"""
    harness = SessionHarness(audio_queue_max_chunks=2, audio_batch_max_chunks=1)
    await harness.boot()
    release = asyncio.Event()
    harness.transport.send_gate = release
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    # 第一道屏障：切段状态迁移的下行被门闩挡住——证明音频工人已消费起说帧
    # 并停在段处理上，此时再灌帧才会稳定触发队列溢出。
    await harness.transport.wait_for_blocked_sends(1)
    await harness.push_frames([silence_frame() for _ in range(6)], start_seq=10)
    # 第二道屏障：心跳应答同样被门闩挡住——它排在全部音频块之后，阻塞即证明
    # 前述音频块已全部入队（此时才可断言丢弃计数）。
    await harness.push({"type": "ping", "ts_ms": 0})
    await harness.transport.wait_for_blocked_sends(2)
    assert harness.session is not None
    assert harness.session.metrics.audio_chunks_dropped >= 3
    release.set()
    await harness.wait_for_type("final_transcript")
    await harness.finish_chat(["好。"])
    await harness.request_end()
    assert harness.session.active_task_count == 0


async def test_idle_timeout_closes_session() -> None:
    """空闲超时：无上行消息达到阈值 → closed(idle_timeout) + 关闭传输。"""
    harness = SessionHarness(idle_timeout_ms=20_000, max_session_ms=100_000)
    await harness.boot(sleeper=instant_sleeper(harness.clock, advance_ms=10_000))
    await harness.await_close()
    assert harness.messages("closed")[0]["reason"] == "idle_timeout"
    assert harness.transport.closed == (1000, "idle_timeout")
    assert harness.session is not None
    assert harness.session.metrics.closed_reason is not None


async def test_max_duration_closes_session_even_with_heartbeats() -> None:
    """最大时长：心跳维持空闲不触发，但达到会话上限即关闭。"""
    harness = SessionHarness(idle_timeout_ms=30_000, max_session_ms=32_000)
    await harness.boot(sleeper=instant_sleeper(harness.clock, advance_ms=1_000))
    baseline = len(harness.messages("state"))

    async def _keepalive() -> None:
        expected = baseline
        while harness.task is not None and not harness.task.done():
            await harness.push({"type": "ping", "ts_ms": 0})
            expected += 1
            try:
                await harness.transport.wait_for(
                    lambda sent, need=expected: len(
                        [m for m in sent if m.get("type") == "state"]
                    )
                    >= need
                )
            except TimeoutError:
                return

    keepalive = asyncio.create_task(_keepalive())
    try:
        await harness.await_close()
    finally:
        keepalive.cancel()
        await asyncio.gather(keepalive, return_exceptions=True)
    assert harness.messages("closed")[0]["reason"] == "max_duration"
    assert harness.transport.closed == (1000, "max_duration")


async def test_transport_disconnect_finishes_cleanly() -> None:
    """对端断开：会话收尾（closed(transport_closed) + 关闭传输）且无泄漏。"""
    harness = SessionHarness()
    await harness.boot()
    await harness.transport.push_disconnect()
    await harness.await_close()
    assert harness.messages("closed")[0]["reason"] == "transport_closed"
    assert harness.transport.closed == (1000, "transport_closed")
    assert harness.session is not None
    assert harness.session.active_task_count == 0


# ---------------------------------------------------------------------------
# 失败路径（可恢复 / 不可恢复）
# ---------------------------------------------------------------------------


async def test_asr_failure_is_recoverable_and_session_continues() -> None:
    """ASR 失败：可恢复 error + 回到聆听；后续语段照常可用。"""
    harness = SessionHarness()
    await harness.boot()
    harness.voice.asr_error = BusinessException(
        code=ErrorCode.LLM_CALL_FAILED, message="ASR 服务不可用"
    )
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("error")
    error = harness.messages("error")[0]
    assert error["recoverable"] is True
    assert error["code"] == "LLM_CALL_FAILED"
    harness.voice.asr_error = None
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()], start_seq=10)
    await harness.wait_for_type("final_transcript")
    await harness.finish_chat(["嗯。"])
    await _wait_state(harness, "listening")
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.metrics.asr_failures == 1


async def test_generation_failure_is_recoverable() -> None:
    """生成失败：可恢复 error + 回聆听；指标计失败数。"""
    harness = SessionHarness()
    await harness.boot()
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("final_transcript")
    await harness.chat.fail(
        BusinessException(code=ErrorCode.LLM_CALL_FAILED, message="模型不可用")
    )
    await harness.wait_for_type("error")
    await _wait_state(harness, "listening")
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.metrics.generation_failures == 1


async def test_tts_failure_skips_sentence_and_completes_turn() -> None:
    """TTS 单句失败：可恢复 error、跳过该句、回合照常收尾。"""
    harness = SessionHarness()
    await harness.boot()
    harness.voice.tts_error = tts_failure()
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("final_transcript")
    await harness.finish_chat(["这一句合成失败。"])
    await harness.wait_for_type("error")
    await _wait_state(harness, "listening")
    assert harness.messages("audio_chunk") == []
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.metrics.tts_failures == 1


async def test_asr_budget_exhausted_mid_session_is_recoverable() -> None:
    """会话中途 ASR 预算超限：该段受控失败（可恢复 error），会话不中断。"""
    harness = SessionHarness()
    await harness.boot()
    harness.voice.asr_error = BusinessException(
        code=ErrorCode.RATE_LIMITED,
        message="ASR 语音识别 每日预算已用尽（persona）: used=1, limit=1",
        details={"scope": "persona", "used": 1, "limit": 1, "purpose": "asr"},
    )
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("error")
    error = harness.messages("error")[0]
    assert error["recoverable"] is True
    assert error["code"] == "RATE_LIMITED"
    harness.voice.asr_error = None
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()], start_seq=10)
    await harness.wait_for_type("final_transcript")
    await harness.finish_chat(["继续。"])
    await _wait_state(harness, "listening")
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.metrics.asr_failures == 1


async def test_tts_budget_exhausted_mid_session_skips_sentence_only() -> None:
    """会话中途 TTS 预算超限：仅该句受控失败，回合与会话继续。"""
    harness = SessionHarness()
    await harness.boot()
    harness.voice.tts_error = BusinessException(
        code=ErrorCode.RATE_LIMITED,
        message="TTS 语音合成 每日预算已用尽（global）: used=10, limit=10",
        details={"scope": "global", "used": 10, "limit": 10, "purpose": "tts"},
    )
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("final_transcript")
    await harness.finish_chat(["这一句预算已用尽。"])
    await harness.wait_for_type("error")
    error = harness.messages("error")[0]
    assert error["recoverable"] is True
    assert error["code"] == "RATE_LIMITED"
    assert harness.messages("audio_chunk") == []
    await _wait_state(harness, "listening")
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.metrics.tts_failures == 1


# ---------------------------------------------------------------------------
# 回复生成面适配（真实 ChatService 委托）
# ---------------------------------------------------------------------------


class _ScriptedGateway:
    """最小流式网关替身（只实现 stream_by_role——适配器委托面）。"""

    def __init__(self, deltas: list[str]) -> None:
        self._deltas = deltas
        self.requests: list[list[Any]] = []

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
        self, _role: Any, messages: Any, params: Any = None, **kwargs: Any
    ) -> Any:
        self.requests.append(list(messages))
        for delta in self._deltas:
            yield ChatStreamChunkModel(content=delta)

    async def chat_by_role(
        self, _role: Any, messages: Any, params: Any = None, **kwargs: Any
    ) -> ChatResponseModel:
        self.requests.append(list(messages))
        return ChatResponseModel(content="".join(self._deltas))


async def test_chat_session_adapter_delegates_to_chat_service() -> None:
    """适配器把 stream_turn 委托给真实 ChatService（组装 + 流式增量）。"""
    gateway = _ScriptedGateway(["你好，", "我是小助手。"])
    chat_service = ChatService(gateway=gateway)
    state: ChatSessionStateModel = await chat_service.create_session(persona=persona_record())
    adapter = ChatSessionStreamAdapter(chat_service, state)
    deltas: list[str] = []
    async for delta in adapter.stream_turn("在吗"):
        deltas.append(delta)
    assert "".join(deltas) == "你好，我是小助手。"
    assert gateway.requests, "网关应收到组装后的请求"
    assert state.turns[-1].role == "assistant"


async def test_outbound_payloads_match_protocol_adapter() -> None:
    """端到端下行消息全部可被协议联合解析（wire 契约对称）。"""
    harness = SessionHarness()
    await harness.boot()
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("final_transcript")
    await harness.finish_chat(["在的。"])
    await _wait_state(harness, "listening")
    for message in harness.transport.sent:
        parsed = REALTIME_OUTBOUND_ADAPTER.validate_python(message)
        assert parsed.type == message["type"]
    await harness.request_end()


async def test_settings_invariants_surface_via_session_construction() -> None:
    """非法配置在会话构造前即被拒绝（fail loud，不产生半生效会话）。"""
    with pytest.raises(ValidationError):
        RealtimeVoiceSession(
            transport=FakeRealtimeTransport(),
            realtime_settings=RealtimeVoiceSettings(
                enabled=True,
                vad_speech_rms_threshold=0.02,
                vad_silence_rms_threshold=0.05,
            ),
            voice_settings=voice_settings(),
            chat=ScriptedChatStream(),
            voice_service=FakeVoiceService(),
        )


# ---------------------------------------------------------------------------
# 音频块上限 / 转写任务化 / 关闭顺序与排空抢占
# ---------------------------------------------------------------------------


class _PermitSleeper:
    """按许可推进伪时钟的休眠面（由用例决定看门狗何时判定超时）。"""

    def __init__(self, clock: FakeClock, *, advance_ms: int) -> None:
        self._clock = clock
        self._advance_ms = advance_ms
        self.permit = asyncio.Event()

    async def __call__(self, _seconds: float) -> None:
        """等待许可后推进伪时钟并让出事件循环。"""
        await self.permit.wait()
        self.permit.clear()
        self._clock.advance(self._advance_ms)
        await asyncio.sleep(0)


async def _assert_no_leaked_tasks(baseline: set[asyncio.Task[Any]]) -> None:
    """断言除当前用例任务与既有任务外无未完成任务（事件循环级泄漏面）。"""
    current = asyncio.current_task()
    await asyncio.sleep(0)
    leaked = [
        task
        for task in asyncio.all_tasks()
        if task is not current and task not in baseline and not task.done()
    ]
    assert leaked == [], f"会话遗留任务: {[task.get_coro() for task in leaked]}"


async def test_oversized_audio_chunk_is_rejected_and_session_continues() -> None:
    """超限音频块：可恢复 error + 独立指标计数；会话继续可用。"""
    harness = SessionHarness()
    await harness.boot()
    oversized = base64.b64encode(
        b"\x00" * (REALTIME_AUDIO_CHUNK_MAX_BYTES + 1)
    ).decode("ascii")
    await harness.push({"type": "audio_chunk", "ts_ms": 0, "seq": 0, "data": oversized})
    await harness.wait_for_type("error")
    error = harness.messages("error")[0]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["recoverable"] is True
    assert harness.session is not None
    assert harness.session.metrics.audio_chunks_rejected == 1
    assert harness.session.metrics.audio_chunks_received == 0
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()], start_seq=1)
    await harness.wait_for_type("final_transcript")
    mark = _mark(harness)
    await harness.finish_chat(["继续。"])
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert harness.session.metrics.audio_chunks_rejected == 1


async def test_vad_barge_in_survives_pending_transcription() -> None:
    """转写任务挂起期间新语音仍触发 VAD barge-in（音频工人不被 ASR 阻塞）。"""
    harness = SessionHarness()
    await harness.boot()
    gate = asyncio.Event()
    harness.voice.asr_gate = gate
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await asyncio.wait_for(harness.voice.asr_started.wait(), timeout=_WAIT_TIMEOUT)
    mark = _mark(harness)
    await harness.push_frames([loud_frame(), loud_frame()], start_seq=10)
    await _wait_type_after(harness, "interrupted", mark)
    interrupted = harness.messages("interrupted")[-1]
    assert interrupted["reason"] == "vad"
    assert harness.session is not None
    assert harness.session.metrics.interruptions == 1
    gate.set()
    await harness.wait_for_type("final_transcript")
    await harness.chat.push("好。")
    await harness.chat.finish()
    await harness.chat.push("嗯。")
    await harness.chat.finish()
    await harness.request_end()
    assert harness.session.active_task_count == 0


async def test_close_cancels_pending_transcription_without_leak() -> None:
    """关闭取消挂起转写任务：门闩未释放、任务集合与事件循环均无残留。"""
    baseline = asyncio.all_tasks()
    harness = SessionHarness()
    await harness.boot()
    gate = asyncio.Event()
    harness.voice.asr_gate = gate
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await asyncio.wait_for(harness.voice.asr_started.wait(), timeout=_WAIT_TIMEOUT)
    await harness.transport.push_disconnect()
    await harness.await_close()
    assert gate.is_set() is False
    assert harness.session is not None
    assert harness.session.metrics.closed_reason is RealtimeCloseReason.TRANSPORT_CLOSED
    assert harness.session.active_task_count == 0
    await _assert_no_leaked_tasks(baseline)


async def test_client_end_emits_state_closed_before_closed() -> None:
    """客户端 end：wire 序以 state(closed) → closed 收尾。"""
    harness = SessionHarness()
    await harness.boot()
    await harness.request_end()
    sent = harness.transport.sent
    assert [message["type"] for message in sent[-2:]] == ["state", "closed"]
    assert sent[-2]["state"] == "closed"
    assert sent[-1]["reason"] == "client_end"


async def test_idle_timeout_emits_state_closed_before_closed() -> None:
    """空闲超时：wire 序以 state(closed) → closed 收尾。"""
    harness = SessionHarness(idle_timeout_ms=20_000, max_session_ms=100_000)
    await harness.boot(sleeper=instant_sleeper(harness.clock, advance_ms=10_000))
    await harness.await_close()
    sent = harness.transport.sent
    assert [message["type"] for message in sent[-2:]] == ["state", "closed"]
    assert sent[-2]["state"] == "closed"
    assert sent[-1]["reason"] == "idle_timeout"


async def test_end_drain_is_preempted_by_close_event() -> None:
    """end 排空与关闭事件竞争：生成挂起时 max_duration 先到 → 取消在途并收尾。"""
    baseline = asyncio.all_tasks()
    harness = SessionHarness(
        idle_timeout_ms=100_000, max_session_ms=101_000, barge_in_enabled=False
    )
    sleeper = _PermitSleeper(harness.clock, advance_ms=20_000)
    await harness.boot(sleeper=sleeper)
    await harness.push_frames([loud_frame(), loud_frame(), silence_frame()])
    await harness.wait_for_type("final_transcript")
    harness.clock.advance(90_000)
    await harness.push_frames([loud_frame(), loud_frame()], start_seq=10)
    mark = _mark(harness)
    await harness.push({"type": "ping", "ts_ms": 0})
    await _wait_type_after(harness, "state", mark)
    await harness.push({"type": "end", "ts_ms": 0})
    await harness.wait_for_type("final_transcript", count=2)
    sleeper.permit.set()
    assert harness.task is not None
    await asyncio.wait_for(harness.task, timeout=_WAIT_TIMEOUT)
    assert harness.messages("closed")[0]["reason"] == "max_duration"
    assert harness.transport.closed == (1000, "max_duration")
    assert harness.session is not None
    assert harness.session.metrics.closed_reason is RealtimeCloseReason.MAX_DURATION
    assert harness.session.active_task_count == 0
    await _assert_no_leaked_tasks(baseline)


# ---------------------------------------------------------------------------
# 逐句 TTS 队列背压
# ---------------------------------------------------------------------------


async def test_tts_queue_backpressure_drops_oldest_and_counts() -> None:
    """TTS 队列满：丢最旧句并计数；关闭时队列清空且零任务残留。"""
    from loguru import logger

    harness = SessionHarness(tts_queue_max=2)
    await harness.boot()
    session = harness.session
    assert session is not None
    session._current_turn_id = "turn-1"
    gate = asyncio.Event()
    harness.voice.tts_gate = gate
    session._enqueue_sentence("turn-1", "一")
    session._enqueue_sentence("turn-1", "二")
    session._enqueue_sentence("turn-1", "三")
    session._enqueue_sentence("turn-1", "四")
    assert session.metrics.tts_chunks_dropped == 2
    jobs = []
    while not session._tts_queue.empty():
        jobs.append(session._tts_queue.get_nowait())
    assert [job.text for job in jobs] == ["三", "四"]
    for job in jobs:
        session._tts_queue.put_nowait(job)
    captured: list[str] = []
    handler_id = logger.add(lambda message: captured.append(str(message)), level="INFO")
    try:
        await asyncio.wait_for(harness.voice.tts_started.wait(), timeout=_WAIT_TIMEOUT)
        gate.set()
        await harness.request_end()
    finally:
        logger.remove(handler_id)
    assert session.metrics.tts_chunks_dropped == 2
    assert session._tts_queue.qsize() == 0
    assert session.active_task_count == 0
    assert any("tts_dropped=2" in message for message in captured)


async def test_tts_queue_max_rejects_zero() -> None:
    """配置边界：tts_queue_max 必须 ≥ 1（加载期拒绝）。"""
    with pytest.raises(ValidationError):
        realtime_settings(tts_queue_max=0)


# ---------------------------------------------------------------------------
# 生成入口重排（纪元 + 语段序号）
# ---------------------------------------------------------------------------


async def _speak_segment(harness: SessionHarness, start_seq: int) -> None:
    """投递一个完整语段的帧序列（两帧高声 + 一帧静音——切段并送转写）。"""
    await harness.push_frames(
        [loud_frame(), loud_frame(), silence_frame()], start_seq
    )


@contextlib.contextmanager
def _capture_turn_warnings() -> Iterator[list[object]]:
    """收集生成入口放行函数发出的 WARNING 日志记录（按级别与来源函数过滤，不看文案）。"""
    records: list[object] = []
    handler_id = logger.add(
        lambda message: records.append(message.record)
        if message.record["level"].name == "WARNING"
        and message.record["function"] == "_try_start_next_turn"
        else None,
        level="WARNING",
    )
    try:
        yield records
    finally:
        logger.remove(handler_id)


async def test_later_segment_waits_for_earlier_segment_still_transcribing() -> None:
    """前序语段在途时后语段按序等待：门开前不开轮，开门后按语段序生成。"""
    harness = SessionHarness()
    gate = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate}
    harness.voice.asr_texts = {"seg-1.wav": "第一句", "seg-2.wav": "第二句"}
    await harness.boot()
    session = harness.session
    assert session is not None
    await _speak_segment(harness, 0)
    await wait_until(
        lambda: harness.voice.asr_started.is_set(), description="前序转写挂起"
    )
    await _speak_segment(harness, 10)
    await harness.wait_for_type("final_transcript")
    await wait_until(
        lambda: len(session._pending_utterances) == 1, description="后语段入队"
    )
    assert harness.chat.calls == []
    gate.set()
    await harness.wait_for_type("final_transcript", count=2)
    await wait_until(lambda: harness.chat.calls == ["第一句"], description="队首开轮")
    await harness.finish_chat(["好。"])
    await wait_until(
        lambda: harness.chat.calls == ["第一句", "第二句"], description="次轮接续"
    )
    mark = _mark(harness)
    await harness.finish_chat(["好。"])
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert session.active_task_count == 0


async def test_reorder_wait_releases_held_segment_when_bound_passes() -> None:
    """有界等待超时：按可用顺序放行队首，前序完成后按语段序补轮；到限放行恰落一条超时告警。"""
    harness = SessionHarness()
    sleeper = SteppedSleeper(harness.clock)
    gate = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate}
    harness.voice.asr_texts = {"seg-1.wav": "第一句", "seg-2.wav": "第二句"}
    with _capture_turn_warnings() as warnings:
        await harness.boot(sleeper=sleeper)
        await _speak_segment(harness, 0)
        await wait_until(
            lambda: harness.voice.asr_started.is_set(), description="前序转写挂起"
        )
        await _speak_segment(harness, 10)
        await harness.wait_for_type("final_transcript")
        await wait_until(lambda: sleeper.pending >= 2, description="重排等待挂起")
        assert harness.chat.calls == []
        sleeper.fire(advance_ms=2500)
        await wait_until(
            lambda: harness.chat.calls == ["第二句"], description="超时放行"
        )
    assert sleeper.requested.count(2.0) >= 1
    assert len(warnings) == 1
    gate.set()
    await harness.wait_for_type("final_transcript", count=2)
    await harness.finish_chat(["好。"])
    await wait_until(
        lambda: harness.chat.calls == ["第二句", "第一句"], description="前序补轮"
    )
    mark = _mark(harness)
    await harness.finish_chat(["好。"])
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.active_task_count == 0


async def test_reorder_wait_releases_exactly_at_the_bound() -> None:
    """有界等待恰好到限：到限前差 1 毫秒时等待任务按剩余的一毫秒重新挂起继续等待且不开轮，恰好到达上限才放行；等待任务请求过整段上限。"""
    harness = SessionHarness()
    sleeper = SteppedSleeper(harness.clock)
    gate = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate}
    harness.voice.asr_texts = {"seg-1.wav": "第一句", "seg-2.wav": "第二句"}
    await harness.boot(sleeper=sleeper)
    await _speak_segment(harness, 0)
    await wait_until(
        lambda: harness.voice.asr_started.is_set(), description="前序转写挂起"
    )
    await _speak_segment(harness, 10)
    await harness.wait_for_type("final_transcript")
    await wait_until(lambda: sleeper.pending >= 2, description="重排等待挂起")
    sleeper.fire(advance_ms=1999)
    await wait_until(lambda: sleeper.pending >= 2, description="到限前继续等待")
    assert sleeper.requested.count(0.001) == 1
    assert harness.chat.calls == []
    sleeper.fire(advance_ms=1)
    await wait_until(lambda: harness.chat.calls == ["第二句"], description="到限放行")
    assert sleeper.requested.count(2.0) >= 1
    gate.set()
    await harness.wait_for_type("final_transcript", count=2)
    await harness.finish_chat(["好。"])
    await wait_until(
        lambda: harness.chat.calls == ["第二句", "第一句"], description="前序补轮"
    )
    mark = _mark(harness)
    await harness.finish_chat(["好。"])
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.active_task_count == 0


async def test_earlier_segment_transcription_failure_releases_held_segment_at_once() -> None:
    """前序转写失败（无最终稿）：可恢复 error 一次 + 被压队首立即放行。"""
    harness = SessionHarness()
    gate = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate}
    harness.voice.asr_errors = {"seg-1.wav": asr_failure()}
    harness.voice.asr_texts = {"seg-2.wav": "第二句"}
    await harness.boot()
    session = harness.session
    assert session is not None
    await _speak_segment(harness, 0)
    await wait_until(
        lambda: harness.voice.asr_started.is_set(), description="前序转写挂起"
    )
    await _speak_segment(harness, 10)
    await harness.wait_for_type("final_transcript")
    await wait_until(
        lambda: len(session._pending_utterances) == 1, description="后语段入队"
    )
    assert harness.chat.calls == []
    gate.set()
    await harness.wait_for_type("error")
    await wait_until(lambda: harness.chat.calls == ["第二句"], description="失败即放行")
    assert len(harness.messages("final_transcript")) == 1
    assert len(harness.messages("error")) == 1
    assert all(message["recoverable"] for message in harness.messages("error"))
    mark = _mark(harness)
    await harness.finish_chat(["好。"])
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert session.active_task_count == 0


async def test_zero_bound_keeps_completion_order() -> None:
    """上限为 0：不等待，按转写完成序直接开轮；未等待的放行不落超时告警。"""
    harness = SessionHarness(segment_reorder_timeout_ms=0)
    gate = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate}
    harness.voice.asr_texts = {"seg-1.wav": "第一句", "seg-2.wav": "第二句"}
    with _capture_turn_warnings() as warnings:
        await harness.boot()
        await _speak_segment(harness, 0)
        await wait_until(
            lambda: harness.voice.asr_started.is_set(), description="前序转写挂起"
        )
        await _speak_segment(harness, 10)
        await harness.wait_for_type("final_transcript")
        await wait_until(
            lambda: harness.chat.calls == ["第二句"], description="零上限直接放行"
        )
    assert warnings == []
    gate.set()
    await harness.wait_for_type("final_transcript", count=2)
    await harness.finish_chat(["好。"])
    await wait_until(
        lambda: harness.chat.calls == ["第二句", "第一句"], description="前序补轮"
    )
    mark = _mark(harness)
    await harness.finish_chat(["好。"])
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.active_task_count == 0


async def test_utterance_that_interrupts_a_turn_is_answered_before_older_pending() -> None:
    """打断在途轮次的话语先于打断前已排队话语：纪元排序 + 即时开轮。"""
    harness = SessionHarness()
    gate_1 = asyncio.Event()
    gate_2 = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate_1, "seg-2.wav": gate_2}
    harness.voice.asr_texts = {
        "seg-1.wav": "第一句",
        "seg-2.wav": "第二句",
        "seg-3.wav": "第三句",
    }
    await harness.boot()
    session = harness.session
    assert session is not None
    await _speak_segment(harness, 0)
    await _speak_segment(harness, 10)
    await wait_until(
        lambda: harness.voice.asr_calls == ["seg-1.wav", "seg-2.wav"],
        description="两段转写挂起",
    )
    gate_1.set()
    await harness.wait_for_type("final_transcript")
    await wait_until(lambda: harness.chat.calls == ["第一句"], description="队首开轮")
    gate_2.set()
    await harness.wait_for_type("final_transcript", count=2)
    await wait_until(
        lambda: len(session._pending_utterances) == 1, description="次段排队"
    )
    await _speak_segment(harness, 20)
    await harness.wait_for_type("interrupted")
    await wait_until(
        lambda: harness.chat.calls == ["第一句", "第三句"],
        description="打断话语即时开轮",
    )
    await harness.finish_chat(["好。"])
    await wait_until(
        lambda: harness.chat.calls == ["第一句", "第三句", "第二句"],
        description="旧排队话语按序接续",
    )
    mark = _mark(harness)
    await harness.finish_chat(["好。"])
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert session.active_task_count == 0


async def test_newer_era_utterance_is_not_held_by_older_era_transcription() -> None:
    """更早纪元的在途转写不拖住新纪元话语：旧纪元队首不再阻塞新纪元。"""
    harness = SessionHarness()
    sleeper = SteppedSleeper(harness.clock)
    gate = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate}
    harness.voice.asr_texts = {
        "seg-1.wav": "第一句",
        "seg-2.wav": "第二句",
        "seg-3.wav": "第三句",
    }
    await harness.boot(sleeper=sleeper)
    await _speak_segment(harness, 0)
    await wait_until(
        lambda: harness.voice.asr_started.is_set(), description="前序转写挂起"
    )
    await _speak_segment(harness, 10)
    await harness.wait_for_type("final_transcript")
    await wait_until(lambda: sleeper.pending >= 2, description="重排等待挂起")
    sleeper.fire(advance_ms=2500)
    await wait_until(lambda: harness.chat.calls == ["第二句"], description="超时放行")
    await _speak_segment(harness, 20)
    await wait_until(
        lambda: harness.chat.calls == ["第二句", "第三句"],
        description="新纪元话语不再等待旧纪元转写",
    )
    await harness.finish_chat(["好。"])
    gate.set()
    await harness.wait_for_type("final_transcript", count=3)
    await wait_until(
        lambda: harness.chat.calls == ["第二句", "第三句", "第一句"],
        description="旧纪元话语最后补轮",
    )
    mark = _mark(harness)
    await harness.finish_chat(["好。"])
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert harness.session is not None
    assert harness.session.active_task_count == 0


async def test_close_during_reorder_wait_leaks_no_tasks() -> None:
    """重排等待中断开连接：等待任务取消、任务集合清零、不产生回复。"""
    harness = SessionHarness()
    gate = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate}
    harness.voice.asr_texts = {"seg-2.wav": "第二句"}
    await harness.boot()
    session = harness.session
    assert session is not None
    await _speak_segment(harness, 0)
    await wait_until(
        lambda: harness.voice.asr_started.is_set(), description="前序转写挂起"
    )
    await _speak_segment(harness, 10)
    await harness.wait_for_type("final_transcript")
    await wait_until(
        lambda: len(session._pending_utterances) == 1
        and session._reorder_wait_task is not None,
        description="重排等待就位",
    )
    await harness.transport.push_disconnect()
    await harness.await_close()
    assert harness.messages("closed")[0]["reason"] == "transport_closed"
    assert harness.chat.calls == []
    assert session.active_task_count == 0


async def test_close_preemption_during_reorder_wait_leaks_no_tasks() -> None:
    """end 排空被空闲超时抢占：丢弃待生成通道、取消等待任务、零残留。"""
    harness = SessionHarness(
        idle_timeout_ms=1000, max_session_ms=2000, segment_reorder_timeout_ms=10_000
    )
    sleeper = SteppedSleeper(harness.clock)
    gate = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate}
    harness.voice.asr_texts = {"seg-2.wav": "第二句"}
    await harness.boot(sleeper=sleeper)
    session = harness.session
    assert session is not None
    await _speak_segment(harness, 0)
    await wait_until(
        lambda: harness.voice.asr_started.is_set(), description="前序转写挂起"
    )
    await _speak_segment(harness, 10)
    await harness.wait_for_type("final_transcript")
    await wait_until(
        lambda: len(session._pending_utterances) == 1
        and session._reorder_wait_task is not None,
        description="重排等待就位",
    )
    await harness.push({"type": "end", "ts_ms": 0})
    await wait_until(
        lambda: sleeper.pending >= 2, description="看门狗与重排等待挂起"
    )
    sleeper.fire(advance_ms=2500)
    await harness.await_close()
    assert harness.messages("closed")[0]["reason"] == "idle_timeout"
    assert harness.chat.calls == []
    assert session.active_task_count == 0
    assert session._pending_utterances == []


async def test_end_drain_generates_in_segment_order() -> None:
    """end 排空：被压队首在前序转写完成后按序生成，关闭原因 client_end。"""
    harness = SessionHarness()
    gate = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate}
    harness.voice.asr_texts = {"seg-1.wav": "第一句", "seg-2.wav": "第二句"}
    await harness.boot()
    await _speak_segment(harness, 0)
    await wait_until(
        lambda: harness.voice.asr_started.is_set(), description="前序转写挂起"
    )
    await _speak_segment(harness, 10)
    await harness.wait_for_type("final_transcript")
    await harness.push({"type": "end", "ts_ms": 0})
    gate.set()
    await harness.wait_for_type("final_transcript", count=2)
    await harness.finish_chat(["好。"])
    await wait_until(
        lambda: harness.chat.calls == ["第一句", "第二句"], description="排空按序生成"
    )
    await harness.finish_chat(["好。"])
    assert harness.task is not None
    await asyncio.wait_for(harness.task, timeout=_WAIT_TIMEOUT)
    assert harness.messages("closed")[0]["reason"] == "client_end"
    assert harness.chat.calls == ["第一句", "第二句"]
    assert harness.session is not None
    assert harness.session.active_task_count == 0


async def test_manual_barge_in_generates_queued_utterance() -> None:
    """手动打断即时放行排队话语：按键即开轮，end 之前排队话语已生成。"""
    harness = SessionHarness()
    gate_1 = asyncio.Event()
    gate_2 = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate_1, "seg-2.wav": gate_2}
    harness.voice.asr_texts = {"seg-1.wav": "第一句", "seg-2.wav": "第二句"}
    await harness.boot()
    session = harness.session
    assert session is not None
    await _speak_segment(harness, 0)
    await _speak_segment(harness, 10)
    await wait_until(
        lambda: harness.voice.asr_calls == ["seg-1.wav", "seg-2.wav"],
        description="两段转写挂起",
    )
    gate_1.set()
    await harness.wait_for_type("final_transcript")
    await wait_until(lambda: harness.chat.calls == ["第一句"], description="队首开轮")
    gate_2.set()
    await harness.wait_for_type("final_transcript", count=2)
    await wait_until(
        lambda: len(session._pending_utterances) == 1, description="次段排队"
    )
    await harness.push({"type": "barge_in", "ts_ms": 0, "reason": "manual"})
    mark = _mark(harness)
    await _wait_type_after(harness, "interrupted", mark)
    await wait_until(
        lambda: harness.chat.calls == ["第一句", "第二句"],
        description="手动打断即时放行排队话语",
    )
    assert harness.chat.calls == ["第一句", "第二句"]
    await harness.finish_chat(["好。"])
    mark = _mark(harness)
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert harness.messages("closed")[0]["reason"] == "client_end"
    assert session.active_task_count == 0


async def test_vad_barge_in_discarded_speech_generates_queued_utterance() -> None:
    """VAD 打断的语音被丢弃：段丢弃即放行排队话语，end 之前已生成。"""
    harness = SessionHarness(vad_min_speech_ms=500)
    gate_1 = asyncio.Event()
    gate_2 = asyncio.Event()
    harness.voice.asr_gates = {"seg-1.wav": gate_1, "seg-2.wav": gate_2}
    harness.voice.asr_texts = {"seg-1.wav": "第一句", "seg-2.wav": "第二句"}
    await harness.boot()
    session = harness.session
    assert session is not None
    await harness.push_frames(
        [loud_frame() for _ in range(6)] + [silence_frame()], start_seq=0
    )
    await harness.push_frames(
        [loud_frame() for _ in range(6)] + [silence_frame()], start_seq=10
    )
    await wait_until(
        lambda: harness.voice.asr_calls == ["seg-1.wav", "seg-2.wav"],
        description="两段转写挂起",
    )
    gate_1.set()
    await harness.wait_for_type("final_transcript")
    await wait_until(lambda: harness.chat.calls == ["第一句"], description="队首开轮")
    gate_2.set()
    await harness.wait_for_type("final_transcript", count=2)
    await wait_until(
        lambda: len(session._pending_utterances) == 1, description="次段排队"
    )
    await harness.push_frames(
        [loud_frame(), loud_frame(), silence_frame()], start_seq=20
    )
    mark = _mark(harness)
    await _wait_type_after(harness, "interrupted", mark)
    await wait_until(
        lambda: session.metrics.segments_discarded == 1, description="短语音丢弃计数"
    )
    await wait_until(
        lambda: harness.chat.calls == ["第一句", "第二句"],
        description="丢弃即放行排队话语",
    )
    assert harness.messages("interrupted")
    assert session.metrics.segments_discarded == 1
    assert harness.chat.calls == ["第一句", "第二句"]
    await harness.finish_chat(["好。"])
    mark = _mark(harness)
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert harness.messages("closed")[0]["reason"] == "client_end"
    assert session.active_task_count == 0


async def test_manual_barge_in_during_interrupting_speech_transcription_keeps_its_order() -> None:
    """打断话语转写在途时手动打断不放行旧排队话语：更新纪元守卫保序。"""
    harness = SessionHarness()
    gate_1 = asyncio.Event()
    gate_2 = asyncio.Event()
    gate_3 = asyncio.Event()
    harness.voice.asr_gates = {
        "seg-1.wav": gate_1,
        "seg-2.wav": gate_2,
        "seg-3.wav": gate_3,
    }
    harness.voice.asr_texts = {
        "seg-1.wav": "第一句",
        "seg-2.wav": "第二句",
        "seg-3.wav": "第三句",
    }
    await harness.boot()
    session = harness.session
    assert session is not None
    await _speak_segment(harness, 0)
    await _speak_segment(harness, 10)
    await wait_until(
        lambda: harness.voice.asr_calls == ["seg-1.wav", "seg-2.wav"],
        description="两段转写挂起",
    )
    gate_1.set()
    await harness.wait_for_type("final_transcript")
    await wait_until(lambda: harness.chat.calls == ["第一句"], description="队首开轮")
    gate_2.set()
    await harness.wait_for_type("final_transcript", count=2)
    await wait_until(
        lambda: len(session._pending_utterances) == 1, description="次段排队"
    )
    await _speak_segment(harness, 20)
    mark_barge = _mark(harness)
    await _wait_type_after(harness, "interrupted", mark_barge)
    await wait_until(
        lambda: harness.voice.asr_calls == ["seg-1.wav", "seg-2.wav", "seg-3.wav"],
        description="第三句转写挂起",
    )
    await harness.push({"type": "barge_in", "ts_ms": 0, "reason": "manual"})
    mark_manual = _mark(harness)
    await _wait_type_after(harness, "interrupted", mark_manual)
    gate_3.set()
    await harness.wait_for_type("final_transcript", count=3)
    await wait_until(
        lambda: harness.chat.calls == ["第一句", "第三句"],
        description="打断话语先答",
    )
    await harness.finish_chat(["好。"])
    await wait_until(
        lambda: harness.chat.calls == ["第一句", "第三句", "第二句"],
        description="旧排队话语按序接续",
    )
    mark = _mark(harness)
    await harness.finish_chat(["好。"])
    await _wait_state_after(harness, "listening", mark)
    await harness.request_end()
    assert harness.messages("closed")[0]["reason"] == "client_end"
    assert session.active_task_count == 0
