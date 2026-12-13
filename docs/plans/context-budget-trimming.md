# S1-b — trimming by the budget: the composition's history window, the tool loops, the dream's candidates

## 0. Summary

- **The scope.** The second half of the limit-derivation work the audit split in two (`docs/plans/hardcoded-limits-audit.md` §2, the four formulas after the two slice 23 delivered; `docs/plans/context-budget-derivation.md:142` names this slice). Three 口径 were settled by the user on 2026-12-09 (ledger §4). No new decision is asked for.
- **Measured before the fix** (§1): nothing is trimmed by the budget anywhere. The conversation window is by turn count — 64 turns of up to 2000 characters, about 129,000 tokens for CJK-heavy turns — and a full window does not fit even the example configuration's large entry; a 16,384-token entry holds 6 turns of it. Through the real gateway a long conversation's reply fails whole (`VALIDATION_ERROR`, no request sent); a tool loop fails whole after three large tool results; the dream's fifty candidates are one 26,278-token prompt that a 16,384-token dream entry refuses.
- **The design** (§2): the audit's four formulas become three pure functions in `llm/limits.py` and their wiring. The composition, once its messages are built, keeps the longest tail of the history that fits the entry's budget — the current turn always. The two tool loops and the compliance retry blank the oldest tool results before every send until the request fits. The dream cuts its candidates to what the dream entry's budget holds, with the same skipped decision the existing cap already writes. The services obtain the budget from the gateway's pure query `resolve_limits`, which slice 23 built for this and which has had no caller.
- **A consequence, for the user to know.** A conversation longer than the entry's context no longer fails: it loses its oldest turns from the request (never from the stored history). The 64-turn window and the 2000-character cap stay as the outer limits.
- **Cases** (§4): four of the derivation module, four of the composition, five of the services and one of the dream; fourteen mutation rows.

## 1. Measured before the fix (main agent; tree `3928f92`)

**1.1 The probe.** `probe_pre.py` (`probe_pre.log`): the real gateway over a mocked transport, built with the gateway test file's own helpers (`tests/unit/test_llm_gateway.py:52` `_ok_response`, `:86` `_entry`, `:128` `_make_pool_manager`, `:150` `_gateway`); the real `ChatService` over that gateway; the dream's real prompt renderer. A small chat entry of `max_context_length` 16384, `max_input_tokens` 12288, `max_output_tokens` 1024; turns of 2000 CJK characters, the session's own cap (`chat/chat_models.py:93`).

**1.2 The window is by count.** 「[estimator] 2000 CJK chars -> 2000 tokens | 2000 latin chars -> 500 tokens」. 「[window] 100 turns appended, 64 kept (max_history_turns=64, max_turn_chars=2000, longest kept=2000)」 — the sliding window of `append_turn` (`chat/chat_models.py:123-126`). Composed without and with the injection frame: 「[compose, wrap=False] messages=65 | system block 646 tokens | whole prompt 128582 tokens」 and 「[compose, wrap=True] messages=65 | system block 646 tokens | whole prompt 129318 tokens」 — the frame costs 23 tokens a user turn (736 over 32). What fits: 「[against a 16384-token entry with an output cap of 1024] the largest history that still fits: 3 pairs = 6 turns before the current turn; the window keeps 64」; and 「[against a 131072-token entry with an output cap of 8192] the whole 64-turn window is 129318 tokens; fits=False」 — the example configuration's large entry does not hold a full window either. `compose_messages` (`chat/service.py:520`) extends the message list with every turn (`:661-664`) and reads nothing of the entry; `estimated_system_tokens` (`:711`) is an observation nobody reads.

**1.3 A long conversation fails whole.** `ChatService.reply` on the 64-turn state, through the real gateway: 「message='提示词超出模型上下文：prompt_tokens=127321 + max_tokens=1024 > max_context_length=16384（model=test-model）'」, code `VALIDATION_ERROR` — the final check of slice 23 (`llm/gateway.py:725`). 「requests the transport received=0 | turns in the state after=64 (the user turn stays)」: nothing was sent, the user turn is in the session, no assistant turn exists. A fresh session on the same entry answers (「reply='回复内容' | requests the transport received=1」).

