# The usage-budget ceiling becomes configuration (audit S4-c3)

## 0. Summary

Every daily budget on the LLM, TTS, ASR, voiceprint and search faces is capped at 10,000 — a number no setting carries. It is a code constant derived from two others, the page size of the usage counters (200 rows) and their page cap (50 pages), and it reaches eight budget fields as a static upper bound that pydantic freezes when their classes are defined. The search face's two budgets carry no upper bound at all. The audit (`docs/plans/hardcoded-limits-verdicts.md:533-535`, `:419`, `:565`, `:601`, `:898`, `:114`) names the gap: the ceiling is the quantity an operator wants to tune, so it becomes a key, the page cap derives from it, the copies of the page pair collapse, and the search budgets get the bound. This slice, the third and heaviest of S4-c, does that. On the defaults nothing changes.

The design was weighed with a consultation before this book was written (`/tmp/opencode/s4c-probe/c3/design-opinion.md`); §2.8 records the alternative it rejected and why.

## 1. Measured before the fix (tree `8aa6925`; the main agent's probe and two explorations)

`/tmp/opencode/s4c-probe/c3/probe_pre.log`; the pins by the explorations (`/tmp/opencode/s4c-probe/c3/pins.md`) and by the consultation, each line the book cites re-read by the main agent.

**1.1 The constant.** `usage/budget_limits.py` — `BUDGET_COUNT_PAGE_LIMIT: Final[int] = 200` at `:26`; `BUDGET_COUNT_PAGE_CAP: Final[int] = 50` at `:28`; `DAILY_BUDGET_MAX: Final[int] = BUDGET_COUNT_PAGE_LIMIT * BUDGET_COUNT_PAGE_CAP` at `:30` (10,000); `budget_count_capacity()` at `:33-42`, with no production caller — its only readers are tests; `__all__` at `:18-23` lists the four names; the module docstring `:1-8` states the contract.

**1.2 The ten budget fields, on five classes in two files.**

| class | file | fields | default | bounds | the env key the operator sets |
|---|---|---|---|---|---|
| `LlmEndpointConfig` | `config/models.py:536-553` | `daily_budget_global`, `daily_budget_persona` | 0 | `ge=0, le=DAILY_BUDGET_MAX` (`:539`, `:548`) | `LLM_DAILY_BUDGET_GLOBAL`, `LLM_DAILY_BUDGET_PERSONA` |
| `TtsSettings` | `config/models.py:1752-1771` | the same two | 0 | `ge=0, le=…` | `TTS_DAILY_BUDGET_GLOBAL`, `TTS_DAILY_BUDGET_PERSONA` — by `validation_alias` (`:1756`, `:1766`); the class prefix is `VOICE_TTS_` |
| `AsrSettings` | `config/models.py:1853-1872` | the same two | 0 | `ge=0, le=…` | `ASR_DAILY_BUDGET_GLOBAL`, `ASR_DAILY_BUDGET_PERSONA` — by `validation_alias` (`:1857`, `:1867`); the class prefix is `VOICE_ASR_` |
| `VoiceprintSettings` | `voice/voiceprint_models.py:188-205` | the same two | 0 | `ge=0, le=…` (`:191`, `:200`) | `VOICEPRINT_DAILY_BUDGET_GLOBAL`, `VOICEPRINT_DAILY_BUDGET_PERSONA` |
| `WebSearchSettings` | `config/models.py:1962-1965` | `daily_budget_per_persona`, `daily_budget_global` | 50, 200 | `ge=1` — no upper bound | `SEARCH_DAILY_BUDGET_PER_PERSONA`, `SEARCH_DAILY_BUDGET_GLOBAL` |

The first four classes carry the static bound on eight fields; the fifth carries none. `VoiceprintSettings` carries one model validator, on its sample fields (`voice/voiceprint_models.py:214-235`), none on its budgets. `env_names.env_key_of` (`config/env_names.py:83-99`) concatenates prefix and field name and does not expand `validation_alias` — it would name `VOICE_TTS_DAILY_BUDGET_GLOBAL`, a key nothing reads.

**1.3 Why a static bound cannot follow a setting — and why the check does not belong on the classes.** `le=DAILY_BUDGET_MAX` is a keyword argument to `Field(...)`; it is frozen into the field's metadata when the class body executes, at import. The five classes' instances are built from the environment at import too, inside the aggregate's class body: `Settings` declares `llm: LlmEndpointConfig = LlmEndpointConfig()` (`config/models.py:2048`), `voiceprint: VoiceprintSettings = VoiceprintSettings()` (`:2058`), `search: WebSearchSettings = WebSearchSettings()` (`:2060`), and the voice section builds `TtsSettings` and `AsrSettings` by default factories (`:1926-1927`). The module promises that import never fails on invalid configuration (`:1987-1992`): the singleton is built on first access (`return Settings()` at `:2157`; the module `__getattr__` at `:2171`), a section is re-validated inside that build only for a nested override (`env_nested_delimiter="__"` at `:2073`), and the rule for a bound that spans sections is decided at the aggregate (`:2082-2084`), where `_scheduler_stop_covers_tick_and_drain` (`:2102-2133`) stands as the precedent. So a validator on any of the five classes that read the configured ceiling would run at import, see no built singleton, fall back to the default — and refuse a legal raised budget by failing the import.

