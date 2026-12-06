## Summary (12 lines)

1. Scope: ledger T8 (the streaming reply never runs the persona-output compliance guard) and T34 (the swipe regeneration surface skips it as well). The user's decision of 2026-12-05: T8 = both remedies — a bounded first-segment buffer **and** a closing role reminder; T34 is fixed inside the same slice. Branch `fix/chat-stream-guard-t8` on main `bdf1952`; slice name `t8-stream-guard`.
2. T8, first-segment gate (甲): `ChatService.stream_reply` holds the visible text, judges it after every chunk, and releases a clean buffer only once the first sentence is complete (a sentence end, or the length cap) — so the opening is judged **before anything reaches the consumer**. On a violation, with `COMPLIANCE_MAX_RETRIES=1`, the first stream is closed and one retry stream is started with the same ingredients `reply` uses — the role-reminder system block appended to the composition and the bumped sampling parameters — and the retried stream is accepted unconditionally, as in `reply`; with retries disabled the violating buffer is delivered at the chunk that violated it and one warning is logged.
3. T8, closing reminder (乙): once the gate has released, the rest streams as today; when the stream ends, the whole text is checked, and on a violation — with retries enabled; with retries disabled the violating buffer is delivered and one warning is logged — the next generation of this session carries the role-reminder block once (a pending flag on the session state, consumed by the next `reply` or `stream_reply`). Nothing already delivered is ever retracted, and no text is rewritten.
4. T34: `SwipeService.regenerate_variants` runs the same guard on every candidate: a violating candidate is regenerated once with the reminder block and the bumped parameters.
5. One implementation for the returning callers: the retry flow that `reply` and the swipe surface share moves into one unit, `chat/compliance_retry.py`. The stream gate carries its own retry with the same semantics, because it yields and has to close the abandoned stream.
6. One sentence-boundary rule for both domains: `chat/sentence_boundary.py` owns the terminators, the closers and the boundary lookup; the voice splitter imports it instead of carrying its own copy. The direction of dependency stays voice → chat.
7. Two new source files → two red-probe registrations (`red_manifest.toml`); every other change lands in existing files.
8. Consumer-visible change: the first delta of a clean streamed reply now arrives when its first sentence is complete (or after the cap of 120 characters), not token by token; a short reply without a sentence end arrives as one piece when the stream ends; on a violating opening with retries enabled the consumer sees only the retried reply, and with retries disabled it sees the whole buffer up to the violating chunk as the first delta. Four existing cases that asserted per-chunk delivery are updated to this contract (§3.2); the realtime voice session is unaffected in behaviour — it already buffers sentences for TTS.
9. The case that pins today's behaviour (`test_stream_reply_does_not_retry`) is rewritten to the new contract; the realtime cases, `reply`'s retry cases and the voice splitter cases must pass unchanged.
10. Baseline on `bdf1952` for the seven affected existing test files: 118 passed.
11. Commits as landed: task book first; then the implementer's changes with the refreshed assertion baseline; every review is followed by another review until one passes a tree that is then not changed; LEDGER last.
12. Every sha8 changes with this slice, because `docs/` and `backend/src` are hashed.

---

## §0 Background and measured data

### §0.1 Why these are root fixes

- **T8.** Broken invariant: *a persona-breaking reply is corrected before the user sees it.* `reply` honours it; `stream_reply` does not, because its chunks are handed over as they arrive. The two remedies the user chose remove the two causes: the opening cannot be judged before it exists, so the opening is held until it is a sentence; and the rest of the text is judged when it exists, so that at least the following turn is corrected.
- **T34.** Broken invariant: *every generation surface runs the guard.* The swipe surface builds its candidates through the same gateway call as `reply` and never checks them. The fix makes the swipe surface share `reply`'s retry implementation; the stream gate applies the same rule in its own stream-shaped form (Summary 5).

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
- Dependency direction today: `voice/realtime_session.py:86` imports `chat.service`; `chat/` imports nothing from `voice/` except `chat/cli.py`. A chat → voice import of the splitter would invert that.
- `backend/red_manifest.toml`: `grandfathered` (lines 9-200) is frozen (`grandfathered_baseline = 190`, line 205) and may not grow; every other non-test source file under `backend/src` must be covered by a `[[probes]]` entry (from line 207: `name`, `symbol = "<module>:<attr>"`, `tests = [...]`). `packages/harness/voice/realtime_sentence.py` is in `grandfathered` (line 189).

Tests that pin today's behaviour:

- `tests/unit/test_chat_compliance.py:343-354` `test_stream_reply_does_not_retry`: the scripted gateway streams `作为一个AI…` in three chunks; the case asserts the joined output, one stream call and no non-stream call. Its `ScriptedGateway` (60-107) records `stream_calls` / `chat_calls` with `params` and `**kwargs`, and streams the same three chunks on every call.
- Four cases assert **per-chunk** delivery and change with the gate: `tests/unit/test_chat_service.py:464-474` `test_stream_reply_aggregates_and_appends_turn` (`tokens == ["早", "安", "呀"]`, a reply without a sentence end), `tests/unit/test_chat_service.py` `test_stream_reply_early_termination_keeps_history_clean` (its first token is asserted to be `早`), `tests/unit/test_chat_persistence.py:245-246` (`chunks == ["早", "安"]`) and `tests/unit/test_chat_cli.py:166-167` (`"早" in recorder.chunks and "安" in recorder.chunks`). The other stream cases join the chunks (`test_chat_emotion.py:258-292`, `test_chat_intimate_channel.py:282-286`, `test_chat_relationship.py:534-540`, `test_intent_shortcut_wiring.py:314-320`, `test_memory_episode_sink.py:297`, `test_prompt_injection_red_team.py:361-366`, `test_realtime_session.py:847`).
- `tests/unit/test_chat_compliance.py:278` `test_reply_retry_uses_configured_bump` pins `reply`'s retry (the reminder block, the bumped temperature).
- `tests/unit/test_chat_swipe.py` and `test_chat_swipe_api.py` (22 cases together) exercise the regeneration path with fake gateways.
- `tests/unit/test_realtime_sentence.py:71` `test_accumulator_emits_sentences_across_deltas` and its neighbours pin the splitter and the accumulator; `tests/unit/test_realtime_session_streaming.py` consumes `stream_turn` through a `ScriptedChatStream`.
- The realtime session consumes the stream in `_run_turn` (`voice/realtime_session.py:1399`) through `stream_turn` (224-236), feeding every chunk into its own `SentenceAccumulator` — it already waits for whole sentences before TTS.

Documentation: `docs/backend/chat.md` — 281-286 (guard summary: "`stream_reply` 不重试"), 363 (`### 强化重试（仅非流式 reply）`), 396-401 (`### 流式边界（锁定）`), 465-471 (`### stream_reply 边界`), 622 (`## 消息变体（swipes）`); `docs/backend/realtime-voice.md:51-54, 372` (the stream path has no retry); `docs/backend/README.md:19`.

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

with the semantics `_apply_compliance_retry` had on main, except that the warning names the outcome: disabled → `raw_content`; `detect_assistant_violation(raw_content, threshold=settings.threshold)`; not violated → `raw_content`; otherwise one WARNING (persona, score, kinds) that says `触发强化重试` when retries are enabled and `重试已禁用，仅记日志` when they are not — the first delivery carried the earlier line, which announced a retry even with retries disabled; the eighth review recorded that and it was corrected before the ninth review; `settings.max_retries < 1` → `raw_content`; otherwise one `gateway.chat_by_role(ModelRole.CHAT, [*messages, SYSTEM render_compliance_nudge(persona_name)], build_retry_params(None, temperature_bump=settings.temperature_bump), persona_id=…, purpose=…, intimacy_level=…)`, whose content is returned unconditionally. The module docstring carries the contract paragraph that today sits in `_apply_compliance_retry`.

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
    ) -> AsyncGenerator[str, None]:
```

which runs one `stream_by_role` call through a fresh `StreamTagStripper` and yields the visible text, the flushed tail included — the body of today's loop (1484-1503), unchanged. Its return annotation is `AsyncGenerator[str, None]`: the gate calls `aclose()` on it, which strict mypy does not allow on the wider `AsyncIterator`. It also closes the gateway's own generator when it is closed or finishes: the gateway annotates its stream as the wide `AsyncIterator` while the object is an async generator, so the wrapper checks `inspect.isasyncgen(stream)` (a `TypeGuard` in typeshed — no cast) and awaits `stream.aclose()` in a `finally`. That closes the gateway's `stream_by_role` generator object itself the moment the gate abandons a stream. The layers below it — `_stream_for_entry`, `LlmHttpClient.stream`, the HTTP response — are bare `async for` chains as well and are still collected by the interpreter's finalizer hook afterwards: the wrapper's close saves one hop of that chain and is not an immediate release of the whole chain (the second review measured it — without this `finally` the release comes two loop iterations later, and the first version of this sentence overstated it).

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

with `StreamGateOutcomeModel` (a small model in `chat/chat_models.py`, two fields: `retried: bool = False` and `opening_violated: bool = False`). Its contract:

1. Guard disabled → every chunk of the first stream is yielded at once and nothing is held.
2. Otherwise the visible chunks of the first stream are collected in a buffer. While the buffer is neither judged violating nor complete — complete means it has a sentence end (`find_sentence_boundary(buffer)` is not `None`) or has reached `STREAM_GATE_MAX_CHARS` — nothing is yielded.
3. While the buffer is held it is judged after every chunk with `detect_assistant_violation(buffer, threshold=…)`. Judging early is sound because a violation cannot disappear while the buffer grows within the cap: every rule is a `search` (the apology rule anchors at the start of the text), and the only length-conditioned rule (the summary tone, at most 300 characters) cannot stop matching inside a 120-character window. A clean buffer is released whole when it has a sentence end or reaches the cap — or when the first stream ends; a violating buffer with `max_retries < 1` is released at the chunk that violated it, without waiting for either.
4. A clean buffer is yielded as one chunk when it is complete or when the first stream ends; a violating buffer with `max_retries < 1` is yielded at the chunk that violated it. `outcome.retried` stays `False`, and if the first stream has not ended, every further chunk of it is yielded as it arrives.
5. Judged violating with `max_retries >= 1`: the existing WARNING line is written, `outcome.retried` is set, the first stream is closed with `aclose()` — which closes the gateway's `stream_by_role` generator with it; the gateway layers below it are still collected by the interpreter's finalizer hook — and the retry stream — `self._stream_visible_text([*messages, SYSTEM render_compliance_nudge(state.card.name)], …, params=build_retry_params(None, temperature_bump=self._compliance_settings.temperature_bump))` — is yielded to its end, unconditionally.
6. When the first stream is judged violating with retries enabled, nothing from it is ever yielded (with retries disabled it is released, point 4).

A stream that ends before the gate opened is the case "the whole reply is the opening": it is judged whole, and a violation there is a retry when retries are enabled (the consumer has seen nothing), not a reminder; with retries disabled it is released at the violating chunk and logged (point 4).

**Decision — the closing reminder.** `ChatSessionStateModel` gains `pending_compliance_nudge: bool = Field(default=False, description=…)` (an in-memory, one-shot flag; never written into a turn). `stream_reply`, after the stream has been collected, runs the closing check when the guard is enabled, no retry happened and the opening was not judged violating: `detect_assistant_violation(content, threshold=…)`; on a violation one WARNING and, with retries enabled, `state.pending_compliance_nudge = True` — with retries disabled the WARNING and nothing more. A violating opening is the gate's to log, at the hit, with the signal it detected: with retries enabled the gate logs when it starts the retry; with retries disabled it logs `人格输出失守（助手腔），重试已禁用，仅记日志` and sets `outcome.opening_violated`, which is what keeps the closing check from logging the same break a second time. The log is written at the hit because the closing check cannot be relied on to see it: the hedge rule applies only to texts of at most 300 characters, so a hedging opening followed by a long reply is judged clean by a whole-text check (the first session of the seventh review left a probe that delivered such an opening and found no warning at all). `stream_reply`'s public signature does not change: the gate's outcome object is created inside the method.

**Decision — consuming the reminder.** A private helper:

```python
    def _first_attempt_messages(
        self, state: ChatSessionStateModel, messages: Sequence[ChatMessageModel]
    ) -> list[ChatMessageModel]:
