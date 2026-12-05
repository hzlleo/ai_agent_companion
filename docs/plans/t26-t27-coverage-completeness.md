## Summary (14 lines)

1. Scope: ledger T26 (coverage never reports a module that no test imports) and T27 (the evidence hash misses inputs the gate chain reads). Three user decisions of 2026-12-05 (LEDGER §4 "技术债清零拍板"): T26 = both remedies — directory-form sources **and** a disk-to-report completeness check; T27 = everything is hashed — every file git tracks; the `frontend` install task runs `npm ci`. No production code changes: gate tooling, tests and docs only.
2. T26, measurement (甲): `backend/.coveragerc-xdist` switches from `source_pkgs = app, packages` to directory sources `source = ${COVERAGE_SOURCE_ROOT}/app, ${COVERAGE_SOURCE_ROOT}/packages` plus `[report] include_namespace_packages = true`; the `coverage-gates` task line sets `COVERAGE_SOURCE_ROOT=$PIXI_PROJECT_ROOT/src` on the pytest segment. A module that no test imports is then reported with 0 % and counted in its group (measured, §0.2 experiment C).
3. T26, guard (乙): `scripts/check_coverage_per_module.py` gains `--source-root DIR` (repeatable, enforce mode only): every Python source file under each directory must appear in `coverage.json`; otherwise the missing files are listed and the exit code is 1. The task line passes the two configured source directories.
4. T26, wiring guard: a unit test reads the collection config and the task line and requires the `--source-root` values to equal the configured `source` directories and `COVERAGE_SOURCE_ROOT=` to appear exactly once.
5. T27, roots: `_HASH_ROOTS` in `scripts/verify_slice.py` grows from 21 to 64 entries so that every tracked regular file is hashed — the eight files named by the first review, `backend/alembic.ini`, `frontend/.npmrc`, the three sandbox trees' manifests / lock files / Dockerfiles / remaining files, the compose files, the remaining frontend and backend files, everything under `docs/`, the CI workflow and the root metadata files. `docs/evidence/` (local products) is excluded through `_SKIP_PARTS`.
6. T27, closed-set gate: new `scripts/check_hash_roots.py`, task `hash-roots`, in the root `gates` chain before `prose-pin`. It requires the hashed set to equal the set of tracked regular files (`git ls-files --stage`, submodule pointers excluded); a missing file or an extra one is listed and the exit code is 1. This is what removes the root cause — a hand-maintained list that nothing ties to the file set.
7. T27, install task: `frontend` installs with `npm ci`. `npm install` rewrites the committed lock file (three lines); `npm ci` never writes it (measured), so an installed tree and a clean checkout hash the same. One guard case pins the command.
8. Consequence of hashing `docs/`: the commit that records a sha8 in the LEDGER always moves the hash. The slice record names the commit whose tree was verified, and `docs/ACCEPTANCE_SOP.md` says to recompute at that commit.
9. New unit test files → the assertion baseline is refreshed by the main agent, never by the implementer.
10. Commits as landed: task book first; then one commit carrying the implementer's changes, the task book corrections found at verification and the refreshed assertion baseline (the assertion gate is red for a commit that adds a test file without the baseline); review fixes follow (round 1 is recorded in §7); the slice's own LEDGER record is last — other ledger decisions may land in between. Branch `fix/t26-t27-gate-inputs` on `main` `63ddf34`; slice name `t26-t27`.
11. Canonical hash consequence: 796 → 880 files (= every tracked regular file: the 877 of the census plus the three files this slice adds), so every sha8 computed after this slice differs from the ones recorded before it; earlier values stay valid as identifiers of their own trees.
12. The evidence sha8 of this slice identifies the tree of the last commit before the slice's own LEDGER record (line 8) — not of any other ledger commit.
13. Oracle deep review, round 1, on the tree of `3963cc8`: PASS, 0 P0 / 0 P1 / 3 P2 / 7 P3. Every P2 and six of the seven P3 findings were fixed; P3-2 is an observation. §7 is the record. Design statements that a fix changed were updated in place and carry the finding's id in parentheses; the case counts and the matrix numbers state the final tree.
14. Oracle deep review, round 2, on the fix delta `3963cc8..05e73cd`: PASS, 0 P0 / 0 P1 / 0 P2 / 6 P3; all six were addressed before the evidence run (§7).

---

## §0 Background and measured data

### §0.1 Why these are root fixes

- **T26, measurement.** The broken invariant: *the coverage report accounts for every source file in scope.* Today coverage's discovery of unexecuted files never runs for `app` / `packages`: they are PEP 420 namespace packages named through `source_pkgs`, and discovery per `source_pkgs` entry requires a package with a file (§0.2, coverage `inorout.py:578-590`). A module that no test imports is absent from `coverage.json`, and the group percentage stays higher than the truth. The fix removes the cause — with directory sources the discovery runs for both directories, and such a module is measured as 0 %.
- **T26, guard.** A second, independent invariant: *a source file missing from the report fails the gate by name.* The per-group gate cannot guarantee it — a never-imported module inside an existing group only lowers that group's percentage (measured in experiment C: `harness/core` 684 / 699 = 97.9 %, PASS). It also does not hold when the discovery stops running again (option removed, placed under the wrong section, a coverage upgrade changing discovery): the blind spot then returns silently. The completeness check compares the disk with the report and lists what is missing; it does not depend on coverage's own discovery logic.
- **T27.** The broken invariant: *a change to any file the gate chain reads as input moves the evidence hash.* The root cause is structural: `_HASH_ROOTS` is maintained by hand and nothing ties it to the set of files. Two slices each added the entries a review had found, and each review found more. This slice closes the class twice over — the roots cover every tracked regular file, and a gate fails whenever the hashed set and the tracked set differ.

### §0.2 Measured facts (main agent; tree `63ddf34`; coverage 7.17.2, CPython 3.12, pixi 0.86.0, npm 10.9.9, Node v22.23.5)

Coverage source, read in the installed package (`backend/.pixi/envs/default/lib/python3.12/site-packages/coverage/`):

- `config.py:95-110`: `HandyConfigParser.get` substitutes `$WORD` and `${WORD}` from the environment when an option is read.
- `inorout.py:216-222`: every `source` entry that is an existing directory when the process starts becomes a source directory; any other entry is treated as a package name. A `source` entry whose path does not resolve therefore does not fall back to package semantics — it measures nothing.
- `config.py:443`: `include_namespace_packages` is a config-file option under `[report]` only. Placed under `[run]`, coverage prints `Unrecognized option '[run] include_namespace_packages='` and keeps the default (`False`).
- `control.py:950-976` (`_post_save_work`): the discovery of unexecuted files runs when a tracing process saves its data — the files are "touched" so that they report as 0 %. In the gate this happens in the pytest controller and in every worker; the report process needs no source configuration for it.
- `files.py:553-581` (`find_python_files`): without `include_namespace_packages`, sub-directories without `__init__.py` are not descended. The tree has exactly one `__init__.py` (`backend/src/packages/harness/search/__init__.py`).

Experiments — the task's own four segments run by hand, data directory and report under `/tmp/opencode/t26probe/`, with a config file outside the repo:

- **A. Baseline** — unmodified `pixi run coverage-gates`: 3839 passed, 24 groups, 227 files, 22,310 statements, 21,300 covered lines, `harness/channels` 4149 / 4026. The report is kept on this machine as `/tmp/opencode/t26probe/baseline.json` (local artifact; re-creatable by running the gate on `63ddf34`).
- **B. Directory sources, no probe module** — `source = ${COVERAGE_SOURCE_ROOT}/app, ${COVERAGE_SOURCE_ROOT}/packages` with `COVERAGE_SOURCE_ROOT=<backend>/src`: 227 files, 22,310 / 21,300, zero per-file differences against A in statement counts, covered-line counts and `executed_lines`. Report keys keep the form `src/app/...` and `src/packages/...`. This first run still had `include_namespace_packages` under `[run]`; coverage printed the unrecognized-option warning and used the default walk, which does not matter while every file is executed.
- **C. `[report] include_namespace_packages = true`, probe module on disk** — a never-imported module `backend/src/packages/harness/core/zz_t26_probe.py` (5 statements): the report has 228 files and 22,315 statements; the probe is `src/packages/harness/core/zz_t26_probe.py` with 5 statements and 0 covered; all other 227 files are identical to A; the gate still ends with `全部 24 组 ≥ 80%` (`harness/core` 684 / 699). The probe was removed afterwards and the tree is clean.
- **D. As C, `coverage json` run without the collection config** — still 228 files: the discovery happens when the tracing processes save, so only the pytest segment needs `COVERAGE_SOURCE_ROOT`.
- **E. One process that imports nothing from the measured tree, then combine and json** — with `[report] include_namespace_packages = true` the report lists all 228 files (0 covered); without the option it lists 1 file (`src/app/main.py`, a file directly inside a source directory); with the option under `[run]` it lists 1 file as well.
- **F. pixi task parsing** (scratch manifest, pixi 0.86.0) — three inline assignments in one `&&` segment (`A=1 B=2 C=3 printenv A B C`) take effect for that command only; none of the three is visible in the next segment.