**1.4 The four loops and the three copies of the page pair.** The counters count today's rows page by page and stop when the cursor is exhausted or the page cap runs out, whichever comes first:

| loop | lines | cap and limit |
|---|---|---|
| `wire_default_usage_counter._count`, `llm/gateway.py` | `:1299-1317` | `BUDGET_COUNT_PAGE_CAP` at `:1303`, `BUDGET_COUNT_PAGE_LIMIT` at `:1310`, `if not cursor: break` at `:1315` |
| `wire_default_voice_usage_counter._count`, `voice/voice_budget.py` | `:273-293` | `:278`, `:286`, `:291` |
| `SearchService._count_today`, `search/search_service.py` (`:247`) | `:265`, `:277` | a copy: `_COUNT_PAGE_LIMIT: int = 200` at `:94`, `_COUNT_PAGE_CAP: int = 50` at `:97` |
| `summarize_search_usage`, `app/api/search.py` (`:99`) | `:114`, `:129` | a copy: `_SUMMARY_PAGE_LIMIT` at `:61`, `_SUMMARY_PAGE_CAP` at `:64` |

The two wire closures take no argument and are called at five sites: `app/main.py:301`, `app/api/voice.py:64`, `app/api/realtime_voice.py:287`, `app/api/voiceprints.py:59`, `chat/cli.py:328`; three hold a `Settings` or resolve one (`app/main.py:270`, `app/api/realtime_voice.py:140`, `chat/cli.py:275`), and the two module-level services hold none at import. The codebase's standing idiom binds the singleton at import: a module-level from-import of it stands in fourteen production modules — the line `from packages.harness.config.models import settings as global_settings` in thirteen (`app/api/voice.py:44`, `app/main.py:164`, `app/middleware/admin_auth.py:38`, `packages/harness/voice/voiceprint_service.py:63` among them) and `packages/harness/database/engine.py:39` as `from packages.harness.config.models import DatabaseConfig, settings` — and a from-import runs the module `__getattr__`, so these routers' import builds the aggregate before any wiring runs. This slice neither adds a binding nor converts one. The page size cannot grow: `UsageQueryDTO.limit` is `ge=1, le=200` (`usage/dtos.py:156`).

**1.5 The one path the aggregate does not see.** The search face's budgets are enforced from `search_registry.runtime_search_config.web_search` (`search/search_service.py:215`, `app/api/search.py:110`) — a module-level default (`config/search_registry.py:91`) that the loader replaces — never from `Settings.search`. `load_search_config` (`config/search_registry.py:136`) validates the yaml section alone — `SearchConfig.model_validate(section)` at `:200`, inside a `try` whose `except` turns any failure into `CONFIG_INVALID` (`:199-207`) — and `SearchConfig` (`config/models.py:2686`) embeds `web_search: WebSearchSettings` (`:2723-2725`); yaml keys win over `SEARCH_*`. A budget written in yaml is the only one the aggregate validator never meets. The LLM section's registry validates `LlmModelEntry` only; no voice write path exists; the wizard validates nothing through `Settings` (`LlmEndpointConfig()` at `config/wizard_limits.py:533` reads a fallback key inside a `try`).

**1.6 The registration surfaces.** No class carries `env_prefix="USAGE_"`; `Settings` has no `usage` section. A new class needs a row in `_ENV_SECTIONS` (`scripts/generate_examples_env.py:69-104`) — the generator, the `conftest-env` gate and `check_doc_counts.py` all read that list —, a wizard row in `_STEP_DEFINITIONS` (`config/wizard_generators.py:54-94`; nothing claims `USAGE_` today), and a hard override in `backend/src/conftest.py`. The ten existing budget keys are overridden there at `:133-134`, `:368-369`, `:375-376`, `:429-430` and `:489-490`; the search pair is pinned to its defaults, 50 and 200. `build_isolated_settings` (`config/settings.py:39-116`) takes a section instance per parameter and has no `usage` and no `voiceprint` parameter.

**1.7 The tests that pin the numbers.** `test_config_settings.py:31` imports the constant; `:561-574` — `test_llm_daily_budget_effective_ceiling_validation` builds `LlmEndpointConfig` alone and expects the constant to pass and constant + 1 to be refused; `:577-603` — `test_daily_budget_limit_is_single_source_across_config_and_counters` reads the bound out of the four classes' field metadata and ends `assert checked == 8`. `test_voice_budget.py:37` and `:284-293` — `test_upper_bound_rejected`, through env for TTS and voiceprint. `test_llm_gateway.py:44` and `:952-959` — `test_default_usage_counter_stops_at_page_cap`: 10,200 seeded rows count as exactly the constant. `test_search_settings.py:27-73` pins the search defaults and the lower bound only. The two search loops have no test. A red probe stands on the old test: `backend/red_manifest.toml:415-420` registers `daily-budget-limit-single-source-removal` — the symbol `budget_count_capacity` at `:417`, the test at `:419` — and the red-probe gate refuses a probe whose symbol or test no longer exists.