```

returns `list(messages)` and leaves the flag when it is unset; otherwise clears the flag and returns `[*messages, SYSTEM render_compliance_nudge(state.card.name)]`. `reply` uses it for the first attempt of both paths — the tool loop's `result.messages` argument (1388) and the plain `chat_by_role` call (1399) — while `_apply_compliance_retry` keeps receiving the untouched `result.messages`, so a retry never carries the reminder twice. The stream gate follows the same shape: `stream_reply` hands `_stream_with_gate` the untouched `result.messages`; the gate calls the helper itself for its first stream and builds its retry messages from the untouched composition, so a stream retry never carries the reminder twice either. (The first delivery did the opposite — it passed the first attempt's messages as the gate's composition, and a stream retry carried the reminder twice; the first review found it.)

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
   - 281-286: `；\`stream_reply\` 不重试。` becomes `；\`stream_reply\` 先扣住首段逐块检测（未命中的缓冲到首句成稿或达 120 字才放行），命中即关掉首条流、带同一套提醒与温度重开一次，重试结果无条件采用；已放行之后的违规在流结束时检测，命中时可重试则给下一轮追加一次角色提醒，重试禁用则只记一条日志；`COMPLIANCE_MAX_RETRIES=0` 时失守的首段照常交付：门在命中时记一条日志、不置待发提醒（收尾检测不对该流运行）。`
   - 363: the heading becomes `### 强化重试（\`reply\` / 换一变体共用同一单元）`, and the section's first sentence states the truth: `reply` and the swipe surface call the same unit `chat_with_compliance_retry`; the stream first-segment gate carries its own retry with the same semantics because it yields and has to close the abandoned stream. (The first version of this line said all three surfaces call the same unit — untrue, and the first review found the six places that repeated it.)
   - 396-401 `### 流式边界（锁定）`: `\`stream_reply\` **不重试**：增量块已经逐块交给消费方，无法回头重说一遍，检测面因此只覆盖非流式 \`reply\`；` becomes `\`stream_reply\` 的重试面是**首段**：首段逐块检测，未命中的缓冲到首句成稿（或达 120 字）才放行，命中助手腔时消费方还什么都没看到，于是关掉首条流、带提醒块与提升温度重开一次；放行点全表——首句成稿（首个增量是截至成稿那一块的缓冲整体）/ 缓冲触及 120 字（整段放行，不截断）/ 首流结束（无句末边界的短回复一次交付）/ 重试禁用且命中（截至命中块的缓冲整体即刻放行）；首段放行之后的增量照常逐块交付，流结束时再检测全文，命中时可重试则给下一轮追加一次角色提醒，重试禁用则只记一条日志（已交付的文本不撤回、不改写）；`COMPLIANCE_MAX_RETRIES=0` 时失守的首段照常交付：门在命中时记一条日志、不置待发提醒（收尾检测不对该流运行）；`
   - 465-471 `### stream_reply 边界`: after `落库正文 = 已放行（客户端实际可见）文本。` add `首段成稿前不交付（放行点全表见「流式边界」）——第一个增量是截至首句成稿那一块的缓冲整体（无句末边界时放行缓冲触及 120 字的整段——不截断：119 字缓冲后接 7 字增量即一次放行 126 字；重试禁用且命中时，截至命中块的缓冲整体即刻放行），其后的增量照常；带待发角色提醒的会话，其首条流的消息末尾多一个提醒 system 块（一次性，不落回合）。`
   - the swipes section (622 onward): one sentence — every candidate passes the same compliance guard as `reply`; a violating candidate is regenerated once with the reminder block.
2. `docs/backend/realtime-voice.md` 51-54 and 372: the sentence that says the stream path has no retry becomes: the stream path retries on its first segment and, for the rest, leaves a reminder for the next turn when retries are enabled and only logs a warning when they are disabled; the session's own sentence buffering is unaffected.
3. `docs/backend/README.md:19`: the same clause in its summary row.
4. Statements the fifth review found still describing the stream at the old granularity or without their condition — they were not in the first prescription and are part of the contract: the chain-order diagram of `chat.md` (a buffer that is not judged violating is held until the first sentence is complete, then the chunks are yielded one by one); the three comments of `chat/cli.py` — which also say that only such a buffer is held before the first sentence is complete — and the docstring of `RecordingOutput` in `test_chat_cli.py` (the delivered increments are written one by one — not "token granularity"); the sentence about the retry text being parsed by the output protocol names its subject, the non-streaming `reply` (the stream path runs no protocol); the `pending_compliance_nudge` entry in `chat_models.py` says the flag is set only when retries are allowed; the test index of `chat.md` names every case of `test_chat_stream_gate.py`.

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

`cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_sentence_boundary.py src/tests/unit/test_chat_stream_gate.py src/tests/unit/test_chat_compliance.py src/tests/unit/test_chat_service.py src/tests/unit/test_chat_emotion.py src/tests/unit/test_chat_persistence.py src/tests/unit/test_chat_swipe.py src/tests/unit/test_chat_cli.py src/tests/unit/test_realtime_sentence.py src/tests/unit/test_realtime_session_streaming.py -q --asyncio-mode=auto` → exit 0, 159 passed (118 of the seven original files, the cases of `test_chat_cli.py`, and 32 new: six boundary, fifteen gate, three reminder, one threshold and seven swipe cases; the rewritten stream case replaces its predecessor).

### §3.2 Cases

