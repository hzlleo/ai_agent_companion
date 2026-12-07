# Task book — the wording scan of the document gate covers no git-ignored file (T40)

## Summary (12 lines)

1. Decision (user, 2026-12-06): the wording scan of `scripts/check_doc_counts.py` scans **no file that git ignores**. Debt entry T40.
2. Today `_wording_files()` walks the whole repository tree and prunes it by a hand-written list of directory names, one path prefix and one file pattern; every other file lying in the tree is scanned, ignored or not.
3. Measured on the main agent's machine: the ignored entries the walk reaches include `.omo/`, `.codegraph/`, `backend/.mypy_cache/`, `backend/src/*.egg-info/`, `backend/coverage.json` and `backend/.coverage`; a forbidden phrase in an ignored local note turned the root `gates` red. CI is not affected — a clean checkout has no ignored file.
4. Also untrue today: the module docstring says `coverage.json` is skipped, while the code prunes only *directories* whose name starts with `coverage`; the file `backend/coverage.json` is scanned.
5. Root fix: after the existing filters the candidate list is filtered by what git reports as ignored — one `git ls-files -z --others --ignored --exclude-standard --directory` run from the repository root; a candidate is dropped when its repository-relative POSIX path is a listed file or lies under a listed directory. Git decides for every file the walk reaches. The hand-written lists stay: they exclude whatever lies beneath their names before git is asked, tracked or not.
6. Consequences, for every file the walk reaches: an ignored file is not scanned, nor is anything under an ignored directory; an untracked file that is not ignored is still scanned; a tracked file is scanned even when it matches an ignore pattern, because git never ignores a tracked file. Two limits are stated, not hidden: a file beneath one of the hand-written names is not scanned whatever git says about it, and git neither enters a directory that carries its own `.git` nor a gitlink path nor rules on their inside — a gitlink path is scanned whatever this repository's ignore rules say, an untracked nested repository only while they do not match its path, and git does enter a directory beneath which this repository's index keeps a tracked file (§1, §5).
7. When git cannot be run or fails, the gate cannot judge its scope and exits 2 — the contract `scripts/check_hash_roots.py` already gives the `gates` chain.
8. The count checks (rules, red team, config rows, migration head) do not change.
9. No test of this script exists today. This slice adds `backend/src/tests/unit/test_check_doc_counts.py` in the shape of `test_check_hash_roots.py`: the script loaded from its path, real temporary git repositories, machine values only.
10. Out of this slice: `scripts/todo_freeze_check.py` walks `docs/` with no filter and would scan an ignored `docs/evidence/**/*.md` — none exists today; it is recorded for the user's decision. The other tree-walking gates reach no ignored file today.
11. The test file builds the forbidden phrase by joining two string literals, so that the scan does not flag the test itself; this book never spells the phrase.
12. Commits as landed: ledger first; this book; the implementer's changes with the refreshed assertion baseline — that commit also carries fourteen lines of corrections to this book's §1, §3.1 and §3.3, made from observation; the observed matrix with the review of the delivery; the ledger entry T41; the first review's correction — the docstring sentences and the tests' isolation in one commit, this book and the ledger in the next; the second review's correction — one docstring sentence in one commit, this book and the ledger in the next; the third review's correction — one conditional clause of that sentence in one commit, this book and the ledger in the next; the fourth review's correction and pass record — one sentence of this summary and the record of §7, in one commit; the LEDGER slice record last.

---

## §0 Background and measured data

### §0.1 Why this is a root fix

Broken invariant: *a wording gate judges the repository's own text.* The gate decided its scope by a hand-written list of names, and which files the repository ignores is git's to say, not a list's. Adding one more directory to the list would fix today's directory and leave the next one.

### §0.2 Measured facts (main agent; tree `c81860a`)

`scripts/check_doc_counts.py` (419 lines):

- `_WORDING_ROOT = REPO_ROOT` (78); `_WORDING_SUFFIXES` (81-98); `_WORDING_EXTENSIONLESS_NAMES` (101); `_WORDING_SKIP_DIRS = {.git, .pixi, node_modules, dist, __pycache__}` (104-106); `_WORDING_SKIP_DIR_PREFIXES = ("coverage",)` (109); `_WORDING_SKIP_PATH_PREFIXES = ("docs/evidence/logs",)` (112); `_WORDING_SKIP_FILE_PATTERNS = ("docs/evidence/*.json",)` (115); `_WORDING_SELF_EXCLUDED` (135).
- `_wording_files()` (325-354): `Path.walk()` from the root; `dirnames` pruned by the two name lists; a file is kept by suffix or extensionless name; the path prefix, the file pattern and the script itself are dropped; the result is sorted.
- `_wording_problems()` (357-385) scans those files; `main()` (388-415) prints `措辞扫描 {len(_wording_files())} 文件` and calls `_wording_files()` a second time for it.
- Exit codes today: 0 consistent, 1 mismatch, 2 count derivation failed.

`.gitignore` (72 lines) ignores, among others, `**/data/`, `**/logs/`, `**/*.log`, `**/.env`, `**/config.yaml`, `**/__pycache__/`, `**/*.egg-info/`, `**/build/`, `**/dist/`, `**/.pixi/`, the test and static-analysis caches, `**/coverage/`, `**/coverage.json`, `**/node_modules/`, `.codegraph`, `**/.omo/`, `**/.opencode/` and `docs/evidence/`.

Git, measured with 2.56.1:

- `git ls-files --others --ignored --exclude-standard --directory -z` on this machine returns 56 entries: 54 directories, each with a trailing slash, and the 2 files `backend/.coverage` and `backend/coverage.json`. The run takes a few milliseconds.
- The directory form collapses a directory only when nothing in it is tracked. In a temporary repository with `d/` ignored, `d/a.md` added with `git add -f` and `d/b.md` untracked, the command lists `d/b.md` alone — `d/` is not listed and the tracked `d/a.md` is covered by no entry.
- `--cached` in place of `--others` lists the tracked files that match an ignore pattern (in that repository: `d/a.md` and `kept.local.md`).
- Without `--others`, and without `--exclude-standard`, git exits 128 (`ls-files -i must be used with either -o or -c`; `ls-files --ignored needs some exclude pattern`).
- `git check-ignore` asked about a path inside a submodule fails with `fatal: Pathspec … is in submodule`. The four model submodules are not initialized on this machine — which has been the deployment machine since 2026-12-04 — nor in CI (five `actions/checkout@v4` steps, none with a `submodules` setting); they become initialized once the first fetch of `docs/models.md` has been followed here.
- Paths are relative to the current directory: from `backend/`, `coverage.json` names `backend/coverage.json`.
- No tracked file of this repository matches an ignore pattern today (`git ls-files -ci --exclude-standard` is empty), so the clause about tracked files can only be pinned on a temporary repository.
- The walk-time lists decide before git is asked. In a temporary repository with four files added with `git add -f` — `dist/README.md`, `coveragex/a.py`, `docs/evidence/logs/x.md` and `docs/evidence/keep.md`, none ignored by git — only the last is scanned (measured by the main agent after the first review).
- `ls-files` does not enter a directory that carries its own `.git`, nor a gitlink path, and rules on neither's inside. Measured after the second review, on temporary repositories whose nested repository was made with `git init` (the probe is archived at `.omo/handoff/doc-counts/rows-2024120/probe_nested.py`): in the first three the nested repository's own `.gitignore` ignores `notes.local.md` — with this repository ignoring `*.local.md` alone, the nested repository's `notes.local.md` is scanned; with this repository ignoring `vendor/`, or `vendor/tool/`, nothing under it is scanned, because git lists its path and everything beneath it is dropped; in the fourth the nested repository's own `.gitignore` ignores `junk/` — with it registered in the index as a gitlink and this repository ignoring `vendor/`, a file it ignores itself (`vendor/lib/junk/y.md`) is scanned.
- The one exception, measured after the third review (the probe is archived at `.omo/handoff/doc-counts/rows-0c2bff9/probe_forced.py`): when this repository's index holds a tracked file beneath the nested repository — `git add -f vendor/tool/README.md` before `vendor/tool` became one — git enters it and lists its ignored untracked files one by one (`vendor/tool/.gitignore`, `vendor/tool/notes.local.md`) instead of its path; the listed files are dropped and the tracked `README.md` is scanned.

`scripts/check_hash_roots.py` (123-145), the precedent: `subprocess.run(["git", "ls-files", "-z", "--stage"], cwd=…, capture_output=True, check=False)`; `OSError` or a non-zero code → a message on stderr and exit 2. Its tests, `backend/src/tests/unit/test_check_hash_roots.py` (ten cases), load the script with `importlib.util.spec_from_file_location` from `REPO_ROOT / "scripts"`, are `async def`, and pin the two failure branches by replacing `subprocess.run`.

No test of `check_doc_counts.py` exists under `backend/src/tests/` or `scripts/`.

Gates that this slice touches:

- A new unit test file turns `assertion-freeze` red until the main agent refreshes the baseline (`assertion_freeze.py --update`).
- `count_sync_tests.py` is zero tolerance for a `def test_` — every new case is `async def`.
- The comment gate reports test files as hints only; `red-probe --gate` covers source files, not tests.
- `check_hash_roots.py` reports a new untracked file as hashed-but-untracked until it is added to git.
- The wording scan reads every `.py` and `.md` file of the repository, the new test file and this book included.

### §0.3 Out of this slice

- `scripts/todo_freeze_check.py`: `DOCS_ROOT.rglob("*.md")` over `docs/` with no filter; the ignored `docs/evidence/` is on its path and holds no `.md` today. Latent; recorded in the LEDGER for the user's decision.
- `check_chinese_comments.py`, `count_sync_tests.py`, `noqa_freeze_check.py`, `red_probe.py`, `surface_check.py`, `verify_slice.py`: name-based filters; they reach no ignored file today.
- The hand-written skip lists, the path prefix, the file pattern and the `.git` prune stay as they are.

---

## §1 Design decisions

**Decision — git decides for what the walk reaches.** After the existing filters, `_wording_files()` drops every candidate that git reports as ignored. Three functions:

```python
def parse_ignored_entries(ls_files_output: str) -> tuple[frozenset[str], frozenset[str]]: …
def drop_ignored_files(
    files: Iterable[Path], ignored_dirs: frozenset[str], ignored_files: frozenset[str], *, root: Path
) -> list[Path]: …
def _git_ignored_entries() -> tuple[frozenset[str], frozenset[str]]: …
```

- `_git_ignored_entries()` runs `git ls-files -z --others --ignored --exclude-standard --directory` with `cwd=REPO_ROOT`, `capture_output=True` and `check=False`. `OSError` raises `RuntimeError` saying that git could not be run and that the gate needs a git worktree; a non-zero code raises `RuntimeError` carrying git's stderr; otherwise it returns `parse_ignored_entries(stdout)`. The arguments live in one module constant.
- `parse_ignored_entries()` splits on NUL, skips empty entries, and files each entry under directories when it ends with `/` and under files otherwise. Both are repository-relative POSIX paths.
- `drop_ignored_files()` walks `files` in order. A candidate is dropped when `path.relative_to(root).as_posix()` is in the file set or starts with any directory prefix — the trailing slash is what keeps `docs/evidence2/x.md` out of the reach of `docs/evidence/`. The order of what is kept is the order of what came in.
- `_wording_files()` returns `drop_ignored_files(sorted(files), *_git_ignored_entries(), root=REPO_ROOT)`. Its walk, its prune lists and its other filters do not change.

