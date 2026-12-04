# T6+T7 Task Brief: Root-Fix coverage-gates × pytest-xdist (bypass pytest-cov)

**摘要 (≤15 lines)**
- T6 root fix: bypass pytest-cov's xdist integration entirely — `coverage-gates` runs `pytest -n auto` WITHOUT `--cov`; measurement starts in controller + every worker via `coverage.process_startup()` (env-gated by `COVERAGE_PROCESS_START`, invoked from `src/conftest.py`, replacing the un-committable `.pth`).
- Data: `COVERAGE_FILE=$PIXI_PROJECT_ROOT/.coverage-data/.coverage` (absolute, chdir-immune) + dedicated `backend/.coveragerc-xdist` with `parallel = true` (suffix `.host.pid.random`, no clobber) + `source_pkgs = app, packages` (cwd-independent).
- Then `coverage combine` → `coverage json` → `check_coverage_per_module.py --enforce --profile backend --min-files N` (new completeness guard per LEDGER §6:3565).
- T7 downgraded per research: docs + one-line guard — xdist + relative path arg → `pytest.UsageError` (exit 4) with actionable message.
- Verified live: **coverage is 7.17.2, not 7.11**. Single slice, TDD (tests first), 3 atomic commits, acceptance = 3823 cases ×3 stable, classified group table ≡ serial byte-for-byte, 24 groups, wall-clock ratio ≤ 0.5 (measured 0.43), mutation tests all red.


## Context
- **User request**: draft the T6+T7 implementation brief (no repo changes) per `/tmp/opencode/plans/t6-t7-research.md`, answering design Q1–Q8 with evidence, structured §0–§6, plus atomic commit strategy and TDD-oriented waves.
- **Research pinned** (not re-tested): worker test-loss root cause = shared scratch + cov → controller `atexit rmtree` deletes dir while worker writes coverage sqlite (hard crash, silent test loss). conftest chdir timing cannot fix coverage (exp. D3). Workers must never reuse controller scratch.
- **Uncertainties resolved by primary-source verification** (below): coverage version 7.17.2; `$VAR` substitution IS supported in coverage config (input premise wrong); `.pth` only works in site-packages (pixi env = generated artifact → rejected); `COVERAGE_FILE` env overrides rc `data_file`; parallel suffix + abs-path storage confirmed; json keys relative to reporting cwd.
- Threshold resolved by review: `--min-files 200` against the measured classified baseline of 227 files (main `fb14297`). The serial 479 / 59,866 figures counted `src/tests/**` too; `source_pkgs` scope legitimately shrinks the report; gate groups unaffected.

## §0 Background & Research Conclusions
- `coverage-gates` (backend/pixi.toml:128-134) is serial today: `pytest ... --cov=src --cov-report=json:$PIXI_PROJECT_ROOT/coverage.json && python ../scripts/check_coverage_per_module.py ... --enforce --profile backend`. No `.coveragerc` exists; all config came from pytest-cov CLI.
- pytest-cov 7.1 xdist integration fails here for 3 stacked reasons (LEDGER §6:3562): cwd-based same-machine detection, `engine.py` topdir `replace()`, `testnodedown`/`combine` topdir mismatch. Symptom: 35–37 files / ~2.4k lines vs serial 478 / 58k+, gates still green.
- `src/conftest.py:505-507`: per-process `mkdtemp` + `os.chdir` + `atexit rmtree` — required for hermetic config isolation (hard constraint 1.6); not negotiable away.
- Gate consumer contract: `check_coverage_per_module.py` needs `files` keys = POSIX relative paths starting `src/` (`_HARNESS_PREFIX`/`_APP_PREFIX`, lines 50-51); skips `tests`/`conftest.py`/`__pycache__` (lines 66-80); sums statements per group (lines 212-235). `verify_slice.py:158-165` pins `summary_regex = [check_coverage_per_module] 全部 (\d+) 组 ≥` and `count_regex = (\d+) passed`.

## §1 Design Decisions (Q1–Q8, evidence file:line)

