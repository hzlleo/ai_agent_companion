# The core memory block's default cap rises to 8192 (T64)

## 0. Summary

The core memory block (【自我认知】) composes at most 2400 characters by default — one whole 2000-character block; a persona with four full blocks loses three of them at the prompt. The user's decision, 2026-12-15 evening: **8192**. One constant changes; the compose floor follows it (9702 → 15494); every number that restated the old default moves with it; and a chat-serving entry whose input cap is 15494 or less is now refused at load, where before the line was 9702.

## 1. Measured before the fix (main agent; tree `2b5a6e3`)

**1.1 Today.** `probe_pre.log` (`/tmp/opencode/t64-probe/`): `CORE_MEMORY_COMPOSE_MAX_CHARS` is 2400 (`llm/limits.py:97`), `ComposeBlockSettings().core_memory_max_chars` is 2400, the floor `chat_compose_floor()` is 9702, the fixed templates are 602.

**1.2 The worst case.** Four full blocks of 2000 characters rendered without any cap: 8041 characters unlocked, 8057 locked (8028 and 8044 tokens).

**1.3 The brim-full system prompt.** Under the cap 2400: 9665 tokens against the floor 9702 — 37 to spare — and one whole 2000-character body in the prompt. Under the cap 8192: 15311 tokens against 15494 — 183 to spare — and all four bodies.

**1.4 The entry rule.** A chat-serving entry's `max_input_tokens` must exceed the floor (`affords_chat_compose`, `llm/limits.py:355-368`). Under 2400: 8192 refused, 12288 and above pass. Under 8192: 8192 and 12288 refused, 16384 and above pass; the first passing cap is 15495, the last refused 15494.

**1.5 The example config.** `example_input_caps.log`: `backend/config.example.yaml` carries input caps of 122880 (three occurrences, one a commented sample), 61440 (one), 7168 (two) and 8192 (one); the chat-serving entry sits at 122880, and the dream entry, the two multimodal fallback endpoints (61440 and 7168 — they carry no role), the look_at entry (7168) and the embed entry (8192) are not judged. None is affected.