**Decision — fail closed.** `main()` calls `_wording_problems()` inside its own `try`. A `RuntimeError` from the scope step prints `[check_doc_counts] 措辞扫描无法判定: …` on stderr and returns 2. The gate never scans everything and never scans nothing because git was unavailable. Exit 2 is documented as "the count could not be derived, or the scope of the wording scan could not be judged".

**Decision — the lists stay, and they decide before git.** The hand-written prune lists, the path prefix and the file pattern are not removed: they keep the walk out of large trees such as `node_modules`, and out of `.git`, which git does not report as ignored because it is the repository's own metadata. They are the first of the two filters and they ask nothing of git: whatever lies beneath one of their names is not scanned, tracked or not — a file added with `git add -f` under `dist/` is not scanned either. Git rules on what the walk reaches, and on nothing else. The self-exclusion is in another position and stays for its own reason: the script's definitions contain the forbidden literal. The module docstring says all of this: its scan-scope passage names the two filters in their order and the three consequences *for the files the walk reaches*; it states that `ls-files` enters neither a directory that carries its own `.git` nor a gitlink path and rules on neither's inside — with one exception, a directory beneath which this repository's index keeps a tracked file — so that a gitlink path is scanned whatever this repository's ignore rules say and an untracked nested repository only while they do not match its path; its paragraph on the lists says that the directory entries keep the walk out of directories whatever git says, that the file `coverage.json` is left out because git ignores it and not because of the `coverage*` entry, and that the entry for the script itself is indispensable; its Exit line names the third reason for exit 2.

**Decision — why `ls-files --others --ignored --directory` and not `check-ignore`.** `check-ignore` fails on a path inside a submodule and exits 1 when nothing is ignored, so it would need a per-path error policy; `ls-files` answers in one run, never lists a tracked file, and does not enter a directory that carries its own `.git` or a gitlink path, and rules on neither's inside, with one exception: a directory beneath which this repository's index keeps a tracked file — there git enters and lists the ignored untracked files, and the ignored directories beneath it that hold no tracked file. A gitlink path — an initialized submodule included — is therefore scanned whatever this repository's ignore rules say, the files its own repository ignores included; an untracked nested repository is scanned only while this repository's ignore rules do not match its path — when they do, git lists its path (in the exception, the ignored files and directories inside it) and whatever is listed is dropped. Whether the walk should stay out of the gitlink paths is a change of scope for the user to decide (LEDGER T42); this slice documents it and changes nothing there. `--directory` collapses an ignored directory into one entry; without it git lists every file in it, which gives the same result and a longer output.

**Decision — tests.** A new file, `backend/src/tests/unit/test_check_doc_counts.py`, in the shape of `test_check_hash_roots.py`. Every case is `async def` and asserts machine values: the problems are reduced to `(relative path, line number)` pairs, never a sentence of the wording. A case that needs a repository builds a real one in pytest's temporary directory — `git init -q -b main`, `git add`, `git add -f`; no commit — points `REPO_ROOT` and `_WORDING_ROOT` of the loaded module at it, and before the first git command isolates the case from the machine's git: `HOME` and `XDG_CONFIG_HOME` point at an empty directory, `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM` at `/dev/null`, so that neither the user's nor the system's configuration reaches the case — the XDG exclude file included. The first version isolated the two configuration variables only, and only after `git init`; the first review showed that an XDG exclude file naming `draft.md` still reached the case. The forbidden phrase reaches the temporary files as a join of two string literals; the literal itself is written nowhere under the repository.

---

## §2 Implementation checklist

### §2.1 `scripts/check_doc_counts.py` — §1

- `import subprocess`; `from collections.abc import Iterable`.
- The module constant holding the git arguments; `parse_ignored_entries`, `drop_ignored_files`, `_git_ignored_entries` with Chinese Google-style docstrings (`Args` / `Returns` / `Raises` where they apply).
- `_wording_files()` ends with the call to `drop_ignored_files`; its docstring says that the scope is decided by two filters.
- `main()` wraps `_wording_problems()` and returns 2 on `RuntimeError`.
- Module docstring: the scan-scope passage — two filters in their order, the three consequences for what the walk reaches, where git's ruling does not reach — the list paragraph and the Exit line, as §1 states. No metadata — no debt number, no date, no review reference.

### §2.2 `backend/src/tests/unit/test_check_doc_counts.py` (new) — §3

- The loader `_load_script()` and `MODULE`, as in `test_check_hash_roots.py`; a helper that runs git inside a temporary repository with `check=True`; a helper that isolates the case from the machine's git configuration and points the module at a fresh temporary repository; a helper that reduces problems to `(path, line number)` pairs; the nine cases of §3.2.
- Module docstring in Chinese naming what the file covers.

### §2.3 Docs

No document outside the module docstring describes the scope of the scan: `docs/README.md` names the gate and its count checks without a scope. Nothing to change.

---

## §3 Tests

### §3.1 Targeted command (the implementer runs this, `cd backend && pixi run lint` and `pixi run typecheck` — nothing else)

```bash
cd backend && TMPDIR=/dev/shm/aac-tmp pixi run pytest \
  src/tests/unit/test_check_doc_counts.py \
  src/tests/unit/test_check_hash_roots.py -q --asyncio-mode=auto
```