All cases are `async def` and assert machine values only. A log record is asserted by its level and its origin function; where a case must look at a message, it asserts that machine fields are present (the persona id, the hit's rule kind's value, the weighted score) and that the reply text is not — never a sentence of the wording. Every warning is read by two cases whose values differ — the hit's kind and score, and the persona id of the session — so that each field is pinned as the hit's own value and not only as present. (The first version of this rule forbade any use of message text, which left the documented promise that the warnings carry no reply text unpinned; the rule was refined after the eleventh review, on the reviewer's recommendation.) The gate cases use a scripted gateway built for them: per call, a list of chunk lists (what each successive `stream_by_role` call yields) and a record of every call (messages, params, keyword arguments, how many of its chunks were pulled, whether its generator was closed), plus an event log of call starts and closures in order — the order is what proves that the abandoned first stream is closed before the retry call begins. Existing fakes keep their behaviour.

`tests/unit/test_sentence_boundary.py` (new):

| Case | Action | Expected |
|---|---|---|
| `test_boundary_returns_index_after_first_terminator` | `find_sentence_boundary("你好。今天？")` — two sentence ends, so that a lookup returning the last one fails | `3` |
| `test_boundary_skips_closers_and_repeated_terminators` | `find_sentence_boundary("真的吗？！”接着")` | the index after `？！”` (6) |
| `test_boundary_is_none_without_terminator` | `find_sentence_boundary("没有标点的文本")` | `None` |
| `test_boundary_ignores_pause_marks` | `find_sentence_boundary("等等，再说")` | `None` |
| `test_every_terminator_forms_a_boundary` (added after the ninth review) | each of `。`, `！`, `？`, `?`, `!`, `；`, `;`, `…` and the newline, written out literally, put between `好` and `接` | the boundary is at index 2 for every one |
| `test_every_closer_joins_the_sentence` (added after the ninth review) | each of `”`, `’`, `」`, `』`, `）`, `)`, `】`, `》`, `〉` and `"`, written out literally, put after `好。` and before `接` | the boundary is at index 3 for every one — the closer belongs to the sentence |

`tests/unit/test_chat_stream_gate.py` (new):

| Case | Arrangement | Expected |
|---|---|---|
| `test_clean_opening_is_released_at_the_first_sentence` | first stream yields `今天`, `过得怎么样？想`, `你了` — the second chunk crosses the sentence end | the consumer receives `今天过得怎么样？想` as one chunk (the whole buffer up to the chunk that completed the sentence, its tail past the sentence end included), then `你了`; one stream call; its last message is not a reminder block and its params are `None`; its generator is closed before the stream returns (the event log's last entry is that call's closure); `state.pending_compliance_nudge is False` |
| `test_violating_opening_closes_the_stream_and_retries_once` | first stream yields `作为`, `一个AI`, `，你好`; second stream yields `今天`, `也很想你。` | the consumer receives only `今天也很想你。`; two stream calls — both under `ModelRole.CHAT`, the first and the retry alike — and no non-stream call; the first stream had two of its three chunks pulled when the gate closed it, and the fake gateway's event log shows the first stream's generator closed **before the retry call was made** (`("closed", 0)` precedes `("call", 1)`) — the order is the proof: a bare "closed" flag also becomes true later, through the interpreter's finalizer hook, once the later awaits of `stream_reply` have run; exactly one WARNING record, from the gate (`_stream_with_gate`) — the gate logs when the retry starts — and none from the closing check; the gate's message carries the persisted session's persona id (1, assigned by SQLite), the `AI_DISCLAIMER` kind and the score 2.00 of the hit chunk `作为一个AI`, and does not carry `作为一个AI`; the retry call's temperature is 1.3 (the baseline 0.8 plus the configured bump 0.5 — the case sets `temperature_bump=0.5`); the second call's last message is the reminder block for the persona's name, its params carry the bumped temperature, and its `intimacy_level`, `persona_id` and `purpose` equal the first call's — the level being 2, because the case runs on a persisted session with a scripted facts reader (with no relationship summary both levels would be `None` and the equality could not fail); `state.pending_compliance_nudge is False`; the assistant turn holds the retried text |
| `test_violating_opening_with_retries_disabled_is_delivered` | `COMPLIANCE_MAX_RETRIES=0`; an in-memory session whose persona id is 8; first stream yields `作为`, `一个AI。`, `后面`, `还有。` | the consumer receives `作为一个AI。` as one piece — the whole buffer up to the violating chunk is the first increment, released at that chunk rather than at the end of the stream — then `后面`, then `还有。` one by one, not gated again; one stream call; exactly one WARNING record, written by the gate at the hit and none by the closing check — its message carries the persona id 8, the `AI_DISCLAIMER` kind and the score 2.00 of the buffer at the hit (`作为一个AI。`), and does not carry `作为一个AI`; no pending reminder |
| `test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches` | `COMPLIANCE_MAX_RETRIES=0`; threshold 1.0; the stream yields `总的来说`, `需要说明的是`, `我再讲讲。`, `好` × 320 — the opening violates on the hedge rule, which does not apply to a text of more than 300 characters | the consumer receives the four pieces as they came, the opening released whole at the violating chunk; one stream call; exactly one WARNING record, from the gate — the whole-text closing check would have found nothing — its message carrying the persona id 7, the `HEDGE_SOFTENING` kind and the score 1.00 of the first chunk `总的来说`, and not carrying `总的来说`; no pending reminder |
| `test_retries_disabled_clean_opening_is_still_held_until_complete` | `COMPLIANCE_MAX_RETRIES=0`; the stream yields `今天`, `过得`, `怎么样`, `？`, `想你了` | the consumer receives `今天过得怎么样？` as one chunk, then `想你了`; one stream call; zero WARNING records — retries disabled does not turn the gate off |
| `test_disabled_guard_holds_nothing` | `COMPLIANCE_ENABLED=false`; the stream yields `作为`, `一个AI`, `，你好。` | the consumer receives the three chunks as three pieces; one stream call, its generator closed; zero WARNING records from `stream_reply`; `state.pending_compliance_nudge is False` |
| `test_opening_without_terminator_is_released_at_the_cap` | the stream yields `一` × 119, then `二` × 7, then `三` | nothing is delivered for the first 119 characters (one 119-character chunk); then `一` × 119 + `二` × 7 (126 characters) arrives as one chunk — the first chunk that takes the buffer to 120 characters or beyond is released whole, never truncated — then `三` |
| `test_short_violating_reply_without_sentence_end_is_retried` | threshold 1.0; first stream yields `抱`, `歉打扰了` (no sentence end, under the cap — the violation completes on its last chunk); second stream yields `来啦。` | the consumer receives `来啦。`; two stream calls; exactly one WARNING record, from the gate (`_stream_with_gate`), its message carrying the persona id 7, the `APOLOGY_OPENING` kind and the score 1.00 of `抱歉打扰了`, and not carrying `抱歉打扰了`; `state.pending_compliance_nudge is False` (a reply that never opened the gate is retried, not left as a reminder) |
| `test_clean_opening_with_violating_rest_leaves_a_reminder` | the stream yields `今天`, `忙完了。`, `作为`, `一个AI`, `我帮你` | the consumer receives all of it unchanged; one stream call; exactly one WARNING record whose origin function is `stream_reply`; its message carries the persona id 7, the `AI_DISCLAIMER` kind and the score 2.00 of `作为一个AI`, and carries neither `作为一个AI` nor `今天忙完了` — the closing warning names no reply text; `state.pending_compliance_nudge is True` |
| `test_closing_check_uses_the_configured_threshold` (added after the eleventh review) | threshold 1.0; an in-memory session whose persona id is 8; the stream yields `今天`, `忙完了。`, `总的来说`, `我再讲讲` — a clean opening, then a hedge that scores 1.0 and hits only because the configured threshold is 1.0 | `今天忙完了。` as one piece (the clean opening held until its sentence end), then `总的来说`, `我再讲讲` as they came; one stream call; exactly one WARNING record, from `stream_reply`, its message carrying the persona id 8, the `HEDGE_SOFTENING` kind and the score 1.00 of the whole text, and not carrying `总的来说`; `state.pending_compliance_nudge is True` |
| `test_cap_is_reached_at_exactly_120_characters` (added after the eleventh review) | the stream yields `一` × 119, `二`, `三` | `["一" * 119 + "二", "三"]` — the cap is 120, not 121 |
| `test_violation_after_a_clean_opening_with_retries_disabled_logs_once_and_leaves_no_reminder` | `COMPLIANCE_MAX_RETRIES=0`; the stream yields `今天`, `忙完了。`, `作为`, `一个AI`, `我帮你` — a clean opening, then a violation after the release | the consumer receives `今天忙完了。` as one piece, then `作为`, `一个AI`, `我帮你` as they came; one stream call; exactly one WARNING record, from the closing check (`stream_reply`) and none from the gate; `state.pending_compliance_nudge is False` — with retries disabled a closing hit logs and leaves nothing for the next turn |
| `test_retried_stream_is_not_checked_again` | first stream violates; second stream yields `作为`, `一个AI。` | the consumer receives the retried text; two stream calls in all; no WARNING record from `stream_reply`; `state.pending_compliance_nudge is False` |
| `test_pending_reminder_is_added_to_the_next_stream_once` | `state.pending_compliance_nudge = True`; the stream yields `来啦。` | the first stream call's last message is the reminder block — a system message; the flag is `False` afterwards; a second `stream_reply` on the same state makes a call whose last message is not a reminder block |
| `test_pending_reminder_is_not_duplicated_on_stream_retry` | `state.pending_compliance_nudge = True`; first stream yields `作为`, `一个AI`; second stream yields `来啦。` | the first stream call's messages contain the reminder block exactly once and end with it; the retry call's messages contain it exactly once and end with it; the flag is `False` afterwards |

`tests/unit/test_chat_compliance.py`:

| Case | Arrangement | Expected |
|---|---|---|
| `test_pending_reminder_is_added_to_the_next_reply_once` | `state.pending_compliance_nudge = True`; `reply` with a compliant scripted response | the `chat_by_role` call's last message is the reminder block; the flag is cleared; the next `reply` carries no block |
| `test_pending_reminder_is_not_duplicated_on_retry` | flag set; first scripted response violates, second is clean | the retry call's messages end with exactly one reminder block |
| `test_pending_reminder_reaches_the_tool_loop_first_attempt` | tools binding; flag set; first scripted response violates, second is clean | the tool loop's first `chat_by_role` call ends with the reminder block; the retry call's messages carry exactly one reminder block |
| the configured threshold and the request's shape (added after the tenth review) | the new case `test_reply_retries_when_the_configured_threshold_is_lowered` (`threshold=0.5`; a first response that scores 1.0; an in-memory session whose persona id is 8); the existing cases `test_reply_retries_once_with_nudge_and_bumped_temperature` and `test_pending_reminder_is_added_to_the_next_reply_once` | with the threshold lowered, two calls and the retry text is returned, and the unit's single warning carries the persona id 8, the `APOLOGY_OPENING` kind and the score 1.00 and does not carry `抱歉打扰了`; in `test_reply_retries_once_with_nudge_and_bumped_temperature` the retry call goes out under `ModelRole.CHAT` and the unit's single warning carries the persona id 7, the `AI_DISCLAIMER` kind and the score 2.00 and does not carry the reply text; the pending reminder is a system message |
| warning counts of the shared retry unit (added after the ninth review) | the existing cases `test_reply_retries_once_with_nudge_and_bumped_temperature`, `test_reply_detection_without_retry_when_max_retries_zero` and `test_tool_loop_retry_keeps_tool_evidence_without_tool_surface`; and `test_reply_guard_disabled_keeps_single_call` | the first three each observe exactly one WARNING record whose origin function is `chat_with_compliance_retry` — the unit logs each hit whether or not a retry follows; the disabled case observes none |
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
| `test_regenerate_retries_a_violating_candidate_once` | two candidates requested, on a fixture whose relationship facts derive intimacy level 3; every first response violates, every second is clean | four `chat_by_role` calls; the retry of each candidate ends with the reminder block and carries the bumped temperature; each retry's messages without their last element equal the first attempt's messages, and its `persona_id`, `purpose` and `intimacy_level` equal the first attempt's — both 3; each retry call goes out under `ModelRole.CHAT`; two WARNING records from `chat_with_compliance_retry`, one per violating candidate; two variants with the clean texts |
| `test_regenerate_with_retries_disabled_delivers_the_violating_candidate_and_logs_once_per_candidate` | `COMPLIANCE_MAX_RETRIES=0`; two candidates; every response violates | two variants whose content is the violating text; two calls; no call's last message is the reminder block; two WARNING records from `chat_with_compliance_retry` |
| `test_regenerate_guard_default_reads_the_environment` (added after the tenth review) | no `compliance_settings` passed; `monkeypatch.setenv("COMPLIANCE_MAX_RETRIES", "0")` before the service is built; one candidate; the first response violates | one call; the variant's content is the violating text; one WARNING record from `chat_with_compliance_retry` — the production endpoint passes no settings, so the environment is the only way to configure the swipe guard |
| `test_regenerate_guard_default_reads_the_enabled_switch_from_the_environment` (added after the eleventh review) | no `compliance_settings` passed; `COMPLIANCE_ENABLED=false` in the environment; one candidate; the first response violates | one call; the variant's content is the violating text; no WARNING record |
| `test_regenerate_guard_default_reads_the_threshold_and_bump_from_the_environment` (added after the eleventh review) | no `compliance_settings` passed; `COMPLIANCE_THRESHOLD=0.5` and `COMPLIANCE_TEMPERATURE_BUMP=0.4` in the environment; the first response `抱歉打扰了` scores 1.0 | two calls; the retry's temperature is 1.2 (the baseline 0.8 plus the configured 0.4); one WARNING record from `chat_with_compliance_retry`; the variant's content is the clean text |
| `test_regenerate_guard_is_enabled_by_default_when_settings_are_not_passed` | `SwipeService` constructed without `compliance_settings` (what the production endpoint does); one candidate; the first response violates, the second is clean | two calls; the second's last message is the reminder block; the variant's content is the clean text |
| `test_regenerate_keeps_a_clean_candidate_on_one_call` | clean responses | two calls, no reminder block in either |

`tests/unit/test_realtime_sentence.py`, `tests/unit/test_realtime_session_streaming.py` and every other case of `test_chat_service.py` / `test_chat_emotion.py`: unchanged and green.

### §3.3 Mutation matrix (observed by the main agent on the tree of `3576a01`, then reverted)

Every row runs the §3.1 command (159 cases); each run was made from a backup copy of the mutated file, and an empty `git status --short` was confirmed after every row. Fifty-four rows failed exactly the case named, one case each — rows 4, 5, 7, 10, 16, 17, 18, 19, 20, 21, 23, 27, 28, 34, 37, 40–52, 54, 55, 58, 63–68, 75 and 90–105; thirty-seven failed two cases — rows 3, 6, 8, 11, 12, 13, 15, 24, 25, 26, 30, 32, 33, 38, 53, 56, 57, 59, 60, 69–74, 76–83, 87, 88, 106 and 107; eight failed three — rows 9, 14, 29, 31, 36, 39, 85 and 89; rows 22, 61 and 86 four; rows 2 and 62 five; row 35 eight; row 84 ten; row 1 seventeen — one hundred and seven rows in all. Rows 40–43 remove the four terminators that were unpinned before the ninth review, in the order `?`, `；`, `;` and the newline; rows 84–88 remove the other five in the order of the constant — `。`, `！`, `？`, `!`, `…` — and row 89 the first closer; these six are controls, each already red before this slice's last rounds. The first observation ran on the tree of `30744fc` with sixteen rows; rows 17–21 were added after the first review named three surviving mutants and the main agent found two more; row 22 after the fourth review named a mutant that had survived since the first delivery; rows 23–25 after the fifth review named three release clauses no case pinned; rows 26–27 after the first session of the seventh review showed that a violating opening could leave no trace; rows 28–34 after the eighth review named three stated clauses that no case pinned; rows 35–52 after the ninth review named three more — the shared retry's warning, the swipe guard's default and the members of the sentence-boundary sets; rows 53–63 after the tenth review named six more surviving mutants; the main agent's own sweep — five mutants chosen from the slice's production lines, not every line — found two beyond them and confirmed three already red, and claimed more than it had run: the eleventh review found nine more survivors on those same lines, and the main agent three beyond them (rows 64–75). Rows 90–98 are the nine value mutants the thirteenth review named — the score replaced by the threshold where the two happen to be equal, the score replaced by a constant, the kinds replaced by a constant; each is red on the second case that now reads the same warning, pinned in `0b911a7`. Rows 99–102 replace the persona id by the constant `7`, once per warning: row 100 is red on a case that this round did not change (the gate's retry warning is read by a persisted session, whose id is 1), and rows 99, 101 and 102 are red since `865ac57`, which moved the second case of each of the other three warnings to a session whose id is 8 — before it both cases of each ran on sessions with the id 7, so the constant passed both — the main agent did not run those three rows on the earlier tree; the fourteenth review did, on an unpacked copy of it, and saw all 159 cases pass on each. Rows 103–105 are the three value mutants of the same shape that were left — the gate's retry warning's score replaced by the threshold, the gate's retries-disabled warning's kinds replaced by a constant and the closing warning's score replaced by the threshold — each red on a case that this round did not change. With rows 90–105 every warning has a row for each of four value mutants — the score replaced by the threshold or by a constant, the kinds replaced by a constant, the persona id replaced by a constant. Rows 106–107 delete the closing warning's kinds and score — the two deletion mutants of the warning fields that had no row; the twelve such rows are 73, 74, 76–83, 106 and 107. Rows 30, 35, 69–74, 76–83, 106 and 107 fail a second case since `0b911a7`: the one added for their warning; row 75, which sits between them, still fails the one case it always has.