**1.4 A tool loop fails whole.** `ChatService` with one tool whose every answer is 5000 CJK characters, the transport asking for a tool on the first four requests: 「requests the transport received=3 (messages, content chars, tool messages): [(2, 859, 0), (4, 5914, 1), (6, 10969, 2)]」, then 「message='提示词超出模型上下文：prompt_tokens=15740 + max_tokens=1024 > max_context_length=16384（model=test-model）'」. 「tool calls executed=3 | step cap=5 | turns in the state after=1 (the user turn stays, no assistant turn)」 — three results were fetched and the reply was lost; dropping the oldest result alone would have let the fourth request through. The loop (`chat/service.py:1855`, the step at `:1919`) has a step cap and no budget; duty's loop (`duty/duty_service.py:268`, the step at `:302`, `max_tool_steps` 8 at `duty/duty_models.py:79`) has the same shape.

**1.5 The dream's candidates are one prompt.** 「[defaults] max_candidates=50 | max_episodes=2000」 — `DreamJobConfig` (`memory/dreaming_models.py:160`), which `run_dream` takes by default (`memory/dreaming.py:769`). 「[the facts prompt for 50 candidates] 28647 chars, 26278 tokens | T(500 chars)=500」 — `render_facts_prompt` (`memory/dreaming_prompts.py:406`) renders every selected candidate into one system message, sent once (`memory/dreaming.py:1206`). 「the audit's cap for a dream entry with max_input 12288: about 22 (fixed part taken as 1278)」 — without the audit's reserve, and with the decorations of fifty rendered events counted as fixed. The two templates rendered empty, measured on the same tree (`templates_empty.log`): 「facts-empty 434 skills-empty 537 per-event 500 cap-12288 22 cap-32768 61」. Against a 16384-token dream entry: 「message='提示词超出模型上下文：prompt_tokens=26278 + max_tokens=2048 > max_context_length=16384（model=test-model）' | requests=0」; against a 131072-token one it is sent.

**1.6 Where the pieces are.** The composition's entry point `compose_for_generation` (`chat/service.py:733`), called by `reply` (`:1399`), `stream_reply` (`:1518`) and the swipe service (`chat/swipe.py:233`). The compliance retry sends the composition and the whole tool evidence again (`chat/service.py:1604`, the list at `:1642`; the function at `chat/compliance_retry.py:43`). The gateway's pure query `resolve_limits` (`llm/gateway.py:397`) has no caller in the code. The dream's existing cap writes a skipped decision for every candidate beyond `cfg.max_candidates` (`memory/dreaming.py:431-439`: 「分数达标但超出单次候选上限，本次未送模型」) and counts `stats.gated` (`:440`, carried at `:1072`). The request body carries the tool definitions as `{"type": "function", "function": {name, description, parameters}}` (`llm/llm_models.py:848`). Eighteen classes stand in for the gateway under the tests, and none of them has `resolve_limits`. `MessageCompositionResult` (`chat/chat_models.py:134`) is not an exported DTO; its contract test (`tests/unit/test_chat_service.py:600`) pins no field list.

## 2. Design

**2.1 Three functions and two numbers in `llm/limits.py`.** The module of slice 23, where the derivation lives.

- `MESSAGE_OVERHEAD_TOKENS = 8` and `input_reserve_tokens(input_budget) -> int` = ⌈5% of the input budget⌉ — the audit's per-message allowance and its reserve.
- `tools_schema_tokens(tools) -> int`: the estimator over the JSON of the tools array as the request body carries it (§1.6); 0 for none.
- `blank_oldest_tool_results(messages, budget_tokens, *, tools_tokens=0, marker) -> (messages, count)`: the cost of a list is the estimator over every content, plus 8 a message, plus `tools_tokens`; while the cost is over the budget and a tool message is not yet blanked, the oldest such message's content becomes the marker. A new list; the input is never mutated; only tool messages are touched; the newest is blanked last.
- `budget_candidate_cap(input_budget_tokens, fixed_tokens, per_event_tokens) -> int` = `max(1, (input_budget − reserve − fixed) // per_event_tokens)`. The event's tokens are passed in — this module cannot import the dream's constant — as the pattern of §2.1's constants already is. The audit's `min(50, …)` is the existing `cfg.max_candidates` cut, which stays.