Expected for the implementer: exit 1, `1 failed, 18 passed` — the nine new cases and nine cases of the hash-roots file pass; the one failure is `test_check_hash_roots.py::test_repository_hashes_every_tracked_file_and_nothing_else`, which reports the new test file as hashed but not tracked until the main agent adds it to git. From then on: exit 0, `19 passed`. (The first version of this line promised the implementer `19 passed`, which it cannot reach without a git command.)

### §3.2 Cases

"Phrase" below is the forbidden bare storage-engine name, written to a file on its first line.

| Case | Arrangement | Expected |
|---|---|---|
| `test_ignored_file_is_not_reported` | `.gitignore` holds `notes.local.md`; `notes.local.md` is untracked and holds the phrase; `README.md` is tracked and clean | `_wording_problems() == []`; `_wording_files()`, as relative POSIX paths, is `["README.md"]` |
| `test_untracked_file_that_is_not_ignored_is_reported` | `draft.md` is untracked, ignored by nothing, and holds the phrase | the reduced problems are `[("draft.md", 1)]` |
| `test_tracked_file_matching_an_ignore_pattern_is_reported` | `.gitignore` holds `*.local.md`; `kept.local.md` holds the phrase and is added with `git add -f`; `notes.local.md` holds the phrase and is untracked | the reduced problems are `[("kept.local.md", 1)]` |
| `test_file_under_an_ignored_directory_is_not_reported` | `.gitignore` holds `scratch/`; `scratch/bad.md` holds the phrase; `draft.md` is untracked, ignored by nothing, and holds the phrase | the reduced problems are `[("draft.md", 1)]` |
| `test_parse_ignored_entries_splits_directories_and_files` | the output `"a/b/\0c/d\0\0"` | `({"a/b/"}, {"c/d"})` |
| `test_drop_ignored_files_keeps_lookalike_paths` | directories `{"docs/evidence/"}`, files `{"backend/coverage.json"}`, a temporary root; the candidates `docs/evidence/x.md`, `docs/evidence2/x.md`, `backend/coverage.json`, `src/a.py` in that order | the kept candidates, as relative POSIX paths, are `["docs/evidence2/x.md", "src/a.py"]` |
| `test_main_exits_two_when_git_fails` | `subprocess.run` of the module replaced by one that returns code 128 with `fatal: not a git repository` on stderr | `main() == 2`; that text is on stderr |
| `test_main_exits_two_when_git_is_missing` | `subprocess.run` of the module replaced by one that raises `FileNotFoundError` | `main() == 2` |
| `test_repository_gate_passes` | the real repository, nothing replaced | `main() == 0` |

The two `main()` cases leave the module's roots untouched: the count checks run against the real `docs/` and pass, the scope step fails, and the exit code is what the case asserts.

### §3.3 Mutation matrix (one row per clause of §1; observed by the main agent on the code of `0c2bff9`, then reverted)

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | an ignored file is not scanned | `_wording_files()` returns its candidates without calling `drop_ignored_files` | the three ignored-file cases — each reports the ignored file — and both `main()` failure cases: `_git_ignored_entries` is no longer called, so the scope step can no longer fail and `main()` returns 0 |
| 2 | an untracked file that is not ignored is still scanned | `--ignored` dropped from the git arguments, so git lists what is *not* ignored | all four repository cases — `draft.md` is dropped where it is the one file expected, and an ignored file is reported where none is expected |
| 3 | a tracked file is scanned even under an ignore pattern | `--others` replaced by `--cached` | `test_ignored_file_is_not_reported`, `test_tracked_file_matching_an_ignore_pattern_is_reported`, `test_file_under_an_ignored_directory_is_not_reported` |
| 4 | a file under an ignored directory is not scanned | `drop_ignored_files` uses the file set only | `test_file_under_an_ignored_directory_is_not_reported`, `test_drop_ignored_files_keeps_lookalike_paths` — `docs/evidence/x.md` is kept |
| 5 | an ignored file is not scanned | `drop_ignored_files` uses the directory prefixes only | `test_ignored_file_is_not_reported`, `test_tracked_file_matching_an_ignore_pattern_is_reported`, `test_drop_ignored_files_keeps_lookalike_paths` — `backend/coverage.json` is kept |
| 6 | the directory prefix keeps its trailing slash | `relative.startswith(prefix.rstrip("/"))` | `test_drop_ignored_files_keeps_lookalike_paths` |
| 7 | git that cannot be run → exit 2 | the `OSError` is caught and two empty sets are returned | `test_main_exits_two_when_git_is_missing` |
| 8 | git that fails → exit 2 | the return code is not looked at | `test_main_exits_two_when_git_fails` |
| 9 | exit 2, not 1 | the scope branch returns 1 | both `main()` failure cases |
| 10 | a git failure is never "nothing scanned" | the non-zero branch returns `(frozenset({""}), frozenset())`, which drops every candidate, instead of raising | `test_main_exits_two_when_git_fails` |
| 11 | the scope step asks git at all | `_git_ignored_entries` returns two empty sets before running git | the three ignored-file cases and both `main()` failure cases |
| 12 | a directory entry is a directory | `parse_ignored_entries` tests `not entry.endswith("/")` | `test_parse_ignored_entries_splits_directories_and_files`, `test_file_under_an_ignored_directory_is_not_reported` |
| 13 | the scope failure is reported on stderr | the message goes to stdout | `test_main_exits_two_when_git_fails` |
| 14 | `--exclude-standard` stays | it is dropped | the four repository cases — git exits 128 and `_wording_problems()` raises — and `test_repository_gate_passes`, where the gate returns 2 |
| 15 | the kept candidates keep the order they came in | `kept.reverse()` before the return | `test_drop_ignored_files_keeps_lookalike_paths` |
| 16 | a git failure carries git's stderr into the message | the raise names git without the decoded stderr | `test_main_exits_two_when_git_fails` |
| 17 | git that cannot be run is never "nothing scanned" | the `OSError` branch returns the tuple of row 10 instead of raising | `test_main_exits_two_when_git_is_missing` |

