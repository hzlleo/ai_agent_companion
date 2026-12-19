# The config backup count and the SeekDB statistics timeout become configuration (audit S4-c2)

## 0. Summary

Two numbers that share nothing but a slice. The config backup count — 10 — stands in a base default and two mirrors (`DEFAULT_BACKUP_KEEP`, `REGISTRY_BACKUP_KEEP`, `SEARCH_REGISTRY_BACKUP_KEEP`) and reaches the prune loop through three constructors. The SeekDB statistics timeout — 60 seconds — is a module constant in microseconds that bypasses configuration altogether: the store reads `_ANALYZE_QUERY_TIMEOUT_US` twice and neither `SeekDBSettings` nor `SeekDBStoreConfig` carries a timeout field. The audit names both (`verdicts.md:973`; the rows at `:123` and `:173`). This slice, the second of three under S4-c, moves each into its settings class with its current value as the default and a bound where zero would break the mechanism, and takes the constants away. Behaviour does not change on the defaults.

## 1. Measured before the fix (main agent's probe and the exploration; tree `77b0d43`)

`probe_pre.py` (`/tmp/opencode/s4c-probe/c2/probe_pre.log`); the pin sites by the exploration (`/tmp/opencode/s4c-probe/c2/pins.md`).

**1.1 The backup count.** `DEFAULT_BACKUP_KEEP: Final[int] = 10` at `config/section_admin.py:97` (comment `:96`, `__all__` `:87-91`); the constructor's default at `:273` (`backup_keep: int = DEFAULT_BACKUP_KEEP`), stored at `:283`, consumed at `:462` (`backup_keep=self._backup_keep`) on the persist path (`_persist_and_rebuild` `:435` → `_atomic_persist_blocking` `:190`, the prune call `:231`); the prune loop at `:185` inside `_prune_backups_blocking` `:169-187`: 「for stale in backups[:-backup_keep] if len(backups) > backup_keep else []」. The mirrors: `REGISTRY_BACKUP_KEEP` (`registry_admin.py:95`, `__all__` `:88-91`) consumed at `:210` in `RegistryAdminService.__init__` (`:208`, class `:201`); `SEARCH_REGISTRY_BACKUP_KEEP` (`search_registry.py:91`, `__all__` `:76-88`) consumed at `:577` in `SearchRegistryAdminService.__init__` (`:575`, class `:568`). The owner, `ServerConfig` (`config/models.py:185`, `env_prefix="SERVER_"` at `:281`, its `Attributes:` block `:200-226`, its fields `:228-278`, aggregated at `:2022`), carries no backup field.

**1.2 The construction sites.** Two in production, both module-level and bare at import: `app/api/models.py:40` (`registry_admin_service = RegistryAdminService()`) and `app/api/search.py:55` (`search_registry_admin_service = SearchRegistryAdminService()`). Neither module imports `Settings` or `global_settings`; the config module's docstring (`models.py:1965-1968`) says the singleton is built lazily on first attribute access while the sections' defaults are built at import. A value read at those two constructions would build the whole `Settings` at router import.

**1.3 Zero, measured.** With five backups on disk the prune loop unlinks 0 at a count of 0 (`backups[:-0]` is empty — zero keeps everything), 4 at 1, 2 at 3, 0 at 10.

