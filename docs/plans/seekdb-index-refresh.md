# Task book — the vector index refresh that rides on the statistics refresh (T44)

## Summary (12 lines)

1. One decision of the user (2026-12-07): production side 丙 — the vector index stays asynchronous, and the index pipeline calls the engine's index refresh once per statistics refresh; the test-side fix is approved as part of the same slice.
2. The failing assertion: `tests/integration_seekdb/test_analyze_scheduler.py::test_write_path_refresh_makes_statistics_observable` asserts, right after it drained the background statistics refresh, that a dense search returns rows. It failed once, on 2026-12-06 at 22:01, with an empty list.
3. Why it can fail: the table's vector index is created with the engine's default `SYNC_MODE=ASYNC` — rows land in the table and the index catches up in the background — so the assertion asks for searchability within tens of milliseconds under a contract the engine defines as eventually consistent.
4. The fix in production: `_run_statistics_refresh` executes `CALL dbms_index_manager.refresh()` after `ANALYZE TABLE`, on the same pooled connection and under the raised statement timeout, before the timeout is restored. The statement comes from a new builder, `build_index_refresh_sql`.
5. Granularity, measured and stated: one call per statistics refresh — in the write path that is once per `SEEKDB_ANALYZE_ROW_THRESHOLD` changed rows (10 000 by default), once at start-up, and once per explicit `refresh_statistics()`. The ledger's "每批写入排空统计刷新时" is read as "at each statistics refresh the write path drains", not once per upsert batch. The ledger keeps the wording of the decision as it was recorded; the difference in the letter is put before the user in the LEDGER slice record.
6. Cost, measured on this machine: the call returns no rows and takes 0.20–0.80 s — twelve samples at 3 000 to 300 000 rows — in steps of about 100 ms that do not follow the row count (what the steps follow was not measured); the statistics sequence with it takes 0.32–0.43 s at 3 000 rows and 1.01–1.22 s at 300 000.
7. A failure of the call is reported under its own operation name, `index_refresh`: the background task and the start-up path log a warning and go on, as they do for a failing `ANALYZE`; the session timeout is restored either way.
8. Tests: four unit cases are added and three are extended — the sequence, the ANALYZE-failure branch, the background path, the start-up path and the builder. The integration case that failed keeps its steps and states its premise; the one other case of the suite that searches right after writing refreshes once before it searches and asserts that a dense search at once finds both rows — the assertion that pins the refresh.
9. What the fix does not cover, stated in the docstrings: rows committed during or after the call are picked up by the engine's own pipeline, not by it.
10. No configuration is added; the DDL and its sync mode are not touched.
11. Out of this slice: the engine's open defects on asynchronous indexes (recorded in the ledger's row of T44), a per-table form of the call, and the benchmark's baseline, which is re-measured and reported, not rebuilt.
12. Commits as landed: ledger first (branch status, T44's place in the order), then this book, the implementer's changes with the refreshed assertion baseline, the docs with the measured numbers, the review records; the LEDGER slice record last.

---

## §0 Background and measured data

### §0.1 Why the assertion can fail

The integration case seeds 3 000 rows in batches of 500 with a threshold of 2 000: the fourth batch crosses the threshold, the store schedules one background statistics refresh, the sixth batch is written while it runs, then the case awaits `drain_statistics()`, reads `SHOW TABLE STATUS.Rows >= 2000` and searches dense. The dense statement's plan is the vector index operator in every state measured (§0.2), and the vector index is maintained asynchronously by the engine: the vendor's release notes describe `sync_mode=async`, the default, as eventually consistent and name `CALL dbms_index_manager.refresh()` as the way to make recently committed rows searchable at once. Nothing in the repository called it before this slice.

The ledger's row of T44 records what the investigation of 2026-12-07 established and what it did not: the assertion is not covered by the engine's contract (established); the path the engine took on the evening of the failure is unknown (the container's logs were lost with its restart); 160 replicas of the case produced no empty result. The same row records three upstream reports of committed vectors missed by the approximate search under this configuration. This slice relies on the contract, not on a reproduction.

### §0.2 Measured facts (main agent; tree `a8bb39f`; engine image `oceanbase/seekdb:1.4.0-100000172026082615`, local container)

`backend/src/packages/harness/memory/seekdb_store.py` (667 lines): module docstring 1–31 (the statistics sentence at 24–27; the list of operations at 20–23); `_ANALYZE_QUERY_TIMEOUT_US` 75–78; `upsert` 215–280 (`_mutated_rows += len(entries)` at 278, `_schedule_statistics_refresh()` at 279); `delete` 282–301 (294–295); `warm_up` 332–346 (the warning at 345); `refresh_statistics` 348–356; `drain_statistics` 358–367; `_schedule_statistics_refresh` 400–420; `_refresh_statistics_quietly` 422–440 (the warning at 433–435, the tail recheck at 437–440); `_run_statistics_refresh` 442–498 (the ANALYZE at 481–482; the restore in the `finally` at 487–496; the mapping at 497–498); `_map_error` 649–667 (the list of operations in its docstring at 653).

`backend/src/packages/harness/memory/store.py`: `build_analyze_sql` 267–278, `build_query_timeout_read_sql` 281–287, `build_set_query_timeout_sql` 290–311 — the three builders the sequence uses; `build_index_refresh_sql` does not exist.

Who calls what, counted in the sources: `refresh_statistics()` is called at two places outside the tests — by `warm_up` (342), which `warm_memory_store` calls at start-up, and by `_refresh_statistics_quietly` (431) — and by the cleanup of the integration case; `drain_statistics()` at one place outside the tests, `prepare_memory` in `scripts/bench_scale.py` (730), and by the unit and integration tests. In production a statistics refresh therefore happens at start-up and once per threshold crossing, in the background; no production path waits for one.

The call, measured with a probe (`.omo/handoff/seekdb-flake/t44_probe.py`) on a scratch database:

| Rows in the table | `CALL dbms_index_manager.refresh()` | statistics sequence, first run | statistics sequence, second run |
|---:|---:|---:|---:|
| 3 000 | 300.6 ms (505.8 ms for the first call after the table was created) | 122.1 ms | 69.4 ms |
| 30 000 | 300.7 ms | 188.6 ms | 123.2 ms |
| 100 000 | 600.9 ms | 350.2 ms | 283.0 ms |

The call takes no argument and returns no rows (the probe read zero rows and no column description). It ran on a pooled connection of the store, after the store's own statistics refresh, without error.

Those are single samples. A second probe, after the first review (`t44_r1_probe.py`), took three samples of the call at each of four sizes: 701.1 / 200.7 / 400.9 ms at 3 000 rows, 801.3 / 200.7 / 400.9 at 30 000, 801.4 / 200.7 / 200.7 at 100 000 and 301.1 / 200.7 / 200.7 at 300 000 — twelve samples between 200.7 and 801.4 ms, in steps of about 100 ms (200.7, 301.1, 400.9, 701.1, 801.3 and 801.4 observed), the spread within one size larger than the spread between sizes. What the steps follow was not measured; the second review, probing further, found the first call after a write at 301–601 ms in 13 of 13 samples and idle repeated calls mostly at 200.7 ms, once at 801.3 ms. The statistics sequence with the call took 324–431 ms at 3 000 rows, 377–485 at 30 000, 609–624 at 100 000 and 1 007–1 219 at 300 000.

Determinism, measured with the same probe: the steps of the integration case, then the call, then a dense search at once — 0 empty results in 30 rounds.

The other case of the suite that searches right after writing, `test_hybrid_search_round_trip.py`: two rows are upserted and searched at once, keyword and hybrid, with no refresh of any kind — 0 empty keyword results and 0 empty hybrid results in 30 rounds. A dense search in the same state, measured after the first review (`t44_r1_probe.py`), returned nothing at once in 30 of 30 rounds and found the rows 83–178 ms after the upsert (median 167). The first review, searching at once, found the hybrid scores equal to the keyword scores in 30 of 30 rounds: the keyword half alone satisfies the case's hybrid assertion.

Plans, measured with a second probe (`t44_plan_probe.py`) on `EXPLAIN` of the dense statement: `VECTOR INDEX ADAPTIVE SCAN (PRE-FILTER)` in all four states — two rows without statistics (`EST.ROWS 2`, the pre-filter a range on the unique key `uk_ff_mem_ref`), 3 000 rows without statistics (`EST.ROWS 30`, the pre-filter an always-true range on the primary key), 3 000 rows after a statistics refresh (`EST.ROWS 3000`), two rows after it (`EST.ROWS 2`, the unique-key range again). So the hybrid case does go through the vector index operator; its thirty clean rounds did not come from a plan that avoids the index — its assertions are satisfied without the vector half.

Tests that exist: `backend/src/tests/unit/test_memory_seekdb_store.py` (22 cases; `FakeCursor.execute` at 62–83 records every statement and raises for a configured prefix; `FakeSeekDbPool` at 111–147; the sequence case at 351–364 asserts the whole list of executed statements; the ANALYZE-failure case at 367–381; the restore-failure case at 384–400; the unreadable-timeout case at 403–416; the background cases at 419–517; `test_warm_up_ensures_schema_then_refreshes` at 534–544; `test_warm_up_swallows_analyze_failure` at 547–557; `test_single_flight_and_tail_recheck` at 575–597). `backend/src/tests/unit/test_memory_retrieval_sql.py` (25 cases; the three expected statements at 493–495, the builder cases from 498). `backend/src/tests/integration_seekdb/` (16 cases in five modules; the two named above are the only ones that write and then search). The two unit files together: 47 passed.

Gates and scripts that touch this slice: the assertion baseline turns red until the main agent refreshes it; the comment gate reads the new and changed docstrings; `bench-scale --gate` is a manual gate — it is in no chain — whose baseline `scripts/.scale_baseline.json` holds the medians of the memory searches; its untimed phase awaits the store's own drain (`prepare_memory`, 730–733), so the timed samples run on an index that this slice has just refreshed.

Documents that describe the sequence: `docs/backend/memory.md` (the row of `store.py` at 22 lists the builders; the section "统计信息维护" begins at 514; "执行形态" at 534–538; "启动行为" at 540–547; "成本" at 549), `docs/test-strategy/README.md` (the seekdb suite at 24 and 50–56), `docs/backend/performance.md` (178–181), the module docstring of `backend/src/packages/harness/pools/seekdb_compat.py` (23–26), the docstring of `warm_memory_store` in `retrieval.py` (709–722).

### §0.3 Out of this slice

- The DDL and the index's sync mode: option 乙 of the decision, not taken.
- The descriptions of `analyze_row_threshold` in `retrieval_models.py`, `config/models.py` and `seekdb_compat.py`: they say the threshold triggers the statistics refresh, which stays true — the refresh is what changed.
- A per-table form of the call, if the engine has one: none was found in the vendor's notes the investigation read; the argument-less call is the documented one.
- The upstream defects of the asynchronous index: they are the engine's; this slice makes the suite's premise contractual and does not repair them.

---

## §1 Design decisions

**Decision — one builder.** `build_index_refresh_sql() -> str` in `store.py`, next to `build_analyze_sql`, returns `"CALL dbms_index_manager.refresh()"`. Its docstring states what the call does — makes the rows committed before it searchable through the vector index — and what it does not: rows committed during or after it are left to the engine's own pipeline. Every statement the store executes comes from a builder; this one is no exception.

**Decision — the call rides on the statistics refresh.** In `_run_statistics_refresh`, after `ANALYZE TABLE` and its `fetchall()`, the sequence executes the index refresh and fetches its result, then leaves the `finally` to restore the timeout as today. The order is fixed: ANALYZE, then the index refresh, then the restore. Three reasons: the three paths that reach the sequence — the write path's background task, the start-up path and an explicit call — all want the same thing, a table whose plan and whose index are both up to date; the call runs on a connection whose statement timeout is already raised, so a large table cannot be cut off by the default ten seconds; and one call per statistics refresh is the granularity the decision names, which keeps the cost at one call per threshold crossing.

**Decision — a failure is reported under its own name.** A driver error during the index refresh is mapped like the others, with `operation="index_refresh"`; one that happens during ANALYZE keeps `operation="analyze"`, and in that case the index refresh is not executed at all. The restore of the session timeout runs in both cases, because it sits in the `finally` the sequence already has. `refresh_statistics()` raises; `_refresh_statistics_quietly` and `warm_up` catch, log a warning and go on — the behaviour they have today for a failing ANALYZE, unchanged. The statistics are already refreshed when the index refresh fails; the index then catches up by itself, which is why a warning is enough on the background and start-up paths and why nothing retries the index refresh on its own.

**Decision — no configuration.** The decision is 丙 for every deployment; a knob to turn the call off would be an option nobody has asked for. The threshold keeps its meaning and its bounds.

**Decision — docstrings say what changed and no more.** The module docstring of `seekdb_store.py` gains the index refresh in its statistics sentence and `index_refresh` in its list of operations; `_run_statistics_refresh` describes the five steps; `refresh_statistics` names both operation values; `warm_up` says that its one refresh also refreshes the vector index; `drain_statistics` says that a drained refresh has refreshed the index when it ended successfully; `_refresh_statistics_quietly` keeps its warning and its tail recheck. The module docstring of `seekdb_compat.py`, the docstring of `warm_memory_store` and of `_map_error` list the new operation. Conditional sentences carry their condition: "rows committed before the call", "once per statistics refresh", "the plan degrades when the ANALYZE fails — not when the call does".

**Decision — tests.** Unit cases on the fake pool, the pattern of the file: the sequence case asserts the whole list of executed statements with the call in its place; the ANALYZE-failure case asserts that the call was not executed; two new cases cover the failure of the call on the explicit path (operation, ANALYZE executed, restore executed) and on the background path (the task swallows and ends without an exception, a warning is logged by `_refresh_statistics_quietly`, the task reference is cleared, the next crossing refreshes again); the start-up case asserts the call after the ANALYZE, and a new one that a failing call does not abort the start-up; one builder case asserts the exact string.

**Decision — the integration suite.** `test_write_path_refresh_makes_statistics_observable` keeps its steps: after this slice the drained refresh, when it ends successfully, has refreshed the index, so its dense search rests on the engine's contract, and its docstrings say so. No explicit refresh is added to it: the drain is the refresh — sixty measured rounds — and a second call would add nothing the case can see. The ledger's row for the test side — the wording the user approved — names an explicit refresh before the final assertion; this reading agrees in purpose and differs in the letter, and the LEDGER slice record says so for the user to overrule. `test_hybrid_search_round_trip` gains one refresh, `await store.refresh_statistics()` after its first upsert, and one assertion right after it: a dense search at once finds both rows. Without the refresh that search finds nothing at once — 30 of 30 rounds measured — so the assertion pins the refresh: with the line removed the case is red at it in 8 of 8 runs on the engine, and green in 8 of 8 with it (row 14 of §3.3). The case passed without the refresh before because its hybrid assertion is satisfied by the keyword half alone. The first version of this book said that no assertion could pin the line; that was wrong, and the first review showed it. The other three modules of the suite do not write to the index table and are untouched.

**Decision — documents.** The main agent edits them after the implementation, with the measured numbers: `docs/backend/memory.md` (the builder in the row of `store.py`; the five steps in "执行形态"; a paragraph on what the index refresh covers and what it costs, with the table of §0.2; the start-up paragraph), `docs/test-strategy/README.md` (the two cases of the suite described), `docs/backend/performance.md` (the sentence about what the write path executes).

---

## §2 Implementation checklist

### §2.1 `backend/src/packages/harness/memory/store.py`

- `build_index_refresh_sql` with a Chinese Google-style docstring: the contract of the call, its two limits, no argument and no rows.
- The module docstring's list of builders, if it lists them.

### §2.2 `backend/src/packages/harness/memory/seekdb_store.py`

- In `_run_statistics_refresh`: after the ANALYZE's `fetchall()`, `await cur.execute(build_index_refresh_sql())` and `await cur.fetchall()`. A local name for the operation that starts as `"analyze"` and becomes `"index_refresh"` before the call, used by the one mapping at the end — or an equivalent that keeps one mapping site.
- The import of the builder.
- Docstrings: module (statistics sentence, operations), `_run_statistics_refresh`, `refresh_statistics`, `warm_up`, `drain_statistics`, `_map_error`. `_refresh_statistics_quietly`'s warning text may name both, statistics and index; its control flow does not change.
- Nothing else: the threshold logic, the single flight, the tail recheck, `close`, `upsert`, `delete`, `search`.

### §2.3 `backend/src/packages/harness/pools/seekdb_compat.py`, `backend/src/packages/harness/memory/retrieval.py`

- Module docstring of `seekdb_compat.py`: the sequence it names gains the index refresh. Docstring of `warm_memory_store`: the one refresh includes the index refresh. No code.

### §2.4 Tests — §3

- `backend/src/tests/unit/test_memory_retrieval_sql.py`: one builder case.
- `backend/src/tests/unit/test_memory_seekdb_store.py`: three cases extended, three added.
- `backend/src/tests/integration_seekdb/test_analyze_scheduler.py`: docstrings only.
- `backend/src/tests/integration_seekdb/test_hybrid_search_round_trip.py`: one refresh, one dense assertion, and its docstrings.

### §2.5 Docs (main agent, after the implementation)

- `docs/backend/memory.md`, `docs/test-strategy/README.md`, `docs/backend/performance.md` as §1 says.

---

## §3 Tests

### §3.1 Targeted command (the implementer runs this, `cd backend && pixi run lint` and `pixi run typecheck` — nothing else)

```bash
cd backend && TMPDIR=/dev/shm/aac-tmp pixi run pytest \
  src/tests/unit/test_memory_seekdb_store.py \
  src/tests/unit/test_memory_retrieval_sql.py -q --asyncio-mode=auto
```

Expected for the implementer: exit 0, `51 passed` — the 47 that exist today and the four added; both files are tracked, so nothing waits for the main agent. The integration suite needs the engine and is run by the main agent.

### §3.2 Cases

"Prefix error" means `pool.error_prefixes = {"CALL": pymysql.err.OperationalError(1105, …)}` — the fake raises for every statement that begins with that prefix. The restore statement is `build_set_query_timeout_sql(captured)`, the raised one `build_set_query_timeout_sql(60_000_000)`.

**`test_memory_retrieval_sql.py`** — added:

| Case | Arrangement | Expected |
|---|---|---|
| `test_build_index_refresh_sql_exact` | the builder called with no argument | `"CALL dbms_index_manager.refresh()"` |

**`test_memory_seekdb_store.py`** — extended:

| Case | What changes |
|---|---|
| `test_refresh_statistics_captures_and_restores_query_timeout` | the executed list is read → raised set → ANALYZE → index refresh → restore; each with `None` parameters |
| `test_refresh_statistics_restores_timeout_when_analyze_fails` | one more assertion: the index refresh is not among the executed statements |
| `test_warm_up_ensures_schema_then_refreshes` | two more assertions: the index refresh is among the statements, after the ANALYZE |

**`test_memory_seekdb_store.py`** — added:

| Case | Arrangement | Expected |
|---|---|---|
| `test_refresh_statistics_restores_timeout_when_index_refresh_fails` | captured timeout 10 000 000; prefix error on `CALL` | `BusinessException` with `INTERNAL_ERROR` and `operation == "index_refresh"`; the ANALYZE and the restore are among the executed statements |
| `test_statistics_index_refresh_failure_does_not_break_upsert` | threshold 1; prefix error on `CALL`; one upsert, the task reference taken, `drain_statistics()`; a loguru sink capturing records around the drain; a second upsert and drain | the first task ended without an exception (`task.exception() is None`) and the reference is cleared; a captured record has level `WARNING` and function `_refresh_statistics_quietly`; two ANALYZE statements and two index refreshes were executed |
| `test_warm_up_swallows_index_refresh_failure` | prefix error on `CALL`; `warm_up()` | no exception; the DDL and the index refresh are among the executed statements |

**`tests/integration_seekdb/test_analyze_scheduler.py`** — the case keeps its five steps; its docstring and the module's say that the drained refresh refreshed the vector index, so the dense search rests on the engine's contract, and that rows written during the refresh are not covered by it.

**`tests/integration_seekdb/test_hybrid_search_round_trip.py`** — `await store.refresh_statistics()` between the first upsert and the keyword search, then at once a dense search whose hit set is asserted to be `{1, 2}`; the module docstring's chain and the case's docstring name both.

### §3.3 Mutation matrix (one row per clause of §1; listed before the implementation; observed by the main agent with a local executor, then reverted)

"U1" is `test_refresh_statistics_captures_and_restores_query_timeout`, "U2" `test_refresh_statistics_restores_timeout_when_analyze_fails`, "U3" `test_refresh_statistics_restores_timeout_when_index_refresh_fails`, "U4" `test_statistics_index_refresh_failure_does_not_break_upsert`, "U5" `test_warm_up_ensures_schema_then_refreshes`, "U6" `test_warm_up_swallows_index_refresh_failure`, "U7" `test_warm_up_swallows_analyze_failure`, "U8" `test_statistics_failure_does_not_break_upsert`, "U9" `test_refresh_statistics_rejects_unreadable_timeout`, "S1" `test_build_index_refresh_sql_exact`.

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | the index refresh runs on every statistics refresh | `seekdb_store`: the two lines of the call removed | U1, U3, U4, U5, U6 |
| 2 | after the ANALYZE | `seekdb_store`: the call moved before the ANALYZE | U1, U2, U3, U4, U5 |
| 3 | before the restore | `seekdb_store`: the call moved to the end of the `finally`, after the restore | U1, U2, U3, U9 |
| 4 | once | `seekdb_store`: the call executed twice | U1 |
| 5 | a failure is raised, not hidden | `seekdb_store`: the call wrapped so that its driver error is swallowed | U3, U4 |
| 6 | under `index_refresh` | `seekdb_store`: the operation name left at `"analyze"` | U3 |
| 7 | the restore still runs | `seekdb_store`: on a failed call the connection is closed and the restore skipped | U3 |
| 8 | no call after a failed ANALYZE | `seekdb_store`: the call moved into the `finally`, ahead of the restore | U2, U3, U9 |
| 9 | the statement is the builder's | `store`: the builder returns another string | S1 |
| 10 | the background task swallows | `seekdb_store`: `_refresh_statistics_quietly` re-raising after its warning | U4 |
| 11 | and says so | `seekdb_store`: the warning of `_refresh_statistics_quietly` removed | U4 |
| 12 | the start-up survives it | `seekdb_store`: `warm_up` re-raising after its warning | U6, U7 |
| 13 | the task reference is cleared | `seekdb_store`: `_stats_task` cleared only when the sequence succeeded | U4, U8 |

Control that is not a row: the threshold cases that count ANALYZE statements (419–452, 475–485, 520–531, 575–597) — they must stay green on every row, because none of them reads the new statement. A row that turns one of them red is a wrong mutant, not a finding.

Row 14 is observed on the engine, not with the unit executor:

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 14 | the hybrid case refreshes before it searches | `test_hybrid_search_round_trip.py`: the `refresh_statistics()` line removed, the case run on the engine | the case, at its dense assertion |

Not a row: the first integration case. It can fail without the fix only by chance — 160 replicas did not — so it cannot be made to turn red on demand; the pin of the sequence is the unit matrix, and the real-engine evidence is the acceptance probe.

### §3.4 Observed

Observed, by the main agent with a local executor, on the tree of `879d555`, again on the tree of the first review's corrections, and once more on `4d46d5f`: thirteen unit rows, each red on the cases the column names and on no others, and every row restored to the state it found; the threshold cases stayed green on every row, as the control requires. Row 14 on the engine (`.omo/handoff/seekdb-flake/mutate_integration.py`): eight rounds, each one run without the line and one with it — red at the dense assertion in every run without it, green in every run with it. The column was corrected twice. The first run contradicted seven rows as it was first written. Rows 2 and 3 omitted the failure cases: with the call ahead of the ANALYZE the failing-call case finds no ANALYZE behind it, and with the call after the restore its failure comes out under the wrong name. Row 5 omitted the background case — a hidden failure never reaches the warning that case asserts. Row 8 named the sequence case, which stays green: moved into the `finally` ahead of the restore, the call runs in the same order on the success path, and what the mutant breaks is the failed path — the call runs after a failed ANALYZE, under the wrong name, and once more on the closed connection of the unreadable-timeout case. Row 9 named three store cases, which compare the builder's output with itself: only the builder's own case pins the literal. Rows 12 and 13 omitted one existing case each, which the same mutants turn red. The first review found the eighth: row 3 also turns the unreadable-timeout case red, for the same reason as row 8, and the executor had not reported it — it dropped the failures of any case outside its table of names. The executor had three defects in all: a mutant indented one level too little, which broke the collection of the module; an anchor that matched in two functions; and those dropped failures. All three are fixed, and the executor now reports every failure it cannot name.

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 51 passed |
| The integration case on the real engine | `cd backend && pixi run tests-seekdb` | 16 passed |
| The premise of the case, measured | the probe's second section with its manual call removed, 60 rounds: the case's steps, `drain_statistics()`, a dense search at once | 0 empty results in 60 rounds |
| Cost on the real engine | `t44_accept.py` after the change: the statistics sequence with the call at 3 000 / 30 000 / 100 000 rows, three rounds each; `t44_r1_probe.py` at 3 000 / 30 000 / 100 000 / 300 000 | recorded: 406–516 / 524–761 / 618–720 ms; then 324–431 / 377–485 / 609–624 / 1 007–1 219 ms |
| The pin of the hybrid case's refresh | `.omo/handoff/seekdb-flake/mutate_integration.py`, eight rounds | red at the dense assertion in every run without the line, green in every run with it |
| Scale benchmark | `cd backend && pixi run bench-scale --gate` | exit 0; medians of the memory searches recorded next to the baseline's and next to the run before the change |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` (after the assertion baseline refresh) | exit 0 |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | clean |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0 |
| Mutations | §3.3 | every row red for the stated reason |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice seekdb-index-refresh` | 8/8 PASS on the final tree |

Acceptance narrative for the LEDGER: "The statistics refresh of the SeekDB index table now also refreshes the vector index: after ANALYZE, on the same pooled connection and under the raised statement timeout, the store calls the engine's index refresh, so that the rows committed before the call are searchable through the vector index once the refresh returns. The call happens once per statistics refresh — at start-up, once per threshold crossing in the write path, and on an explicit call — and costs 0.20 to 0.80 seconds on this machine, in steps of about 100 ms that did not follow the row count up to 300 000 rows. A failure of the call is reported under its own operation name, logged on the background and start-up paths, and never skips the restore of the session timeout. The integration case that failed once now rests on the engine's contract; the case measured 0 empty results in 60 rounds after the change. The hybrid round-trip case of the suite refreshes once before it searches and asserts that a dense search at once finds both rows; without the refresh that search finds nothing at once, so the assertion pins it. Two readings are put before the user: the call rides on each statistics refresh (once per 10 000 changed rows in the write path), not once per upsert batch; the case that failed once carries no explicit refresh of its own — the drained refresh is that refresh."

---

## §5 Risks and mitigations

1. **The fix is by contract, not by reproduction.** The failure was seen once and not reproduced in 160 replicas; the slice relies on the vendor's statement that the call makes earlier commits searchable, and on 30 measured rounds before and 60 after. If the case fails again, the engine's logs are the first thing to save (`docker logs seekdb-smoke` before any restart).
2. **Rows committed during the refresh are not covered by it.** The integration case writes its last two batches while the refresh runs; its search is satisfied by the first 2 000 rows. A production reader that needs the latest rows waits for the engine's pipeline, as before.
3. **The upstream defects remain.** Three reports describe committed vectors missed by the approximate search under this configuration; the call is the documented remedy for visibility, not a repair of those defects.
4. **One pooled connection is held 0.2 to 0.8 seconds longer per statistics refresh.** At the default threshold of 10 000 rows that is one call per 10 000 changed rows; the benchmark's gate is run before and after to see that no search median moves by more than its ratio allows.
5. **The refresh at start-up now includes the call.** The call took 0.2 to 0.8 seconds here at every size measured, a small table included; the start-up paragraph of the memory documentation names it.
6. **The first case's premise is not pinnable on demand.** The case that failed once passes without the fix in 160 of 160 replicas, so no mutation can be made to turn it red when the sequence loses its call; the pin of the sequence is the unit matrix, and the real-engine evidence is the acceptance probe. The hybrid case's refresh, by contrast, is pinned — row 14 of §3.3.
7. **The plan of a small table.** Measured: the dense statement goes through the vector index operator even for two rows, with a pre-filter on the unique key. If the engine changes that plan, the hybrid case's exposure changes with it; the explicit refresh covers both plans.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git command on the repository.
- **1.4**: every new test is `async def`; no sleep.
- **15.x**: Chinese Google-style docstrings; no metadata in comments; read the whole docstring before editing it; no mechanical replacement. Every sentence true, every conditional sentence with its condition.
- The forbidden phrase is written nowhere under the repository; nor any of the four unfinished-marker words that the todo gate counts.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `gates`, `tests-seekdb`, `bench-scale`, or any gate other than the named commands — the main agent does that.
- **Whitelist (edit only these)**: `backend/src/packages/harness/memory/store.py`, `backend/src/packages/harness/memory/seekdb_store.py`, `backend/src/packages/harness/pools/seekdb_compat.py` (module docstring only), `backend/src/packages/harness/memory/retrieval.py` (docstring of `warm_memory_store` only), `backend/src/tests/unit/test_memory_seekdb_store.py`, `backend/src/tests/unit/test_memory_retrieval_sql.py`, `backend/src/tests/integration_seekdb/test_analyze_scheduler.py` (docstrings only), `backend/src/tests/integration_seekdb/test_hybrid_search_round_trip.py`.
- **Out of scope**: everything else — in particular `docs/` (the main agent edits the documents with the measured numbers), the configuration models and their descriptions, the DDL, `scripts/bench_scale.py` and its baseline, `scripts/.assertion_baseline.json`.

---

## §7 Review record

### Main-agent review before Oracle (on the implementer's delivery)

| Point | What it was | Disposition |
|---|---|---|
| implementer | The delivery matched the book in every named point — eight files, 51 passed, lint and typecheck clean — and reported no disagreement. It reported one slip of its own: a function header dropped and restored in the middle of an edit | Read in the diff before any gate ran: the sequence, the operation name, the docstrings, the six unit cases and the two integration files are as §1 and §3.2 say; nothing outside the whitelist changed; `test_delete_counts_toward_threshold` is intact |
| main agent 1 | Four phrases of the delivery were broader than the facts: the builder's docstring called the index refresh the tail step of the sequence, and `warm_up` and `warm_memory_store` said the sequence ends with it — the restore of the session timeout is the last step; and the docstring of the start-up failure case named the ANALYZE where the case asserts the index refresh | Each reworded by the main agent before the gates ran: the step after the ANALYZE; the vector index is refreshed after the ANALYZE; the case's docstring made to match its assertions |
| main agent 2 | Seven rows of §3.3 named sets the first run contradicted — §3.4 lists them — and the executor had two defects of its own | The column rewritten from the observation; the executor fixed; the six rows re-run |

Verified after these corrections: the targeted command 51 passed; lint and typecheck clean; `tests-seekdb` 16 passed, twice; the matrix as §3.4 records; the acceptance probe — the case's steps and `drain_statistics()` followed by a dense search at once, 0 empty results in 60 rounds, and the statistics sequence with the index refresh at 406–516 ms for 3 000 rows, 524–761 ms for 30 000 and 618–720 ms for 100 000; the scale benchmark's gate PASS once before the change and twice after it, twenty cases within three times the baseline medians each time, the memory searches' medians inside their run-to-run spread (dense at 100 000 rows 5.75 ms before, 11.74 and 5.34 ms after, against a baseline of 8.50; dense at 10 000 rows 17.30, 18.63 and 25.86 against 62.66); the repo gates exit 0 — 3951 passed with twenty-four coverage groups, comment gate 0 violations, unfinished-marker gate 7 = 7 over 45 documents, document gate 874 files, assertion freeze 251 files / 10 821 asserts / 812 raises, hash roots 894 files, prose-pin 71 ≤ 71.

### Oracle review 1 (on `cd87fef`, 2026-12-07)

**FAIL — 0 P0, 0 P1, 1 P2, 5 P3.** The code and the tests were found sound on the real engine: the sequence runs read → raised set → ANALYZE → call → restore under the raised timeout; a failing call surfaces as `index_refresh` with the restore done, on the start-up and the background path alike; a dense search after the drain returned rows in 30 of 30 rounds; rows committed during the call were searchable once it returned, except those of its last ~45 ms. The findings were records, conditions and the wording of the cost:

| Finding | What it was | Disposition |
|---|---|---|
| P2-1 | Row 3 of §3.3 also turns the unreadable-timeout case red, as row 8 does — the call, moved into the `finally`, runs once more on a closed connection; the column, §3.4 and this record said otherwise | The column corrected; the cause found in the executor — it dropped the failures of cases outside its table of names — and fixed; all thirteen rows re-run |
| P3-1 | The book said that no assertion could pin the hybrid case's refresh. The review measured the opposite: in that case's state a dense search at once returns nothing, and the hybrid scores equal the keyword scores — the case passes without the refresh because its hybrid assertion is satisfied by the keyword half alone | A dense assertion added right after the refresh; with the line removed the case is red at it in 8 of 8 runs on the engine. §0.2, §1, §3.2, §3.3, §5.6 rewritten and the wrong claim withdrawn |
| P3-2 | Five sentences lacked their condition: a drained refresh has refreshed the index only when the task succeeded; the plan degrades only when the ANALYZE fails, not when the call does | Conditions added to `drain_statistics`, `warm_up` and its warning, `warm_memory_store`, the first integration case's docstrings and the memory document |
| P3-3 | The summary and §2.4 counted four, then two, extended cases; the tree has three | Corrected |
| P3-4 | The cost was written from single samples as if it grew with the row count; twelve samples show steps of about 100 ms and no growth with size up to 300 000 rows; "the default ten seconds interrupts ANALYZE and the index refresh" had no measurement behind its second half | Summary, §0.2, §4, §5 and the memory document rewritten from the twelve samples; the unmeasured half deleted |
| P3-5 | Two readings differ from the letter of the ledger's rows — the wording the user approved: the granularity, and the absence of an explicit refresh inside the first case; they must be put before the user in the LEDGER slice record, and the argument that a second call would hide a regression did not hold | §1 states the difference and withdraws the argument; the LEDGER slice record carries both readings |

Verified after this round: the targeted command 51 passed; lint and typecheck clean; `tests-seekdb` 16 passed with the dense assertion in place; the unit matrix re-run on this tree, thirteen rows as the column says, the executor now reporting every failure it cannot name; row 14 on the engine, eight of eight runs red without the line and eight of eight green with it; the probes of §0.2; the repo gates exit 0 — 3951 passed with twenty-four coverage groups, comment gate 0 violations, unfinished-marker gate 7 = 7 over 45 documents, document gate 874 files, assertion freeze 251 files / 10 821 asserts / 812 raises (the freeze reads `backend/src/tests/unit/*.py` only, so the new assertion of the integration suite leaves it unchanged), hash roots 894 files, prose-pin 71 ≤ 71.

### Oracle review 2 (on `6fde905`, 2026-12-07)

**PASS — 0 P0, 0 P1, 0 P2, 4 P3**, the scope of a next round "none": the six findings of the first round were found closed, the matrix 13 of 13 and row 14 8 of 8 re-run, and every number of §0.2, §4 and §5 matched to the probes' outputs. R3(a) allowed the tree as it stood; R3(b) allowed the ledger commit once its record carries the two readings with the ledger's own words. The four findings were wording and were corrected by the main agent without a further round, as the review proposed:

| Finding | What it was | Disposition |
|---|---|---|
| P3-1 | The test-strategy document had not followed the dense assertion: its chain lacked the dense read, and its sentence about the first case lacked the condition | Both lines updated |
| P3-2 | The narrative this book offers for the LEDGER named neither reading; and it attributed "an explicit refresh before the final assertion" to the user's words, where that is the ledger row's wording — the user's words approved the item | The sentence of the two readings added to the narrative; §1 now says "the wording the user approved" |
| P3-3 | The cost was said to follow the engine's backlog — an inference of the first review, never measured; the lists of observed values omitted 801.4 | The summary, §0.2 and the memory document say that what the steps follow was not measured, and name all six values |
| P3-4 | The condition added after the first review was itself too weak: the plan degrades only when the statistics were not already in place — a table with statistics keeps them when a later ANALYZE fails, as the review measured; and a warning that predates this slice claimed "statistics refreshed" where the ANALYZE may have failed first | `warm_memory_store`, the memory document and the start-up warning say "when the statistics are not in place"; §1 says "when it ends successfully"; the restore-failure warning of the sequence says "when the ANALYZE succeeded" |

Verified after this round, on the tree `4d46d5f` and the documents that follow it: the targeted command 51 passed; lint and typecheck clean; `tests-seekdb` 16 passed; the comment gate 0 violations; the unit matrix re-run, thirteen of thirteen as the column says; row 14 on the engine, six of six runs red without the line and green with it; the repo gates exit 0 — 3951 passed with twenty-four coverage groups, unfinished-marker gate 7 = 7 over 45 documents, document gate 874 files, assertion freeze 251 files / 10 821 asserts / 812 raises, hash roots 894 files, prose-pin 71 ≤ 71. The review asked for no next round; this record is the pass record of the slice.
