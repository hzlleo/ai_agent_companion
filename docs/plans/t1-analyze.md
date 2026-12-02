## Summary (12 lines)

1. Root cause verified: `INSERT`/`upsert` never refreshes SeekDB optimizer statistics; with zero stats the dense path degrades (24.8× at 50k in the main-agent probe).
2. Fix shape: a *store-owned statistics maintenance loop* — startup refresh + write-path threshold refresh, executed as a tracked background task, never inline in a user-facing await.
3. Trigger: cumulative mutated rows ≥ 10 000 (configurable, `0` disables write-path trigger); single-flight; counter reset at trigger; no time cooldown.
4. Execution: `asyncio` task, registered with the global `BackgroundTaskManager` when injected, self-tracked otherwise; `close()` cancels; failures log only.
5. `ANALYZE` runs on one pooled connection with `ob_query_timeout` raised to 60 s and restored in `finally` (capture via `SELECT @@ob_query_timeout`).
6. Startup: `app/main.py` obtains the store, then `await warm_memory_store(store)` → `ensure_schema` + one `ANALYZE` (not threshold-gated), fixing the "upgrade over an already-populated table" hole.
7. Boundary: `ANALYZE` repairs optimizer statistics only. Full-text tombstone degradation (T2, keyword/hybrid 3–5×) is *not* fixed by `ANALYZE` — T2 stays separate.
8. Observable test signal found by experiment: `SHOW TABLE STATUS LIKE 'ff_memory_index'` column `Rows` is `0` after 20k/30k/40k inserts and becomes the exact row count after `ANALYZE`; `EXPLAIN` `EST.ROWS` flips 99 → 59999. Integration test asserts the former.
9. Tests: fake-pool unit tests for trigger/single-flight/failure isolation/close-cancel/timeout restore; one real-engine integration test; all `async def`; no sync tests added.
10. Bench: route `bench_scale.py` through the store's statistics path (drop the ad-hoc `_analyze_seekdb_index`), add a `50k` memory scale point — the 24.8× window — so removing the scheduler turns `bench-scale --gate` red.
11. Config: `SEEKDB_ANALYZE_ROW_THRESHOLD` in `SeekDBSettings` / `SeekDBStoreConfig`; regenerate `.env.example`, `config.example.yaml`, `config.md` env block, examples-JSON.
12. Single slice, 7 atomic commits, each green; no new source modules (red-probe gate unaffected); docs and LEDGER updated last.

---

## §0 Background and measured data

### §0.1 Why this is a root fix, not a mitigation

The invariant that is broken today: *the SeekDB optimizer's statistics for `ff_memory_index` are refreshed only by the benchmark script; the production write path never refreshes them.* SeekDB (like the MySQL-protocol engine under it) does **not** update statistics on `INSERT`; a table with 20k/30k/40k rows reports `SHOW TABLE STATUS ... Rows = 0` until an explicit `ANALYZE`. With zero statistics the dense plan/serving path degrades by up to 24.8× in the 50k window. The fix must make statistic freshness a property of the storage component, not an operator ritual (`docs/LEDGER.md` §2 constraint 20).

### §0.2 Main-agent probe (canonical numbers; `/tmp/opencode/t1_probe.py`, `seekdb-smoke`, image `oceanbase/seekdb:1.4.0-100000172026082615`)

| rows | `ANALYZE` ms | dense before ms | dense after ms | ratio |
|---:|---:|---:|---:|---:|
| 10k | 297 | 67.6 | 45.2 | 1.5× |
| 50k | 863 | 146.0 | 5.9 | **24.8×** |
| 100k | 1295 | 9.0 | 8.1 | 1.1× |

Empty table: first `ANALYZE` 983 ms, then 57–88 ms. Cost ~13 µs/row, linear on the main agent's host.

### §0.3 Planner-side experiments (this session, same container, host under load)

- Statistics staleness is real and deterministic: after seeding 20 000 / 30 000 / 40 000 rows through `SeekDBStore.upsert`, `SHOW TABLE STATUS LIKE 'ff_memory_index'` reported `Rows = 0`; `EXPLAIN` dense reported `EST.ROWS = 99`.
- `ANALYZE TABLE ff_memory_index` then reported `Rows = 20000` / `30000` exactly; `EXPLAIN` `EST.ROWS` became `59999` (3× extrapolation of the estimate — see §3.3 for why the test asserts table status, not the estimate).
- `ANALYZE` cost under load: empty 88 ms, 20k 522 ms, 30–40k 2.9–3.2 s (host-load sensitive; treat the 13 µs/row table as the design bound and re-measure in `bench_scale`).
- Timeout knobs: `SELECT @@ob_query_timeout` → `10000000` (10 s); `SET SESSION ob_query_timeout = 60000000` is accepted and readable; `ob_trx_timeout` default 86 400 s.
- Full-text tombstone boundary (40k rows, 20k deleted, host under load): keyword 245.8 ms fresh → 199.3 ms after deletes (no analyze) → 177.7 ms after `ANALYZE`. Direction is noise ("fresh" came out slowest) and this probe does not by itself evidence the boundary; the T1/T2 boundary rests on the R4-8 Oracle result cited in §1.4. Consistent with the R4-8 Oracle finding that `DROP`/rebuild — not `ANALYZE` — repairs the full-text index (LEDGER §5, R4-8 P2: removing `DROP` made keyword/hybrid fail at 3–5×).

