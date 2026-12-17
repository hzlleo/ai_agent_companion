# The shutdown path's remaining numbers become configuration (audit S3)

## 0. Summary

The shutdown chain still waits on four numbers written in code: the channel runners' stop wait (5 s), the scheduler's stop wait (10 s), the background tasks' drain (10 s) — three constants in `app/main.py` — and the scheduler's own drain (5 s), a constructor default. `BackgroundTaskManager.shutdown` carries a default of 30 s that no caller uses (the app passes 10). The audit settled the keys and the defaults (verdicts `docs/plans/hardcoded-limits-verdicts.md:986-993`); the defaults equal the current values, so no deployment changes behaviour. One assembly-time check written against the constant (PR #65) is turned against the new key, and one check the audit named is added: the scheduler's stop wait must cover its tick plus its drain.

## 1. Measured before the fix (main agent; tree `b8e557d`)

`probe_pre.py` (`/tmp/opencode/s3-probe/probe_pre.log`). The pin sites by the exploration (`/tmp/opencode/s3-probe/pins.md`).

**1.1 The settings classes today.** `ServerConfig` has six fields; its one shutdown key is `shutdown_channel_worker_drain_seconds` (`config/models.py:235-242`, default 3.0, `ge=0.0`). `SchedulerSettings` has one field, `tick_seconds` (`:850`, default 1.0, `gt=0`).

**1.2 The constants and their readers.** `_CHANNELS_STOP_TIMEOUT_SECONDS = 5.0` (`app/main.py:260`), read at `:639` — `:651` (the check of PR #65) and `:1324` (the wait in `_stop_managed_channel_task`); `_SCHEDULER_STOP_TIMEOUT_SECONDS = 10.0` (`:262`), read at `:1608`; `_BACKGROUND_DRAIN_TIMEOUT_SECONDS = 10.0` (`:265`), read at `:393`.

**1.3 The two constructor defaults.** `Scheduler.__init__` (`scheduler.py:191-198`) takes `drain_timeout_seconds: float = 5.0` (`:197`); the app constructs the scheduler without it (`main.py:1412`), so 5.0 is the live value. `BackgroundTaskManager.shutdown` (`core/background_tasks.py:167-168`) takes `timeout: float = _DEFAULT_SHUTDOWN_TIMEOUT`, the constant 30.0 (`:55-57`); its only source caller passes 10 (`main.py:393`); its docstring says 「默认 30s」 (`:181`) and the module docstring shows `shutdown(timeout=30.0)` (`:34`).

**1.4 The check PR #65 left.** At the top of `_startup_channels` (`main.py:639-653`): the worker-drain key is refused with `CONFIG_INVALID` when it is not below `_CHANNELS_STOP_TIMEOUT_SECONDS`; the message and the details carry the constant. The hand-off to the three runners is at `:900`, `:944`, `:1049`. Its book says why the check sits at assembly (`docs/plans/stop-path-t30a.md:159-173`) and names this slice's inheritance (`:59`).

**1.5 The worst case of the chain.** Serial: the scheduler's wait, then each enabled channel's wait, then the background drain — 10 + 5 × enabled + 10 seconds: 25 s with one channel, 35 s with three, 55 s with seven.

**1.6 The registration surfaces.** The test environment's overrides (`backend/src/conftest.py:58` for the one key, `:296-297` for the scheduler block); the gate that requires one per generated key (`scripts/conftest_env_check.py:78`); the template's sections (`scripts/generate_examples_env.py:69`, `:85`); the wizard's two rows, routed by prefix (`config/wizard_generators.py:55`, `:73`); the generated rows of `docs/backend/config.md` (`:46`, `:62`) and its hand-written paragraph on the one key (`:120-123`); the scheduler key's table row in `docs/backend/duty.md:199`.

**1.7 The documents that state the numbers.** `docs/backend/channels.md:122` (the channel wait, 5 s), `:881`; `docs/backend/duty.md:255` (the drain cap 5 s and the bounded wait 10 s); `docs/backend/core.md:259` (`shutdown(timeout)`); `docs/backend/chat.md:833` (the chain's order). The audit's M15 row says 「三份」 compose files; two exist today (`docker/docker-compose.yml`, `docker/docker-compose.wechat-gui.yml`), neither with `stop_grace_period`.

**1.8 The tests coupled to the numbers.** Defaults asserted: `test_config_settings.py:252-261` (the one key, 3.0, and the runner layer's twin), `test_duty_settings.py:94-96` (the tick). Arrangements that depend on the constant: `test_app_channels_lifespan.py:323-335` (worker drain 5.0 refused against the constant 5.0) and `:362-379` (the constant monkeypatched to 0.05); `test_app_main.py:92-147` (a stub whose own default is 30.0, and the assertion that the drain passes the constant). Explicit timeouts that already suit a required parameter: `test_scheduler.py:332-350`, the six shutdown cases of `test_core_background_tasks.py`, `tests/integration/test_core_wiring.py:84-85`. No test pins the scheduler's wait, the channel wait's value, or the 30.0.

## 2. Design

**2.1 Four keys, defaults equal to the current values.** `ServerConfig` gains `shutdown_channels_timeout_seconds` (5.0), `shutdown_scheduler_timeout_seconds` (10.0) and `shutdown_background_drain_timeout_seconds` (10.0); `SchedulerSettings` gains `drain_timeout_seconds` (5.0). Each `ge=0.0`. Zero waits for nothing in the background drain and the scheduler's drain; a channels wait of zero cancels the runners at once and the worker-drain check steps aside; a scheduler wait of zero is refused by the check of §2.4, since the tick is positive.

**2.2 The readers take the values from the settings.** The three constants leave `app/main.py`; the three waits read the keys. `_stop_managed_channel_task` takes its timeout as a parameter; the scheduler's wait and the background drain read the keys where they run.

**2.3 The two defaults leave their signatures.** `Scheduler.__init__` takes `drain_timeout_seconds` as a required keyword and the app passes the key; `BackgroundTaskManager.shutdown` takes `timeout` as a required parameter and `_DEFAULT_SHUTDOWN_TIMEOUT` goes; the docstrings that said 「默认 30s」 and `timeout=30.0` are made true.

**2.4 Two checks.** The check of PR #65 now compares the two keys — the worker drain must be below the channels wait — where it stands, its message and details carrying the key's value. A second check, on the `Settings` aggregate (the config layer, as `_require_env_names` stands): the scheduler's wait must cover its tick plus its drain; the defaults do (10 against 1 + 5), so no deployment on defaults is refused; the refusal names the three keys — the wait, the tick and the drain — and a wait that differs from the sum by float noise alone passes. The worker-drain key's own description names the key that bounds it, not a number.

**2.5 The tests coupled to the numbers** arrange through the keys: the worker-drain refusal sets both keys; the bounded-wait case sets the channels wait to 0.05; the LIFO case asserts the drain passes the key's value. The scheduler constructions in the tests pass the drain explicitly.

**2.6 The registration.** Four overrides in `backend/src/conftest.py`; the template and the two generated rows regenerate; the hand-written paragraph of `config.md` covers the three keys and the two checks; `duty.md` gains the drain key's row; the four sentences of §1.7 name the keys beside their numbers; the audit's M15 row says two compose files.

**2.7 Not in this slice.** `stop_grace_period` in the compose files (M15) is a deployment-side field: the PR put three choices to the user. The chain's order and its serial waits. (2026-12-17: the three choices were withdrawn — the backend has no container in those two files, so the field cannot reach its shutdown chain; the corrected plan is in the ledger's decision list.)

## 3. Whitelist

**Source.** `backend/src/packages/harness/config/models.py`; `backend/src/app/main.py`; `backend/src/packages/harness/scheduler.py`; `backend/src/packages/harness/core/background_tasks.py`; `backend/src/conftest.py`.

**Generated, never hand-edited.** `backend/.env.example`; the generated table of `docs/backend/config.md`.

**Documents.** `docs/backend/config.md` (its hand-written paragraph); `docs/backend/duty.md`; `docs/backend/channels.md`; `docs/backend/core.md`; `docs/backend/chat.md`; `docs/plans/hardcoded-limits-verdicts.md` (the one count of M15).

**Tests.** `test_config_settings.py`; `test_duty_settings.py`; `test_app_main.py`; `test_app_channels_lifespan.py`; `test_scheduler.py`; `test_scheduler_once.py`; `test_core_background_tasks.py`; `tests/integration/test_core_wiring.py`; a test file that fails to import.

**Not allowed.** The chain's order. The runners and `inbound_workers.py`. The frontend. The compose files. Any baseline. Git.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- The four defaults: 5.0, 10.0, 10.0 and 5.0; each reads its env key.
- The defaults pass both checks: 3.0 is below 5.0; 10.0 covers 1.0 + 5.0.
- The scheduler's wait is refused at 5.9 (below 1.0 + 5.0) and passes at 6.0.

**4.2 Cases.** Each asserts structure and machine values; no test name or docstring carries a slice identifier or a case code; a number that appears verbatim in the implementation is not asserted as a literal unless it is the default the case exists for.

*D — `test_config_settings.py` and `test_duty_settings.py`*

| id | case | what it pins |
|---|---|---|
| D1 | `test_server_shutdown_timeout_defaults_and_env` | the three keys: defaults 5.0 / 10.0 / 10.0 with the overrides removed; each reads its env key; a negative value is refused |
| D2 | `TestSchedulerSettings.test_drain_timeout_default_and_env` | the drain key: default 5.0; reads its env key; a negative value is refused |
| D3 | `test_the_shutdown_keys_are_registered_and_claimed` | the template and the generated rows carry the four keys with their defaults |

*V — the two checks, `test_app_channels_lifespan.py` and `test_config_settings.py`*

| id | case | what it pins |
|---|---|---|
| V1 | `test_worker_drain_bound_not_below_the_channel_stop_wait_is_rejected` (reworked) | the worker drain at 6.0 against a channels wait of 5.0: `CONFIG_INVALID`, the message names the worker-drain key and carries the channels wait's value; 4.9 against 5.0 passes; a channels wait of 0.0 with a worker drain of 3.0 passes |
| V2 | `test_scheduler_wait_below_tick_plus_drain_is_refused` | tick 1.0, drain 5.0, wait 5.9: refused at the aggregate, the three keys in the message; wait 6.0 passes; tick 0.1, drain 0.2, wait 0.3 passes |

*W — the wiring, `test_app_main.py`, `test_app_channels_lifespan.py`, `test_app_duty_lifespan.py`*

| id | case | what it pins |
|---|---|---|
| W1 | `test_shutdown_app_state_lifo_order` (reworked) | the drain passes the background key's value; the order unchanged |
| W2 | `test_hanging_task_cancelled_after_bounded_wait` (reworked) | the channels wait set to 0.05 through the key; the hanging task is cancelled |
| W3 | `test_the_scheduler_receives_the_configured_drain` | the scheduler the app starts carries the drain key's value |
| W4 | `test_a_hanging_scheduler_task_is_cancelled_after_the_configured_wait` | the scheduler wait set to 0.05 through the key: the task is cancelled and the warning logged |

*S — the signatures, `test_scheduler.py` and `test_core_background_tasks.py`*

| id | case | what it pins |
|---|---|---|
| S1 | `test_the_scheduler_requires_its_drain_timeout` | constructing without `drain_timeout_seconds` raises `TypeError` |
| S2 | `test_shutdown_requires_its_timeout` | calling `shutdown()` without `timeout` raises `TypeError` |

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices. The table is the measured one (§6): two rows differ from the list first written here, and two were added with the first review's corrections, as the last paragraph of §6 says.

| # | mutation | must turn red |
|---|---|---|
| 1 | the channel wait reads a literal 5.0 again | W2 |
| 2 | the scheduler wait reads a literal 10.0 again | W4 |
| 3 | the background drain reads a literal 10.0 again | W1 |
| 4 | the app passes a literal for the scheduler's drain instead of the key | W3 |
| 5 | the scheduler's constructor default is restored | S1 |
| 6 | `shutdown`'s default is restored | S2 |
| 7 | the worker-drain check is gone | V1 |
| 8 | the scheduler's check is gone | V2 |
| 9 | the scheduler's check loses its float tolerance | V2 |
| 10 | the worker-drain check loses its zero-wait guard | V1 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `python3 scripts/count_sync_tests.py --enforce`, `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **`stop_grace_period`** in the two compose files — three choices went to the user in the PR: a fixed value covering the worst case; one value per compose file by its enabled channels; none, with the worst case written into the deployment document. (2026-12-17: withdrawn — see §2.7.)
- **The chain's serial waits.** Channels stop one after another; the worst case stays the sum.

## 6. Record of the work and the review rounds

**Status.** Delivered on `2095f5c`; the first round's eight findings corrected — those in the code, the cases and the documents on `b39cf3f`, those in this book with the record on `3ec41d5` and `12832fb`; the second round's three findings corrected — one docstring in the code on `f109f1a`, two in this book and its rows file; the third round passed on `8df73f6`, its three findings corrected on `1761e5f` and in this book. Measured before the fix on `b8e557d` (`/tmp/opencode/s3-probe/probe_pre.log`).

**The delivery.** One implementer (deep-low); its report is kept in `.omo/handoff/s3/impl-report.md`. Nineteen files — five source, seven documents and generated files, seven test files — one of them outside §3 as the book first listed it: `docs/backend/chat.md`, which §1.7 names and §3 did not; §3 now lists it. It confirmed the expected values of §4.1 by a command of its own — the four defaults and their env keys, both checks on the defaults, the scheduler's check at its boundary (5.9 refused, 6.0 constructed) — and found no discrepancy; the boundary of the worker-drain check is pinned by its case, not by that command. It answered the question the brief asked: the shutdown path reads the keys through `_shutdown_settings(app)`, which its report calls the expression the lifespan already uses, so no new global was added and the two traced wrappers in a lifespan test outside the whitelist kept working. It declared every assertion it changed — the three coupled tests and sixteen scheduler constructions, seventeen carrying the drain at HEAD, one of them already — and where each behaviour is pinned now. Its gates: `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `conftest-env` (257 keys), `docs-truth`, `doc-counts`, `surface-check`, the nine touched test files — 131 passed; the sync-test ratchet and the root `gates`, both exit 0.

**The intake.** The source diffs read against §2, on `2095f5c`: the four fields (`config/models.py:253`, `:261`, `:269`, `:889`), the aggregate check (`:1900`, its condition at `:1921`) naming both keys and carrying the values; the two signatures made required (`scheduler.py:197`, `core/background_tasks.py:163`); the three constants gone and the three waits reading the keys (`app/main.py:404`, `:1309`, `:1646`), the check of PR #65 comparing the two keys (`:653`), the scheduler constructed with both keys (`:1446`). One line was corrected before the commit: the module docstring's usage example still showed `shutdown(timeout=10.0)` — a literal in prose where the app reads a key; it now shows the key's expression (`background_tasks.py:34`). The test diffs removed three lines that coupled the tests to the constants — an assertion, an arrangement and a signature default — and re-formed sixteen scheduler constructions; each matched to a line of the report.

**Where the delivered code stands**, on `1761e5f`: `config/models.py` — the class line at `:213-216`, the worker-drain key's description at `:249-252`, the three server keys at `:255`, `:263`, `:271` (the channels key's description at `:258-261`), the scheduler's drain at `:891`, the check at `:1902` (its condition `:1925`); `app/main.py` — the helper at `:371`, the drain at `:404`, the startup's contract at `:647-650`, the worker-drain check at `:655` (its zero guard on that line), the channels wait at `:1311`, the scheduler's construction at `:1448`, the scheduler wait at `:1648`; `scheduler.py:197`; `core/background_tasks.py:163`; `backend/src/conftest.py:59-61`, `:301`; `docs/backend/config.md:120` (the heading of the shutdown paragraph).

**The cases.** Eleven: `test_config_settings.py:266` (D1), `:296` (D3), `:318` (V2); `test_duty_settings.py:98` (D2); `test_app_channels_lifespan.py:327` (V1, reworked), `:404` (W2, reworked); `test_app_main.py:103` (W1, reworked), `:227` (W3), `:244` (W4); `test_scheduler.py:353` (S1); `test_core_background_tasks.py:223` (S2).

**Verified by the main agent on the delivered tree** (`/tmp/opencode/s3-probe/gatesC/`): `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `docs-truth`, `doc-counts`, `conftest-env` (257 keys); the nine test files — 131 passed (`nine.log`); the whole suite with coverage — 4558 passed, 24 groups (`coverage.log`; main: 4550); the hash-roots closed set — 934 files; the assertion baseline refreshed to 260 files, asserts 12524 and raises 948 (was 12501 and 943); the root `gates` exit 0. The commit holds 20 files, 491 insertions and 102 deletions.

**Measured after the fix** (`probe_post.py`, `probe_post.log`): `ServerConfig` nine fields and `SchedulerSettings` two; the defaults 5.0 / 10.0 / 10.0 and 5.0, each reading its env key; both parameters required and the four constants gone from their modules; the defaults pass both checks (3.0 below 5.0; 10.0 covering 1.0 + 5.0); the scheduler's wait refused at 5.9 with both keys named and the values carried, 6.0 constructed; the worst case of the chain computed from the keys — 25, 35 and 55 seconds — as before. One mechanism recorded: the aggregate's default sub-configs are built at import, so a value set in the environment after the import does not reach the check through `Settings()` alone — the cases build the sub-configs explicitly, and a deployment's environment and env file are read before the first construction.

**The matrix.** `.omo/handoff/s3/rows_s3.py` through the executor of the earlier slices (`build_s3.py`, the sandbox `/tmp/opencode/s3`). Baseline, no mutation: 119 passed. One run (`/tmp/opencode/s3-probe/matrix-run1.log`): eight rows consistent, one red each. Two rows differ from the list first written in §4.3: row 1 names W2 only — the check V1 exercises compares the keys and stays green when the wait reads a literal; and row 4 is the app passing a literal for the drain rather than constructing without it — the parameter is required, and omitting it raises, which is not a silent failure.

**Review round 1 — FAIL (tree `afa233c`; P2 ×5, P3 ×3, no P1; by its own count 22 calls — the whole of its budget; 34 tool parts in 6 tool-bearing messages by the export (`/tmp/opencode/s3-probe/recount-r1.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/s3/oracle-round-1.md`, byte-identical with it (`reports-identical.log`). It held the scope, the four fields, the aggregate check on the defaults, the two signatures, the wiring — the helper's body the lifespan's expression character for character — the registration and the documents of §2.6 but one pointer and one count, the eleven cases but the one assertion of V1 that its finding 7 names, the matrix, and every figure of §6 it re-read but the count of constructions; it ran the nine files (131 passed) and the checker. Eight findings, each checked against the tree before it was acted on and each true:

1. **P2 — the worker-drain key's Field description still bound it to 「5 秒」;** the class docstring had been corrected and the description one field below — the one the template and the wizard carry — had not. *Corrected* on `b39cf3f`: the description names `SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS`, default 5 seconds; the template regenerated.
2. **P2 — the channels wait was documented as 「0 = 不等待」 while the worker-drain check refused every drain at 0** (0 ≥ 0). *Corrected:* the check steps aside when the channels wait is 0 — the runners are cancelled at once and the bound has nothing to bound; a leg of V1 pins it.
3. **P2 — a pointer in `docs/backend/chat.md` to a 「停机等待」 section of `config.md` that did not exist;** the paragraph sat under the multi-worker heading. *Corrected:* the paragraph has its own heading.
4. **P2 — `config.md` said the refusal 「点名两个键」; the message names three.** *Corrected* — and the validator's own docstring, which said the same, with it.
5. **P2 — the record said seventeen scheduler constructions were re-formed; the diff re-forms sixteen** (seventeen carry the drain at HEAD; one already did). *Corrected* in both places.
6. **P3 — 「three assertion-level lines」 mislabelled two of the three — one an arrangement, one a signature default.** *Corrected:* three lines that coupled the tests to the constants.
7. **P3 — V1's new assertion could pass on the worker-drain value alone** (both keys at 5.0). *Corrected:* the worker drain at 6.0 against a channels wait of 5.0.
8. **P3 — the aggregate check compared three floats with no tolerance** (0.1 + 0.2 exceeds 0.3 in double arithmetic). *Corrected:* `math.isclose` beside the comparison; a leg of V2 pins the inexact equality.

It named as not checked: the ledger's changed lines; the docs-truth and doc-counts runs and the root gates' exit of `gatesC/` (its thirteen exit codes are now in `gatesC/rc.log`, every one 0); whether the wizard renders the stale description (not opened by the round; the description itself was corrected); a sweep of `docs/` beyond §1.7's sentences; the probes and the sandbox; the body of `_stop_managed_channel_task` and the callers of `_startup_channels`; the baseline's per-file entries; and the arithmetic of finding 8, which the new leg of V2 and matrix row 9 now execute.

**Verified again on the corrected tree `b39cf3f`** (`/tmp/opencode/s3-probe/gatesF/`, its ten exit codes in `gatesF/rc.log`, every one 0): the template regenerated by its generators; `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `docs-truth`, `doc-counts`, `conftest-env`; the nine test files — 131 passed; the whole suite with coverage — 4558 passed, 24 groups; the root `gates` exit 0. The commit holds 6 files, 39 insertions and 12 deletions; the assertion baseline was refreshed with this record to 260 files, asserts 12527 and raises 948 (`gatesG/baseline.log`). The matrix was run again on it with two rows added — the tolerance removed from the scheduler's check, the zero guard removed from the worker-drain's — and the two changed anchors taken from the new text (`matrix-run2.log`, after a baseline of 119 passed in `matrix-baseline2.log`): ten rows consistent, one red each.

**Review round 2 — FAIL (tree `12832fb`; P2 ×2, P3 ×1, no P1; by its own count 22 calls — the whole of its budget; 44 tool parts in 11 tool-bearing messages by the export (`/tmp/opencode/s3-probe/recount-r2.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/s3/oracle-round-2.md`, byte-identical with it (`reports-identical.log`). It held the first round's eight corrections, the first round's record — its counts, its restatements, its list of what was left unchecked, the thirteen exit codes —, the figures of the corrected tree, the line numbers of the code and of the three cases it re-read, and what the first round had named as not checked within reach: the body of `_stop_managed_channel_task`, and the one production caller of `_startup_channels`, the lifespan — a second caller could not bypass the check, it is the first thing the function does. It ran the nine files (131 passed) and the checker. Three findings, each checked against the tree and the reports before it was acted on and each true:

1. **P2 — the Status line credited `b39cf3f` with the book's own corrections;** that commit holds six files and none under `docs/plans/` — the book's corrections of the first round's findings 5 and 6 and of §2.1 landed with the record, on `3ec41d5` and `12832fb`. *Corrected* in the Status line.
2. **P2 — the `Raises` entry of `_startup_channels` still said a drain not below the wait is refused, without the exception its body had gained** — a channels wait of zero steps aside; the shape of the first round's finding 1, in the very function that correction had changed. *Corrected* on `f109f1a`: the entry states the exception.
3. **P3 — the rows file's docstring named `2095f5c` as the source of every anchor;** rows 7 to 10 carry the text of `b39cf3f`, which changed the two lines they mutate. *Corrected* in the rows file (a local file, not in the tree).

It named as not checked: the signatures, the overrides and eight of the cases, held by the first round; the first round's tree, seen through the diff and its report; the implementer's report; the wizard's rendering; and three gate logs of `gatesF/` beyond their exit codes.

**Verified again on `f109f1a`** (`/tmp/opencode/s3-probe/gatesI/`): `lint`, `typecheck` (239 files), `comment-gates` (0 violations); `test_app_channels_lifespan.py` and `test_config_settings.py` — 42 passed (13 + 29); the whole suite with coverage — 4558 passed, 24 groups. The commit holds 1 file, 2 insertions and 1 deletion; the matrix was not run again — the commit changes one docstring and no line of code.

**Review round 3 — PASS (tree `8df73f6`; P3 ×3, no P1 and no P2; by its own count 22 calls — the whole of its budget; 42 tool parts in 10 tool-bearing messages by the export (`/tmp/opencode/s3-probe/recount-r3.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/s3/oracle-round-3.md`, byte-identical with it (`reports-identical.log`). It held the second round's three corrections, the second round's record — its counts, its restatements, its list of what was left unchecked —, the figures of the corrected tree, the line numbers of the code and of the three cases it re-read, and the Status line with each credit matched to its commit; of the claims the tree does not support it named none beyond two wordings of its own findings; it ran the nine files (131 passed) and the checker. Three findings, each checked against the tree and the logs before it was acted on and each true:

1. **P3 — three descriptions that bound the worker-drain key said 「须小于」 or 「须大于」 without the consequence at a channels wait of zero** (`config/models.py:213-216`, `:251-252`, `:260`); the template and the wizard show these lines alone. *Corrected* on `1761e5f`: each states that a wait of zero waives the bound; the template and the generated rows regenerated.
2. **P3 — the second round's record said it held 「the line numbers of the code and the cases」; it re-read three of the eleven.** *Corrected* above.
3. **P3 — the record of `f109f1a` said 「the two files beside the contract's case — 42 passed」 without naming them;** the log names no file. *Corrected:* the two files named, with their counts (13 + 29).

It named as not checked: which two files that log ran (inferred from a static count — named in this record now); that the logs of `gatesI/` were produced on `f109f1a`'s tree; the byte-identity of the second round's report; the second round's tree, inferred from line numbers and timestamps; six line numbers and the cases' lines, held by the second round; the template's rows for its finding 1 (regenerated on `1761e5f`); the rows file's earlier docstring (untracked, no history); and the content of `3ec41d5`'s diff.

**Verified again on `1761e5f`** (`/tmp/opencode/s3-probe/gatesK/`, its ten exit codes in `gatesK/rc.log`, every one 0): the template regenerated by its generators; `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `docs-truth`, `doc-counts`, `conftest-env`; the nine test files — 131 passed; the whole suite with coverage — 4558 passed, 24 groups; the root `gates` exit 0. The commit holds 2 files, 7 insertions and 7 deletions; the matrix was not run again — the commit changes descriptions and the template, and no line of code.

**Passing round.** The third dispatch, on `8df73f6`; the code it covers is at `f109f1a`. After the passing round the tree changed by those three descriptions and the regenerated template, two clauses of the second round's record, this record and the Status line; from here it changes only — once the pull request is open — by the slice's record in the ledger.
