# S1-a — the derivation module and the gateway

Slice 23. The first half of the limit-derivation work S1 that the hard-coded-limits audit defined (`docs/plans/hardcoded-limits-audit.md` §2–§5; `docs/plans/hardcoded-limits-verdicts.md` §Q2.1–Q2.3 and the S1 row of §Q4). Branch `feat/context-budget-derivation-s1`, off `main` `24d8850`; the tree this book was measured on is `ee60534`. No decision of the user is needed: the three points of the audit were decided on 2026-12-09, and this slice changes behaviour only where the audit said S1 would.

**Why S1 is two slices.** The audit's S1 spans seven packages and changes two default behaviours. This slice is the half that can stand on its own: the derivation module, the estimator's new home, the gateway's pure query, the `max_tokens` the request carries, the send-time refusal, the R4 rule and the two base64 caps. The other half — trimming the composition, the tool loops and the dream by the budget (formulas A-3…A-6) — is slice 25; between the two comes slice 24, T59, whose fix the user chose on 2026-12-13. Between the two, an oversized prompt is refused by the gateway with its numbers in the message, where before it was sent and refused by the endpoint.

In this book 「 / 」 inside a quote stands for a line break and 「…」 for an elision.

## 0. Summary

1. **The defect.** A model entry carries three capability fields — `max_context_length`, `max_input_tokens`, `max_output_tokens` — that nothing on the request path reads. The request body carries `max_tokens` only when someone sets it. The token estimator lives in the chat domain, where the llm domain cannot use it. Two base64 caps are computed from a code default at import, so an operator who raises the byte cap in the environment still has the upload refused at the old length.
2. **Measured.** The prompt that today's caps allow — 64 turns of 2000 characters, composed with the real `compose_messages` — is 66 messages and 128,800 estimated tokens. The example chat entry shipped with the repository allows 122,880 input tokens. Today that prompt is sent as it is, and the endpoint's 400 reaches the caller as `LLM_CALL_FAILED`.
3. **The fix.** A pure module `llm/limits.py` holds the two derivations this slice needs — the request's `max_tokens` (A-1) and the input budget (A-2) — the base64 cap formula, and the floor of rule R4. The gateway exposes `resolve_limits`, a pure query that resolves the entry the way a chat request does and returns the budget without sending; before every send it sets `max_tokens` by A-1 and refuses a prompt that cannot fit. `LlmConfig` gains R4. The estimator moves to `core/text_tokens.py` with no re-export. The two base64 caps derive from the effective settings.
4. **Behaviour that changes, both named by the audit.** Every chat-completion request carries `max_tokens` — the caller's, else the entry's default, else `max_output_tokens`, never above `max_output_tokens`. And a prompt that cannot fit is refused before it is sent.

## 1. Measured before the fix (main agent; tree `ee60534`)

The probe is `probe_pre.py` and its output `probe_pre.log`, under `/tmp/opencode/s1-probe/`; the two base64 caps were measured with `probe_base64.py`, output `probe_base64.log`.

**The request body today** (`build_chat_request_body`, `llm/llm_models.py:777`): with no params its keys are `logprobs`, `messages`, `model`, `prompt_logprobs`, `top_logprobs`; with a temperature it gains `temperature`; `max_tokens` is written only when it is passed — 「if params.max_tokens is not None: / body["max_tokens"] = params.max_tokens」 (`:874-875`). No production caller passes it: outside its own class and the tests, `ChatRequestParams(` is built in two places at run time — the intimate channel's entry default, a temperature (`config/model_resolver.py:378`), and the compliance retry's baseline, empty when built (`chat/compliance_guard.py:155`).

**The merge rule today** (`LlmGateway._merge_entry_default_params`, `llm/gateway.py:713-739`, called at `:542` and `:815`): with an entry whose `default_params.max_tokens` is 100, a caller that passes nothing gets 100 and a caller that passes 64 gets 64 — the caller's value wins, the entry's default fills what the caller left unset, and when both are unset the result has no `max_tokens`.