### §0.4 Existing code facts (verified, line numbers on `31099b5`)

- `backend/src/packages/harness/memory/seekdb_store.py`: `__init__` 137–155, `ensure_schema` 170–186, `upsert` 188–251 (write at 250), `delete` 253–270 (write at 264), `close` 301–311, `_run_write` 358–375, `_run_fetch` 377–403. No `ANALYZE` anywhere.
- `backend/src/packages/harness/memory/store.py`: builders at 154 / 203 / 247 / 274 / 362; `build_delete_sql` ends at 256. `MemoryStore` protocol 73–146.
- `backend/src/packages/harness/memory/retrieval_models.py`: `SeekDBStoreConfig` 200–247.
- `backend/src/packages/harness/config/models.py`: `SeekDBSettings` 466–570.
- `backend/src/packages/harness/pools/seekdb_compat.py`: `SeekDbResolvedConfig` 54–75, `resolve_seekdb_config` 78–123.
- `backend/src/packages/harness/memory/retrieval.py`: `build_memory_store` 656–700.
- `backend/src/app/main.py`: `build_memory_store` call at 311, services assembly 312, scheduler start 321; shutdown chain 386–396.
- `backend/src/packages/harness/core/background_tasks.py`: `BackgroundTaskManager` 70–205, global singleton 209.
- `backend/src/packages/harness/scheduler.py`: central scheduler only instantiated when duty / dream / reminder / flow is enabled (`app/main.py` 1388–1408).
- `scripts/bench_scale.py`: seeding 906–925, `prepare_memory` 698–721 (calls `_analyze_seekdb_index(pool)` at 714), helper 944–958, memory scales 138 / 361–400.
- Tests: `backend/src/tests/unit/test_memory_seekdb_store.py` (8 async cases, fake pool at 47–145), `backend/src/tests/unit/test_memory_retrieval_sql.py` (378–480), `backend/src/tests/unit/test_pools_seekdb.py` (300–360), `backend/src/tests/integration_seekdb/` (15 cases total: 1 + 12 + 1 + 1).
- Gates: `docs-truth` = `generate_examples_env.py --check-docs` + `todo_freeze_check --enforce`; `doc-counts`; `surface-check` (re-checks `.env.example` keys); `assertion-freeze` (new unit test file = red; put new unit tests in existing files); `red-probe --gate` (new *source* files must be registered — we add none); `prose-pin`; `sync-test-ratchet` (0 sync tests).

---

## §1 Design decisions (answers to the seven mandatory questions)

### §1.1 Q1 — trigger policy: threshold without cooldown (option b, reduced)

**Decision:** write-path trigger on *cumulative mutated rows since the last refresh* ≥ `analyze_row_threshold`, default **10 000**; counter reset when the refresh is scheduled; single-flight (no second schedule while one is in flight); **no time cooldown**; `delete` counts 1 row.

**Why not the alternatives**

- (a) threshold only — that *is* the decision; the question is cooldown/time/startup.
- (c) time scheduling — rejected: a periodic tick does work when nothing changed, and the only periodic primitive in this repo is the central `Scheduler`, which is *not instantiated* unless duty/dream/reminder/flow is enabled (`app/main.py:1388-1408`). Tying a storage invariant to unrelated feature flags would be a new failure mode.
- (b) threshold + cooldown — rejected: a cooldown can starve the *final* refresh at the end of a burst (import writes 100k rows in 2 min; cooldown suppresses the last trigger; stats stay at the 20k snapshot — exactly the post-import window that must be correct). A threshold that resets on trigger already bounds frequency; cost is self-limiting (one `ANALYZE` per N rows written).
- (d) startup + threshold — accepted as startup *plus* threshold (§1.3), not as a substitute.

**Why N = 10 000**

- **Root cause (bisected on the real engine):** the failure condition is the optimizer's estimated row count falling below the threshold at which `VECTOR INDEX ADAPTIVE SCAN` uses the index; on this image `est` switches between 20 000 and 40 000. Zero statistics (`est = 99`) and a 5× stale estimate (`est = 10 000` on a 40–50k table) both degrade to brute-force scan (74–80 ms); `est >= 40 000` takes the index (3–7 ms). With triggers every N rows the estimate lags the true count by at most N, so the degraded band shrinks to actual ∈ [cliff, cliff + N]. The main-agent table (10k: 1.5×, 50k: 24.8×, 100k: 1.1×) was measured on one incrementally seeded table where each "before" carried the previous size's 5×-stale estimate, and the LEDGER ×13 plus this review's 22.7× (fresh table, zero statistics) are the zero-statistics case.
- Cost: below ~100k rows `ANALYZE` wall time is dominated by host load, not row count (measured: empty 46–983 ms, 10k 248–297 ms, 50k 128–863 ms, up to 1.9–3.2 s under load; main-agent 100k 1.3 s); at ≥1M rows it is near-linear (~13 s at 1M). A 100k import under the 10k threshold pays ~10 background `ANALYZE` calls, order of 1–20 s in total (untimed for users: production indexing is fire-and-forget through `BackgroundTaskManager`).
- Floor: values `1..999` are rejected at config validation (below that, `ANALYZE` overhead dominates); `0` disables the write-path trigger only.
- Not configurable-by-accident: minimum interval is *not* a knob; if an operator wants less overhead they raise the threshold.

### §1.2 Q2 — execution form: tracked background task (option b)

