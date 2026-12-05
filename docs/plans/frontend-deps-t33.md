## Summary (7 lines)

1. Scope: ledger T33 — `npm audit` reports seven vulnerabilities in the frontend's development toolchain: six moderate (`minimatch` 7.0.0–11.0.7, pulled in by `@typescript-eslint/typescript-estree` 8.72.2, and the five `@typescript-eslint/*` packages that depend on it) and one critical (`cross-spawn` 7.0.0–7.1.0, a dependency of `eslint` 9.39.5; its three advisories concern Windows only). The user chose a separate micro slice: upgrade the dependencies, commit the lock file, bring the audit to zero. Branch `chore/frontend-deps-t33` on main `2f10c16`; slice name `frontend-deps`.
2. The fix is one command on the lock file: `npm audit fix --package-lock-only` — thirteen lock entries change version, one is added, none is removed, the root entry gains the `engines` metadata, and `frontend/package.json` does not change (measured in §0.2). No source file changes.
3. The install task is `npm ci`, which never writes the lock file (a decision of the gate-inputs slice), so the upgraded lock has to be produced explicitly and committed; that is what this slice does.
4. Nothing in the application bundle is affected: every changed package is a lint or type-check tool. The risk the slice guards against is a new lint rule in the `@typescript-eslint` 8.74 line — the lint step must stay clean without any rule being disabled.
5. The lock file is part of the evidence hash, so every sha8 computed after this slice moves; expected, and the only effect outside `frontend/`.
6. Commits as landed: task book first; then the lock file and the README sentence (no test is added, so no baseline is refreshed); review rounds as they happen; LEDGER last.
7. Red evidence is the audit count itself (seven before, zero after) and CI's install step, which is `npm ci` on the committed lock.

---

## §0 Background and measured data

### §0.1 Why this is a root fix

The advisories live in third-party code the repository cannot patch; the root fix is to depend on versions that do not carry them, recorded in the lock file the install step honours. Suppressing the audit output or pinning overrides would be the symptom patch.

### §0.2 Measured facts (main agent; tree `2f10c16`; Node v22.23.5, npm 10.9.9)

- `cd frontend && pixi run npm audit` → `7 vulnerabilities (6 moderate, 1 critical)`. All seven carry `fixAvailable: true` without a Semver-major change: the `@typescript-eslint/eslint-plugin` / `parser` 8.72.2 chain (five entries, all through `minimatch` 10.2.6) and `cross-spawn` 7.0.6 under `eslint`.
- `npm audit fix --dry-run` reports "added 88, changed 13" — the added count is dry-run bookkeeping. The real change was measured on a scratch copy of `package.json` + `package-lock.json` outside the repository (`npm audit fix --package-lock-only --ignore-scripts --no-fund`):
  - `package.json`: byte-identical afterwards.
  - `package-lock.json`: thirteen entries change version — `@typescript-eslint/*` (ten entries: eslint-plugin, parser, project-service, scope-manager, tsconfig-utils, type-utils, types, typescript-estree, utils, visitor-keys) 8.72.2 → 8.74.0; `brace-expansion` 5.0.13 → 5.1.2; `cross-spawn` 7.0.6 → 7.1.2; `minimatch` 10.2.6 → 11.0.10 — one entry is added (`@isaacs/nonrecursive-glob-match` 1.1.0), none is removed. The root entry (`packages[""]`) gains the `engines` metadata npm always writes (`{"node": ">=22 <23"}`, the value in `package.json`) — the scratch probe compared versions only and missed it; the committed lock is thereby the fixed point of npm's own writers, which the install task (`npm ci`) never touches.
  - `npm audit` on the result → `0 vulnerabilities`.
- `frontend/pixi.toml:32-33`: `install = { cmd = "npm ci", … }` with the comment that names the manual `npm install` for dependency changes. CI installs with the same task (`.github/workflows/ci.yml:144-145`) and caches `~/.npm`.
- `frontend/README.md:107` documents the install task: ``| `pixi run install` | `npm ci`（按 `package-lock.json` 精确安装，不改写锁文件；增删依赖时手动 `npm install <包>` 后把锁文件一并提交） |``.
- The lock file has 629 `node_modules/` entries; its last change on main is commit `d145947`.
- Frontend checks the slice relies on: `pixi run lint` (`tsc --noEmit` + `eslint src/`), `pixi run coverage` (717 cases at 96.11 % on `2f10c16`), `pixi run build`.

### §0.3 Out of this slice

Everything else in `frontend/`; the other three lock files (`pixi.lock` of the three workspaces), whose upgrade is a separate decision; the backend.

---

## §1 Design decisions

