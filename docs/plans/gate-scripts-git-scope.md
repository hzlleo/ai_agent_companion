# Task book — gate scripts and the scope git gives them (T41 + T42 + T43)

## Summary (12 lines)

1. Three decisions of the user (2026-12-06 evening): T41 into the plan, T42 = first option, T43 into the plan. They are one slice because all three change how a gate script asks git what belongs to the repository.
2. T41: `scripts/todo_freeze_check.py` lists `docs/**/*.md` with one unfiltered `rglob`, so a file git ignores is counted like any other.
3. T42 (first option): the document gate's walk does not enter a gitlink path of the index — an initialized submodule included — so submodule content is no longer scanned; an untracked nested repository is treated as today.
4. T43: the three scripts hand git a copy of the process environment without `GIT_DIR`, `GIT_INDEX_FILE` and `GIT_WORK_TREE`. Measured before this slice: an inherited `GIT_INDEX_FILE` turns the hash-roots gate's verdict into exit 1, an inherited `GIT_WORK_TREE` widens the document gate's scan from 870 to 951 files, and with the work tree pointed at a subdirectory of the repository git lists no ignored entry at all — a gate that trusted it would count every ignored document.
5. One module, `scripts/git_scope.py`, standard library only: the environment, one `run_git`, two parsers and the filter. The three functions the T40 slice put into `check_doc_counts.py` move there unchanged.
6. Nothing changes in what a clean checkout gates beyond the four files this slice adds — before it, 869 files scanned, 43 documents counted, 889 hashed; exit codes keep their meaning, and the todo gate's exit 2 gains one reason (git cannot be run or fails).
7. The docstring sentence the fourth review of T40 found too narrow is corrected here, as that review allowed.
8. Tests: one new file for the module, one new file for the todo gate, two existing files adapted and extended; every case `async def`, on real temporary git repositories where a repository is needed.
9. Out of this slice: the engine's other gates, the red-probe manifest (it covers `backend/src/{packages,app}` only), `docs/README.md` (its three rows stay true).
10. The mutation matrix is listed by clause below, before the implementation: thirty-six rows and one control.
11. Commits as landed: ledger first (branch status, the three decisions, T38–T41 rows), then this book, the implementer's changes with the refreshed assertion baseline, the review records; the LEDGER slice record last.
12. The book of the T40 slice describes the tree of its own slice and is not rewritten, except the two sentences its fourth review asked to have synced.

---

## §0 Background and measured data

### §0.1 Why one slice, and why a module

T40 made the document gate ask git which files it ignores. The same question, and two neighbours, are now needed by the other two gate scripts that already run git or walk the tree:

- the todo gate walks `docs/` and never asks;
- the hash-roots gate and the document gate inherit whatever `GIT_*` variables the caller's environment carries;
- the document gate's walk enters the four model submodules as soon as they are initialized.

Three scripts, one implementation. `check_doc_counts.py` imports the application's packages at import time, so the light scripts cannot import it; the three functions therefore move to a module of their own, and nothing is duplicated.

### §0.2 Measured facts (main agent; tree `ebebae5`)

`scripts/check_doc_counts.py` (551 lines): module docstring's scan-scope passage, lines 21–41 (the nested-repository sentence at 33–41); `import subprocess` 79; `from collections.abc import Iterable` 82; `REPO_ROOT` 98; `_WORDING_ROOT` 108; `_WORDING_SKIP_DIRS` 134; `_WORDING_SELF_EXCLUDED` 165; `_GIT_IGNORED_ARGS` 170; `parse_ignored_entries` 367–386; `drop_ignored_files` 389–415; `_git_ignored_entries` 418–447; `_wording_files` 450–480 (the walk prunes `dirnames` by the two name lists only); `_wording_problems` 483; `main` 514 (one `try` around `_wording_problems()`, `RuntimeError` → exit 2).

`scripts/todo_freeze_check.py` (171 lines): standard library only; `REPO_ROOT` 32, `DOCS_ROOT` 35, `BASELINE_PATH` 38; `_iter_docs` 47–51 is `sorted(DOCS_ROOT.rglob("*.md"))`; `count_markers` 54–66; `_report` 99–118 calls `len(_iter_docs())` again at line 102; `main` 135–167; exit 2 today means only "baseline missing or damaged" (module docstring, Exit block).

`scripts/check_hash_roots.py` (154 lines): standard library only plus `verify_slice`; the `sys.path` idiom for importing a sibling script is at 24–29; `_SUBMODULE_MODE` 32; `parse_tracked_paths` 35–57; `main` 112–150 runs `git ls-files -z --stage` through `subprocess.run` at 122–128 with `cwd=verify_slice.REPO_ROOT` and no `env`, maps `OSError` and a non-zero code to exit 2.

The index of this repository lists four gitlinks, all under `models/`, and the four directories are empty on disk; `docs/` holds no ignored Markdown file today (the ignored files under it are evidence JSON and logs). Today's numbers: the document gate scans 869 files, the todo gate counts 43 documents and 7 hits, the hash-roots gate compares 889 files. The environment table below was measured a little later, with this book already in the tree — hence its 870.

Environment, measured on this tree before any change — the three gates run from the repository root:

| Inherited variable | hash-roots gate | todo gate | document gate |
|---|---|---|---|
| none | exit 0, 889 files | exit 0 | exit 0, 870 files |
| `GIT_WORK_TREE=<repo>/backend` | exit 0 | exit 0 | exit 0, **951 files** |
| `GIT_DIR=<another repository>/.git` | exit 2 (with an empty directory) | exit 0 | exit 0, 870 files — unchanged |
| `GIT_INDEX_FILE=<empty file>` | exit 1 — every hashed file reported as not tracked | exit 0 | exit 2 — git rejects the file ("index file smaller than expected") |

So each gate has one variable that silently misjudges it: the work tree for the document gate, the index for the hash-roots gate; the todo gate shows nothing today only because `docs/` holds no ignored Markdown file. The shape of the misjudgement, measured in a temporary repository that holds an ignored directory, with git run from the repository root: with `GIT_WORK_TREE` at a subdirectory of the repository, `--others --ignored --exclude-standard --directory` lists **no entry at all**; with `GIT_DIR` at another repository, the same listing is unchanged while `--stage` lists nothing. That is why the todo gate's environment case runs on a temporary repository and uses the work tree, the hash-roots gate's uses the index and the other repository, and the document gate's uses the work tree alone.

Three further shapes of the ignored listing were measured in the same temporary repository, and the cases and the risks below are written from them:

