## Summary (10 lines)

1. Scope: ledger T26 (coverage never reports a module that no test imports) and T27 (the evidence hash misses inputs the gate chain reads). User decision (LEDGER §4 "技术债清零拍板"): T26 = both remedies — directory-form sources **and** a disk-to-report completeness check; T27 = all eight listed files join the hash roots. No production code changes: gate tooling, tests and docs only.
2. T26, measurement (甲): `backend/.coveragerc-xdist` switches from `source_pkgs = app, packages` to directory sources `source = ${COVERAGE_SOURCE_ROOT}/app, ${COVERAGE_SOURCE_ROOT}/packages` plus `[report] include_namespace_packages = true`; the `coverage-gates` task line sets `COVERAGE_SOURCE_ROOT=$PIXI_PROJECT_ROOT/src` on the pytest segment. A module that no test imports is then reported with 0 % and counted in its group (measured, §0.2 experiment C).
3. T26, guard (乙): `scripts/check_coverage_per_module.py` gains `--source-root DIR` (repeatable, enforce mode only): every Python source file under each directory must appear in `coverage.json`; otherwise the missing files are listed and the exit code is 1. The task line passes the two configured source directories.
4. T26, wiring guard: a unit test reads the collection config and the task line and requires the `--source-root` values to equal the configured `source` directories and `COVERAGE_SOURCE_ROOT=` to appear exactly once.
5. T27: `_HASH_ROOTS` in `scripts/verify_slice.py` gains eight entries — `frontend/tsconfig.json`, `frontend/tsconfig.node.json`, `frontend/index.html`, `backend/.env.example`, `backend/pixi.lock`, `frontend/pixi.lock`, `frontend/package-lock.json`, `pixi.lock` — and a third guard case pins them.
6. T27, lock fixed point: the main agent commits `frontend/package-lock.json` in the form `npm install` writes it. Today the install step rewrites the committed file (three lines), so an installed tree would hash differently from a clean checkout (§0.3).
7. Inputs that stay outside the hash roots because the decision did not name them are listed in §0.4; this slice does not claim that every file the chain reads is hashed.
8. New unit test file → the assertion baseline is refreshed by the main agent, never by the implementer.
9. Commits as landed: task book first; then one commit carrying the implementer's changes, the normalized lock file and the refreshed assertion baseline (each commit must pass the gates on its own, and the assertion gate is red for a commit that adds a test file without the baseline); review fixes follow; LEDGER last. Branch `fix/t26-t27-gate-inputs` on `main` `63ddf34`; slice name `t26-t27`.
10. Canonical hash consequence: nine more hashed files (796 → 805 — the eight inputs and the new test file itself), so every sha8 computed after this slice differs from the ones recorded before it; earlier values stay valid as identifiers of their own trees.

---

## §0 Background and measured data

### §0.1 Why these are root fixes

- **T26, measurement.** The broken invariant: *the coverage report accounts for every source file in scope.* Today coverage's discovery of unexecuted files never runs for `app` / `packages`: they are PEP 420 namespace packages named through `source_pkgs`, and discovery per `source_pkgs` entry requires a package with a file (§0.2, coverage `inorout.py:578-590`). A module that no test imports is absent from `coverage.json`, and the group percentage stays higher than the truth. The fix removes the cause — with directory sources the discovery runs for both directories, and such a module is measured as 0 %.
- **T26, guard.** A second, independent invariant: *a source file missing from the report fails the gate by name.* The per-group gate cannot guarantee it — a never-imported module inside an existing group only lowers that group's percentage (measured in experiment C: `harness/core` 684 / 699 = 97.9 %, PASS). It also does not hold when the discovery stops running again (option removed, placed under the wrong section, a coverage upgrade changing discovery): the blind spot then returns silently. The completeness check compares the disk with the report and lists what is missing; it does not depend on coverage's own discovery logic.
- **T27.** The invariant: *a change to a file the gate chain reads as input moves the evidence hash.* Restored for the eight files named in the decision. It does not hold for everything the chain reads — §0.4 lists what stays outside.

### §0.2 Measured facts (main agent; tree `63ddf34`; coverage 7.17.2, CPython 3.12, pixi 0.86.0)

Coverage source, read in the installed package (`backend/.pixi/envs/default/lib/python3.12/site-packages/coverage/`):