Repository facts on `63ddf34`:

- `backend/pixi.toml:144`: the `coverage-gates` command. `COVERAGE_PROCESS_START=` and `COVERAGE_FILE=` are inline assignments; `--min-files 200` is the last option. The comment block above it is lines 123-143; line 20 is the usage comment; lines 24-26 name the tasks the root manifest and CI delegate to.
- `backend/.coveragerc-xdist` (17 lines): lines 1-8 explain the dedicated file, lines 10-14 the package form; `[run]` has `parallel = true` and `source_pkgs = app, packages`.
- `scripts/check_coverage_per_module.py`: module docstring 1-46 (`--min-files` described at 29-31, 38-39, 42-45); the `--min-files` argument at 280-285; its enforce check at 319-328 exits 1 before the table; the `全部 N 组` line (363-364) is the last line and the summary `verify_slice.py` matches (`summary_regex=r"\[check_coverage_per_module\] 全部 (\d+) 组 ≥"`, count regex `(\d+) passed`).
- `backend/src/tests/unit/test_check_coverage_min_files.py` (112 lines): loads the script with `importlib` (`_load_script` 26-43), builds synthetic reports (`_write_coverage_json` 46-63), four `async def` cases.
- `backend/src/tests/unit/test_verify_slice_hash_roots.py` (119 lines): docstring 1-18; `_HASHED_RELATIVE_PATHS` 64-67 computed once at import; two cases at 102-119.
- `scripts/verify_slice.py`: module docstring 1-38 (the hash is described at 23-28); `_HASH_ROOTS` 67-91 (21 entries); `_SKIP_PARTS` 94-96 (`__pycache__`, `.pixi`, `node_modules`, `.mypy_cache`, `.pytest_cache`, `coverage`); `_iter_hash_files` 237-258 accepts single files and directories; `compute_tree_digest` 261-274; the `gates` step description at line 188; `python3 scripts/verify_slice.py --hash-only` on `63ddf34` reports 796 files.
- Tracked-file census (`git ls-files --stage`, taken on this branch with the present task book included): 881 entries — 875 with mode `100644`, 2 with `100755` (`docker/wechat-gui/entrypoint.sh`, `docker/wechat-gui/poc/run_stack_poc.sh`), 4 with `160000` (the `models/*` submodule pointers). After the roots of §1.4 every `100644` / `100755` entry is inside a root; no tracked path has a directory segment named `coverage` or `evidence`; `docs/` holds 39 tracked Markdown files and nothing else; the only ignored path under `docs/` is `docs/evidence/` (27 local files on this machine at the time of writing).
- `scripts/surface_check.py:67-74`: the precedent for a script importing a sibling — the scripts directory goes onto `sys.path`, then a plain module-level import.
- Root `pixi.toml`: line 20 lists the gates; line 68 states that `prose-pin` stays last (its completion marker is the tail summary of the `gates` step) and line 69 is the note that puts `doc-counts` right after `docs-truth`; line 70 is the `gates` chain.
- On disk: 227 `.py` files under `backend/src/app` + `backend/src/packages`, no `tests` directory, no `conftest.py`, no `.pyw` — the same number as the report and as the classified count.
- Gates that apply: `count_sync_tests.py` baseline 0; `assertion_freeze.py --enforce` is red for a new unit test file until the baseline is refreshed; `prose_pin_check.py --gate` forbids new string-literal assertions on message prose; `check_chinese_comments.py` scans `scripts/`; `red-probe-gate` registers source files only.

### §0.3 The frontend lock file and the install command

- `frontend` installs with `npm install` (`frontend/pixi.toml:33`; CI step "Install npm dependencies (pixi run install)").
- `npm install` rewrites the committed lock file. Measured on a scratch copy of `package.json` + `package-lock.json` (`npm install --package-lock-only --ignore-scripts --no-audit --no-fund --offline`): the rewritten file equals the committed one plus three lines in the root entry — `"engines": {"node": ">=22 <23"}`, the value of `package.json:53-55`. A second run on the rewritten file changes nothing. The same three lines are the whole difference of the stash entry that an earlier install on this machine left behind.
- `npm ci` does not write the lock file. Measured in the real tree (`cd frontend && pixi run npm ci`): 7 s from the npm cache, 394 entries in `node_modules`, the `tsc` / `vite` / `vitest` binaries present, `git status` clean afterwards and a zero-line diff of the lock file.
- Decision (user, 2026-12-05): the install task runs `npm ci`. The committed lock file stays as it is and is the fixed point by construction — an installed tree and a clean checkout hash the same. Updating a dependency becomes a manual `npm install <package>` followed by committing the lock file; `frontend/README.md` says so.
- The other three lock files are not rewritten by `pixi install` / `pixi run` — the working tree stayed clean through every run in this session.

### §0.4 What stays outside the hash roots after this slice

- The four `models/*` submodule pointers: tracked entries with mode `160000`, not files of this tree; the gate excludes them by mode.
- Untracked local products: `docs/evidence/` (excluded by path segment), caches and environments (`__pycache__`, `.pixi`, `node_modules`, `.mypy_cache`, `.pytest_cache`, `*.egg-info`), which the existing skip rules already exclude.

Nothing else. Every other tracked file is under a root after §1.4, and the gate of §1.5 fails on the next one that is not.

---

## §1 Design decisions

### §1.1 T26 — directory sources with an injected absolute prefix

**Decision:** `backend/.coveragerc-xdist` becomes exactly this file (lines 1-8 unchanged; the rest replaces lines 10-17):

```ini
# coverage 并行采集专用配置——仅 coverage-gates 任务经 COVERAGE_PROCESS_START
# 显式引用本文件路径启动（coverage 7.17.2 wheel 自带 a1_coverage.pth，解释器
# 进程一见到该环境变量即在启动期自动开始采集）。
#
# 为何用独立文件而不用 .coveragerc：coverage 的配置自动发现链会拾取
# .coveragerc——下方 parallel = true 会泄漏进 tests-unit / tests-integration
# 等 pytest-cov 串行任务（数据文件形态被改写）。本文件只被显式路径引用，
# 零自动发现面。
#
# source 用目录形态且必须是绝对路径：目录按各进程启动期 CWD 解析，而
# pytest-xdist worker 的 CWD 是一次性 scratch 目录——相对路径或指向不存在
# 位置的路径会被 coverage 当成包名，worker 全部测成零覆盖。绝对路径经
# ${COVERAGE_SOURCE_ROOT} 由任务行注入（配置读取时做环境变量替换），控制
# 进程与每个 worker 的测量口径一致。
#
# 为何不用包名（source_pkgs）：app 与 packages 是 PEP 420 命名空间包
# （无 __init__.py，导入后 __file__ 为空），包名形态下 coverage 不发现
# 「从未被执行的文件」——从未被测试导入的模块不进报告，对逐组 80% 门禁
# 不可见。目录形态会发现这些文件并按 0% 计入所在分组；发现时的目录遍历
# 默认跳过无 __init__.py 的子目录，故在下方 report 段打开
# include_namespace_packages（该项只在 report 段被识别，写在 run 段会被
# 忽略并告警）。
[run]
parallel = true
source = ${COVERAGE_SOURCE_ROOT}/app, ${COVERAGE_SOURCE_ROOT}/packages

[report]
include_namespace_packages = true
```

**Decision:** the `coverage-gates` command in `backend/pixi.toml` (line 144) becomes the line below; only two places differ from today — `COVERAGE_SOURCE_ROOT=$PIXI_PROJECT_ROOT/src` on the pytest segment and the two `--source-root` options at the end:

```
rm -rf $PIXI_PROJECT_ROOT/.coverage-data && COVERAGE_PROCESS_START=$PIXI_PROJECT_ROOT/.coveragerc-xdist COVERAGE_SOURCE_ROOT=$PIXI_PROJECT_ROOT/src COVERAGE_FILE=$PIXI_PROJECT_ROOT/.coverage-data/.coverage pytest $PIXI_PROJECT_ROOT/src/tests/ $PIXI_PROJECT_ROOT/src/packages/harness/ --asyncio-mode=auto -n auto --maxprocesses=8 -q && COVERAGE_FILE=$PIXI_PROJECT_ROOT/.coverage-data/.coverage coverage combine && COVERAGE_FILE=$PIXI_PROJECT_ROOT/.coverage-data/.coverage coverage json -o $PIXI_PROJECT_ROOT/coverage.json && python ../scripts/check_coverage_per_module.py $PIXI_PROJECT_ROOT/coverage.json --enforce --profile backend --min-files 200 --source-root $PIXI_PROJECT_ROOT/src/app --source-root $PIXI_PROJECT_ROOT/src/packages
```