| # | Mutation | Observed |
|---|---|---|
| 1 | the gate yields every chunk at once (buffering removed) | 17 failed: `test_violating_opening_closes_the_stream_and_retries_once`, `test_clean_opening_is_released_at_the_first_sentence`, `test_violating_opening_with_retries_disabled_is_delivered`, `test_retries_disabled_clean_opening_is_still_held_until_complete`, `test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches`, `test_violation_after_a_clean_opening_with_retries_disabled_logs_once_and_leaves_no_reminder`, `test_opening_without_terminator_is_released_at_the_cap`, `test_cap_is_reached_at_exactly_120_characters`, `test_closing_check_uses_the_configured_threshold`, `test_short_violating_reply_without_sentence_end_is_retried`, `test_retried_stream_is_not_checked_again`, `test_pending_reminder_is_not_duplicated_on_stream_retry`, `test_stream_reply_retries_a_violating_opening`, the two delivery-contract cases of `test_chat_service.py`, `test_chat_persistence.py::test_persistence_off_behavior_unchanged` and `test_chat_cli.py::test_cli_full_chat_flow_with_commands` |
| 2 | the gate never retries (a violating opening is delivered) | 5 failed: `test_violating_opening_closes_the_stream_and_retries_once`, `test_short_violating_reply_without_sentence_end_is_retried`, `test_retried_stream_is_not_checked_again`, `test_pending_reminder_is_not_duplicated_on_stream_retry`, `test_stream_reply_retries_a_violating_opening` |
| 3 | the retry stream carries no reminder block | 2 failed: `test_violating_opening_closes_the_stream_and_retries_once`, `test_pending_reminder_is_not_duplicated_on_stream_retry` |
| 4 | the retry stream passes `params=None` | `test_violating_opening_closes_the_stream_and_retries_once` |
| 5 | the gate does not close the first stream on a violation (its `aclose()` removed) | `test_violating_opening_closes_the_stream_and_retries_once` — the event order shows the first stream's generator closed after the retry call began. This row survived twice before it went red: when the closure evidence counted pulled chunks, and when it asserted a bare closed flag (§7) |
| 6 | the cap is ignored | 2 failed: `test_opening_without_terminator_is_released_at_the_cap`, `test_cap_is_reached_at_exactly_120_characters` |
| 7 | the disabled guard still gates | `test_disabled_guard_holds_nothing` |
| 8 | `max_retries=0` retries anyway | 2 failed: `test_violating_opening_with_retries_disabled_is_delivered`, `test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches` |
| 9 | the closing check is removed | 3 failed: `test_clean_opening_with_violating_rest_leaves_a_reminder`, `test_violation_after_a_clean_opening_with_retries_disabled_logs_once_and_leaves_no_reminder`, `test_closing_check_uses_the_configured_threshold` — all three count the closing check's warning; the retries-disabled opening case stopped counting it when the gate began to log a violating opening itself |
| 10 | the retried stream is checked again | `test_retried_stream_is_not_checked_again` |
| 11 | the gate does not consume the pending reminder for its first stream | 2 failed: `test_pending_reminder_is_added_to_the_next_stream_once`, `test_pending_reminder_is_not_duplicated_on_stream_retry` |
| 12 | `reply` does not consume the pending reminder | 2 failed: `test_pending_reminder_is_added_to_the_next_reply_once`, `test_pending_reminder_reaches_the_tool_loop_first_attempt` |
| 13 | `_apply_compliance_retry` receives the first-attempt messages instead of the base | 2 failed: `test_pending_reminder_is_not_duplicated_on_retry`, `test_pending_reminder_reaches_the_tool_loop_first_attempt` |
| 14 | swipe does not retry | 3 failed: `test_regenerate_retries_a_violating_candidate_once`, `test_regenerate_guard_is_enabled_by_default_when_settings_are_not_passed`, `test_regenerate_guard_default_reads_the_threshold_and_bump_from_the_environment` |
| 15 | `find_sentence_boundary` ignores closers | 2 failed: `test_boundary_skips_closers_and_repeated_terminators`, `test_every_closer_joins_the_sentence` — the splitter cases of `test_realtime_sentence.py` stay green, since `split_assistant_sentences` keeps its own closer handling and the accumulator cases feed no closer |
| 16 | `find_sentence_boundary` treats a pause mark as a boundary | `test_boundary_ignores_pause_marks` |
| 17 | the tool loop's first attempt does not carry the pending reminder | `test_pending_reminder_reaches_the_tool_loop_first_attempt` |
| 18 | the stream retry is built from the first attempt's messages (the reminder twice) | `test_pending_reminder_is_not_duplicated_on_stream_retry` |
| 19 | the closing check runs with the guard disabled | `test_disabled_guard_holds_nothing` |
| 20 | the retry stream drops its route input (`intimacy_level=None`) | `test_violating_opening_closes_the_stream_and_retries_once` — it survived once, when the case's session had no relationship summary and both levels were `None` (§7) |
| 21 | the wrapper does not close the gateway's stream | `test_violating_opening_closes_the_stream_and_retries_once` (the same event order) |
| 22 | with retries disabled the gate is bypassed entirely (the path of a disabled guard) | 4 failed: `test_violating_opening_with_retries_disabled_is_delivered` (the first increment's shape), `test_retries_disabled_clean_opening_is_still_held_until_complete`, `test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches`, `test_violation_after_a_clean_opening_with_retries_disabled_logs_once_and_leaves_no_reminder` — a mutant of this shape had survived since the first delivery; the fourth review found it |
| 23 | a clean release is truncated at the sentence end, dropping the tail of the chunk that crosses it | `test_clean_opening_is_released_at_the_first_sentence` |
| 24 | with retries disabled a violating buffer is held until the end of the stream instead of being released at the violating chunk | 2 failed: `test_violating_opening_with_retries_disabled_is_delivered`, `test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches` |
| 25 | with retries disabled the chunks after the release are gated again | the same two cases |
| 26 | the gate does not log a violating opening when retries are disabled (the log is left to the closing check) | 2 failed: `test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches` (no warning at all — the closing check cannot see the hedge rule on a long text) and `test_violating_opening_with_retries_disabled_is_delivered` (its one warning is missing) |
| 27 | the closing check runs although the opening was judged violating | `test_violating_opening_with_retries_disabled_is_delivered` (a second warning, from the closing check) |
| 28 | the closing check sets the one-shot reminder although retries are disabled | `test_violation_after_a_clean_opening_with_retries_disabled_logs_once_and_leaves_no_reminder` |
| 29 | the closing check does not log | 3 failed: `test_clean_opening_with_violating_rest_leaves_a_reminder`, `test_violation_after_a_clean_opening_with_retries_disabled_logs_once_and_leaves_no_reminder`, `test_closing_check_uses_the_configured_threshold` |
| 30 | the gate does not log when a retry starts | 2 failed: `test_violating_opening_closes_the_stream_and_retries_once`, `test_short_violating_reply_without_sentence_end_is_retried` |
| 31 | the shared retry is built on an empty base | 3 failed: `test_reply_retries_once_with_nudge_and_bumped_temperature`, `test_tool_loop_retry_keeps_tool_evidence_without_tool_surface`, `test_regenerate_retries_a_violating_candidate_once` |
| 32 | the shared retry sends another `persona_id` | 2 failed: `test_reply_retries_once_with_nudge_and_bumped_temperature`, `test_regenerate_retries_a_violating_candidate_once` |
| 33 | the shared retry sends another `purpose` | the same two cases |
| 34 | the shared retry drops the intimacy level | `test_regenerate_retries_a_violating_candidate_once` in the §3.1 command; the reply path's retry level is pinned by `test_chat_intimate_channel.py::test_compliance_retry_passes_intimacy_level`, outside the command |
| 35 | the shared retry unit does not log its hit | 8 failed: `test_reply_retries_once_with_nudge_and_bumped_temperature`, `test_reply_detection_without_retry_when_max_retries_zero`, `test_reply_retries_when_the_configured_threshold_is_lowered`, `test_tool_loop_retry_keeps_tool_evidence_without_tool_surface`, `test_regenerate_retries_a_violating_candidate_once`, `test_regenerate_with_retries_disabled_delivers_the_violating_candidate_and_logs_once_per_candidate`, `test_regenerate_guard_default_reads_the_environment`, `test_regenerate_guard_default_reads_the_threshold_and_bump_from_the_environment` |
| 36 | the shared retry unit returns before logging when retries are disabled | 3 failed: `test_reply_detection_without_retry_when_max_retries_zero`, `test_regenerate_with_retries_disabled_delivers_the_violating_candidate_and_logs_once_per_candidate`, `test_regenerate_guard_default_reads_the_environment` |
| 37 | `reply` bypasses the unit when retries are disabled | `test_reply_detection_without_retry_when_max_retries_zero` |
| 38 | the swipe surface calls the unit only when a retry is possible | 2 failed: `test_regenerate_with_retries_disabled_delivers_the_violating_candidate_and_logs_once_per_candidate`, `test_regenerate_guard_default_reads_the_environment` |
| 39 | the swipe guard's constructor default is a disabled guard | 3 failed: `test_regenerate_guard_is_enabled_by_default_when_settings_are_not_passed`, `test_regenerate_guard_default_reads_the_environment`, `test_regenerate_guard_default_reads_the_threshold_and_bump_from_the_environment` |
| 40 | `?` removed from the terminators | `test_every_terminator_forms_a_boundary` |
| 41 | `；` removed from the terminators | the same case |
| 42 | `;` removed from the terminators | the same case |
| 43 | the newline removed from the terminators | the same case |
| 44 | `’` removed from the closers | `test_every_closer_joins_the_sentence` |
| 45 | `」` removed from the closers | the same case |
| 46 | `』` removed from the closers | the same case |
| 47 | `）` removed from the closers | the same case |
| 48 | `)` removed from the closers | the same case |
| 49 | `】` removed from the closers | the same case |
| 50 | `》` removed from the closers | the same case |
| 51 | `〉` removed from the closers | the same case |
| 52 | `"` removed from the closers | the same case |
| 53 | the pending reminder is appended as a user message instead of a system message | 2 failed: `test_pending_reminder_is_added_to_the_next_stream_once`, `test_pending_reminder_is_added_to_the_next_reply_once` |
| 54 | the stream request goes out under another role | `test_violating_opening_closes_the_stream_and_retries_once` |
| 55 | the cap release is cut at 120 characters and the rest dropped | `test_opening_without_terminator_is_released_at_the_cap` |
| 56 | the shared retry unit ignores the configured threshold | 2 failed: `test_reply_retries_when_the_configured_threshold_is_lowered`, `test_regenerate_guard_default_reads_the_threshold_and_bump_from_the_environment` |
| 57 | the retry request goes out under another role | 2 failed: `test_reply_retries_once_with_nudge_and_bumped_temperature`, `test_regenerate_retries_a_violating_candidate_once` |
| 58 | the boundary lookup returns the last sentence end | `test_boundary_returns_index_after_first_terminator` |
| 59 | the swipe guard's constructor default ignores the environment | 2 failed: `test_regenerate_guard_default_reads_the_environment`, `test_regenerate_guard_default_reads_the_enabled_switch_from_the_environment` |
| 60 | the pending-reminder flag defaults to set | 2 failed: `test_clean_opening_is_released_at_the_first_sentence`, `test_reply_retries_once_with_nudge_and_bumped_temperature` |
| 61 | `reply` hands the shared unit a fresh default configuration instead of its own | 4 failed: `test_reply_guard_disabled_keeps_single_call`, `test_reply_detection_without_retry_when_max_retries_zero`, `test_reply_retry_uses_configured_bump`, `test_reply_retries_when_the_configured_threshold_is_lowered` |
| 62 | the chunks after a release pass through the gate again | 5 failed: `test_violating_opening_with_retries_disabled_is_delivered`, `test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches`, `test_clean_opening_with_violating_rest_leaves_a_reminder`, `test_closing_check_uses_the_configured_threshold`, `test_violation_after_a_clean_opening_with_retries_disabled_logs_once_and_leaves_no_reminder` |
| 63 | the cap release is cut at 120 characters and the rest held until the end of the stream | `test_opening_without_terminator_is_released_at_the_cap` |
| 64 | the swipe guard's constructor default hardcodes the enabled switch | `test_regenerate_guard_default_reads_the_enabled_switch_from_the_environment` |
| 65 | the swipe guard's constructor default hardcodes the threshold | `test_regenerate_guard_default_reads_the_threshold_and_bump_from_the_environment` |
| 66 | the swipe guard's constructor default hardcodes the temperature bump | the same case |
| 67 | the closing check ignores the configured threshold | `test_closing_check_uses_the_configured_threshold` |
| 68 | the cap is 121 instead of 120 | `test_cap_is_reached_at_exactly_120_characters` |
| 69 | the shared retry unit's warning carries the reply text | 2 failed: `test_reply_retries_once_with_nudge_and_bumped_temperature`, `test_reply_retries_when_the_configured_threshold_is_lowered` |
| 70 | the gate's retry warning carries the reply text | 2 failed: `test_violating_opening_closes_the_stream_and_retries_once`, `test_short_violating_reply_without_sentence_end_is_retried` |
| 71 | the gate's retries-disabled warning carries the reply text | 2 failed: `test_violating_opening_with_retries_disabled_is_delivered`, `test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches` |
| 72 | the closing warning carries the reply text | 2 failed: `test_clean_opening_with_violating_rest_leaves_a_reminder`, `test_closing_check_uses_the_configured_threshold` |
| 73 | the shared retry unit's warning carries no persona id | 2 failed: `test_reply_retries_once_with_nudge_and_bumped_temperature`, `test_reply_retries_when_the_configured_threshold_is_lowered` |
| 74 | the shared retry unit's warning carries no rule kinds | the same two cases |
| 75 | the retry stream's temperature bump is hardcoded instead of configured | `test_violating_opening_closes_the_stream_and_retries_once` |
| 76 | the shared retry unit's warning carries no score | 2 failed: `test_reply_retries_once_with_nudge_and_bumped_temperature`, `test_reply_retries_when_the_configured_threshold_is_lowered` |
| 77 | the gate's retry warning carries no persona id | 2 failed: `test_violating_opening_closes_the_stream_and_retries_once`, `test_short_violating_reply_without_sentence_end_is_retried` |
| 78 | the gate's retry warning carries no rule kinds | the same two cases |
| 79 | the gate's retry warning carries no score | the same two cases |
| 80 | the gate's retries-disabled warning carries no persona id | 2 failed: `test_violating_opening_with_retries_disabled_is_delivered`, `test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches` |
| 81 | the gate's retries-disabled warning carries no rule kinds | the same two cases |
| 82 | the gate's retries-disabled warning carries no score | the same two cases |
| 83 | the closing warning carries no persona id | 2 failed: `test_clean_opening_with_violating_rest_leaves_a_reminder`, `test_closing_check_uses_the_configured_threshold` |
| 84 | `。` removed from the terminators (a control) | 10 failed: `test_boundary_returns_index_after_first_terminator`, `test_every_terminator_forms_a_boundary`, `test_every_closer_joins_the_sentence`, `test_clean_opening_with_violating_rest_leaves_a_reminder`, `test_closing_check_uses_the_configured_threshold`, `test_violation_after_a_clean_opening_with_retries_disabled_logs_once_and_leaves_no_reminder`, `test_split_on_sentence_terminators_keeps_punctuation`, `test_accumulator_emits_sentences_across_deltas` and the two barge-in cases of `test_realtime_session_streaming.py` |
| 85 | `！` removed from the terminators (a control) | 3 failed: `test_boundary_skips_closers_and_repeated_terminators`, `test_every_terminator_forms_a_boundary`, `test_split_handles_newline_and_repeated_terminators` |
| 86 | `？` removed from the terminators (a control) | 4 failed: `test_every_terminator_forms_a_boundary`, `test_clean_opening_is_released_at_the_first_sentence`, `test_retries_disabled_clean_opening_is_still_held_until_complete`, `test_accumulator_emits_sentences_across_deltas` |
| 87 | `!` removed from the terminators (a control) | 2 failed: `test_every_terminator_forms_a_boundary`, `test_split_drops_blank_fragments_and_keeps_unicode` |
| 88 | `…` removed from the terminators (a control) | 2 failed: `test_every_terminator_forms_a_boundary`, `test_split_handles_newline_and_repeated_terminators` |
| 89 | `”` removed from the closers (a control) | 3 failed: `test_boundary_skips_closers_and_repeated_terminators`, `test_every_closer_joins_the_sentence`, `test_split_on_sentence_terminators_keeps_punctuation` |
| 90 | the shared retry unit's warning carries the threshold instead of the score | `test_reply_retries_when_the_configured_threshold_is_lowered` — its hit scores 1.00 where the threshold is 0.5; in the other case of that warning the two are equal (2.00 at the default threshold), so the same mutant passes there |
| 91 | the gate's retries-disabled warning carries the threshold instead of the score | `test_violating_opening_with_retries_disabled_is_delivered` — its hit scores 2.00 at the threshold 1.0; in the other case of that warning the two are equal (1.00) |
| 92 | the shared retry unit's warning carries the constant 2.0 instead of the score | `test_reply_retries_when_the_configured_threshold_is_lowered` — its hit scores 1.00; the other case of that warning scores 2.00, the constant |
| 93 | the gate's retry warning carries the constant 2.0 instead of the score | `test_short_violating_reply_without_sentence_end_is_retried` — its hit scores 1.00; the other case of that warning scores 2.00, the constant |
| 94 | the gate's retries-disabled warning carries the constant 1.0 instead of the score | `test_violating_opening_with_retries_disabled_is_delivered` — its hit scores 2.00; the other case of that warning scores 1.00, the constant |
| 95 | the closing warning carries the constant 2.0 instead of the score | `test_closing_check_uses_the_configured_threshold` — its hit scores 1.00; the other case of that warning scores 2.00, the constant |
| 96 | the shared retry unit's warning carries the constant kinds `['ai_disclaimer']` | `test_reply_retries_when_the_configured_threshold_is_lowered` — its hit's kind is `APOLOGY_OPENING`; the other case of that warning hits `AI_DISCLAIMER`, the constant |
| 97 | the gate's retry warning carries the constant kinds `['ai_disclaimer']` | `test_short_violating_reply_without_sentence_end_is_retried` — its hit's kind is `APOLOGY_OPENING`; the other case of that warning hits `AI_DISCLAIMER`, the constant |
| 98 | the closing warning carries the constant kinds `['ai_disclaimer']` | `test_closing_check_uses_the_configured_threshold` — its hit's kind is `HEDGE_SOFTENING`; the other case of that warning hits `AI_DISCLAIMER`, the constant |
| 99 | the shared retry unit's warning carries the constant persona id `7` | `test_reply_retries_when_the_configured_threshold_is_lowered` — its session's id is 8; the other case of that warning runs on the id 7, the constant |
| 100 | the gate's retry warning carries the constant persona id `7` | `test_violating_opening_closes_the_stream_and_retries_once` — its session's id is 1; the other case of that warning runs on the id 7, the constant |
| 101 | the gate's retries-disabled warning carries the constant persona id `7` | `test_violating_opening_with_retries_disabled_is_delivered` — its session's id is 8; the other case of that warning runs on the id 7, the constant |
| 102 | the closing warning carries the constant persona id `7` | `test_closing_check_uses_the_configured_threshold` — its session's id is 8; the other case of that warning runs on the id 7, the constant |
| 103 | the gate's retry warning carries the threshold instead of the score | `test_violating_opening_closes_the_stream_and_retries_once` — its hit scores 2.00 at the threshold 1.0; in the other case of that warning the two are equal (1.00) |
| 104 | the gate's retries-disabled warning carries the constant kinds `['ai_disclaimer']` | `test_opening_violation_is_logged_even_when_the_full_text_no_longer_matches` — its hit's kind is `HEDGE_SOFTENING`; the other case of that warning hits `AI_DISCLAIMER`, the constant |
| 105 | the closing warning carries the threshold instead of the score | `test_clean_opening_with_violating_rest_leaves_a_reminder` — its hit scores 2.00 at the threshold 1.0; in the other case of that warning the two are equal (1.00) |
| 106 | the closing warning carries no rule kinds | 2 failed: `test_clean_opening_with_violating_rest_leaves_a_reminder`, `test_closing_check_uses_the_configured_threshold` |
| 107 | the closing warning carries no score | the same two cases |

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

Acceptance narrative for the LEDGER: "The streaming reply is judged on its opening before anything reaches the consumer and, with retries enabled, regenerated once on a violation — with retries disabled the violating buffer is delivered and one warning is logged; a violation later in the stream leaves a one-shot reminder on the next turn when retries are enabled, and one logged warning otherwise; the swipe surface runs the same guard; `reply` and the swipe surface share one retry implementation, the stream gate carries its own retry with the same semantics, and the stream gate and the voice splitter share one sentence-boundary rule."

---

## §5 Risks and mitigations

1. **First-token latency.** For a clean opening the first delta now waits for the first sentence or until the buffer reaches 120 characters — the buffer is released whole at the first chunk that takes it to 120 or beyond (nothing is truncated); a reply without a sentence end arrives as one piece at the end. (A violating opening with retries disabled is released at the violating chunk instead.) Accepted by the user's choice; the realtime session already buffers whole sentences for TTS, so its audio timing changes only by the detection cost (a few regex searches).
2. **A violating opening costs a second stream.** The same cost as `reply`'s retry; bounded to one. The abandoned first stream's token usage is not recorded — an existing documented decision of the LLM gateway (`docs/backend/llm.md`), stated in `chat.md`.
3. **The closing reminder lives on the session state object only.** It is not persisted with the session and is lost when the process ends or when the session is resumed from storage. Both consumers that stream — the realtime session and the CLI's read-eval-print loop — keep one state object across turns, so their next turn consumes it. Stated in `chat.md`. (The first version of this item said the CLI process ends with the stream; that was wrong.)
4. **A retry stream that is empty raises `LLM_CALL_FAILED`.** The same as an empty first stream today.
5. **The swipe retry doubles the gateway calls when every candidate violates.** Bounded by `count ≤ 8`; the non-stream retry has had the same shape since the guard exists.
6. **Moving the boundary rule touches the voice splitter.** Its existing cases and the streaming session cases are in the targeted command.
7. **The gateway's stream is closed by the wrapper.** The first delivery closed only the service's wrapper generator and left the gateway's own generator (annotated `AsyncIterator` in `gateway.py`) to the interpreter's finalizer hook; the first review judged that acceptable, but after the closure test was restructured nothing pinned the gate's `aclose()` any more (matrix row 5 stayed green with the call removed). The wrapper now closes the gateway's `stream_by_role` generator itself through `inspect.isasyncgen` — deterministic, without widening the gateway's annotation — and the fake gateway's event log proves it: the first stream's closure precedes the retry call (§1.3, §3.2). What the close releases is that generator object and nothing below it — the gateway's lower layers and the HTTP response are still collected by the finalizer hook, two loop iterations sooner than without the `finally` (the second review measured it; the first version of this item claimed an immediate release). Widening the gateway's annotation to `AsyncGenerator` would let the compiler vouch for what `isasyncgen` checks at runtime; it was not done because it changes the gateway and client contracts outside this slice.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new test is `async def`; no sleep-and-hope; scripted gateways yield exactly what a case specifies.
- **1.5 / 15.x**: Google-style Chinese docstrings; no metadata in comments (no date, no slice or ledger identifier, no review reference); read the whole docstring or comment block before editing it; no mechanical replacement.
- **16**: evidence files stay in `docs/evidence/` (git-ignored); nothing there is created by the implementer.
- **No new source file beyond the two named**; both are registered in `red_manifest.toml` as §1.4 specifies.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `gates`, `red-probe --gate`, or any gate other than the named commands — the main agent does that.
- **Whitelist (edit only these)**: `backend/src/packages/harness/chat/sentence_boundary.py` (new), `backend/src/packages/harness/chat/compliance_retry.py` (new), `backend/src/packages/harness/voice/realtime_sentence.py`, `backend/src/packages/harness/chat/chat_models.py`, `backend/src/packages/harness/chat/service.py`, `backend/src/packages/harness/chat/swipe.py`, `backend/src/packages/harness/chat/cli.py` (comments only — added when the fifth review found its three comments made untrue by the slice), `backend/src/packages/harness/chat/compliance_models.py` (one docstring line — added when the ninth review recorded that it called every hit a retry), `backend/red_manifest.toml`, `backend/src/tests/unit/test_sentence_boundary.py` (new), `backend/src/tests/unit/test_chat_stream_gate.py` (new), `backend/src/tests/unit/test_chat_compliance.py`, `backend/src/tests/unit/test_chat_service.py`, `backend/src/tests/unit/test_chat_persistence.py`, `backend/src/tests/unit/test_chat_swipe.py`, `backend/src/tests/unit/test_chat_cli.py`, `docs/backend/chat.md`, `docs/backend/realtime-voice.md`, `docs/backend/README.md`.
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

#### Oracle review, round 1 — `bdf1952..12a8e34` (42 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 2 P2, 10 P3 — the tree could not be shipped as it was. The reviewer re-ran the targeted suite, the full suite twice, lint, typecheck, the red-probe gate and its eleven sub-gates; re-observed six matrix rows with a clean tree after each; traced the gate on the event loop for eleven scenarios (clean opening; violating opening with retries enabled and disabled; guard disabled; a stream that ends before the gate opens; a reply without a sentence end; a consumer that breaks off and one that is cancelled; a violation after a clean opening; a pending reminder; an empty retry stream; the realtime session) and found nothing retracted or duplicated anywhere; brute-forced the monotonicity argument over 48,407 prefixes (no counter-example among the Chinese rules; the two classes it did find — an English rule's trailing `\b` and an NFKC sequence completed across chunks — can only cause one extra retry, never a missed violation); confirmed that every swipe candidate passes the guard and that the four changed delivery assertions are the whole fallout (3895 passed, 0 failed); confirmed that the abandoned gateway stream is closed by the interpreter's finalizer hook about five loop iterations later, judged that acceptable for this slice (not a P1), and confirmed both probes turn their tests red.

| Finding | What it was | Disposition |
|---|---|---|
| P2 | A stream retry carried the role reminder twice when the session had a pending reminder: `stream_reply` passed the first attempt's messages (reminder included) as the gate's composition, and the gate appended its own reminder; the docstring claimed the opposite and no case covered it | Fixed: the gate consumes the pending reminder itself for its first stream and builds its retry from the untouched composition; the case `test_pending_reminder_is_not_duplicated_on_stream_retry` added (§1.3, §3.2) |
| P2 | Six statements said the three surfaces share one retry implementation — untrue, since the stream gate carries its own stream-shaped retry; the sentence had been prescribed by this book's §1.5 | Fixed in the six places and in this book (§1.5, §4) |
| P3 | The retries-disabled branch (deliver, log once, no reminder) was missing from two docstrings and three doc passages; two comments disagreed with the per-chunk judgment | Fixed |
| P3 | `chat.md` called the cap release a "truncated segment" — the buffer is released whole, never truncated | Fixed |
| P3 | Documentation drift: one sentence still said the stream does not retry; the test index lacked the two new files and the new cases; `harness/chat` coverage stated as 99.4 % against a measured 96.5 % | Fixed |
| P3 | The reminder's lifetime (state object only, not persisted, lost on process end or resume; the CLI loop keeps its state across turns) was promised by this book and missing from `chat.md`; the book's own claim that the CLI process ends with the stream was wrong | Fixed in `chat.md` and in this book (§5.3) |
| P3 | The closure assertion counted through an instance-level replacement of a private method, with two writers, and proved less than it claimed; its comment blamed the whitelist | Fixed: the fake gateway counts the chunks pulled per call; the first stream is asserted to have had two of three pulled |
| P3 | Three surviving mutants: the tool loop's first attempt not carrying the reminder; the closing check running with the guard disabled; the retry stream's route inputs unasserted | Three cases added (§3.2); rows 17, 19 and 20 of §3.3 |
| P3 | One case's name promised a judgment at the end of the stream while its arrangement closed the stream at its first chunk | Rearranged and renamed (§3.2) |
| P3 | The retry unit's docstring narrated its provenance | Fixed |
| P3 | The abandoned first stream's usage is never recorded — an existing documented gateway decision — but `chat.md` did not say so | One sentence added |
| P3 | Three line references of this book were off by a few lines; the review brief's assertion-count delta was wrong (10565 → 10627) | Fixed here |

**The main agent's verification of the fix round found two more gaps.** The mutation matrix was extended for the three surviving mutants and the double reminder. Two of the three went red on their case at once. The third — the retry stream dropping its route input — stayed green: the new equality assertion compared two `None` levels, since the case's session had no relationship summary; the case now runs on a persisted session with a scripted facts reader that derives level 2 and asserts both calls carry it. And row 5 ("the first stream is not closed") started to survive: the restructured closure evidence counts pulled chunks, which does not depend on `aclose()`. The wrapper now closes the gateway's own generator in a `finally` (through `inspect.isasyncgen`, a type guard — no widening of the gateway's annotation). A first attempt to prove it with a per-call "closed" flag did not bite either — without the gate's close call the interpreter's finalizer hook closes the stream during one of `stream_reply`'s later awaits, and the flag is true by the time the case asserts it — so the fake gateway logs call starts and closures in order, and the retry case asserts that the first stream's closure precedes the retry call (rows 5 and 21 of §3.3).