- `config.py:95-110`: `HandyConfigParser.get` substitutes `$WORD` and `${WORD}` from the environment when an option is read.
- `inorout.py:216-222`: every `source` entry that is an existing directory when the process starts becomes a source directory; any other entry is treated as a package name. A `source` entry whose path does not resolve therefore does not fall back to package semantics — it measures nothing.
- `config.py:443`: `include_namespace_packages` is a config-file option under `[report]` only. Placed under `[run]`, coverage prints `Unrecognized option '[run] include_namespace_packages='` and keeps the default (`False`).
- `control.py:950-976` (`_post_save_work`): the discovery of unexecuted files runs when a tracing process saves its data — the files are "touched" so that they report as 0 %. In the gate this happens in the pytest controller and in every worker; the report process needs no source configuration for it.
- `files.py:553-581` (`find_python_files`): without `include_namespace_packages`, sub-directories without `__init__.py` are not descended. The tree has exactly one `__init__.py` (`backend/src/packages/harness/search/__init__.py`).

Experiments — the task's own four segments run by hand, data directory and report under `/tmp/opencode/t26probe/`, with a config file outside the repo:

- **A. Baseline** — unmodified `pixi run coverage-gates`: 3839 passed, 24 groups, 227 files, 22,310 statements, 21,300 covered lines, `harness/channels` 4149 / 4026. The report is kept on this machine as `/tmp/opencode/t26probe/baseline.json` (local artifact; re-creatable by running the gate on `63ddf34`).
- **B. Directory sources, no probe module** — `source = ${COVERAGE_SOURCE_ROOT}/app, ${COVERAGE_SOURCE_ROOT}/packages` with `COVERAGE_SOURCE_ROOT=<backend>/src`: 227 files, 22,310 / 21,300, zero per-file differences against A in statement counts, covered-line counts and `executed_lines`. Report keys keep the form `src/app/...` and `src/packages/...`. This first run still had `include_namespace_packages` under `[run]`; coverage printed `Unrecognized option '[run] include_namespace_packages='` and used the default walk, which does not matter while every file is executed.
- **C. `[report] include_namespace_packages = true`, probe module on disk** — a never-imported module `backend/src/packages/harness/core/zz_t26_probe.py` (5 statements): the report has 228 files and 22,315 statements; the probe is `src/packages/harness/core/zz_t26_probe.py` with 5 statements and 0 covered; all other 227 files are identical to A; the gate still ends with `全部 24 组 ≥ 80%` (`harness/core` 684 / 699). The probe was removed afterwards and the tree is clean.
- **D. As C, `coverage json` run without the collection config** — still 228 files: the discovery happens when the tracing processes save, so only the pytest segment needs `COVERAGE_SOURCE_ROOT`.
- **E. One process that imports nothing from the measured tree, then combine and json** — with `[report] include_namespace_packages = true` the report lists all 228 files (0 covered); without the option it lists 1 file (`src/app/main.py`, a file directly inside a source directory); with the option under `[run]` it lists 1 file as well.
- **F. pixi task parsing** (scratch manifest, pixi 0.86.0) — three inline assignments in one `&&` segment (`A=1 B=2 C=3 printenv A B C`) take effect for that command only; none of the three is visible in the next segment.

Repository facts on `63ddf34`:

- `backend/pixi.toml:144`: the `coverage-gates` command. `COVERAGE_PROCESS_START=` and `COVERAGE_FILE=` are inline assignments; `--min-files 200` is the last option. The comment block above it is lines 123-143; line 20 is the usage comment.
- `backend/.coveragerc-xdist` (17 lines): lines 1-8 explain the dedicated file, lines 10-14 the package form; `[run]` has `parallel = true` and `source_pkgs = app, packages`.
- `scripts/check_coverage_per_module.py`: module docstring 1-46 (`--min-files` described at 29-31, 38-39, 42-45); the `--min-files` argument at 280-285; its enforce check at 319-328 exits 1 before the table; the `全部 N 组` line (363-364) is the last line and the summary `verify_slice.py` matches (`summary_regex=r"\[check_coverage_per_module\] 全部 (\d+) 组 ≥"`, count regex `(\d+) passed`).
- `backend/src/tests/unit/test_check_coverage_min_files.py` (112 lines): loads the script with `importlib` (`_load_script` 26-43), builds synthetic reports (`_write_coverage_json` 46-63), four `async def` cases.
- `backend/src/tests/unit/test_verify_slice_hash_roots.py` (119 lines): docstring 1-18; `_HASHED_RELATIVE_PATHS` 64-67 computed once at import; two cases at 102-119, the second pins four gate-definition files.
- `scripts/verify_slice.py`: `_HASH_ROOTS` 67-91 (21 entries); `_iter_hash_files` 237-258 accepts single files and directories; `compute_tree_digest` 261-274; `python3 scripts/verify_slice.py --hash-only` on `63ddf34` reports 796 files.
- On disk: 227 `.py` files under `backend/src/app` + `backend/src/packages`, no `tests` directory, no `conftest.py`, no `.pyw` — the same number as the report and as the classified count.
- Gates that apply: `count_sync_tests.py` baseline 0; `assertion_freeze.py --enforce` is red for a new unit test file until the baseline is refreshed; `prose_pin_check.py --gate` forbids new string-literal assertions on message prose; `check_chinese_comments.py` scans `scripts/`; `red-probe-gate` registers source files only.

