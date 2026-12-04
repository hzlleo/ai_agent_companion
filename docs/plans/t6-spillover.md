## Summary (9 lines)

1. Scope: two out-of-scope findings recorded by the T6+T7 slice under LEDGER §5 "新发现（范围外，记台账）" — ① the `harness/channels` coverage jitter (ledger T25) and ② the evidence hash root that misses the coverage collection config. No production code changes.
2. T25 root cause: `_heartbeat_loop` reaches its post-wait stop return only when the stop event is observed *inside* the heartbeat wait. Every existing lifecycle test stops the client with a non-gated sleep, so which coroutine observes the stop first depends on waiter registration order, and the coverage of that line flips between runs.
3. Fix for T25: one deterministic test — gated `RecordingSleep`, wait until the heartbeat has entered its wait, then `request_stop()`; assert no PING was sent and the client is STOPPED. The return line is then executed on every run (argument in §1.1).
4. Fix for ②: add `backend/.coveragerc-xdist` to `_HASH_ROOTS`, and add a guard test that derives the config path from the `coverage-gates` task line in `backend/pixi.toml` and asserts it is in the hashed file set, plus a pin for the gate-definition files.
5. The third recorded finding (PEP 420 blind spot) is **not** in this slice: its recorded remedy was measured and does not work (§0.3); the choice of remedy is the user's decision.
6. New unit test file → the assertion baseline is refreshed by the main agent (§4), never by the implementer.
7. Commits as landed: task book first (`d488b32`), then the T25 test (`d3cc514`), then hash root + guard tests + assertion baseline (`eefd0fa`); review fixes follow, LEDGER last. The guard test file exists only from the third commit, so the §3.1 command is complete from there; the T25 commit is green on `test_wecom_client.py` alone.
8. Branch `fix/t6-spillover`, stacked on `perf/coverage-xdist` (`448e724`); slice name `t6-spillover`.
9. Canonical hash consequence: two more hashed files (794 → 796 — the config file and the new test file itself), so every sha8 computed after this slice differs from the ones recorded before it; earlier values stay valid as identifiers of their own trees.

---

## §0 Background and measured data

### §0.1 Why these are root fixes

- **T25.** The invariant that is broken: *a fixed test suite must yield a fixed coverage report.* The production loop is correct — after a stop observed during the wait it returns without sending a ping. What is missing is a test that drives that exit path on purpose; today the line is covered only when scheduling happens to deliver the stop to the heartbeat coroutine first. The fix removes that dependence instead of masking the line.
- **Hash root.** The invariant this slice restores for the coverage gate: *the evidence hash covers the file the coverage gate measures by.* `backend/.coveragerc-xdist` decides what the gate measures, yet editing it never changed `sha8`. The root list is maintained by hand and nothing ties it to what the gate reads; the same class of gap was already closed twice for other roots. The fix adds the root and a test that fails when the `coverage-gates` task is pointed at a collection config outside the hashed roots. The wider property — every file read by the whole chain — does **not** hold after this slice: `frontend/tsconfig.json` (and the `tsconfig.node.json` it references), `frontend/index.html`, `backend/.env.example` and the lock files are read by chain steps and sit outside the roots (§0.4). Hashing them is the user's decision (LEDGER §2 constraint 2.3).

### §0.2 Code facts (verified on `448e724`)

- `backend/src/packages/harness/channels/wecom/wecom_client.py`
  - `_heartbeat_loop` 450–468: `while not stop` (452) → `await self._sleep_or_stop(interval)` (453) → post-wait stop check `if self._stop_event.is_set(): return` (454–455) → ping (457–460) → `BusinessException` branch closes the connection and returns (463–468).
  - `_sleep_or_stop` 618–636: creates `sleep_task` and `stop_task`, awaits `asyncio.wait(..., FIRST_COMPLETED)`, in `finally` cancels whichever is not done and gathers both, then re-raises an exception raised by the sleep.
  - `_recv_frame_or_stop` 491–516: same shape on the receive side (`recv_task` + `stop_task`).
  - `_connect_and_serve` 381–425: the `finally` (413–425) cancels heartbeat / receive tasks that are not done, gathers them, clears the connection, fails pending requests, closes the connection.
  - `run()` 327–379: the `finally` sets `STOPPED` when a stop was requested and the state is not `KICKED`.