**Q1 injection mechanism — DECISION: `COVERAGE_PROCESS_START` (task-inline env) + the `a1_coverage.pth` that ships inside the coverage 7.17.2 wheel. `src/conftest.py` gets NO coverage change.**
- The wheel registers `a1_coverage.pth` (line 4 of `coverage-7.17.2.dist-info/RECORD`; `coverage/pth_file.py` is its payload). `site` executes it in every interpreter of the pixi env; it imports coverage and calls `process_startup()` only when `COVERAGE_PROCESS_START` is set. Nine out of nine probed processes reported `auto_started=True`. The version is pinned by `pixi.lock`, so CI gets the same wheel and the same RECORD.
- The earlier conftest-level `process_startup()` call is dead code: by the time conftest is imported the pth has already started coverage and the call returns None. A mutation removing it stays green forever, so it is dropped.
- sitecustomize/PYTHONPATH REJECTED (would auto-measure every interpreter spawned under the task env; global namespace file). exact silent-green failure class T6 must eliminate (hard constraint 20, LEDGER §6:3565).
- sitecustomize/PYTHONPATH REJECTED as primary (would auto-measure every interpreter spawned under the task env; global namespace file). Documented as fallback only.
- The pth reaches controller AND every xdist worker (execnet popen children run `site`; nine of nine probed processes auto-started). pytest-cov never activates: no `--cov` → all 3 broken mechanisms bypassed. **Invariant: `COVERAGE_PROCESS_START` is set ONLY in the coverage-gates task and never combined with `--cov`.**

**Q2 data file location — DECISION: `COVERAGE_FILE=$PIXI_PROJECT_ROOT/.coverage-data/.coverage` + rc `parallel = true`.**
- `coverage/config.py:711-714`: `COVERAGE_FILE` env overrides rc `data_file`. `control.py:609-622`: parallel → suffix `.host.pid.random` per process. `control.py:666-674`: `ensure_dir_for_file` auto-creates the dir; path fixed at construction → chdir-immune (comment control.py:669-671). Storage uses `abs_file` mapper (`relative_files` unset; control.py:304, 389-391) → worker cwd (scratch) irrelevant; writes can never land in the deleted scratch → 5th-attempt crash mode eliminated structurally.
- Corrected premise: config DOES support `$VAR`/`${VAR?}` strict substitution (config.py:92-111, misc.py:214-262) — not needed; rc stays env-free and portable.
- Dedicated rc file `backend/.coveragerc-xdist` (NOT `.coveragerc`: auto-discovery chain config.py:666-672 would leak `parallel = true` into pytest-cov tasks `tests-unit`/`tests-integration`).

**Q3 task restructure — DECISION: 4 segments.**
```
rm -rf $PIXI_PROJECT_ROOT/.coverage-data \
&& COVERAGE_PROCESS_START=$PIXI_PROJECT_ROOT/.coveragerc-xdist COVERAGE_FILE=$PIXI_PROJECT_ROOT/.coverage-data/.coverage \
   pytest $PIXI_PROJECT_ROOT/src/tests/ $PIXI_PROJECT_ROOT/src/packages/harness/ --asyncio-mode=auto -n auto --maxprocesses=8 -q \
&& COVERAGE_FILE=$PIXI_PROJECT_ROOT/.coverage-data/.coverage coverage combine \
&& COVERAGE_FILE=$PIXI_PROJECT_ROOT/.coverage-data/.coverage coverage json -o $PIXI_PROJECT_ROOT/coverage.json \
&& python ../scripts/check_coverage_per_module.py $PIXI_PROJECT_ROOT/coverage.json --enforce --profile backend --min-files 200
```
- Controller is also measured (env set for it too) → harmless; line-set merge is idempotent union. `COVERAGE_PROCESS_START` is an inline assignment scoped to the pytest segment only (pixi 0.82.0 shell semantics verified), so the `coverage combine`/`json` processes do not inherit it and never auto-start. Do not add `--keep` to `coverage combine`: `coverage json` performs an implicit combine and deletes suffixed files anyway (measured: 3 suffix files after `combine --keep`, only `.coverage` after `json`).
- Contract intact: json keys relative to reporting cwd (`files.py:29-40` RELATIVE_DIR; `jsonreport.py:92` `relative_filename()`) → run `coverage json` from `backend/` → keys `src/...`; `summary_regex`/`count_regex` unchanged.