### §0.3 The frontend lock file is not a fixed point of `npm install`

- `frontend` installs with `npm install` (`frontend/pixi.toml:33`; CI step "Install npm dependencies (pixi run install)").
- Measured on a scratch copy of `package.json` + `package-lock.json` (npm 10.9.9, Node v22.23.5, `npm install --package-lock-only --ignore-scripts --no-audit --no-fund --offline`): the rewritten lock file equals the committed one plus three lines in the root entry — `"engines": {"node": ">=22 <23"}`, the value of `package.json:53-55`. A second run on the rewritten file changes nothing. The same three lines are the whole difference of the stash entry that an earlier install on this machine left behind.
- Consequence for T27: once the lock file is hashed, a tree in which `npm install` has run hashes differently from a clean checkout unless the committed file is the one `npm install` writes. The slice commits the rewritten file; the main agent produces it by running the install task in the real tree and verifies that a second run leaves it unchanged.
- The other three lock files are not rewritten by `pixi install` / `pixi run` — the working tree stayed clean through every run in this session.

### §0.4 Files the chain reads that stay outside the hash roots (scope of the decision)

The decision names eight files. Found while preparing this slice and **not** added:

- `backend/alembic.ini` — read by the migration tests (`backend/src/tests/unit/test_migration_*.py`, `backend/src/tests/integration_seekdb/support.py`).
- `docs/**/*.md` — read by the documentation gates: `scripts/todo_freeze_check.py` reads every Markdown file under `docs/`, `scripts/check_doc_counts.py` reads `docs/backend/defense.md`, `docs/backend/chat.md`, `docs/backend/config.md` and `docs/LEDGER.md`, `scripts/generate_examples_env.py --check-docs` reads `docs/backend/config.md`. Documentation is outside the hash by its definition as a source-tree hash; including it would make every LEDGER edit move the hash.
- `frontend/.npmrc` — read when npm installs; not read by a gate step.
- The sandbox trees' `pixi.toml` / `pyproject.toml` / `pixi.lock` / `Dockerfile` — inputs of their own CI jobs, which `verify-slice` does not run.

Whether to hash these is the user's decision (LEDGER §2 constraint 2.3).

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
2. `iter_source_files(root: Path) -> Iterator[Path]` — walks `root` recursively in sorted order and yields the files whose suffix is `.py` or `.pyw`; directories named `__pycache__` are not descended; no directory needs an `__init__.py`. Two module-level frozen constants hold the suffix set and the skipped-directory set.
3. `find_unreported_source_files(source_roots: Sequence[Path], reported_keys: Iterable[str], report_root: Path) -> tuple[int, list[str]]` — returns `(checked, missing)`. `checked` is the number of Python source files found under all roots. A report key is mapped to an absolute path — used as is when absolute, otherwise `report_root / key` — and resolved; a disk file is resolved the same way. `missing` holds the disk files whose resolved path is not among the reported ones, each shown as a POSIX path relative to `report_root` when possible and as an absolute POSIX path otherwise, sorted.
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

**Decision:** one case in the new test file (§2.4), `test_gate_task_checks_every_configured_source_directory`, with two helpers:

- `_coverage_gates_command() -> str` — loads `backend/pixi.toml` with `tomllib` and returns `manifest["tasks"]["coverage-gates"]["cmd"]`.
- `_task_source_root_values(command: str) -> list[str]` — `shlex.split(command)` and returns every token that follows a `--source-root` token.
- `_configured_source_directories(command: str) -> list[str]` — finds every `COVERAGE_SOURCE_ROOT=` assignment in the command with `findall` and the regex `\bCOVERAGE_SOURCE_ROOT=(\S+)`; requires exactly one (else `AssertionError` with the count and the command); requires the `$PIXI_PROJECT_ROOT/` prefix (else `AssertionError` with the value); reads `backend/.coveragerc-xdist` with `configparser.RawConfigParser()`; splits the `[run] source` value on commas and newlines, strips the entries; returns the entries with `${COVERAGE_SOURCE_ROOT}` replaced by the assigned value. A missing `source` option is an `AssertionError` that names the config file.

The case asserts `sorted(_configured_source_directories(command)) == sorted(_task_source_root_values(command))`.

**Why equality and not "subset":** the checked directories must be exactly the measured ones — a source directory without `--source-root` silently leaves its files unchecked, and a `--source-root` for a directory that is not measured would fail on every run.

### §1.4 T27 — hash roots, guard case, lock file

**Decision:** in `scripts/verify_slice.py`, `_HASH_ROOTS` becomes the tuple below. The existing entries keep their relative order; three short comments are added for the new groups of entries:

```python
_HASH_ROOTS: tuple[str, ...] = (
    # 覆盖率采集配置决定覆盖率门禁测量什么：改动它必须推动证据哈希变化，
    # 否则同一 sha8 证明不了两次验收用的是同一份采集口径。
    "backend/.coveragerc-xdist",
    "backend/alembic",
    "backend/src",
    "backend/pixi.toml",
    "backend/pyproject.toml",
    "backend/red_manifest.toml",
    # 导出面门复核键面时读取的示例模板：改动它等于改动该门的输入。
    "backend/.env.example",
    "scripts",
    "docker/tool-sandbox-agent/src",
    "docker/tool-sandbox-agent/server.py",
    "docker/browser-sidecar/src",
    "docker/browser-sidecar/server.py",
    "docker/wechat-gui/src",
    "docker/wechat-gui/entrypoint.sh",
    "frontend/scripts",
    "frontend/src",
    "frontend/package.json",
    "frontend/pixi.toml",
    "frontend/eslint.config.js",
    "frontend/vite.config.ts",
    "frontend/vitest.config.ts",
    # 类型检查的严格度与构建入口由这三个文件决定：前端 lint 与 build 两步
    # 读它们，不在哈希根内时改动它们不会推动证据哈希变化。
    "frontend/tsconfig.json",
    "frontend/tsconfig.node.json",
    "frontend/index.html",
    "pixi.toml",
    # 依赖锁文件钉住门禁所用工具的版本——采集机制依赖 coverage wheel 自带
    # 的进程启动钩子，升级锁文件即可改变门禁行为；三个子项目各一份，外加
    # 前端的 npm 锁文件。
    "backend/pixi.lock",
    "frontend/pixi.lock",
    "frontend/package-lock.json",
    "pixi.lock",
)
```