- `backend/src/tests/unit/test_wecom_client.py`: module docstring coverage matrix 3–13; `_client()` helper 59–93 (default `sleep` is a non-gated `RecordingSleep`); `TestSubscribeAndLifecycle` 120–205; `TestHeartbeat` 208–240 already uses the gated pattern — `await wait_until(lambda: 30.0 in sleep.delays)`, then `sleep.release_once()`; `wait_until` comes from `tests.async_wait`.
- `backend/src/tests/wecom_fakes.py:294–328` `RecordingSleep`: `__call__` appends the requested delay to `delays` **before** waiting; when `gated` it then blocks on a permit queue until `release_once()`.
- `scripts/verify_slice.py`: `_HASH_ROOTS` 67–88 (20 entries, none covers `backend/.coveragerc-xdist`); `_iter_hash_files` 234–255; `compute_tree_digest` 258–271 returns `(sha8, {repo-relative path: sha256})`.
- `backend/pixi.toml:144`: the `coverage-gates` task line carries the assignment `COVERAGE_PROCESS_START=$PIXI_PROJECT_ROOT/.coveragerc-xdist` inline (no separate `env` table).
- Gates that apply: `count_sync_tests.py` baseline 0; `assertion_freeze.py --enforce` is red for a new unit test file until the baseline is refreshed; `prose_pin_check` forbids string-literal assertions on log prose; `red-probe --gate` registers source files only (tests are not source files).

### §0.3 The third finding is excluded — measured, not assumed

- Today's tree: 227 `.py` files on disk under `src/app` + `src/packages` (excluding caches), 227 files in `coverage.json`, so no module is invisible today.
- Experiment (artifacts removed afterwards, tree clean): with `include_namespace_packages = true` in `.coveragerc-xdist` and a never-imported probe module placed under `src/packages/harness/`, `coverage-gates` still produced 227 files (22,310 statements, 21,299 covered, 24 groups green) and the probe was absent from `coverage.json`.
- Mechanism, coverage 7.17.2 `inorout.py:578–590`: discovery of unexecuted files runs per `source_pkgs` entry only when the imported module has a file (`module_has_file`), and for every directory in `source`. `app` and `packages` are PEP 420 namespace packages (`__file__ is None`) and `src/app`, `src/packages` and `src/packages/harness` have no `__init__.py`, so discovery never runs; the flag only changes directory walking *inside* discovery (`files.py:553–581`).
- Remedies need the user's decision (LEDGER §2 constraint 2.1), recorded here so the next session does not retry the ineffective one-liner:
  - (A) directory sources through coverage's `${VAR}` config substitution — `source = ${COVERAGE_SOURCE_ROOT}/app, ${COVERAGE_SOURCE_ROOT}/packages` plus `include_namespace_packages = true`, with a third inline env assignment on the task line. Measures never-imported files as 0 %; re-validates the T6 mechanism (mutation matrix) because the source form changes.
  - (B) a completeness check in `check_coverage_per_module.py` — every source file on disk must appear in `coverage.json`, otherwise exit 1 listing the missing files. No change to measurement; one new script option plus tests; an unexercised module fails loudly instead of lowering a percentage.
  - (C) keep the gap as a recorded exception.

### §0.4 Files the chain reads that stay outside the hash roots (decision pending)

The deep review found that the hand-maintained root list misses more inputs than the one this slice adds. None of them is covered by the guard test, which derives only the `COVERAGE_PROCESS_START` path:

- `frontend/tsconfig.json` — strictness flags, `include`, and the reference to `tsconfig.node.json`; read by `tsc --noEmit` (`frontend/package.json:10`) in step `frontend-lint`.
- `frontend/tsconfig.node.json` — referenced by the file above.
- `frontend/index.html` — the `vite build` entry (step `frontend-build`).
- `backend/.env.example` — read by `scripts/surface_check.py:272` inside root `gates`.
- Lock files `backend/pixi.lock`, `frontend/pixi.lock`, `frontend/package-lock.json`, `pixi.lock` — pin the tool versions the gates run on; outside the roots, possibly on purpose.

Whether to hash them is the user's decision (LEDGER §2 constraint 2.3); this slice does not touch them.

---

## §1 Design decisions

### §1.1 T25 — one deterministic test, production untouched

**Decision:** add `test_heartbeat_stop_during_wait_skips_ping` to `TestHeartbeat`.

1. `connector = FakeWeComConnector()`, `sleep = RecordingSleep(gated=True)`, `client = _client(connector=connector, sleep=sleep)`, `task = asyncio.create_task(client.run())`.
2. `await wait_until(lambda: client.state is WeComConnectionState.READY)`.
3. `await wait_until(lambda: 30.0 in sleep.delays)` — the heartbeat loop has called its sleep and, because the gate never opens, is parked inside `_sleep_or_stop`.
4. `client.request_stop()`, then `await asyncio.wait_for(task, timeout=2.0)`.
5. Assert `connector.connections[0].commands_for(WECOM_CMD_PING) == []` and `client.state is WeComConnectionState.STOPPED`.
6. `finally` keeps the safety net used by the neighbouring cases: `client.request_stop()` and `await asyncio.wait_for(task, timeout=2.0)` (stopping twice is harmless).