**1.4 The statistics timeout.** `_ANALYZE_QUERY_TIMEOUT_US: Final[int] = 60_000_000` at `memory/seekdb_store.py:81` (comment `:78-80` — 「该值是单条语句的安全阀而非运维旋钮」; not in `__all__`, `:73`). `SeekDBStore.__init__` takes a `SeekDBStoreConfig` (`:156-162`, stored `:173`); the readers are the fallback when the session read yields no rows (`:480-484`, 「else _ANALYZE_QUERY_TIMEOUT_US」 at `:483`) and the raise (`:492-496`, 「max(captured, _ANALYZE_QUERY_TIMEOUT_US)」 at `:494`); the restore at `:509`. `SeekDBStoreConfig` (`memory/retrieval_models.py:200`, its docstring 「不含 env 读取」 at `:203-206`, its fields `:227-242`, the sibling `analyze_row_threshold` `:237-242`) has no timeout field. The owner, `SeekDBSettings` (`config/models.py:677`, `env_prefix="SEEKDB_"` at `:740`, `Attributes:` `:696-710`, fields `:712-737`, the sibling `analyze_row_threshold` `:732-737` with `ge=0, le=10_000_000`, aggregated at `:2027`), has none either. The mappings: `memory/retrieval.py:686-696` in `build_memory_store` (`:657`, the sibling's line `:695`) and `pools/seekdb_compat.py:121-131` in `resolve_seekdb_config` (`:86`, the sibling's line `:130`, carried on `SeekDbResolvedConfig` `:83`). `build_set_query_timeout_sql` (`memory/store.py:307-328`) refuses a value below 1 (`:322-327`).