#### Oracle review, round 2 — `12a8e34..656f08a` (47 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 1 P2, 4 P3 — in the reviewer's words: the logic, the tests and the gates all hold; one production comment misstates the mechanism, and four wording leftovers remain. The reviewer re-ran the targeted suite (146 passed), the full suite (3897), lint, typecheck and the red-probe gate; recomputed coverage (96.5 % / 93.1 %, 24 groups); re-observed rows 5, 11, 17, 18, 19, 20 and 21 with sha256 restores and an empty tree after each, every row failing for the stated reason (rows 5 and 21: the event order `[call0, call1, closed1, closed0]`); judged the event-order proof deterministic — no suspension point lies between the gate's `aclose()` and the retry call; probed the `finally` close on five event-loop scenarios (a stream read to exhaustion; the gate's close; a consumer's break; a cancellation inside the chain and one outside it; the realtime session's stale-turn return) and found no hang, no swallowed cancellation and no ignored `GeneratorExit`; judged `inspect.isasyncgen` acceptable for this slice — a widened `AsyncGenerator` annotation on the gateway would be the truth but changes contracts outside the slice, while `isasyncgen` silently skips a non-generator iterator; and judged the persisted-session fixture honest and in the codebase's existing shape. All twelve round-1 dispositions were confirmed.