**Why the return line now runs on every run.** At step 3 the heartbeat coroutine is suspended in `asyncio.wait` with its sleep task blocked on the permit queue. `request_stop()` resolves both stop waiters (receive side and heartbeat side). Each coroutine needs the same two resumptions to get through its `finally` (cancel the loser → gather → resume again). `_connect_and_serve` resumes only after `receive_task` has completed, which is one scheduling step after the receive coroutine's second resumption; the heartbeat coroutine executes the post-wait check and its `return` at its own second resumption, ahead of the cancellation in `_connect_and_serve`'s `finally`. This holds for either waiter registration order and does not depend on wall-clock time.

**Rejected**

- (a) simplify the production loop to a cancel-only shutdown (delete the post-wait check): the client still ends in `STOPPED`, but one PING is sent after the stop request (§3.2, first row), which breaks the rule the new test states; it is also a production change made to make coverage stable — constraint 1.4 forbids changing the implementation to pass tests. Recorded as an observation for the user: the heartbeat loop carries two stop mechanisms (stop event and cancellation); the stop-event one is redundant for termination, because `_connect_and_serve`'s `finally` always cancels the heartbeat, and its only effect is suppressing that post-stop PING.
- (b) keep the non-gated sleep and poll some state: no state distinguishes which coroutine observed the stop first; the line stays incidental.
- (c) exclude the line from coverage: masking, constraint 20.

**Impact on existing cases:** none. They keep the non-gated sleep and their assertions.

### §1.2 Hash root — add the root and tie it to the gate with a test

**Decision:** in `scripts/verify_slice.py`, add `"backend/.coveragerc-xdist"` to `_HASH_ROOTS` (first entry, before `backend/alembic`) with a two-line Chinese comment stating why: the file decides what the coverage gate measures, so a change to it must move the evidence hash. New test file `backend/src/tests/unit/test_verify_slice_hash_roots.py` with two cases:

- `test_coverage_collection_config_is_hashed` — reads `backend/pixi.toml` with `tomllib` (tasks live in the top-level `[tasks]` table), takes `tasks["coverage-gates"]["cmd"]`, finds every `COVERAGE_PROCESS_START=` assignment with `findall` and the regex `\bCOVERAGE_PROCESS_START=(\S+)`, requires exactly one, requires the `$PIXI_PROJECT_ROOT/` prefix, maps it to the repo-relative path `backend/<rest>`, and asserts that path is in the hashed key set.
- `test_gate_definition_files_are_hashed` — asserts `{"backend/pixi.toml", "backend/pyproject.toml", "backend/red_manifest.toml", "scripts/verify_slice.py"}` is a subset of the same key set.

**Why parse the task line instead of hard-coding the path:** the guard must fail when the task is pointed at a different config file outside the roots; a hard-coded path only pins today's value.

**Why the key set of `compute_tree_digest()` and not membership in `_HASH_ROOTS`:** the key set is what the evidence actually hashes (skip rules included), and it is a public function — the test does not touch private names. One `compute_tree_digest()` call reads about 800 files and takes about 0.17 s, so the test module computes the key set once at import and both cases share it.

**Consequences:** every sha8 computed after this slice differs from earlier ones for the same source; the LEDGER states this once (main agent, last commit).

**Rejected**

- (a) add the root without a test: the same class of gap has regressed before; nothing would catch the next one.
- (b) put the cases into `test_check_coverage_min_files.py`: that file covers `check_coverage_per_module.py`; a different script deserves its own file.
- (c) assert the whole `_HASH_ROOTS` tuple: pins an implementation detail and turns every legitimate root addition into a red test.

---

## §2 Implementation checklist

### §2.1 `backend/src/tests/unit/test_wecom_client.py`

- Module docstring, matrix line 7: extend the heartbeat entry to say that a stop requested during the wait ends the loop without a ping (read the whole docstring before editing; one complete sentence).
- `TestHeartbeat`: add `test_heartbeat_stop_during_wait_skips_ping` after `test_heartbeat_timeout_closes_connection`, exactly as §1.1 steps 1–6, Google-style Chinese docstring that states the rule and why the gate makes it deterministic.
- No other change; existing cases untouched.

### §2.2 `scripts/verify_slice.py`

- `_HASH_ROOTS`: insert `"backend/.coveragerc-xdist",` as the first entry with its comment. No other change.

### §2.3 `backend/src/tests/unit/test_verify_slice_hash_roots.py` (new)