- With `--directory`, when a directory holds nothing but ignored content, git lists it **together with** the ignored directory beneath it — `docs/` and `docs/evidence/` — so the prefix `docs/` reaches everything beneath it. When the directory holds a tracked file, only `docs/evidence/` is listed.
- Without `--ignored`, git lists the untracked entries that are not ignored, and collapses a directory whose content is all ignored into `docs/` — which still drops what lies beneath it.
- Without `--directory`, git lists `docs/evidence/x.md` instead of `docs/evidence/`: the same files are dropped, through a longer output.

Tests that exist: `backend/src/tests/unit/test_check_hash_roots.py` (ten cases; the two failure cases replace `MODULE.subprocess.run`; one runs the gate on the real repository), `backend/src/tests/unit/test_check_doc_counts.py` (nine cases; `_use_repo` isolates `HOME`, `XDG_CONFIG_HOME`, `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM` before the first git command and points `REPO_ROOT` and `_WORDING_ROOT` at the temporary repository). No test of the todo gate exists. The scripts are loaded with `importlib` from `REPO_ROOT / "scripts"`; `backend/src/conftest.py` (lines 496–500) puts `scripts/` on `sys.path`.

Gates that touch this slice: a new unit test file turns `assertion-freeze` red until the main agent refreshes the baseline; `count_sync_tests.py` is zero tolerance for a `def test_`; the comment gate reports test files as hints only; the hash-roots gate reports new untracked files as hashed-but-untracked until they are added to git; the document gate reads every `.py` and `.md` file of the repository — the new tests and this book included.

### §0.3 Out of this slice

- The engine's other gates: `verify_slice.py` runs no git; `red_probe.py`, `surface_check.py` and the rest reach no ignored file today.
- `docs/README.md`: its three rows describe what the gates check, not how their scope is decided; nothing there becomes untrue.
- The todo baseline `scripts/.todo_baseline.json`: no document under `docs/` is ignored today, so the counted set does not change.
- The red-probe manifest `backend/red_manifest.toml`: it covers `backend/src/{packages,app}`; a module under `scripts/` and test files are not registered.

---

## §1 Design decisions

**Decision — one module, `scripts/git_scope.py`.** Standard library only. Seven public functions:

```python
def git_environment(environ: Mapping[str, str] | None = None) -> dict[str, str]: …
def run_git(args: Sequence[str], *, root: Path) -> str: …
def parse_ignored_entries(ls_files_output: str) -> tuple[frozenset[str], frozenset[str]]: …
def parse_stage_entries(ls_files_output: str) -> tuple[list[str], frozenset[str]]: …
def ignored_entries(root: Path) -> tuple[frozenset[str], frozenset[str]]: …
def gitlink_paths(root: Path) -> frozenset[str]: …
def drop_ignored_files(files, ignored_dirs, ignored_files, *, root) -> list[Path]: …
```

- `git_environment` returns a new dictionary with every key of its source except the three names; the source is `os.environ` when none is given and is never modified.
- `run_git` runs `git` with `args`, `cwd=root`, `capture_output=True`, `check=False` and `env=git_environment()`, and returns the stdout decoded as UTF-8 with surrogate escapes. An `OSError` raises `RuntimeError` saying that git could not be run and that the gate needs a git worktree, carrying the original error; a non-zero exit code raises `RuntimeError` carrying git's stderr. The caller decides the exit code.
- `parse_ignored_entries` and `drop_ignored_files` are the two functions of T40, moved unchanged.
- `parse_stage_entries` parses `git ls-files -z --stage`: entries whose mode is `160000` are gitlinks and go to the returned set; every other path goes to the returned list, deduplicated and sorted — the behaviour `parse_tracked_paths` has today.
- `ignored_entries` runs `git ls-files -z --others --ignored --exclude-standard --directory` from `root` and parses it; `gitlink_paths` runs `git ls-files -z --stage` from `root` and returns the gitlink set. The argument tuples are two module constants.
- **No environment argument on `run_git` and the two helpers.** No gate has one to pass, and an argument nobody passes cannot be tested: the main agent's first matrix run showed the inherited-variables case of the module unable to fail when `run_git` ignored its environment argument (§7). The process environment is the one source. `git_environment` keeps its argument: it is a pure function and its case needs a mapping.

**Decision — the document gate.** It imports `git_scope` with the `sys.path` idiom `check_hash_roots.py` uses. Its own three functions and `_GIT_IGNORED_ARGS` are deleted, and so is the `subprocess` import. `_wording_files()` first asks for the gitlink paths, then walks as today and prunes, besides the two name lists, every subdirectory whose repository-relative POSIX path is one of them; at the end it drops the ignored entries as today. Both git calls go through `run_git`, so a failure raises `RuntimeError` and `main()` returns 2 by the path it already has. The module docstring's scan-scope passage is rewritten to say what is true afterwards — the walk does not enter a gitlink path, an initialized submodule included; an untracked nested repository is scanned only while this repository's ignore rules do not match its path; the exception is a directory beneath which this repository's index keeps a tracked file, where git enters and lists the ignored untracked files **and the ignored directories beneath it that hold no tracked file**.

**Decision — the todo gate.** It imports `git_scope`. `_iter_docs()` returns the ignored-filtered list of `docs/**/*.md`, root `REPO_ROOT`. `main()` catches `RuntimeError` from counting and prints the reason on stderr, then returns 2 — in the report mode and in the update mode as well as under `--enforce`, since all three read the same scope. The report's document count is taken from the one listing `main()` computed, so the gate asks git once per run; `_report` receives that count. The module docstring says that the gate counts no file git ignores and names the second reason for exit 2.

**Decision — the hash-roots gate.** It imports `git_scope`. `parse_tracked_paths` returns the first element of `parse_stage_entries`; `_SUBMODULE_MODE` and the `subprocess` import go. `main()` runs `run_git` with the stage arguments from `verify_slice.REPO_ROOT`; a `RuntimeError` is printed on stderr with the gate's prefix and returns 2 — the messages keep git's own error text. Its docstring gains one sentence: the three variables are not handed to git, so an inherited one cannot point the gate at another repository or index.

