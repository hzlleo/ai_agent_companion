# Task book — the wording scan of the document gate covers no git-ignored file (T40)

## Summary (12 lines)

1. Decision (user, 2026-12-06): the wording scan of `scripts/check_doc_counts.py` scans **no file that git ignores**. Debt entry T40.
2. Today `_wording_files()` walks the whole repository tree and prunes it by a hand-written list of directory names, one path prefix and one file pattern; every other file lying in the tree is scanned, ignored or not.
3. Measured on the main agent's machine: the ignored entries the walk reaches include `.omo/`, `.codegraph/`, `backend/.mypy_cache/`, `backend/src/*.egg-info/`, `backend/coverage.json` and `backend/.coverage`; a forbidden phrase in an ignored local note turned the root `gates` red. CI is not affected — a clean checkout has no ignored file.
4. Also untrue today: the module docstring says `coverage.json` is skipped, while the code prunes only *directories* whose name starts with `coverage`; the file `backend/coverage.json` is scanned.
5. Root fix: after the existing filters the candidate list is filtered by what git reports as ignored — one `git ls-files -z --others --ignored --exclude-standard --directory` run from the repository root; a candidate is dropped when its repository-relative POSIX path is a listed file or lies under a listed directory. Git decides. The hand-written lists stay and prune only during the walk.
6. Consequences: an ignored file is never scanned; an untracked file that is not ignored is still scanned; a tracked file is scanned even when it matches an ignore pattern, because git never ignores a tracked file; a file under an ignored directory is not scanned.
7. When git cannot be run or fails, the gate cannot judge its scope and exits 2 — the contract `scripts/check_hash_roots.py` already gives the `gates` chain.
8. The count checks (rules, red team, config rows, migration head) do not change.
9. No test of this script exists today. This slice adds `backend/src/tests/unit/test_check_doc_counts.py` in the shape of `test_check_hash_roots.py`: the script loaded from its path, real temporary git repositories, machine values only.
10. Out of this slice: `scripts/todo_freeze_check.py` walks `docs/` with no filter and would scan an ignored `docs/evidence/**/*.md` — none exists today; it is recorded for the user's decision. The other tree-walking gates reach no ignored file today.
11. The test file builds the forbidden phrase by joining two string literals, so that the scan does not flag the test itself; this book never spells the phrase.
12. Commits as landed: ledger first, then this book, the implementer's changes with the refreshed assertion baseline, the review records; the LEDGER slice record last.

---

## §0 Background and measured data

### §0.1 Why this is a root fix

Broken invariant: *a wording gate judges the repository's own text.* The gate decided its scope by a hand-written list of names, and git is the only authority on what is not part of the repository. Adding one more directory to the list would fix today's directory and leave the next one.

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
- `git check-ignore` asked about a path inside a submodule fails with `fatal: Pathspec … is in submodule`. The four model submodules are not initialized on this machine or in CI; on the deployment machine they are.
- Paths are relative to the current directory: from `backend/`, `coverage.json` names `backend/coverage.json`.
- No tracked file of this repository matches an ignore pattern today (`git ls-files -ci --exclude-standard` is empty), so the clause about tracked files can only be pinned on a temporary repository.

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

**Decision — git is the authority.** After the existing filters, `_wording_files()` drops every candidate that git reports as ignored. Three functions:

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

**Decision — the lists stay.** The hand-written prune lists, the path prefix and the file pattern are not removed: they keep the walk out of large trees such as `node_modules`, and out of `.git`, which git does not report as ignored because it is the repository's own metadata. Whether a candidate is scanned is decided by git alone; the lists only shorten the walk. The self-exclusion is in another position and stays for its own reason: the script's definitions contain the forbidden literal. The module docstring says all of this: its scan-scope paragraph states that the scan covers no file git ignores and names the three consequences; its paragraph on the lists says that the directory entries only keep the walk out of directories, that the file `coverage.json` is left out because git ignores it and not because of the `coverage*` entry, and that the entry for the script itself is indispensable; its Exit line names the third reason for exit 2.

**Decision — why `ls-files --others --ignored --directory` and not `check-ignore`.** `check-ignore` fails on a path inside a submodule and exits 1 when nothing is ignored, so it would need a per-path error policy; `ls-files` answers in one run, never lists a tracked file, and does not descend into a submodule, whose files are therefore neither listed nor dropped — when a submodule is checked out, its text files are scanned as they are today. `--directory` collapses an ignored directory into one entry; without it git lists every file in it, which gives the same result and a longer output.

**Decision — tests.** A new file, `backend/src/tests/unit/test_check_doc_counts.py`, in the shape of `test_check_hash_roots.py`. Every case is `async def` and asserts machine values: the problems are reduced to `(relative path, line number)` pairs, never a sentence of the wording. A case that needs a repository builds a real one in pytest's temporary directory — `git init -q -b main`, `git add`, `git add -f`; no commit — points `REPO_ROOT` and `_WORDING_ROOT` of the loaded module at it, and sets `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM` to `/dev/null` so that no exclude file of the user or the system reaches the case. The forbidden phrase reaches the temporary files as a join of two string literals; the literal itself is written nowhere under the repository.

---

## §2 Implementation checklist

### §2.1 `scripts/check_doc_counts.py` — §1