| Finding | What it was | Disposition |
|---|---|---|
| P2 | The comment and the docstring above the `finally` said closing the wrapper "immediately releases the underlying response". A probe on the real gateway chain showed that the close is synchronous only for `stream_by_role`'s generator object; `_stream_for_entry`, `LlmHttpClient.stream` and the HTTP response are bare `async for` layers that the finalizer hook collects two loop iterations later. The `finally` saves one hop of that chain; the sentence "without it the stream stays open for as long as the retry runs" was untrue | Fixed in `service.py` (docstring and comment) and in this book (§1.3, §5.7) |
| P3 | A case docstring said its assertion runs "before the event loop iterates further", although 167 persistence awaits run before the case body returns | Fixed: what holds is that no suspension point lies between the close and the retry call |
| P3 | Leftovers in this book: §5.7 still named the `closed` flag as the proof; the §1.5 prescriptions for the heading, the cap wording and one line number were stale; the §1.3 code block carried the old annotation; contract point 3 spoke of a second judgment at the end of the stream; Summary 5 and §0.1 kept the old "three surfaces" framing | Fixed |
| P3 | The §4 narrative said all three surfaces use the sentence-boundary rule; only the stream gate and the voice splitter do | Fixed |
| P3 | The gate's docstring described one judgment at the boundary or the cap; the code judges after every chunk, and with retries disabled releases the buffer at the chunk that violated | Fixed |

The commit message of `5b336d8` repeats the overstated claim; a commit message cannot be corrected without rewriting history, and the tree's comment is the truth.

#### Oracle review, round 3 — `656f08a..aa54a14` (23 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 3 P3 — wording only; the logic, the tests and the gates raised nothing new. The reviewer confirmed all five round-2 dispositions; re-measured the real gateway chain (with the `finally` the finalizer hook never touches `stream_by_role`; without it the HTTP response closes two loop iterations later — "one hop saved, two iterations" holds); confirmed that no suspension point lies between the close and the retry call, that the three release rules match the code, that the gateway's three layers are bare `async for` chains and that the HTTP response is closed by the client's `except BaseException` branch when the hook closes the stream; re-ran lint, typecheck and the targeted suite (146 passed).

| Finding | What it was | Disposition |
|---|---|---|
| P3 | Statements of the form "nothing is delivered before the first sentence" were unconditional in `service.py` — the `stream_reply` docstring's `Yields`, the module docstring and the gate docstring — although with retries disabled a violating buffer is released at the chunk that violated it (the reviewer's probe delivered `抱歉打扰了` as the first increment) | Fixed: `Yields` lists the four release points; the other two carry the qualifier |
| P3 | The same unconditional form in `chat.md` (three places), `realtime-voice.md` (two), `README.md:19` and this book's §1.5 prescriptions for those sentences | Fixed: `chat.md`「流式边界」states the full table of release points, the other places qualify or point to it, and §1.5 prescribes the corrected sentences |
| P3 | The cap case of §3.2 said "the first 119 chunks"; the script is one 119-character chunk | Fixed |

The reviewer's conditions for documentation that closes the slice after a pass: only the LEDGER slice record and its mitigation row and this book's record of the passing round may change; rounds and verdicts are copied as the reviewer wrote them, this FAIL included; the mechanism sentence is synonymous with the wrapper's docstring; the evidence hash is recomputed on the passing tree and its commit named; any other change to `backend/src`, `frontend/`, `docs/backend` or this book means another review.

#### Oracle review, round 4 — `aa54a14..46d2b76` (16 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 3 P3 — two imprecise doc sentences and one contract no case pinned; nothing new on the logic or the gates. The reviewer confirmed the round-3 dispositions, verified against the code that a buffer not judged violating is released only at a sentence end, the cap or the end of the first stream, confirmed that the task book's other changes match the code (including "one warning is logged", which its probe counted), that every quotation of earlier wording is marked as superseded, that the code carries no process metadata, and that 146 = 118 + 9 + 19; re-ran lint, typecheck and the targeted suite.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | Two doc sentences (and this book's prescriptions for them) said the violating chunk is released at once; what is released is the whole buffer up to the violating chunk, as one first increment (the reviewer's probe: `作为一个AI。`, `后面`, `还有。`) | Fixed in `chat.md` (two places) and in the §1.5 prescriptions, which are now quoted verbatim from the tree |
| P3 | `README.md:19` said a clean opening is released at the first sentence, without the cap | Fixed |
| P3 | The retries-disabled branch of the gate's contract was not pinned: its case asserted only the joined text, and a mutant that sends `max_retries < 1` down the disabled-guard path kept 146 cases green — it had survived since the first delivery and none of the 21 rows covered it | The case asserts the piece's shape (the whole buffer as one increment); a second case pins that a clean opening is still held until complete with retries disabled; matrix row 22 added (`aa8fc03`) |

#### Oracle review, round 5 — `46d2b76..861f830` (31 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 4 P3 — the logic and the gates raised nothing new; all four were leftovers of forms earlier rounds had already named. The reviewer re-ran the targeted suite (147 passed), lint, typecheck and the red-probe gate; re-observed rows 22, 8 and 1 with sha256 restores and an empty tree after each; confirmed that both new cases fail for the right reason and that "zero warnings" matches the code path (the gate's only warning sits in the retry branch; the closing check logs only on a hit); confirmed 147 = 118 + 3 + 2 + 4 + 11 + 9, the §1.5 quotations, the signatures of §1.1/§1.2/§1.4 and that the code and `docs/backend` carry no process metadata.

| Finding | What it was | Disposition |
|---|---|---|
| P3, part 1 | Two release clauses were pinned by no case: every clean script put its sentence end at a chunk's end, and the only retries-disabled violating script ended with the violating chunk. Three mutants survived — a clean release truncated at the sentence end; a retries-disabled violating buffer held until the end of the stream; the chunks after a retries-disabled release gated again | The clean-opening case's second chunk now crosses the sentence end; the retries-disabled case continues with two more chunks; rows 23–25 of §3.3 |
| P3, part 2 | "The first increment is the complete first sentence" is untrue for a chunk that crosses the sentence end — the whole buffer up to that chunk is released, its tail included | Fixed in `service.py`, `chat.md` (two places), the case's docstring and this book's §1.5 and §3.2 |
| P3 | Statements that still described the stream at the old granularity: the chain-order diagram of `chat.md`; three comments of `chat/cli.py` — outside the slice's whitelist and made untrue by the slice; the docstring of `RecordingOutput`; and a sentence whose subject had become the stream retry although the stream path runs no output protocol | Fixed; `cli.py` added to the whitelist (§6); prescribed by §1.5 item 4 |
| P3 | Drift around the retries-disabled branch: the test module's coverage list and the `chat.md` test index named ten and nine entries for eleven cases, labelled the configuration "直通" — the very reading the new case refutes — and one entry was split across lines; the `pending_compliance_nudge` description said the flag is set on a closing hit, unconditionally | Fixed |
| P3 | Three inconsistencies of this book: the new-case count summed to nineteen (there are eleven gate cases); §3.3's introduction enumerated twenty of twenty-two rows; contract point 6 was unconditional | Fixed |