The three functions are pure; `resolve_limits`, `limits_for_request` and the final check do not change.

**2.2 The composition keeps the tail that fits.** `compose_messages` gains two keywords, `budget: ContextBudgetModel | None = None` and `reserved_tokens: int = 0`, and passes them down from `compose_for_generation`. After the list is built — the frame applied, the current turn wrapped, the trailing system messages appended — and only when a budget is given: the cost of the non-history messages (the system block, the injection hint, the post-history instruction) is taken from the input budget together with the reserve and `reserved_tokens`; the longest tail of the history messages whose cost fits what remains is kept, and the rest is dropped from the front; the last history message, the current turn, is always kept — the audit's floor `max(·, T(当前回合))`, and the final check still refuses a turn that cannot fit on its own. `MessageCompositionResult` gains `history_turns_dropped: int = Field(default=0, ge=0)`. With no budget nothing is trimmed: every existing caller and test keeps its meaning. This is the audit's context budget written as one inequality — fixed段 and 8 × 消息条数 are simply part of the cost — and its window read from the newest turn.

**2.3 The services hand the budget in.** `ChatService` asks the gateway's pure query before composing — `resolve_limits(ModelRole.CHAT, purpose=CHAT_PURPOSE, intimacy_level=…)` with the routing inputs the send itself carries — and passes the result with `reserved_tokens = tools_schema_tokens(definitions)` when the tool face is bound (the whole face: pruning only removes). Three paths: `reply`, `stream_reply`, and the swipe service, which has a gateway of its own. The fakes in the tests gain `resolve_limits`, returning the default entry's three numbers (131072, 122880, 8192), so that no existing test changes meaning.

**2.4 The tool loops and the retry blank the oldest results first.** Before every send inside the loops — each step and the final call without tools — the message list goes through `blank_oldest_tool_results` with `input_budget − reserve` and the tool face's tokens (0 for the final call). The budget is resolved once a loop with the same routing inputs the loop's sends carry. Duty's loop is guarded the same way; its persisted `steps` keep the full results, since only the loop's list is touched. The compliance retry's list — the composition and the whole tool evidence — is guarded the same way before `chat_with_compliance_retry` is called. The marker is a constant in `llm/limits.py`, the one module both loops already import — duty imports chat's prompts, never its service module (`duty/duty_prompts.py:31`): 「〔工具结果超出上下文预算，已省略〕」.

**2.5 The dream cuts its candidates to the budget.** In `run_dream`, after `select_dream_candidates` and before the stages: the budget is resolved for the dream role; `fixed` is the larger of the two templates rendered empty (facts and skills) — 537 tokens on this tree, against 434 for the facts template; `per_event_tokens` is the estimator over `DREAM_EVENT_TEXT_MAX_CHARS` CJK characters; the cap is `budget_candidate_cap`. Candidates beyond the cap — the lowest-scoring ones, the list being sorted — get the skipped decision the existing cap writes, with the reason 「分数达标但超出梦境模型的上下文预算，本次未送模型」, and `stats.gated` counts what is left. A dream entry with a large budget caps nothing: the function's answer is above fifty.

**2.6 What does not change.** The 64-turn sliding window and the 2000-character cap (`chat/chat_models.py:92-93`, `:123-126`); persistence and replay (`chat/service.py:1259-1271`); the gateway's final check (`llm/gateway.py:725`); `CHAT_TOOL_STEP_CAP` and `max_tool_steps`; `DreamJobConfig` and `DreamRunStatsModel` — no field is added, so the contract fixture does not change; the estimator.