- `import subprocess`; `from collections.abc import Iterable`.
- The module constant holding the git arguments; `parse_ignored_entries`, `drop_ignored_files`, `_git_ignored_entries` with Chinese Google-style docstrings (`Args` / `Returns` / `Raises` where they apply).
- `_wording_files()` ends with the call to `drop_ignored_files`; its docstring says that the result covers no git-ignored file.
- `main()` wraps `_wording_problems()` and returns 2 on `RuntimeError`.
- Module docstring: the scan-scope paragraph, the skip-list paragraph and the Exit line as §1 states. No metadata — no debt number, no date, no review reference.

### §2.2 `backend/src/tests/unit/test_check_doc_counts.py` (new) — §3

- The loader `_load_script()` and `MODULE`, as in `test_check_hash_roots.py`; a helper that runs git inside a temporary repository with `check=True`; a helper that points the module at that repository; a helper that reduces problems to `(path, line number)` pairs; the nine cases of §3.2.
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
| `test_ignored_file_is_not_reported` | `.gitignore` holds `notes.local.md`; `notes.local.md` is untracked and holds the phrase; `README.md` is tracked and clean | `_wording_problems() == []`; no path of `_wording_files()` ends with `notes.local.md`; one path ends with `README.md` |
| `test_untracked_file_that_is_not_ignored_is_reported` | `draft.md` is untracked, ignored by nothing, and holds the phrase | the reduced problems are `[("draft.md", 1)]` |
| `test_tracked_file_matching_an_ignore_pattern_is_reported` | `.gitignore` holds `*.local.md`; `kept.local.md` holds the phrase and is added with `git add -f`; `notes.local.md` holds the phrase and is untracked | the reduced problems are `[("kept.local.md", 1)]` |
| `test_file_under_an_ignored_directory_is_not_reported` | `.gitignore` holds `scratch/`; `scratch/bad.md` holds the phrase; `draft.md` is untracked, ignored by nothing, and holds the phrase | the reduced problems are `[("draft.md", 1)]` |
| `test_parse_ignored_entries_splits_directories_and_files` | the output `"a/b/\0c/d\0\0"` | `({"a/b/"}, {"c/d"})` |
| `test_drop_ignored_files_keeps_lookalike_paths` | directories `{"docs/evidence/"}`, files `{"backend/coverage.json"}`, a temporary root; the candidates `docs/evidence/x.md`, `docs/evidence2/x.md`, `backend/coverage.json`, `src/a.py` in that order | the kept candidates, as relative POSIX paths, are `["docs/evidence2/x.md", "src/a.py"]` |
| `test_main_exits_two_when_git_fails` | `subprocess.run` of the module replaced by one that returns code 128 with `fatal: not a git repository` on stderr | `main() == 2`; that text is on stderr |
| `test_main_exits_two_when_git_is_missing` | `subprocess.run` of the module replaced by one that raises `FileNotFoundError` | `main() == 2` |
| `test_repository_gate_passes` | the real repository, nothing replaced | `main() == 0` |

The two `main()` cases leave the module's roots untouched: the count checks run against the real `docs/` and pass, the scope step fails, and the exit code is what the case asserts.

### §3.3 Mutation matrix (one row per clause of §1; observed by the main agent on the code of `0ad9a1b`, then reverted)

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

Observed: seventeen rows, every one red on the cases named, each failure on the assertion of its clause. The first version of this table named incomplete sets for four rows (1, 2, 4 and 14) and had no row for the order of the kept candidates or for git's stderr in the failure message; the first run of row 10 covered one of its two branches, which are rows 10 and 17 now.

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

Acceptance narrative for the LEDGER: "The wording scan of the document gate decides its scope by git: after its walk-time filters it asks git, in one run, for the untracked entries that are ignored, and drops every candidate that is one of them or lies under one of them. An ignored file is never scanned; an untracked file that is not ignored is still scanned; a tracked file is scanned even when it matches an ignore pattern. When git cannot be run or fails, the gate exits 2 instead of guessing. Nine cases pin this on real temporary repositories; seventeen mutants each turn the case of their clause red."

The two checks that no gate runs for this book were made by hand on the main agent's machine, where ignored files exist:

- The summary line's file count went from 938 before the slice to 869 after it.
- A second list was derived without the script's filter — every path of `git ls-files --cached --others --exclude-standard` that has a scanned suffix or one of the two extensionless names — and compared with `_wording_files()`: 870 against 869, the one difference being `scripts/check_doc_counts.py` itself, which the script excludes by its existing rule. No ignored file is scanned and no other file was dropped.

---

## §5 Risks and mitigations

1. **The gate now needs git.** Outside a git worktree it exits 2 with a message that says why. `check_hash_roots.py` in the same `gates` chain has needed git since it exists, so the chain gains no requirement.
2. **The file count of the summary line varies by machine.** It always did — it counts what lies in the tree — and it now excludes ignored files, so a clean checkout and a working copy differ by less.
3. **A tracked file under an ignored directory.** Git does not collapse a directory that holds tracked content, so no entry covers the file and it stays scanned — measured (§0.2).
4. **A checked-out submodule.** Its files are neither listed nor dropped; they are scanned as they are today.
5. **The walk still enters ignored directories it has no name for**, such as `.mypy_cache`: the enumeration costs what it costs today, and the files are dropped afterwards.
6. **A file created between git's listing and the walk** can be judged by a listing that does not know it — the same class as any gate that reads a tree somebody is changing.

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
| i | The book's §1 said correctness does not depend on the hand-written lists without qualification | Reworded: whether a candidate is scanned is decided by git alone; the lists only shorten the walk |

Rows 1–16 and the control were run on `0ad9a1b`; row 17 on the next commit, whose script and test file are byte-identical to those of `0ad9a1b`.

### Oracle reviews

Recorded when they happen.
