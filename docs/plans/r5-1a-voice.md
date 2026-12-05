## Summary (10 lines)

1. Scope: ledger T14 (the streaming transcript can miss the start of an utterance) and T9 (replies go out in transcription-completion order instead of speech order) — the voice unit of the R5-1 batch. Both rows carry one sanctioned direction and no design fork. Branch `fix/r5-1a-voice-order`, based on `45dde56` (the head of the merged pull request #58; main is now `ee1295f` with the same tree); slice name `r5-1a-voice`. The rest of R5-1 (T8, T11, T12) is decided but not part of this slice.
2. T14: `SPEECH_START` carries the VAD candidate frames that precede the confirming frame (`preroll_frames`), and the session seeds the streaming handshake buffer with them. The streaming path then receives candidate frames, the confirming frame and the handshake-window frames in time order, each exactly once while no earlier stream handshake is still in flight (that stale-handshake path is an older defect of its own, recorded in the LEDGER as T35 and not touched here); the provider connection is still opened only after speech is confirmed. No new setting.
3. T9: every final transcript enters the pending channel with its segment sequence and the count of turn-cancelling interruptions at the time its speech started (its era). When the turn slot is free, the head utterance starts at once unless an earlier segment of the same era is still transcribing — then the start waits, bounded by the new `REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS` (default 2000 ms; 0 = never wait). A transcription that ends without a transcript (failure, budget rejection, empty result) releases the hold at once.
4. The turn-interruption contract is preserved: an utterance that interrupts an active turn is answered before anything queued before it (today's behaviour). The reorder rule orders segments within one era only, and a transcription of an older era never holds a newer-era utterance.
5. One new setting, registered through the existing path: model field → `.env.example` and the generated block of `docs/backend/config.md` (regenerated, never hand-edited) → hard override in `backend/src/conftest.py` → config table in `realtime-voice.md` → default pin test. The default of 2000 ms was offered to the user as a choice and is approved.
6. No wire change: the `final_transcript` / `assistant_text` / `interrupted` messages and the metrics snapshot stay as they are; the hold is observable through one info line (hold starts) and one warning line (hold times out).
7. Test fakes gain per-filename ASR gates / texts / errors and a controllable sleep face (`SteppedSleeper`) — the existing instant sleeper would spin the watchdog, so it cannot drive a timeout test deterministically.
8. Commits as landed: task book first; then the implementer's changes with the regenerated artifacts and the refreshed assertion baseline; then this final version of the task book; review fixes (each followed by another Oracle review, until an Oracle review passes a tree that is then not changed); LEDGER last.
9. Baseline on `45dde56`: the four realtime test files give 83 passed.
10. Seventeen new cases and one updated case are specified in §3; the rows of the mutation matrix in §3.3 (sixteen after the implementation, three after the first review round, one after the second) were all observed red by the main agent.

---

## §0 Background and measured data

### §0.1 Why these are root fixes

- **T14.** Broken invariant: *the final transcript of a segment contains the whole utterance on both transcription paths.* The batch path keeps the debounce candidates in the VAD segment buffer; the streaming path drops them, because they arrive before the handshake buffer exists. The fix removes the cause — the candidates travel on the `SPEECH_START` event and seed the handshake buffer, ahead of the confirming frame. A second, older defect on the same path is out of this slice and recorded as ledger T35: a stream handshake of an earlier segment that is still in flight when the next speech starts — the next segment then never gets a stream connection of its own, silently falls back to batch transcription (its final transcript stays complete) and loses the true-increment partials.
- **T9.** Broken invariant: *replies are generated in the order the segments were spoken.* The pending channel is a list of texts appended in transcription-completion order; the segment sequence exists (`_segment_seq`) but is only embedded in the `seg-N` string. The fix carries `(era, sequence)` into the channel and releases in that order, with a bound so that a segment which never produces a transcript cannot stall the conversation.

### §0.2 Measured facts (main agent; tree `45dde56`; all line numbers are of that tree)

T14 — frame flow (`backend/src/packages/harness/voice/`):

- `realtime_session.py:634-639` — per frame the audio worker runs `vad.feed(frame)` → `_handle_vad_event(event)` → `_feed_stream_asr(frame)` → `_schedule_partial(now)`. On the confirming frame the handshake buffer therefore exists before that frame is fed.
- `realtime_vad.py:200-237` (`EnergyVad._feed_idle`): a frame at or above the start threshold is appended to `_candidate`; a frame below it clears the candidates; when `len(_candidate) >= start_consecutive_frames` the state becomes speaking, `_segment = list(_candidate)`, the candidates are cleared and `SPEECH_START` is emitted. `VadEventModel` (`realtime_vad.py:97-113`) carries `pcm16` only for segment events.
- `realtime_session.py:941-949` (`_feed_stream_asr` head): with neither a handle nor a pending buffer the frame is dropped on the streaming side; with a pending buffer the list is drop-oldest at `_STREAM_CONNECT_BUFFER_FRAMES = 50` (`realtime_session.py:152-154`).
- `realtime_session.py:869-884` (`_start_stream_asr_if_available`): creates `_stream_asr_pending = []` and spawns `_open_stream_asr`; returns without action when a handle or a pending buffer already exists. `realtime_session.py:886-933` (`_open_stream_asr`): after the handshake the buffered frames are replayed once through `_feed_stream_asr`.
- `realtime_session.py:667-687` (`_handle_vad_event`, `SPEECH_START` branch): allocates `seg-N`, runs the barge-in check, cancels a stale handle, advances the state, then calls `_start_stream_asr_if_available(self._current_segment_id)`.
- Default `vad_start_consecutive_frames = 3`, bounds `ge=1, le=100` (`realtime_models.py:582-584`; env `REALTIME_VOICE_VAD_START_CONSECUTIVE_FRAMES`) → two frames are lost by default; the frame duration is client-driven (100 ms in the tests and the docs).
- The provider client cannot receive audio before its handshake: `Qwen3AsrStreamClient.open` returns the handle only after the transport connect and the `session.update` acknowledgement (`asr_stream_client.py:249-292`). Replaying after confirmation is the only shape that does not hold a provider connection open on noise.
- Tests that pin today's behaviour: `tests/unit/test_realtime_session_streaming.py::test_stream_asr_handshake_replay_feeds_stream_once_only` (425-452: `len(pending) == len(frames) - 1`, `handle.fed == frames[1:]`) and `::test_stream_asr_handshake_buffer_replays_last_fifty_once` (395-422: 60 gated frames → the last 50, each once); `tests/unit/test_realtime_vad.py::test_single_loud_frame_does_not_start_speech` (23-30) and `::test_consecutive_frames_start_speech_and_keep_candidate_audio` (33-42: the batch side holds 6400 bytes with debounce 2). The test debounce is 2 (`tests/realtime_fakes.py:103`).

T9 — the generation channel and interruptions:

- Segment identity: `_segment_seq` (`realtime_session.py:267`) is incremented at `SPEECH_START` (670-672) and in the defensive branch of `_handle_segment` (707-711); only the string `seg-N` flows on.
- `_handle_segment` (700-734) spawns `_finish_stream_segment` or `_transcribe_segment` and registers the task in `_transcribe_tasks` with a done callback that only discards it.
- `_transcribe_segment` (736-788): both failure paths return without a transcript (a recoverable `error` is sent, the session goes on); `_finish_stream_segment` (998-1036) falls back to `_transcribe_segment`. One existing test calls `_transcribe_segment` directly twice — `test_transcribe_segment_tolerates_empty_and_short_pcm`; its call sites follow the new signature.
- `_deliver_transcript` (1116-1148): an empty text ends the turn without a transcript; otherwise `final_transcript` goes down, the state advances and `_request_generation(stripped)` runs.
- The channel: `_pending_user_texts: list[str]` (272). `_request_generation` (1154-1163): busy turn → append; free slot → `_begin_turn`. Consumer `_maybe_finish_turn` (1450-1461): when generation is done and the sentence queue is drained, the slot is freed and `pop(0)` starts the next turn.
- Interruptions today (read from the code; the cases `test_utterance_that_interrupts_a_turn_is_answered_before_older_pending` and `test_newer_era_utterance_is_not_held_by_older_era_transcription` pin the parts this slice must keep): `_trigger_barge_in` (1467-1509) proceeds when a turn is active or the phase is busy. Both paths increment `_interruption_seq` (1482), send `interrupted` and reset the phase; only the turn-active path cancels a turn, through `_cancel_inflight_turn(drop_pending=False)` (1515-1546), which keeps the pending texts. A speech start that arrives while an earlier segment is transcribing (no turn) therefore registers an interruption as well — and that is exactly the overlapping case T9 is about, so `_interruption_seq` cannot serve as the era of the reorder rule. After any interruption the next transcript finds a free slot and starts at once: an utterance that interrupts a turn is answered before anything queued before it. In the `SPEECH_START` branch the segment is allocated before the barge-in block.
- Drain and close: `_drain_before_close` (1564-1593) waits for the transcription tasks, then exits when `_current_turn_id is None and not _pending_user_texts` (1576); close preemption calls `_cancel_inflight_turn(drop_pending=True)`; `_finalize` (1675 onward) cancels and gathers every spawned task and clears both task sets. A transport disconnect goes straight to `_finalize` and never reaches the drain.
- Time faces: `self._clock()` (epoch milliseconds, injectable) and `self._sleeper(seconds)` (injectable). The watchdog is the only sleeper user today (1609-1619). `SessionHarness.boot` defaults to `parked_sleeper` (`tests/unit/test_realtime_session.py:59-141`); the three existing `instant_sleeper` uses (647, 658, 988) are close-by-timeout cases, because an instant sleeper also spins the watchdog.
- Fakes: `FakeVoiceService.transcribe` (`tests/realtime_fakes.py:369-390`) records the filename (`f"{segment_id}.wav"` is what the session passes, `realtime_session.py:752`), sets `asr_started`, awaits the single `asr_gate` when it is set, raises `asr_error`, and returns the single `asr_text`; `ScriptedChatStream.calls` (410-447) records the `stream_turn` texts in order; `FakeClock.advance` (460-462); `wait_until(predicate, timeout, description)` (636 onward).
- Precedent for an internal queue payload: `TtsSentenceJobModel` (`realtime_session.py:162-176`) — a `__slots__` class with a keyword-only `__init__`, documented as not a wire model and therefore not in the models file. The pending-utterance payload follows it.

Registration path of a `REALTIME_VOICE_*` key (traced on `vad_start_consecutive_frames`):

- Model field `realtime_models.py:582`; the section is registered by class in `scripts/generate_examples_env.py:88` (`[RealtimeVoiceSettings]`).
- `backend/.env.example` is regenerated by `cd backend && pixi run gen-examples` (`backend/pixi.toml:219`); the generated block of `docs/backend/config.md` is regenerated by `cd backend && pixi run python ../scripts/generate_examples_env.py --sync-docs` (`generate_examples_env.py:285-306`; the gate `docs-truth` only checks, `backend/pixi.toml:184`).
- Hard override in `backend/src/conftest.py:340-365` (one line per key; checked by the `conftest-env` gate).
- Hand-written config table `docs/backend/realtime-voice.md:286` onward (row 291 is the debounce key); default pin `tests/unit/test_realtime_models.py:55`; explicit keyword arguments in `scripts/bench_core.py:271-295` and in the test settings dictionary `tests/realtime_fakes.py:97-117`.

Baseline: `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_realtime_vad.py src/tests/unit/test_realtime_session.py src/tests/unit/test_realtime_session_streaming.py src/tests/unit/test_realtime_models.py -q --asyncio-mode=auto` → 83 passed.

### §0.3 Out of this slice

T8, T11, T12 (decided by the user, each its own slice), T10 (R5-2), and the frontend: nothing in `frontend/src` changes, because no wire message changes.

---

## §1 Design decisions

### §1.1 T14 — the candidate frames travel on `SPEECH_START` and seed the handshake buffer

**Decision:** `VadEventModel` (`realtime_vad.py:97-113`) gains one field, after `pcm16`:

```python
    preroll_frames: tuple[bytes, ...] = Field(
        default=(),
        description="起说确认帧之前的候选帧（仅 SPEECH_START 携带，按时间序；确认帧本身不在其中）",
    )
```

and one `Attributes` line in its docstring, in the same wording.

**Decision:** `_feed_idle` builds the event with `preroll_frames=tuple(self._candidate[:-1])`, taken before the candidates are cleared. The confirming frame is the last candidate and is not included; with `start_consecutive_frames == 1` the tuple is empty.

**Decision:** `_start_stream_asr_if_available` becomes

```python
    def _start_stream_asr_if_available(
        self, segment_id: str | None, *, preroll_frames: tuple[bytes, ...] = ()
    ) -> None:
```

and creates the buffer as `self._stream_asr_pending = list(preroll_frames)[-_STREAM_CONNECT_BUFFER_FRAMES:]` — the newest 50 frames at most, the same drop-oldest bound the appends enforce. `_handle_vad_event` passes `preroll_frames=event.preroll_frames`.

**Why this shape:** the confirming frame is appended by the `_feed_stream_asr(frame)` call that follows in the same loop iteration (§0.2), so the stream receives candidate frames, confirming frame, handshake-window frames — each exactly once while no earlier stream handshake is still in flight; the connection is still opened only after confirmation; the batch path and every degradation path are untouched.

**Rejected**

- (a) opening the stream at the first candidate: holds a provider connection on every noise burst — the reason the ledger records for the current shape.
- (b) an accessor on the VAD that the session polls for candidate audio: the session would have to ask at exactly the confirming frame; the event payload makes the data flow explicit.
- (c) seeding one joined audio blob: breaks the per-frame "each frame exactly once" accounting and the 50-frame bound.

### §1.2 T9 — an ordered generation channel with a bounded wait

**Decision — payload and state.** `PendingUtteranceModel` in `realtime_session.py`, next to `TtsSentenceJobModel`, same shape (`__slots__`, keyword-only `__init__`) and exported through `__all__` like it: fields `interrupt_seq`, `segment_seq`, `segment_id`, `text`. New session state, replacing `_pending_user_texts` and `_request_generation`:

```python
        self._turn_interrupt_seq = 0
        self._current_segment_interrupt_seq: int | None = None
        self._current_segment_seq: int | None = None
        self._pending_utterances: list[PendingUtteranceModel] = []
        self._transcribing: set[tuple[int, int]] = set()
        self._reorder_wait_head: PendingUtteranceModel | None = None
        self._reorder_wait_started_ms: int = 0
        self._reorder_wait_task: asyncio.Task[None] | None = None
```

**Decision — the era.** In `_trigger_barge_in`, when a turn is active (`has_turn`), `self._turn_interrupt_seq += 1` runs before the turn is cancelled. The count of turn-cancelling interruptions is the era. `_interruption_seq`, the wire identifier of interruptions, keeps its meaning.

**Decision — sequence and era assignment.** At `SPEECH_START` the allocation also stores `_current_segment_seq`; after the barge-in block the branch stores `self._current_segment_interrupt_seq = self._turn_interrupt_seq` (an utterance that interrupts a turn belongs to the era its interruption opens; a speech start that only resets the phase leaves the era unchanged). The defensive branch of `_handle_segment` stores both values from the current counters. The identity block of `_handle_segment` takes this exact shape:

```python
        if (
            self._current_segment_id is None
            or self._current_segment_seq is None
            or self._current_segment_interrupt_seq is None
        ):
            self._segment_seq += 1
            self._current_segment_id = f"seg-{self._segment_seq}"
            self._current_segment_seq = self._segment_seq
            self._current_segment_interrupt_seq = self._turn_interrupt_seq
        segment_id = self._current_segment_id
        segment_seq = self._current_segment_seq
        interrupt_seq = self._current_segment_interrupt_seq
        self._current_segment_id = None
        self._current_segment_seq = None
        self._current_segment_interrupt_seq = None
```

The three-way condition is what lets strict mypy narrow the three locals; there is no fallback branch. `_handle_segment` then passes `interrupt_seq` and `segment_seq` (keyword-only) into `_finish_stream_segment` / `_transcribe_segment` (and the fallback call between them) and `_deliver_transcript`, adds `(interrupt_seq, segment_seq)` to `_transcribing` when it spawns the task, and replaces the done callback with `lambda done: self._on_transcribe_done(done, key)`.

**Decision — the release rule.**

- `_on_transcribe_done(task, key)`: discards the task from `_transcribe_tasks` and the key from `_transcribing`, then calls `_try_start_next_turn()`.
- `_enqueue_utterance(utterance)`: appends, sorts by `(-interrupt_seq, segment_seq)` (newest era first, then speech order), then calls `_try_start_next_turn()`. `_deliver_transcript` calls it instead of `_request_generation`.
- `_try_start_next_turn()`: returns when a turn is active, the session is closing, or the buffer is empty. `head` is the first utterance. When `head` is not the utterance recorded in `_reorder_wait_head`, it becomes the recorded one and `_reorder_wait_started_ms` is set to `self._clock()` — the bound is measured from the moment the head first blocked a free slot. `blocked` is true when some `(era, seq)` in `_transcribing` has the same era as `head` and a lower sequence. If `blocked` and `clock - started < segment_reorder_timeout_ms`: `_ensure_reorder_waiter(deadline_ms=started + timeout, segment_id=head.segment_id)` and return. If `blocked`, the bound is over and the bound is greater than 0: one warning that names the released segment (with a bound of 0 nothing waited, so nothing is logged). Then: `_cancel_reorder_waiter()`, `_reorder_wait_head = None`, pop the head, `_begin_turn(head.text)`.
- `_ensure_reorder_waiter(deadline_ms, segment_id)`: cancels a previous waiter that is still running; when no waiter was running, one info line (session id, the `segment_id` passed in — the caller passes `head.segment_id` — and the bound in milliseconds); spawns `_reorder_wait_timeout(deadline_ms)` through `_spawn`.
- `_reorder_wait_timeout(deadline_ms)`: `remaining_ms = deadline_ms - self._clock()`; when positive, `await self._sleeper(remaining_ms / 1000)`; sets `_reorder_wait_task = None` and calls `_try_start_next_turn()`.
- `_cancel_reorder_waiter()`: drops and cancels the waiter when it is still running (no await — the task is registered by `_spawn`, so its completion is retrieved by the done callback).
- `_maybe_finish_turn` calls `_try_start_next_turn()` in place of `pop(0)`.
- `_cancel_inflight_turn(drop_pending=True)` also clears `_pending_utterances`, cancels the waiter and resets `_reorder_wait_head`; with `drop_pending=False` all three are untouched.
- `_drain_before_close` exits on `self._current_turn_id is None and not self._pending_utterances`.
- `_finalize` is unchanged: it already cancels and gathers every spawned task, the waiter included.

**Why the era counts turn-cancelling interruptions only:** speech that starts while an earlier segment is transcribing registers an interruption too (§0.2); tying the era to that counter would exempt the overlapping case from the rule. What must stay unchanged is narrower — an utterance that cancels an active turn is answered before anything queued before it, and nothing older delays it. **Why the bound:** a segment that ends without a transcript never enters the buffer; without the bound the held utterance would wait forever. **Why an ended transcription releases at once:** `_on_transcribe_done` removes its key, so nothing lower is in flight any more. **Why the sort puts the newest era first:** that is what makes an interrupting utterance start ahead of older queued ones, as today. **Why clearing the buffer lives in `_cancel_inflight_turn` only:** that is where the pre-existing `clear()` of the text list lived; a closed session is discarded, so resetting its buffer in `_finalize` would be code for a test assertion.

**Rejected**

- (a) ordering by sequence across turn interruptions: changes the turn-interruption behaviour — an interrupting utterance would wait behind older queued ones.
- (b) the era tied to `_interruption_seq`: exempts the overlapping case, because the later segment's speech start already registers an interruption.
- (c) parsing the number out of `seg-N`: string coupling.
- (d) real timers for the bound: not reproducible in tests; the session already has an injected clock and sleep face.
- (e) a new metric or wire field for the hold: a frontend mirror and docs for an observability nicety; two log lines are enough.

### §1.3 The setting

**Decision:** in `RealtimeVoiceSettings`, after `partial_min_speech_ms`:

```python
    segment_reorder_timeout_ms: int = Field(
        default=2000,
        ge=0,
        le=30000,
        description="生成入口重排等待上限（毫秒；0 = 不等待，按转写完成序生成）",
    )
```

plus one `Attributes` line (`segment_reorder_timeout_ms: 生成入口重排等待上限（前序语段仍在转写时最多等这么久，超时按可用顺序放行；0 = 不等待）。`). No cross-field invariant.

**Decision:** registration — `.env.example` and the `config.md` block are regenerated (§0.2), `backend/src/conftest.py` gains `os.environ["REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS"] = "2000"` at the end of the realtime block, `realtime_settings()` gains `"segment_reorder_timeout_ms": 2000`, `scripts/bench_core.py` gains the explicit keyword argument, `test_realtime_models.py` pins the default.

### §1.4 Test fakes (`backend/src/tests/realtime_fakes.py`)

**Decision:** `FakeVoiceService` gains three keyword lookups — `asr_gates: dict[str, asyncio.Event]`, `asr_texts: dict[str, str]`, `asr_errors: dict[str, BusinessException]` — keyed by the `filename` argument; a per-filename value wins over the shared knob, and the shared knobs keep their meaning for every existing case. (Lookup tables keyed by a runtime value are the special case the no-bare-dict rule allows.)

**Decision:** `SteppedSleeper` — every sleep call parks on a future; `fire(advance_ms=...)` (default 0) advances the fake clock by that amount and releases every parked call; the `pending` property is the number of calls still parked — only futures that are neither released nor cancelled are counted, so a wait for a re-park after a `fire` is real; `requested` is the list of every requested duration in call order, so a case can pin what a sleeper user asked for. It wakes the reorder waiter without real time and without spinning the watchdog.

### §1.5 Docs

All edits are replacements of the cited text (LEDGER 15.3-15.4).

1. `docs/backend/realtime-voice.md`:
   - line 62 → `多段转写可并行；转写完成的文本带着语段序号进入待生成通道（单会话同一时刻只有一个活跃轮次，其余按语段序号排队依次消费）。轮次收尾、新的最终转写到达或前序转写结束时，若轮次空闲则按语段序号开轮：前序语段仍在转写时最多等待 \`REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS\`（默认 2000 毫秒，0 = 不等待），前序语段提前完成则按序放行，超时或前序语段转写失败（无最终稿）则立即放行当前语段。打断了在途轮次的话语先于打断前已排队的旧话语生成（既有语义不变），更早一轮打断之前的在途转写也不会拖住之后的话语；客户端以 \`segment_id\` 对齐 final_transcript 与对应轮次。`
   - row 250: `多段转写可并行，结果按完成序进入生成请求通道` → `多段转写可并行，结果按语段序号进入生成请求通道（前序语段在途时有界等待，见「链路顺序」）`;
   - line 365: the sentence from `多段转写可并行，转写结果按完成序进入生成队列` to the end of the paragraph → `多段转写可并行，生成入口按语段序号有界重排（见「链路顺序」）——同一轮打断之内且在上限内完成转写时，回复顺序与说话顺序一致；到限放行与打断的例外见该节。`
   - row 203: `起说（候选帧并入语段缓冲，不丢前导音）` → `起说（候选帧并入语段缓冲，并作为前导帧进入流式识别的握手缓冲——批量与流式两条路径都不丢起说前导音）`;
   - line 11, streaming cell: `语段起点后台握手、握手窗口音频有界缓冲回放` → `语段起点后台握手、起说候选帧与握手窗口音频有界缓冲回放`;
   - config table: after the `REALTIME_VOICE_PARTIAL_MIN_SPEECH_MS` row add `| \`REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS\` | \`2000\` | 生成入口重排等待上限（前序语段在途时最多等待；0 = 不等待） |`;
   - any other sentence in those sections that still states the old order or the old start, found by reading them.
2. Docstrings:
   - `realtime_vad.py:7-9` (起说 bullet): after `候选帧全部并入语段缓冲（不丢起说前导音）` add `，并随 ``SPEECH_START`` 事件携带（``preroll_frames``：确认帧之前的候选帧），供流式识别作为前导帧回放`;
   - `realtime_session.py:16-19`: `握手窗口音频进有界缓冲回放` → `起说候选帧与握手窗口音频进有界缓冲回放`;
   - `realtime_session.py:26-30`: the last two sentences (`多段转写可并行；生成请求仍进入…` to `…对齐 final_transcript 与对应轮次。`) → the ordering description of line 62 above, in docstring voice;
   - `_transcribe_segment` docstring (739-742): `多段转写可并行；转写完成的文本按完成序进入生成请求通道（单会话同一时刻只有一个活跃轮次，其余排队并依次消费）。` → `多段转写可并行；转写完成的文本带语段序号进入待生成通道，由生成入口按序放行（单会话同一时刻只有一个活跃轮次）。`
   - `_start_stream_asr_if_available` docstring carries this sentence: `起说候选帧先于握手窗口音频播种进有界缓冲（``_STREAM_CONNECT_BUFFER_FRAMES``，超出丢弃最旧）；其后的确认帧由同轮循环的 ``_feed_stream_asr`` 追加——前一流式握手不在途时，流式通道按时间序收到候选帧、确认帧与握手窗口帧，各恰一次。`
   - `_try_start_next_turn` docstring carries this sentence: `同纪元更低序号仍在转写且未达上限则登记 / 续期等待任务并返回；等待达到或超过 ``segment_reorder_timeout_ms`` 即按可用顺序放行（上限大于 0 时告警一次，指名被放行语段）；上限为 0 表示不等待。`
3. Generated files: `backend/.env.example` and the `docs/backend/config.md` block are only regenerated.

---

## §2 Implementation checklist

### §2.1 `backend/src/packages/harness/voice/realtime_vad.py`

- §1.1: the field, `_feed_idle`, the module docstring bullet.

### §2.2 `backend/src/packages/harness/voice/realtime_models.py`

- §1.3: the setting and its `Attributes` line.

### §2.3 `backend/src/packages/harness/voice/realtime_session.py`

- §1.1 seeding; §1.2 in full; the docstrings of §1.5 (2). Google-style Chinese docstrings with `Args` / `Returns` / `Raises` on every new method and on each method whose signature changes.

### §2.4 Registration

- `backend/src/conftest.py`, `scripts/bench_core.py`, `tests/realtime_fakes.py` (`realtime_settings()` and §1.4), then the two regeneration commands of §0.2.

### §2.5 Tests

- `tests/unit/test_realtime_vad.py`, `tests/unit/test_realtime_session_streaming.py`, `tests/unit/test_realtime_session.py`, `tests/unit/test_realtime_models.py` — §3.

### §2.6 Docs

- `docs/backend/realtime-voice.md` — §1.5 (1).

---

## §3 Tests

### §3.1 Targeted command (the implementer runs this, the two regeneration commands of §0.2, `cd backend && pixi run lint` and `cd backend && pixi run typecheck` — nothing else)

`cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_realtime_vad.py src/tests/unit/test_realtime_session.py src/tests/unit/test_realtime_session_streaming.py src/tests/unit/test_realtime_models.py -q --asyncio-mode=auto` → exit 0, 100 passed (83 + 17).

### §3.2 Cases

T14, `tests/unit/test_realtime_vad.py` (frames are built with distinct amplitudes where identity matters):

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_speech_start_carries_candidate_preroll_frames` | debounce 2; loud A then loud B | the second result's single event is `SPEECH_START` with `preroll_frames == (A,)`; `current_audio() == A + B` |
| `test_speech_start_with_single_frame_debounce_carries_no_preroll` | debounce 1; one loud frame | `preroll_frames == ()` |
| `test_preroll_excludes_candidates_cleared_by_a_quiet_frame` | debounce 2; loud, silence, loud X, loud Y | `preroll_frames == (X,)` |
| `test_segment_events_carry_no_preroll` | after speech start, silence until the segment closes | the `SEGMENT_READY` event has `preroll_frames == ()` |

T14, `tests/unit/test_realtime_session_streaming.py`:

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_stream_asr_handshake_replay_feeds_stream_once_only` (updated) | unchanged arrangement (6 frames, gated handshake, test debounce 2) | during the handshake `len(pending) == len(frames)` and `pending[-1] == frames[-1]`; after the gate `handle.fed == frames` |
| `test_preroll_frames_respect_the_connect_buffer_bound` (new) | `vad_start_consecutive_frames=60`, `vad_max_segment_ms=60_000`, gated handshake; 60 loud frames; gate opened | `handle.fed == frames[10:]` (50 frames, each once — 59 candidate frames are seeded, the newest 50 kept, then the confirming frame displaces the oldest); `speech_starts == 1` |

`test_stream_asr_handshake_buffer_replays_last_fifty_once` (395-422) passes unchanged: the seeded `frames[0]` is the oldest frame of the window and is dropped by the drop-oldest rule, so the fed frames are still `frames[-50:]`.

T9, `tests/unit/test_realtime_session.py` (`SessionHarness`; segment N is produced by `[loud, loud, silence]` frames; texts are set per filename; the default parked sleeper is used unless stated; every wait goes through `wait_until` or the transport's `wait_for`):

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_later_segment_waits_for_earlier_segment_still_transcribing` | gate on `seg-1.wav`; texts 第一句 / 第二句; segment 2's `final_transcript` arrives first (its speech start registers a phase-reset interruption and leaves the era unchanged) | `chat.calls == []` while segment 1 is held; after the gate opens `chat.calls == ["第一句", "第二句"]`; `active_task_count == 0` after `request_end()` |
| `test_reorder_wait_releases_held_segment_when_bound_passes` | `SteppedSleeper`; gate on `seg-1.wav`; segment 2 held; `wait_until(pending >= 2)`; `fire(advance_ms=2500)` | `chat.calls == ["第二句"]` before the gate opens; `sleeper.requested.count(2.0) >= 1` (the waiter asked for the full bound at least once — a transcription that ends during the hold re-creates the waiter, so it can be requested twice); exactly one WARNING record issued by `_try_start_next_turn` (the release after the bound); after the gate and the first turn's reply, `chat.calls == ["第二句", "第一句"]` |
| `test_reorder_wait_releases_exactly_at_the_bound` | as above, but first `fire(advance_ms=1999)` — the waiter wakes, asks for the remaining one millisecond and parks again; the case waits for that re-park (`pending` counts only calls still parked) — then `fire(advance_ms=1)` | after the first `fire`: `chat.calls == []` and `sleeper.requested.count(0.001) == 1`; after the second: `chat.calls == ["第二句"]` and `sleeper.requested.count(2.0) >= 1` |
| `test_earlier_segment_transcription_failure_releases_held_segment_at_once` | gate and `asr_failure()` on `seg-1.wav`; segment 2 held; gate opened | exactly one recoverable `error`, one `final_transcript`; `chat.calls == ["第二句"]` with no time passing |
| `test_zero_bound_keeps_completion_order` | `SessionHarness(segment_reorder_timeout_ms=0)`; gate on `seg-1.wav`; segment 2's transcript arrives | `chat.calls == ["第二句"]` before the gate opens, and no WARNING record from `_try_start_next_turn` (nothing waited, so nothing is logged) |
| `test_utterance_that_interrupts_a_turn_is_answered_before_older_pending` | gates on `seg-1.wav` and `seg-2.wav`; both segments spoken back to back; gate 1 opened → turn 1 (`第一句`); gate 2 opened → segment 2's transcript is queued behind turn 1; segment 3 spoken → its speech start interrupts turn 1; its transcript follows | `chat.calls == ["第一句"]` while turn 1 runs; then `chat.calls == ["第一句", "第三句"]` at once; after one reply `["第一句", "第三句", "第二句"]` |
| `test_newer_era_utterance_is_not_held_by_older_era_transcription` | `SteppedSleeper`; gate on `seg-1.wav`; segment 2 held and released by the bound (`fire(advance_ms=2500)`) → turn 1 (`第二句`); segment 3 spoken → interrupts turn 1; its transcript follows while segment 1 is still gated | `chat.calls == ["第二句", "第三句"]` without another `fire`; after one reply and the gate, `["第二句", "第三句", "第一句"]` |
| `test_close_during_reorder_wait_leaks_no_tasks` | gate on `seg-1.wav` (never opened); segment 2 held; `push_disconnect()` | session ends with reason `transport_closed`; `chat.calls == []`; `active_task_count == 0` |
| `test_close_preemption_during_reorder_wait_leaks_no_tasks` | `SessionHarness(idle_timeout_ms=1000, max_session_ms=2000, segment_reorder_timeout_ms=10_000)`; `SteppedSleeper`; gate on `seg-1.wav` (never opened); segment 2 held; `end` pushed so the session drains on the gated transcription; `wait_until(pending >= 2)`; `fire(advance_ms=2500)` — the watchdog's idle check requests the close and the drain is preempted | closed with reason `idle_timeout`; `chat.calls == []`; `active_task_count == 0`; `session._pending_utterances == []` |
| `test_end_drain_generates_in_segment_order` | gate on `seg-1.wav`; segment 2 held; `end` pushed; gate opened; two replies fed | `chat.calls == ["第一句", "第二句"]`; closed with reason `client_end` |

`tests/unit/test_realtime_models.py`, in the file's style:

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_segment_reorder_timeout_defaults_to_two_seconds` | the default settings | `segment_reorder_timeout_ms == 2000` |
| `test_segment_reorder_timeout_bounds` | 0 and 30000 accepted; 30001 rejected | accepted / `ValidationError` |

Assertions name `chat.calls` texts, message types, counts and closed reasons only — no log prose (prose-pin ratchet). All new cases are `async def`; every helper gets a Chinese docstring. The seven reorder cases end with `_wait_state_after(harness, "listening", mark)` on a mark taken right before the last reply, because a plain `_wait_state(harness, "listening")` cannot fail there (the phase-reset interruption has already sent a `listening` state). Warnings are observed through a loguru sink that keeps the records whose level is WARNING and whose origin function is `_try_start_next_turn` — a filter on machine values, no message text.

### §3.3 Mutation matrix (observed by the main agent, then reverted)

Rows 1-16 were observed on the tree of the implementation commit `96bba3c`; the reviewer of the first round re-observed all sixteen on `0bcda42` with the same result. Rows 17-19 were added after the first review round and observed on the tree of commit `06477a0`, where rows 4 and 12 were re-run with the same result as before. Row 20 was added after the second review round and observed on the tree of commit `c179606`, where rows 12 and 17-19 were re-run with the same result. Rows 1-14 run the §3.1 command (100 cases); row 15 runs `cd backend && pixi run conftest-env`; row 16 runs `cd backend && pixi run docs-truth`. Each run was made from a backup copy of the mutated file, and an empty `git status --short` was confirmed after every row.

| # | Mutation | Observed |
|---|---|---|
| 1 | `_feed_idle` emits `preroll_frames=()` | 4 failed, 96 passed: the two preroll-carrying cases of `test_realtime_vad.py` (the single-frame case expects `()` and stays green), the updated and the new streaming case |
| 2 | `_feed_idle` includes the confirming frame (`tuple(self._candidate)`) | 5 failed, 95 passed: the three preroll cases of `test_realtime_vad.py`, the updated and the new streaming case |
| 3 | the session ignores `preroll_frames` (no seeding) | 2 failed, 98 passed: the updated and the new streaming case |
| 4 | seeding without the 50-frame cut | 1 failed, 99 passed: `test_preroll_frames_respect_the_connect_buffer_bound` |
| 5 | sort key `segment_seq` only | 1 failed, 99 passed: `test_utterance_that_interrupts_a_turn_is_answered_before_older_pending` |
| 6 | sort key `(interrupt_seq, segment_seq)` ascending | 1 failed, 99 passed: the same case |
| 7 | the era never advances (`_trigger_barge_in` without the increment) | 2 failed, 98 passed: the same case and `test_newer_era_utterance_is_not_held_by_older_era_transcription` |
| 8 | `blocked` ignores the era | 1 failed, 99 passed: `test_newer_era_utterance_is_not_held_by_older_era_transcription` |
| 9 | `_on_transcribe_done` without `_try_start_next_turn()` | 1 failed, 99 passed: `test_earlier_segment_transcription_failure_releases_held_segment_at_once` |
| 10 | `_on_transcribe_done` without discarding the key | 9 failed, 91 passed: the same case and eight existing cases — a stale key holds every later utterance forever (`test_barge_in_disabled_keeps_playback_and_turn_completes`, `test_asr_failure_is_recoverable_and_session_continues`, `test_asr_budget_exhausted_mid_session_is_recoverable`, `test_vad_barge_in_survives_pending_transcription`, `test_later_segment_waits_for_earlier_segment_still_transcribing`, `test_utterance_that_interrupts_a_turn_is_answered_before_older_pending`, `test_end_drain_generates_in_segment_order`, and `test_stream_asr…` sibling file's `test_barge_in_cancels_inflight_stream_asr_and_tts`) |
| 11 | `_maybe_finish_turn` without `_try_start_next_turn()` | 6 failed, 94 passed: `test_later_segment_waits…`, the two bound cases, `test_zero_bound…`, `test_utterance_that_interrupts…`, `test_end_drain…` |
| 12 | bound comparison `<=` instead of `<` | 2 failed, 98 passed: `test_reorder_wait_releases_exactly_at_the_bound` and `test_zero_bound_keeps_completion_order` |
| 13 | `_cancel_inflight_turn(drop_pending=True)` keeps the buffer | 1 failed, 99 passed: `test_close_preemption_during_reorder_wait_leaks_no_tasks` |
| 14 | `_deliver_transcript` enqueues a constant sequence | 8 failed, 92 passed: every reorder case in which two utterances are compared by sequence at one time (`test_later_segment_waits…`, the two bound cases, `test_earlier_segment_transcription_failure…`, `test_newer_era…`, both close cases and `test_end_drain…`); `test_utterance_that_interrupts…` survives, because its utterances differ by era |
| 15 | `backend/src/conftest.py` without the hard override | `conftest-env`: `登记表 env 键 241；conftest 硬覆盖 240`, result FAIL |
| 16 | generated block not regenerated | `docs-truth`: `env 分节表漂移` |
| 17 | the waiter sleeps `remaining_ms` seconds instead of `remaining_ms / 1000` | 2 failed, 98 passed: both bound cases (`sleeper.requested.count(2.0) == 1`) |
| 18 | the timeout warning is emitted regardless of the bound (`if blocked:`) | 1 failed, 99 passed: `test_zero_bound_keeps_completion_order` — one WARNING record where none is allowed |
| 19 | the timeout warning is never emitted (`if False:`) | 1 failed, 99 passed: `test_reorder_wait_releases_held_segment_when_bound_passes` |
| 20 | the bound releases one millisecond early (`waited_ms + 1 < timeout_ms`) | 1 failed, 99 passed: `test_reorder_wait_releases_exactly_at_the_bound` — the mutation the second review used to show that the one-millisecond-short step was vacuous before the fix |

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 100 passed |
| Generated artifacts | `pixi run gen-examples`; `--sync-docs` | only the new key appears in the example env file and in the `config.md` block |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` (after the assertion baseline refresh) | exit 0; `conftest-env` and `docs-truth` pass; comment gate `violations=0`; ends with `[prose_pin_check] 报告完成` |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | `All checks passed`; `Success: no issues found` |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0; 3878 passed (3861 + 17); every `harness/voice` group ≥ 80 % |
| Mutations | §3.3 | every row red for the stated reason; `git status --short` empty after each |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice r5-1a-voice` | 8/8 PASS on the final tree |

Acceptance narrative for the LEDGER: "While no earlier stream handshake is in flight, the streaming transcript now starts at the first candidate frame of the utterance. Replies follow speech order within one interruption era — a reply waits for an earlier segment that is still transcribing for at most `REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS`, a reply that reaches the bound is released in the available order, and an utterance that interrupts a turn is still answered first."

---

## §5 Risks and mitigations

1. **A held reply is delayed by up to the bound** when an earlier segment transcribes slowly. Default 2 s; deploy-time setting; 0 disables the wait. This is the intended trade of the ledger row.
2. **The turn-interruption behaviour must not change.** Guaranteed by construction (the era counts turn-cancelling interruptions only) and pinned by the two interruption cases of §3.2 and rows 5-8 of the matrix.
3. **Up to `start_consecutive_frames - 1` extra frames are fed to the stream first** (at most 49 kept by the bound). They are audio the batch path always had.
4. **The reorder waiter is a spawned task.** It is registered by `_spawn`, cancelled when a turn starts or the buffer is dropped, and gathered by `_finalize`; `test_close_during_reorder_wait_leaks_no_tasks`, `test_close_preemption_during_reorder_wait_leaks_no_tasks` and the existing leak assertions cover it.
5. **`end` drain with a stuck transcription** waits as long as today (no bound on transcription itself) — unchanged.
6. **A new setting moves the evidence hash** (the example env file, `config.md`) and changes nothing else outside the voice unit.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1 and the regeneration commands of §2.4, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new test is `async def` (sync-test ratchet baseline is 0); no sleep-and-hope — wake-ups go through `wait_until` and the `SteppedSleeper`.
- **1.5 / 15.x**: Google-style Chinese docstrings; no metadata in comments (no date, no slice identifier such as R5-1a / T14 / T9, no ledger reference); read the whole docstring or comment block before editing it; no mechanical replacement.
- **6**: the new setting goes through the registration path of §0.2; the generated files are regenerated, never edited.
- **16**: evidence files stay in `docs/evidence/` (git-ignored); nothing there is created by the implementer.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `gates`, or any gate other than the named commands — the main agent does that.
- Do **not** create any new file.
- **Whitelist (edit only these)**: `backend/src/packages/harness/voice/realtime_vad.py`, `backend/src/packages/harness/voice/realtime_session.py`, `backend/src/packages/harness/voice/realtime_models.py`, `backend/src/conftest.py`, `backend/src/tests/realtime_fakes.py`, `backend/src/tests/unit/test_realtime_vad.py`, `tests/unit/test_realtime_session_streaming.py`, `tests/unit/test_realtime_session.py`, `tests/unit/test_realtime_models.py`, `scripts/bench_core.py`, `docs/backend/realtime-voice.md`; regenerated only: the example env file, `docs/backend/config.md`.
- **Out of scope**: every other module, `docs/LEDGER.md`, `scripts/.assertion_baseline.json`, `frontend/`, `backend/src/app/`.

---

## §7 Review record

### Main-agent review before Oracle (on the implementer's first delivery)

The implementer reported four deviations from the first version of this task book; the main agent judged each before any gate ran:

| Deviation | What it was | Disposition |
|---|---|---|
| 1 | An extra `await self._cancel_inflight_turn(drop_pending=True)` in `_finalize`, added so that the disconnect case could assert `session._pending_utterances == []` | Returned — production code for a test assertion; a disconnect never reaches the drain and a closed session is discarded. The call is gone, the disconnect case no longer asserts dead state, and the new case `test_close_preemption_during_reorder_wait_leaks_no_tasks` pins the clearing on the path where it really runs (§1.2, §3.2) |
| 2 | The timeout warning is emitted only when the bound is greater than 0 | Accepted — with a bound of 0 nothing waited, so a warning on every blocked release would be noise (§1.2) |
| 3 | An unreachable fallback branch in `_handle_segment` (comment: `正常流程不会出现`) that re-read the counters for mypy | Returned — dead code in trusted code; the three-way condition of §1.2 narrows the locals without it, and the implementer confirmed that strict mypy accepts it |
| 4 | The two direct `_transcribe_segment` calls of the existing `test_transcribe_segment_tolerates_empty_and_short_pcm` follow the new keyword-only signature | Accepted — a mechanical consequence of the mandated change; assertions untouched (§0.2) |

Consequences: the case count moved from 16 new to 17 new (100 passed), and matrix row 13 targets the new case.

### Oracle review, round 1 — `ee1295f..0bcda42` (38 minutes, read-only)

Verdict **PASS**: 0 P0, 0 P1, 2 P2, 10 P3, plus four observations outside the slice. The reviewer re-ran the targeted suite, lint, typecheck, the root gates and the coverage gate, re-observed all sixteen matrix rows with byte-exact restores, and ran interleaving probes on both the pre-slice tree and this one. The project rule that a PASS tree must not be changed afterwards makes the findings below mandatory before the next round.

| Finding | What it was | Disposition |
|---|---|---|
| P2 F1 | No case observed the duration the waiter asks the sleep face for: `SteppedSleeper` ignored its argument, and sleeping `remaining_ms` seconds instead of `remaining_ms / 1000` passed the whole suite | Fixed: `SteppedSleeper.requested`; both bound cases assert `requested.count(2.0) == 1` (§1.4, §3.2); matrix row 17 |
| P2 F2 | The claim "the stream receives candidate frames, confirming frame and handshake-window frames, each exactly once" does not hold on a path that already existed before the slice: a stream handshake of an earlier segment still in flight when the next speech starts | Not fixed here — a different cause with its own repair (first-finished handshake must not clear another segment's buffer). The claims are narrowed (Summary 2, §0.1, the `_start_stream_asr_if_available` docstring), and the defect is recorded as ledger T35 for the user's decision (constraint 2.3) |
| P3 F3 | Seven new cases ended with `_wait_state(harness, "listening")`, which cannot fail at that point | Fixed: `_wait_state_after` on a mark taken before the last reply (§3.2) |
| P3 F4 | The bound was pinned from one side only | Fixed: the 1999-millisecond step in `test_reorder_wait_releases_exactly_at_the_bound` |
| P3 F5 | The failure case did not pin the number of `error` messages | Fixed: exactly one |
| P3 F6 | Docstring wording: "回放" where the frames are seeded; "超过 / 未超" where the code releases at `>=` | Fixed (§1.5 (2)) |
| P3 F7 | `realtime-voice.md` line 365 said reply order equals speech order without the two stated exceptions | Fixed (§1.5 (1)) |
| P3 F8 | `realtime-voice.md` line 62 said a turn starts "when the slot is free", which is not the trigger | Fixed (§1.5 (1)) |
| P3 F9 | Task book: matrix row 14 misnamed the failing cases; the line range of `_request_generation` was off by one | Fixed (§0.2, §3.3) |
| P3 F10 | The mitigation row of the LEDGER still described completion order | To be rewritten with the slice record in the LEDGER |
| P3 F11 | `_ensure_reorder_waiter` had an unreachable `else ""` branch; `PendingUtteranceModel` lives in the session file (constraint 18 read literally) | The branch is gone (`segment_id` is passed in, §1.2); the placement follows the `TtsSentenceJobModel` precedent and stays |

Observations outside the slice, recorded in the LEDGER for the user's decision (constraint 2.3): O1 — after a manual barge-in, or an interrupting speech that the VAD discards, queued utterances stay queued until the next transcript arrives, and an `end` sent meanwhile spins the drain loop until the idle timeout closes the session without them (ledger T36); O2 is F2's defect (T35); O3 — the doc sentence that the client aligns by `segment_id` predates the slice and stays; O4 — `_ensure_reorder_waiter` re-creates a live waiter when the head has not changed, which is harmless (the deadline can change only with the head).

### Oracle review, round 2 — `0bcda42..31e9674` (37 minutes, read-only)

Verdict **PASS**: 0 P0, 0 P1, 2 P2, 3 P3. The reviewer re-ran the suite, lint, typecheck, the root gates and the coverage gate, re-observed rows 17-19 (and 4, 12) with byte-exact restores, and probed the sleep face and the stale-handshake path.

| Finding | What it was | Disposition |
|---|---|---|
| P2 | The one-millisecond-short step of `test_reorder_wait_releases_exactly_at_the_bound` was vacuous: `SteppedSleeper.pending` counted released calls until their coroutines resumed, so the wait after the first `fire` returned at once and the second `fire` landed before the waiter woke — the waiter never saw 1999, and a mutation that releases one millisecond early still passed | Fixed: `pending` counts only futures that are neither released nor cancelled; the case asserts the one-millisecond request and waits for the real re-park (§1.4, §3.2); matrix row 20 |
| P2 | The record overstated T35: the later segment is not cut short — it never gets a stream connection of its own, falls back to batch (complete transcript) and loses the streaming partials without a counted degradation | Fixed in the LEDGER row and in §0.1; the candidate fix gained its missing half |
| P3 | `requested.count(2.0) == 1` held only by event-loop order: a transcription that ends during the hold re-creates the waiter, so the bound can be requested twice | Fixed: `>= 1` |
| P3 | The module docstring of `realtime_session.py` still said a turn starts "when the slot is free" | Fixed: it carries the trigger sentence of the documentation |
| P3 | Task book nits — the matrix size in Summary 10, the list of rows the first reviewer re-observed, "same result as before" for a row that had no before, one line number, a pseudo-call without `segment_id`, the unqualified "each exactly once" of §1.1 | Each fixed |

The reviewer judged the disposition of F2 (not repaired here, recorded as T35 for the user) correct under constraints 20 and 2.3. On the count of round 1: its "10 P3" lists nine rows because F11 merged two nits.

### Oracle review, round 3 — `31e9674..45e5cab` (24 minutes, read-only)

Verdict **PASS**: 0 P0, 0 P1, 0 P2, 1 P3; the reviewer stated that the tree could ship as it was. The reviewer traced the one-millisecond-short step on the event loop (eight identical runs), audited all five `pending >= 2` waits (each returns where exactly two calls are parked), re-observed rows 20, 17 and 12, re-measured the stale-handshake defect on this tree and on a copy of `ee1295f`, and checked the assertion baseline file by file (246 files, 10565 asserts — not inflated).

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The class docstring of `SteppedSleeper` still described `pending` as excluding only cancelled calls — the reading behind the vacuous step of round 2 — while the property and §1.4 already said that released calls are not counted either | Fixed: the class docstring now says so and adds that after a `fire` one has to wait for `pending` to rise again to have waited for the re-park |

The reviewer's optional note — the T35 row should mention that the throttled batch partials of the next segment are suppressed while the stale handshake is in flight — is applied to the LEDGER row.

### Oracle review, round 4 — `45e5cab..a3bd628` (6 minutes, read-only, narrow)

Verdict **PASS**: 0 P0, 0 P1, 0 P2, 0 P3. The reviewer confirmed that the docstring fix is true to the class, that the round-3 record and the extended T35 row match what was measured (it re-measured the stale-handshake window: zero partial transcriptions of the next segment while a stale handshake is in flight, against three in a control without the stale handshake), and that the tree is behaviourally identical to the one that passed round 3 (the only non-documentation change is one docstring; targeted suite 100 passed, full suite 3878 passed, `harness/voice` 93.1 %). Its statement: the tree may ship unchanged; what remains is the closing documentation — this record and the LEDGER slice record.