**The three fields today.** `gateway.py` and `client.py` never read `max_context_length`, `max_input_tokens` or `max_output_tokens`. They are validated where the entry is built (`config/model_entry.py:143-171`: the three are required, `I + O ≤ C`, a default `max_tokens` no greater than `O`) and read by the admin, wizard and intimate-channel surfaces only.

**An oversized prompt today.** A 400 from the endpoint, carried through the real client with a mocked transport, reaches the caller as 「BusinessException | code=LLM_CALL_FAILED | message='LLM_CALL_FAILED' | details=['body_snippet', 'model', 'reason', 'status_code']」. The snippet is the endpoint's response text (`client.py:723`), not the prompt.

**The prompt the caps allow.** A session state filled with 64 turns of 2000 CJK characters — the window is 64 turns and 2000 characters a turn, pydantic field defaults of `ChatSessionStateModel` (`chat/chat_models.py:92-93`) — composed with the real `compose_messages` (`chat/service.py:521`) and no injected block: 「turns in state=64 | messages composed=66 | estimated_system_tokens=714 | sum of T(content) over all messages=128800」. With the example chat entry (`main-chat`: C = 131072, I = 122880, O = 8192) the input budget is `min(122880, 131072 − 8192)` = 122,880, and 128,800 is above it. `compose_messages` takes every turn of the state (`chat/service.py:665`) and nothing on the path counts.

**What R4 has to compare.** The five injected blocks with a cap, in characters: directives 2000 (`chat/prompts.py:204`), facts 1500 (`persona/facts_models.py:66`), core memory 2400 (`persona/core_memory_models.py:62`), relationship 1200 (`persona/relationship_models.py:111`), skills 2000 (`persona/skills_models.py:95`) — 「{'directives': 2000, 'facts': 1500, 'core memory': 2400, 'relationship': 1200, 'skills': 2000} | sum 9100」. The four fixed templates, estimated with the estimator: 「charter: chars=146 tokens=134 / constitution: chars=141 tokens=124 / persona contract (name of 3 CJK): chars=207 tokens=187 / output protocol: chars=223 tokens=157」 — 602 together: the sum of four estimates. One estimate of the four concatenated gives 600, since each template's Latin tail rounds up on its own; the sum is the larger and is what the floor uses. So the floor of a chat entry's `max_input_tokens` is 9100 + 602 = 9702; the example entries clear it by a wide margin.

