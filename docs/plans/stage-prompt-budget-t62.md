# The dream's merge and diary prompts are trimmed to the dream entry's budget (T62)

## 0. Summary

The dream job's merge stage renders the selected candidates and up to fifty existing topics into one system message; its diary stage renders up to two hundred of the day's events (sixty thousand characters). Neither looks at the dream entry's input budget. For a small dream entry both prompts are refused by the gateway's final check before anything is sent — the merge prompt at 22,389 tokens, the diary at 60,979, against an input budget of 12,288. Slice 25 trimmed the candidates only. The user decided, 2026-12-15, to open this slice: both prompts now keep the longest prefix of their own order that fits the budget.

## 1. Measured before the fix (main agent; tree `f373b0d`)

`probe_pre.py` (`/tmp/opencode/t62-probe/probe_pre.log`): the real gateway over a mocked transport (the gateway test file's helpers, as slice 25's probe did) and the dream's real renderers; a small dream entry of 16384 / 12288 / 2048 and the example configuration's of 131072 / 122880 / 8192 (`backend/config.example.yaml:53-55`).

**1.1 The defaults and the templates.** Topic limit 50; diary episodes 200; diary characters 60,000; 500 characters per event. Rendered empty: merge 414 tokens, diary 112, facts 434, skills 537; 500 CJK characters estimate to 500 tokens.

**1.2 Slice 25's cap.** For an input budget of 12,288 the candidate cap is 22 (the fixed part is the larger of the facts and skills templates, 537).

**1.3 The merge prompt.** With 22 candidates and no topics: 12,887 characters, 11,783 tokens. With 22 candidates and 50 topics of 200 characters: 24,573 characters, 22,389 tokens; with topics of 1,000 characters: 62,389 tokens.

**1.4 The diary prompt.** With 200 events of 500 characters the sampler keeps 120 and drops 80; the prompt is 63,954 characters, 60,979 tokens.

**1.5 Through the real gateway.** The small entry: the merge prompt 「提示词超出模型上下文：prompt_tokens=22389 + max_tokens=2048 > max_context_length=16384」, `VALIDATION_ERROR`, no request sent; the diary prompt the same at 60,979 tokens, no request sent. The large entry: both sent, one request each.

**1.6 What the small entry holds.** Beside 22 candidates, at most 2 topics of 200 characters stay within 12,288 tokens; 50 topics without any candidate are 11,021 tokens. At most 24 events of 500 characters stay within 12,288 tokens.

**1.7 Where the pieces are.** The constants (`memory/dreaming_models.py:78`, `:80`, `:82`); the samplers (`memory/dreaming_prompts.py:241-257` `select_prompt_topics`, most recently updated first; `:260-286` `select_diary_episodes`, chronological); the renderers (`:379-403` `render_merge_prompt`, which samples the topics again at `:402`; `:452-488` `render_diary_prompt`, which samples again at `:484`); the call sites (`memory/dreaming.py:1084` the fifty-topic sample, `:1168` the diary sample, `:1591` the merge send, `:1717` the diary send); slice 25's wiring (`:1109-1134`: the budget from `resolve_limits`, the cut by `_cut_candidates_to_budget_cap` at `:453-478`, the reason `DREAM_BUDGET_SKIP_REASON` at `:254`); the formula (`llm/limits.py:476-490` `budget_candidate_cap`, which subtracts `input_reserve_tokens` at `:382-391`).

**1.8 What has no cap.** A curated topic's content has no maximum (`memory/dtos.py:312`) and is rendered verbatim (`dreaming_prompts.py:340`): a count cannot bound the topics block — only the rendered prompt can.

**1.9 The pins.** Three tests assert the samplers' own caps (`backend/src/tests/unit/test_dreaming_prompts.py:178`, `:193`, `:205`); they stay green while the samplers keep their signatures and defaults. The end-to-end precedent is `test_dreaming.py:1686` (a fake gateway with `resolve_limits`; the small entry keeps 22 candidates). The documents: `docs/backend/memory.md:722-728` (the caps table), `:690` (slice 25's budget row), `:853` (the test inventory).

## 2. Design

**2.1 Two pure functions, measured on the rendered prompt.** In `dreaming_prompts.py`: `fit_merge_topics_to_budget(candidates, topics, *, input_budget_tokens)` returns the longest prefix of `topics` — the order `select_prompt_topics` gave them — for which `render_merge_prompt(candidates, prefix)` stays within the input budget minus its reserve (`input_reserve_tokens`); and `fit_diary_episodes_to_budget(persona_name, day_episodes, *, input_budget_tokens)` returns the longest chronological prefix whose rendered diary prompt stays within the same room. Each returns the kept list and the number cut. Zero is an answer for both.