**Decision — tests.** Shapes as today: scripts loaded with `importlib`, cases `async def`, machine values only, temporary repositories built with `git init -q -b main` and `git add`, isolation set before the first git command of a case, and before the first call of a gate in the cases that let a gate ask git on the real repository: `HOME` and `XDG_CONFIG_HOME` at an empty directory, the two git configuration variables at the null device, and removed from the environment — the environment-injected configuration, that is `GIT_CONFIG_COUNT` with its `GIT_CONFIG_KEY_*` and `GIT_CONFIG_VALUE_*` entries and `GIT_TEMPLATE_DIR`, which the ledger's row of T43 registered as part of this slice, and `GIT_CONFIG_PARAMETERS`, the carrier of `git -c` entries, which that row does not name; six names that would point a case's git at another repository or keep it from writing — `GIT_DIR`, `GIT_INDEX_FILE`, `GIT_WORK_TREE`, `GIT_OBJECT_DIRECTORY`, `GIT_COMMON_DIR` and `GIT_QUARANTINE_PATH`; and `GIT_ATTR_SOURCE`, which makes `git add` fail in a repository without a commit. `GIT_CONFIG_PARAMETERS`, the three last of the six and the isolation of the real-repository cases were added after the second and the third review, `GIT_ATTR_SOURCE` after the fourth (§7). Two kinds of name are not removed: values git itself rejects or cannot start under, and git's self-test knobs, `GIT_TEST_*` — `GIT_TEST_ASSUME_DIFFERENT_OWNER=1` turns twenty-five cases red, and no environment outside git's own test suite sets them. The fourth review scanned the 183 `GIT_*` names the git 2.56.1 binary knows, 417 value sets; 38 were red — 31 that git rejects, 2 under which git cannot start, 4 for `GIT_ATTR_SOURCE` and 1 self-test knob — so that, with `GIT_ATTR_SOURCE` now removed, the sets that stay red are of those two kinds. The one case that asserts git's English error sets `LC_ALL=C`, git translating its messages where a Chinese locale is installed. The failure branches replace `subprocess.run` of the module that owns it — `git_scope` — so each gate is tested through the shared path it really takes. The environment cases set the hostile variable in the process environment with `monkeypatch.setenv`: on the real repository for the document gate and the hash-roots gate, which compare with the clean result; on a temporary repository for the module's own case and the todo gate's, which hold an ignored file.

---

## §2 Implementation checklist

### §2.1 `scripts/git_scope.py` (new) — §1

- Module docstring in Chinese: what it is for, who consumes it, that it never decides an exit code.
- The two constants for the git arguments, the constant for the three names, the constant for the gitlink mode.
- The seven functions with Chinese Google-style docstrings (`Args`, `Returns`, `Raises` where they apply).

### §2.2 `scripts/check_doc_counts.py` — §1

- Import of `git_scope` (with the `sys.path` idiom); the four deletions; the walk prune; the rewritten docstring passage. Nothing else changes: the count checks, the wording rules, the name lists, `main()`'s exit path.

### §2.3 `scripts/todo_freeze_check.py` — §1

- Import of `git_scope`; the filtered `_iter_docs()`; `main()` computing the listing once and handling `RuntimeError`; `_report` taking the document count; the docstring.

### §2.4 `scripts/check_hash_roots.py` — §1

- Import of `git_scope`; `parse_tracked_paths` through `parse_stage_entries`; `main()` through `run_git`; the two deletions; the docstring sentence.

### §2.5 Tests — §3

- `backend/src/tests/unit/test_git_scope.py` (new): twelve cases.
- `backend/src/tests/unit/test_todo_freeze_check.py` (new): ten cases.
- `backend/src/tests/unit/test_check_doc_counts.py`: the two cases of the moved functions go to the new file; seven cases are added.
- `backend/src/tests/unit/test_check_hash_roots.py`: the two failure cases are re-pointed; one case is added.

### §2.6 Docs

- `docs/plans/doc-counts-ignored-scope.md`: the two sentences its fourth review named (§1's `ls-files` paragraph and §5's fourth risk) take the corrected wording of the exception. Nothing else in that book changes.

---

## §3 Tests

### §3.1 Targeted command (the implementer runs this, `cd backend && pixi run lint` and `pixi run typecheck` — nothing else)

```bash
cd backend && TMPDIR=/dev/shm/aac-tmp pixi run pytest \
  src/tests/unit/test_git_scope.py \
  src/tests/unit/test_todo_freeze_check.py \
  src/tests/unit/test_check_doc_counts.py \
  src/tests/unit/test_check_hash_roots.py -q --asyncio-mode=auto
```

Expected for the implementer: exit 1, `2 failed, 44 passed` — forty-six cases in the four files at the delivery (the first review added one, §7, so the command now reports forty-seven). The two failures are the two hash-roots cases that run the gate on the real repository, `test_repository_hashes_every_tracked_file_and_nothing_else` and `test_main_passes_under_inherited_index_and_git_dir`: both report the new, not yet tracked files as hashed but untracked, and both pass once the main agent adds them to git. (The first version of this line promised one failure, having forgotten that the second case also runs the real gate — it cited the T40 lesson about over-promised results and repeated it in the same sentence.)

### §3.2 Cases

"Phrase" below is the forbidden bare storage-engine name, written to a file on its first line as a join of two literals. "Isolated" means the environment §1 describes: `HOME` and `XDG_CONFIG_HOME` at an empty directory, the two git configuration variables at the null device, the environment-injected configuration — `GIT_CONFIG_COUNT` with its entries, `GIT_CONFIG_PARAMETERS` — the template directory, the six locating variables and `GIT_ATTR_SOURCE` removed; set before the first git command of a case, and before the first call of a gate in a case that lets a gate ask git on the real repository.

**`test_git_scope.py`** — the module is loaded as `git_scope_under_test`; a temporary repository is created under `tmp_path / "repo"`.

| Case | Arrangement | Expected |
|---|---|---|
| `test_git_environment_drops_the_three_git_variables_and_keeps_the_rest` | a mapping with `PATH`, `HOME` and the three names | a new mapping equal to `{"PATH": …, "HOME": …}`, not the source object; the source unchanged |
| `test_git_environment_defaults_to_the_process_environment` | `GIT_WORK_TREE` and one probe name set in the process environment | the result has the probe name and not `GIT_WORK_TREE` |
| `test_run_git_returns_decoded_stdout_from_the_given_root` | a repository holding a tracked file whose name is not ASCII; the working directory is not the repository | the stage listing, run with `root` at the repository, contains that name |
| `test_run_git_ignores_inherited_git_dir_index_and_work_tree` | two repositories A and B with different tracked files; the three names set in the process environment with `monkeypatch.setenv`, all pointing at B; `run_git` called with `root` = A | A's file is in the stage listing and B's is not |
| `test_run_git_raises_with_gits_stderr_when_git_fails` | `root` is a directory that is not a repository | `RuntimeError`; its message contains git's "not a git repository" |
| `test_run_git_raises_when_git_cannot_run` | `subprocess.run` of the module replaced by one raising `FileNotFoundError` | `RuntimeError`; its message contains "No such file or directory" |
| `test_parse_ignored_entries_splits_directories_and_files` | the output `"a/b/\0c/d\0\0"` | `({"a/b/"}, {"c/d"})` as two frozensets |
| `test_parse_stage_entries_separates_regular_files_from_gitlinks` | three entries in this order: the docker entry (mode `100755`), the gitlink, the backend entry (mode `100644`) | `(["backend/pixi.toml", "docker/wechat-gui/entrypoint.sh"], {"models/Qwen3-ASR-0.6B"})` — sorted, not in the file's order |
| `test_parse_stage_entries_deduplicates_conflict_stages` | one path at stages 1 and 2 | `(["src/a.py"], set())` |
| `test_drop_ignored_files_keeps_lookalike_paths` | the T40 case, unchanged | the T40 result |
| `test_ignored_entries_asks_git_for_the_given_root` | `.gitignore` holds `scratch/` and `notes.local.md`; `scratch/x.md`, `notes.local.md` and `README.md` exist; only `README.md` is tracked | `({"scratch/"}, {"notes.local.md"})` as two frozensets |
| `test_gitlink_paths_lists_the_index_gitlinks` | a nested repository with one commit, registered with `update-index --add --cacheinfo 160000,<sha>,vendor/lib` | `{"vendor/lib"}` |