The task `description` becomes `"全量并行测试（xdist 采集绕开 pytest-cov）+ 按模块覆盖率门禁（enforce 阈值 80 + 文件数下限 200 + 磁盘-报告完整性）"`.

**Why directory sources and not package sources:** §0.1 and §0.2. **Why `${COVERAGE_SOURCE_ROOT}`:** a directory is resolved against each process's start-up CWD; workers start in a scratch directory, so the path must be absolute, and an absolute path cannot be written into a tracked file. **Why the pytest segment only:** experiment D — discovery runs when the tracing processes save; `coverage combine` and `coverage json` need neither the config nor the variable, and `COVERAGE_PROCESS_START` must not reach them (it would start collection inside those processes). **Why `[report]`:** §0.2, `config.py:443` and experiment E.

**Consequences:** report keys are unchanged (`src/app/...`, `src/packages/...`, relative to the backend directory where `coverage json` runs), so `_classify_backend`, `--min-files 200` and the baseline numbers are untouched (experiment B).

**Rejected**

- (a) add `__init__.py` to every directory so the packages stop being namespace packages: changes the package layout that the editable install and `pyproject.toml` are built around — a different decision.
- (b) `source = ${COVERAGE_SOURCE_ROOT}` (the whole `src` directory): would also report `src/tests` and `src/conftest.py`, widening the report beyond the gate's scope (`app` + `packages`) with files no gate reads.
- (c) keep `source_pkgs` and only add the completeness check: leaves the measurement wrong — a never-imported module would fail the gate by name but still not be measured.

### §1.2 T26 — `--source-root` in `scripts/check_coverage_per_module.py`

**Decision:** one new CLI option and two new functions.

1. `--source-root DIR` — `argparse` with `action="append"`, `type=Path`, `metavar="DIR"`, default `None`; help text states: repeatable, enforce mode only, every Python source file under the directory must appear in the report, a missing file exits 1.
2. `iter_source_files(root: Path) -> Iterator[Path]` — walks `root` recursively in sorted order and yields the files whose suffix is `.py` or `.pyw`; files under a directory named `__pycache__` are skipped; no directory needs an `__init__.py`. Two module-level frozen constants hold the suffix set and the skipped-directory set.
3. `find_unreported_source_files(source_roots: Sequence[Path], reported_keys: Iterable[str], report_root: Path) -> tuple[int, list[str]]` — returns `(checked, missing)`. `checked` is the number of Python source files found under all roots. A report key is mapped to an absolute path — used as is when absolute, otherwise `report_base / key` with `report_base = report_root.resolve()` — and resolved; a disk file is resolved the same way; the set of reported paths holds `Path` objects. `missing` holds the disk files whose resolved path is not among the reported ones, each shown as a POSIX path relative to `report_base` when possible and as an absolute POSIX path otherwise, sorted. (Review fixes P2-1 and P3-4: the annotation of the set and the resolving of `report_root` inside the function.)
4. In `main`, after the `--min-files` check and before the table, when `args.enforce` and `args.source_root` are both truthy:
   - `report_root = args.coverage_json.resolve().parent`;
   - a root that is not a directory prints `[check_coverage_per_module] --source-root 不是目录: <root>` to stderr and returns 2;
   - with missing files, stderr gets one line `[check_coverage_per_module] 有 <N> 个磁盘源文件未出现在覆盖率报告中——从未被导入的模块对逐组门禁不可见:` followed by one `  - <path>` line per missing file, and the return value is 1;
   - with none missing, stdout gets `[check_coverage_per_module] 磁盘源文件 <N> 个全部出现在覆盖率报告中` and the table follows as today.