**Decision — the command.** `cd frontend && pixi run npm audit fix --package-lock-only --ignore-scripts --no-fund`: lock-only, so `node_modules` is not touched by the fix and the install step (`npm ci`) is what proves the new lock installs. `--force` is forbidden — a Semver-major upgrade is not this slice.

**Decision — the order of operations.** fix → `npm ci` (installs exactly the committed-to-be lock) → `npm audit` (zero) → `lint` → `coverage` → `build`. If lint reports new violations from the upgraded plugin, stop and report them; do not disable a rule, add an override or pin the old version — that is a finding for the user.

**Decision — the README sentence.** Line 107 of `frontend/README.md` becomes ``| `pixi run install` | `npm ci`（按 `package-lock.json` 精确安装，不改写锁文件；增删依赖时手动 `npm install <包>`、修安全告警时手动 `npm audit fix --package-lock-only`，都把锁文件一并提交） |``.

**Rejected**

- (a) `npm audit fix` without `--package-lock-only`: rewrites `node_modules` in the working tree as well; the install step should be the only thing that does that.
- (b) `npm audit fix --force`: Semver-major changes, outside the user's choice.
- (c) an `.npmrc` override or an audit ignore: hides the advisory instead of removing the vulnerable code.

---

## §2 Implementation checklist

### §2.1 `frontend/package-lock.json` — regenerated by the command of §1, never edited by hand

### §2.2 `frontend/README.md` — line 107 only

---

## §3 Verification

### §3.1 Commands (the implementer runs these, in this order, from `/home/hzlleo/Documents/Projects/自建大肥鱼/ai_agent_companion/frontend`)

1. `pixi run npm audit fix --package-lock-only --ignore-scripts --no-fund`
2. `pixi run npm ci`
3. `pixi run npm audit` → last line `found 0 vulnerabilities`
4. `pixi run npm ls @typescript-eslint/parser minimatch cross-spawn --depth=3` → `@typescript-eslint/parser@8.74.0`, `minimatch@11.0.10`, `cross-spawn@7.1.2` present and no second copy of `minimatch@10.2.6`
5. `pixi run lint` → exit 0
6. `pixi run coverage` → exit 0, 717 passed, lines ≥ 96 %
7. `pixi run build` → exit 0

### §3.2 Expected results

| Check | Expected |
|---|---|
| `package.json` | unchanged |
| `package-lock.json` | exactly the change of §0.2: thirteen entries at the new versions, one entry added, none removed, and the root entry's `engines` metadata |
| audit | `found 0 vulnerabilities` |
| lint / coverage / build | clean / 717 passed at ≥ 96 % / exit 0 |

A lint violation, a failing case or a build failure after the upgrade is a stop-and-report finding, not something to fix in this slice.

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Lock diff | `git diff --stat -- frontend/package-lock.json`; a script that compares the two lock files' `packages` maps entry by entry | thirteen entries changed by version, one added, none removed, the root entry's `engines` metadata — fifteen keys in all — `package.json` untouched |
| Audit | `cd frontend && pixi run npm audit` | `found 0 vulnerabilities` |
| Frontend checks | `pixi run lint`; `pixi run coverage`; `pixi run build` | clean; 717 passed at 96.11 %; exit 0 |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` | exit 0 (hash-roots consistent: the lock is tracked and hashed) |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice frontend-deps` | 8/8 PASS on the final tree |
| CI | the pull request's "Frontend (lint + tests + coverage + build)" job, which runs `npm ci` on the committed lock | green |

Acceptance narrative for the LEDGER: "The frontend lock file now pins versions without the seven entries `npm audit` reported — the `@typescript-eslint` 8.74 line, `minimatch` 11.0.10 and `cross-spawn` 7.1.2; the audit is at zero, the lint stays clean without a disabled rule, and the 717 frontend cases and the production build are unchanged."

---

## §5 Risks and mitigations

1. **A new lint rule in `@typescript-eslint` 8.74.** Mitigation: the lint step runs on the upgraded plugin before anything is committed; a new violation stops the slice for the user's decision.
2. **`minimatch` moves a major version inside `typescript-estree`.** It is that package's own declared range; `tsc --noEmit` and the lint step exercise it.
3. **The evidence hash moves.** Expected: the lock file is hashed.
4. **The advisories sit in development tools.** The seven entries `npm audit` lists trace back to five advisories: the three `cross-spawn` ones are command or argument injection on Windows; the two `minimatch` ones are one denial of service and one correctness problem of `minimatch.escape()`. They are fixed because the user decided so and the fix is non-breaking, not because the deployed bundle was exposed.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 apply in full.
- Touch only `frontend/package-lock.json` (through the command) and `frontend/README.md` (line 107). No other file, no new file. No git command of any kind.
- Run only the seven commands of §3.1, in that order. Never `npm install`, never `--force`, never an edit to `package.json` or to the lock file, never a lint override, never a disabled rule.
- **1.5 / 15.x**: the README sentence is replaced as quoted; read the row first.
- **16**: nothing is written under `docs/evidence/` by the implementer.
- Do **not** run `verify-slice`, `gates`, or the backend's commands — the main agent does that.
- If any command's result differs from §3.2, stop and report the actual output.