**Decision:** `asyncio.create_task` created by the store; registered with an injected `BackgroundTaskManager`. `build_memory_store` passes the global singleton on **both** branches (`retrieval.py:698` injected pool and `:700` self-owned pool — the route-level store in `api/memories.py:146` goes through `build_memory_store`, so both must be spelled out), consistent with how `MemoryIndexer` is bound (`main.py:350–354`). Only a direct `SeekDBStore(...)` construction (unit tests, bench, integration tests) has no manager and self-tracks the task in `_stats_task`. A public `await drain_statistics()` is the deterministic join point for tests, the bench, and `close()`'s sibling paths.

**Rejected forms**

- (a) synchronous inside the triggering `upsert`: blocks the caller for up to 1.3 s at 100k. Production indexing is fire-and-forget so it would be "only" a background-thread stall, but the same store is used inline by dream consolidation and by the route-level store; a 1.3 s stall inside an awaited call is a behavior change reviewers cannot easily bound.
- (c) central scheduler: see §1.1 — not always instantiated; also couples a storage invariant to subscription flags and adds a second scheduling model.

**Consequences that must be implemented and tested**

- `close()` cancels `_stats_task` (await with `return_exceptions=True`) *before* the owned-pool close; injected-pool `close()` still cancels the task even though the pool is a no-op (documented deviation from the current "injected pool → no-op" wording).
- Single-flight: a lock + `_stats_task` check; a trigger while one refresh is in flight does not create a second task; rows written during the refresh are counted and can trigger again after it completes.
- Failures: the background payload logs `warning` with the exception and never raises (statistics are an optimization; a failed refresh must not fail a write). The counter is reset at schedule time, so the next threshold crossing retries — bounded, not a hot loop.
- Shutdown: app drain (`background_task_manager.shutdown`) runs before `pool_manager.stop()` (`app/main.py:386-393`), so an in-flight refresh finishes or is cancelled before the pool dies. The drain grace is `_BACKGROUND_DRAIN_TIMEOUT_SECONDS = 10.0` (`main.py:264`), shorter than the 60 s statement ceiling: an `ANALYZE` longer than 10 s (roughly ≥500k rows) is cancelled mid-statement at shutdown and the pool closes right after — harmless there. For `close()` on an injected pool the cancel path must `conn.close()` before re-raising `CancelledError`, because aiomysql's release does not check for an in-flight result and would otherwise hand a dirty connection back to the shared pool.

### §1.3 Q3 — first statistics and startup

**Decision:** yes — one unconditional startup refresh, hooked at app lifespan.

