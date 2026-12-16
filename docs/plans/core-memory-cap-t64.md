# The core memory block's default cap rises to 8192 (T64)

## 0. Summary

The core memory block (【自我认知】) composes at most 2400 characters by default — one whole 2000-character block; a persona with four full blocks loses three of them at the prompt. The user's decision, 2026-12-15 evening: **8192**. One constant changes; the compose floor follows it (9702 → 15494); every number that restated the old default moves with it; and a chat-serving entry whose input cap is 15494 or less is now refused at load, where before the line was 9702.

## 1. Measured before the fix (main agent; tree `2b5a6e3`)

**1.1 Today.** `probe_pre.log` (`/tmp/opencode/t64-probe/`): `CORE_MEMORY_COMPOSE_MAX_CHARS` is 2400 (`llm/limits.py:97`), `ComposeBlockSettings().core_memory_max_chars` is 2400, the floor `chat_compose_floor()` is 9702, the fixed templates are 602.

**1.2 The worst case.** Four full blocks of 2000 characters rendered without any cap: 8041 characters unlocked, 8057 locked (8028 and 8044 tokens).

**1.3 The brim-full system prompt.** Under the cap 2400: 9665 tokens against the floor 9702 — 37 to spare — and one whole 2000-character body in the prompt. Under the cap 8192: 15311 tokens against 15494 — 183 to spare — and all four bodies.

**1.4 The entry rule.** A chat-serving entry's `max_input_tokens` must exceed the floor (`affords_chat_compose`, `llm/limits.py:355-368`). Under 2400: 8192 refused, 12288 and above pass. Under 8192: 8192 and 12288 refused, 16384 and above pass; the first passing cap is 15495, the last refused 15494.

**1.5 The example config.** `example_input_caps.log`: `backend/config.example.yaml` declares input caps of 122880 (three), 61440 (one), 7168 (two) and 8192 (one); the chat-serving entries sit at 122880 and the 7168 / 8192 entries are not judged (look_at and embed). None is affected.

**1.6 Where the old default is written** (the exploration's lists, `/tmp/opencode/t64-probe/pins.md`): the constant (`llm/limits.py:97`) and the two places that name it — the settings field's default (`:137-139`) and the no-settings fallback of `compose_block_caps` (`:173`); the renderer's default and docstring (`chat/prompts.py:603`, `:611-612`, `:619`); the test environment's override (`backend/src/conftest.py:515`); the generated template (`backend/.env.example:860`) and the generated row (`docs/backend/config.md:78`); `docs/backend/chat.md:109-110`, `:459`, `:468`; `docs/backend/persona.md:853-855`.

**1.7 The tests that pin the old numbers.** The default itself: `test_llm_limits.py:153`, `test_config_settings.py:448`. Numbers derived from it: `test_llm_limits.py:177-178`, `:310-311`, `test_chat_service.py:823-824`, `test_config_model_entry.py:920-922`. Fixtures of chat-serving entries at 12288: `test_config_wizard.py:2408`, `:3265`, `:3791`, `:3867`, `:3942`, `:4073`; `test_models_api.py:1077`, `:1166`.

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
| E1 | `test_the_chat_rule_follows_the_block_settings` | under the test environment 15495 passes and 15494 is refused; the 4400 legs unchanged |
| E2 | `test_a_chat_entry_with_a_small_input_cap_is_refused_under_the_default_floor` | a chat entry with input cap 12288: `CONFIG_INVALID`, the floor in the message |

*S — `test_chat_service.py`*

| id | case | what it pins |
|---|---|---|
| S1 | `test_compose_core_memory_block_follows_the_block_settings` | under the default both blocks are whole; under a cap of 2400 the first is whole and the second renders 380 characters |
| S2 | `test_four_full_blocks_fit_under_the_default_cap` | four 2000-character bodies in the system prompt, under the default settings |

*F — the fixtures raised (named by their line in §1.7)*

| id | case | what it pins |
|---|---|---|
| F1 | the eight fixtures of `test_config_wizard.py` and `test_models_api.py` | each chat-serving entry's input cap above 15494, its triple consistent; the tests' own assertions unchanged in meaning |

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices.

| # | mutation | must turn red |
|---|---|---|
| 1 | the constant is left at 2400 | L1, L2, L3, S2, E2 |
| 2 | the no-settings fallback of `compose_block_caps` is left at 2400 | L2, S2 |
| 3 | the test environment's override is left at 2400 | L1, E1, E2 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the six test files. From the root: `python3 scripts/count_sync_tests.py --enforce`, `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The other four caps.** Their defaults stay; the floor moves by this one alone.
- **The margin at the floor.** An entry whose input cap sits just above the floor cannot hold the 5% input reserve when every block is full — true before at 9702 and true now at 15494.
- **A 16k-class model that served chat.** It is refused from this slice on; the operator lowers the block's cap with the env key or gives the entry a larger input cap.

## 6. Record of the work and the review rounds

**Status.** The book is written; nothing is implemented. Measured before the fix on `2b5a6e3` (`/tmp/opencode/t64-probe/probe_pre.log`, `example_input_caps.log`).