**The base64 caps today.** `voice/voiceprint_models.py:70` 「VOICEPRINT_MAX_UPLOAD_BYTES: int = 10485760」 is the code default of the settings field `max_upload_bytes` (`:175-179`, env `VOICEPRINT_MAX_UPLOAD_BYTES`), and `:74` 「VOICEPRINT_AUDIO_BASE64_MAX_LENGTH: int = 4 * ((VOICEPRINT_MAX_UPLOAD_BYTES + 2) // 3)」 is computed from that default at import and used as the DTO's `max_length` (`:253`). `multimodal/sticker_models.py:56`, `:60`, `:148` are the same shape around 5,242,880 bytes. Measured with both byte caps raised to 20,971,520 in the environment and a payload of 14,000,000 characters: 「[voiceprint] effective byte cap in the environment=20971520 | the DTO's max_length=13981016 / [voiceprint] refused: String should have at most 13981016 characters (at ('audio_base64',))」 — and the same for the sticker, refused at 6990508. The third site, `voice/realtime_models.py:93`, `:98`, derives from a module constant that no setting changes — the audit keeps it.

**The estimator today.** `estimate_text_tokens` is defined at `chat/world_book.py:114-131` with its helper `_is_cjk_char` at `:95-111`, exported at `:83`, used at `world_book.py:350` (the world book's budget) and imported by `chat/service.py:368` for its own use at `:712` and listed again in that module's `__all__` at `:430`. It is the only estimator in the backend. One test imports it, through the service's re-export (`tests/unit/test_chat_service.py:29-33`).

**What exists already.** `tests/unit/test_llm_models.py::test_build_body_non_stream_minimal` and `::test_build_body_unset_params_absent` assert that the builder writes no `max_tokens` when the params have none — true of the builder after this slice too, since the default is set in the gateway. `tests/unit/test_base64_payload_bounds.py` holds five tests around the two caps, among them `test_dto_caps_derive_from_settings_defaults`, which pins the settings default to the code constant. No test covers the three fields on the request path.

## 2. Design

**`core/text_tokens.py`** (new). `estimate_text_tokens(text: str) -> int` and its helper `_is_cjk_char` move from `chat/world_book.py` unchanged — CJK one token a character, the rest four characters a token, rounded up. `chat/world_book.py` deletes the two definitions and the `__all__` entry and imports the function; `chat/service.py` imports it from core for its own use and drops it from its `__all__`. No module re-exports it (hard rule 15.1).

**`llm/limits.py`** (new; pure — it imports `core.text_tokens`, `llm.llm_models` and pydantic, nothing else):

- `ContextBudgetModel`: `max_context_length`, `max_input_tokens`, `max_output_tokens`, `request_max_tokens`, `input_budget_tokens`.
- `request_max_tokens(requested: int | None, output_cap: int) -> int` — A-1: `requested` when it is set, else `output_cap`; then never above `output_cap`; at least 1.
- `input_budget_tokens(max_input: int, max_context: int, request_max_tokens: int) -> int` — A-2: `min(max_input, max_context − request_max_tokens)`.
- `limits_for_request(max_context: int, max_input: int, max_output: int, params: ChatRequestParams | None) -> tuple[ContextBudgetModel, ChatRequestParams]` — the caller's `max_tokens`, else the entry default's, else the output cap, cut to the cap; returns the model and the params with that `max_tokens` set.
- `prompt_text_tokens(messages: Sequence[ChatMessageModel]) -> int` — the estimator over every text: a string content whole, the text parts of a content-part list, and nothing for an image or audio part.
- `base64_length_cap(byte_cap: int) -> int` — `4 × ceil(byte_cap / 3)`, written `4 * ((byte_cap + 2) // 3)`.
- `CHAT_INJECTION_BLOCK_TOKENS: Final = 9100` and `CHAT_FIXED_TEMPLATE_TOKENS: Final = 602` — the two numbers of §1 — and `chat_compose_floor() -> int`, their sum; `affords_chat_compose(max_input_tokens: int) -> bool`.

The two constants of R4 are the only place where this module states a fact about the chat composition, which it cannot import (llm does not depend on chat). A test holds them to the truth: it imports the five caps and the four templates and asserts the sums.

**The gateway** (`llm/gateway.py`):

- The three lines that resolve the serving entry in `chat_by_role` (`:298-300`) and in `stream_by_role` (`:350-352`) move into one private method `_resolve_entry(role, purpose, intimacy_level) -> LlmModelEntry`, called by both.
- `resolve_limits(role, *, purpose=None, intimacy_level=None, params=None) -> ContextBudgetModel`: `_resolve_entry`, then `limits_for_request` with the entry's three fields and the merged params. It sends nothing. An unbound role raises as `chat_by_role` does.
- In `_chat_for_entry` and `_stream_for_entry`, right after the merge (`:542`, `:815`): `limits_for_request` gives the params the request will carry. Before the entry gate — not counted as a breaker failure, the shape of the guard at `:823-830` — `prompt_text_tokens(messages) + request_max_tokens > max_context_length` raises `BusinessException(code=VALIDATION_ERROR)` whose message names the three numbers and whose `details` carry `prompt_tokens`, `max_tokens`, `max_context_length`, `model`. Entry-direct calls (`chat_for_entry`, `:453`) pass through the same two methods and get the same two changes.

**R4, in two places that each see what it needs.** In `LlmConfig`'s validator that already walks the bindings and the policies (`config/models.py:1934-1935`, where a fallback entry that cannot generate is refused at `:1958-1960`): an entry serves chat when it declares the chat role, or `role_bindings` binds chat to it, or a route policy whose source is chat targets a role bound to it; such an entry must have `max_input_tokens` above `chat_compose_floor()`, otherwise `ValueError` naming the entry and the two numbers. The loader turns it into `CONFIG_INVALID`, and the wizard, which builds entries through the model (`config/wizard_limits.py:323-324`), shows the same message. And in `build_intimate_entry` (`llm/intimate_router.py:39-86`), which builds the intimate channel's entry from three environment values outside `LlmConfig` and receives the same chat prompt: the same floor, refused as `CONFIG_INVALID` the way its other invalid fields are (`:81-86`). The channel ships no default for the three values — unset disables it (`llm/intimate_models.py:100-109`) — so no existing deployment turns invalid. The config layer already imports the llm package (`config/model_entry.py:41`); `llm/limits.py` imports nothing from config.

**The wizard and R4.** The back-fill's in-place re-judgement (`config/wizard_limits.py:766-803`, `_fill_refusal`) judges a gap entry through a copy that fills a missing `max_input_tokens` with 1 (`:754`, `_filled_copy`) and runs the whole file through the loader (`:537`). With R4 on the container, every candidate copy of a chat entry that lacks `max_input_tokens` is refused, and the wizard declares the entry unfixable without asking — the one flow it exists for. The first delivery of this unit did exactly that and kept its tests green by moving their fixtures from the chat role to the duty role; that is a regression hidden, and the fixtures go back. So the copy fills a chat-serving entry's missing input with `chat_compose_floor() + 1`, a value the operator could give; an entry that does not serve chat keeps 1. The validator and the wizard name the serving entries through one helper of `config/models.py`, `chat_serving_entry_names(entries, role_bindings, chat_targets)` — entry names with their roles, the bindings, and the roles that chat-sourced policies target. An answer at or below the floor is still refused by the check after the questions (`:1257`), and nothing is written; a chat-serving entry whose present `max_input_tokens` is at the floor is still unfixable, since back-fill does not overwrite a present value.

**The base64 caps.** The voiceprint and sticker DTOs drop `max_length` from the field and gain a validator that decodes the base64 and refuses a length above `base64_length_cap(VoiceprintSettings().max_upload_bytes)` — the settings class is defined in the same module (`voice/voiceprint_models.py:117`, `multimodal/sticker_models.py:88`), so the validator reads the effective environment-backed value without an import; the module cannot import the settings singleton, which imports it. The two module constants `VOICEPRINT_AUDIO_BASE64_MAX_LENGTH` and `STICKER_IMAGE_BASE64_MAX_LENGTH` are deleted. The realtime site keeps its constant, computed through `base64_length_cap`.

**Not changed.** `build_chat_request_body` — it writes `max_tokens` when the params hold one, as today. The embedding request. The daily budget, the route policies, the intimate channel's credential and temperature. What the composition sends: it still takes every turn; trimming is slice 25. The replay path.

**Documented.** `docs/backend/core.md` gains `text_tokens`; `docs/backend/llm.md` gains `limits` and the gateway's query, the `max_tokens` rule and the refusal; `docs/backend/config.md` gains R4; `docs/backend/chat.md` (`:21`, `:25`, `:223`) and `docs/backend/persona.md` (`:253`) stop saying where the estimator lives and that the service re-exports it; `docs/backend/voice.md` and `docs/backend/multimodal.md` say the cap follows the configured byte cap.

**Limits, stated.** The estimator is not a tokenizer: the refusal is an estimate, and chat templates and tool wrappers are not counted — the next slice adds the per-message allowance and the reserve. An image or audio part contributes nothing to the estimate, so a request heavy with them can still be refused by the endpoint, as today. A time-window route policy can resolve to another entry between the query and the send; the send then computes for the entry that serves, and its refusal is the one that counts.

## 3. Whitelist

- `backend/src/packages/harness/core/text_tokens.py` (new), `backend/src/packages/harness/llm/limits.py` (new)
- `backend/src/packages/harness/llm/gateway.py`, `backend/src/packages/harness/llm/client.py` (docstring only), `backend/src/packages/harness/llm/intimate_router.py`
- `backend/src/packages/harness/chat/world_book.py`, `backend/src/packages/harness/chat/service.py` (the import and the `__all__` entry)
- `backend/src/packages/harness/config/models.py` — `LlmConfig`'s validator, the helper `chat_serving_entry_names` and its import of the rule
- `backend/src/packages/harness/config/wizard_limits.py` — `_filled_copy` and `_fill_refusal` only
- `backend/src/packages/harness/voice/voiceprint_models.py`, `backend/src/packages/harness/voice/realtime_models.py`, `backend/src/packages/harness/multimodal/sticker_models.py`
- `backend/red_manifest.toml`
- `backend/src/tests/unit/test_core_text_tokens.py` (new), `test_llm_limits.py` (new), `test_llm_gateway.py`, `test_chat_service.py`, `test_config_wizard.py`, `test_base64_payload_bounds.py`, `test_voiceprint_api.py`, `test_sticker_api.py`, `test_config_loader.py`, `test_config_model_entry.py`, and any other test that the change turns red — named in the delivery's report, adapted in its intent and never moved off the behaviour it was written to pin
- `docs/backend/core.md`, `llm.md`, `config.md`, `chat.md`, `persona.md`, `voice.md`, `multimodal.md`
- `scripts/.assertion_baseline.json` — re-counted once, by the main agent

Nothing under `packages/harness/chat/` changes beyond the two files named; `duty/`, `memory/` and `frontend/` do not change.

## 4. Cases, matrix, gates

**Cases** (the names are for the matrix):

| Case | Through | Expected |
|---|---|---|
| E1 | `core.text_tokens.estimate_text_tokens` | the test that lives today in `test_chat_service.py:407-413`, moved: empty 0; four CJK 4; `abcd` 1; `你好abcd` 3; `你好abc` 3 |
| L1 | `request_max_tokens` | unset → the cap; 64 with a cap of 8192 → 64; 99999 with a cap of 8192 → 8192; a requested 0 → 1; unset with a cap of 0 → 1 — the one value the rule can give for an entry that cannot generate, which the entry rules keep off the chat path |
| L2 | `limits_for_request` with params, an entry default, neither, and a caller above the cap | A-1 and A-2 on each: the params come back with `max_tokens` set and nothing else changed; `input_budget_tokens` is `min(I, C − m)` |
| L3 | `prompt_text_tokens` | a string content; a list of a text part and an image part; an empty list |
| L4 | `base64_length_cap` | `10485760` → 13981016; `5242880` → 6990508; `65536` → the realtime constant |
| L5 | the two constants of R4 | `CHAT_INJECTION_BLOCK_TOKENS == 2000 + 1500 + 2400 + 1200 + 2000` read from the five modules; `CHAT_FIXED_TEMPLATE_TOKENS == T(charter) + T(constitution) + T(persona contract of 「大肥鱼」) + T(output protocol)` |
| G1 | `resolve_limits` | the same entry `chat_by_role` resolves: declared, bound, under a policy that hits and one that misses; an unbound role raises the same error; the five numbers; nothing is sent |
| G2 | the request the client receives, through `chat_by_role`, `stream_by_role` and `chat_for_entry` | `max_tokens` is the caller's, else the entry's default, else `max_output_tokens`; never above it; always present |
| G3 | a prompt that cannot fit | `VALIDATION_ERROR` before the gate, with the three numbers in `details`; the client is not called; the breaker records no failure; the entry still serves the next request |
| G4 | a prompt with content parts | the text parts are counted and the image part is not: two text parts that fit pass, the same text one token over the context is refused |
| R1 | `LlmConfig`, and the intimate channel's entry | a chat entry at the floor is refused with its name in the message, one above it passes; a non-chat entry below the floor passes; an entry bound to chat without declaring it is refused; an entry that a chat-sourced route policy targets is refused; the intimate entry below the floor is refused when it is built |
| R2 | the loader and the wizard | the file of R1 is `CONFIG_INVALID` whose reason names the entry; the wizard, asked to back-fill a chat entry whose present `max_input_tokens` sits at the floor, refuses before any question with the same message and writes nothing |
| W1 | the wizard's in-place copy of a gap entry (`_filled_copy`, `_fill_refusal`) | a chat-serving entry that lacks `max_input_tokens` gets the floor plus one in the copy, and the judge asks about it; an entry that does not serve chat keeps 1; a chat-serving entry whose present `max_input_tokens` is at the floor is still unfixable |
| B1 | the voiceprint and sticker DTOs | with the environment at the default, a payload of the default cap passes and one character more is refused — as today |
| B2 | the same DTOs, the byte cap raised and lowered in the environment | raised: a longer payload passes; lowered: a payload of the default size is refused |
| B3 | the API | over the cap is still a 422, at the cap the upload proceeds |

**Matrix** — each mutation must turn the named cases red, and nothing else, for the reason named:

| Row | Mutation | Must go red | Why |
|---|---|---|---|
| 1 | `request_max_tokens` returns the requested value without the cut | L1, L2, G2 | a caller can ask for more than the entry allows |
| 2 | `request_max_tokens` returns the requested value or nothing — the output cap is not the fallback | L1, L2, G2 | the request carries no `max_tokens` again |
| 3 | `input_budget_tokens` returns `max_input` — the context is not consulted | L2, G1 | a budget above what the context can hold |
| 4 | `prompt_text_tokens` counts nothing | G3, G4 | an oversized prompt is sent again |
| 5 | the gateway skips the refusal | G3, G4 | the same |
| 6 | the refusal is raised inside the gate | G3 | a prompt's fault counts against the entry's breaker |
| 7 | `resolve_limits` resolves the role without the route policies | G1 | a routed request is measured against the wrong entry |
| 8 | `affords_chat_compose` is always true | R1, R2 | a chat entry too small for its blocks is accepted |
| 9 | the two constants of R4 are lowered | L5 | the floor drifts from the composition |
| 10 | the voiceprint validator uses the code default again | B2 | the environment is ignored again |
| 11 | the sticker validator uses the code default again | B2 | the same |
| 12 | `base64_length_cap` rounds down | L4, B1 | a payload of exactly the cap is refused |
| 13 | `estimate_text_tokens` counts four characters a token for CJK too | E1, L5, G3 | the estimate is a quarter of the truth |
| 14 | the wizard's copy fills a chat-serving entry's missing input with 1 again | W1 and the wizard tests that ask about a chat entry | the wizard stops asking again |

**Gates**: the changed files' tests; the full suite; `lint`; `typecheck`; `comment-gates`; `red-probe-gate` — the two new source files each need a probe; `docs-truth`; `doc-counts`; `coverage-gates`; the root `gates` (the sync-test ratchet among them); the prose pin; the assertion baseline re-counted once for the two new test files.

## 5. Not in this slice

- **Trimming by the budget** — formulas A-3…A-6 of the audit: the composition's history window, the tool loops of chat and duty, the dream's candidate and episode caps. Slice 25.
- **The budget paging cap** (A-8) and its two copies — the audit's S6.
- **The wizard's question** for `max_input_tokens` does not name the floor; the refusal does.
- **`DREAM_MAX_CANDIDATES`** of the audit's A-6 does not exist; the cap is a field of `DreamJobConfig` — to be written so in the next slice's book.

## 6. Record of the work and the review rounds

**First delivery.** Pending.

**Next:** the first delivery, its verification and the matrix.