Control that is meant to stay green and is not a row: dropping `--directory` gives the same filtered list through a longer output — observed, 9 passed.

Observed: seventeen rows, every one red on the cases named, each failure on the assertion of its clause. The first version of this table named incomplete sets for four rows (1, 2, 4 and 14) and had no row for the order of the kept candidates or for git's stderr in the failure message; the first run of row 10 covered one of its two branches, which are rows 10 and 17 now. After the first review's correction the main agent ran all seventeen rows and the control again on the code of `28d5d4c`: every row red on the cases named, the control at 9 passed, no mismatch — the executor's own expected sets for rows 4 and 5 had still been the old ones and were corrected at the same time. After the second review's correction — one docstring sentence — all seventeen rows and the control were run again on the code of `2024120`, with the same result, and after the third review's correction — one conditional clause of that sentence — on the code of `0c2bff9`, again with the same result.

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 19 passed |
| The gate on the main agent's machine | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run doc-counts` | exit 0; the file count of the summary line is below the count before the slice on a machine that has ignored files, and equals the size of the filtered list |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` (after the assertion baseline refresh) | exit 0 |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | clean |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0 |
| Mutations | §3.3 | every row red for the stated reason |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice doc-counts-ignored-scope` | 8/8 PASS on the final tree |

Acceptance narrative for the LEDGER: "The wording scan of the document gate decides its scope in two steps. Its walk-time lists come first and ask nothing of git: whatever lies beneath one of their names is not scanned, tracked or not. For what the walk reaches, the gate asks git, in one run, for the untracked entries that are ignored, and drops every candidate that is one of them or lies under one of them — an ignored file is not scanned; an untracked file that is not ignored is still scanned; a tracked file is scanned even when it matches an ignore pattern. Git neither enters a directory that carries its own `.git` nor a gitlink path, and rules on neither's inside — except a directory beneath which this repository's index keeps a tracked file, which it enters; a gitlink path is scanned whatever this repository's ignore rules say, the files its own repository ignores included; an untracked nested repository is scanned only while this repository's ignore rules do not match its path. Whether the walk should stay out of the gitlink paths is recorded as T42. When git cannot be run or fails, the gate exits 2 instead of guessing. Nine cases pin this — four on real temporary repositories, two on the pure functions, two on the real repository with `subprocess.run` replaced, one on the real repository; seventeen mutants each turn the case of their clause red."

The two checks that no gate runs for this book were made by hand on the main agent's machine, where ignored files exist:

- The summary line's file count went from 938 before the slice to 869 after it.
- A second list was derived without the script's filter — every path of `git ls-files --cached --others --exclude-standard` that has a scanned suffix or one of the two extensionless names — and compared with `_wording_files()`: 870 against 869, the one difference being `scripts/check_doc_counts.py` itself, which the script excludes by its existing rule. On this tree no ignored file is scanned and no other file is dropped; the tree holds no tracked file beneath a walk-time name, no nested repository and no gitlink path with content, so the limits of §1 do not show in it.

---

## §5 Risks and mitigations

1. **The gate now needs git.** Outside a git worktree it exits 2 with a message that says why. `check_hash_roots.py` in the same `gates` chain has needed git since it exists, so the chain gains no requirement.
2. **The file count of the summary line varies by machine.** It always did — it counts what lies in the tree — and it now excludes ignored files, so a clean checkout and a working copy differ by less.
3. **A tracked file under an ignored directory.** Git does not collapse a directory that holds tracked content, so no entry covers the file and it stays scanned — measured (§0.2).
4. **A gitlink path, an untracked nested repository.** `ls-files` does not enter a directory that carries its own `.git` or a gitlink path, and rules on neither's inside; the exception is a directory beneath which this repository's index keeps a tracked file, which it enters, listing the ignored untracked files inside it and the ignored directories beneath it that hold no tracked file. A gitlink path — an initialized submodule included — is scanned whatever this repository's ignore rules say, the files its own repository ignores included. An untracked nested repository is scanned only while this repository's ignore rules do not match its path; when they do, git lists its path (in the exception, the ignored files and directories inside it) and whatever is listed is dropped (§0.2). The tree holds no such path with content today: the four model submodules are not initialized. They become gitlink paths with content once the first fetch of `docs/models.md` has been followed on this machine. Keeping the walk out of the gitlink paths would stop the scanning of submodule content — a change of scope that waits for the user (LEDGER T42).
5. **The walk still enters ignored directories it has no name for**, such as `.mypy_cache`: the enumeration costs what it costs today, and the files are dropped afterwards.
6. **A file created between git's listing and the walk** can be judged by a listing that does not know it — the same class as any gate that reads a tree somebody is changing.
7. **A tracked file beneath a walk-time name** — `dist/`, `node_modules/`, `__pycache__/`, `coverage*`, `.pixi/`, `docs/evidence/logs`, `docs/evidence/*.json` — is not scanned whatever git says about it: the behaviour the gate had before this slice, now stated in its docstring. A file force-added under one of those names escapes the check.
8. **An inherited `GIT_DIR` or `GIT_INDEX_FILE`** narrows the scope silently and the gate exits 0; `check_hash_roots.py` has the same fault. No effect today — no tracked file matches an ignore pattern. Recorded as LEDGER T43 for a separate slice.
9. **A symlink alias of an ignored file** is read, because git rules on the alias, not on its target.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git command on the repository — no status, diff, stash, add, commit. The tests run `git init` and `git add` inside pytest's temporary directories: that is the contract of the code under test, not the implementer's git.
- **1.4**: every new test is `async def`; no sleep.
- **15.x**: Chinese Google-style docstrings; no metadata in comments; read the whole docstring before editing it; no mechanical replacement.
- The forbidden phrase is written nowhere under the repository — not in the test file, not in a comment. Neither is any line that holds both `MySQL` and the word for authority without `SeekDB` or 「协议」 on it.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `gates`, `red-probe --gate`, `doc-counts`, or any gate other than the named commands — the main agent does that.
- **Whitelist (edit only these)**: `scripts/check_doc_counts.py`, `backend/src/tests/unit/test_check_doc_counts.py` (new).
- **Out of scope**: everything else — in particular `scripts/todo_freeze_check.py`, the other gate scripts, `docs/`, `scripts/.assertion_baseline.json`.

---

## §7 Review record

### Main-agent review before Oracle (on the implementer's delivery)

The implementer reported four points; each was judged against the code before any gate ran. The main agent's own reading found more, in the delivery and in this book.

| Point | What it was | Disposition |
|---|---|---|
| a | The targeted command cannot reach `19 passed` for the implementer: the repository case of the hash-roots file reports the new, not yet tracked test file as hashed but untracked | The book's §3.1 promised what the implementer cannot reach — corrected. The main agent added the file to git and then saw `19 passed` |
| b | The prompt placed `import subprocess` after `import sys` and also demanded alphabetical order | The prompt contradicted itself; the implementer followed the alphabet, which is right |
| c | The prompt asked for `(path, line)` pairs with the line as text; the book says `("draft.md", 1)` | The book wins: the helper returns the line as an integer |
| d | None of the measured git facts was contradicted; the four repository cases behaved as predicted | — |
| e | Two sentences of the module docstring were not true: the list was said to keep correctness independent of it, which its entry for the script itself contradicts, and the `docs/evidence/*.json` entry was given a reason that does not hold | Corrected by the main agent before the commit: the directory entries only keep the walk out of directories, the entry for the script itself is indispensable, and both `docs/evidence` entries are explicit guards of a place git ignores |
| f | The test module's docstring said both `main()` failure cases surface git's error; one of them asserts the exit code alone | Corrected |
| g | The main agent's own edit to the missing-git case put its docstring on the `def` line | Corrected in the same pass; the targeted command then passed 19 |
| h | The book's matrix named incomplete sets for rows 1, 2, 4 and 14, covered one branch of row 10 only, and had no row for the order of the kept candidates or for git's stderr in the failure message | Completed before the review (§3.3): seventeen rows, run by the main agent's local executor, each compared with its expected set |
| i | The book's §1 said correctness does not depend on the hand-written lists without qualification | Reworded — into a sentence that overclaimed in its turn ("decided by git alone"); the first review found it (round 1, first P2) and §1 now states the two filters |

Rows 1–16 and the control were run on `0ad9a1b`; row 17 on the next commit, whose script and test file are byte-identical to those of `0ad9a1b`. All seventeen rows and the control were run again on the code of `28d5d4c` after the first review, on the code of `2024120` after the second, and on the code of `0c2bff9` after the third (§3.3).

### Oracle reviews

#### Oracle review, round 1 — `c81860a..c96a0d3` (code tree `0ad9a1b`; about 34 minutes, read-only)

Verdict **FAIL**: 0 P0, 0 P1, 2 P2, 5 P3 — no defect in the behaviour: over all 23,345 candidates of the tree no ignored file is scanned, and the only file that is dropped without being ignored is the script itself. The review failed on statements that turned a conditional conclusion into an absolute one. The reviewer probed more than twenty temporary repositories in both directions — negation patterns, `.git/info/exclude`, `core.excludesFile`, `git add -f`, tracked files three levels under an ignored directory, a fully tracked subdirectory, symlinks, non-ASCII and invalid UTF-8 names, lookalike directory names, an empty repository, a subdirectory of a parent repository, allow-list negation, a worktree, a separate git dir, `git add -N` — and found nothing; it re-ran the seventeen rows and the control with the main agent's executor, every row red on the cases named and the control at 9 passed; it confirmed every checkable fact of the ledger commit, and the T30 options word for word against the parked branch.

| Finding | What it was | Disposition |
|---|---|---|
| P2 | The module docstring said a tracked file that matches an ignore pattern is still scanned and that the directory entries take no part in ruling on the scope. Not true: a file added with `git add -f` under `dist/`, `node_modules/`, `__pycache__/`, `coverage/`, `.pixi/`, `docs/evidence/logs/`, or matching `docs/evidence/*.json`, is tracked, not ignored by git, and not scanned; a directory such as `coveragex/`, which git does not ignore, is dropped as well. The book said the same in three places | Fixed (`28d5d4c`): the scan-scope passage names the two filters in their order and states that whatever lies beneath a listed name is not scanned whatever git says; the summary, §1 and §4 of this book follow. The main agent reproduced both probes before editing (§0.2) |
| P2 | The module docstring said an ignored file is never scanned. Not true where git's ruling does not reach: a directory that carries its own `.git` — a nested clone, an initialized submodule — and a gitlink path; `ls-files` does not descend, so a file ignored by its own repository is scanned. The tree holds no such directory today. The book named submodules only and contradicted itself | Documented (`28d5d4c`, §5.4): whether the walk should stay out of those directories is a change of scope and waits for the user — LEDGER T42 |
| P3 | The tests' isolation was incomplete: `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM` at the null device do not stop the XDG exclude file — `~/.config/git/ignore` naming `draft.md` made the case judge it ignored — and the isolation ran after `git init`, so `init.templateDir` reached the case | Fixed (`28d5d4c`): the helper points `HOME` and `XDG_CONFIG_HOME` at an empty directory and runs before the first git command. The main agent ran the nine cases with an XDG exclude file of that kind in the real environment: 9 passed |
| P3 | An inherited `GIT_DIR` or `GIT_INDEX_FILE` narrows the scope silently and the gate exits 0; `check_hash_roots.py` has the same fault; no effect today | Recorded as LEDGER T43 for a separate slice; the reviewer's release list did not include it |
| P3 | Three inaccuracies of the book: the acceptance narrative said nine cases pin the contract on temporary repositories — four do, two are on the pure functions, two replace `subprocess.run` on the real tree, one is the real repository; the expected value of row 1 of §3.2 was weaker than the code; the summary omitted that the implementation commit also carried fourteen lines of corrections to this book | Fixed in this book: §4, §3.2, the summary |
| P3 | Two contradictions of the ledger commit: the T39 row dates the decision to 2026-12-05, the decision-points paragraph to 2026-12-06; T37 is "last" in two places and eighteenth in the slice order | Fixed in the LEDGER: the paragraph gives the span of the two days. For T37 the first correction moved the decision cell to "after T38" to match the order; the second review asked for the local notes, which give the user's decision as "last" — the decision cell reads "last" again and the order was moved instead (round 2) |
| P3 | The main agent's local executor still expected the old sets for rows 4 and 5 and reported two mismatches where the observed sets matched §3.3 | Fixed; the executor ran all seventeen rows and the control on `28d5d4c` with no mismatch |

Recorded outside the verdict: a symlink alias whose target is ignored is read, because git rules on the alias and not on its target — not a counter-example. The reviewer could not verify the gates, the coverage gate and the full chain (outside its allowed commands), the count of 938 before the slice, or the implementer's original text (not in git); the user's words behind the ledger's new subsection come from local notes and have no source to check; and the book's count of its own errors was one short — §7(i) was a third.

#### Oracle review, round 2 — increment `c96a0d3..483352c` (code tree `28d5d4c`; about 23 minutes, read-only)

Verdict **PASS**: 0 P0, 0 P1, 0 P2, 4 P3 — all seven findings of the first review have landed, none softened; the behaviour, the tests' isolation, the matrix and the scope were each checked, and no ignored file is scanned on this tree. The four findings are of wording and of how entries are recorded; the first is again a conditional conclusion written as an absolute one, in the other direction — a blind spot overstated, no guarantee understated, no breach of the contract hidden — so the verdict is not withheld. The reviewer re-ran the seventeen rows and the control (every row red on the cases named, the control at 9 passed, no mismatch), ran the nine cases under hostile configuration files of every kind it could reach — an XDG exclude file, `core.excludesFile`, `init.templateDir`, hostile `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM` — with 19 passed, and counted the real tree: 23,348 candidates, 22,478 of them ignored, none scanned, the only file dropped without being ignored being the script itself.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The new docstring sentence said that a directory carrying its own `.git` — a nested repository, an initialized submodule — and a gitlink path are scanned. Said to the full for a nested repository: an untracked nested clone is scanned only while this repository's ignore rules do not match its path (with `vendor/` or `vendor/tool/` ignored, git lists the path and nothing beneath it is scanned; a nested worktree behaves the same), whereas a gitlink path — an initialized submodule included — is scanned whatever this repository's rules say. The book said the same in four places and the ledger in two. The reviewer noted that the sentence had carried over its own round-1 summary, which was the part short of a condition | Fixed (`2024120`): the sentence separates the two cases; the summary, §0.2, §1, §4 and §5.4 of this book and the two ledger cells follow. The main agent reproduced the four cases before editing (§0.2) |
| P3 | The T42 row of the ledger said the four model submodules are initialized on the deployment machine. Not true today: this machine has been the deployment machine since 2026-12-04, its four submodules are not initialized and their directories are empty — the state is the one after the first fetch of `docs/models.md`. The row's options column held one fix instead of three | Fixed in the LEDGER and in §0.2 and §5.4 of this book: the state is named as the one after the first fetch; the row offers three options with their trade-offs for the user |
| P3 | T43 was recorded as "to be fixed, another slice" and placed in the order without the user being asked, while T41 and T42 of the same slice wait for the decision; the fix opens a slice and touches two scripts | Fixed in the LEDGER: T43 waits for the decision (constraint 2.3), is named in the decision-points paragraph, and leaves the order until it is taken. The reviewer also measured that an inherited `GIT_WORK_TREE=<repo>/backend` widens the scope instead — 943 files scanned, 74 of them ignored — so the row's fix names that variable too |
| P3 | The summary's list of commits omitted `c96a0d3`, the ledger commit that records T41 | Fixed in the summary |

Recorded outside the findings: environment injection — `GIT_CONFIG_COUNT` with its two companions, `GIT_TEMPLATE_DIR` — can still make a case fail falsely; it is not a configuration file and was not made a debt entry; the slice that takes T43 can clear it. The reviewer could not verify the gates, the coverage gate, the full chain, the count of 938 before the slice, the duration given for round 1, or — beyond `ci.yml`, which has no `submodules` setting — that CI leaves the submodules uninitialized; it confirmed that `0ad9a1b` changed exactly fourteen lines of this book. It asked the main agent to check the two T37 cells of the ledger against the local notes, since the first correction had changed the column that holds the user's decision. The notes give the decision as "排在最后": the decision was right and the order was wrong — both cells read "last" again and the slice order puts T37 last. One of the reviewer's commands left an untracked file of 114 bytes in the repository root; it deleted it.

#### Oracle review, round 3 — increment `483352c..10c097a` (code tree `2024120`; two sessions, the second about 15 minutes, read-only)

The first session wrote its opening line, created an empty probe directory and ended without a report — no verdict. The main agent checked that the tree was clean at `10c097a` and that the eighteen row logs were identical to their archive, recorded the session, and ran the round again. Verdict of the second session **PASS**: 0 P0, 0 P1, 0 P2, 5 P3 — the four findings of the second review have landed, none softened; the new docstring sentence holds on twenty-eight temporary repositories and lacks one condition, in the direction that overstates a blind spot rather than understates a guarantee; the matrix and the scope are in order and no ignored file is scanned on this tree. The reviewer re-ran the seventeen rows and the control — every row red on the cases named, the control at 9 passed, no mismatch, the script's SHA-256 the same before and after — confirmed the summary's list of commits against `git log`, the state of the submodules, the five checkout steps without `submodules`, the T37 cells against the local notes, and that the increment touches exactly three files.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The new docstring sentence lacked one condition: when this repository's index holds a tracked file beneath a nested repository (`git add -f vendor/tool/README.md` before `vendor/tool` became one), `ls-files` enters it and lists its ignored untracked files one by one instead of listing its path. The contract holds — the listed files are dropped and the tracked file is scanned. The book said the same in four places and the ledger in one. The reviewer noted that the sentence had been written to its own round-2 wording, which was the part short of a condition | Fixed (`0c2bff9`): the exception is named in the docstring; the summary, §0.2, §1, §4 and §5.4 of this book and the T42 cell follow. The main agent reproduced the case before editing (§0.2) |
| P3 | §1's paragraph on the lists still described the docstring as it had read before the second review — "git's ruling does not reach a directory … whose files are scanned" — untrue by then, and the very absolute the second review had flagged, in a place it had not named | Fixed in this book: the sentence carries the two cases |
| P3 | §0.2 described the four measured cases as nested clones whose own `.gitignore` ignores `notes.local.md`; the archived probe made them with `git init`, and in the gitlink case the nested repository ignores `junk/` | Fixed in this book: the bullet is written as the probe is |
| P3 | The first option of the T42 row read "根除" — said to the full: the option keeps the walk out of the gitlink paths only; an untracked nested repository whose path is not ignored is still scanned | Fixed in the LEDGER |
| P3 | The T43 row said the gate would turn red under an inherited `GIT_WORK_TREE=<repo>/backend`; on this tree it exits 0 — 948 files scanned, 79 of them ignored, no hit | Fixed in the LEDGER, with both counts |

Recorded outside the findings: the reviewer could not verify the gates, the coverage gate, the full chain, the duration given for round 2, or the count of 938 before the slice; two of its commands were stopped by the shell safety net before running and were rewritten as the safety net asked. It limited what may follow: the corrections of the five findings in the closing commit, and the docstring clause in a commit of its own that changes no behaviour — which is what `0c2bff9` is.

#### Oracle review, round 4 — increment `10c097a..31e63cb` (code tree `0c2bff9`; about 29 minutes, read-only)

Verdict **PASS**: 0 P0, 0 P1, 0 P2, 2 P3 — the five findings of the third review have landed, none softened; on ninety-four temporary repositories the new docstring sentence is true in behaviour — under the exception git rules exactly as it does on the same tree without the `.git`, nothing listed is scanned and nothing ignored is left unlisted; the two findings are of record and wording, again overstating rather than understating, and hide no breach of the contract. The reviewer re-ran the seventeen rows and the control — every row red on the cases named, the control at 9 passed, no mismatch, the script's SHA-256 the same before and after — re-ran the two archived probes with the results this book states, and confirmed the increment to be exactly three files.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The summary's list of commits named the corrections of the first two reviews one by one and not those of the third (`0c2bff9`, `31e63cb`) — the same omission as the second review's P3-4, brought by this increment | Fixed in this commit, in the summary |
| P3 | The docstring's exception says git "lists the ignored untracked files one by one" — said too narrowly: when the nested repository holds ignored directories without tracked content, git lists those directories as one entry each (`junk/`, `lib/`) beside the files. No effect on behaviour — on thirty cases the list and the scan are those of the same tree without the `.git`. This book and the T42 cell say the same in two places each. The reviewer noted that the sentence had been written to its own round-3 wording, which was the part that was too narrow | Left to the slice that takes T42, as the reviewer's R3(b) allows: that slice's first option rewrites this very passage, since the walk will then stay out of the gitlink paths. The sentence to write is the reviewer's — "列出被本仓忽略的未跟踪文件，以及其中不含已跟踪文件的被忽略目录", and "文件与目录" in the parenthesis — for the docstring (lines 36–37 and 39), §1 and §5.4 of this book and the T42 cell of the ledger; the local notes carry it as an obligation of that slice |

Recorded outside the findings: a gitlink path cannot be made an exception — `git add -f` beneath it fails with "Pathspec … is in submodule", and a file added first is displaced when the gitlink is registered — so gitlink paths are scanned as the sentence says; a nested repository whose `.git` is a file behaves the same. The reviewer could not verify the gates, the coverage gate or the full chain; the user's decisions on T41, T42 and T43 exist only in the local notes. It confirmed both statements of the main agent — `0c2bff9` without its module docstring has the AST of `10c097a`; the local notes hold the three decisions and this branch's ledger touched only the T42 and T43 rows — and asked that the T42 decision be written as the ledger's row reads, since the notes still said "根除" (corrected in the notes). One of its commands was stopped by the shell safety net for its own unbalanced quotes and was rewritten as the safety net asked.

That closes the review: the tree of `31e63cb` is released as it stands; what follows this record is the LEDGER slice record and the status cell of the T40 row.