**2.2 The wiring.** In `_run_phases`, after slice 25's cut (the budget is already in hand): the merge receives the fitted topics — the relevance hits keep the fifty-topic sample, as today; the diary receives the fitted prefix after the sampler's own caps, and when nothing fits the stage is skipped with a log line — today it runs whenever diary is enabled and the day has trusted events.

**2.3 No candidate is cut here, and no decision is written.** Slice 25's cap already bounds the candidates: beside no topic their merge prompt is 11,783 tokens, within the 12,288 input budget. Topics and diary events are not decision subjects — a decision names a candidate event. The cuts are logged, as the cuts of the existing caps are. This departs from the sketch registered in the debt table (「被裁的记 skipped 决策」), which named a surface these items do not have.

**2.4 What stays.** The samplers' signatures and defaults (the outer caps stay: fifty topics, two hundred events, sixty thousand characters). The gate, the facts and skills stages. The templates. The order of keeping: topics most recently updated first, diary events from the start of the day.

**2.5 The documents.** The caps table of `memory.md` gains the budget rule for both stages; the budget row of the gate names them; the test inventory row is updated. One docstring made true: `DreamDecisionAction.SKIPPED` (`dreaming_models.py:114-115`) lists the reasons a candidate is skipped and does not name the budget reason slice 25 added.

## 3. Whitelist

**Source.** `backend/src/packages/harness/memory/dreaming_prompts.py`; `backend/src/packages/harness/memory/dreaming.py`; `backend/src/packages/harness/memory/dreaming_models.py` (the one docstring only).

**Documents.** `docs/backend/memory.md`.

**Tests.** `backend/src/tests/unit/test_dreaming_prompts.py`; `backend/src/tests/unit/test_dreaming.py`.

**Not allowed.** `llm/limits.py`. Any new constant. The frontend. Any baseline. Git.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- With 22 candidates and an input budget of 12,288: no topic fits (the prompt beside no topic is 11,783 tokens; the room is 12,288 − 615); 50 cut.
- With 22 candidates and an input budget of 32,768: all 50 topics of 200 characters fit; 0 cut.
- With 22 candidates and an input budget of 16,384: the count is to be measured by the search of §2.1 (the probe's figure without the reserve was 17).
- The diary with 200 events of 500 characters and an input budget of 12,288: the count is to be measured (the probe's figure without the reserve was 24).

**4.2 Cases.** Each asserts structure and machine values; no test name or docstring carries a slice identifier or a case code; a test's docstring says what it pins in one Chinese sentence.

*P — `test_dreaming_prompts.py`*

| id | case | what it pins |
|---|---|---|
| P1 | `test_fit_merge_topics_keeps_the_most_recent_that_fit` | beside 22 candidates at an input budget of 32,768 all 50 topics are kept and 0 cut; at 12,288 none is kept and 50 cut |
| P2 | `test_fit_merge_topics_cuts_from_the_oldest` | at a budget that holds some: the kept topics are the most recently updated prefix, one more would exceed the room, the rendered prompt is within it |
| P3 | `test_fit_diary_episodes_keeps_the_longest_prefix_that_fits` | the kept events are the day's first ones in order, one more would exceed the room, the rendered prompt is within it |
| P4 | `test_fit_diary_episodes_may_keep_none` | a budget too small for one event keeps nothing and cuts all |

*E — `test_dreaming.py`, the fake gateway of the precedent*

| id | case | what it pins |
|---|---|---|
| E1 | `test_run_dream_trims_the_merge_topics_and_the_diary_to_the_budget` | the small entry: the merge prompt the gateway receives holds no topic and the diary prompt holds the fitted prefix, each within the budget; the large entry: all 50 topics and the sampler's 120 events; the gate's decisions unchanged |

*D — `dreaming_models.py`*

| id | case | what it pins |
|---|---|---|
| D1 | `test_skipped_decision_reasons_name_the_budget` | the `SKIPPED` docstring names the budget reason beside the others |

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices.

| # | mutation | must turn red |
|---|---|---|
| 1 | the merge stage receives the topics unfitted | P1, E1 |
| 2 | the topics fit keeps the oldest instead of the most recent | P2 |
| 3 | the diary stage receives the events unfitted | P3, E1 |
| 4 | the diary fit keeps the latest instead of the first | P3 |
| 5 | the fits do not subtract the reserve | P2, P3 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `docs-truth`, `doc-counts`, then the two test files. From the root: `python3 scripts/count_sync_tests.py --enforce`, `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The candidates' own header.** Slice 25's cap counts 500 tokens per candidate; the merge prompt's real cost is about 517 (its header). The cap is not re-derived here.
- **Which end of the day the diary keeps.** The sampler keeps the day's first events and drops the latest; the fit keeps the same order.
- **A cap on a topic's content.** None exists; the fit is what bounds the prompt.

## 6. Record of the work and the review rounds

**Status.** The book is written; nothing is implemented. Measured before the fix on `f373b0d` (`/tmp/opencode/t62-probe/probe_pre.log`).