**`test_check_doc_counts.py`** — the seven cases that remain keep their arrangements and expected values, except that the real-repository case isolates first (§1); `test_main_exits_two_when_git_fails` and `test_main_exits_two_when_git_is_missing` replace `subprocess.run` of the module's `git_scope` instead of the gate's own. Added:

| Case | Arrangement | Expected |
|---|---|---|
| `test_gitlink_path_is_not_scanned` | isolated; a nested repository `vendor/lib` whose `.gitignore` ignores `junk/` and which holds `junk/y.md` with the phrase, with one commit, registered as a gitlink; `draft.md` untracked with the phrase | the reduced problems are `[("draft.md", 1)]`; `_wording_files()`, as relative POSIX paths, is `["draft.md"]` |
| `test_gitlink_path_without_a_git_directory_is_not_scanned` | isolated; `vendor/lib/note.md` with the phrase; `vendor/lib` is no repository; registered as a gitlink | no problem; `_wording_files()` is `[]` |
| `test_untracked_nested_repository_is_scanned_unless_its_path_is_ignored` | isolated; a nested repository `vendor/tool` (made with `git init`, no gitlink) holding `notes.md` with the phrase; first with an empty `.gitignore`, then with `vendor/` ignored | first `[("vendor/tool/notes.md", 1)]`; then `[]` |
| `test_directory_named_like_a_gitlink_elsewhere_is_still_scanned` | isolated; gitlink `vendor/lib` as in the first case; `tools/lib/keep.md` untracked with the phrase | the reduced problems are `[("tools/lib/keep.md", 1)]` |
| `test_scope_cannot_be_judged_when_the_gitlink_listing_fails` | `run_git` of the module's `git_scope` replaced by one that raises `RuntimeError` for the stage arguments and returns an empty string otherwise | `main() == 2` |
| `test_scope_cannot_be_judged_when_the_ignored_listing_fails` | `run_git` of the module's `git_scope` replaced by one that raises `RuntimeError` for the ignored arguments and returns an empty string otherwise | `main() == 2` |
| `test_scan_scope_is_unchanged_under_inherited_work_tree` | isolated; the real repository; the clean list of `_wording_files()` taken first; then `GIT_WORK_TREE` set at `<repo>/backend` in the process environment | the list equals the clean one |

**`test_todo_freeze_check.py`** (new) — the module is loaded as `todo_freeze_check_under_test`; `_use_repo` isolates the environment as above and points `REPO_ROOT`, `DOCS_ROOT` and `BASELINE_PATH` at a temporary repository; a helper writes a baseline file.

| Case | Arrangement | Expected |
|---|---|---|
| `test_counts_each_marker_occurrence_per_file` | `docs/a.md` holds two markers on one line; `docs/clean.md` holds none | `{"docs/a.md": 2}` |
| `test_ignored_file_is_not_counted` | `.gitignore` holds `docs/evidence/`; `docs/evidence/x.md` holds a marker | `{}` |
| `test_untracked_file_that_is_not_ignored_is_counted` | `.gitignore` empty; `docs/draft.md` untracked with a marker | `{"docs/draft.md": 1}` |
| `test_tracked_file_matching_an_ignore_pattern_is_counted` | `.gitignore` holds `*.local.md`; `docs/notes.local.md` added with `git add -f` | `{"docs/notes.local.md": 1}` |
| `test_enforce_exits_one_on_regression_and_names_the_file` | baseline empty; `docs/a.md` with a marker | `main(["--enforce"]) == 1`; the path is on stderr |
| `test_enforce_passes_at_baseline` | baseline equal to the counts | `main(["--enforce"]) == 0` |
| `test_enforce_exits_two_when_git_fails` | `subprocess.run` of the module's `git_scope` replaced by one returning code 128 with a git error on stderr; baseline equal to the counts | `main(["--enforce"]) == 2`; git's error is on stderr |
| `test_report_counts_only_files_that_are_counted` | one ignored and two counted documents; report mode | stdout holds `文档 2 份` |
| `test_ignored_file_stays_uncounted_under_an_inherited_work_tree` | isolated; `.gitignore` holds `docs/evidence/`; `docs/evidence/x.md` and `docs/a.md` each hold a marker; a subdirectory `sub/` exists; `GIT_WORK_TREE` set at `<repo>/sub` in the process environment | `{"docs/a.md": 1}` — the ignored document is not counted although git, so pointed, lists no ignored entry |
| `test_repository_gate_passes` | isolated; the real repository, nothing replaced | `main(["--enforce"]) == 0` |

**`test_check_hash_roots.py`** — the two failure cases replace `subprocess.run` of the module's `git_scope`; their assertions do not change. The file gains an isolation helper of its own, which the added case calls before it builds a repository and the real-repository case before it runs the gate. Added:

| Case | Arrangement | Expected |
|---|---|---|
| `test_main_passes_under_inherited_index_and_git_dir` | isolated before its first git command; the gate runs on the real repository; `GIT_INDEX_FILE` set at an empty temporary file in the process environment, the gate run, the variable removed; then `GIT_DIR` set at the `.git` of an initialised, empty temporary repository, run, removed | `main([]) == 0` under each |