---

## §7 Review record

### Oracle review, round 1 — `2f10c16..9e77db1` (13 minutes, read-only)

Verdict **PASS**: 0 P0, 0 P1, 0 P2, 3 P3. The reviewer re-ran the audit on both lock files, compared the two `packages` maps entry by entry (the `integrity` and `resolved` values of the 13 changed and the 1 added entry all match the registry), ran lint itself, read the evidence file and recomputed its aggregate hash (`89a2a109`, equal), and confirmed that no suppression exists in the places it read (`package.json`, `pixi.toml`; the audit's dependency count, 629, equals the lock's entry count — `frontend/.npmrc` was not read) and that the advisories are gone from the resolved tree, not only from the audit output. The verdict said the tree `9e77db1` could go to the pull request as it was, with the §4 CI row still open before the merge; it had not seen any later change to the task book's wording, this record included.

| Finding | What it was | Disposition |
|---|---|---|
| P3 | The task book called all seven advisories "Windows only"; the two `minimatch` ones are platform-independent — a denial of service and a correctness problem of `minimatch.escape()` | Fixed (Summary 1, §5.4) |
| P3 | "Thirteen entries" was counted by version only; with the root entry's `engines` metadata fourteen entries change and one is added, and §4's comparison column read as if it compared whole maps | Fixed (Summary 2, §4); the count is stated as thirteen by version plus the root entry |
| P3 | Two sentences of the LEDGER describe the moderate advisories as sitting in a direct dependency `typescript-eslint` 6.16.0 — that number is the lower bound of the affected range, and no such package is installed — and one sentence of the `npm ci` decision still says the lock is not a fixed point of npm's writers | To fix with the LEDGER batch that follows the final review |

Observations the reviewer raised without asking for action: `@typescript-eslint/typescript-estree` 8.74.0 declares an optional peer (`@typescript/native` ≥ 7.1.0) that is not installed and changes nothing; `minimatch` 11 narrows its engines to Node 20 or ≥ 22 (this project pins ≥ 22 < 23); `eslint` 9.39.5 is marked deprecated upstream (latest 10.16.0) — that predates the slice, and a move to 10 is a Semver-major change, so it is put to the user as a ledger observation. The upgraded lint preset added one rule (`no-unsafe-class-instance-assignment`) and changed three; this repository has zero violations and no disabled rule.

### Oracle review, round 2 — `9e77db1..6eeb3b4` (a narrow review of the documentation delta, 8 minutes, read-only)

Verdict **PASS**: 0 P0, 0 P1, 0 P2, 3 P3. The tree `6eeb3b4` could go to the pull request as it was, with the §4 CI row still open before the merge. The reviewer allowed the closing batch without a third round on the condition that it consist only of the three corrections in its wording, this record and the LEDGER edits it listed.

The reviewer verified: between `9e77db1` and `6eeb3b4` only the task book changed — the lock, `frontend/README.md:107` and `package.json` are byte-identical to the tree that passed round 1, and `package.json` has no diff in the whole slice; the thirteen changed versions, the added `@isaacs/nonrecursive-glob-match` 1.1.0, the zero removals and the root entry's `engines` value match Summary 2 and §0.2; the `integrity` and `resolved` values of the fourteen changed-or-added entries equal the registry metadata saved in round 1 (re-run offline); the old lock audits `moderate 6 / critical 1 / total 7` and the new one `total 0`, and the audit's dependency count (629 / 630) equals the two locks' `node_modules/` entry counts; the verdict line, the duration, the range, the three findings and the four observations of the round-1 record match its round-1 report; Summary 6 matches the commit order, and the slice contains no test and no baseline file.

The three P3s — the total of differing lock keys (fifteen: thirteen changed, one added, the root entry), three sentences of the round-1 record that said more than the round-1 report had established, and the relation between the seven audit entries and the five advisories — are corrected in the wording the reviewer gave.

The reviewer could not verify: `frontend/.npmrc` (not read in either round — the safety net blocks it); the §4 CI row (the branch was not pushed, no pull request existed); it ran no npm or pixi command in this round, so the audit count, lint, coverage, build, `gates` and `verify-slice` rest on round 1's results; the `eslint` deprecation and its latest version were not re-measured; "the lock is a fixed point of npm's writers" still rests on reading the source only.