**Q4 source filter — DECISION: rc `[run] source_pkgs = app, packages`.**
- Relative dir `source = src` resolves per-process cwd → workers resolve against controller scratch → re-creates LEDGER root-cause (2). Package names resolve via import path (PYTHONPATH=src, pixi.toml:65 activation env, inherited by workers) → cwd-independent. Scope delta vs `--cov=src`: `src/tests/**` + `src/conftest.py` drop from the report — all gate-skipped anyway (check_coverage_per_module.py:66-80); acceptance compares parallel ≡ serial **under the same rc** (re-baseline during execution). Alternative documented: `source = ${PIXI_PROJECT_ROOT?}/src` (strict form works, but couples rc to pixi env presence — not chosen).

**Q5 other gates — VERIFIED no dependency.**
- `red_probe.py:79,506`: manages only its own tmp `COVERAGE_FILE` for probe subprocesses; never sets `COVERAGE_PROCESS_START` → bootstrap no-ops inside probes. Manifest is file-level (red_manifest.toml grandfathered list); `conftest.py` not probed → conftest edits require no manifest change; keep guard helper top-level (red_probe parses top-level symbols only, red_probe.py:250).
- `count_sync_tests.py` / `todo_freeze_check.py`: zero cov surface (grep). New tests async-only keeps sync ratchet at 0. **`assertion_freeze.py:223-230, 273-284`: a new file under `src/tests/unit/` outside the baseline makes `--enforce` exit 1** ("基线外新测试文件") → every commit that adds a test file must also run `python scripts/assertion_freeze.py --update` and carry `scripts/.assertion_baseline.json`, or that commit alone cannot pass `gates`. `conftest_env_check.py:92-120` only collects `os.environ["K"]=` assignments — reads never trip it. `check_chinese_comments.py:92,95-97` exempts `conftest.py` as a whole but scans `scripts/` → the new `--min-files` function needs a Chinese docstring (gate-enforced).
- `conftest_env_check.py:93`: checks `os.environ["KEY"] = ...` assignments only — we add reads, no assignments.
- `verify_slice.py`: regexes above; wall-clock win lands in its first step.