### §3.3 Mutation matrix (one row per clause of §1; listed before the implementation; observed by the main agent with a local executor, then reverted)

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | the three names are dropped | `git_scope`: the constant of names is empty | the first and second `git_environment` cases; `test_run_git_ignores_inherited_git_dir_index_and_work_tree`; the environment case of each of the three gates |
| 2 | nothing else is dropped | `git_scope`: `PATH` dropped as well | the first `git_environment` case |
| 3 | the result is a copy | `git_scope`: the source object returned when one is given | the first `git_environment` case |
| 4 | the environment is handed to git | `git_scope`: `run_git` without `env=` | the inherited-variables case of `run_git`; the environment case of each gate |
| 5 | a failing git is an error | `git_scope`: the return code not looked at | its failing-git case; the failing-git case of each gate — the missing-git cases take the other branch and stay green |
| 6 | a git that cannot run is an error | `git_scope`: `OSError` caught, empty string returned | `test_run_git_raises_when_git_cannot_run`; the missing-git cases of the document gate and of the hash-roots gate |
| 7 | git runs from the root | `git_scope`: `run_git` without `cwd=` | its case, the inherited-variables case and the two helper cases — and every other case that runs real git and does not expect a failure, twenty-one more (the one exception is `test_run_git_raises_with_gits_stderr_when_git_fails`, which wants that failure): without the working directory git runs in pytest's scratch directory, which is no repository |
| 8 | git's stderr travels | `git_scope`: the failure message without the stderr | `test_run_git_raises_with_gits_stderr_when_git_fails`; the failure case of each gate |
| 9 | directory entries keep their slash | `git_scope`: `parse_ignored_entries` tests `not entry.endswith("/")` | its case; the ignored-directory and nested-repository cases of the document gate; the ignored-file and report-count cases of the todo gate and its work-tree case; `test_ignored_entries_asks_git_for_the_given_root` |
| 10 | a gitlink is a gitlink | `git_scope`: `parse_stage_entries` treats mode `160000` as a regular file and the others as gitlinks | both `parse_stage_entries` cases and `test_gitlink_paths_lists_the_index_gitlinks`; the three gitlink cases of the document gate; `test_parse_tracked_paths_drops_submodule_pointers` and `test_parse_tracked_paths_deduplicates_conflict_stages`; the environment case and the real-repository case of the hash-roots gate |
| 11 | conflict stages are one path | `git_scope`: `parse_stage_entries` without the set | `test_parse_stage_entries_deduplicates_conflict_stages`; `test_parse_tracked_paths_deduplicates_conflict_stages` |
| 12 | regular files come sorted | `git_scope`: `parse_stage_entries` returns the list unsorted and in file order | `test_parse_stage_entries_separates_regular_files_from_gitlinks` (its arrangement prints the docker entry first; see the note below) |
| 13 | ignored means untracked and ignored | `git_scope`: `ignored_entries` with `--cached` instead of `--others` | the ignored-file, tracked-pattern, ignored-directory and nested-repository cases of the document gate; the ignored-file, tracked-pattern and report-count cases of the todo gate and its work-tree case; `test_ignored_entries_asks_git_for_the_given_root` |
| 14 | ignored means ignored | `git_scope`: `ignored_entries` without `--ignored` | the ignored-file, untracked-not-ignored, tracked-pattern, ignored-directory, first gitlink, nested-repository and lookalike-directory cases of the document gate; the per-file count, the untracked and the regression cases of the todo gate, its report-count and work-tree cases; `test_ignored_entries_asks_git_for_the_given_root`; and `test_scope_cannot_be_judged_when_the_ignored_listing_fails`, whose replacement keys on the argument the mutant removes |
| 15 | the standard excludes apply | `git_scope`: `ignored_entries` without `--exclude-standard` | every case of the document gate and of the todo gate that runs real git — ten and nine — and `test_ignored_entries_asks_git_for_the_given_root`: git exits 128 for any repository (`ls-files --ignored needs some exclude pattern`) |
| 16 | gitlinks, not files | `git_scope`: `gitlink_paths` returns the regular files | `test_gitlink_paths_lists_the_index_gitlinks`; the three gitlink cases of the document gate |
| 17 | directories drop what lies beneath | `git_scope`: `drop_ignored_files` without the prefix branch | `test_drop_ignored_files_keeps_lookalike_paths`; the ignored-directory and nested-repository cases of the document gate; the ignored-file and report-count cases of the todo gate and its work-tree case |
| 18 | files drop themselves | `git_scope`: `drop_ignored_files` without the file-set branch | `test_drop_ignored_files_keeps_lookalike_paths`; the ignored-file and tracked-pattern cases of the document gate |
| 19 | the prefix keeps its slash | `git_scope`: `prefix.rstrip("/")` | `test_drop_ignored_files_keeps_lookalike_paths` |
| 20 | the document gate drops ignored files | `check_doc_counts`: `_wording_files` returns `sorted(files)` | the ignored-file, tracked-pattern, ignored-directory and nested-repository cases; and `test_scope_cannot_be_judged_when_the_ignored_listing_fails`, whose failing call the mutant removes |
| 21 | the walk stays out of gitlinks | `check_doc_counts`: the gitlink test removed from the `dirnames` filter | the three gitlink cases |
| 22 | and out of nothing else with a `.git` | `check_doc_counts`: the filter also drops every directory that holds a `.git` | `test_untracked_nested_repository_is_scanned_unless_its_path_is_ignored` |
| 23 | by whole path | `check_doc_counts`: the filter compares the last path component only | `test_directory_named_like_a_gitlink_elsewhere_is_still_scanned` |
| 24 | a failed gitlink listing is a failed scope | `check_doc_counts`: the `RuntimeError` of the gitlink call caught, the walk run without gitlinks | `test_scope_cannot_be_judged_when_the_gitlink_listing_fails` |
| 25 | exit 2, not 1 | `check_doc_counts`: the scope branch returns 1 | its four failure cases — the gitlink-listing case, the ignored-listing case, the failing-git case and the missing-git case |
| 26 | the failure is reported on stderr | `check_doc_counts`: the message printed to stdout | `test_main_exits_two_when_git_fails` |
| 27 | the todo gate counts no ignored file | `todo_freeze_check`: `_iter_docs` without the filter | the ignored-file and report-count cases and the work-tree case of the todo gate; and its failing-git case, which no longer reaches git |
| 28 | and still counts the others | `todo_freeze_check`: the listing filtered to tracked files only | the per-file count, the untracked and the regression cases of the todo gate, its report-count and work-tree cases |
| 29 | a failed git is a failed scope | `todo_freeze_check`: `RuntimeError` caught, `0` returned | `test_enforce_exits_two_when_git_fails` |
| 30 | exit 2, not 1 | `todo_freeze_check`: the scope branch returns 1 | `test_enforce_exits_two_when_git_fails` |
| 31 | the report counts what it counts | `todo_freeze_check`: the report's count taken from a new unfiltered listing | `test_report_counts_only_files_that_are_counted` |
| 32 | the hash-roots gate fails closed | `check_hash_roots`: `main` lets the `RuntimeError` propagate | its two failure cases |
| 33 | with git's error | `check_hash_roots`: the failure printed without the exception's text | the two failure cases of the hash-roots gate — the missing-git case asserts git's text as well |
| 34 | the kept list keeps its order | `git_scope`: `drop_ignored_files` returns the kept list reversed | `test_drop_ignored_files_keeps_lookalike_paths` |
| 35 | the ignored listing comes from git | `git_scope`: `ignored_entries` parses an empty output and asks no git | `test_ignored_entries_asks_git_for_the_given_root`; the ignored-file, tracked-pattern, ignored-directory and nested-repository cases of the document gate; the ignored-file and report-count cases of the todo gate, its work-tree case and its failing-git case, which no longer reaches git; `test_scope_cannot_be_judged_when_the_ignored_listing_fails` |
| 36 | a failed ignored listing is a failed scope | `git_scope`: `ignored_entries` catches the `RuntimeError` and drops everything | `test_scope_cannot_be_judged_when_the_ignored_listing_fails`; the failing-git case of the todo gate |