**2.7 Documents.** `docs/backend/chat.md:304` (the window: by count, then by the entry's budget) and `:259` (the loop's guard); `docs/backend/duty.md:76` and `:94` (the guard); `docs/backend/memory.md:689` (a second row beside the existing cap's) and `:706` (`max_candidates`, cut further by the dream entry's budget); `docs/backend/llm.md:12` and `:46` (`resolve_limits` has its callers; the module's new functions).

## 3. Whitelist

Backend source: `backend/src/packages/harness/llm/limits.py`; `backend/src/packages/harness/chat/service.py`; `backend/src/packages/harness/chat/chat_models.py` (`MessageCompositionResult` only); `backend/src/packages/harness/chat/swipe.py`; `backend/src/packages/harness/duty/duty_service.py` (`_tool_loop` only); `backend/src/packages/harness/memory/dreaming.py` (`run_dream` and one helper for the cap).

Backend tests: `tests/unit/test_llm_limits.py`, `test_chat_service.py`, `test_chat_tool_loop.py`, `test_chat_swipe.py`, `test_dreaming.py`, `test_duty_service.py`; and, for `resolve_limits` alone, every test file whose fake gateway stands under a `ChatService`, a swipe service or a dream service.

Documents: `docs/backend/chat.md`, `docs/backend/duty.md`, `docs/backend/memory.md`, `docs/backend/llm.md`.

Not allowed: `llm/gateway.py`, `llm/llm_models.py`, `core/text_tokens.py`, `chat/compliance_retry.py`, `chat/prompts.py`, `ChatSessionStateModel`, `memory/dreaming_models.py`, `memory/dreaming_prompts.py`, `duty/duty_models.py`, `duty/duty_prompts.py`, `frontend/src/test/contract/dtoSchemas.json`, every baseline, git.

## 4. Cases, matrix, gates

**4.1 The arithmetic, by hand.** The fixture rests on two measured numbers: the system block of a card with only a name is 646 tokens, and the injection frame is 23 tokens a wrapped user turn with a four-character label. A history of 32 pairs — every turn exactly 2000 CJK characters and no prefix (the probe's turns of §1.2 carried one and were 1999 tokens: 128,582 is 64 × 1999 + 646) — plus the current turn 「在吗」: the session's window keeps the newest 64 of the 65 turns, so the composition receives 64 history messages, and dropped below counts what the composition removes from those 64. Composed with the frame: the current turn costs 2 + 23 + 8 = 33, an assistant turn 2000 + 8 = 2008, a wrapped user turn 2000 + 23 + 8 = 2031, the system block 646 + 8 = 654. From the newest: 33, 2041, 4072, 6080, 8111, 10119, 12150, 14158. With no post-history instruction and no injection hint, the room for the history is `input − reserve − 654`.

| Input budget | Reserve | Room | History kept before the current turn | Messages | Dropped |
|---|---|---|---|---|---|
| 12288 | 615 | 11019 | 5 (10119; the next would make 12150) | 7 | 58 |
| 12288, `reserved_tokens` 2000 | 615 | 9019 | 4 (8111) | 6 | 59 |
| 12900 | 645 | 11601 | 5 (12150 would fit only without the reserve: 12246) | 7 | 58 |
| 13470 | 674 | 12142 | 5 (the seventh would fit only without the 8 a message: 12150 against 12150) | 7 | 58 |

The first version of this table printed 8 with 58 and 8 with 57 for its last two rows, and counted the dropped from 65: the values the mutations of §4.3 produce, not the rule's. The delivery's report caught it (§6).

**4.2 Cases.** Each asserts structure and machine values; no sentence is pinned.

| Id | Where | What it pins |
|---|---|---|
| L1 | `test_llm_limits.py` | `tools_schema_tokens`: none → 0; one definition → the estimator over its JSON in the body's shape; two → the one-definition value plus the second's |
| L2 | `test_llm_limits.py` | `blank_oldest_tool_results`, seven instances: under the budget → the same list and 0; over → the oldest tool message blanked and 1, the input list unmutated; far over → blanked until it fits; only tool messages are blanked; the newest is blanked last; `tools_tokens` is part of the cost; nothing left to blank and still over → every tool message blanked, the count returned |
| L3 | `test_llm_limits.py` | `budget_candidate_cap`, six instances — input budget, fixed, per event → the cap: (12288, 537, 500) → 22; (12288, 1278, 500) → 20; (32768, 537, 500) → 61; (122880, 537, 500) → 232; (5000, 537, 500) → 8; (1000, 537, 500) → 1 |
| L4 | `test_llm_limits.py` | `input_reserve_tokens`, six instances: 12288 → 615; 32768 → 1639; 122880 → 6144; 100 → 5; 101 → 6; 0 → 0 |
| C1 | `test_chat_service.py` | The four rows of §4.1: messages and dropped, through `compose_messages` with the budget; the kept tail is the newest; the system block is first |
| C2 | `test_chat_service.py` | A current turn larger than the whole budget is still kept — dropped is every other turn, the list is the system block and the turn |
| C3 | `test_chat_service.py` | No budget → nothing trimmed: the 129,318-token window comes out whole, dropped 0 |
| C4 | `test_chat_service.py` | `history_turns_dropped` is 0 when the budget is given and everything fits |
| S1 | `test_chat_service.py` | `reply` with the real gateway over the mocked transport, the 64-turn state on the 16384 entry: a reply comes back, one request, and its message count is the composition's |
| S2 | `test_chat_swipe.py` | The swipe's composition carries the budget: for a small entry its request is the trimmed list |
| S3 | `test_chat_tool_loop.py` | The real gateway, four 5000-character tool results on the 16384 entry: the reply comes back; a later request carries the marker where the oldest result was |
| S4 | `test_chat_service.py` | The compliance retry's request carries the marker when the tool evidence is large, and the retry is answered |
| S5 | `test_duty_service.py` | The real gateway, large results on a small duty entry: the loop runs to its end, a request carries the marker, `steps` keep every full result |
| D1 | `test_dreaming.py` | A 16384-token dream entry and fifty passing candidates: `stats.gated` is 22, twenty-eight skipped decisions carry the budget reason, and the facts prompt is sent once, holding twenty-two candidates; a 131072-token entry: gated 50, no budget decision |

The fakes gain `resolve_limits` and no case: the existing suites must pass unchanged in meaning.

**4.3 Matrix.** Fourteen rows; the counts are entered in §6.

| Row | Mutation | Must turn red |
|---|---|---|
| 1 | `compose_messages` ignores the budget | C1, C2, C4, S1, S2 |
| 2 | `input_reserve_tokens` returns 0 | L4, C1 (the 12900 row) |
| 3 | `MESSAGE_OVERHEAD_TOKENS` is 0 | C1 (the 13470 row) |
| 4 | the current turn can be dropped | C2 |
| 5 | `blank_oldest_tool_results` blanks nothing | L2, S3, S5 |
| 6 | it blanks the newest first | L2 (the newest-last instance), S3 |
| 7 | it ignores `tools_tokens` | L2 (the tools instance) |
| 8 | chat's `_tool_loop` does not call the guard | S3 |
| 9 | duty's `_tool_loop` does not call the guard | S5 |
| 10 | the compliance retry is not guarded | S4 |
| 11 | `budget_candidate_cap` answers a huge number | L3, D1 |
| 12 | it can answer 0 | L3 (the 1000 instance) |
| 13 | `run_dream` does not apply the cap | D1 |
| 14 | the swipe service composes without the budget | S2 |

**4.4 Gates.** Backend: `pixi run lint`, `typecheck`, `comment-gates`, `coverage-gates` (the whole suite), `docs-truth`, `doc-counts`, the prose pin (71), the sync-test ratchet (every new case `async def`), the root `gates`. The assertion baseline is refreshed by the main agent with the backend's python. No DTO changes, so the contract fixture's test must stay green without regeneration.

## 5. Not in this slice

- **The dream's merge and diary stages** keep their own caps — fifty topics, 60,000 characters of diary (`memory/dreaming_models.py:80-82`); the gateway's final check still refuses a prompt that cannot fit.
- **The budget paging cap** (A-8) and its two copies — the audit's S6.
- **The wizard's question** for `max_input_tokens` does not name the floor (as in slice 23).
- **T61**, registered with slice 24: an entry's startup refusal shows the generic line only.
- **The `.env` default endpoint** has no URL rule (slice 24).

## 6. Record of the work and the review rounds

**Status.** The book is committed with the tree that carries it; implementation has not begun. The tree it was measured on: `3928f92`.