- Module docstring: what the two cases pin and why the path is derived from the task line.
- Constants: `REPO_ROOT = Path(__file__).resolve().parents[4]`, `_BACKEND_ROOT = REPO_ROOT / "backend"`, `_SCRIPT_PATH = REPO_ROOT / "scripts" / "verify_slice.py"`, `_PROJECT_ROOT_PLACEHOLDER = "$PIXI_PROJECT_ROOT"`, `_COVERAGE_CONFIG_ASSIGNMENT = re.compile(r"\bCOVERAGE_PROCESS_START=(\S+)")`.
- `_load_script()` — same `importlib` pattern as `tests/unit/test_check_coverage_min_files.py` (module name `"verify_slice_hash_roots_under_test"`); `MODULE = _load_script()` at import.
- `_HASHED_RELATIVE_PATHS: frozenset[str]` — `frozenset(MODULE.compute_tree_digest()[1])`, computed once at module import and shared by both cases.
- `_coverage_config_relative_path() -> str` — parse and map as in §1.2 (task table is the top-level `[tasks]` table); a task line with no or more than one `COVERAGE_PROCESS_START=` assignment, or a value without the `$PIXI_PROJECT_ROOT/` prefix, raises `AssertionError` — the first two with the count and the task line, the third with the offending value.
- Both test functions are `async def`.

---

## §3 Tests

### §3.1 Targeted command (implementer runs only this)

`cd backend && pixi run pytest src/tests/unit/test_wecom_client.py src/tests/unit/test_verify_slice_hash_roots.py -q --asyncio-mode=auto` → exit 0, all passed.

### §3.2 Mutation matrix (observed red by the main agent, then reverted)

| Mutation | Expected red |
|---|---|
| `_heartbeat_loop`: delete the post-wait stop check (the two lines after the wait) | `test_heartbeat_stop_during_wait_skips_ping` — a PING is recorded |
| `_HASH_ROOTS`: remove `"backend/.coveragerc-xdist"` | `test_coverage_collection_config_is_hashed` |
| `_HASH_ROOTS`: remove `"backend/red_manifest.toml"` | `test_gate_definition_files_are_hashed` |

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0 |
| Assertion baseline | `python scripts/assertion_freeze.py --update`, then `pixi run gates` | `[assertion_freeze] 棘轮通过` |
| Docs truth | `python scripts/todo_freeze_check.py --enforce` | last line says the ratchet passed |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` | exit 0, ends with `[prose_pin_check] 报告完成` |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice t6-spillover` | 8/8 PASS; `--hash-only` reports 796 files |
| Jitter gone | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` twice | the `harness/channels` row is identical in both runs |
| Static | `cd backend && pixi run lint`; `cd backend && pixi run typecheck` | `All checks passed`; `Success: no issues found` |

Acceptance narrative for the LEDGER: "The stop-during-heartbeat-wait exit path is driven by one deterministic test, so the `harness/channels` row no longer moves between runs; the coverage collection config is part of the evidence hash and a guard test fails when the `coverage-gates` task points at a collection config outside the hashed roots."

---

## §5 Risks and mitigations

1. **The T25 test leans on asyncio scheduling order.** The order argument in §1.1 is structural (equal numbers of resumptions), not timing. If a future asyncio release reordered it, the test's assertions would still hold and only the coverage of the return line would become incidental again — the two-run comparison in §4 detects that; no red test can.
2. **A new hash root changes every future sha8.** Stated once in the LEDGER by the main agent; earlier values remain identifiers of their own trees.
3. **Structural tests read the real repository tree.** By design — same family as `tests/unit/test_auth_surface_docs.py`; they read no runtime configuration.
4. **The guard parses `backend/pixi.toml`.** It depends on the task key `coverage-gates`, a task-name contract the root manifest and CI already rely on.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1–1.19, 2.1–2.3, 3.1–3.6, 4.1–4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1–15.4, 16–20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the targeted command in §3.1, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new test is `async def` (sync-test ratchet baseline is 0).
- **1.5 / 15.x**: Google-style Chinese docstrings; no metadata in comments; read the whole docstring region before editing it.
- **16**: evidence files stay in `docs/evidence/` (git-ignored).
- Do **not** run `assertion_freeze.py --update`, `verify-slice`, or any gate other than §3.1 — the main agent does that.
- **Whitelist (edit only these)**: `backend/src/tests/unit/test_wecom_client.py`, `backend/src/tests/unit/test_verify_slice_hash_roots.py` (new), `scripts/verify_slice.py`.
- **Out of scope**: `wecom_client.py` and every other production module, `backend/.coveragerc-xdist`, `scripts/check_coverage_per_module.py`, `backend/pixi.toml`, `docs/LEDGER.md`, the third finding in §0.3.