**1.8 The documents.** `docs/backend/config.md:87-89` (「有效上限为 **10,000**」 and 「`le=10_000`」), `docs/backend/llm.md:706-707` and `:716`, `docs/backend/usage.md:61`, `docs/backend/voice.md:108-109`, `:116-117`, `:448-449`, `docs/backend/performance.md:146`. In code, the same numbers in the eight field descriptions (`config/models.py:541`, `:550`, `:1758`, `:1768`, `:1859`, `:1869`; `voice/voiceprint_models.py:193`, `:202`) — the descriptions are rendered into the generated template.

## 2. Design

**2.1 The key.** A new `UsageSettings(BaseSettings)` in `config/models.py`, `env_prefix="USAGE_"`, one field:

| field | env key | default | bounds |
|---|---|---|---|
| `daily_budget_max` | `USAGE_DAILY_BUDGET_MAX` | 10,000 | `ge=1` — the budgets count calls per day, and 0 would refuse every one of them; `le=1_000_000` — a guard against a mistyped value, since a saturated count costs `ceiling / 200` sequential queries |

Aggregated as `usage: UsageSettings = UsageSettings()`, with its row in the `Settings` docstring's `Attributes:` and in the module docstring's section list.

**2.2 The bound — one validator on the aggregate.** The eight static `le=` arguments go; their `ge=` stay. A `@model_validator(mode="after")` on `Settings`, shaped like `_scheduler_stop_covers_tick_and_drain`, refuses any of the ten budgets above `self.usage.daily_budget_max` with a `ValueError` that names the field's real env key, its value, `USAGE_DAILY_BUDGET_MAX` and its value. It is fed by one literal module-level tuple in `config/models.py`, directly above it — ten rows of (the path to the section on `Settings`, the field, the env key): `llm`, `voice.tts`, `voice.asr`, `voiceprint`, `search`. The validator is the tuple's only production reader. No validator goes on any of the five classes (§1.3, §2.8). A budget equal to the ceiling is accepted; one above it is refused. A ceiling below the search defaults is refused the same way, naming `SEARCH_DAILY_BUDGET_GLOBAL` — never clamped.

**2.3 The loader check.** `load_search_config`, right after its `model_validate` succeeds and before `runtime_search_config` is replaced (`config/search_registry.py:200-209`): the two budgets of the validated `web_search` are compared with the live ceiling — `config_models.settings.usage.daily_budget_max`, read there at call time — and one above it raises the loader's own `BusinessException` (`CONFIG_INVALID`), naming `SEARCH_DAILY_BUDGET_GLOBAL` or `SEARCH_DAILY_BUDGET_PER_PERSONA`, `USAGE_DAILY_BUDGET_MAX` and the yaml path.