Control that is not a row: `ignored_entries` without `--directory`. It is green for every case of the three gates — the same files are dropped through a longer output — and red for one case of the module, `test_ignored_entries_asks_git_for_the_given_root`, which asserts the listing's shape: git then prints `scratch/x.md` instead of `scratch/`. That case is what keeps `--directory` in the arguments; it is not counted as a row because the gates' verdicts do not depend on it.

Note on row 12: the case's arrangement prints the `docker/` entry before the `backend/` entry, so that an unsorted return in the file's order differs from the sorted one.

Observed, by the main agent with a local executor, on the tree of `3639889`: thirty-six rows, each red on the cases the column names and on no others, and the control as described above; every row restored to the state it found. The column was corrected four times. The first run contradicted nine rows. Row 3 saw the module's inherited-variables case fail and row 4 saw it stay green: the case then injected the three names through the argument of `run_git`, which the mutant of row 3 honoured and that of row 4 ignored — it could pin row 4 only after its arrangement was changed (§7); row 7 named one case where twenty-five fail; row 10 missed the two conflict-stage cases; row 14 counted the todo gate's ignored-file case, which stays green because git, asked without `--ignored`, collapses the all-ignored directory and so drops the file anyway, and missed three collateral failures; rows 9, 17 and 20 missed the nested-repository case, whose second phase relies on a directory entry; and the executor's sets of rows 9 and 18 — the column had not named it — counted the todo gate's tracked-pattern case, whose file is tracked and therefore never in the ignored listing; it belongs to row 13. The first review contradicted ten more: in eight — rows 9 and 10 a second time, and rows 15, 16, 21, 27, 28 and 33 — the executor's set was right and the column was rewritten from it; in two, rows 12 and 22, the executor had been running a mutation other than the one the column describes, and was changed to it. The third run contradicted row 36, whose mutant drops everything only when git fails, and added one collateral failure to each of rows 14 and 20 — the new case. The second review found row 25 one case short — the gitlink-listing case fails under it as well — and three counts of this paragraph wrong; the third review found the first count short by two rows and a phrase of the record below imprecise. Rows 34–36 were added after the first review, which found three clauses of the T40 matrix without a successor here (§5).

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1, after the new files are added to git | exit 0, 47 passed |
| The gates on a clean checkout | `cd backend && pixi run docs-truth`; `pixi run doc-counts`; `pixi run hash-roots` | all exit 0; the counts are those before the slice plus the four files it adds — this book, the module and the two new test files: the document gate scans 873 files (869 plus the four), the todo gate counts 44 documents and 7 hits (43 plus this book), the hash-roots gate compares 893 files (889 plus the four) |
| The gates under a hostile environment | each of the three gates with `GIT_INDEX_FILE` at an empty file, with `GIT_DIR` at another repository's `.git`, with `GIT_WORK_TREE` at `<repo>/backend` | all exit 0 in every combination, with the same counts |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` (after the assertion baseline refresh) | exit 0 |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | clean |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0 |
| Mutations | §3.3 | every row red for the stated reason |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice gate-scripts-git-scope` | 8/8 PASS on the final tree |

Acceptance narrative for the LEDGER: "Three gate scripts ask git for their scope through one module. It hands git a copy of the environment without the three variables that would point it at another repository, index or work tree; it reads the untracked entries that are ignored and the gitlink paths of the index. The document gate drops the ignored entries, as since T40, and its walk no longer enters a gitlink path — an initialized submodule included; an untracked nested repository is scanned only while the repository's ignore rules do not match its path. The todo gate counts no ignored document. Every gate exits 2 when git cannot be run or fails. Thirty-six mutants each turn the case of their clause red."

---

## §5 Risks and mitigations

1. **The todo gate now needs git.** `check_hash_roots.py` has needed it in the same `gates` chain since it exists, so the chain gains no requirement; outside a worktree the gate says why and exits 2.
2. **Submodule content is no longer scanned by the document gate.** That is the decision; the four model directories are empty here and in CI, so the scanned set does not change today. On the machine that has the submodules initialized, their files were never the repository's own text.
3. **One more git call per scan of the document gate** (`_wording_files()` runs twice per invocation): a few milliseconds each, measured in T40.
4. **`gitlink_paths` prunes by path.** A directory that merely carries the same last name as a gitlink elsewhere is not pruned — row 23 pins it; a gitlink path is pruned whether or not it holds a `.git`.
5. **The moved functions change the anchors of the T40 matrix.** The main agent's T40 executor no longer runs, except its rows 9 and 13, which never touched the moved functions. Every clause it pinned is pinned here: its rows 1–6 are rows 20 and 27, 14, 13, 17, 18 and 19 of this matrix; its rows 7–9 are rows 6, 5 and 25; its row 10 and its row 17 — a failure that drops everything — are row 36, and its row 11 — a listing that never asks git — is row 35, both added after the first review; its rows 12–14 are rows 9, 26 and 15; its row 15 — the order of the kept list — is row 34, added after the first review; its row 16 is row 8.
6. **The environment cases run the real gates**: the document gate's listing once clean and once under the variable, the hash-roots gate twice under a variable — it hashes every tracked file per run, about one second each on this machine. The todo gate's case runs on a temporary repository, because the real `docs/` holds no ignored Markdown file and nothing there could fail.
7. **A nested repository in a temporary repository needs a commit** before it can be registered as a gitlink; the cases make one with an explicit identity, as the T40 probes did.
8. **A prefix can reach a whole directory.** With `--directory`, git lists a directory together with the ignored directory beneath it when the directory holds nothing but ignored content (§0.2) — the prefix `docs/` then drops everything beneath it. It cannot touch a tracked file: git lists a directory only when nothing tracked is in it, and lists the ignored entries individually as soon as one is (measured).

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git command on the repository — no status, diff, stash, add, commit. The tests run `git init`, `git add` and `git update-index` inside pytest's temporary directories: that is the contract of the code under test, not the implementer's git.
- **1.4**: every new test is `async def`; no sleep.
- **15.x**: Chinese Google-style docstrings; no metadata in comments; read the whole docstring before editing it; no mechanical replacement.
- The forbidden phrase is written nowhere under the repository — not in a test, a comment or a docstring; the tests build it from two literals. Neither is any line that holds both `MySQL` and the word for authority without `SeekDB` or 「协议」 on it, nor any of the four unfinished-marker words that the todo gate counts.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `gates`, `red-probe --gate`, `docs-truth`, `doc-counts`, `hash-roots`, or any gate other than the named commands — the main agent does that.
- **Whitelist (edit only these)**: `scripts/git_scope.py` (new), `scripts/check_doc_counts.py`, `scripts/todo_freeze_check.py`, `scripts/check_hash_roots.py`, `backend/src/tests/unit/test_git_scope.py` (new), `backend/src/tests/unit/test_todo_freeze_check.py` (new), `backend/src/tests/unit/test_check_doc_counts.py`, `backend/src/tests/unit/test_check_hash_roots.py`.
- **Out of scope**: everything else — in particular `scripts/verify_slice.py`, the other gate scripts, `docs/` (the main agent edits the T40 book's two sentences), `scripts/.assertion_baseline.json`, `scripts/.todo_baseline.json`.

---

## §7 Review record

### Main-agent review before Oracle (on the implementer's delivery)

The implementer reported four points; each was judged against the code before any gate ran. The main agent's own first matrix run found more — in the book's design and in its expected sets.

| Point | What it was | Disposition |
|---|---|---|
| implementer 1 | The prompt's detail for the module's eleventh case contradicted itself — an ignore file holding only `scratch/` cannot make `notes.local.md` ignored — while the book's words said "an ignored `notes.local.md`". The implementer followed the book and probed the result | The book's arrangement made precise (§3.2); the prompt was wrong |
| implementer 2 | The book promised the implementer `1 failed, 45 passed`; the new hash-roots environment case also runs the real gate and fails on the same ground, so `2 failed, 44 passed` is the only result reachable before the main agent adds the files | The book corrected (§3.1); the missed count was the main agent's oversight |
| implementer 3 | The book's §1 said "Six public functions" above seven signatures | Corrected |
| implementer 4 | The implementer reported that the book's line anchors were off by a few lines | Checked after the first review: §0.2's numbers match `ebebae5` in more than twenty places, and the few that were off belonged to the prompt. The book's were right; the first version of this row said the opposite |
| main agent 1 | **The environment argument of `run_git` and of the two helpers had no caller and could not be tested.** Matrix row 4 — `run_git` without `env=` — left the module's inherited-variables case green: the case injected the hostile variables through that very argument, and the mutant was to ignore it. | The argument removed from the three functions; the case sets the variables in the process environment instead (§1, §3.2). Row 4 now fails that case. `git_environment` keeps its argument — its case is a pure one |
| main agent 2 | Nine expected sets of §3.3 were wrong at the first run; the paragraph below the matrix lists them | Corrected from the observation; each contradiction was traced to git's behaviour and, where that behaviour was new, measured with a probe (§0.2) |
| main agent 3 | The control row was described as staying green; it turns red for the module's raw-listing case — which is what keeps `--directory` in the arguments | Rewritten below the matrix |
| main agent 4 | The local executor filed failures by case name alone; two test files hold cases of the same name, so four rows reported phantom failures of the hash-roots gate | The executor files by file and name; the second run matched every row |

Verified after these corrections, on `90af53f`: the targeted command 46 passed; lint and typecheck clean; the matrix as it stood after them; the three gates under the four environments of §4.

### Oracle review 1 (on `5ae2fea`, 2026-12-07)

**FAIL — 0 P0, 0 P1, 2 P2, 4 P3.** The three decisions hold in behaviour: nine environments per gate, and every gate red once the stripping is removed. The findings and what was done about them:

| Finding | What it was | Disposition |
|---|---|---|
| P2-1 | The hash-roots environment case built a repository without the isolation set; a `GIT_CONFIG_GLOBAL` holding `commit.gpgsign = true` turned it falsely red | Isolated before its `git init` by a helper of its own; the `add` and the `commit` removed — the case needs only the other repository's `.git` to exist |
| P2-2 | The ledger's row of T43 promises to clear the tests' sensitivity to `GIT_CONFIG_COUNT` entries and `GIT_TEMPLATE_DIR`; the book named only the two null-device variables, and the cases cleared nothing else — the review measured six cases falsely red under a signed-commit injection or a failing template hook, five under an injected exclude file | The three `_use_repo` helpers and the new hash-roots helper remove those names; §1 and §3.2 say so. Measured afterwards: 47 passed under the signed-commit injection and under the failing hook |
| P3-1 | Eight rows of §3.3 named sets the observation contradicted, and the executor's rows 12 and 22 ran mutations other than the ones the column describes | The column rewritten from the executor for the eight; the executor changed to the column's mutations for rows 12 and 22, and the column now states their smaller sets |
| P3-2 | Three clauses of the T40 matrix had no successor here: a listing that drops everything on failure, one that never asks git, and the order of the kept list — the last had a test but no row | Rows 36, 35 and 34 added; the first needed a case that fails only the ignored listing, the fourteenth case of the document gate; §5 states the mapping |
| P3-3 | Four sentences of the book were untrue: five added cases for six, 43 documents for 44, one added hashed file for four, and the fourth implementer point recorded the wrong way round | Each corrected in place |
| P3-4 | `_iter_docs` promised a `RuntimeError` it cannot raise when `docs/` is missing and had no `Returns`; `count_markers` had no `Raises`; the module's docstring counted two questions where the gates ask three | Each docstring completed or made conditional |

Verified after this round: the targeted command 47 passed — also under the two injections of P2-2; lint and typecheck clean; the matrix as the paragraph below it records.

### Oracle review 2 (on `31285fa`, 2026-12-07)

**PASS — 0 P0, 0 P1, 0 P2, 3 P3.** The six findings of the first round were found closed and not softened: four injections at 47 passed each, the matrix of 36 rows and the control re-run on the tree with the archived sets, the three docstrings true sentence by sentence. R3(a) allowed the tree to be released as it stood. The three findings and what was done about them:

| Finding | What it was | Disposition |
|---|---|---|
| P3-1 | Row 25 of §3.3 named three failure cases; four fail under its mutant — the gitlink-listing case as well | The column says four |
| P3-2 | Three counts of the paragraph below the matrix were wrong: five rows for six, "eight more" for ten, and two collateral failures of row 20 for one | Corrected; the count of the main-agent row above follows |
| P3-3 | `GIT_CONFIG_PARAMETERS` — the carrier of `git -c` entries — was not removed by the four helpers, although the docstrings and §1 spoke of the injected configuration in general: five cases falsely red under a signed-commit injection, sixteen under an injected exclude file. The review named a neighbour it did not count: the git commands of a case inherit the three locating variables, so a `GIT_INDEX_FILE` that exists nowhere turned eight cases falsely red | Both fixed rather than narrowed in wording: the four helpers remove `GIT_CONFIG_PARAMETERS` and the three locating variables, and §1, §3.2 and the docstrings name them. Measured afterwards: 47 passed under each of the three injections |

Verified after this round: the targeted command 47 passed — clean, under `GIT_CONFIG_PARAMETERS` set to `'commit.gpgsign=true'`, set to an exclude file, and under a `GIT_INDEX_FILE` that exists nowhere; lint and typecheck clean; the matrix as the paragraph below it records.

### Oracle review 3 (on `2314a87`, 2026-12-07)

**PASS — 0 P0, 0 P1, 0 P2, 2 P3**, with R3(a) allowing the tree as it stood. Both were fixed rather than narrowed in wording:

| Finding | What it was | Disposition |
|---|---|---|
| P3-1 | Three more carriers of the same kind were not removed: `GIT_OBJECT_DIRECTORY` and `GIT_COMMON_DIR` turned twenty-six cases falsely red when they pointed nowhere, `GIT_QUARANTINE_PATH` twenty-two; pointed at an existing repository, the first two let the cases pass while their temporary repositories wrote into it. And one case asserts git's English error, which git translates under a Chinese locale | The three names added to the four helpers; that case sets `LC_ALL=C`. The four cases that run a gate on the real repository isolate as well — they inherited the machine's environment through the gate's own git call, which removes the three names of T43 and no others. In two files the isolation is split into an environment-only helper, which a case that builds no repository can call; §1 and §3.2 say so, and each helper's docstring names what it removes instead of claiming completeness. Measured afterwards by the main agent: 47 passed in eight environments — clean, under each of the three stale variables, under `GIT_CONFIG_PARAMETERS` twice, under a `GIT_INDEX_FILE` that exists nowhere, and under `LC_ALL=zh_CN.UTF-8` |
| P3-2 | Two counts of the book were short by two rows — the first run contradicted eight rows, not six: row 7 and row 10 were missing — and a phrase of the record of the second review named the injection loosely | Corrected |

Verified after this round: the targeted command 47 passed under eight environments; lint and typecheck clean; the matrix as the paragraph below it records.

### Oracle review 4 (on `8bc4ff1`, 2026-12-07)

**PASS — 0 P0, 0 P1, 0 P2, 3 P3**, with R3(a) allowing the tree as it stood. The review scanned the environment systematically — the 183 `GIT_*` names the git 2.56.1 binary knows, 417 value sets — and found one carrier left; all three findings were fixed:

| Finding | What it was | Disposition |
|---|---|---|
| P3-1 | `GIT_ATTR_SOURCE` was not removed: any value, the empty one included, makes `git add` fail in a repository without a commit, so the eleven cases that run a real `git add` turned falsely red. The same scan named git's self-test knobs — `GIT_TEST_ASSUME_DIFFERENT_OWNER=1` turns twenty-five cases red — which no environment outside git's own test suite sets | `GIT_ATTR_SOURCE` added to the four helpers and named everywhere the list is; §1 states that the self-test knobs are not removed and why, and gives the scan's counts |
| P3-2 | Three counts of the book: the first run contradicted nine rows, not eight — row 3 saw the inherited-variables case fail under the arrangement it had then, the same case and cause as row 4; and the record of the third review said nine environments in one cell and eight in the next, the main agent's own run having been eight | Corrected: nine rows; eight environments, named |
| P3-3 | A phrase of the third round was too broad — "the cases that run a gate on the real repository": six more cases call a gate's entry on the real repository with git replaced, and do not isolate, which harms nothing | The phrase is "the cases that let a gate ask git on the real repository", in §1, §3.2 and the two module docstrings |

The review noted that this machine's shell carries `LANGUAGE=en_US:en`, which overrides `LC_ALL` for git's messages unless the locale is `C`: the main agent's Chinese-locale run of the third round may therefore have met English messages. The case's `LC_ALL=C` holds either way — the review ran it green under three effective forms of the Chinese locale — and this round's run set `LANGUAGE` as well.

Verified after this round: the targeted command 47 passed — clean, under `GIT_ATTR_SOURCE=HEAD`, under a Chinese locale with `LANGUAGE` set, and under injections of the earlier rounds; lint and typecheck clean; the matrix as the paragraph below it records.

### Oracle review 5 (on `79928ff`, 2026-12-07)

**PASS — 0 P0, 0 P1, 0 P2, 2 P3.** The review scanned the environment again — the same 183 names and 417 value sets, 34 red and 383 green: the four sets of `GIT_ATTR_SOURCE` had turned green, and every other red set failed the same cases as before, all of the two kinds §1 names. The targeted command passed 47 under every environment the review tried, `GIT_ATTR_SOURCE` at five values among them, the empty one included. Both findings were wording of this book, and were corrected:

| Finding | What it was | Disposition |
|---|---|---|
| P3-1 | §1 counted four cases that let a gate ask git on the real repository; there are five — the environment case of the hash-roots gate calls the gate on the real repository twice after it isolates | The count removed |
| P3-2 | The record of the fourth review said that `GIT_ATTR_SOURCE` fails `git add` under any value that is not empty; the empty value fails it as well | "Any value, the empty one included" |

No finding of this round touches code; the code tree of the fourth and the fifth review is `3639889`.

### Oracle review 6 (on `f1984c3`, 2026-12-07; documents only)

**PASS — 0 P0, 0 P1, 0 P2, 3 P3**, the scope of a next round "none". The review read the two phrases of the fifth round and the ledger commit, and found the commit within what R3(b) allows. Its three findings were wording of the ledger's slice record — a direction reversed, the count of rounds that re-ran the matrix, the number of docstrings one commit had touched — and one of them was in the PR body as well; all were corrected before the merge, in a commit of the ledger and this book alone. No finding of this round touches code either.