**1.5 The tests that pin the numbers.** The count: `test_config_section_admin.py:74` — `ToySectionAdmin`'s default of `DEFAULT_BACKUP_KEEP` (import `:28`); `:397-410` — `test_backup_rotation_keeps_configured_keep` (an explicit 3 — no pin of 10); `test_models_api.py:42` — the import of `REGISTRY_BACKUP_KEEP`; `:772-782` — `test_backup_rotation_keeps_last_ten`, through the `client` fixture, so through the module-level bare service: it pins 10 by the constructor's default; `test_search_registry_admin.py` constructs bare seventeen times (`:88` to `:431`) and has no rotation-count test. The timeout: `test_memory_seekdb_store.py:153-164` — the `_config` fixture builds a `SeekDBStoreConfig` directly; `:353-367` — `test_refresh_statistics_captures_and_restores_query_timeout`, the five-statement sequence with `build_set_query_timeout_sql(60_000_000)`; `:548-577` — `test_close_cancels_inflight_statistics_refresh`, the fallback pinned with the same value (`:573-577`); `test_memory_retrieval_sql.py:496` (`_EXPECTED_TIMEOUT_SET_SQL`), `:510-512` (the exact SQL), `:515-521` (the builder's refusal of 0 and −1), `:529-539` (the mirror's threshold bounds — the pattern to extend); `test_config_settings.py:90-135` (the sibling's env-face key list `:95-106`, the key at `:105`, default `:118`, bounds `:129-135`); `test_pools_seekdb.py:56-75` (the `_settings` fixture), `:325-330` and `:333-340` (the two mappings of the sibling).

**1.6 The documents.** `docs/backend/llm.md:820` (the flow-diagram line 「保留最新 10 份 REGISTRY_BACKUP_KEEP」) and `:844` (the test-list line 「保留 10 份」); `docs/backend/config.md:12` and `:13` (the module-table rows naming `DEFAULT_BACKUP_KEEP` and `REGISTRY_BACKUP_KEEP`), `:315` and `:343` (the generic 「保留最新 `backup_keep` 份」 sentences), `:52` (the generated `SEEKDB` row, no timeout key today); `docs/backend/memory.md:534-537` (「抬升到 60 秒」) and `:524-526` (the sibling threshold's sentence — the form to mirror); `docs/backend/search.md:45` and `:286` name the backups without a number.

**1.7 Zero, today.** A count of 0 keeps everything — unbounded `.bak-*` growth; the builder's own refusal does not reach it. A timeout of 0 makes the raise `max(captured, 0)` = the captured value — the engine default of 10 seconds, and the large table's `ANALYZE` is cut off, the failure the constant exists to prevent.

## 2. Design

**2.1 Two fields on two existing classes.**

| field | env key | default | bound |
|---|---|---|---|
| `ServerConfig.config_backup_keep` | `SERVER_CONFIG_BACKUP_KEEP` | 10 | `ge=1` — 0 would keep every backup |
| `SeekDBSettings.analyze_query_timeout_seconds` | `SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS` | 60 | `ge=1` — 0 would hand the raise back to the engine's default |

**2.2 The count: an override or the setting, resolved at first persist.** `ConfigSectionAdmin.__init__`'s parameter becomes `backup_keep: int | None = None` — `None` means the setting; the base class refuses an override below 1. The persist path resolves the count when it prunes: the override when one was given, else `global_settings.server.config_backup_keep` — read at that moment, as `app/middleware/admin_auth.py` reads the singleton at request time, so that the two module-level constructions stay free of a `Settings` build. The three constants are deleted with their `__all__` entries and imports; the two subclasses' `super().__init__(backup_keep=…)` lines go with them; the two construction sites do not change. The import of the singleton is placed where it does not make a cycle (a function-level import if the module-level one would).

**2.3 The timeout: a field, a carrier, a mirror, two mappings.** `SeekDBSettings.analyze_query_timeout_seconds` (seconds); `SeekDbResolvedConfig` gains the same field; `SeekDBStoreConfig` gains the mirror (`analyze_query_timeout_seconds`, default 60, `ge=1` — the sibling's shape); `resolve_seekdb_config` and `build_memory_store` map it beside the sibling's line; the store's two readers use the configured seconds in microseconds — the fallback and the raise. `_ANALYZE_QUERY_TIMEOUT_US` is deleted with its comment; the module docstring and the store's docstrings that described the 60 seconds say the key.

**2.4 The registration.** Two overrides with the default values in the `SERVER_` block (`conftest.py:54-77`) and the `SEEKDB_` block (`:157-182`); the template and the generated rows regenerate. No new section, no new wizard row (`generate_examples_env.py:70` and `:76`; `wizard_generators.py:55` and `:63`).

**2.5 The documents.** `llm.md:820` and `:844`, `config.md:12` and `:13` name the key beside the default; `memory.md:534-537` names the key beside its default and keeps the reason.

**2.6 What does not change.** The prune loop, the atomic persist and the backup suffix. `build_set_query_timeout_sql`. The store's statistics-refresh sequence. The two module-level construction sites. The frontend. The compose files.

## 3. Whitelist

**Source.** `backend/src/packages/harness/config/models.py`; `config/section_admin.py`; `config/registry_admin.py`; `config/search_registry.py`; `memory/seekdb_store.py`; `memory/retrieval_models.py`; `memory/retrieval.py`; `pools/seekdb_compat.py`; `backend/src/conftest.py`.

**Generated, never hand-edited.** `backend/.env.example`; the generated table of `docs/backend/config.md`.

**Documents.** `docs/backend/llm.md`; `docs/backend/config.md` (its hand-written module table and the two generic sentences); `docs/backend/memory.md`.

**Tests.** `test_config_settings.py`; `test_config_section_admin.py`; `test_models_api.py`; `test_search_registry_admin.py`; `test_memory_seekdb_store.py`; `test_memory_retrieval_sql.py`; `test_pools_seekdb.py`; and test files that construct an administrator or name one of the three constants.

**Not allowed.** The prune loop's logic and the atomic persist. `build_set_query_timeout_sql`. `app/api/models.py:40` and `app/api/search.py:55`. `memory/store.py`. The frontend. Any baseline. Git.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- The two defaults as §2.1 lists them; each reads its env key; 0 refused on each.
- A base administrator with no override and the singleton's count at 3 keeps 3 of 5 backups; one with an override of 4 keeps 4.
- An override of 0 is refused by the constructor.
- A store built with a timeout of 120 seconds: with no rows from the session read it sets `120000000` and restores the same; with a captured 10 seconds it sets `120000000` and restores `10000000`.
- The two mappings carry a configured 45 seconds to the store config's field.

**4.2 Cases.** Each asserts structure and machine values; no test name or docstring carries a slice identifier or a case code; a number that appears verbatim in the implementation is not asserted as a literal inside an `assert` unless it is the default the case exists for.

*D — the settings, in `test_config_settings.py`*

| id | case | what it pins |
|---|---|---|
| D1 | `test_backup_keep_default_and_env` | the default with the override removed; the key read; 0 refused |
| D2 | `test_analyze_query_timeout_default_and_env` | the default with the override removed; the key read; 0 refused |
| D3 | `test_the_two_keys_are_registered_and_claimed` | the template and the generated rows carry the two keys with their defaults (rendered from the classes, as the previous slice's case does) |

*W — the count's paths, in `test_config_section_admin.py` and the two administrators' files*

| id | case | file | what it pins |
|---|---|---|---|
| W1 | `test_an_administrator_without_an_override_keeps_the_settings_count` | `test_config_section_admin.py` | the singleton's count at 3, five backups persisted, 3 kept |
| W2 | `test_an_override_wins_over_the_settings_count` | `test_config_section_admin.py` | the singleton at 3, an override of 4, 4 kept |
| W3 | `test_the_registry_administrator_follows_the_settings_count` | `test_models_api.py` | through the module-level service and the `client` fixture: the singleton at 4, 4 kept |
| W4 | `test_the_search_registry_administrator_follows_the_settings_count` | `test_search_registry_admin.py` | a bare service, the singleton at 2, five persisted, 2 kept |

*W — the timeout's paths*

| id | case | file | what it pins |
|---|---|---|---|
| W5 | `test_the_store_raises_to_the_configured_timeout_when_the_read_yields_nothing` | `test_memory_seekdb_store.py` | 120 seconds: the fallback sets `120000000`, the restore the same |
| W6 | `test_the_store_raises_to_the_configured_timeout_above_the_captured_one` | `test_memory_seekdb_store.py` | a captured 10 seconds, 120 configured: the raise `120000000`, the restore `10000000` |
| W7 | `test_build_memory_store_maps_the_analyze_timeout` | `test_pools_seekdb.py` | the store config's field carries a configured 45 |
| W8 | `test_resolve_seekdb_config_carries_the_analyze_timeout` | `test_pools_seekdb.py` | the resolved config's field carries a configured 45 |

*X — the boundaries*: X1 `test_an_override_of_zero_is_refused` in `test_config_section_admin.py` (the constructor refuses a count below 1); X2 the mirror's bounds case beside the sibling's in `test_memory_retrieval_sql.py` (the default; 1 passes; 0 refused).

*P — the existing pins*: `test_backup_rotation_keeps_last_ten` keeps its assertion — the conftest override holds the default, so the module-level service keeps ten; `ToySectionAdmin`'s default becomes `None` (the setting); the two store cases keep `60_000_000` in their sequences — the fixture's config carries the default; no test names one of the three constants.

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices. The table is the plan; the measured one is §6's.

| # | mutation | must turn red |
|---|---|---|
| 1 | the persist path prunes against a literal 10 again | W1, W3, W4 |
| 2 | the persist path ignores an override | W2 |
| 3 | the constructor admits an override of 0 | X1 (`test_an_override_of_zero_is_refused`) |
| 4 | the store's fallback keeps a literal 60 seconds | W5 |
| 5 | the store's raise keeps a literal 60 seconds | W6 |
| 6 | `build_memory_store` drops the timeout from the mapping | W7 |
| 7 | `resolve_seekdb_config` drops the timeout from the mapping | W8 |
| 8 | a default is changed on a class | D1, D2, D3 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The usage budget ceiling and the page constants** — S4-c3.
- **A per-administrator backup count.** One key governs the base and both subclasses.
- **The engine's own session timeout.** The raise is restored to the captured value; the engine default is not this slice's.

## 6. Record of the work and the review rounds

**Status.** The book is written; nothing is implemented. Measured before the fix on `77b0d43` (`/tmp/opencode/s4c-probe/c2/probe_pre.log`).