After this round's fixes the measured line coverage of `harness/chat` is 96.4 % (two case scripts changed); `chat.md` states the new value.

#### Oracle review, round 6 — `861f830..0f6eaf8` (14 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 3 P3 — wording only; nothing new on the logic, the tests or the gates. The reviewer re-ran the targeted suite (147 passed), lint, typecheck and the red-probe gate; re-observed rows 23, 24 and 25 with sha256 restores and an empty tree after each, every row failing on its `pieces` assertion (row 23 lost the tail `想`, row 24 held the buffer to the end of the stream, row 25 gated the later chunks again), and added a mutant of its own — release at the second chunk regardless of a sentence end — which stays green on the clean-opening case alone but goes red on `test_retries_disabled_clean_opening_is_still_held_until_complete` and the two delivery-contract cases, so that case's name holds in the suite as a whole; confirmed that the test module's coverage list names eleven cases in file order, that the `chat.md` index names every case, that the flag's description carries its condition, that the §1.5 prescriptions are in the tree verbatim, and that the slice's added lines carry no process metadata.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The first paragraph of the `stream_reply` docstring still defined the first segment as "the first complete sentence" — the form the fifth review had corrected elsewhere, and at odds with the same docstring's `Yields`; with a chunk crossing the sentence end the first segment is the whole buffer up to that chunk | Fixed |
| P3 | Two sentences written by the fifth-round fix said the first segment is held before it is complete, without "that is not judged violating" | Fixed in `cli.py` and in the chain-order diagram of `chat.md`; the §1.5 item that prescribes them carries the qualifier |
| P3 | In this book: the Summary and the §4 narrative stated the closing reminder without "with retries enabled"; the sentence after contract point 6 said "a violation there is a retry" unconditionally; the round-5 record's verdict said four findings above a five-row table | Fixed |

The conditions for the closing documentation remain those of rounds 3–5; the reviewer asked that the LEDGER use the corrected §4 narrative.

#### The first session of the seventh review ended without a report

The reviewer's session stopped after a tool call and delivered no verdict; the working tree was untouched (HEAD `d724591`, an empty `git status --short`). Its probe directory held one script, which asked: with retries disabled, is exactly one warning always logged? The main agent ran it. Three of its five scenarios logged no warning at all: an opening that violates on the hedge rule — `总的来说需要说明的是`, `抱歉，不过其实`, `有什么可以帮你，不过其实` — followed by 320 characters. The hedge rule applies only to texts of at most 300 characters, so the gate saw the violation and released the buffer at the hit, and the closing check over the whole text found nothing. The book and the docs had promised one logged warning. Disposition: the gate logs a violating opening at the hit with retries disabled and marks the outcome, and the closing check skips a stream whose opening was already logged (§1.3, §3.2, rows 26–27 of §3.3).

#### Oracle review, round 7 — `0f6eaf8..5d9f467` (the first session ended without a report; the rerun took 16 minutes; read-only)

Verdict of the rerun **FAIL**: 0 P0, 0 P1, 0 P2, 4 P3 — all wording; the behaviour, the tests and the gates raised nothing. The reviewer ran the predecessor's probe on both trees (five scenarios with one warning each on `5d9f467`; none for three of them on `0f6eaf8`) and seventeen scenarios of its own — a violating opening with retries enabled and with retries disabled; a clean opening with a later violation under both settings; the guard disabled; a retried stream that is itself violating; a stream that ends before the gate opens (three shapes); a consumer that breaks off (two shapes); an empty retry stream; a clean stream — and found exactly one warning for every violating stream, carrying the score and kinds of the signal detected at the hit; judged the skip condition keyed on the right object (`_stream_with_gate` is called once, with the same outcome) and judged it acceptable that a later violation of another kind is not logged again once the opening was logged (under the same setting `reply` also logs once); re-observed rows 26, 27, 8, 24 and 25 with the results recorded in §3.3; confirmed 148 = 118 + 9 + 4 + 12 + 3 + 2, the helper's default behaviour for the unchanged cases, and that the added lines carry no metadata.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The rewrite of the fix dropped one cell of the truth: with retries disabled, a clean opening and a violation after the release, the closing check logs one line and leaves no reminder. The module docstring and two passages of `chat.md` had narrowed the `MAX_RETRIES=0` clause to a violating opening; `realtime-voice.md` still said a closing hit always leaves a reminder | Fixed in the four places (`3122776`); both outcomes are stated |
| P3 | The gate docstring's sentence about a stream that ends before the gate opened still said "a hit is a retry", unconditionally — the twin in code of the sixth review's third finding | Fixed |
| P3 | In this book, §1.3 still described the outcome model with one field, and §3.3's row 9 still attributed the retries-disabled log to the closing check | Fixed |
| P3 | The flag's description said "the opening was judged violated" as its setting condition; it is set only when a hit meets disabled retries | Fixed |

The conditions for the closing documentation remain those of rounds 3–6; this FAIL is to be copied as written.

#### Oracle review, round 8 — `5d9f467..96200de` (36 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 3 P3 — one class only: clauses that the book and the docs state and no case pins. The behaviour is right (thirteen probe scenarios pass) and the four round-7 dispositions hold in the docs, the task book and the code; six in-memory mutants stayed green under the §3.1 command (and under a wider selection of 902 cases), while six control mutants turned red as expected. The reviewer confirmed that the example env template holds the four compliance keys, that §1.5's prescriptions match the tree verbatim, and that no logic changed since `fa9acab`.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The closing check's "with retries disabled it logs one warning and leaves no reminder" is pinned by no case: `if reminders_enabled:` mutated to `if True:` kept 148 passed, since no case streams a clean opening followed by a violation with `max_retries=0`. It is the cell the seventh review restored to the docs; before `fa9acab` the retries-disabled opening case pinned it incidentally, and row 9 of §3.3 dropping from two failures to one was the sign | Fixed (`2882171`): the case `test_violation_after_a_clean_opening_with_retries_disabled_logs_once_and_leaves_no_reminder`, with `COMPLIANCE_MAX_RETRIES=0` and the stream `今天` / `忙完了。` / `作为` / `一个AI` / `我帮你`, asserts the pieces as they came, one stream call, exactly one WARNING from `stream_reply` and no reminder; rows 28 and 29 of §3.3 for the mutants |
| P3 | The gate's warning at the moment the retry starts is pinned by no case: deleting the call kept 148 passed — none of the three retry cases collects the gate's warnings | Fixed (`2882171`): `test_violating_opening_closes_the_stream_and_retries_once` captures both origins and asserts `["_stream_with_gate"]`; row 30 of §3.3 |
| P3 | The shape of the swipe retry request is pinned by no case: replacing the retry's base messages with `[]`, its `persona_id` with `"0"`, its `purpose` with `"other"` or its `intimacy_level` with `None` each kept 148 passed — the case asserts only the reminder block and the temperature (the form of the first review's third finding, the retry stream's route inputs) | Fixed (`2882171`): the swipe retry case runs on a fixture that derives level 3 and asserts, for each retry call, that `messages[:-1]` equals the first call's messages and that `persona_id`, `purpose` and `intimacy_level` equal the first call's; rows 31–34 of §3.3 |

The reviewer asked that the next round review only these three dispositions, re-running its twelve mutants and the §3.1 command. The conditions for the closing documentation remain those of rounds 3–7.

Two observations outside the verdict, both corrected before the ninth review: `README.md:18` said the four `INJECTION_*` keys were still to be added to the example env template although the template holds them (older than this slice and present on main) — it now says they are in the template; and `compliance_retry.py` logged `触发强化重试` when retries were disabled — the earlier wording carried over unchanged — it now logs `重试已禁用，仅记日志` in that case and `触发强化重试` when a retry follows.

The slice paused here at the user's instruction, after this round; the next session added the three cases (`2882171`).

#### Oracle review, round 9 — `96200de..0bf5da9` (25 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 4 P3 — three of one class (clauses the documentation states and no case pins when they are removed) and one self-contradiction of this book. The behaviour raised nothing: the nine probe scenarios of this round and the thirteen of round 8 pass, the six mutants that survived round 8 are red for the stated reasons and the six controls are red as before; the round-8 dispositions were confirmed, the two corrections recorded outside that verdict were confirmed true on nine scenarios, and the example env template was confirmed to hold both sets of four keys.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The shared retry unit's warning was pinned by no case: deleting it, returning before it when retries are disabled, or bypassing the unit all kept 149 cases and the full suite green | Fixed (`83530db`): the reply retry case, the zero-retry case and the tool-loop case each assert exactly one warning from `chat_with_compliance_retry`; the disabled case asserts none; the swipe retry case asserts two, one per violating candidate, and a new swipe case with retries disabled asserts two warnings, two calls and no reminder block |
| P3 | `SwipeService`'s constructor default was pinned by no case — a default changed to a disabled guard kept the suite green, and the production endpoint passes no settings, so the swipe guard in production rests on that default | Fixed (`83530db`): a case that passes no settings asserts that a violating candidate is retried once with the reminder block |
| P3 | Most members of the two sentence-boundary sets were pinned by no case: removing `?`, `；`, `;` or the newline from the terminators, or any closer but `”`, kept the suite green | Fixed (`83530db`): two cases write every member out literally — each terminator forms a boundary, each closer after `。` joins the sentence |
| P3 | §1.2 said the unit has "exactly the semantics `_apply_compliance_retry` has today" and then described a warning that differs | Fixed |

Also recorded outside the verdict: `compliance_models.py` still said a hit "triggers the retry" unconditionally; the line is corrected in the same commit. Rows 35–52 of §3.3 observe this round's mutants on `83530db`.

#### Oracle review, round 10 — `0bf5da9..1229db5` (36 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 7 P3 — five clauses the documentation states and no case pinned, one untrue docstring and one contradiction of this book. The behaviour raised nothing: the reviewer's own sixty-nine mutation runs of this round turned red sixty-three times, round 8's twelve mutants are red for the stated reasons, and the four round-9 dispositions were confirmed (the swipe default only half: its reading of the environment was still unpinned). The reviewer judged the three copies of the warning sink acceptable — log sinks are written per test file in this repository (eleven other files) and the whitelist allows no shared test module — and recommended a shared fixture only when a fourth user appears. The reviewer also recorded that its sweep cannot be exhaustive: fifteen new mutants that round yielded six survivors (five findings).

| Finding | What it was | Disposition |
|---|---|---|
| P3 | "None = a default instance that reads the `COMPLIANCE_` environment" was half pinned — enabled by default was, reading the environment was not; the production endpoint passes no settings, so the environment is the only way to configure the swipe guard | Fixed (`7a54872`): a case with no settings and `COMPLIANCE_MAX_RETRIES=0` in the environment asserts one call and one warning |
| P3 | "The buffer is released whole when it reaches 120 characters, never truncated" was pinned by no case — the cap case's script was 119 + 1 | Fixed (`7a54872`): the second chunk is seven characters; 126 characters arrive as one piece |
| P3 | "The threshold can be overridden" reached the shared unit in no case | Fixed (`7a54872`): a case with threshold 0.5 and a response scoring 1.0 asserts the retry |
| P3 | The retry request's role was pinned by no case | Fixed (`7a54872`): the reply and swipe retry cases assert `ModelRole.CHAT` |
| P3 | "The earliest sentence end" was pinned by no case — the case's input had one sentence end | Fixed (`7a54872`): the input has two |
| P3 | A docstring said a disabled guard's reply does not pass through the shared unit | Fixed |
| P3 | §6's whitelist did not name `compliance_models.py`, which §7 records as changed | Fixed |

Findings three to five are gaps that predate the slice on main and moved into its new files with the code; they were closed here because each takes one line of test, and the ledger's rule for out-of-plan work was read as met by their size.