- `app/main.py:311`: after `app.state.memory_store = build_memory_store(settings)`, call `await warm_memory_store(app.state.memory_store)`.
- `warm_memory_store(store)` lives in `retrieval.py` (the module that owns store construction) and dispatches on the concrete `SeekDBStore`; for `SQLiteFallbackStore` it is a documented no-op (no optimizer statistics exist).
- `SeekDBStore.warm_up()` = `ensure_schema()` + `refresh_statistics()`. Consequences, documented: with `SEEKDB_ENABLED=true` the index DDL is created at startup instead of at the first write; a broken DDL fails startup (fail loud, consistent with the pool `start()` contract). `ANALYZE` failure at startup logs a warning and does not abort (degraded dense path, still functional).
- This is **not** threshold-gated: the production upgrade path is "deploy T1 over a table that already has 100k rows with no statistics" — the counter starts at 0, so without an unconditional startup refresh the P1 hole would survive until 10k new memories arrive. Measured cost: 46–983 ms empty, ~1.3 s at 100k (main agent), up to ~3 s under load.
- **Decision: keep it unconditional.** A `Rows == 0` gate would only recognise "never analyzed", not "stale", so it adds a query and a second heuristic for little gain; revisit (gate or larger threshold) only if tables are expected past ~500k rows, where the blocking boot cost becomes material (1M ≈ 13 s on the main agent's host).
- Test impact: `create_app` tests use the SQLite fallback (no-op); integration test for `warm_up` uses the real engine.

### §1.4 Q4 — boundary against T2 (full-text tombstones)

**Decision:** T1 repairs optimizer statistics only; the full-text tombstone debt stays T2.

- Evidence: R4-8 Oracle proved the degradation survives a chunked `DELETE`: with the run-start `DROP` removed and only chunked deletes kept, keyword/hybrid exceeded 3× (up to 5.44×) while dense was unaffected (LEDGER §5 R4-8), i.e. only a table rebuild repairs the full-text index; the planner probe above (`ANALYZE` after a 20k delete does not recover keyword latency) agrees. `ANALYZE` recomputes cardinality/selectivity; it does not reclaim full-text index segments.
- Therefore: document in `docs/backend/memory.md` that `ANALYZE` is not a compaction primitive; `delete` contributes to the row-mutation counter (it does refresh row counts, which helps estimates) but the T2 remedy (`OPTIMIZE`/rebuild scheduling) remains a separate slice.

### §1.5 Q5 — configuration surface and documentation

**Decision:** expose `analyze_row_threshold` as a real config key (constraint 6: every config key must be manageable through `.env.example` / `config.example.yaml` / Setup Wizard).

- `SeekDBSettings.analyze_row_threshold` (env `SEEKDB_ANALYZE_ROW_THRESHOLD`, default `10000`, allowed `0` or `1000..10_000_000`), `SeekDBStoreConfig.analyze_row_threshold` (same validation, memory-domain DTO), `SeekDbResolvedConfig.analyze_row_threshold`, mapping in `resolve_seekdb_config` and `build_memory_store`.
- Code constants (not config): the raised `ob_query_timeout` ceiling `60_000_000` µs (a protocol safety valve, not an operational knob) and the default threshold *lives* in the model, not duplicated in the store.
- Documentation landing points: `docs/backend/memory.md` — new subsection "统计信息维护" under 检索层 (trigger policy, startup behavior, cost, T2 boundary, how to observe `SHOW TABLE STATUS`); `docs/backend/performance.md` — replace the "bench does ANALYZE after seeding" paragraph with "bench relies on the store's statistics path; the 50k point is the T1 regression guard"; `docs/backend/config.md` — env table regenerated (`--sync-docs`), not hand-edited; `docs/LEDGER.md` — §5 slice record + §6 T1 status.
- Setup Wizard is covered automatically: `wizard_generators._STEP_DEFINITIONS` builds its schema from `.env.example` by the `SEEKDB_` prefix, so the new key appears without a wizard edit; `config.example.yaml` and `extensions_config.example.json` are unaffected (SeekDB is env-only; their generators carry zero SeekDB references) — the latter is dropped from the whitelist.
- `backend/src/packages/harness/pools/seekdb_compat.py:20–21` module docstring ("无跨语句事务需求") gains one sentence: statistics refresh runs `SET SESSION → ANALYZE → SET SESSION` on one connection — session state, not a transaction; because the aiomysql pool reuses connections across `acquire` and session variables demonstrably leak, the restore in `finally` is mandatory.
- Regeneration is a required DoD step (`pixi run gen-examples`, `python ../scripts/generate_examples_env.py --sync-docs`), because `docs-truth` and `surface-check` compare the templates and the env block against the models.

### §1.6 Q6 — testing surface, including the *observable* real-engine signal

**(a) Real-engine signal — found by experiment, not assumed.** `SHOW TABLE STATUS LIKE 'ff_memory_index'` column 5 (`Rows`) is the statistics estimate: verified `0` with 20 000 / 30 000 / 40 000 inserted rows (no auto-stats), and exactly `20000` / `30000` after `ANALYZE`. `SHOW INDEX ... CARDINALITY` is `None` on this image (main agent's observation, re-confirmed here); `information_schema.statistics.CARDINALITY` is also `NULL`. `EXPLAIN` `EST.ROWS` also changes (99 → 59999) but is a 3×-extrapolated estimate — assert on `SHOW TABLE STATUS.Rows` (`> 0` and `>= threshold`), not on the estimate and not on cardinality.

**(b) Fake-pool unit tests** (see §3.2 for the exact list): threshold accumulation, single-flight, failure isolation, `close()` cancellation, timeout capture/restore, `0` disables, `warm_up` ordering, config validation. Existing fake-pool tests stay untouched (default threshold 10 000 cannot trigger on 2-row upserts).

**(c) Bench de-duplication.** Yes: delete `_analyze_seekdb_index` and have `prepare_memory` call `await store.drain_statistics()` (the store's own path) instead. Keeping the raw helper would let a regression in the scheduler stay invisible to `bench-scale --gate`; the bench must *depend* on the production path. Add the `50k` memory scale point (dense/keyword/hybrid) — the window where the regression is 24.8× — and rebuild the baseline. Rationale for keeping a separate stats step at all: the store's refresh is asynchronous, so the bench must join it before sampling (`drain_statistics`), otherwise the first samples could race the refresh.

### §1.7 Q7 — slicing

**Decision: one slice.** The pieces are one invariant (statistics freshness) with one observable acceptance (integration test + bench 50k). Splitting config from behavior would create an intermediate commit where the threshold exists but does nothing, or where the behavior is hardcoded and then rewritten — both are churn. Commit sequence (seven atomic commits, each green): (1) SQL builders + `SeekDBStoreConfig`/`SeekDBSettings` field + builder/config unit tests; (2) store refresh path + fake-pool extensions + store unit tests; (3) wiring — `build_memory_store`, `warm_memory_store`, `main.py` startup + `test_app_main.py`/`test_config_settings.py` assertions; (4) bench 50k case + retire `_analyze_seekdb_index` + baseline rebuild (reviewed); (5) integration test; (6) docs; (7) LEDGER.

---

## §2 Implementation checklist (file:line, decision-complete)

### §2.1 SQL builders — `backend/src/packages/harness/memory/store.py`

- Extend `__all__` (62–70) with `build_analyze_sql`, `build_query_timeout_read_sql`, `build_set_query_timeout_sql`.
- After `build_delete_sql` (ends 256), add:
  - `build_analyze_sql() -> str` → `"ANALYZE TABLE ff_memory_index"`; Google-style Chinese docstring stating that statistics are not auto-updated on insert and that this statement refreshes optimizer estimates only (not full-text segments).
  - `build_query_timeout_read_sql() -> str` → `"SELECT @@ob_query_timeout AS query_timeout_us"`.
  - `build_set_query_timeout_sql(timeout_us: int) -> str` → `"SET SESSION ob_query_timeout = {timeout_us}"`; validate `timeout_us >= 1` (`VALIDATION_ERROR`).
- Rationale for builders: repo rule "全部语句经 memory.store 构建器产出"; the bench's literal string disappears.

### §2.2 Config chain

- `backend/src/packages/harness/memory/retrieval_models.py:200-250` — add `analyze_row_threshold: int = Field(default=10_000, ge=0, le=10_000_000, description=...)`; add a `@model_validator(mode="after")` (or extend the existing one) rejecting `1..999` with a clear `ValueError`; update the class docstring attribute list.
- `backend/src/packages/harness/config/models.py:466-570` — same field and validation in `SeekDBSettings`, env prefix `SEEKDB_`, docstring attribute list.
- `backend/src/packages/harness/pools/seekdb_compat.py:54-123` — add the field to `SeekDbResolvedConfig` and map it in `resolve_seekdb_config`.
- `backend/src/packages/harness/memory/retrieval.py:684-700` — carry the field into `SeekDBStoreConfig`.

### §2.3 Store behavior — `backend/src/packages/harness/memory/seekdb_store.py`

- Module constants: `_ANALYZE_QUERY_TIMEOUT_US: Final[int] = 60_000_000` with a docstring/comment explaining the 10 s default `ob_query_timeout` would abort a large-table `ANALYZE`, and that the value is restored after the statement.
- `__init__` (137–155): add keyword-only `background_manager: BackgroundTaskManager | None = None`; initialize `_stats_lock`, `_stats_task: asyncio.Task[None] | None`, `_mutated_rows = 0`; document ownership.
- Counter placement facts: `upsert` has **no inner chunking** — the ≤500/batch figure is the bench's `_BATCH=500` on the caller side; the store issues one statement via `build_upsert_sql(len(entries))`, so `+= len(entries)` once is correct. `delete` is a single-row API; production deletions reach it one row at a time through `_fire_index_deletes → indexer.dispatch_delete` (fire-and-forget), so the increment happens inside a background task — `SeekDBStore.delete` is the only correct single point.
- `upsert` (188–251): after `await self._run_write(...)` (250) and before the debug log, `self._mutated_rows += len(entries)` and `self._schedule_statistics_refresh()`.
- `delete` (253–270): after the write (264), `self._mutated_rows += 1` and `self._schedule_statistics_refresh()`.
- New public methods (place after `search`, before `close`, with Google-style Chinese docstrings only where the repo's comment policy applies — all new docstrings must obey 15.1–15.4):
  - `async def warm_up(self) -> None` — `ensure_schema()` then `refresh_statistics()`, refresh failures logged as warning and swallowed. Called once by the app; idempotent enough for repeated calls (schema guard + one extra `ANALYZE`).
  - `async def refresh_statistics(self) -> None` — acquires `_stats_lock`, calls `_run_statistics_refresh()`; raises `BusinessException` on driver failure (mapped with `operation="analyze"`).
  - `async def drain_statistics(self) -> None` — awaits `_stats_task` with `return_exceptions=True`; no-op when absent; used by tests, bench, and `close()`'s cancel path is separate.
- New private methods:
  - `_schedule_statistics_refresh(self) -> None` — no-op if `config.analyze_row_threshold == 0`, counter below threshold, `_stats_task` alive, or `background_manager.is_shutting_down`; else reset counter, create `_refresh_statistics_quietly()`, register with the manager when present, keep the reference, and clear it in the task's `finally`.
  - `async def _refresh_statistics_quietly(self) -> None` — `try: await self.refresh_statistics()` `except Exception: logger.opt(exception=True).warning(...)`; the lock is acquired exactly once, inside `refresh_statistics`; **this path must not wrap the call in `async with self._stats_lock`** (`asyncio.Lock` is not reentrant; nesting self-deadlocks, and a deadlocked background task only shows up as "never analyzes again" with no error). `CancelledError` is `BaseException` and propagates by design. In the task's `finally`, after clearing `_stats_task`, re-check `self._mutated_rows >= threshold` and call `_schedule_statistics_refresh()` again so a burst that ends during an in-flight refresh still gets its tail analyzed (the same starvation a naive cooldown would cause).
  - `async def _run_statistics_refresh(self) -> None` — single `pool.acquire()`: read `SELECT @@ob_query_timeout`, `SET SESSION ob_query_timeout = max(current, _ANALYZE_QUERY_TIMEOUT_US)`, `ANALYZE`, `fetchall()` (on this image the result set is empty — kept purely to consume it so the connection stays in step; a standard MySQL-protocol server returns Table/Op/Msg rows), then restore the captured value in `finally` (restore failures logged); map driver errors with `_map_error("analyze", exc)`. Note: `_run_write` cannot be used (separate connections per statement).
- `close` (301–311): cancel an in-flight `_stats_task` (`cancel()` + `await asyncio.gather(..., return_exceptions=True)` + clear) **before** the owned-pool branch; injected-pool close remains a pool no-op but still performs the cancellation. Update the class docstring ownership paragraph accordingly.

### §2.4 Wiring

- `backend/src/packages/harness/memory/retrieval.py` — add `async def warm_memory_store(store: MemoryStore) -> None` near `build_memory_store`, export it in `__all__`; `build_memory_store` passes `background_manager=background_task_manager` when constructing `SeekDBStore` (import from `packages.harness.core.background_tasks`; memory → core is an allowed dependency direction, `memory.md:33`).
- `backend/src/app/main.py:311` — `app.state.memory_store = build_memory_store(settings)` then `await warm_memory_store(app.state.memory_store)`; import the helper from `packages.harness.memory.retrieval`. Do not touch the shutdown order (drain already precedes pool stop).

### §2.5 Bench — `scripts/bench_scale.py`

- `prepare_memory` (698–721): replace `await _analyze_seekdb_index(pool)` with `await store.drain_statistics()`, then for every scale point at or above the threshold assert `SHOW TABLE STATUS LIKE 'ff_memory_index'` `Rows > 0` (a deterministic "the scheduler ran" signal independent of latency ratios; the 1k point is zero-statistics by design and its baseline must not drift) (the store's write-path trigger does the work); delete `_analyze_seekdb_index` (944–958) and its now-unused import if any.
- `_MEMORY_COUNTS` (138): add `"50k": 50000`; add a seekdb-only case block for `("50k",)` mirroring the 100k block (360–390): `memory_search.{keyword,dense,hybrid}.seekdb.50k`. Do **not** add a SQLite 50k case (out of scope).
- Module docstring: replace the "灌库后 ANALYZE" statement with "灌库后 drain 统计刷新任务（生产写路径自动触发）" and explain the 50k point is the T1 guard. Also state two accepted behaviours: `_delete_seekdb_memory` issues raw `DELETE` (not through `store.delete`) so it neither counts nor triggers, and the next scale point starts from a zero counter; and automatic `ANALYZE` runs concurrently with seeding (single-flight, ~10 calls at 100k) in the untimed phase.
- Rebuild `scripts/.scale_baseline.json` with `--update` after review; `--self-check` must be green.

### §2.6 Docs

- `docs/backend/memory.md` (检索层 — at the end of the SQL-shape section, before the "索引联动的边界" heading at ~513): "统计信息维护" — trigger policy, startup, config key, cost table (main-agent numbers), observation (`SHOW TABLE STATUS.Rows`, `EXPLAIN`), T2 boundary; update the builder list row 22 and the storage-selection row 384 ("app/main.py 无需感知存储" → note the storage-agnostic `warm_memory_store` startup step); update test list 349/352 (new integration case count 16).
- `docs/backend/performance.md` (177–180 and the 50k baseline rows): rewrite the `ANALYZE` paragraph; add the three 50k rows.
- `docs/backend/config.md`: regenerate only via `--sync-docs` (never hand-edit the generated block).
- `docs/test-strategy/README.md:23`: add the new integration module and the 16-case count.
- `docs/LEDGER.md`: §5 new slice record (commit sha8, gates, mutation matrix, bench result), §6 T1 → ✅ with a link to the slice record; update the tests-seekdb count and any test totals quoted there. **Also record the T5 retest**: the §6 T5 row says "retest after T1"; the bisection predicts 10k dense is unchanged by T1 (`est = 10 000` sits below the adaptive-scan threshold, so it was already a brute-force scan — hot ~22 ms, first query ~50 ms), i.e. the cause is the adaptive threshold, not HNSW parameters. Write that conclusion into the T5 row so it does not dangle.
- `docs/plans/t1-analyze.md`: this document, sanitized of the banned English list-entry word / `条目` / `未决` / `尚未` (English body is naturally clean — do not add Chinese "待" words).

---

## §3 Tests (TDD — write the failing test first inside each commit)

### §3.1 Unit builder/config tests

`test_config_settings.py:85 test_seekdb_settings_defaults_and_pool_bounds` enumerates `SEEKDB_*` keys for its delenv list — add the new key there. `src/conftest.py:127–138` needs no change (the default of 10 000 applies).
 (new assertions in existing files — `assertion-freeze` allows increases in baseline files; new unit *files* are red)

- `backend/src/tests/unit/test_memory_retrieval_sql.py`: exact-string tests for the three builders; `build_set_query_timeout_sql(0)` raises `VALIDATION_ERROR`; `SeekDBStoreConfig` rejects `analyze_row_threshold=1/999`, accepts `0` and `1000`, default is `10000`.
- `backend/src/tests/unit/test_pools_seekdb.py`: `resolve_seekdb_config` carries the new field; `build_memory_store` maps it (assert on the constructed store config attribute).

### §3.2 Unit behavior tests (extend `backend/src/tests/unit/test_memory_seekdb_store.py`)

**Fake-pool prerequisites (must land in the same commit):** the current `FakeSeekDbPool`/`FakeCursor` captures `(sql, params)` at 47–145 but needs three extensions before the cases below can be written: (a) per-SQL-prefix error injection — `error_on_execute` today fires on *every* statement, so cases 2 and 5 cannot make only `ANALYZE` fail (the preceding `SELECT @@ob_query_timeout` would blow up first); (b) per-SQL-prefix blocking on an `asyncio.Event` (case 7); (c) the fake answers every `SELECT` with the 8-column `_RESULT_COLUMNS` description, so `_run_statistics_refresh` must read the timeout value positionally (`rows[0][0]`) or the fake must key columns by SQL prefix.

1. `test_refresh_statistics_captures_and_restores_query_timeout` — canned `SELECT @@ob_query_timeout` row `(10_000_000,)`; assert the executed sequence is read → `SET … 60000000` → `ANALYZE TABLE ff_memory_index` → restore `SET … 10000000`.
2. `test_refresh_statistics_restores_timeout_when_analyze_fails` — `error_on_execute` armed for the `ANALYZE` statement; assert `BusinessException(INTERNAL_ERROR, operation="analyze")` and the restore statement still executed.
3. `test_upsert_below_threshold_does_not_refresh_statistics` — threshold 4, one 2-row upsert, `drain_statistics`, no `ANALYZE` captured.
4. `test_upsert_crossing_threshold_refreshes_once` — threshold 2; two 1-row upserts; `drain_statistics`; exactly one `ANALYZE`; a third and fourth upsert produce a second one.
5. `test_statistics_failure_does_not_break_upsert` — threshold 1 with `ANALYZE` failing; `upsert` returns normally; `drain_statistics` does not raise; a subsequent crossing retries.
6. `test_delete_counts_toward_threshold` — threshold 2; two `delete` calls; `drain_statistics`; one `ANALYZE`.
7. `test_close_cancels_inflight_statistics_refresh` — block the fake `ANALYZE` on an `asyncio.Event`; trigger; `close()` on the injected-pool form; assert the task is cancelled and the event waiter is released. The owned-pool form is a separate existing case and must not be mixed in. Rename `test_close_injected_pool_is_noop` and the protocol docstring at `store.py:88` ("injected-pool implementations are a no-op") to say the task is cancelled but the pool is not closed; assertions unchanged.
8. `test_threshold_zero_disables_write_path_refresh` — threshold 0, many rows, no `ANALYZE`.
9. `test_warm_up_ensures_schema_then_refreshes` — assert DDL precedes `ANALYZE`; and `test_warm_up_swallows_analyze_failure` (DDL ok, analyze fails → no raise).
10. `test_warm_memory_store_noop_on_sqlite_and_dispatches_on_seekdb` — `SQLiteFallbackStore` no-op; a SeekDB store with the fake pool receives DDL + `ANALYZE`.

### §3.3 Real-engine integration test (new file `backend/src/tests/integration_seekdb/test_analyze_scheduler.py`; markers `[pytest.mark.seekdb]`; suite fails without `SEEKDB_TEST_URL` by design)

`test_write_path_refresh_makes_statistics_observable(seekdb_scratch)`:

1. Build `SeekDBStore(SeekDBStoreConfig(host/port/user from target, password_env="SEEKDB_TEST_PASSWORD", database=target.database, vector_dim=4, analyze_row_threshold=2000))`; `await store.warm_up()`.
2. Open `support.connect_scratch(target)` and read `SHOW TABLE STATUS LIKE 'ff_memory_index'` → assert `Rows == 0`.
3. Seed 1 500 rows via `upsert` (500/batch) → assert `Rows == 0`. **This step is the discriminator**: an empty table is also `0`, so a non-empty table still reading `0` proves "no statistics", not "no rows" (premise: no auto-statistics below the trigger).
4. Seed 1 500 more (total 3 000, crosses 2 000) → `await store.drain_statistics()`.
5. Assert `Rows >= 2000` (the exact count is `3000` on this image; use `>=` to tolerate estimate drift on future pinned images).
6. Run a dense `search` and assert non-empty results (the table is usable after the refresh); clean up with `store.delete` per row or a raw `DELETE` + `refresh_statistics`, then `await store.close()` in `finally`.

Do **not** assert `SHOW INDEX ... CARDINALITY` (always `None` on this image) and do **not** assert `EXPLAIN` `EST.ROWS` (3× extrapolation).

### §3.4 Mutation matrix (each mutation must be observed red, then reverted)

| Mutation | Expected red test |
|---|---|
| remove `_schedule_statistics_refresh` call from `upsert` | unit #4, integration (step 5) |
| remove the single-flight guard | unit #4 (or a dedicated counter test) |
| swallow the counter reset on failure | unit #5 retry assertion |
| drop the `finally` restore | unit #1/#2 |
| return the raw driver error instead of `BusinessException` | unit #2 |
| `close()` without cancel | unit #7 |
| threshold `0` still triggers | unit #8 |
| remove `warm_memory_store` from `app/main.py` | new startup wiring test (see below) or `test_warm_memory_store_*` |
| remove the 50k scale point from bench | `bench-scale --self-check` (registry/baseline key mismatch) |

Add one unit test for the wiring (`app/main.startup_app_state` with a monkeypatched `warm_memory_store` or an isolated app fixture) so the mutation "remove the call" is red rather than only review-visible; if `startup_app_state` is too heavy, assert via the helper's call graph instead and record that in the task book.

---

## §4 Acceptance (machine-checkable)

All commands from the repo root unless stated; every "exit 0" must be accompanied by the quoted summary.

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | `cd backend && pixi run pytest src/tests/unit/test_memory_seekdb_store.py src/tests/unit/test_memory_retrieval_sql.py src/tests/unit/test_pools_seekdb.py -q --asyncio-mode=auto` | exit 0, all passed, zero sync tests |
| Real engine | `cd backend && pixi run tests-seekdb` | exit 0, `16 passed` |
| Full gates | `cd backend && pixi run verify-slice -- --with-seekdb --slice t1-analyze` | exit 0, every step `summary_matched=true` |
| Static | `cd backend && pixi run lint`; `cd backend && pixi run typecheck` | `All checks passed`; `Success: no issues found` |
| Coverage | `cd backend && pixi run coverage-gates` | 24 groups ≥ 80 % (memory group included) |
| Repo gates | `pixi run gates` | exit 0, ends with `[prose_pin_check] 报告完成` |
| Examples drift | `cd backend && pixi run gen-examples` | byte-identical tree (no diff) |
| Docs truth | `cd backend && pixi run docs-truth` | exit 0 |
| Red probe (one-off) | `cd backend && pixi run red-probe --symbol packages.harness.memory.store:build_analyze_sql --tests tests/unit/test_memory_retrieval_sql.py::<builder test>` and `--symbol packages.harness.memory.seekdb_store:SeekDBStore --tests tests/unit/test_memory_seekdb_store.py::test_upsert_crossing_threshold_refreshes_once` | both print `RED` (formal evidence only: `red_probe.py` resolves module-level symbols and replaces **every** method of `SeekDBStore`, so the class probe reddens the existing cases too; the method-level evidence is the §3.4 mutation matrix) |
| Bench self-check | `pixi run bench-scale -- --self-check` | exit 0, new 50k keys present |
| Bench gate (real engine) | `pixi run bench-scale -- --gate` | exit 0, 50k dense within baseline × 3.0 (the T1 guard) |
| Behavioural acceptance | integration test step 5 + bench 50k dense | statistics observable; no 24.8× dense regression |

Acceptance narrative (for the ledger): "With no manual `ANALYZE`, a 50k-row index built through the production write path serves dense queries in the post-`ANALYZE` band; removing the scheduler makes `bench-scale --gate` red at 50k."

---

## §5 Risks and mitigations

1. **`ANALYZE` exceeding `ob_query_timeout` at ≥ ~700k rows** — mitigated by the session-timeout raise with capture/restore; the ceiling is 60 s (~4.6M rows at 13 µs/row). Risk remains for very large tables (single-statement limit); document and revisit under T2/T5 or a future incremental-statistics decision.
2. **Background task racing the pool shutdown** — mitigated by injecting `background_task_manager` (app drain precedes pool stop) and by `close()` cancellation for self-owned pools; tests pin both.
3. **Roadmap mismatch between engine estimate and table status** — the integration test asserts `SHOW TABLE STATUS.Rows`, not the estimate; if a future pinned image reports approximate status rows, the `>= 2000` bound tolerates it.
4. **Benchmark baseline churn** — the 50k point and the stats-path change require `--update`; the reviewer must confirm the baseline was recorded with the scheduler active (otherwise the guard is meaningless). Record the exact command and that no manual `ANALYZE` was run.
5. **Startup latency** — 0.05–1.3 s (up to ~3 s under load; ~13 s at 1M rows) on every boot with SeekDB enabled. Documented and accepted; revisit only past ~500k rows (see §1.3).
6. **Over-triggering on overwrite-heavy workloads** — upserts that only overwrite still count as mutations; cost is bounded (one `ANALYZE` per 10k rows) and the stats still change (row counts/selectivity). Documented.
7. **Config surface drift** — forgetting `gen-examples` / `--sync-docs` turns `docs-truth`/`surface-check` red; this is a gate, not a silent failure.
8. **Doc-count/prose gates** — new docs prose must not contain banned wording (`MySQL` without `SeekDB`/`协议` in the same line, a bare storage-engine name — `check_doc_counts.py` scans `docs/plans/` too); new assertions must not pin Chinese log prose.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1–1.19, 2.1–2.3, 3.1–3.6, 4.1–4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1–15.4, 16–20 apply in full.
- **3.4 / 3.6**: implementation sub-agents touch only the whitelist below, run only their own targeted tests, run **no** git commands, and never run concurrently.
- **1.4 / 4.1**: every new test is `async def` (sync-test ratchet baseline is 0); no `run_blocking_ops` needed here.
- **1.5 / 15.x**: Google-style Chinese docstrings for new production symbols, no metadata, no mechanical replacement, read the whole docstring region before editing.
- **16**: evidence files stay in `docs/evidence/` (git-ignored); `git status` must not show them before `git add`.
- **Banned literals in committed docs**: `todo_freeze_check.py` scans every file under `docs/` for four unfinished-work markers (the uppercase Latin one and three Chinese ones — see `_MARKERS` in the script); the committed task book and the LEDGER edits must contain none of them, section titles included. Run `python scripts/todo_freeze_check.py --enforce` before `git add` and read its **last line**: it must say the ratchet passed (a red run ends with the baseline count instead).
- **Red probe**: no new source files; if one is unavoidable, register it in `backend/red_manifest.toml` (new files may not be added to `grandfathered`).
- **Whitelist (edit only these)**: `backend/src/packages/harness/memory/store.py`, `.../seekdb_store.py`, `.../retrieval_models.py`, `.../retrieval.py`, `backend/src/packages/harness/config/models.py`, `backend/src/packages/harness/pools/seekdb_compat.py`, `backend/src/app/main.py`, `scripts/bench_scale.py`, `scripts/.scale_baseline.json`, `backend/.env.example` (generated from `SeekDBSettings.model_fields`), `backend/config.example.yaml` (generated), `backend/src/tests/unit/test_memory_seekdb_store.py`, `.../test_memory_retrieval_sql.py`, `.../test_pools_seekdb.py`, `.../test_app_main.py`, `.../test_config_settings.py`, `backend/src/packages/harness/pools/seekdb_compat.py`, `backend/src/tests/integration_seekdb/test_analyze_scheduler.py` (new), `docs/backend/memory.md`, `docs/backend/performance.md`, `docs/backend/config.md` (generated block only), `docs/test-strategy/README.md`, `docs/LEDGER.md`, `docs/plans/t1-analyze.md` (new).
- **Out of scope**: `SQLiteFallbackStore` behavior, the `MemoryStore` protocol surface, the central `Scheduler`, chat/prompt/front-end code, T2 (`OPTIMIZE`/rebuild), T3 (SQLite FTS5), T4, T5.

---

