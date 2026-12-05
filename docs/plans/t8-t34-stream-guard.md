## Summary (12 lines)

1. Scope: ledger T8 (the streaming reply never runs the persona-output compliance guard) and T34 (the swipe regeneration surface skips it as well). The user's decision of 2026-12-05: T8 = both remedies — a bounded first-segment buffer **and** a closing role reminder; T34 is fixed inside the same slice. Branch `fix/chat-stream-guard-t8` on main `bdf1952`; slice name `t8-stream-guard`.
2. T8, first-segment gate (甲): `ChatService.stream_reply` holds the visible text until the first sentence is complete (a sentence end, or the length cap) and runs `detect_assistant_violation` on it **before anything reaches the consumer**. On a violation, with `COMPLIANCE_MAX_RETRIES=1`, the first stream is closed and one retry stream is started with the same ingredients `reply` uses — the role-reminder system block appended to the composition and the bumped sampling parameters — and the retried stream is accepted unconditionally, as in `reply`.
3. T8, closing reminder (乙): once the gate has released, the rest streams as today; when the stream ends, the whole text is checked, and on a violation the next generation of this session carries the role-reminder block once (a pending flag on the session state, consumed by the next `reply` or `stream_reply`). Nothing already delivered is ever retracted, and no text is rewritten.
4. T34: `SwipeService.regenerate_variants` runs the same guard on every candidate: a violating candidate is regenerated once with the reminder block and the bumped parameters.
5. One rule, one implementation: the retry flow shared by `reply`, the stream gate and the swipe surface moves into one unit, `chat/compliance_retry.py`; the two returning callers (`reply`, swipe) call it. The stream gate keeps its own helper because it yields instead of returning.
6. One sentence-boundary rule for both domains: `chat/sentence_boundary.py` owns the terminators, the closers and the boundary lookup; the voice splitter imports it instead of carrying its own copy. The direction of dependency stays voice → chat.
7. Two new source files → two red-probe registrations (`red_manifest.toml`); every other change lands in existing files.
8. Consumer-visible change: the first delta of a streamed reply now arrives when its first sentence is complete (or after the cap of 120 characters), not token by token; a short reply without a sentence end arrives as one piece when the stream ends; on a violating opening the consumer sees only the retried reply. Four existing cases that asserted per-chunk delivery are updated to this contract (§3.2); the realtime voice session is unaffected in behaviour — it already buffers sentences for TTS.
9. The case that pins today's behaviour (`test_stream_reply_does_not_retry`) is rewritten to the new contract; the realtime cases, `reply`'s retry cases and the voice splitter cases must pass unchanged.
10. Baseline on `bdf1952` for the seven affected existing test files: 118 passed.
11. Commits as landed: task book first; then the implementer's changes with the refreshed assertion baseline; every review is followed by another review until one passes a tree that is then not changed; LEDGER last.
12. Every sha8 changes with this slice, because `docs/` and `backend/src` are hashed.

---

## §0 Background and measured data

### §0.1 Why these are root fixes

- **T8.** Broken invariant: *a persona-breaking reply is corrected before the user sees it.* `reply` honours it; `stream_reply` does not, because its chunks are handed over as they arrive. The two remedies the user chose remove the two causes: the opening cannot be judged before it exists, so the opening is held until it is a sentence; and the rest of the text is judged when it exists, so that at least the following turn is corrected.
- **T34.** Broken invariant: *every generation surface runs the guard.* The swipe surface builds its candidates through the same gateway call as `reply` and never checks them. The fix makes both surfaces share one implementation, so a third surface cannot forget it by accident.

### §0.2 Measured facts (main agent; tree `bdf1952`)

`backend/src/packages/harness/chat/service.py`:

- `reply()` (1278-1424): composition → `state.world_book_state = result.world_book_state` (1381) → tool loop called with `result.messages` (1387-1394) or `chat_by_role(ModelRole.CHAT, result.messages, persona_id=…, purpose=CHAT_PURPOSE, intimacy_level=…)` (1397-1403) → `_apply_compliance_retry(result.messages, raw_content, state, tool_tail=…, intimacy_level=…)` (1405-1410) → `parse_assistant_output` → turn.
- `_apply_compliance_retry` (1543-1615): disabled → raw; `detect_assistant_violation(raw_content, threshold)`; not violated → raw; a WARNING with persona, score and kinds; `max_retries < 1` → raw; otherwise `[*messages, *tool_tail, SYSTEM render_compliance_nudge(state.card.name)]` through `chat_by_role` (1605-1614) with `build_retry_params(None, temperature_bump=…)`; the retried content is returned unconditionally.
- `stream_reply` (1426-1513): composition (1469-1482) → `StreamTagStripper` (1484) → `async for chunk in self._gateway.stream_by_role(ModelRole.CHAT, result.messages, persona_id=…, purpose=CHAT_PURPOSE, intimacy_level=…)` (1486-1492) → `emitted = stripper.feed(chunk.content)` → `yield emitted` → `tail = stripper.flush()` (1500) → `content = "".join(parts).strip()` → empty raises `LLM_CALL_FAILED` (1505-1510) → assistant turn appended and persisted (1511-1513). No guard anywhere.
- `self._compliance_settings` (1094-1097): a `ComplianceGuardSettings` (`chat/compliance_models.py:123-150`: `enabled=True`, `threshold=2.0`, `temperature_bump=0.2`, `max_retries=1`; env prefix `COMPLIANCE_`).
- Imports already present: `Final` (289), `compliance_guard` (300), `compliance_models` (304), `output_protocol` (311), `prompts` (316).
- `render_compliance_nudge(persona_name)` (`chat/prompts.py:418-433`) renders `COMPLIANCE_NUDGE_TEMPLATE`; raises on a blank name.