**Q6 T7 guard — DECISION: one guard + tests + doc note (research §「T7 范围重审」).**
- `src/conftest.py`: top-level `_reject_xdist_relative_args(config)` + `pytest_configure(config)` delegating to it. Trigger: `config.option.numprocesses` truthy (at `pytest_configure` the controller already holds an int — xdist/plugin.py:305-326 converts auto/logical; workers always see None, remote.py:398 — so the guard fires on the controller only) AND (`config.option.file_or_dir` is empty OR any positional argument's path part before `::` is not absolute) AND NOT `config.option.pyargs` (module-name args such as `--pyargs app`) → `raise pytest.UsageError` pointing to absolute paths / `pixi run tests-all`. `config.args` is the wrong source: bare `pytest -n 2` also collects zero (controller `config.args=[<backend>]`, workers `[<scratch>]`, rc 5) without any relative `config.args` entry. Exit code 4 (`_pytest/config/__init__.py:125`).
- Tests (repo has no pytester precedent; follows `test_conftest_env_hardening.py` real-source pattern): (a) unit — importlib-load real conftest, call helper with fake config (None → no-op; "auto" + relative → UsageError); (b) e2e async subprocess — run with `cwd=<backend root>` (derived from `__file__`, the directory holding `pyproject.toml`), args `<relative path> -n 2 --collect-only -q -p no:cacheprovider`; assert `returncode == 4` AND stderr contains the guard message. Negative control: absolute path → rc 0 and `12 tests collected`. Running from the inherited scratch cwd is wrong: there the conftest is never loaded (`rootdir=<scratch> inifile=None`) and pytest itself exits 4 with "file or directory not found" — asserting only the exit code would pass vacuously, asserting the message would never pass. `--collect-only` does not spawn workers, so the e2e is cheap. All `async def`.
- Docs: extend backend/pixi.toml `tests-all` comment block (lines 86-88) with guard note.

**Q7 slicing — DECISION: single slice T6+T7** (LEDGER §6:3516 pairs them; same conftest file; one acceptance run covers both).

**Q8 acceptance matrix — see §4** (incl. three mutation tests; version pin coverage 7.17.2).

## §2 Implementation Checklist (file:line level)
1. `backend/src/tests/unit/test_conftest_xdist_guard.py` (NEW) — write FIRST (RED): helper unit tests + async e2e subprocess exit-4 test.
2. `backend/src/conftest.py` — NO coverage change (the wheel's pth does it). Only: `_reject_xdist_relative_args` + `pytest_configure` (Chinese Google-style docstrings, 15.2-15.4 compliant; mypy strict covers conftest — no `type: ignore`).
3. `backend/.coveragerc-xdist` (NEW): `[run] parallel = true` + `source_pkgs = app, packages`; header comment explains why dedicated file (no `.coveragerc` leak) and why package-name source (worker cwd independence).
4. `scripts/check_coverage_per_module.py` — add `--min-files` (int, default None = off; enforce: classified-file total < min → exit 1 before the `全部 N 组` line; message mentions coverage data completeness). Backward compatible for other profiles.
5. `backend/pixi.toml:128-134` — replace `coverage-gates` cmd with 4-segment form (§1-Q3) incl. `--min-files 200`; update comments (mechanism = wheel pth + env, why env-only and task-inline, invariant); **delete the duplicated `coverage-gates` comment block at lines 95-100 / 101-105 (two wordings coexist — pre-existing defect in the file being edited)**; extend `tests-all` comment (lines 86-88) with T7 guard note.
6. Root `.gitignore` — add `**/.coverage-data/` (existing lines 36-40 don't match the directory).
7. `docs/LEDGER.md` — after acceptance: §5 slice record; §6 T6/T7 status flip to closed (link slice name + sha8; no evidence files in repo per §2-16); **rewrite the T7 row's root-fix column** ("chdir moved to `pytest_configure`" was disproved by research experiment D — the fix is the UsageError guard + docs) and the "已知限制" closure paragraph (mechanism = wheel pth + dedicated rc + 4-segment task + `--min-files`). No new occurrences of the four unfinished-work markers (ratchet total 7).

## §3 Tests (TDD order)
1. RED: `test_conftest_xdist_guard.py` (helper no-op non-xdist; UsageError xdist+relative; e2e subprocess exit 4).
2. GREEN: guard helper + `pytest_configure` in conftest.
3. RED→GREEN: `--min-files` behavior — new file `backend/src/tests/unit/test_check_coverage_min_files.py`, loading the script with `spec_from_file_location` the way `test_assertion_freeze_gate.py` does (no existing `check_coverage_per_module` test file); truncated json under tmp_path → exit 1, full json → exit 0; Chinese docstrings on the new tests.
4. Mechanism verification (main agent): serial run with new rc + env → baseline N files/lines; parallel ×3; mutations §4-(5).
5. All tests `async def` (sync ratchet 0); new test file is test-infra (red-probe scans only implementation files; `conftest.py` grandfathered/excluded).

## §4 Acceptance Matrix
| # | Check | Target |
|---|---|---|
| 0 | Versions | coverage **7.17.2**, pytest 9.2.0, xdist 3.8.0, pytest-cov 7.1.0, Python 3.12.16 |
| 1 | Case count | 3823 = serial, ×3 runs |
| 2 | coverage.json | Per-module gate classified set ≡ serial `--cov=src` group table, byte-for-byte (`diff` empty): **227 files / 22,310 statements / 21,299 covered lines** (measured on main `fb14297`). json total file count is 227 because the scope is `app` + `packages` only (tests excluded); the serial total of 479 files / 59,866 lines also counted `src/tests/`. No same-rc serial re-baseline is needed: the classified set is scope-independent. |
| 3 | Per-module gate | 24 groups ≥80% PASS; `[check_coverage_per_module] 全部 24 组 ≥ 80%` line intact |
| 4 | Stability | 3 consecutive runs: identical case count AND group table |
| 5a | Mutation: drop `COVERAGE_PROCESS_START` | no suffixed files → segment 2 `coverage combine` prints `No data to combine`, rc 1 RED |
| 5b | Mutation: drop `parallel = true` | single data file overwritten by the controller (34 files) → `No data to combine` rc 1 at segment 2 |
| 5c | Mutation: drop `COVERAGE_FILE` | data lands in the scratch that is then rmtree'd → combine rc 1 RED |
| 5d | **Mutation: rc mis-set to `source = src`** | workers resolve `src` against their scratch cwd → zero measured → json holds only the controller's 37 files → **the per-module gate still passes** → only `--min-files` catches it. This is the one scenario the guard is irreplaceable for (reproduced live). |
| 6 | Wall clock | serial vs parallel ratio on the same machine in the same session ≤ 0.5 (measured on `fb14297`: pytest segment 266.4 s serial → 113.5 s with 8 workers, ratio 0.43, load avg 8–15; combine + json 3.3 s). Absolute targets drift with load and are not a criterion. |
| 7 | verify-slice | coverage-gates summary_regex + count_regex match unchanged; full `pixi run verify-slice` green |
| 8 | pth presence | `grep a1_coverage.pth backend/.pixi/envs/default/lib/python3.12/site-packages/coverage-7.17.2.dist-info/RECORD` hits; the full pytest output contains **zero** lines matching `Error processing line 1 of .*a1_coverage.pth` (the only signature of a silently failed bootstrap with tests still passing) |
| 9 | Env hygiene | `COVERAGE_PROCESS_START` / `COVERAGE_FILE` appear only as task-inline assignments in `pixi.toml`, never exported in a shell or activation env — the pth acts on **every** interpreter process that sees the variable (`red_probe.py:502` builds `env=dict(os.environ)`) |

## §5 Risks
- The wheel's `.pth` is the single bootstrap point; if a future coverage wheel drops it or the env is re-solved to a non-wheel package, segment 2 (`combine`) goes red with `No data to combine` rather than silently passing. Acceptance row 8 pins its presence.
- `-n auto` on weak CI machines: capped by `--maxprocesses=8`; if CI runner cores < 2, behavior = serial (acceptable).
- Stale `.coverage-data` from manual env-var runs outside the task: mitigated by task-start `rm -rf`; document "always go through the task".
- Comment-gate scope: `check_chinese_comments.py:92,95-97` exempts `conftest.py` as a whole, but `scripts/check_coverage_per_module.py` is inside the scan → the new `--min-files` function carries a Chinese docstring (gate-enforced); the conftest guard follows the convention anyway.
- Commit-level green: commit 1 (T7 guard + its tests) and commit 2 (T6 mechanism) each add a test file, so each must carry its own `scripts/.assertion_baseline.json` refresh (`assertion_freeze.py:223-230` rejects new files outside the baseline) — otherwise "3 commits green individually" is self-contradictory.
- Guard edge: `--pyargs app` style module-name positionals would be misjudged → skip when `config.option.pyargs` is true; `-n 0` / `--pdb` leave `numprocesses` at 0/None → no trigger.
- Detection boundary (ledger note, out of scope): every worker imports all 227 classified files, so the file-count guard is insensitive to a single worker losing data — case count is the detector for that (`verify_slice` already parses it, sets no threshold). The original T6 crash shape (sqlite inside a scratch that gets rmtree'd) is structurally gone because the data dir moved out of the scratch.
- Ledger-only (out of scope): `_HASH_ROOTS` in `verify_slice.py` includes `backend/pixi.toml` / `pyproject.toml` but not `backend/.coveragerc-xdist`, so an rc edit does not change sha8 — a two-line fix in `verify_slice.py`, recorded for the tech-debt list.
- Ledger-only (out of scope): `src/app`, `src/packages`, `src/packages/harness`, `src/tests` have no `__init__.py` (PEP 420); `find_python_files(..., include_namespace_packages=False)` (`files.py:569-575`) does not descend into them, so both source shapes report only executed files and never-imported modules are invisible to the 80% gate. `include_namespace_packages = true` would tighten the gate at once (possibly new reds) — not part of T6.
- Two Coverage instances if someone combines env + `--cov`: forbidden by documented invariant (pixi comment).
- combine/json cost with 8 workers' sqlite: seconds-scale; covered by wall-clock acceptance.
- MyPY strict on `src/conftest.py`: type `pytest_configure(config: pytest.Config) -> None`; no `type: ignore`/`noqa` (`noqa_freeze` baseline 0).

## §6 Discipline (hard constraints, LEDGER §2 full text to be embedded verbatim in the persisted brief)
- Full LEDGER §2 constraints 1.1–16 + 20 (root fix) copied verbatim into the persisted file; info hygiene: no cross-project/repo references as authority; comments per 15.1–15.4 (Chinese Google-style, no metadata, no dangling references); banned tokens in committed files: the four unfinished-work markers `todo_freeze_check.py` scans for, plus the Latin list-entry noun; evidence files stay out of the repo; `todo_freeze_check --enforce` last line must be 「棘轮通过」; red_probe consumes top-level symbols only (guard helper is top-level).
- Range (implementation agent): `backend/src/conftest.py`, `backend/.coveragerc-xdist` (new), `backend/pixi.toml`, `scripts/check_coverage_per_module.py`, `backend/src/tests/unit/test_conftest_xdist_guard.py` (new), root `.gitignore`. NO git commands, NO stash, NO out-of-range files, NO sub-agents (3.3/3.4); implementation agents strictly serial (3.6); main agent runs all cross-cutting tests/acceptance (3.4).

## Task Dependency Graph
| Task | Depends On | Reason |
|------|-----------|--------|
| T0 Persist brief to /tmp | None | Plan-mode constraint; caller/step-0 writes file |
| T1 RED tests (guard + min-files) | T0 | TDD: failing tests first |
| T2 Implement guard + pytest_configure (T7) | T1 | GREEN step for guard tests |
| T3 Implement `--min-files` in gate script | T1 | GREEN step for gate tests |
| T4 Mechanism: rc file + pixi task + .gitignore | T2 | No conftest change for coverage |
| T5 Serial same-rc baseline → set `--min-files N` | T4 | Threshold from measurement |
| T6 Acceptance matrix (incl. mutations ×3 restore) | T5 | Needs final config + threshold |
| T7 Docs: pixi comments, LEDGER §5/§6 | T6 | Record only verified results |
| T8 Repo gates + commits + PR | T7 | Clean tree before commit; PR via --body-file |

## Parallel Execution Graph
```
Wave 1: T0 (main)
Wave 2: T1 → T2, T3 (single implementation agent, strictly serial — user constraint 3.6 overrides parallelization)
Wave 3: T4 → T5 → T6 (main agent: mechanism, baseline, acceptance)
Wave 4: T7 → T8 (main agent; skills: commit)
Critical path: T0 → T1 → T2 → T4 → T5 → T6 → T7 → T8
Note: implementation parallelism intentionally collapsed (LEDGER §2-3.6 "不得并行任何实现类子 Agent"); explore/librarian parallelism allowed and already done (superseded by primary-source reads).
```

## Tasks (delegation)

### Task T1–T4: Single Implementation Slice (serial lane)
**Delegation Recommendation:**
- Category: `deep-low` — precise, spec-complete backend/tooling change; all decisions pre-made, child settles from the brief.
- Skills: [`backend-dev-guidelines`, `python-pro`, `verification-before-completion`] — repo backend conventions + typed pytest code + evidence-before-done.
**Skills Evaluation:**
- INCLUDED `python-pro`: typed test code, async subprocess test.
- INCLUDED `verification-before-completion`: RED→GREEN evidence per step.
- INCLUDED `backend-dev-guidelines`: pixi task / gate-script conventions.
- OMITTED `test-driven-development`/`tdd-workflow`: ordering already encoded in §2/§3; no additional methodology text needed.
- OMITTED `ast-grep`, `debugging`, `code-reviewer`, etc.: no overlap (no AST rewrite, no debugging loop, no review gate inside implementation).
**Depends On**: T0. **Acceptance**: guard tests + min-files tests pass; `pixi run pytest src/tests/unit/test_conftest_xdist_guard.py -q` green; range list respected.

### Task T5–T6: Baseline + Acceptance (main agent only, per 3.4)
**Category**: n/a (main). **QA**: matrix §4 rows 0–7, each with command + output captured locally (not committed).

### Task T7–T8: Ledger + Commits + PR (main agent)
**Category**: `quick` for ledger edit; **Skills**: [`commit`] — atomic commits per strategy below; PR body via `--body-file` (standing rule).
**Acceptance**: 3 commits green individually; PR targets `main` (`fb14297`, after PR #55), NOT based on any feature branch.

## Commit Strategy (atomic)
1. `fix(conftest): xdist 相对路径显式报错（T7 收口）` — conftest guard + `test_conftest_xdist_guard.py` + pixi `tests-all` comment note.
2. `fix(coverage-gates): 绕开 pytest-cov xdist 集成，全量覆盖随 xdist 并行（T6 根修）` — `.coveragerc-xdist` + pixi `coverage-gates` 4-segment task + `--min-files` + `.gitignore`. (One atomic unit: mechanism incomplete without all pieces.)
3. `docs(ledger): T6+T7 闭合记录` — LEDGER §5 slice record + §6 status flip.
No `git add -A`; verify `git status` clean of `docs/evidence/` before each commit; evidence stays local.

## Success Criteria
- `pixi run coverage-gates` green, xdist-parallel, wall-clock ratio ≤ 0.5 vs serial, 24 groups, `--min-files` enforced.
- `pixi run verify-slice` green with unchanged regexes; wall-clock improvement recorded.
- Mutation tests 5a/5b/5c each red, then restored green.
- All repo gates green (`gates` chain incl. `todo_freeze_check --enforce` last line 「棘轮通过」, sync ratchet 0, comment gates, prose-pin).
- LEDGER §6 T6/T7 marked closed with slice name + sha8.

## Execution checklist (ADD THESE)

> CALLER: Add these items using TodoWrite and execute by wave (implementation lane strictly serial per constraint 3.6).

### Wave 1 (Immediately)
- **0. Persist brief** — What: write this document verbatim to `/tmp/opencode/plans/t6-coverage-xdist.md`; Depends: None; Blocks: 1; Category: `quick`; Skills: []; QA: file exists, §0–§6 complete.
- **1. RED: guard + min-files tests** — What: create `backend/src/tests/unit/test_conftest_xdist_guard.py` (async, per §2.1) + gate-script `--min-files` tests; run → confirm RED; Depends: 0; Blocks: 2,3; Category: `deep-low`; Skills: [`python-pro`, `verification-before-completion`]; QA: `pixi run pytest src/tests/unit/test_conftest_xdist_guard.py -q` fails for the right reason.

### Wave 2 (single serial implementation agent)
- **2. GREEN: T7 guard** — What: `_reject_xdist_relative_args` + `pytest_configure` in `src/conftest.py` (§2.2c); Depends: 1; Blocks: 4; Category: `deep-low`; Skills: [`backend-dev-guidelines`, `python-pro`]; QA: guard tests green; `pixi run pytest src/tests/unit -q` green.
- **3. GREEN: `--min-files`** — What: extend `scripts/check_coverage_per_module.py` (§2.4); Depends: 1; Blocks: 4; Category: `deep-low`; Skills: [`backend-dev-guidelines`]; QA: synthetic truncated json → exit 1; full json → exit 0.

### Wave 3 (main agent)
- **4. Mechanism** — What: `.coveragerc-xdist` + pixi task 4-segment rewrite + `.gitignore` (§2.3/2.2b/2.5/2.6); Depends: 2,3; Blocks: 5; Category: `deep-low`; Skills: [`backend-dev-guidelines`, `verification-before-completion`]; QA: `pixi run tests-all` unaffected (bootstrap no-op); `pixi run coverage-gates` green parallel.
- **5. Threshold** — What: `--min-files 200` (classified-file baseline 227, ~12% headroom; far above the 37-file broken shape); write the baseline date and source into the pixi task comment. No serial re-run needed — the classified count is already measured (227 on `fb14297`). Depends: 4; Blocks: 6; Category: `unspecified-low`; Skills: []; QA: `--min-files` value present in pixi cmd.
- **6. Acceptance matrix** — What: §4 rows 0–7 incl. 3× stability, wall clock, mutations 5a/5b/5c with restore; Depends: 5; Blocks: 7; Category: `unspecified-low`; Skills: [`verification-before-completion`]; QA: all matrix rows PASS with captured output.
### Wave 4 (main agent)
- **7. Docs + gates** — What: pixi comment polish (15.2–15.4), LEDGER §5/§6 update, zero banned tokens; Depends: 6; Blocks: 8; Category: `quick`; Skills: [`markdown-documentation`]; QA: `pixi run gates` green, `todo_freeze_check --enforce` last line 「棘轮通过」.
- **8. Commits + PR** — What: 3 atomic commits per strategy; PR to `main` with `--body-file`; Depends: 7; Blocks: None; Category: `quick`; Skills: [`commit`]; QA: commits individually gate-clean; PR URL returned.

## Execution Instructions
1. Wave 1: persist brief (T0) then launch ONE implementation agent for Wave 2 tasks 1–3 as a single serial brief (`task(category="deep-low", load_skills=["backend-dev-guidelines","python-pro","verification-before-completion"], run_in_background=false, prompt="T1–T3 per /tmp/opencode/plans/t6-coverage-xdist.md §2/§3/§6…")`).
2. Wave 3–4: main agent executes 4–8 in order (constraint 3.4: cross-cutting tests/acceptance by main agent only; 3.6: no parallel implementation agents).
3. Final QA: rerun `pixi run coverage-gates` + `pixi run verify-slice`; confirm §4 matrix and Success Criteria.