**2.4 The page cap.** `BUDGET_COUNT_PAGE_LIMIT` stays (a page size, not an operator's quantity). `BUDGET_COUNT_PAGE_CAP`, `DAILY_BUDGET_MAX` and `budget_count_capacity` go, with their `__all__` entries. In their place `budget_count_page_cap(daily_budget_max: int) -> int` — the ceiling divided by the page limit, rounded up. The module stays stdlib-only. **The ceiling reaches a loop only as an argument**: the two wire functions take a required keyword `page_cap: int` (no default — a wiring site that forgets it fails the type check and the call); the three sites that hold a `Settings` (`app/main.py`, `app/api/realtime_voice.py`, `chat/cli.py`) pass `budget_count_page_cap(settings.usage.daily_budget_max)` computed from it; the two module-level services (`app/api/voice.py`, `app/api/voiceprints.py`), which hold none at import, pass `budget_count_page_cap(UsageSettings().daily_budget_max)` — the section's own env face, the value the aggregate adopts; the two search loops take the cap the same way, computed at their call sites from the singleton read at call time. No loop reads a module constant; no loop reads the singleton inside itself. The two copies of the page pair are deleted and both search loops use the shared limit and the passed cap. The red probe `daily-budget-limit-single-source-removal` is re-pointed to `budget_count_page_cap` and the one case that asserts it by hand (`P1`); the wiring cases cannot serve a probe, for their modules call the function at import and the probe's stub would fail them at collection, not by assertion.

**2.5 The registration.** One row in `_ENV_SECTIONS`, one wizard row (`("用量预算配置", ["USAGE_"])`), one hard override in `conftest.py` with the default (`"10000"` — at least 200, for the search pair is pinned to its defaults there); the template and the generated rows regenerate.

**2.6 The documents.** Every sentence that states 10,000 or the 50 × 200 formula names `USAGE_DAILY_BUDGET_MAX` and its default instead, and keeps its reason: the eight field descriptions, the documents of §1.8, `budget_limits.py`'s module docstring, the comment above the search copy. `build_isolated_settings` gains an `usage` parameter with its docstring line.

**2.7 What does not change.** The page size 200 and the wire bound on `UsageQueryDTO.limit`. The defaults of the ten budgets. The five wiring sites' positions and the counters' signatures otherwise. The search loader's other checks. The frontend. The compose files. `app/api/usage.py:113`'s `le=200` is a records page size — not this ceiling.

**2.8 Considered and rejected — validators on the five classes.** A validator on each class reading the built singleton's ceiling would cover every standalone validation; it fails on the import-time instances (§1.3): with `USAGE_DAILY_BUDGET_MAX=20000` and `LLM_DAILY_BUDGET_GLOBAL=15000` the module would not import. It also made a test's outcome depend on whether an earlier test had built the singleton. The aggregate covers every env-face value at first access; the one gap it leaves — the yaml face of the search budgets — is closed by the loader check (§2.3).

## 3. Whitelist

**Source.** `backend/src/packages/harness/config/models.py`; `config/settings.py`; `config/search_registry.py`; `config/wizard_generators.py`; `usage/budget_limits.py`; `voice/voiceprint_models.py` (the two descriptions); `llm/gateway.py`; `voice/voice_budget.py`; `search/search_service.py`; `chat/cli.py`; `backend/src/app/main.py`; `app/api/voice.py`; `app/api/realtime_voice.py`; `app/api/voiceprints.py`; `app/api/search.py`; `backend/src/conftest.py`; `scripts/generate_examples_env.py`; `backend/red_manifest.toml` (the one probe §2.4 re-points).

**Generated, never hand-edited.** `backend/.env.example`; the generated table of `docs/backend/config.md`.

**Documents.** `docs/backend/config.md` (its hand-written notes at `:87-89`); `docs/backend/llm.md`; `docs/backend/usage.md`; `docs/backend/voice.md`; `docs/backend/performance.md`.

**Tests.** `test_config_settings.py`; `test_voice_budget.py`; `test_llm_gateway.py`; `test_search_registry_admin.py`; `test_search_service.py`; `test_search_api.py` (the module of the search summary — it carries no case for the summary today); `test_voice_api.py` and `test_app_realtime_voice.py` and `test_chat_cli_voice.py` (the three that import a voice wiring's module); one of the twelve `test_app_*_lifespan.py` files for the application-factory case; and test files that import one of the three deleted names or call one of the two wire functions.

**Not allowed.** The two loops' cursor logic and the page size. `usage/dtos.py`. `app/api/usage.py`. The search provider CRUD. `config/env_names.py`. The frontend. Any baseline. Git.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- The default 10,000; the key read; 0 and 1,000,001 refused.
- `budget_count_page_cap`: 10,000 → 50; 10,001 → 51; 1 → 1; 1,000,000 → 5,000.
- With the ceiling at 1,000: each of the ten budgets at 1,001 is refused, the message naming its env key; each at 1,000 is accepted. With the ceiling at 2,000 each at 1,500 is accepted.
- `USAGE_DAILY_BUDGET_MAX=100` with the default search budgets is refused naming `SEARCH_DAILY_BUDGET_GLOBAL`; with both search budgets at 50 it is accepted.
- In a subprocess with a minimal environment: `USAGE_DAILY_BUDGET_MAX=20000` and `LLM_DAILY_BUDGET_GLOBAL=15000` — the module imports and the singleton carries 15000; `USAGE_DAILY_BUDGET_MAX=1000` and `LLM_DAILY_BUDGET_GLOBAL=1500` — the module imports and the first access of the singleton is refused as `CONFIG_INVALID` naming the key.
- A yaml `search.web_search.daily_budget_global` of 5,000 with the ceiling at 1,000 is refused naming `SEARCH_DAILY_BUDGET_GLOBAL`; of 15,000 with the ceiling at 20,000 loads.
- The counters: with a cap of 50, 10,200 rows count as 10,000; with a cap of 51, 10,200 rows count as 10,200 and 10,400 as 10,200.

**4.2 Cases.** Each asserts structure and machine values; no test name or docstring carries a slice identifier or a case code; the ten env keys are literals in the tests, never imported from the production tuple. **Every new test is `async def`.**

*D — the key and its registration, in `test_config_settings.py`*

| id | case | what it pins |
|---|---|---|
| D1 | `test_daily_budget_max_default_and_env` | the default with the override removed; the key read; 0 and 1,000,001 refused |
| D2 | `test_the_budget_ceiling_key_is_registered_and_claimed` | the template and the generated row carry the key with its default; the wizard's step list claims `USAGE_` |

*B — the bound at the aggregate, in `test_config_settings.py`*

| id | case | what it pins |
|---|---|---|
| B1 | `test_each_budget_above_the_ceiling_is_refused_by_its_env_key` | a literal list of ten (section factory, field, key); the ceiling at 1,000 and one budget at 1,001 → refused, the message naming that key as a whole token — never a substring, for a class-prefix key contains the real one — every row asserted with its own message |
| B2 | `test_each_budget_at_the_ceiling_is_accepted` | the same ten at 1,000 → accepted |
| B3 | `test_budgets_within_a_raised_ceiling_are_accepted` | the ceiling at 2,000, the ten at 1,500 → accepted |
| B4 | `test_a_ceiling_below_the_search_defaults_is_refused_naming_the_search_key` | the ceiling at 100 → refused naming `SEARCH_DAILY_BUDGET_GLOBAL`; both search budgets at 50 → accepted |
| B5 | `test_the_budget_table_holds_exactly_the_ten_real_keys` | the production tuple: ten rows; its keys equal the literal ten; and for each key `monkeypatch.setenv(key, "7")` makes a fresh instance of its class report 7 |
| B6 | `test_the_nested_override_path_accepts_a_raised_budget` | `LLM__DAILY_BUDGET_GLOBAL` at 15,000 with the ceiling at 20,000, on a fresh `Settings()` |

*S — the import and the build, in `test_config_settings.py`, in the subprocess form of `test_conftest_xdist_guard.py` (`asyncio.create_subprocess_exec`, the backend root as the working directory, a minimal environment)*

| id | case | what it pins |
|---|---|---|
| S1 | `test_a_raised_ceiling_with_a_raised_budget_imports_and_builds` | a subprocess with a minimal environment: the module imports; the singleton carries 15,000 |
| S2 | `test_a_budget_above_the_ceiling_does_not_fail_the_import` | a subprocess: the module imports; the first access is refused as `CONFIG_INVALID` naming the key |

*L — the loader, in `test_search_registry_admin.py`*

| id | case | what it pins |
|---|---|---|
| L1 | `test_a_yaml_search_budget_above_the_ceiling_is_refused_naming_the_key` | yaml 5,000, the ceiling at 1,000 → `CONFIG_INVALID` naming `SEARCH_DAILY_BUDGET_GLOBAL` |
| L2 | `test_a_yaml_search_budget_within_a_raised_ceiling_loads` | yaml 15,000, the ceiling at 20,000 → the runtime config carries 15,000 |

*P — the page cap and the four loops*

| id | case | file | what it pins |
|---|---|---|---|
| P1 | `test_budget_count_page_cap_derives_from_the_ceiling` | `test_config_settings.py` | 10,000 → 50; 10,001 → 51; 1 → 1; 1,000,000 → 5,000 |
| P2 | `test_default_usage_counter_stops_at_page_cap` — rewritten, the name kept | `test_llm_gateway.py` | `page_cap=50`: 10,200 rows count as 10,000 |
| P3 | `test_default_usage_counter_follows_the_page_cap` | `test_llm_gateway.py` | `page_cap=51`: 10,200 rows count as 10,200; 10,400 as 10,200 |
| P4 | `test_default_voice_usage_counter_follows_the_page_cap` | `test_voice_budget.py` | the same two counts for the voice counter |
| P5 | `test_the_search_counter_stops_at_the_page_cap` | `test_search_service.py` | `_count_today`: a cap of 50 counts 10,000 of 10,200 rows; 51 counts 10,200 |
| P6 | `test_the_search_summary_follows_the_page_cap` | `test_search_api.py` | the same two counts in the summary |
| P7 | `test_the_app_wires_the_page_cap_from_the_settings` | a `test_app_*_lifespan.py` file of the implementer's choosing, named in its report | the app built with an isolated `Settings` whose ceiling is 20,000 wires the LLM counter with a cap of 100 — expose the cap as an attribute of the wired counter if there is no cheaper honest way |
| P8 | `test_the_module_level_voice_wirings_derive_their_page_cap_from_the_ceiling_key` | `test_voice_api.py` | the two module-level services reloaded under a ceiling of 40,000: the derivation sees 40,000 and each wiring receives a cap of 200 |
| P9 | `test_the_realtime_voice_wiring_derives_its_page_cap_from_the_settings` | `test_app_realtime_voice.py` | `_build_voice_service` with an isolated `Settings` whose ceiling is 20,000 wires a cap of 100 |
| P10 | `test_the_chat_cli_wiring_derives_its_page_cap_from_the_settings` | `test_chat_cli_voice.py` | the CLI's voice path under a ceiling of 20,000 wires a cap of 100 |
| P11 | `test_the_search_summary_endpoint_derives_its_page_cap_from_the_ceiling_key` | `test_search_api.py` | the summary endpoint, with the singleton at a ceiling of 20,000, hands the loop a cap of 100 |
| P12 | `test_the_search_service_derives_its_page_cap_from_the_ceiling_key` | `test_search_service.py` | the budget gate, with the singleton at a ceiling of 20,000, hands every count a cap of 100 |

*X — the existing pins re-pointed*: `test_llm_daily_budget_effective_ceiling_validation` and `test_daily_budget_limit_is_single_source_across_config_and_counters` are replaced by B1 to B5 and P1 to P3, each old assertion declared and mapped; `test_upper_bound_rejected` in `test_voice_budget.py` is replaced by B1's TTS and voiceprint rows, its env form kept in B5's key-reality half.

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices. The table is the plan; the measured one is §6's.

| # | mutation | must turn red |
|---|---|---|
| 1 | the validator's tuple loses the two TTS rows | B1, B5 |
| 2 | the validator refuses a budget equal to the ceiling | B2 |
| 3 | the validator admits a budget one above the ceiling | B1 |
| 4 | the loader check is removed | L1 |
| 5 | `budget_count_page_cap` rounds down | P1 |
| 6 | the LLM counter keeps a literal cap of 50 | P3 |
| 7 | the voice counter keeps a literal cap of 50 | P4 |
| 8 | the search service's loop keeps a literal cap of 50 | P5 |
| 9 | the search summary's loop keeps a literal cap of 50 | P6 |
| 10 | the application factory passes a literal cap of 50 | P7 |
| 11 | the ceiling's default is changed on the class | D1, D2 |
| 12 | the ceiling's lower bound is moved (`ge=1` to `ge=0`) | D1 |
| 13 | one row of the tuple names the class-prefix key (`VOICE_TTS_DAILY_BUDGET_GLOBAL`) | B1, B5 |
| 14 | the voice router's module-level wiring passes a literal cap of 50 | P8 |
| 15 | the voiceprint router's module-level wiring passes a literal cap of 50 | P8 |
| 16 | the realtime voice wiring passes a literal cap of 50 | P9 |
| 17 | the CLI's wiring passes a literal cap of 50 | P10 |
| 18 | the search service's call site passes a literal cap of 50 | P12 |
| 19 | the search summary's call site passes a literal cap of 50 | P11 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The wizard's cross-check.** The wizard does not validate through `Settings`; a wizard-written `.env` with a budget above its ceiling is refused at first start, by the aggregate, naming both keys. Prompting the ceiling before the budgets and cross-checking there is a separate change.
- **A count by SQL.** The counters' cost at saturation — `ceiling / 200` sequential queries — is bounded by the ceiling's own upper bound; a single count query is a separate change.
- **Converting the standing idiom.** Fourteen modules bind the singleton at import (§1.4); making them read it at call time would change when an invalid configuration surfaces for whatever imports them — a separate decision, not this slice's.
- **The rhythm, reminder, voice and vision keys** — S4-d and S4-e.

## 6. Record of the work and the review rounds

**Status.** Delivered on `88b0a83` and `9e27e8c`; the matrix measured — nineteen rows; the first round's three findings and the second round's one corrected in this book; the second round passed on `916c90d`. Measured before the fix on `8aa6925` (`/tmp/opencode/s4c-probe/c3/probe_pre.log`); the design weighed by a consultation (`/tmp/opencode/s4c-probe/c3/design-opinion.md`, its first line 「DESIGN OPINION:」, 16 calls by its own count), every line it cites re-read by the main agent before this book was written.

**The delivery, in five rounds.**

1. *The first round* — the implementer (category deep; its report exported at 23:43) left thirty files uncommitted, 864 insertions and 200 deletions by the main agent's `git diff --stat`. Its report is kept as exported from the last message of its session in `.omo/handoff/s4c3/impl-report.md` (`wc -l` 124; a reasoning block of eleven lines above it, the report from its line 13; the 170th message a first version, sent again at the 173rd); the export holds 174 messages and no acknowledgement of a refused call.
2. *The main agent's verification* found the two module-level voice wirings reading the built singleton at import and judged it a regression against a rule the repository keeps — a judgement that was half wrong (the next paragraph but one).
3. *The first continuation* (the same session; `impl-report-2.md`, `wc -l` 44, a reasoning block of seventeen lines, the report from its line 22; the export 226 messages, the report the 225th; no refusal; the task was marked failed for thirty minutes of inactivity though the report was its last message) moved four pre-existing import-time bindings of the singleton to call-time reads so that a case the main agent had demanded would turn green — three files outside the whitelist (`packages/harness/database/engine.py`, `packages/harness/voice/voice_service.py`, `packages/harness/voice/voiceprint_service.py`) and the resolver of `app/api/voice.py`. **The main agent reverted those four files to the tree before the slice** and kept of that round only the two wirings' change.
4. *The second and the third continuations* (`impl-report-3.md`, `wc -l` 14, the report from its line 5; `impl-report-4.md`, `wc -l` 35, a reasoning block of twelve lines, the report from its line 14; the exports 252 and 284 messages, the reports last; no refusal) dropped the demanded case for the premise it rested on and landed `P8`, `P9` and `P10`. One compromise was sent back — a `Base.metadata.create_all` inside a unit test, needed only because the main agent had placed the case in a file that imports the routers lazily — and the case moved to the file that imports them at collection.
5. *The fifth round* — a new implementer, the first session purged (`impl-report-5.md`, `wc -l` 10, the report from its first line; the export 46 messages, the report at the 44th message and again at the 45th; no refusal) — made the three key assertions whole-token and added `P11` and `P12`, after the matrix's first run (below).

**The wrong premise, corrected.** The main agent told the first continuation that neither voice router touched the singleton at import before the slice. That was false: the standing idiom binds the singleton at import in fourteen production modules (§1.4), `app/api/voice.py:44` among them, and a from-import runs the module `__getattr__`. So the first round's wiring added nothing at import in `voice.py`; only `app/api/voiceprints.py` gained a binding, and its import closure already built the singleton through `packages/harness/voice/voiceprint_service.py:63`. The wiring form kept — `budget_count_page_cap(UsageSettings().daily_budget_max)`, the section's own env face — names what the cap derives from and depends on no binding; the comments above the two services say only that. The four conversions were reverted because a codebase-wide idiom converted in four of fourteen modules is a half-change, and the decision is not this slice's (§5). **The same correction reaches back to the book of S4-c2**: it names `app/middleware/admin_auth.py:38` as reading the singleton at request time — that module binds the singleton at import and uses it at request time; the sentence is true in the letter and misleadingly framed, and it is recorded here, not rewritten in a merged book.

**Where the delivered code stands**, on `9e27e8c`: `config/models.py` — `UsageSettings` at `:1979`, its field at `:1999`, the ten-row tuple `_DAILY_BUDGET_ROWS` at `:2023`, the aggregate's `usage` at `:2122`, the validator `_daily_budgets_within_ceiling` at `:2198` (its compare at `:2224`); `config/settings.py:57`; `config/search_registry.py:213-231` (the ceiling read at `:213`, the compare at `:219`, the runtime swap at `:231`); `usage/budget_limits.py:27` and `:30`; `llm/gateway.py:1278` (the wire function) and `:1305` (the loop); `voice/voice_budget.py:255` and `:281`; `search/search_service.py:213` (the call site) and `:268` (the loop); `app/api/search.py:95`, `:115`, `:244`; `app/main.py:303`; `app/api/voice.py:68`; `app/api/voiceprints.py:64`; `app/api/realtime_voice.py:289`; `chat/cli.py:330`. The registration: `backend/red_manifest.toml:415-420`; `scripts/generate_examples_env.py:97`; `config/wizard_generators.py:85`; `backend/src/conftest.py:556`; the template `backend/.env.example:806`; `docs/backend/config.md:72` (the generated row), `:88`, `:90` (the hand-written notes).

**The cases.** Twenty-four: `test_config_settings.py:643` (D1), `:664` (D2), `:682` (B1), `:700` (B2), `:708` (B3), `:716` (B4), `:736` (B5), `:753` (B6), `:778` (S1), `:808` (S2), `:763` (P1); `test_llm_gateway.py:974` (P2, its name kept), `:984` (P3); `test_voice_budget.py:311` (P4); `test_search_service.py:485` (P5), `:494` (P12); `test_search_api.py:579` (P6), `:598` (P11); `test_app_search_lifespan.py:303` (P7); `test_voice_api.py:523` (P8); `test_app_realtime_voice.py:420` (P9); `test_chat_cli_voice.py:372` (P10); `test_search_registry_admin.py:646` (L1), `:673` (L2). The three old tests §4.2's `X` names were replaced, each declared in the first report (its lines 58-63).

**The red probe.** The first run of the root gates refused the delivery: the registered probe `daily-budget-limit-single-source-removal` (`backend/red_manifest.toml:415-420`) pinned `budget_count_capacity` and the old test, both gone by design. It was re-pointed to `budget_count_page_cap` and `P1` after two ad-hoc runs of the script's one-off mode: with four cases registered — the three wiring cases and `P1` — it went red by collection error (`failed=0, errors=2` — the script's own warning of an import-time false red); with `P1` alone, by assertion (`failed=1, errors=0`).

**Verified.** The first commit (`/tmp/opencode/s4c-probe/c3/gatesE/`, sixteen exit codes in `gatesE/rc.log`, fifteen of them 0 — the one that is not is the root gates' first refusal, told above): `lint`; `typecheck` (239 files); `comment-gates` (0 violations); `conftest-env`; `docs-truth`; `doc-counts`; `surface-check`; the directed run — 302 passed over fifteen files; the whole suite with coverage — 4622 passed, 24 groups (main: 4604, by the coverage line of S4-c2's `/tmp/opencode/s4c-probe/c2/verify-slice.log`); the todo freeze; the prose pins (71); the assertion baseline at 260 files, 12800 and 967; the root gates exit 0 on the second run. The second commit (`gatesF/`, ten exit codes, all 0): `lint`; `typecheck`; `comment-gates`; the directed run — 125 passed; the whole suite — 4624 passed, 24 groups; the todo freeze; the prose pins; the baseline at 12809 and 967; the root gates. `88b0a83` holds 36 files, 1026 insertions and 238 deletions — without the baseline 35 files, 1001 and 213; `9e27e8c` holds 6 files, 95 and 16 — without the baseline 5 files, 86 and 7.

**The matrix**, on `9e27e8c` (`.omo/handoff/s4c3/rows_s4c3.py`, nineteen rows; ten test files; each run's anchor check and baseline in files of their own). The first run (`run1-*`, taken on `88b0a83`, a baseline of 226 passed, the anchors nineteen of nineteen) came out with sixteen rows consistent and three not — row 13 turned `B5` only, for `B1`'s key assertion was a substring test that a class-prefixed key satisfies; rows 18 and 19 turned nothing, for `P5` and `P6` hand the cap to the loops and never pass the call sites. Each was a gap in the tests, closed by the fifth round. The second run (`run2-*`, on `9e27e8c`, a baseline of 228 passed, the anchors nineteen of nineteen): nineteen rows consistent — rows 1, 11 and 13 two red each (B1 with B5; D1 with D2; B1 with B5), the other sixteen one each. The real tree untouched by every row. Row 1's mutation replaces the two TTS rows with a comment line, the executor requiring a non-empty replacement.

**Review round 1 — FAIL (tree `8c10d1d`; P2 ×2, P3 ×1, no P1; by its own count 16 calls; 50 tool parts in 17 tool-bearing messages by the export (`/tmp/opencode/s4c-probe/c3/recount-r1.log`); the verdict not on the first line of its last message — 「[REASONING]」 at the second line and 「[/REASONING]」 at the 162nd, 「VERDICT: FAIL」 at the 163rd; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4c3/oracle-round-1.md` (`wc -l` 223), byte-identical with it (`reports-identical.log`). It held the code, the tests, the documents and the matrix — the scope (with a note the main agent keeps: `git diff --name-only 8aa6925..88b0a83` prints 37 paths, the commit's 36 and the ledger of `3ab5d18`), the key, the bound with its ten-row tuple and no validator on the five classes, the loader, the page cap from the four loops to the seven wirings, the registration, the documents with its own sweep of every 10,000, `B1`, `P8` and `S2` read whole, the discipline scan, the matrix's two runs, the twenty-four case lines, §6 number by number but three, and it ran the ten matrix files (228 passed) and the checker; of the claims the tree does not support it named three wordings, the three below. Three findings, each checked against the carriers before it was acted on and each true:

1. **P2 — the red-probe paragraph said 「four wiring cases」;** the four registered were the three wiring cases and `P1`. *Corrected* above.
2. **P2 — §1.4 quoted one import line as standing in fourteen production modules;** that line stands in thirteen, and the fourteenth binder carries another (`packages/harness/database/engine.py:39`). *Corrected* in §1.4: the idiom in fourteen, its two forms named.
3. **P3 — 「(main: 4604)」 named no carrier;** the number is the coverage line of S4-c2's verify-slice log. *Corrected* above, the carrier named.

The report also noted that the last line of `gatesF/rc.log`, hand-written by the main agent, said eleven exit codes against its ten; the line is corrected and says so. It named as not checked: whether three assistant messages of the exports that match refusal wording acknowledge a refused call — read by the main agent since: a test's name, a quoted instruction, and a reasoning line on `git checkout`; none does; the implementer's category and the task's status of 「marked failed for thirty minutes of inactivity」; which tests went red in each matrix row; on which tree each run was taken — the logs carry no tree, and the book's statement stands on the main agent's terminal record alone; the bodies of `P2` to `P7`, `P9` to `P12`, `L1` and `L2`, the `_BUDGET_FACE_ROWS` table (`test_config_settings.py:580`), and the loops of `_count_today` beyond `search/search_service.py:268` and of `summarize_search_usage` beyond `app/api/search.py:123`; singleton binders of a form other than the two; the ledger's entry and §0's verdict references. No code, no test and no gate changed with these corrections.

**Review round 2 — PASS (tree `916c90d`; P3 ×1, no P1 and no P2; by its own count 11 calls; 35 tool parts in 12 tool-bearing messages by the export (`/tmp/opencode/s4c-probe/c3/recount-r2.log`); the verdict on the first line of its last message; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4c3/oracle-round-2.md` (`wc -l` 45, its last line unterminated; the export's text carries 「[REASONING]」 within its 17th line and 「[/REASONING]」 within its 27th), byte-identical with it (`reports-identical.log`). It held the three corrections of the first round — the first against the ad-hoc logs, the second by counting both forms on both trees and finding no third, the third by the carrier and by the suite's arithmetic —, the round-1 record clause by clause save one list, the three export messages read for itself, the Status line, the scope, and it ran the ten matrix files (228 passed) and the checker. One finding, checked against the first round's report before it was acted on and true:

1. **P3 — the round-1 record's 「named as not checked」 list dropped two names the report's fifth item carried — the `_BUDGET_FACE_ROWS` table and the bodies of the two search loops beyond the cited lines — and wrote 「timed out」 where the report says 「marked failed for thirty minutes of inactivity」.** *Corrected* above, in the report's words and by the tree's line.

It named as not checked: that S4-c2's verify-slice run was taken on the tree merged as main — its log's line carries `sha8=1d686022` and no commit — on which 「main: 4604」 rests; the matrix's two run logs, which it did not locate (they stand under `/tmp/opencode/s4c-probe/c3/`, not under `.omo/handoff/s4c3/`), so 「the logs carry no tree」 was not re-read; where 「timed out」 was written, the implementer's category, and whether the first round's 228 came from the same ten files; which tests went red in each matrix row and the case bodies; `gatesE/`, not reopened; the ledger's entry and §0's verdict references. No code, no test and no gate changed with this correction.

**Passing round.** The second dispatch, on `916c90d`; the code it covers is at `88b0a83`, the tests at `9e27e8c`. After the passing round the tree changed by this record alone; from here it changes only — once the pull request is open — by the slice's record in the ledger.