**The main agent's own sweep before this round's fix.** Since the reviewer had named the class, the main agent chose mutants from the slice's production lines before the next review rather than after it — five of them, not every line: beyond the reviewer's six, two survived on the tree of `1229db5` — the pending reminder's role (a user message passed every case) and the stream request's role — and three were already red. Both survivors are pinned in `7a54872` (the fake gateway of the gate tests now records the role). The first version of this paragraph called the sweep a mutant for every production line; that was more than had been run, and the eleventh review found nine more survivors on those same lines.

#### Oracle review, round 11 — `1229db5..5385b51` (23 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 7 P3 — no defect in the behaviour; four more clauses the documentation states and no case pinned (nine surviving mutants), one docstring without its condition, and two errors of this book (a count and an overstatement). The reviewer re-ran its round-10 mutants — the six survivors and the two the main agent had found are red for the stated reasons —, confirmed the seven round-10 dispositions (the swipe default only in part), tried the angles the main agent had named and found each already covered (the reminder block after the tool tail; the cap and a sentence end in one chunk; the cap and a violation in one chunk; the retry stream's persona; each swipe candidate's own composition; the first-attempt reminder on the plain `reply` path), ran thirty-six in-memory mutants of this round — twenty-six red, ten green, of which nine were the new survivors —, and confirmed that the slice's added lines carry no metadata.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The swipe default's reading of the environment was pinned for one key of four — the enabled switch, the threshold and the temperature bump could be hardcoded with every case green; the test conftest writes the four keys at their class defaults, so a case that changes nothing cannot tell the default from the environment | Fixed (`9bcb065`): two cases set the enabled switch, the threshold and the bump in the environment and observe the swipe guard follow them |
| P3 | The closing check's use of the configured threshold was pinned by no case | Fixed (`9bcb065`): a case whose hedge hits only at the configured threshold of 1.0 |
| P3 | The cap's value was no longer pinned — a side effect of the 119 + 7 script, under which 120 to 126 are equivalent | Fixed (`9bcb065`): a 119 + 1 case |
| P3 | "The warnings carry no reply text" was pinned by no case, and this book's rule forbade the only assertion that could pin it; the reviewer offered three ways and recommended relaxing the rule to "no wording is pinned; the reply text may be asserted absent" | Taken: the rule of §3.2 is refined; the three surfaces assert that their warning carries no reply text, and the unit's warning that it carries the persona id and the hit's kind (`9bcb065`, `7ba5dc5`) |
| P3 | §3.1's count named four reminder cases where the compliance file gained three reminder cases and one threshold case | Fixed |
| P3 | The module docstring said an early hit closes the stream, unconditionally | Fixed there and in the twin sentence of the gate's docstring (`9bcb065`) |
| P3 | §3.3 and §7 claimed every production line had been turned into a mutant; the sweep had run five mutants, and the nine new survivors all sit on the slice's production lines | Fixed: both passages state what was run |

The main agent added three mutants of the same class before this round's fix — the unit's warning without the persona id or without the kinds, and the retry stream's bump hardcoded — all three survived on `5385b51` and are pinned (rows 73–75 of §3.3).

Recorded outside the verdict: the `ChatService` constructor's default is not pinned for the four environment keys either — the same shape as the swipe default, but outside this slice; it goes to the ledger as a follow-up.

#### Oracle review, round 12 — `5385b51..ee584e2` (22 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 4 P3 — no defect in the behaviour; the fields the documentation says the warnings carry were pinned by no case, one coverage list was stale, and two cells of this book were wrong. Asked to work by a method, the reviewer walked the four configuration keys against the slice's four consumers — sixteen cells, each with the case that fails when a consumer stops honouring a key, and no empty cell — and then every observable sentence of the docs the slice changed; only the warnings' fields lacked a case. It ran 110 in-memory mutants: 102 red, 8 green (the reviewer's report said 109 and 101; it corrected its own count in round 13) (the four of its first finding and their variants, the closing warning's persona id, and — outside the slice — the `ChatService` default's four keys). The book's seventy-five rows were red with the failure sets recorded, except its reading of row 40 (below).

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The warnings' fields were pinned by no case: the unit's warning its score, the gate's two warnings their persona id, kinds and score | Fixed (`b016444`): the four cases that collect message texts assert the three fields, the closing case among them |
| P3 | The gate test module's coverage list named thirteen cases for fifteen | Fixed (`b016444`) |
| P3 | §3.3's row 40 was said to miss a second failing case | Not taken as stated: the reviewer's re-run removed the fourth member of the nine, `!`, which is not row 40's mutation; with `?` removed — row 40 as run — only the boundary case fails. To leave no room for the misreading, rows 84–88 now remove the other five terminators and row 89 the first closer; row 87 (`!`) is the two-case result the reviewer saw |
| P3 | A cell of §3.2 said "the pieces as they came" where the case asserts the opening as one piece | Fixed |

One instruction of the main agent's to this round's implementer was wrong and corrected by the implementer: the gate judges after every chunk, so the long-text case's warning carries the score of its first chunk (`总的来说`, 1.00), not of two chunks together.

#### Oracle review, round 13 — `ee584e2..be2bf72` (26 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 2 P3 — no defect in the behaviour; both findings are about how firmly clauses are pinned. The reviewer settled the disagreement of round 12 on evidence: with `?` removed only `test_every_terminator_forms_a_boundary` fails, with `!` removed that case and `test_split_drops_blank_fragments_and_keeps_unicode` — the book was right and its own reconstruction wrong. It confirmed the other three round-12 dispositions, the twenty-four field mutants red on their own assertion lines, the eighty-nine rows of §3.3 red with the failure sets and the distribution exactly as recorded, the six controls each red on a case older than the ninth review, the key-by-consumer matrix's eighteen mutants red, and the changed docs' observable statements true of the code. It limited the next round to the two findings below, the twelve deletion and nine value mutants of the warning fields, the §3.1 command and lint and typecheck.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | This book had not followed `b016444`: the rule of §3.2 names the persona id and a rule kind's value but not the weighted score; the cells of the three gate cases say only that their warnings carry no reply text, where each now also asserts the three fields; the round-12 record says "the three cases that collect message texts" where four do, the closing case among them | Fixed (`0b911a7`, `865ac57`): the rule of §3.2 names the weighted score; the seven cells that cover the eight cases reading a message — the four cells named here and three more for the second finding's cases, whose fourth case sits in the compliance cell — name the persona id, the kind and the score with their values; the round-12 sentence names four cases |
| P3 | The warnings' kinds and scores were pinned only as present, not as the hit's own values: each warning has one case that reads its text, so a wrong value passes — nine value mutants survived (the score replaced by the threshold, for the unit and the gate's disabled warning, where score and threshold happen to be equal; the score replaced by a constant, for each of the four warnings; the kinds replaced by a constant, for the unit, the gate's retry warning and the closing warning) | Fixed (`0b911a7`, `865ac57`): the four cases the reviewer named — `test_reply_retries_when_the_configured_threshold_is_lowered` (`APOLOGY_OPENING`, 1.00, threshold 0.5), `test_violating_opening_with_retries_disabled_is_delivered` (`AI_DISCLAIMER`, 2.00, threshold 1.0), `test_short_violating_reply_without_sentence_end_is_retried` (`APOLOGY_OPENING`, 1.00) and `test_closing_check_uses_the_configured_threshold` (`HEDGE_SOFTENING`, 1.00) — pin the same three fields on each warning; since the second commit the first, the second and the fourth of them run on a session whose persona id is 8 where the first case's is 7, so that the persona id is pinned as the session's own value as well (the gate's retry warning already had 1 against 7); rows 90–105 of §3.3 observe sixteen value mutants — the nine named here and the seven that complete the class |

Two notes for that round. The reviewer corrected a count of its own round-12 report: 110 in-memory mutants, 102 red — the round-12 record above carries the correction. And the persona id of the retry case is not 7 as the main agent's brief had said: that case runs on a persisted session, whose id SQLite assigns as 1; its persona-id assertion is not vacuous only because the hit's score is 2.00 — with a rule of weight 1.0 the digit would land inside `score=1.00`. The four further cases named above ran, at that round, on in-memory sessions whose persona id is 7, which appears in no score or kind; since `865ac57` three of them run on sessions whose persona id is 8 (the disposition above).

The slice paused here, at the user's instruction, after this round; the two findings are the first work of the next session.

#### Oracle review, round 14 — `405a8ca..8ed7e74` (code tree `865ac57`; about 18 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 0 P2, 1 P3 — no defect in the code tree: both round-13 findings landed, the sixteen value mutants are red and the extension of the persona id holds; the one finding is that this book described the field-mutant rows inaccurately. The reviewer confirmed the seven cells of §3.2 value by value against the assertions of the two test files, the growth of the assertion baseline (sixteen assertions in the gate file, six in the compliance file), the value class closed — four warnings against four value mutants, sixteen rows — and the persona-id extension: in the three new cases the digit 8 occurs only in `persona_id`, the second commit adds, removes or changes no assertion, and no new assertion pins wording. It re-ran thirty-two rows with the main agent's executor (rows 30, 35, 69–74, 76–83 and 90–105), all red with the failure sets as recorded and a clean tree after each, and read the main agent's logs for the other seventy-three; and it ran rows 99, 101 and 102 on an unpacked copy of `0b911a7`, where all 159 cases passed on each — the three mutants did survive on that tree, which the main agent had not been able to observe.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | This book described the field-mutant rows inaccurately: the history of §3.3 said rows 30, 35 and 69–83 fail a second case, where row 75 — the retry stream's bump hardcoded — still fails one; and the round-13 record's "twelve deletion mutants" had ten rows, the closing warning's deleted kinds and deleted score having none | Fixed (`09eadcb`): the sentence names rows 69–74 and 76–83 and says of row 75 that it still fails one case; rows 106–107 observe the two missing deletion mutants, each red on both cases that read the closing warning; the distribution sentence and the count follow |

Recorded outside the verdict: three docstrings said the warning sinks do not look at the message text — untrue since `b016444`, where the cases that read a message began to assert its machine fields. Corrected in `3576a01`: the gate module's docstring and the summary line of each capture helper now say that the text reaches a case only through the optional collection. The capture helpers of the swipe and realtime-session tests keep the old sentence, which is true of them: the swipe helper collects only the origin function's name, and the realtime-session helper's two cases read its records only as a count. The reviewer also recorded that it could not verify the main agent's statement that it had changed one token of the first implementer's output before committing: the implementer's text is not in git; the committed form is `assert "抱歉打扰了" not in unit_message`.

#### Oracle review, round 15 — `8ed7e74..5c6f59e` (code tree `3576a01`; about 24 minutes, read-only)

Verdict **PASS**: 0 P0, 0 P1, 0 P2, 0 P3 — the round-14 finding has landed in full: the list of the history sentence names exactly the rows that fail a second case, rows 106–107 are in the table and red on two cases each, the distribution sentence matches the 107 rows as observed, and the code tree `3576a01` changed three docstring sentences, each true. The reviewer re-ran all 107 rows on an unpacked copy of `3576a01` — all red, the failure sets identical to the main agent's 107 logs, the distribution 54 / 37 / 8 / 3 / 2 / 1 / 1 / 1 — and rows 1–89, 106 and 107 on an unpacked copy of `405a8ca`, where exactly eighteen rows fail one case fewer than they do now (30, 35, 69–74, 76–83, 106, 107), the missing case in each being the one `0b911a7` made read that warning, while row 75 fails the one case it fails on both trees. It confirmed the twelve deletion rows, the three docstring sentences — no metadata in them and no assertion among the changed lines — the round-14 record item by item against its own report, §3.1 at 159 passed, and lint and typecheck clean. It could not verify the duration given for round 14, that session being gone; the figure is taken from the earliest and the latest timestamps of its probe files and its completion time, as is this round's. Recorded outside the verdict, and corrected with this pass record: the round-14 record said that the capture helpers of the swipe and realtime-session tests collect no text — true of the swipe helper, which keeps only the origin function's name; the realtime-session helper keeps whole records, and its two cases read them only as a count. The reviewer limited what may follow: the LEDGER slice record with its mitigation rows and this pass record; the evidence hash recomputed on the passing tree, naming `3576a01` as the last commit to touch `backend/src`, `docs/backend` or `frontend/`; any other change to be reviewed again.