**Decision:** in `backend/src/tests/unit/test_verify_slice_hash_roots.py` add a third case, `test_chain_input_files_are_hashed`, asserting that the eight new paths are a subset of `_HASHED_RELATIVE_PATHS`; the module docstring changes from two pinned things to three and names the third (the chain's inputs that are not source: type-check and build entry files, the example template the export-surface gate reads, the four lock files).

**Decision (main agent, not the implementer):** run `cd frontend && pixi run install` in the real tree, confirm with `git diff --stat` that the only change is the three-line addition in `frontend/package-lock.json`, run it again and confirm no further change, and commit the file with the implementation commit. The stash entry is left alone.

### §1.5 Docs that describe the gate

All edits are replacements of the cited lines; the implementer reads the whole surrounding paragraph before editing (LEDGER 15.3-15.4).

1. `backend/pixi.toml` — the comment block at lines 123-143 is replaced by the text below, and line 20 ends with `# 按模块覆盖率门禁（≥80% enforce + 完整性下限 + 磁盘-报告完整性）`:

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

2. Root `pixi.toml` — lines 18 and 55: `另卡归类文件总数 ≥200` becomes `另卡归类文件总数 ≥200 与磁盘-报告完整性`.
3. `docs/test-strategy/README.md`:
   - rule 4 (line 8) ends with `；归类文件总数下限与磁盘-报告完整性另由同一脚本把关（见下文 coverage-gates 机制）。` instead of the full stop;
   - the `覆盖率门` row (line 22): `按模块 ≥80% enforce + 归类文件总数 ≥200（数据完整性下限）+ 磁盘-报告完整性（`--source-root`：`src/app` 与 `src/packages` 下每个 Python 源文件都必须出现在报告中）`;
   - mechanism step 2 (line 32) starts with `2. 任务把该变量与 `COVERAGE_SOURCE_ROOT`（采集配置里 source 目录的绝对路径前缀）以**行内赋值只设给 pytest 一段**：` — the rest of the step is unchanged;
   - mechanism step 4 (line 34): `（worker 数据丢失、误用目录形态 `source = src`）` becomes `（worker 数据丢失、source 目录解析失败）`;
   - a new step 5 after it: `5. 同一命令的 `--source-root`（`src/app` 与 `src/packages` 各一个，与采集配置的 `source` 目录一一对应）卡**磁盘-报告完整性**：目录下每个 Python 源文件都必须出现在 `coverage.json` 里，缺出的文件被点名并退出 1。`;
   - a new paragraph between the numbered list and `环境卫生约束`: `**采集范围为何用目录形态**：`backend/.coveragerc-xdist` 的 `source` 是 `app` 与 `packages` 两个目录（经 `${COVERAGE_SOURCE_ROOT}` 取到绝对路径），而不是包名。`app` / `packages` 是 PEP 420 命名空间包，包名形态下 coverage 不发现「从未被执行的文件」——从未被测试导入的模块不进报告，对逐组门禁不可见。目录形态把这些文件按 0% 计入所在分组（`[report] include_namespace_packages = true` 让发现时的目录遍历进入无 `__init__.py` 的子目录；该项只在 `report` 段被识别）。逐组门禁仍不足以暴露它们——从未导入的模块落在已有分组里时只拉低该组百分比、未必跌破 80%——所以另有第 5 条的磁盘-报告完整性检查；它不依赖 coverage 自身的发现逻辑。`;
   - the `环境卫生约束` paragraph gains a last sentence: ` `COVERAGE_SOURCE_ROOT` 是采集配置的输入，与前者一样只以任务行内赋值形态存在。`
4. `docs/README.md`:
   - the `scripts/check_coverage_per_module.py` row (line 37): `按模块覆盖率门禁（≥80% enforce）+ 归类文件总数下限（`--min-files`）+ 磁盘-报告完整性（`--source-root`，目录下的 Python 源文件必须全部出现在报告中）`;
   - the `scripts/verify_slice.py` row (line 25): after `干净副本可复算同一 sha8` add `；哈希根含门禁链读取的配置、入口文件与依赖锁文件（清单见脚本内 `_HASH_ROOTS`）`.

---

## §2 Implementation checklist

### §2.1 `backend/.coveragerc-xdist`

- Replace the file content with the text of §1.1.

### §2.2 `backend/pixi.toml` and root `pixi.toml`

- `backend/pixi.toml`: the `coverage-gates` command and description of §1.1; the comment block and line 20 of §1.5 (1). No other task changes.
- Root `pixi.toml`: §1.5 (2).

### §2.3 `scripts/check_coverage_per_module.py`

- The option, the two functions, the block in `main` and the docstring edits of §1.2. Google-style Chinese docstrings on both new functions; no comment carries a date, a slice identifier or a ledger reference; no `noqa`, no `type: ignore`; no bare `dict` is introduced (the two functions return an iterator and a tuple).

### §2.4 `backend/src/tests/unit/test_check_coverage_source_completeness.py` (new)

- Module docstring: the two things the file covers — the `--source-root` behavior of the gate script, and the wiring between the collection config and the task line — and why the script is loaded with `importlib` (same reason as `tests/unit/test_check_coverage_min_files.py`; the helper is repeated in four lines rather than imported from another test module).
- `REPO_ROOT`, `_SCRIPT_PATH`, `_BACKEND_ROOT`, `_COLLECTION_CONFIG_PATH` (= `REPO_ROOT / "backend" / ".coveragerc-xdist"`), `_load_script()`, `MODULE`; `_SOURCE_ROOT_ASSIGNMENT = re.compile(r"\bCOVERAGE_SOURCE_ROOT=(\S+)")`, `_PROJECT_ROOT_PLACEHOLDER = "$PIXI_PROJECT_ROOT"`.
- Fixture helpers: `_write_source_tree(base: Path) -> list[str]` creates `src/app/main.py`, `src/packages/harness/core/a.py`, `src/packages/harness/llm/b.py` (no `__init__.py` anywhere) and returns their paths relative to `base` in POSIX form; `_write_coverage_json(path: Path, file_keys: list[str]) -> Path` writes a report with 10 statements and 10 covered lines per key.
- Helpers of §1.3.
- Eight cases, all `async def`, in this order:

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_enforce_fails_when_source_file_is_missing_from_report` | tree under `tmp_path`; report lists only `src/app/main.py`; `--enforce --profile backend --source-root <tmp>/src/app --source-root <tmp>/src/packages` | exit 1; stderr names `src/packages/harness/core/a.py` and `src/packages/harness/llm/b.py` |
| `test_enforce_passes_when_every_source_file_is_reported` | report lists all three keys; same arguments | exit 0 |
| `test_source_root_is_disabled_by_default` | report lists one key; `--enforce --profile backend` without `--source-root` | exit 0 |
| `test_report_mode_ignores_source_root` | as the first case without `--enforce` | exit 0 |
| `test_non_python_files_and_bytecode_caches_are_ignored` | tree plus `src/app/README.md`, `src/app/notes.pyc`, `src/app/__pycache__/main.cpython-312.pyc`; report lists the three keys | exit 0 |
| `test_missing_source_root_directory_is_an_input_error` | `--enforce --profile backend --source-root <tmp_path>/absent` | exit 2; stderr contains `absent` |
| `test_find_unreported_source_files_counts_and_lists_missing_paths` | direct call: roots `<tmp>/src/app`, `<tmp>/src/packages`; reported keys `["src/app/main.py", "<tmp>/src/packages/harness/llm/b.py"]` (second one absolute); `report_root=<tmp>` | `(3, ["src/packages/harness/core/a.py"])` |
| `test_gate_task_checks_every_configured_source_directory` | `command = _coverage_gates_command()` | `sorted(_configured_source_directories(command)) == sorted(_task_source_root_values(command))` |

- Assertions name exit codes, paths and counts only — no message prose (prose-pin ratchet).
- Chinese docstrings on every helper and case.

### §2.5 `backend/src/tests/unit/test_verify_slice_hash_roots.py`

- §1.4: the third case and the docstring change. The two existing cases are untouched.

### §2.6 Docs

- §1.5 (3) and (4).

---

## §3 Tests

### §3.1 Targeted command (implementer runs only this)

`cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_check_coverage_source_completeness.py src/tests/unit/test_verify_slice_hash_roots.py src/tests/unit/test_check_coverage_min_files.py -q --asyncio-mode=auto` → exit 0, 15 passed (8 cases in the new file, 3 hash-root cases after this slice, 4 `--min-files` cases).

### §3.2 Mutation matrix (observed red by the main agent, then reverted)

Rows 1-7 are full runs of `pixi run coverage-gates`; rows 5-7 with the probe module `backend/src/packages/harness/core/zz_t26_probe.py` on disk. Rows 8-13 are unit-level and use the §3.1 command.

| # | Mutation | Expected red |
|---|---|---|
| 1 | `.coveragerc-xdist`: delete `parallel = true` | `coverage combine` finds no suffixed data → non-zero exit |
| 2 | task line: delete both `COVERAGE_FILE=` assignments | worker data dies with the scratch directories → fewer than 200 classified files → `--min-files` exits 1 |
| 3 | task line: delete `COVERAGE_PROCESS_START=` | no process collects → `coverage combine` non-zero; `test_coverage_collection_config_is_hashed` red |
| 4 | task line: `COVERAGE_SOURCE_ROOT=$PIXI_PROJECT_ROOT/nope` | both `source` entries are treated as package names → nothing measured → non-zero exit (the segment that reports it is recorded in the LEDGER) |
| 5 | `.coveragerc-xdist`: delete the `[report]` section | probe absent from `coverage.json`; 24 groups pass; `--source-root` exits 1 and names `src/packages/harness/core/zz_t26_probe.py` |
| 6 | `.coveragerc-xdist`: move `include_namespace_packages` under `[run]` | as row 5, plus the unrecognized-option warning |
| 7 | `.coveragerc-xdist`: `source_pkgs = app, packages` instead of `source` | as row 5; `test_gate_task_checks_every_configured_source_directory` red |
| 8 | `main`: remove the call to `find_unreported_source_files` | `test_enforce_fails_when_source_file_is_missing_from_report` (exit 0) |
| 9 | `iter_source_files`: skip directories without `__init__.py` | the same case (the missing file is no longer walked) |
| 10 | `find_unreported_source_files`: compare report keys without mapping them against `report_root` | `test_enforce_passes_when_every_source_file_is_reported` and `test_find_unreported_source_files_counts_and_lists_missing_paths` |
| 11 | task line: delete one `--source-root` pair | `test_gate_task_checks_every_configured_source_directory` |
| 12 | `_HASH_ROOTS`: remove `"frontend/package-lock.json"` | `test_chain_input_files_are_hashed` |
| 13 | `_HASH_ROOTS`: remove `"backend/.env.example"` | `test_chain_input_files_are_hashed` |

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 15 passed |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0; 3839 passed; the line `磁盘源文件 227 个全部出现在覆盖率报告中`; 24 groups; `harness/channels` 4149 / 4026 |
| Report shape | compare `backend/coverage.json` with `/tmp/opencode/t26probe/baseline.json` | 227 files, 22,310 / 21,300, zero per-file differences |
| Mutations | §3.2 | every row red for the stated reason; probe removed; `git status` clean |
| Lock fixed point | `cd frontend && pixi run install` twice, then `git status --short frontend/package-lock.json` | no output after both runs (the normalized file is committed) |
| Assertion baseline | `cd backend && pixi run python ../scripts/assertion_freeze.py --update`, then `pixi run gates` | `[assertion_freeze] 棘轮通过` |
| Docs truth | `python3 scripts/todo_freeze_check.py --enforce`; `cd backend && pixi run doc-counts` | last line says the ratchet passed; numbers and wording consistent |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` | exit 0, ends with `[prose_pin_check] 报告完成` |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | `All checks passed`; `Success: no issues found` |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice t26-t27` | 8/8 PASS; `python3 scripts/verify_slice.py --hash-only` reports 805 files |

Acceptance narrative for the LEDGER: "A module that no test imports is now reported at 0 % and counted in its group, and the gate fails by name when a source file is missing from the report; the evidence hash covers the type-check and build entry files, the example template and the four lock files, and the frontend lock file is committed in the form `npm install` writes."

---

## §5 Risks and mitigations

1. **The completeness check walks the disk at gate time.** A stray `.py` file created under `src/app` or `src/packages` turns the gate red and is named in the message — that is the intended behaviour, not a false positive.
2. **The measurement now includes never-imported files.** Today there are none (disk count equals report count), so the baseline numbers do not move (experiment B). A future module that no test imports lowers its group's percentage — intended.
3. **The wiring guard parses two contract files.** `backend/pixi.toml` (task key `coverage-gates`) and `backend/.coveragerc-xdist`; both are relied on by the root manifest and CI already.
4. **A hashed lock file moves sha8 on every dependency bump.** By decision (LEDGER §4).
5. **Residual inputs stay unhashed** (§0.4) until the user decides; the LEDGER records them as such, not as covered.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the targeted command in §3.1, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new test is `async def` (sync-test ratchet baseline is 0).
- **1.5 / 15.x**: Google-style Chinese docstrings; no metadata in comments (no date, no slice identifier such as a ledger number, no review reference); read the whole docstring or comment block before editing it; no mechanical replacement.
- **16**: evidence files stay in `docs/evidence/` (git-ignored); nothing under `docs/evidence/` is created by the implementer.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `npm install`, or any gate other than §3.1 — the main agent does that.
- Do **not** create any file under `backend/src/app` or `backend/src/packages`.
- **Whitelist (edit only these)**: `backend/.coveragerc-xdist`, `backend/pixi.toml`, `pixi.toml`, `scripts/check_coverage_per_module.py`, `scripts/verify_slice.py`, `backend/src/tests/unit/test_check_coverage_source_completeness.py` (new), `backend/src/tests/unit/test_verify_slice_hash_roots.py`, `docs/test-strategy/README.md`, `docs/README.md`.
- **Out of scope**: every production module, `frontend/package-lock.json`, `scripts/.assertion_baseline.json`, `docs/LEDGER.md`, the files listed in §0.4.