5. Module docstring: one new paragraph after the `--min-files` paragraph (what the check guarantees, that report keys are relative to the report's directory or absolute, that both sides are compared as absolute paths); `Args` gains `--source-root`; `Raises` gains the two new exit-1 / exit-2 conditions.

**Why this shape:** the check must be at least as broad as coverage's own notion of a reportable file, or a file could escape it; "every `.py` / `.pyw` under the roots" is the broad rule, so the only way to fail it is a real file missing from the report (or junk that should not be in a source directory, which the message names). The success line is printed so the gate log shows that the check ran and how many files it compared; it matches neither regex `verify_slice.py` uses.

**Rejected**

- (a) hard-code `src/app` and `src/packages` inside the backend profile: the other three profiles have their own layouts, and a hard-coded list cannot follow a change of the collection config.
- (b) read the collection config inside the gate script to learn the directories: couples the script to coverage's config format; the task line passes the directories explicitly and a test ties them to the config (§1.3).
- (c) a warning in report mode: `--min-files` is enforce-only too; keep the two guards symmetric.

### §1.3 T26 — wiring guard

**Decision:** one case in the new test file (§2.4), `test_gate_task_checks_every_configured_source_directory`, with these helpers:

- `_coverage_gates_command() -> str` — loads `backend/pixi.toml` with `tomllib` and returns `manifest["tasks"]["coverage-gates"]["cmd"]`.
- `_task_source_root_values(command: str) -> list[str]` — `shlex.split(command)` and returns every token that follows a `--source-root` token.
- `_configured_source_directories(command: str) -> list[str]` — finds every `COVERAGE_SOURCE_ROOT=` assignment in the command with `findall` and the regex `\bCOVERAGE_SOURCE_ROOT=(\S+)`; requires exactly one (else `AssertionError` with the count and the command); requires the `$PIXI_PROJECT_ROOT/` prefix (else `AssertionError` with the value); reads `backend/.coveragerc-xdist` with `configparser.RawConfigParser()`; splits the `[run] source` value on commas and newlines, strips the entries; returns the entries with `${COVERAGE_SOURCE_ROOT}` replaced by the assigned value. A missing `source` option is an `AssertionError` that names the config file.

The case asserts `sorted(_configured_source_directories(command)) == sorted(_task_source_root_values(command))`.

**Why equality and not "subset":** the checked directories must be exactly the measured ones — a source directory without `--source-root` silently leaves its files unchecked, and a `--source-root` for a directory that is not measured would fail on every run.

### §1.4 T27 — hash roots cover every tracked regular file

**Decision:** in `scripts/verify_slice.py`, `_HASH_ROOTS` becomes the 64-entry tuple below (the existing entries keep their relative order; comments mark the groups):

```python
_HASH_ROOTS: tuple[str, ...] = (
    # 采集配置决定覆盖率门禁测量什么：改动它必须推动证据哈希变化，否则同一
    # sha8 证明不了两次验收用的是同一份采集口径。
    "backend/.coveragerc-xdist",
    "backend/alembic",
    "backend/alembic.ini",
    "backend/src",
    "backend/pixi.toml",
    "backend/pyproject.toml",
    "backend/pixi.lock",
    "backend/red_manifest.toml",
    "backend/config.example.yaml",
    "backend/extensions_config.example.json",
    # 导出面门复核键面时读取的示例模板：改动它等于改动该门的输入。
    "backend/.env.example",
    "scripts",
    # 三个沙盒树：源码、入口、各自的工程清单 / 锁文件 / 镜像构建定义 / 说明，
    # 以及 compose 编排文件。
    "docker/tool-sandbox-agent/src",
    "docker/tool-sandbox-agent/server.py",
    "docker/tool-sandbox-agent/pixi.toml",
    "docker/tool-sandbox-agent/pyproject.toml",
    "docker/tool-sandbox-agent/pixi.lock",
    "docker/tool-sandbox-agent/Dockerfile",
    "docker/tool-sandbox-agent/README.md",
    "docker/browser-sidecar/src",
    "docker/browser-sidecar/server.py",
    "docker/browser-sidecar/pixi.toml",
    "docker/browser-sidecar/pyproject.toml",
    "docker/browser-sidecar/pixi.lock",
    "docker/browser-sidecar/Dockerfile",
    "docker/browser-sidecar/README.md",
    "docker/wechat-gui/src",
    "docker/wechat-gui/entrypoint.sh",
    "docker/wechat-gui/pixi.toml",
    "docker/wechat-gui/pyproject.toml",
    "docker/wechat-gui/pixi.lock",
    "docker/wechat-gui/Dockerfile",
    "docker/wechat-gui/.dockerignore",
    "docker/wechat-gui/agent.token.default",
    "docker/wechat-gui/vnc.pass.default",
    "docker/wechat-gui/README.md",
    "docker/wechat-gui/poc/run_stack_poc.sh",
    "docker/wechat-gui/udev/90-wechat-gui-ignore.rules",
    "docker/docker-compose.yml",
    "docker/docker-compose.wechat-gui.yml",
    # 前端：源码、脚本、工程与工具链配置、类型检查与构建入口、依赖锁文件。
    "frontend/scripts",
    "frontend/src",
    "frontend/package.json",
    "frontend/pixi.toml",
    "frontend/pixi.lock",
    "frontend/package-lock.json",
    "frontend/eslint.config.js",
    "frontend/vite.config.ts",
    "frontend/vitest.config.ts",
    "frontend/tsconfig.json",
    "frontend/tsconfig.node.json",
    "frontend/index.html",
    "frontend/.npmrc",
    "frontend/.env.example",
    "frontend/.gitignore",
    "frontend/README.md",
    # 文档：文档门（文档数字真相 / 未完成标记棘轮 / env 分节表）读取它们。
    # 本地产物目录 docs/evidence 按 _SKIP_PARTS 的 evidence 段剔除。
    "docs",
    # 仓库根与 CI 定义。根列表是手工维护的，闭集门 scripts/check_hash_roots.py
    # 在根 gates 链里校验「git 已跟踪文件 = 哈希文件」——漏登记即红。
    ".github",
    "pixi.toml",
    "pixi.lock",
    ".gitignore",
    ".gitmodules",
    "LICENSE",
    "README.md",
)
```

**Decision:** `_SKIP_PARTS` gains `"evidence"`, and its comment becomes `#: 哈希时跳过的路径段（构建产物 / 依赖 / 缓存 / 本地证据产物目录）。`. `docs/evidence/` is where `verify-slice` and the PoC runner write local products (`.gitignore` ignores the whole directory); no tracked path has a segment with that name (§0.2).

**Decision:** in the module docstring of `scripts/verify_slice.py` (lines 23-28) the opening sentence (up to `一致）。`) is replaced by:

```
``sha8`` 由源码树内容哈希计算（文件级 sha256 → 排序聚合），不依赖 git；哈希
根覆盖 git 跟踪的全部常规文件（闭集由 ``scripts/check_hash_roots.py`` 在根
``gates`` 链里校验——该门需要 git，哈希本身不需要），构建产物目录
（``.egg-info`` / 缓存 / 依赖）与本地证据目录 ``docs/evidence/`` 不参与
哈希——editable 安装会在源码树里生成 ``*.egg-info`` 且其内容随安装环境漂移，
剔除后同一份源码在任何机器上复算得到同一标识。CI / 审查者可用 ``--hash-only``
复算同一标识。脚本只读源码，不改任何仓库状态（coverage.json / 前端 coverage
目录属工具产物，不在哈希根内）。
```

The whole paragraph takes this form. The first version of this slice kept the parenthetical that equated the skip rules with the ignore list of the red-probe copies and left the two closing sentences as they were; review finding P3-5 showed the claim no longer holds (the skip rules now also cover `docs/evidence/`, which `red_probe.py` never copies), so the parenthetical is gone and the closing sentences are only re-wrapped.

**Why the whole tracked tree and not "the files the chain reads":** "read by a gate" has no crisp boundary — the wording scan of `check_doc_counts.py` reads almost every text file in the repository. "Every tracked regular file" has one, it is what a reviewer means by "the same tree", and it makes the rule of the next section possible.

**Consequence:** `docs/` is hashed, so the LEDGER commit that records a sha8 moves the hash. The slice record names the commit whose tree was verified; `docs/ACCEPTANCE_SOP.md` step 1.2 says to recompute at that commit (§1.7).

**Rejected**

- (a) hash the whole working tree with an exclude list instead of an include list: any untracked scratch file (editor swap, build info, local note) would move the hash until a skip rule is added; the include list keeps the hash independent of what is lying around on a machine.
- (b) pin the new paths in `test_verify_slice_hash_roots.py` the way the last slice pinned four of them: a second hand-maintained list; the gate of §1.5 compares whole sets instead.
- (c) make `verify_slice.py` itself read `git ls-files`: the hash is deliberately git-free (`--hash-only` on a clean copy, the red-probe copies); the git dependency is confined to the gate.

### §1.5 T27 — closed-set gate `scripts/check_hash_roots.py`

**Decision:** a new gate script, run as backend task `hash-roots` inside the root `gates` chain, immediately before `prose-pin`.

Module docstring (Chinese): what the gate guarantees — the hashed file set of `verify_slice.compute_tree_digest()` equals the set of tracked regular files — why (a hand-maintained root list; a file missing from it can change without moving the hash; a local product inside it makes the hash drift between machines), and the exit codes.

Functions:

1. `parse_tracked_paths(ls_files_output: str) -> list[str]` — parses the output of `git ls-files -z --stage`: entries separated by NUL, each `<mode> <object> <stage>\t<path>`; entries with mode `160000` (submodule pointers) are dropped; a path that appears more than once (merge-conflict stages 1 / 2 / 3) is kept once; returns the paths sorted. (Review fix P3-1.)
2. `diff_hashed_against_tracked(hashed: Iterable[str], tracked: Iterable[str]) -> tuple[list[str], list[str]]` — `(missing, extra)`: tracked paths that are not hashed, and hashed paths that are not tracked; both sorted.
3. `run_check(tracked: list[str], hashed: list[str]) -> int` — on equality prints `[hash_roots] 已跟踪文件与哈希文件集合一致: <N>` to stdout and returns 0; otherwise prints to stderr one block per non-empty difference — `[hash_roots] 未入哈希根的已跟踪文件（N）——scripts/verify_slice.py 的 _HASH_ROOTS 漏登记:` and `[hash_roots] 被哈希但未被 git 跟踪的文件（N）——本地产物混入哈希会让标识随机器漂移:`, each followed by one `  - <path>` line — and returns 1.
4. `main(argv: list[str] | None = None) -> int` — runs `git ls-files -z --stage` with `cwd=REPO_ROOT` through `subprocess.run` (`capture_output=True`, no `text`, no exception on a non-zero code); an `OSError` while starting git prints `[hash_roots] 无法执行 git ls-files（本门需要在带 git 的 git 工作区内运行）: <error>` to stderr and returns 2; a non-zero code prints `[hash_roots] git ls-files 失败（本门需要在 git 工作区内运行）:` and the captured stderr to stderr and returns 2; stdout and stderr are decoded as UTF-8 with surrogate escapes — the form `Path.rglob` yields for a path that is not UTF-8, so both sides of the comparison are encoded the same way, and `compute_tree_digest` encodes its aggregate input with the same rule (review round 2, P3-1), so the gate's exit codes hold end to end for such a path; loads the sibling `verify_slice` the way `scripts/surface_check.py` loads `generate_examples_env` (scripts directory on `sys.path`, module-level import) and takes the keys of `compute_tree_digest()[1]`; returns `run_check(tracked, hashed)`. (Review fix P3-1: the first version used `text=True` and had no `OSError` branch.)
5. Exit codes in the docstring: 0 equal; 1 differences; 2 git could not be run or failed.

Wiring:

- `backend/pixi.toml`: new task after `surface-check` — `hash-roots = { cmd = "python ../scripts/check_hash_roots.py", description = "证据哈希根闭集门（git 已跟踪文件与哈希文件集合必须相等）" }` with a two-line Chinese comment above it; the task-name contract list in the header comment (lines 24-26) gains `hash-roots`.
- Root `pixi.toml`: the `gates` chain (line 70) gains `&& pixi run hash-roots` between `pixi run bench-scale --self-check` and `&& pixi run prose-pin`; its `description` gains ` / 哈希根闭集` before ` / prose-pin 棘轮`; the comment above the chain gains one line — `# 哈希根闭集门在链尾之前：证据哈希文件集合与 git 已跟踪文件必须相等。`; line 20 gains `/哈希根闭集` before `/prose-pin 棘轮`.
- `scripts/verify_slice.py`: the `gates` step description (line 188) gains ` / 哈希根闭集` before ` / prose pin`.

**Why a gate and not a unit test only:** the unit test of §2.7 covers the script; the gate puts the check where a reviewer looks — in the `gates` step of every `verify-slice` run and in CI.

### §1.6 T27 — the frontend install task runs `npm ci`

**Decision:** `frontend/pixi.toml` — line 8 ends with `# npm ci（按 package-lock.json 精确安装，不写锁文件）`; the comment above the task becomes `# 安装前端 npm 依赖（npm ci 按 package-lock.json 精确安装且不改写它：锁文件参与证据哈希，安装过的树必须与干净检出算出同一标识；增删依赖时手动 npm install 后提交锁文件）`; the task becomes `install = { cmd = "npm ci", description = "安装前端 npm 依赖（npm ci，按锁文件精确安装）" }`. `frontend/README.md` line 107 becomes ``| `pixi run install` | `npm ci`（按 `package-lock.json` 精确安装，不改写锁文件；增删依赖时手动 `npm install <包>` 后把锁文件一并提交） |``. `.github/workflows/ci.yml` calls `pixi run install` and is unchanged.

**Decision:** one guard case in `backend/src/tests/unit/test_verify_slice_hash_roots.py`, `test_frontend_install_does_not_rewrite_hashed_files`: loads `frontend/pixi.toml` with `tomllib` and asserts `manifest["tasks"]["install"]["cmd"] == "npm ci"`. The module docstring changes from two pinned things to three and names the third: the frontend lock file is hashed, so the install command must be the one that never writes it; the sentence that says how many cases share the computed key set follows the count. The two existing cases are untouched. (Review fix P2-3: the opening paragraph of the module docstring is rewritten as well — the root list is hand-maintained and its binding to the tracked file set is the closed-set gate's job — and the `#:` comment above `_HASHED_RELATIVE_PATHS` says three cases and quotes neither a file count nor a duration.)

**Why `npm ci` and not committing the rewritten lock file:** user decision after both were offered; `npm ci` also fails loudly when `package.json` and the lock file disagree, where `npm install` would silently rewrite the lock.

### §1.7 Docs

All edits are replacements of the cited text; the implementer reads the whole surrounding paragraph before editing (LEDGER 15.3-15.4).

1. `backend/pixi.toml` — the `coverage-gates` comment block at lines 123-143 is replaced by the text below; line 20 ends with `# 按模块覆盖率门禁（≥80% enforce + 完整性下限 + 磁盘-报告完整性）`; the task-name contract comment (lines 24-27) ends with `为跨树契约（根 pixi.toml 与 .github/workflows/ci.yml 按名委托其余各项；` / `tests-unit / tests-integration 由文档与任务依赖引用）——严禁更名。` (review fixes P3-5 and, in round 2, P3-2: `hash-roots` is delegated by name only through the root `gates` chain, and `tests-unit` / `tests-integration` are not delegated by name at all).

```
# 按模块覆盖率门禁（每模块 ≥80%，禁止聚合偷懒）：全量并行测试（xdist，
# 采集绕开 pytest-cov）→ coverage combine 合并 → coverage.json → 根
# scripts/check_coverage_per_module.py 逐组强制 ≥80% + 文件数完整性下限
# + 磁盘-报告完整性检查（backend 剖面：harness 子包包级分组；任一组缺口或
# 任一完整性检查不过即退出 1）。
# 机制：coverage 7.17.2 wheel 自带 a1_coverage.pth——解释器进程见到
# COVERAGE_PROCESS_START 即在启动期自动开始采集。本任务把采集配置及其
# 目录前缀两个变量以行内赋值只设给 pytest 一段：控制进程与每个 xdist
# worker 各自落盘一份带进程后缀的数据文件（.coveragerc-xdist 的
# parallel = true），再合并出报告——全程不传 --cov，pytest-cov 的三处
# xdist 失效机制（CWD 判同机 / topdir 改写 / 落盘与合并错位）全部不再
# 参与。为何 env 只在任务行内设：pth 对所有见到 COVERAGE_PROCESS_START
# 的解释器进程都生效（红探针子进程按 env=dict(os.environ) 继承进程
# 环境）——行内赋值作用域仅 pytest 一段，combine / json 与其余任务进程
# 不会误启动采集。
# - COVERAGE_PROCESS_START 指向采集配置。
# - COVERAGE_SOURCE_ROOT 是采集配置里 source 目录的绝对路径前缀（配置经
#   ${COVERAGE_SOURCE_ROOT} 替换得到 app 与 packages 两个目录）。目录按
#   各进程启动期 CWD 解析，worker 的 CWD 是一次性 scratch 目录，相对路径
#   会把 worker 测成零覆盖；目录形态还让从未被导入的模块按 0% 进报告
#   （包名形态对 PEP 420 命名空间包不发现这类文件，机制见配置文件注释）。
# 数据文件 COVERAGE_FILE 用 $PIXI_PROJECT_ROOT 绝对路径固定落盘到
# .coverage-data/（任务起点 rm -rf 清理陈留）：采集在进程启动期固化该
# 绝对路径，conftest 的 CWD 隔离切换与 worker scratch 生命周期均不影响
# 写入；combine 不加 --keep——coverage json 自带隐式合并并清空后缀文件。
# 文件数下限 --min-files 200：归类文件基线 227（范围为 app + packages，
# 不含 tests）；采集面残缺（worker 数据丢失、source 目录解析失败）时
# 逐组百分比仍可能全绿，该下限是不依赖分组构成的兜底。
# 磁盘-报告完整性 --source-root（app 与 packages 各一个，与采集配置的
# source 目录一一对应）：目录下的每个 Python 源文件都必须出现在
# coverage.json 里，缺出的文件被点名并退出 1。从未导入的模块落在已有
# 分组里时只拉低该组百分比、未必跌破 80%，逐组门禁不足以暴露它；该检查
# 不依赖 coverage 自身的文件发现逻辑，发现开关被关掉或 coverage 升级
# 改变发现行为时仍会报缺。
# 任务名契约——根 pixi coverage-gates / CI backend-test job 委托此处。
```

2. Root `pixi.toml` — lines 18 and 55: `另卡归类文件总数 ≥200` becomes `另卡归类文件总数 ≥200 与磁盘-报告完整性`; the `gates` edits of §1.5. Root `README.md` line 39: `/导出面/prose-pin）` becomes `/导出面/哈希根闭集/prose-pin）` (review fix P3-5).
3. `docs/test-strategy/README.md`:
   - rule 4 (line 8) ends with `；归类文件总数下限与磁盘-报告完整性另由同一脚本把关（见下文 coverage-gates 机制）。` instead of the full stop;
   - the `覆盖率门` row (line 22): `按模块 ≥80% enforce + 归类文件总数 ≥200（数据完整性下限）+ 磁盘-报告完整性（`--source-root`：`src/app` 与 `src/packages` 下每个 Python 源文件都必须出现在报告中）`;
   - a new gate-table row after `覆盖率门`: `| 哈希根闭集门 | `pixi run hash-roots` | git 已跟踪的常规文件与切片证据哈希的文件集合必须相等（漏登记 / 本地产物混入均即红；子模组指针不算文件）；该校验同时是全量 pytest 里的一个用例——哈希根下出现任何未被跳过规则剔除的未跟踪文件，`tests-all` / `coverage-gates` 即红 |` (the second clause was added as review fix P3-5 and qualified in round 2, P3-3);
   - mechanism step 2 (line 32) starts with `2. 任务把该变量与 `COVERAGE_SOURCE_ROOT`（采集配置里 source 目录的绝对路径前缀）以**行内赋值只设给 pytest 一段**：` — the rest of the step is unchanged;
   - mechanism step 4 (line 34): `（worker 数据丢失、误用目录形态 `source = src`）` becomes `（worker 数据丢失、source 目录解析失败）`;
   - a new step 5 after it: `5. 同一命令的 `--source-root`（`src/app` 与 `src/packages` 各一个，与采集配置的 `source` 目录一一对应）卡**磁盘-报告完整性**：目录下每个 Python 源文件都必须出现在 `coverage.json` 里，缺出的文件被点名并退出 1。`;
   - a new paragraph between the numbered list and `环境卫生约束`: `**采集范围为何用目录形态**：`backend/.coveragerc-xdist` 的 `source` 是 `app` 与 `packages` 两个目录（经 `${COVERAGE_SOURCE_ROOT}` 取到绝对路径），而不是包名。`app` / `packages` 是 PEP 420 命名空间包，包名形态下 coverage 不发现「从未被执行的文件」——从未被测试导入的模块不进报告，对逐组门禁不可见。目录形态把这些文件按 0% 计入所在分组（`[report] include_namespace_packages = true` 让发现时的目录遍历进入无 `__init__.py` 的子目录；该项只在 `report` 段被识别）。逐组门禁仍不足以暴露它们——从未导入的模块落在已有分组里时只拉低该组百分比、未必跌破 80%——所以另有第 5 条的磁盘-报告完整性检查；它不依赖 coverage 自身的发现逻辑。`;
   - the `环境卫生约束` paragraph gains a last sentence: ` `COVERAGE_SOURCE_ROOT` 是采集配置的输入，与前者一样只以任务行内赋值形态存在。`
4. `docs/README.md`:
   - the `scripts/check_coverage_per_module.py` row (line 37): `按模块覆盖率门禁（≥80% enforce）+ 归类文件总数下限（`--min-files`）+ 磁盘-报告完整性（`--source-root`，目录下的 Python 源文件必须全部出现在报告中）`;
   - the `scripts/verify_slice.py` row (line 25): `哈希剔除 `.egg-info` / 缓存 / 依赖目录，干净副本可复算同一 sha8` becomes `哈希根覆盖 git 跟踪的全部常规文件（闭集由 `check_hash_roots.py` 校验），剔除 `.egg-info` / 缓存 / 依赖目录与本地证据目录 `docs/evidence/`，干净副本与装好依赖的副本复算同一 sha8`;
   - a new row after it: `| `scripts/check_hash_roots.py` | 证据哈希根闭集门：git 跟踪的每个常规文件都必须在 `verify_slice.py` 的哈希文件集合内，被哈希的文件也必须被 git 跟踪——两个集合不等即红并列出差集（子模组指针不算文件） | `cd backend && pixi run hash-roots`（根 `gates` 链内） |`.
5. `docs/ACCEPTANCE_SOP.md`:
   - step 1.2 (lines 12-16) becomes:
     ```
     2. 复算源码树标识：先检出 LEDGER 切片记录里点名的提交——哈希根含
        `docs/`，记录证据的台账提交晚于被验证的树，在合并后的分支头上复算
        得到的是另一个标识——再执行 `cd backend && pixi run verify-slice --
        --hash-only`，与证据包 `sha8` / `source_tree.aggregate_sha256` 对照——
        不一致说明证据对应的是另一份源码。哈希口径覆盖 git 跟踪的全部常规
        文件（闭集由 `scripts/check_hash_roots.py` 在 `pixi run gates` 里
        校验），剔除 `.egg-info` / 缓存 / 依赖目录与本地证据目录
        `docs/evidence/`，所以把源码拷到干净副本（不含 `*.egg-info`）复算应得
        同一 sha8；自己装过 editable 包、跑过 `npm ci` 也不会改变标识。
     ```
   - line 68: `sha8 与当前源码树复算一致` becomes `sha8 与 LEDGER 点名的提交的源码树复算一致`.
   - Review fix P3-5: the first version of step 1.2 carried the parenthetical `（与红探针副本的忽略口径一致）` after `docs/evidence/`; it was dropped because the skip rules are wider than the ignore list of the red-probe copies.

---

## §2 Implementation checklist

### §2.1 `backend/.coveragerc-xdist`

- Replace the file content with the text of §1.1.

### §2.2 `backend/pixi.toml` and root `pixi.toml`

- `backend/pixi.toml`: the `coverage-gates` command and description of §1.1; the `hash-roots` task and the header list of §1.5; the comment block and line 20 of §1.7 (1). No other task changes.
- Root `pixi.toml`: §1.5 (wiring) and §1.7 (2).

### §2.3 `scripts/check_coverage_per_module.py`

- The option, the two functions, the block in `main` and the docstring edits of §1.2. Google-style Chinese docstrings on both new functions; no comment carries a date, a slice identifier or a ledger reference; no `noqa`, no `type: ignore`; no bare `dict` is introduced (the two functions return an iterator and a tuple).

### §2.4 `backend/src/tests/unit/test_check_coverage_source_completeness.py` (new)

- Module docstring: the two things the file covers — the `--source-root` behavior of the gate script, and the wiring between the collection config and the task line — and why the script is loaded with `importlib` (same reason as `tests/unit/test_check_coverage_min_files.py`; the loader helper is repeated in the file rather than imported from another test module).
- `REPO_ROOT`, `_SCRIPT_PATH`, `_BACKEND_ROOT`, `_COLLECTION_CONFIG_PATH` (= `REPO_ROOT / "backend" / ".coveragerc-xdist"`), `_load_script()`, `MODULE`; `_SOURCE_ROOT_ASSIGNMENT = re.compile(r"\bCOVERAGE_SOURCE_ROOT=(\S+)")`, `_PROJECT_ROOT_PLACEHOLDER = "$PIXI_PROJECT_ROOT"`.
- Fixture helpers: `_write_source_tree(base: Path) -> list[str]` creates `src/app/main.py`, `src/packages/harness/core/a.py`, `src/packages/harness/llm/b.py` (no `__init__.py` anywhere) and returns their paths relative to `base` in POSIX form; `_write_coverage_json(path: Path, file_keys: list[str]) -> Path` writes a report with 10 statements and 10 covered lines per key.
- Helpers of §1.3.
- Eleven cases, all `async def`, in this order:

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_enforce_fails_when_source_file_is_missing_from_report` | tree under `tmp_path`; report lists only `src/app/main.py`; `--enforce --profile backend --source-root <tmp>/src/app --source-root <tmp>/src/packages` | exit 1; stderr names `src/packages/harness/core/a.py` and `src/packages/harness/llm/b.py` |
| `test_enforce_passes_when_every_source_file_is_reported` | report lists all three keys; same arguments | exit 0 |
| `test_source_root_is_disabled_by_default` | report lists one key; `--enforce --profile backend` without `--source-root` | exit 0 |
| `test_report_mode_ignores_source_root` | as the first case without `--enforce` | exit 0 |
| `test_non_python_files_and_bytecode_caches_are_ignored` | tree plus `src/app/README.md`, `src/app/notes.pyc`, `src/app/__pycache__/main.cpython-312.pyc` and `src/app/__pycache__/stray.py` — a `.py` inside the cache directory, without which the directory rule has no failing test (review fix P2-2); report lists the three keys | exit 0 |
| `test_pyw_files_count_as_source_files` | tree plus `src/app/gui.pyw`; report lists the three keys; `--enforce --profile backend --source-root <tmp>/src/app --source-root <tmp>/src/packages` (review fix P3-3) | exit 1; stderr names `src/app/gui.pyw` |
| `test_missing_source_root_directory_is_an_input_error` | `--enforce --profile backend --source-root <tmp_path>/absent` | exit 2; stderr contains `absent` |
| `test_find_unreported_source_files_counts_and_lists_missing_paths` | direct call: roots `<tmp>/src/app`, `<tmp>/src/packages`; reported keys `["src/app/main.py", "<tmp>/src/packages/harness/llm/b.py"]` (second one absolute); `report_root=<tmp>` | `(3, ["src/packages/harness/core/a.py"])` |
| `test_missing_files_outside_report_root_are_shown_as_absolute_paths` | direct call: source root `<tmp>/elsewhere` holding `x.py`; no reported keys; `report_root=<tmp>/report` (review fix P3-3) | `(1, ["<tmp>/elsewhere/x.py"])`, the path in resolved absolute POSIX form |
| `test_report_root_is_resolved_before_display_paths_are_built` | direct call: report root `<tmp>/report` holding `src/x.py`, passed in its unresolved form `<tmp>/report/../report`; no reported keys (review round 2: pins the P3-4 fix, which the previous case does not) | `(1, ["src/x.py"])` |
| `test_gate_task_checks_every_configured_source_directory` | `command = _coverage_gates_command()` | `sorted(_configured_source_directories(command)) == sorted(_task_source_root_values(command))` |

- Assertions name exit codes, paths and counts only — no message prose (prose-pin ratchet).
- Chinese docstrings on every helper and case.

### §2.5 `scripts/verify_slice.py`

- `_HASH_ROOTS`, `_SKIP_PARTS`, the module docstring paragraph and the `gates` step description of §1.4 and §1.5.

### §2.6 `backend/src/tests/unit/test_verify_slice_hash_roots.py`

- §1.6: the `npm ci` case and the docstring change.

### §2.7 `scripts/check_hash_roots.py` (new) and `backend/src/tests/unit/test_check_hash_roots.py` (new)

- The script of §1.5.
- The test file loads the script with `importlib` (`_load_script`, module name `"check_hash_roots_under_test"`), and has ten cases, all `async def`, in this order:

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_parse_tracked_paths_drops_submodule_pointers` | input `100644 <a> 0\tbackend/pixi.toml\0`, `160000 <b> 0\tmodels/Qwen3-ASR-0.6B\0`, `100755 <c> 0\tdocker/wechat-gui/entrypoint.sh\0` (object ids are placeholders) | `["backend/pixi.toml", "docker/wechat-gui/entrypoint.sh"]` |
| `test_parse_tracked_paths_deduplicates_conflict_stages` | input `100644 <a> 1\tsrc/a.py\0`, `100644 <b> 2\tsrc/a.py\0` (review fix P3-1) | `["src/a.py"]` |
| `test_diff_lists_missing_and_extra_in_sorted_order` | hashed `["b.py", "c.py"]`, tracked `["c.py", "a.py"]` | `(["a.py"], ["b.py"])` |
| `test_equal_sets_pass` | the same paths in a different order | `([], [])` |
| `test_run_check_exits_one_for_unhashed_tracked_file` | `run_check(["src/a.py"], [])` | exit 1; stderr names `src/a.py` |
| `test_run_check_exits_one_for_untracked_hashed_file` | `run_check([], ["docs/x.md"])` | exit 1; stderr names `docs/x.md` |
| `test_run_check_passes_on_equal_sets` | `run_check(["a.py"], ["a.py"])` | exit 0 |
| `test_main_exits_two_when_git_fails` | `subprocess.run` replaced through `monkeypatch` by one that returns return code 128 with stderr `fatal: not a git repository`; `MODULE.main([])` (review fix P3-3) | exit 2; stderr carries git's message |
| `test_main_exits_two_when_git_is_missing` | `subprocess.run` replaced through `monkeypatch` by one that raises `FileNotFoundError("No such file or directory: 'git'")`; `MODULE.main([])` (review fix P3-3) | exit 2; stderr carries the message |
| `test_repository_hashes_every_tracked_file_and_nothing_else` | `MODULE.main([])` on the real repository | exit 0 |

### §2.8 Docs

- §1.7 (3), (4), (5), and `frontend/pixi.toml` / `frontend/README.md` of §1.6.

---

## §3 Tests

### §3.1 Targeted command (implementer runs only this)

`cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_check_coverage_source_completeness.py src/tests/unit/test_check_hash_roots.py src/tests/unit/test_verify_slice_hash_roots.py src/tests/unit/test_check_coverage_min_files.py -q --asyncio-mode=auto` → before the main agent has added the new files to git: exit 1, `1 failed, 27 passed` (28 collected: 11 + 10 + 3 + 4; at implementer time the two new files held eight and seven cases, so the shape was `1 failed, 21 passed`), and the one failure is `test_repository_hashes_every_tracked_file_and_nothing_else`, whose stderr names exactly the three new files of this slice as hashed-but-untracked. That is the gate working as designed (§1.5, §5 risk 3): the files are not tracked until the main agent adds them. After the main agent has added them (`git add -N` is enough): exit 0, 28 passed.

Note for the implementer: run the command last, after every other whitelist change is in place. `1 failed` with those three paths is the expected result at that point — do not weaken the gate or the test to turn it green.

### §3.2 Mutation matrix (observed by the main agent, then reverted)

Rows 1-7, 12-14 and 18 were observed on the tree of the implementation commit `1f64f51`; the review fixes of §7 touch the files of rows 2-4, 12 and 13 in comments and docstrings only — they do not change what those rows observe — and the reviewer re-observed rows 12 and 13 on the trees of `3963cc8` and `05e73cd` with the same result. Rows 8-11 and 15-17 were observed there as well and again, after the fixes, on the trees of the review-fix commits `7d9abcf` and `9adca81`; the numbers below are those of `9adca81`. Rows 19-25 exist only from `7d9abcf` on.
Rows 1-7 are full runs of `pixi run coverage-gates`; for rows 5-7 the probe module `backend/src/packages/harness/core/zz_t26_probe.py` is on disk and added to git as intent-to-add (`git add -N`), which is how a committed module that no test imports appears in `git ls-files --stage`. Rows 8-11 and 15-25 use the §3.1 command; rows 12-14 and 18 run `cd backend && pixi run hash-roots`. Each run was made from a backup copy of the mutated file, and an empty `git status --short` was confirmed after every row.

| # | Mutation | Observed |
|---|---|---|
| 1 | `.coveragerc-xdist`: delete `parallel = true` | pytest segment passes (3855 passed); `coverage combine` prints `No data to combine`; exit 1 |
| 2 | task line: delete every `COVERAGE_FILE=` assignment (three) | the controller's data file lands in the backend directory and `coverage combine` finds it (`Combined 2 files`); the discovery of that process touches all 227 source files, so the classified count stays at 227 and `--min-files` passes; the per-group gate fails instead — `harness/channels` 4.4 % (181 / 4149), `harness/core` 33.9 % (235 / 694); exit 1 |
| 3 | task line: delete `COVERAGE_PROCESS_START=` | the pytest segment itself is red: `test_coverage_collection_config_is_hashed` fails (zero assignments); the chain stops before `coverage combine`; exit 1 |
| 4 | task line: `COVERAGE_SOURCE_ROOT=$PIXI_PROJECT_ROOT/nope` | the pytest segment is red: `test_gate_task_checks_every_configured_source_directory` fails (`$PIXI_PROJECT_ROOT/nope/app` against `$PIXI_PROJECT_ROOT/src/app`); the chain stops before `coverage combine`; exit 1 |
| 5 | `.coveragerc-xdist`: delete the `[report]` section | pytest segment passes; the report has 227 files (the probe is absent); the completeness check exits 1 with `有 1 个磁盘源文件未出现在覆盖率报告中`, naming `src/packages/harness/core/zz_t26_probe.py` — the only check that sees it |
| 6 | `.coveragerc-xdist`: move `include_namespace_packages` under `[run]` | as row 5, plus the `Unrecognized option '[run] include_namespace_packages='` warnings in the pytest segment |
| 7 | `.coveragerc-xdist`: `source_pkgs = app, packages` instead of `source` | the pytest segment is red: the wiring guard fails with `采集配置缺少 [run] source 选项`; the chain stops; exit 1 |
| 8 | `main`: remove the call to `find_unreported_source_files` | `test_enforce_fails_when_source_file_is_missing_from_report` and `test_pyw_files_count_as_source_files` red (exit 0 instead of 1); 2 failed, 26 passed |
| 9 | `iter_source_files`: skip directories without `__init__.py` | `test_enforce_fails_when_source_file_is_missing_from_report`, `test_pyw_files_count_as_source_files`, `test_find_unreported_source_files_counts_and_lists_missing_paths`, `test_missing_files_outside_report_root_are_shown_as_absolute_paths` and `test_report_root_is_resolved_before_display_paths_are_built` red (`checked` is 0); 5 failed, 23 passed |
| 10 | `find_unreported_source_files`: compare report keys without mapping them against `report_root` | four cases red — `test_enforce_fails_when_source_file_is_missing_from_report` (`src/app/main.py` is reported as well), `test_enforce_passes_when_every_source_file_is_reported`, `test_non_python_files_and_bytecode_caches_are_ignored`, `test_find_unreported_source_files_counts_and_lists_missing_paths`; 4 failed, 24 passed |
| 11 | task line: delete one `--source-root` pair | `test_gate_task_checks_every_configured_source_directory` red; 1 failed, 27 passed |
| 12 | `_HASH_ROOTS`: remove `"docs"` | `hash-roots` exits 1 with `未入哈希根的已跟踪文件（39）`, every file under `docs/` |
| 13 | `_HASH_ROOTS`: remove `"frontend/package-lock.json"` | `hash-roots` exits 1 naming `frontend/package-lock.json` |
| 14 | `_SKIP_PARTS`: remove `"evidence"` | on this machine (27 local files under `docs/evidence/`): `hash-roots` exits 1 with `被哈希但未被 git 跟踪的文件（27）` |
| 15 | `check_hash_roots.py`: `parse_tracked_paths` keeps mode-`160000` entries | `test_parse_tracked_paths_drops_submodule_pointers` and `test_repository_hashes_every_tracked_file_and_nothing_else` red (the four submodule pointers are reported as unhashed); 2 failed, 26 passed |
| 16 | `check_hash_roots.py`: `run_check` returns 0 when only extra files exist | `test_run_check_exits_one_for_untracked_hashed_file` red; 1 failed, 27 passed |
| 17 | `frontend/pixi.toml`: `cmd = "npm install"` | `test_frontend_install_does_not_rewrite_hashed_files` red; 1 failed, 27 passed |
| 18 | the probe on disk, not added to git | `hash-roots` exits 1 with `被哈希但未被 git 跟踪的文件（1）`, the probe |
| 19 | `iter_source_files`: drop the `__pycache__` directory rule | `test_non_python_files_and_bytecode_caches_are_ignored` red (exit 1, `src/app/__pycache__/stray.py` named); 1 failed, 27 passed |
| 20 | `_SOURCE_FILE_SUFFIXES` without `.pyw` | `test_pyw_files_count_as_source_files` red (exit 0); 1 failed, 27 passed |
| 21 | `find_unreported_source_files`: the absolute fallback returns a fixed string | `test_missing_files_outside_report_root_are_shown_as_absolute_paths` red; 1 failed, 27 passed |
| 22 | `check_hash_roots.py`: the non-zero-return-code branch never runs | `test_main_exits_two_when_git_fails` red (exit 1 — the empty tracked set is reported as 880 extra files); 1 failed, 27 passed |
| 23 | `parse_tracked_paths`: back to a list that keeps every entry | `test_parse_tracked_paths_deduplicates_conflict_stages` red (`["src/a.py", "src/a.py"]`); 1 failed, 27 passed |
| 24 | `main`: the `OSError` branch catches another exception type | `test_main_exits_two_when_git_is_missing` red (`FileNotFoundError` escapes); 1 failed, 27 passed |
| 25 | `find_unreported_source_files`: the display path is built against the unresolved `report_root` | `test_report_root_is_resolved_before_display_paths_are_built` red; 1 failed, 27 passed |

One more observation from the first attempt at rows 5 and 6, made before the probe was added to git: a full `coverage-gates` run stops at the pytest segment, because `test_repository_hashes_every_tracked_file_and_nothing_else` fails and names the probe — an untracked stray source file is caught before any coverage segment runs.

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1, after the new files are added to git | exit 0, 28 passed |
| Closed-set gate | `cd backend && pixi run hash-roots` | exit 0; `已跟踪文件与哈希文件集合一致: 880` |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0; 3861 passed (3839 before this slice plus its 22 cases); the line `磁盘源文件 227 个全部出现在覆盖率报告中`; 24 groups; `harness/channels` 4149 / 4026 |
| Report shape | compare `backend/coverage.json` with `/tmp/opencode/t26probe/baseline.json` | 227 files, 22,310 / 21,300, zero per-file differences |
| Mutations | §3.2 | every row red for the stated reason; probe removed; `git status` clean |
| Install leaves the tree alone | `cd frontend && pixi run install` twice, then `git status --short` | no output after both runs |
| Assertion baseline | `cd backend && pixi run python ../scripts/assertion_freeze.py --update`, then `pixi run gates` | `[assertion_freeze] 棘轮通过` |
| Docs truth | `python3 scripts/todo_freeze_check.py --enforce`; `cd backend && pixi run doc-counts` | last line says the ratchet passed; numbers and wording consistent |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` | exit 0, the `hash-roots` block reports equality, ends with `[prose_pin_check] 报告完成` |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | `All checks passed`; `Success: no issues found` |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice t26-t27` | 8/8 PASS; `python3 scripts/verify_slice.py --hash-only` reports 880 files, equal to the number of `100644` / `100755` entries of `git ls-files --stage` |

Acceptance narrative for the LEDGER: "A module that no test imports is now reported at 0 % and counted in its group, and the gate fails by name when a source file is missing from the report; the evidence hash covers every regular file git tracks, a gate in the root chain fails whenever the hashed set and the tracked set differ, and the frontend install task no longer writes the hashed lock file."

---

## §5 Risks and mitigations

1. **The completeness check walks the disk at gate time.** A stray `.py` file created under `src/app` or `src/packages` turns the gate red and is named in the message — intended.
2. **The closed-set gate needs a git checkout.** It runs in CI (actions/checkout) and in local clones; outside a git tree it exits 2 with a message, it never passes silently.
3. **The closed-set gate fails on a dirty tree in the "extra" direction.** An untracked file under a root, or a tracked file deleted in the working tree, is reported — both are states in which the evidence would not describe the tree; commit or remove first.
4. **A hashed `docs/` moves sha8 on every documentation edit, the LEDGER's own record included.** By decision; the slice record names the verified commit and the SOP says where to recompute (§1.7).
5. **`npm ci` fails when `package.json` and the lock file disagree.** Intended: the alternative (`npm install`) would rewrite a hashed file.
6. **Row 14 of the matrix depends on local state** (`docs/evidence/` non-empty); it is observed on this machine and labelled as such.
7. **The wiring guard parses two contract files.** `backend/pixi.toml` (task key `coverage-gates`) and `backend/.coveragerc-xdist`; both are relied on by the root manifest and CI already.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the targeted command in §3.1, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new test is `async def` (sync-test ratchet baseline is 0).
- **1.5 / 15.x**: Google-style Chinese docstrings; no metadata in comments (no date, no slice identifier such as a ledger number, no review reference); read the whole docstring or comment block before editing it; no mechanical replacement.
- **16**: evidence files stay in `docs/evidence/` (git-ignored); nothing under `docs/evidence/` is created by the implementer.
- Do **not** read, print or open `frontend/.npmrc`; only its path is written into `_HASH_ROOTS`.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `hash-roots`, `npm`, or any gate other than §3.1 — the main agent does that.
- Do **not** create any file under `backend/src/app` or `backend/src/packages`.
- **Whitelist (edit only these)**: `backend/.coveragerc-xdist`, `backend/pixi.toml`, `pixi.toml`, `frontend/pixi.toml`, `frontend/README.md`, `scripts/check_coverage_per_module.py`, `scripts/verify_slice.py`, `scripts/check_hash_roots.py` (new), `backend/src/tests/unit/test_check_coverage_source_completeness.py` (new), `backend/src/tests/unit/test_check_hash_roots.py` (new), `backend/src/tests/unit/test_verify_slice_hash_roots.py`, `docs/test-strategy/README.md`, `docs/README.md`, `docs/ACCEPTANCE_SOP.md`.
- **Out of scope**: every production module, `frontend/package-lock.json`, `scripts/.assertion_baseline.json`, `docs/LEDGER.md`, `.github/workflows/ci.yml`.

---

## §7 Review record

### Round 1 — Oracle deep review of `8f85b18..3963cc8` (36 minutes, read-only)

Verdict **PASS**: 0 P0, 0 P1, 3 P2, 7 P3. The reviewer re-ran the targeted command, `coverage-gates`, the root `gates`, `lint` and `typecheck`, compared the report with the pre-slice baseline (zero differences), re-observed ten matrix rows with byte-exact restores, and confirmed every verbatim text of §1 character for character.

| Finding | What it was | Disposition |
|---|---|---|
| P2-1 | `find_unreported_source_files` annotated its set of reported paths as `set[str]` while holding `Path` objects | Fixed (§1.2 (3)); `mypy` on the two scripts reports no issue |
| P2-2 | The `__pycache__` rule had no failing test — the fixture only put a `.pyc` there, which the suffix rule already excludes | Fixed: the fixture gains `__pycache__/stray.py`; matrix row 19 |
| P2-3 | Two statements in the edited docstring of `test_verify_slice_hash_roots.py` were no longer true ("nothing binds the root list to the files"; "two cases share the result") | Fixed (§1.6) |
| P3-1 | `check_hash_roots.py`: `text=True` raised on a path that is not UTF-8; a missing git executable escaped as a traceback; merge-conflict stages produced duplicate paths | Fixed (§1.5 (1) and (4)); matrix rows 22-24. Round 2 found that the hashing side still raised on such a path; `compute_tree_digest` now encodes its aggregate input with surrogate escapes as well |
| P3-2 | A dangling or duplicated single-file root is skipped silently by `_iter_hash_files`, and the gate does not report it | Not fixed — observation: a renamed file is caught as "missing" by the gate; an entry left behind by a deletion is dead configuration with no effect on the hash. To be recorded as an observation in the LEDGER slice record |
| P3-3 | Three rules without a failing test: `.pyw`, the absolute-path fallback, the exit-2 branch of `main` | Fixed: three cases (§2.4, §2.7); matrix rows 20-22 |
| P3-4 | `find_unreported_source_files` used an unresolved `report_root` for the display path while comparing resolved paths | Fixed (§1.2 (3)); matrix row 21 |
| P3-5 | Doc and comment deviations: the SOP equated the skip rules with the red-probe ignore list; the task-name contract note claimed delegation by CI for every name; the root README lacked the new gate; the test strategy did not say that the closed set is also a pytest case | Fixed (the docstring decision of §1.4; §1.7 (1), (2), (3), (5)) |
| P3-6 | The LEDGER said "8 channel runners" where the code has 7 runner classes plus the long-connection client | Fixed in `docs/LEDGER.md` |
| P3-7 | Task book wording: "LEDGER last" versus a ledger commit that landed in between; "lines 68-69" for a statement that is on line 68 only | Fixed (Summary lines 10 and 12; §0.2) |

Observations the reviewer raised without asking for action, left as they are: the module-level import after `sys.path.insert` in the gate scripts (the precedent `scripts/surface_check.py` has the same shape, and `lint` scans `src/` only); the gates enumeration sentence in the root `pixi.toml` header, incomplete before this slice; two historical notes quoting the test count of their time; the sentence on the hash scope in `docs/TASKBOOK_TEMPLATE.md`, still true.

### Round 2 — Oracle review of the fix delta `3963cc8..05e73cd` (23 minutes, read-only)

Verdict **PASS**: 0 P0, 0 P1, 0 P2, 6 P3. The reviewer checked every row of the table above and re-observed matrix rows 9, 10, 12, 13 and 19-23 with byte-exact restores.

| Finding | What it was | Disposition |
|---|---|---|
| P3-1 | The decoding fix in `check_hash_roots.py` was correct, but `compute_tree_digest` still raised `UnicodeEncodeError` on a path that is not UTF-8, so the gate's exit codes did not hold end to end; the task book also named `os.walk` where the hash script uses `Path.rglob` | Fixed: both `.encode()` calls of the aggregate use `errors="surrogateescape"` — the same bytes for an all-UTF-8 tree, so no sha8 moves; §1.5 (4) names `Path.rglob`. Not changed, recorded as an observation: the evidence writer (`json.dumps(ensure_ascii=False)` into a UTF-8 file) would still fail on such a path; the repository has none |
| P3-2 | The task-name contract comment claimed delegation by name for all ten names; `tests-unit` and `tests-integration` are referenced only by docs and task dependencies | Fixed (§1.7 (1)) |
| P3-3 | The test-strategy gate row said "any untracked file", but files removed by the skip rules do not turn the gate red | Fixed (§1.7 (3)) |
| P3-4 | Summary line 13 said every P3 was fixed and that every changed statement carries a marker | Fixed (Summary line 13) |
| P3-5 | The P3-2 row said "Recorded" before the LEDGER record existed | Fixed (P3-2 row) |
| P3-6 | §3.2 said the review fixes do not touch the files of rows 1-7 and 12-14; they touch two of them in comments and docstrings only | Fixed (§3.2); the reviewer re-observed rows 12 and 13 with the same result |

One note of round 2 on P3-4 of round 1: the absolute-fallback case also passed on the code before that fix, so the fix itself was not pinned. The eleventh case of §2.4 pins it (a report root that contains `..`); matrix row 25.
