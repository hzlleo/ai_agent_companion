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

**Generated, never hand-edited.** `frontend/src/test/contract/dtoSchemas.json` — by `pixi run export-dto-schemas` from `backend/`; the docstring of D1 is carried into the contract fixture.

**Tests.** `backend/src/tests/unit/test_dreaming_prompts.py`; `backend/src/tests/unit/test_dreaming.py`.

**The main agent's, in the delivery commit.** The refreshed assertion baseline (`scripts/.assertion_baseline.json`) — never the implementer's to touch.

**Not allowed.** `llm/limits.py`. Any new constant. The frontend. Any baseline. Git.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- With 22 candidates and an input budget of 12,288: no topic fits (the prompt beside no topic is 11,783 tokens; the room is 12,288 − 615); 50 cut.
- With 22 candidates and an input budget of 32,768: all 50 topics of 200 characters fit; 0 cut.
- With 22 candidates and an input budget of 16,384: 17 topics of 200 characters kept, 33 cut (measured at the delivery — the same count the probe found without the reserve).
- The diary with 200 events of 500 characters and an input budget of 12,288: 22 kept, 178 cut (measured at the delivery; the probe's 24 was taken without the reserve).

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

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices. The table is the measured one (§6): the fifth row first written here was split in two for the executor, one anchor per function, and rows 2 and 5 gained a case each from the first run.

| # | mutation | must turn red |
|---|---|---|
| 1 | the merge stage receives the topics unfitted | P1, P2, E1 — its small instance |
| 2 | the topics fit keeps the oldest instead of the most recent | P2, P1 |
| 3 | the diary stage receives the events unfitted | P3, P4, E1 — its small instance |
| 4 | the diary fit keeps the latest instead of the first | P3 |
| 5 | the topics fit does not subtract the reserve | P1, P2, E1 — its small instance |
| 6 | the diary fit does not subtract the reserve | P3, P4 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `docs-truth`, `doc-counts`, then the two test files. From the root: `python3 scripts/count_sync_tests.py --enforce`, `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The candidates' own header.** Slice 25's cap counts 500 tokens per candidate; the merge prompt's real cost is about 517 (its header). The cap is not re-derived here.
- **Which end of the day the diary keeps.** The sampler keeps the day's first events and drops the latest; the fit keeps the same order.
- **A cap on a topic's content.** None exists; the fit is what bounds the prompt.

## 6. Record of the work and the review rounds

**Status.** Delivered on `67b1ef5`; the first round's three findings corrected — two in this book, one in the code on `1eac949`; the second round passed on `d9ef8d2`. Measured before the fix on `f373b0d` (`/tmp/opencode/t62-probe/probe_pre.log`).

**The delivery.** One implementer (deep-low); its report is kept in `.omo/handoff/t62/impl-report.md`. Six files inside §3 — three source, one document, two test files — and no assertion removed or changed. It reproduced by a command of its own the token sizes of §1.1 to §1.4 and the figure of §1.6's fifty topics (the gateway refusals of §1.5 and the two searches of §1.6 it did not repeat), and measured the two counts §4.1 had left open: 17 topics beside 22 candidates at an input budget of 16,384, and 22 diary events at 12,288 (the probe's 24 was taken without the reserve). It read the docstring of D1 through `__doc__` and asserted its five-character core, because a longer phrase from a docstring would have raised the prose-pin ratchet. Its gates: `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `docs-truth`, `doc-counts`, the two test files — 82 passed; the sync-test ratchet and the root `gates`, both exit 0. The precedent test stayed green with its numbers (22 candidates and 28 budget decisions for the small entry).

**The intake.** The source diffs read against §2: the two fits (`memory/dreaming_prompts.py:514-544`, `:547-576`) walk the prefix of the list they are given and stop when the rendered prompt exceeds the input budget minus its reserve; the wiring as delivered on `67b1ef5` (`memory/dreaming.py:1138-1143` the merge, `:1172` the hand-over, `:1187-1198` the diary with its skip and cut logs); the docstring of D1 (`memory/dreaming_models.py:115`). The two test diffs removed two import lines only. One consequence the book had not listed: the docstring of D1 is carried into the frontend's contract fixture, and the whole suite went red once on `test_dto_schema_fixture_freshness`; the main agent regenerated the fixture with `pixi run export-dto-schemas` (one file, the two occurrences of the description) and added it to §3.

**Where the delivered code stands**, on `1eac949`: `memory/dreaming_prompts.py` — the helper at `:500-511`, `fit_merge_topics_to_budget` at `:514` (its room at `:537`, its return at `:544`), `fit_diary_episodes_to_budget` at `:547` (its room at `:569`, its return at `:576`); `memory/dreaming.py:1139` (the branch that runs the merge), `:1158` (the merge fit, its log at `:1163`), `:1172` (the hand-over), `:1187-1201` (the diary fit with its skip and cut logs); `memory/dreaming_models.py:115`; `frontend/src/test/contract/dtoSchemas.json:2776`, `:2946`; `docs/backend/memory.md:690`, `:726`, `:854`.

**The cases.** Six: `test_dreaming_prompts.py:416` (P1), `:430` (P2), `:448` (P3), `:463` (P4), `:471` (D1); `test_dreaming.py:1734` (E1, two instances — small and large).

**Verified by the main agent on the delivered tree** (`/tmp/opencode/t62-probe/gatesC/`): `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `docs-truth`, `doc-counts`; the two test files — 82 passed; the whole suite with coverage — 4550 passed, 24 groups (`coverage2.log`; main: 4543) after one red on the contract fixture, closed by the regeneration; the hash-roots closed set — 933 files; the assertion baseline refreshed to 260 files, asserts 12501 and raises 943 (was 12469 and 943); the root `gates` exit 0. The commit holds 8 files, 334 insertions and 22 deletions.

**Measured after the fix** (`probe_post.py`, `probe_post.log`): the same prompts as before, fitted. The small entry: the merge prompt keeps no topic (11,783 tokens) and is sent; the diary prompt keeps 22 of the sampler's 120 events (11,269 tokens) and is sent — before the fix both were refused with no request. The large entry with 22 candidates: all 50 topics (22,389 tokens) and 120 events (60,979 tokens), both sent. The topics kept at an input budget of 16,384 are the seventeen most recently updated; the diary events kept at 12,288 are the day's first twenty-two.

**The matrix.** `.omo/handoff/t62/rows_t62.py` through the executor of the earlier slices (`build_t62.py`, the sandbox `/tmp/opencode/t62`). Baseline, no mutation: 82 passed. The first run (`/tmp/opencode/t62-probe/matrix-run1.log`): rows 1, 3, 4 and 6 consistent; row 2 red also in P1, which pins that the kept topics are the most recent; row 5 red also in the small instance of E1, since without the reserve a topic or two fits beside the candidates. The lists completed by what the run showed (`matrix-run2.log`: both consistent). The counts of red, rows 1 to 6: 3 / 2 / 3 / 1 / 3 / 2.

**Review round 1 — FAIL (tree `95eac02`; P2 ×1, P3 ×2, no P1; by its own count 22 calls — the whole of its budget; 56 tool parts in 17 tool-bearing messages by the export (`/tmp/opencode/t62-probe/recount-r1.log`); the last `git status --porcelain`, empty; its verdict on line 146 of the exported file, the lines before it being its working).** Its report is kept as exported from the session's last message in `.omo/handoff/t62/oracle-round-1.md`, byte-identical with it (`reports-identical.log`). It found the scope, the two fits, the docstring and the fixture, the documents, the six cases and the matrix correct; in the wiring it named finding 3; and it held every figure of §6 it read but one; it ran the two files (82 passed) and the checker. Three findings, each checked against the tree and the reports before it was acted on and each true:

1. **P2 — the delivery record said the implementer had reproduced 「the sizes of §1.1 to §1.4」; its report carries the token sizes only,** not the character sizes those paragraphs pair with them. *Corrected:* the token sizes.
2. **P3 — §3 forbade any baseline while the delivery commit carried the refreshed assertion baseline under the main agent's hand,** and the book said so only in §6. *Corrected:* one line in §3.
3. **P3 — the merge stage's fit and its log ran before the branch that runs the merge** (`memory/dreaming.py:1138-1148` on `67b1ef5`); on a night the gate and the cap leave no candidate the stage does not run, yet topics large enough still produced the log line. *Corrected* on `1eac949`: the fit and its log now sit inside the branch, before the merge call; no case pins the log's placement.

It named as not checked: the before-log of §1 (`probe_pre.log`); the main agent's `lint`, `typecheck`, `comment-gates`, `docs-truth` and `doc-counts` runs and the root `gates` of `gatesC/` (their numbers were read from the implementer's report only — the fourteen exit codes of that run are now in `gatesC/rc.log`, every one 0 but the first full run's, which the fixture's regeneration closed); the ledger's opening entry, the debt table's sketch of §2.3, the matrix builder and its sandbox; `input_reserve_tokens` (the 5% inferred from 615 and 820, not read — its return is at `llm/limits.py:391`); a service or ORM cap on a topic's content beyond the DTO; the implementer's name; and the `__all__` of `dreaming_prompts.py`.

**Verified again on the corrected tree `1eac949`** (`/tmp/opencode/t62-probe/gatesF/`, its six exit codes in `gatesF/rc.log`, every one 0): `lint`, `typecheck` (239 files), `comment-gates` (0 violations); the two test files — 82 passed; the whole suite with coverage — 4550 passed, 24 groups; the root `gates` exit 0. The commit holds 1 file, 9 insertions and 9 deletions. The matrix was run again on it — its two logs copied beside the gates (`gatesF/matrix-baseline.log`: baseline 82 passed; `gatesF/matrix-run3.log`: six rows consistent, the counts of red as before).

**Review round 2 — PASS (tree `d9ef8d2`; P3 ×1, no P1 and no P2; by its own count 22 calls — the whole of its budget; 34 tool parts in 6 tool-bearing messages by the export (`/tmp/opencode/t62-probe/recount-r2.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/t62/oracle-round-2.md`, byte-identical with it (`reports-identical.log`). It held the first round's three corrections, the first round's record — its counts, its restatements, its list of what was left unchecked, the exit-code files —, the figures of the corrected tree, and what the first round had left unchecked within reach (the reserve's return, the two names in `__all__`); of the claims the tree does not support it named none; it ran the two files (82 passed) and the checker. One finding, checked before it was acted on and true:

1. **P3 — the paragraph on the corrected tree named one log for three figures; the baseline figure was carried by another file** (`matrix-baseline.log`, which carries no marker of its run). *Corrected:* the two logs of the rerun are copied beside the gates, and each figure names its own.

It named as not checked: a byte comparison of its own between the first round's report and its export (it took 「byte-identical」 from `reports-identical.log`); the first round's working lines; which run the baseline log belonged to (moot since the copies sit beside the rerun's gates); `_merge_and_promote`'s body (held by E1's small instance); the intake's line numbers on `67b1ef5`; and what stays outside the tree, as in the first round. One remark, not a finding, was weighed and taken: the intake's wiring numbers now name their tree.

**Passing round.** The second dispatch, on `d9ef8d2`; the code it covers is at `1eac949`. After the passing round the tree changed by that one clause of the corrected tree's paragraph, the tree named in the intake, this record and the Status line; from here it changes only — once the pull request is open — by the slice's record in the ledger.