`backend/src/packages/harness/llm/gateway.py:313-319`: `stream_by_role(role, messages, params=None, *, persona_id=None, purpose=None, request_id=None, intimacy_level=None)` — the stream call already accepts sampling parameters; the service passes none today.

`backend/src/packages/harness/chat/swipe.py`: each candidate is `await self._gateway.chat_by_role(ModelRole.CHAT, composition.messages, persona_id=str(persona.id), purpose=CHAT_PURPOSE, intimacy_level=intimacy_level)` (228-234) followed by `parse_assistant_output(response.content)` (235); no guard. `SwipeService.__init__` (85-123) has no compliance settings. The module already imports `CHAT_PURPOSE`, `GenerationIntent` and `compose_for_generation` from `chat.service` (49-55).

The sentence rule and its callers:

- `backend/src/packages/harness/voice/realtime_sentence.py`: `SENTENCE_TERMINATORS` (29: `。！？!?；;…` and newline), `_CLOSERS` (32), `_PAUSE_MARKS` (35), `split_assistant_sentences` (81-117), `SentenceAccumulator` (120-204; `_find_boundary` 186-204 is the same boundary lookup as the splitter's inner loop). `__all__` (22-26) names `SENTENCE_TERMINATORS`.
- Callers: `voice/realtime_session.py:126` (`SentenceAccumulator`), `scripts/bench_core.py` (`split_assistant_sentences`), `tests/unit/test_realtime_sentence.py:11-13` (`split_assistant_sentences`). Nothing outside the module uses `SENTENCE_TERMINATORS`.
- Dependency direction today: `voice/realtime_session.py:80-81` imports `chat.service`; `chat/` imports nothing from `voice/` except `chat/cli.py`. A chat → voice import of the splitter would invert that.
- `backend/red_manifest.toml`: `grandfathered` (lines 9-204) is frozen (`grandfathered_baseline = 190`, line 205) and may not grow; every other non-test source file under `backend/src` must be covered by a `[[probes]]` entry (from line 207: `name`, `symbol = "<module>:<attr>"`, `tests = [...]`). `packages/harness/voice/realtime_sentence.py` is in `grandfathered` (line 189).

Tests that pin today's behaviour:

- `tests/unit/test_chat_compliance.py:343-354` `test_stream_reply_does_not_retry`: the scripted gateway streams `作为一个AI…` in three chunks; the case asserts the joined output, one stream call and no non-stream call. Its `ScriptedGateway` (60-107) records `stream_calls` / `chat_calls` with `params` and `**kwargs`, and streams the same three chunks on every call.
- Four cases assert **per-chunk** delivery and change with the gate: `tests/unit/test_chat_service.py:464-474` `test_stream_reply_aggregates_and_appends_turn` (`tokens == ["早", "安", "呀"]`, a reply without a sentence end), `tests/unit/test_chat_service.py` `test_stream_reply_early_termination_keeps_history_clean` (its first token is asserted to be `早`), `tests/unit/test_chat_persistence.py:245-246` (`chunks == ["早", "安"]`) and `tests/unit/test_chat_cli.py:166-167` (`"早" in recorder.chunks and "安" in recorder.chunks`). The other stream cases join the chunks (`test_chat_emotion.py:258-292`, `test_chat_intimate_channel.py:282-286`, `test_chat_relationship.py:534-540`, `test_intent_shortcut_wiring.py:314-320`, `test_memory_episode_sink.py:297`, `test_prompt_injection_red_team.py:361-366`, `test_realtime_session.py:847`).
- `tests/unit/test_chat_compliance.py:278` `test_reply_retry_uses_configured_bump` pins `reply`'s retry (the reminder block, the bumped temperature).
- `tests/unit/test_chat_swipe.py` and `test_chat_swipe_api.py` (22 cases together) exercise the regeneration path with fake gateways.
- `tests/unit/test_realtime_sentence.py:71` `test_accumulator_emits_sentences_across_deltas` and its neighbours pin the splitter and the accumulator; `tests/unit/test_realtime_session_streaming.py` consumes `stream_turn` through a `ScriptedChatStream`.
- The realtime session consumes the stream in `_run_turn` (`voice/realtime_session.py:1399`) through `stream_turn` (224-236), feeding every chunk into its own `SentenceAccumulator` — it already waits for whole sentences before TTS.

Documentation: `docs/backend/chat.md` — 281-286 (guard summary: "`stream_reply` 不重试"), 363 (`### 强化重试（仅非流式 reply）`), 396-401 (`### 流式边界（锁定）`), 465-471 (`### stream_reply 边界`), 622 (`## 消息变体（swipes）`); `docs/backend/realtime-voice.md:51-54, 371` (the stream path has no retry); `docs/backend/README.md:19`.

Baseline: `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_chat_compliance.py src/tests/unit/test_chat_service.py src/tests/unit/test_chat_emotion.py src/tests/unit/test_chat_persistence.py src/tests/unit/test_chat_swipe.py src/tests/unit/test_realtime_sentence.py src/tests/unit/test_realtime_session_streaming.py -q --asyncio-mode=auto` → 118 passed.

### §0.3 Out of this slice

The heartbeat and stop paths of the channel runners, the realtime session (its contract is unchanged), the CLI consumer loop (a pending reminder does not survive the process — stated in the docs).

---

## §1 Design decisions

### §1.1 One sentence-boundary rule — `chat/sentence_boundary.py` (new)

**Decision.** A pure unit with three public names:

```python
SENTENCE_TERMINATORS: frozenset[str] = frozenset("。！？!?；;…\n")
SENTENCE_CLOSERS: frozenset[str] = frozenset("”’」』）)】》〉\"")

def find_sentence_boundary(text: str) -> int | None:
```

`find_sentence_boundary` returns the index **after** the first sentence end — the terminator, followed by every closer and repeated terminator — or `None` when the text has none. It is the lookup `SentenceAccumulator._find_boundary` performs today (realtime_sentence.py:186-204), moved, not rewritten.

**Decision.** `voice/realtime_sentence.py` imports `SENTENCE_TERMINATORS`, `SENTENCE_CLOSERS` and `find_sentence_boundary` from the new unit and drops its own copies of the two sets and of the lookup: `_find_boundary` is removed and `SentenceAccumulator.feed` calls `find_sentence_boundary(self._buffer)`; `split_assistant_sentences` uses the imported sets. Its `__all__` no longer names `SENTENCE_TERMINATORS`; the pause marks and the overlong chunking stay where they are (TTS concerns).

**Why chat and not voice or core:** the gate lives in chat; voice already depends on chat; `core/` holds infrastructure without language rules. **Why not import the splitter from voice into chat as-is:** the gate needs the boundary lookup, not TTS chunking; importing the accumulator would drag `SentenceBufferModel` and the voice models into chat.

**Rejected**

- (a) a second copy of the terminator list inside the gate: two definitions of "a sentence ends here" drift.
- (b) moving the whole splitter into chat: moves TTS chunking and its diagnostic model away from the voice domain for no gain.
- (c) importing `voice.realtime_sentence` from `chat/service.py`: a lower layer importing the layer above it.

### §1.2 One retry implementation — `chat/compliance_retry.py` (new)

**Decision.** One async function:

```python
async def chat_with_compliance_retry(
    gateway: LlmGateway,
    messages: Sequence[ChatMessageModel],
    raw_content: str,
    *,
    settings: ComplianceGuardSettings,
    persona_name: str,
    persona_id: str,
    purpose: str,
    intimacy_level: int | None,
) -> str:
```

with exactly the semantics `_apply_compliance_retry` has today: disabled → `raw_content`; `detect_assistant_violation(raw_content, threshold=settings.threshold)`; not violated → `raw_content`; otherwise the existing WARNING line (persona, score, kinds); `settings.max_retries < 1` → `raw_content`; otherwise one `gateway.chat_by_role(ModelRole.CHAT, [*messages, SYSTEM render_compliance_nudge(persona_name)], build_retry_params(None, temperature_bump=settings.temperature_bump), persona_id=…, purpose=…, intimacy_level=…)`, whose content is returned unconditionally. The module docstring carries the contract paragraph that today sits in `_apply_compliance_retry`.

**Decision.** `ChatService._apply_compliance_retry` keeps its signature and becomes: `return await chat_with_compliance_retry(self._gateway, [*messages, *tool_tail], raw_content, settings=self._compliance_settings, persona_name=state.card.name, persona_id=str(state.persona_id), purpose=CHAT_PURPOSE, intimacy_level=intimacy_level)`. The order of the retry messages is unchanged: composition, tool tail, reminder.

**Decision.** `SwipeService.__init__` gains `compliance_settings: ComplianceGuardSettings | None = None` (None = a default instance reading `COMPLIANCE_`, the pattern `ChatService` uses) and `regenerate_variants` passes every candidate response through `chat_with_compliance_retry(self._gateway, composition.messages, response.content, settings=self._compliance_settings, persona_name=persona.card.name, persona_id=str(persona.id), purpose=CHAT_PURPOSE, intimacy_level=intimacy_level)` before `parse_assistant_output`. The reminder carries the card's persona name, as `reply`'s does; the registry name is an identifier, not a name the persona is called.

**Why a unit and not a method:** two services with no inheritance relation need the same flow; a method on one would make the other import the first. **Why the stream does not use it:** the stream gate yields chunks and has to close a live stream; forcing it through a returning function would need a second buffering layer.

**Rejected**

- (a) leave `_apply_compliance_retry` as it is and copy the flow into swipe: two implementations of one rule.
- (b) have `SwipeService` call `ChatService`: swipe has no chat service instance today and needs none.

### §1.3 The first-segment gate and the closing reminder — `ChatService.stream_reply`

**Decision — the cap.** A module constant in `service.py`, `STREAM_GATE_MAX_CHARS: Final[int] = 120`: when the opening has no sentence end within that many characters, it is judged as it is, so a reply without punctuation cannot hold the stream indefinitely.

**Decision — the stream helper.** A private async generator in `ChatService`:

```python
    async def _stream_visible_text(
        self,
        messages: Sequence[ChatMessageModel],
        *,
        persona_id: str,
        intimacy_level: int | None,
        params: ChatRequestParams | None = None,
    ) -> AsyncIterator[str]:
```

which runs one `stream_by_role` call through a fresh `StreamTagStripper` and yields the visible text, the flushed tail included — the body of today's loop (1484-1503), unchanged. Its return annotation is `AsyncGenerator[str, None]`: the gate calls `aclose()` on it, which strict mypy does not allow on the wider `AsyncIterator`.

**Decision — the gate.** A private async generator:

```python
    async def _stream_with_gate(
        self,
        messages: Sequence[ChatMessageModel],
        state: ChatSessionStateModel,
        *,
        intimacy_level: int | None,
        outcome: StreamGateOutcomeModel,
    ) -> AsyncIterator[str]:
```

with `StreamGateOutcomeModel` (a small model in `chat/chat_models.py`, one field `retried: bool = False`). Its contract:

1. Guard disabled → every chunk of the first stream is yielded at once and nothing is held.
2. Otherwise the visible chunks of the first stream are collected in a buffer, and nothing is yielded while `find_sentence_boundary(buffer)` is `None` and `len(buffer) < STREAM_GATE_MAX_CHARS`.
3. While the buffer is held it is judged after every chunk with `detect_assistant_violation(buffer, threshold=…)`. Judging early is sound because a violation cannot disappear while the buffer grows within the cap: every rule is a `search` (the apology rule anchors at the start of the text), and the only length-conditioned rule (the summary tone, at most 300 characters) cannot stop matching inside a 120-character window. The buffer is judged once more when it has a sentence end or reaches the cap — or when the first stream ends — so a clean opening is released at exactly that moment.
4. Judged clean (or `max_retries < 1`): the buffer is yielded as one chunk; `outcome.retried` stays `False`. If the first stream has not ended, every further chunk of it is yielded as it arrives.
5. Judged violating with `max_retries >= 1`: the existing WARNING line is written, `outcome.retried` is set, the first stream is closed with `aclose()`, and the retry stream — `self._stream_visible_text([*messages, SYSTEM render_compliance_nudge(state.card.name)], …, params=build_retry_params(None, temperature_bump=self._compliance_settings.temperature_bump))` — is yielded to its end, unconditionally.
6. Nothing from the first stream is ever yielded once it has been judged violating.

A stream that ends before the gate opened is the case "the whole reply is the opening": it is judged whole, and a violation there is a retry (the consumer has seen nothing), not a reminder.

**Decision — the closing reminder.** `ChatSessionStateModel` gains `pending_compliance_nudge: bool = Field(default=False, description=…)` (an in-memory, one-shot flag; never written into a turn). `stream_reply`, after the stream has been collected: when the guard is enabled, retries are allowed (`max_retries >= 1`) and no retry happened, `detect_assistant_violation(content, threshold=…)`; on a violation one WARNING (`人格输出失守（流式收尾），下一轮追加角色提醒`, with persona, score and kinds) and `state.pending_compliance_nudge = True`. With retries disabled the stream behaves as `reply` does under the same setting — it logs and nothing more. `stream_reply`'s public signature does not change: the gate's outcome object is created inside the method.

**Decision — consuming the reminder.** A private helper:

```python
    def _first_attempt_messages(
        self, state: ChatSessionStateModel, messages: Sequence[ChatMessageModel]
    ) -> list[ChatMessageModel]:
```

returns `list(messages)` and leaves the flag when it is unset; otherwise clears the flag and returns `[*messages, SYSTEM render_compliance_nudge(state.card.name)]`. `reply` uses it for the first attempt of both paths — the tool loop's `result.messages` argument (1388) and the plain `chat_by_role` call (1399) — while `_apply_compliance_retry` keeps receiving the untouched `result.messages`, so a retry never carries the reminder twice. `stream_reply` uses it for the first stream only; the retry stream's reminder is added by the gate.

**Why "retry while nothing was delivered, remind once something was":** the cost of a retry is one more generation; the cost of a reminder is nothing visible. While nothing has been delivered, the same remedy as `reply` is available and strictly better; once text has been delivered, retracting it is impossible and rewriting it would duplicate it, so the only honest remedy is to correct the next turn.

**Why the cap is a constant and not a setting:** it trades first-token latency against detection of the opening; it is a property of the gate, not an operator decision (the same reasoning as the worker-drain bound of the stop-path slice). 120 characters is about two to three seconds of generation at the deployed model's pace.

**Rejected**

- (a) per-sentence gating with truncation and continuation: every sentence adds latency, the continuation has to be spliced behind protocol tags and persistence, and a violation in a later sentence still cannot be undone.
- (b) a closing reminder only: leaves the opening — where the heavy signals (an AI disclaimer, an apology opening) sit — uncorrected.
- (c) buffering the whole reply and then deciding: turns the stream into `reply` with extra latency.

### §1.4 Red-probe registrations — `backend/red_manifest.toml`

**Decision.** Two entries appended to the `[[probes]]` list:

```toml
[[probes]]
name = "sentence-boundary-removal"
symbol = "packages.harness.chat.sentence_boundary:find_sentence_boundary"
tests = [
    "tests/unit/test_sentence_boundary.py::test_boundary_skips_closers_and_repeated_terminators",
    "tests/unit/test_realtime_sentence.py::test_accumulator_emits_sentences_across_deltas",
]

[[probes]]
name = "compliance-retry-removal"
symbol = "packages.harness.chat.compliance_retry:chat_with_compliance_retry"
tests = [
    "tests/unit/test_chat_compliance.py::test_reply_retry_uses_configured_bump",
    "tests/unit/test_chat_swipe.py::test_regenerate_retries_a_violating_candidate_once",
]
```

`grandfathered` and its baseline are untouched.

### §1.5 Docs

All edits replace the cited text; the implementer reads the whole section first (LEDGER 15.3-15.4).

1. `docs/backend/chat.md`
   - 281-286: `；\`stream_reply\` 不重试。` becomes `；\`stream_reply\` 先扣住首段（首句成稿或达 120 字）再检测，命中即关掉首条流、带同一套提醒与温度重开一次，重试结果无条件采用；已放行之后的违规在流结束时检测，命中则给下一轮追加一次角色提醒。`
   - 363: the heading becomes `### 强化重试（\`reply\` / 流式首段 / 换一变体共用）`, and the section's first sentence states that the three surfaces call the same unit `chat_with_compliance_retry`.
   - 396-401 `### 流式边界（锁定）`: `\`stream_reply\` **不重试**：增量块已经逐块交给消费方，无法回头重说一遍，检测面因此只覆盖非流式 \`reply\`；` becomes `\`stream_reply\` 的重试面是**首段**：首句成稿（或达 120 字）之前不放行，命中助手腔时消费方还什么都没看到，于是关掉首条流、带提醒块与提升温度重开一次；首段放行之后的增量照常逐块交付，流结束时再检测全文，命中只给下一轮追加一次角色提醒（已交付的文本不撤回、不改写）；`
   - 465-471 `### stream_reply 边界`: after `落库正文 = 已放行（客户端实际可见）文本。` add `首段在成稿前不交付——第一个增量是完整的首句（或 120 字的截断段），其后的增量照常；带待发角色提醒的会话，其首条流的消息末尾多一个提醒 system 块（一次性，不落回合）。`
   - the swipes section (622 onward): one sentence — every candidate passes the same compliance guard as `reply`; a violating candidate is regenerated once with the reminder block.
2. `docs/backend/realtime-voice.md` 51-54 and 371: the sentence that says the stream path has no retry becomes: the stream path retries on its first segment and leaves a reminder for the next turn for the rest; the session's own sentence buffering is unaffected.
3. `docs/backend/README.md:19`: the same clause in its summary row.

---

## §2 Implementation checklist

### §2.1 `backend/src/packages/harness/chat/sentence_boundary.py` (new) — §1.1

### §2.2 `backend/src/packages/harness/voice/realtime_sentence.py` — §1.1

### §2.3 `backend/src/packages/harness/chat/compliance_retry.py` (new) — §1.2

### §2.4 `backend/src/packages/harness/chat/chat_models.py` — `StreamGateOutcomeModel` and `ChatSessionStateModel.pending_compliance_nudge` (§1.3)

### §2.5 `backend/src/packages/harness/chat/service.py` — §1.2 (the wrapper), §1.3 in full, `STREAM_GATE_MAX_CHARS`

### §2.6 `backend/src/packages/harness/chat/swipe.py` — §1.2

### §2.7 `backend/red_manifest.toml` — §1.4

### §2.8 Tests — §3

### §2.9 Docs — §1.5

---

## §3 Tests

### §3.1 Targeted command (the implementer runs this, `cd backend && pixi run lint` and `cd backend && pixi run typecheck` — nothing else)

`cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_sentence_boundary.py src/tests/unit/test_chat_stream_gate.py src/tests/unit/test_chat_compliance.py src/tests/unit/test_chat_service.py src/tests/unit/test_chat_emotion.py src/tests/unit/test_chat_persistence.py src/tests/unit/test_chat_swipe.py src/tests/unit/test_chat_cli.py src/tests/unit/test_realtime_sentence.py src/tests/unit/test_realtime_session_streaming.py -q --asyncio-mode=auto` → exit 0, 144 passed (118 of the seven original files, the cases of `test_chat_cli.py`, and 17 new: four boundary, nine gate, two reminder and two swipe cases; the rewritten stream case replaces its predecessor).

### §3.2 Cases

All cases are `async def` and assert machine values only — never log message text. The gate cases use a scripted gateway built for them: per call, a list of chunk lists (what each successive `stream_by_role` call yields), a record of every call (messages, params, keyword arguments) and a count of generators closed before they ran out of chunks. Existing fakes keep their behaviour.

`tests/unit/test_sentence_boundary.py` (new):

| Case | Action | Expected |
|---|---|---|
| `test_boundary_returns_index_after_first_terminator` | `find_sentence_boundary("你好。今天")` | `3` |
| `test_boundary_skips_closers_and_repeated_terminators` | `find_sentence_boundary("真的吗？！”接着")` | the index after `？！”` (6) |
| `test_boundary_is_none_without_terminator` | `find_sentence_boundary("没有标点的文本")` | `None` |
| `test_boundary_ignores_pause_marks` | `find_sentence_boundary("等等，再说")` | `None` |

`tests/unit/test_chat_stream_gate.py` (new):

| Case | Arrangement | Expected |
|---|---|---|
| `test_clean_opening_is_released_at_the_first_sentence` | first stream yields `今天`, `过得`, `怎么样`, `？`, `想你了` | the consumer receives `今天过得怎么样？` as one chunk, then `想你了`; one stream call; its last message is not a reminder block and its params are `None`; `state.pending_compliance_nudge is False` |
| `test_violating_opening_closes_the_stream_and_retries_once` | first stream yields `作为`, `一个AI`, `，你好`; second stream yields `今天`, `也很想你。` | the consumer receives only `今天也很想你。`; two stream calls and no non-stream call; the first generator was closed before its last chunk; the second call's last message is the reminder block for the persona's name and its params carry the bumped temperature; `state.pending_compliance_nudge is False`; the assistant turn holds the retried text |
| `test_violating_opening_with_retries_disabled_is_delivered` | `COMPLIANCE_MAX_RETRIES=0`; first stream yields `作为`, `一个AI。` | the consumer receives `作为一个AI。`; one stream call; no pending reminder |
| `test_disabled_guard_holds_nothing` | `COMPLIANCE_ENABLED=false`; the stream yields `作为`, `一个AI`, `，你好。` | the consumer receives the three chunks as three pieces; one stream call |
| `test_opening_without_terminator_is_released_at_the_cap` | the stream yields `一` × 119, then `二`, then `三` | nothing is delivered for the first 119 chunks; then `一` × 119 + `二` (120 characters) arrives as one chunk, then `三` |
| `test_whole_reply_held_at_stream_end_is_judged_whole` | first stream yields `抱歉`, `打扰了` (no terminator, under the cap) and ends; second stream yields `来啦。` | the consumer receives `来啦。`; two stream calls |
| `test_clean_opening_with_violating_rest_leaves_a_reminder` | the stream yields `今天`, `忙完了。`, `作为`, `一个AI`, `我帮你` | the consumer receives all of it unchanged; one stream call; exactly one WARNING record whose origin function is `stream_reply`; `state.pending_compliance_nudge is True` |
| `test_retried_stream_is_not_checked_again` | first stream violates; second stream yields `作为`, `一个AI。` | the consumer receives the retried text; two stream calls in all; no WARNING record from `stream_reply`; `state.pending_compliance_nudge is False` |
| `test_pending_reminder_is_added_to_the_next_stream_once` | `state.pending_compliance_nudge = True`; the stream yields `来啦。` | the first stream call's last message is the reminder block; the flag is `False` afterwards; a second `stream_reply` on the same state makes a call whose last message is not a reminder block |

`tests/unit/test_chat_compliance.py`:

| Case | Arrangement | Expected |
|---|---|---|
| `test_pending_reminder_is_added_to_the_next_reply_once` | `state.pending_compliance_nudge = True`; `reply` with a compliant scripted response | the `chat_by_role` call's last message is the reminder block; the flag is cleared; the next `reply` carries no block |
| `test_pending_reminder_is_not_duplicated_on_retry` | flag set; first scripted response violates, second is clean | the retry call's messages end with exactly one reminder block |
| `test_stream_reply_retries_a_violating_opening` | **rewritten from `test_stream_reply_does_not_retry`** — the same scripted gateway | the joined output is the retried text (`作为一个AI…`, since the fake streams the same chunks again); `len(gateway.stream_calls) == 2`; still no non-stream call |

Four existing cases change their delivery assertion:

| Case | Before | After |
|---|---|---|
| `test_chat_service.py::test_stream_reply_aggregates_and_appends_turn` | `tokens == ["早", "安", "呀"]` | `tokens == ["早安呀"]` — no sentence end and under the cap: held until the stream ends, delivered as one piece; the turn content is unchanged |
| `test_chat_service.py::test_stream_reply_early_termination_keeps_history_clean` | the first token is `早` | the first token is `早安呀` (the same stream); its history-cleanliness assertions are unchanged |
| `test_chat_persistence.py` (line 246) | `chunks == ["早", "安"]` | `chunks == ["早安"]` |
| `test_chat_cli.py::test_cli_full_chat_flow_with_commands` | `"早" in recorder.chunks and "安" in recorder.chunks` | `"早安" in recorder.chunks` |

`tests/unit/test_chat_swipe.py`:

| Case | Arrangement | Expected |
|---|---|---|
| `test_regenerate_retries_a_violating_candidate_once` | two candidates requested; every first response violates, every second is clean | four `chat_by_role` calls; the retry of each candidate ends with the reminder block and carries the bumped temperature; two variants with the clean texts |
| `test_regenerate_keeps_a_clean_candidate_on_one_call` | clean responses | two calls, no reminder block in either |

`tests/unit/test_realtime_sentence.py`, `tests/unit/test_realtime_session_streaming.py` and every other case of `test_chat_service.py` / `test_chat_emotion.py`: unchanged and green.

### §3.3 Mutation matrix (observed by the main agent on the tree of `30744fc`, then reverted)

Every row runs the §3.1 command (144 cases); each run was made from a backup copy of the mutated file, and an empty `git status --short` was confirmed after every row. Rows 3-8 and 10-14 and 16 failed exactly the case named, one case each.

| # | Mutation | Observed |
|---|---|---|
| 1 | the gate yields every chunk at once (buffering removed) | 10 failed: `test_violating_opening_closes_the_stream_and_retries_once`, `test_clean_opening_is_released_at_the_first_sentence`, `test_opening_without_terminator_is_released_at_the_cap`, `test_whole_reply_held_at_stream_end_is_judged_whole`, `test_retried_stream_is_not_checked_again`, `test_stream_reply_retries_a_violating_opening`, the two delivery-contract cases of `test_chat_service.py`, `test_chat_persistence.py::test_persistence_off_behavior_unchanged` and `test_chat_cli.py::test_cli_full_chat_flow_with_commands` |
| 2 | the gate never retries (a violating opening is delivered) | 4 failed: `test_violating_opening_closes_the_stream_and_retries_once`, `test_whole_reply_held_at_stream_end_is_judged_whole`, `test_retried_stream_is_not_checked_again`, `test_stream_reply_retries_a_violating_opening` |
| 3 | the retry stream carries no reminder block | `test_violating_opening_closes_the_stream_and_retries_once` |
| 4 | the retry stream passes `params=None` | `test_violating_opening_closes_the_stream_and_retries_once` |
| 5 | the first stream is not closed on a violation | the same case (the closure count) |
| 6 | the cap is ignored | `test_opening_without_terminator_is_released_at_the_cap` |
| 7 | the disabled guard still gates | `test_disabled_guard_holds_nothing` |
| 8 | `max_retries=0` retries anyway | `test_violating_opening_with_retries_disabled_is_delivered` |
| 9 | the closing check is removed | 2 failed: `test_violating_opening_with_retries_disabled_is_delivered` (it counts the warning the closing check writes) and `test_clean_opening_with_violating_rest_leaves_a_reminder` |
| 10 | the retried stream is checked again | `test_retried_stream_is_not_checked_again` |
| 11 | the pending reminder is not consumed by `stream_reply` | `test_pending_reminder_is_added_to_the_next_stream_once` |
| 12 | the pending reminder is not consumed by `reply` | `test_pending_reminder_is_added_to_the_next_reply_once` |
| 13 | `_apply_compliance_retry` receives the first-attempt messages instead of the base | `test_pending_reminder_is_not_duplicated_on_retry` |
| 14 | swipe does not retry | `test_regenerate_retries_a_violating_candidate_once` |
| 15 | `find_sentence_boundary` ignores closers | `test_boundary_skips_closers_and_repeated_terminators` only — `split_assistant_sentences` keeps its own closer handling, and the accumulator cases feed no closer, so the splitter cases stay green under this mutation |
| 16 | `find_sentence_boundary` treats a pause mark as a boundary | `test_boundary_ignores_pause_marks` |

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, all passed |
| Red-probe gate | `cd backend && pixi run red-probe --gate` | exit 0: both new files covered, both probes resolve |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` (after the assertion baseline refresh) | exit 0 |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | clean |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0; every `harness/chat` and `harness/voice` group ≥ 80 % |
| Mutations | §3.3 | every row red for the stated reason |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice t8-stream-guard` | 8/8 PASS on the final tree |

Acceptance narrative for the LEDGER: "The streaming reply is judged on its opening before anything reaches the consumer and regenerated once on a violation; a violation later in the stream leaves a one-shot reminder on the next turn; the swipe surface runs the same guard; the three surfaces share one retry implementation and one sentence-boundary rule."

---

## §5 Risks and mitigations

1. **First-token latency.** The first delta now waits for the first sentence or 120 characters; a reply without a sentence end arrives as one piece at the end. Accepted by the user's choice; the realtime session already buffers whole sentences for TTS, so its audio timing changes only by the detection cost (a few regex searches).
2. **A violating opening costs a second stream.** The same cost as `reply`'s retry; bounded to one.
3. **The closing reminder is in memory.** It corrects the next turn of the same session object (the realtime session); the CLI process ends with the stream. Stated in `chat.md`.
4. **A retry stream that is empty raises `LLM_CALL_FAILED`.** The same as an empty first stream today.
5. **The swipe retry doubles the gateway calls when every candidate violates.** Bounded by `count ≤ 8`; the non-stream retry has had the same shape since the guard exists.
6. **Moving the boundary rule touches the voice splitter.** Its existing cases and the streaming session cases are in the targeted command.
7. **The gateway's own stream is not closed by the gate.** The gate closes the service's wrapper generator; the generator `LlmGateway.stream_by_role` returns is annotated `AsyncIterator` and cannot be closed from production code without a cast, so it is finalized by the interpreter's async-generator hook once the wrapper is gone — the lifecycle every early-terminated gateway stream has today (a consumer that breaks out of `stream_reply`). The retry makes that path a normal one; whether to annotate `stream_by_role` as `AsyncGenerator` (and so let callers close the inner stream) is put to the user as an observation, because it touches the gateway and twelve test fakes.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new test is `async def`; no sleep-and-hope; scripted gateways yield exactly what a case specifies.
- **1.5 / 15.x**: Google-style Chinese docstrings; no metadata in comments (no date, no slice or ledger identifier, no review reference); read the whole docstring or comment block before editing it; no mechanical replacement.
- **16**: evidence files stay in `docs/evidence/` (git-ignored); nothing there is created by the implementer.
- **No new source file beyond the two named**; both are registered in `red_manifest.toml` as §1.4 specifies.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `gates`, `red-probe --gate`, or any gate other than the named commands — the main agent does that.
- **Whitelist (edit only these)**: `backend/src/packages/harness/chat/sentence_boundary.py` (new), `backend/src/packages/harness/chat/compliance_retry.py` (new), `backend/src/packages/harness/voice/realtime_sentence.py`, `backend/src/packages/harness/chat/chat_models.py`, `backend/src/packages/harness/chat/service.py`, `backend/src/packages/harness/chat/swipe.py`, `backend/red_manifest.toml`, `backend/src/tests/unit/test_sentence_boundary.py` (new), `backend/src/tests/unit/test_chat_stream_gate.py` (new), `backend/src/tests/unit/test_chat_compliance.py`, `backend/src/tests/unit/test_chat_service.py`, `backend/src/tests/unit/test_chat_persistence.py`, `backend/src/tests/unit/test_chat_swipe.py`, `backend/src/tests/unit/test_chat_cli.py`, `docs/backend/chat.md`, `docs/backend/realtime-voice.md`, `docs/backend/README.md`.
- **Out of scope**: `backend/src/app/`, `frontend/`, `voice/realtime_session.py`, `scripts/`, `docs/LEDGER.md`, `scripts/.assertion_baseline.json`.

---

## §7 Review record

### Main-agent review before Oracle (on the implementer's first delivery and its correction round)

The implementer reported nine points; each was judged against the code before any gate ran, and the full suite was run once to find fallout outside the targeted command.

| Point | What it was | Disposition |
|---|---|---|
| a | The gate judges the held buffer after every chunk, not only at a sentence end, the cap or the end of the stream — a case of §3.2 demanded a closure before the last chunk of a stream that has no sentence end, which the first version of §1.3 made impossible | Accepted and made the task book's rule (§1.3): sound because a violation cannot disappear while the buffer grows within the 120-character window; a clean opening is still released exactly at the sentence end or the cap |
| b | The gate fixture uses a detection threshold of 1.0, because `抱歉打扰了` scores 1.0 and cannot violate at the default 2.0 | Accepted — a fixture detail the book had left open |
| c | The closing reminder is set only when retries are enabled, satisfying §3.2's retries-disabled case against §1.3's first wording | Accepted; the review then found the gap the implementer's reading left: with retries disabled a violating stream was delivered in silence, while `reply` logs under the same setting. The closing check now logs in both cases and sets the flag only when retries are enabled, and the retries-disabled case counts that warning (`30744fc`) |
| d | `_stream_visible_text` is annotated `AsyncGenerator[str, None]`: strict mypy does not allow `aclose()` on `AsyncIterator` | Accepted (§1.3) |
| e | The gate closes the service's wrapper generator; the gateway's own generator is annotated `AsyncIterator` in `gateway.py` (outside the whitelist) and cannot be closed from production code without a cast, so it is finalized by the interpreter's async-generator hook | Accepted as a limitation and put to the user as an observation (§5.7) — the lifecycle every early-terminated gateway stream has today |
| f | `stream_reply` gained an optional `outcome` parameter so tests could read `retried` | Returned — a public signature does not change for a test; the tests infer a retry from the gateway's call count |
| g | A third existing case asserted a per-chunk first token (`test_stream_reply_early_termination_keeps_history_clean`) — the book's enumeration had missed it | Accepted (§0.2, §3.2) |
| h | `test_chat_cli.py::test_cli_full_chat_flow_with_commands` asserts per-chunk delivery and is outside the whitelist; the full suite confirmed it red | Fixed after the whitelist was widened (§3.2) |
| i | The swipe reminder carried the registry name, as the book's §1.2 quoted; `reply` carries the card's persona name | The book was wrong: §1.2 now quotes the card name and the code follows |

The full suite on the first delivery showed one more red that was no defect: the closed-set gate reported the four new files as hashed-but-untracked until they were added to git.

### Oracle reviews

Recorded as they happen.