**1.6 Where the old default is written** (the exploration's lists, `/tmp/opencode/t64-probe/pins.md`): the constant (`llm/limits.py:97`) and the two places that name it — the settings field's default (`:137-139`) and the no-settings fallback of `compose_block_caps` (`:173`); the renderer's default and docstring (`chat/prompts.py:603`, `:611-612`, `:619`); the test environment's override (`backend/src/conftest.py:515`); the generated template (`backend/.env.example:860`) and the generated row (`docs/backend/config.md:78`); `docs/backend/chat.md:109-110`, `:459`, `:468`; `docs/backend/persona.md:853-855`.

**1.7 The tests that pin the old numbers.** The default itself: `test_llm_limits.py:153`, `test_config_settings.py:448`. Numbers derived from it: `test_llm_limits.py:177-178`, `:310-311`, `test_chat_service.py:823-824`, `test_config_model_entry.py:920-922`. Fixtures of chat-serving entries below the new floor: `test_config_wizard.py:2408`, `:3265`, `:3791`, `:3867`, `:3942`, `:4073`; `test_models_api.py:1077`, `:1166` — and two the exploration did not name, `test_config_wizard.py:2777` and `:3417-3418` (an input of 14336), found by the implementer when the six-file gate failed on them.

**1.8 What follows by itself.** The wizard's placeholder for a chat-serving gap entry is the floor plus one (`config/wizard_limits.py:750`); the intimate channel's and the default endpoint's judgments are written against the function, and so are their tests.

## 2. Design

**2.1 One constant.** `CORE_MEMORY_COMPOSE_MAX_CHARS` becomes 8192; its comment says why — four full blocks, 8057 characters at the worst.

**2.2 What restates the default moves with it.** The renderer's docstring; the test environment's override; the generated template and the generated row; the three numbers of `chat.md` and the sentence of `persona.md`.

**2.3 The tests re-pinned by measurement.** The three of `test_llm_limits.py` (the default, the floor, the brim-full composition); the template claim; the chat rule's default leg; the core-memory compose case — under the default both blocks are whole, and the 380-character second block stays pinned under an explicit cap of 2400.

**2.4 Two cases the decision adds.** Four full blocks fit under the default; a chat entry with a 12288 input cap is refused under the default floor, the refusal naming the floor.

**2.5 The fixtures raised.** Every chat-serving fixture at 12288 rises above 15494, its triple kept consistent (context at least input plus output).

**2.6 The documents.** `chat.md`'s three numbers and `persona.md`'s sentence; the README's upgrade note gains the consequence — a chat entry whose input cap is 15494 or less is refused at load; raise the cap, or lower the block's cap with `COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS`.

**2.7 What does not change.** The other four caps and the fixed-template constant. The rule itself — strictly above the floor. Entries that do not serve chat (they are never judged). Every deployment whose chat entries' input caps exceed 15494.

## 3. Whitelist

**Source.** `backend/src/packages/harness/llm/limits.py`; `backend/src/packages/harness/chat/prompts.py` (its docstring only); `backend/src/conftest.py` (the one value).

**Generated, never hand-edited.** `backend/.env.example`; the generated table of `docs/backend/config.md`.

**Documents.** `docs/backend/chat.md`; `docs/backend/persona.md`; `README.md`.

**Tests.** `test_llm_limits.py`; `test_config_settings.py`; `test_config_model_entry.py`; `test_chat_service.py`; `test_config_wizard.py`; `test_models_api.py`.

**Not allowed.** Any other source file. The other four caps. Any baseline. Git. The frontend.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- The default 8192; the floor 15494 (2000 + 1500 + 8192 + 1200 + 2000 + 602).
- The brim-full system prompt under the default: 15311 tokens; its length in characters is to be measured and reported.
- The first passing input cap 15495; the last refused 15494.
- The template's default for the key reads `8192`.

**4.2 Cases.** Each asserts structure and machine values; no test name or docstring carries a slice identifier or a case code; a docstring that calls 4400 「抬到」 is no longer true under an 8192 default and is reworded. A number that appears verbatim in the implementation is not asserted as a literal inside an `assert` unless it is the measured value the case exists for.

*L — `test_llm_limits.py`*

| id | case | what it pins |
|---|---|---|
| L1 | `test_compose_block_settings_defaults_env_and_bounds` | the default is 8192; the env override and the bounds legs unchanged |
| L2 | `test_chat_compose_floor_follows_the_block_settings` | the floor is 15494 with no settings and with the default settings; the 4400 legs unchanged |
| L3 | `test_chat_compose_constants_match_the_chat_composition` | the brim-full composition under the default: 15311 tokens and the measured length, still below the floor |

*C — `test_config_settings.py`*

| id | case | what it pins |
|---|---|---|
| C1 | `test_the_block_keys_are_registered_and_claimed` | the template's default for `COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS` is `8192`; the other four unchanged |

*E — `test_config_model_entry.py`*

| id | case | what it pins |
|---|---|---|
| E1 | `test_the_chat_rule_follows_the_block_settings` | with the test environment's override removed, 15495 passes and 15494 is refused; the 4400 legs unchanged |
| E2 | `test_a_chat_entry_with_a_small_input_cap_is_refused_under_the_default_floor` | a chat entry with input cap 12288: `CONFIG_INVALID`, the floor in the message |

*S — `test_chat_service.py`*

| id | case | what it pins |
|---|---|---|
| S1 | `test_compose_core_memory_block_follows_the_block_settings` | under the default both blocks are whole; under a cap of 2400 the first is whole and the second renders 380 characters |
| S2 | `test_four_full_blocks_fit_under_the_default_cap` | four 2000-character bodies in the system prompt, under the default settings |

*F — the fixtures raised (named by their line in §1.7)*

| id | case | what it pins |
|---|---|---|
| F1 | the ten fixtures of `test_config_wizard.py` and `test_models_api.py` | each chat-serving entry's input cap above 15494, its triple consistent; the tests' own assertions unchanged in meaning |

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices. The table is the measured one (§6); the list first written here by hand was corrected by the runs.

| # | mutation | must turn red |
|---|---|---|
| 1 | the constant is left at 2400 | L2, L3, S1, S2, E2 — and six entry and wizard cases that build an entry from the no-settings floor and hand it to the container, which judges by the configured floor |
| 2 | the no-settings fallback of `compose_block_caps` is left at 2400 | L2, L3, S1, S2, E1, E2 — and the same six |
| 3 | the test environment's override is left at 2400 | L1, L2, E2 — and nine such cases, the other way round |
| 4 | the template is not regenerated | C1 |

The first three mutations make the no-settings floor and the configured floor diverge; the existing cases that compare the two are their inherent collateral, named one by one in the rows file.

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the six test files. From the root: `python3 scripts/count_sync_tests.py --enforce`, `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The other four caps.** Their defaults stay; the floor moves by this one alone.
- **The margin at the floor.** An entry whose input cap sits just above the floor cannot hold the 5% input reserve when every block is full — true before at 9702 and true now at 15494.
- **A 16k-class model that served chat.** It is refused from this slice on; the operator lowers the block's cap with the env key or gives the entry a larger input cap.

## 6. Record of the work and the review rounds

**Status.** Delivered on `a2f4d8d`; the first round's four findings corrected in this book and in the ledger; the second round's two findings corrected in this book; the third round passed on `146eb72`. Measured before the fix on `2b5a6e3` (`/tmp/opencode/t64-probe/probe_pre.log`, `example_input_caps.log`).

**The delivery.** One implementer (deep-low); its report is kept in `.omo/handoff/t64/impl-report.md`. Fourteen files, all inside §3 — three source files, two generated, three documents, six test files. It confirmed the expected values of §4.1 by a command of its own: the default 8192, the floor 15494, the brim-full prompt at 15311 tokens and 15605 characters (the length this book left to be measured), four whole bodies, 183 to spare, the first passing cap 15495 and the last refused 15494; it found no discrepancy. It declared one deviation: §1.7's list of fixtures was short by two — `test_config_wizard.py:2777` and `:3417-3418` — which the six-file gate refused until they were raised under F1's own rule; the list above now names them. Its gates: `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `conftest-env` (253 keys), `docs-truth`, `doc-counts`, `surface-check`, the six test files — 465 passed; the sync-test ratchet and the root `gates`, both exit 0.

**The intake.** The source diffs read against §2: the constant and the two lines of its comment (`llm/limits.py:96-98`); the renderer's docstring (`chat/prompts.py:619`); the test environment's override (`backend/src/conftest.py:515`). The documents: the three numbers of `chat.md`, the sentence of `persona.md`, and the README's sentence — a chat entry whose input cap is 15494 or less is refused at load; raise the cap, or lower the block's cap with `COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS`. Every assertion line the six test diffs removed was matched to a line of the report: the re-pins the book names, S1's 380-character pair moved under an explicit cap, the fixtures' values, and the four docstrings that restated the old numbers; nothing was removed without being reported.

**Where the delivered code stands**, on `a2f4d8d`: `llm/limits.py` — the comment at `:96-97`, the constant at `:98`, the settings field's default at `:138-140`, the no-settings fallback at `:174`; `chat/prompts.py:619`; `backend/src/conftest.py:515`; `backend/.env.example:860`; `docs/backend/config.md:78`; `docs/backend/chat.md:109`, `:459`, `:468`; `docs/backend/persona.md:853`; `README.md:78`.

**The cases.** Nine rows — eight tests and F1: `test_llm_limits.py:148` (L1), `:175` (L2), `:271` (L3); `test_config_settings.py:439` (C1); `test_config_model_entry.py:911` (E1), `:940` (E2); `test_chat_service.py:815` (S1), `:837` (S2); and F1, the ten fixtures, by their lines in §1.7.

**Verified by the main agent on the delivered tree** (`/tmp/opencode/t64-probe/gatesD/`): `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `docs-truth`, `doc-counts`, `conftest-env`; the six test files — 465 passed (`six.log`); the whole suite with coverage — 4543 passed, 24 groups (`coverage.log`; main: 4541); the hash-roots closed set — 932 files; the assertion baseline refreshed to 260 files, asserts 12469 and raises 943 (was 12466 and 941); the root `gates` exit 0. The commit holds 15 files, 101 insertions and 61 deletions.

**The matrix.** `.omo/handoff/t64/rows_t64.py` through the executor of the earlier slices (`build_t64.py`, the sandbox `/tmp/opencode/t64`). Baseline, no mutation: 465 passed. The first run (`/tmp/opencode/t64-probe/matrix-run1.log`): row 4 consistent; rows 1 to 3 turned red their cases and more — E2 under row 1, E1 and E2 under row 2, and, under each of the three, existing cases that build an entry from one floor and hand it to a container judging by the other (six, six and nine). The lists completed by what the run showed (`matrix-run2.log`: four rows consistent). The counts of red, rows 1 to 4: 11 / 12 / 12 / 1.

**Review round 1 — FAIL (tree `8355e79`; P2 ×1, P3 ×3, no P1; by its own count 21 calls, of the 22 its brief allowed; 65 tool parts in 22 tool-bearing messages by the export (`/tmp/opencode/t64-probe/recount-r1.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/t64/oracle-round-1.md`, byte-identical with it (`reports-identical.log`). It held the scope, the constant and its comment, every place that names the constant, the override, the two generated surfaces, the documents (no other sentence under `docs/backend/` or in the README carries 2400 or 9702 for this cap), the eight tests and the ten fixtures, the matrix, and every figure of §6 it re-derived but one — the count of cases, its first finding; two figures it named as not re-derived (main's 4541, the baseline's former counts); it ran the six files (465 passed) and the checker. Four findings, each checked against the tree and the logs before it was acted on and each true:

1. **P2 — §6 said 「**The cases.** Eleven」; the book's tables hold nine rows — eight tests and F1** (eighteen as tests plus fixtures); no reading yields eleven. The count was carried over from the book's first draft and repeated in two commit messages (`467764f`, `8355e79`), which cannot be changed. *Corrected:* nine rows.
2. **P3 — §4.2's row E1 said 「under the test environment」; the case removes the test environment's override before that leg and reads the built-in default** — also why the matrix's third row does not require E1 red. *Corrected:* with the override removed.
3. **P3 — §1.5 gave the example config's counts as declarations; they are occurrences** — one of the three 122880 a commented sample, and of the two 7168 one a multimodal fallback endpoint that carries no role. The conclusion stands. *Corrected* above.
4. **P3 — the debt table's T64 row drew the refused line at 15493; the rule refuses 15494 too.** The wording predates the slice; *corrected* in the ledger with this record.

It named as not checked: the implementer's name (carried by the session that dispatched it, not by the tree); three gate logs the book cites without numbers; that the two generated files were written by their generators (one value changed in each); the context lines of five wizard fixtures; and that the rows file's anchors occur once each.

**Review round 2 — FAIL (tree `615811a`; P2 ×1, P3 ×1, no P1; by its own count 22 calls — the whole of its budget; 38 tool parts in 8 tool-bearing messages by the export (`/tmp/opencode/t64-probe/recount-r2.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/t64/oracle-round-2.md`, byte-identical with it (`reports-identical.log`). It held three of the first round's four corrections, the first round's record — its counts, its restatements, its list of what was left unchecked —, the Status line for three of the four findings, the rows file's four anchors (each once in its source), the three gate logs and five wizard fixtures; it ran the six files (465 passed) and the checker. Two findings, each checked against the tree and the reports before it was acted on and each true:

1. **P2 — the clause that had corrected the first round's third finding described the example config wrongly again:** two multimodal fallback endpoints exist (61440 and 7168, neither with a role), and the second 7168 is the look_at entry itself, which carries a role. *Corrected* in §1.5.
2. **P3 — the first round's record credited that round with holding every figure of §6 but one; its report left two figures not re-derived** (main's 4541 and the baseline's former counts). *Corrected:* it re-derived every figure but one and named two as not re-derived.

It named as not checked: main's 4541 and the baseline's former counts — both carried by the previous slice's logs (`/tmp/opencode/t63-probe/verify-slice.log`: 4541 on the tree that merged as `f97e418`; `/tmp/opencode/t63-probe/gatesF/baseline.log`: 12466 and 941); that the two generated files were written by their generators; the exit statuses of the three gate logs — the thirteen exit codes of that run are now in `gatesD/rc.log`, every one 0; the role lines of four wizard fixtures; the parenthetical about the implementer's name; and which commit changed the ledger's line (`f9aeb71`: the ledger one line, the book seventeen).

**Review round 3 — PASS (tree `146eb72`; no finding — no P1, no P2, no P3; by its own count 22 calls — the whole of its budget; 42 tool parts in 10 tool-bearing messages by the export (`/tmp/opencode/t64-probe/recount-r3.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/t64/oracle-round-3.md`, byte-identical with it (`reports-identical.log`). It held both of the second round's corrections, every sentence added since that round, the three closures the second round's record cites, and what that round had named as not checked and is within reach — the tree of the earlier full run is main's code (the ledger alone between `8fc11c8` and main), and the four wizard fixtures are each one chat-serving entry at 16384; it named no claim the tree does not support; it ran the six files (465 passed) and the checker. One remark, not a finding: a verb in the first round's record did not reach the two figures that round had left not re-derived unless its clause was read as all but one and two; *made plain* above. It named as still open: that the two generated files were written by their generators, and the implementer's name — both outside the tree.

**Passing round.** The third dispatch, on `146eb72`; the code it covers is at `a2f4d8d`. After the passing round the tree changed by that one clause of the first round's record, this record and the Status line; from here it changes only — once the pull request is open — by the slice's record in the ledger.
