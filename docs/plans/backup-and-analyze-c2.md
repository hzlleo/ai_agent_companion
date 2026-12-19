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

**2.3 The timeout: a field, a carrier, a mirror, two mappings.** `SeekDBSettings.analyze_query_timeout_seconds` (seconds); `SeekDbResolvedConfig` gains the same field; `SeekDBStoreConfig` gains the mirror (`analyze_query_timeout_seconds`, default 60, `ge=1` — the sibling's shape); `resolve_seekdb_config` and `build_memory_store` map it beside the sibling's line; the store's two readers use the configured seconds in microseconds — the fallback and the raise. `_ANALYZE_QUERY_TIMEOUT_US` is deleted with its comment (which named no value of its own — only the engine's 10 seconds); the store's constructor docstring lists the new field among the config's, and the comment at the conversion states the default and the reason.

**2.4 The registration.** Two overrides with the default values in the `SERVER_` block (`conftest.py:54-77`) and the `SEEKDB_` block (`:157-182`); the template and the generated rows regenerate. No new section, no new wizard row (`generate_examples_env.py:70` and `:76`; `wizard_generators.py:55` and `:63`).

**2.5 The documents.** `llm.md:820` and `:844` name the key beside the default; `config.md:12` and `:13` — the module-table rows — no longer name the two constants and name no key, for their column lists a module's exports and the key's places are the generated rows and the two generic sentences; `memory.md:534-537` names the key beside its default and keeps the reason.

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

*P — the existing pins*: `test_backup_rotation_keeps_last_ten` keeps what it asserts — ten kept — with the imported constant replaced by the literals it stood for (the conftest override's value); `ToySectionAdmin`'s default becomes `None` (the setting); the two store cases keep `60_000_000` in their sequences — the fixture's config carries the default; no test names one of the three constants.

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices. The table is the measured one (§6): the plan's eight rows became fourteen — the store converts the configured seconds once for both readers, so a row for the conversion stands beside the two readers'; the defaults and the bounds of the two settings classes took a row each, and so did the default and the bound of the mirror on the store's config; and three rows turn red one more existing case than the plan named, as §6 tells.

| # | mutation | must turn red |
|---|---|---|
| 1 | the persist path prunes against a literal 10 again | W1, W3, W4 |
| 2 | the persist path ignores an override | W2, the existing case that passes a count of 3 |
| 3 | the constructor admits an override of 0 | X1 |
| 4 | the store's fallback keeps a literal 60 seconds | W5 |
| 5 | the store's raise keeps a literal 60 seconds | W6 |
| 6 | the store's seconds-to-microseconds conversion is dropped | W5, W6, the three existing cases that pin the 60000000 sequences |
| 7 | `build_memory_store` hands the store the default instead of the configured timeout | W7 |
| 8 | `resolve_seekdb_config` hands over the default instead of the configured timeout | W7, W8 |
| 9 | the count's default is changed on the class | D1, D3 |
| 10 | the timeout's default is changed on the class | D2, D3 |
| 11 | the count's bound is moved (`ge=1` to `ge=0`) | D1 |
| 12 | the timeout's bound is moved (`ge=1` to `ge=0`) | D2 |
| 13 | the mirror's default is changed on the store's config | the two existing store cases and the mirror's bounds case (X2) |
| 14 | the mirror's bound is moved (`ge=1` to `ge=0`) | X2 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The usage budget ceiling and the page constants** — S4-c3.
- **A per-administrator backup count.** One key governs the base and both subclasses.
- **The engine's own session timeout.** The raise is restored to the captured value; the engine default is not this slice's.

## 6. Record of the work and the review rounds

**Status.** Delivered on `85a1e2d`; the matrix measured — fourteen rows; the first review round returned no verdict and the five candidates its trail raised are corrected in this book, and so is the second round's pair; the third round passed on `334896d`, its three findings corrected in this book. Measured before the fix on `77b0d43` (`/tmp/opencode/s4c-probe/c2/probe_pre.log`).

**The delivery.** The implementer (category deep; its report exported at 21:29) left the tree uncommitted — twenty files, 328 insertions and 69 deletions by the main agent's `git diff --stat` — with a report that declares one assertion changed and one import removed. Its report is kept as exported from the last message of its session in `.omo/handoff/s4c2/impl-report.md` (`wc -l` 73; a reasoning block of three lines stands above the report, which begins at its line 5; the eightieth message holds the first version, sent again at the eighty-third after a todo-marking turn). The export holds eighty-four messages and no acknowledgement of a refused call: nothing was blocked and nothing was worked around. The implementer ran the main agent's probe — dry-run by the main agent on the pre-fix tree before the dispatch —; the whole suite it did not run, as its brief forbade.

**The intake**, on the working tree before the commit. The probe (`/tmp/opencode/s4c-probe/c2/probe_post.log`): two fields with the defaults and the bounds of §2.1; 0 refused and 1 accepted on each; the keys read from the environment (7 and 120.0); the base constructor's parameter defaulting to `None`, its guard present; the four constants gone; the mirror on the store's config (60.0, `ge=1`); the resolved config's field present; the persist path reading the setting; both mappings carrying the field; two overrides in `conftest.py` (`:64`, `:173`), two keys in the template (`:41`, `:242`), both in `config.md`; the two module-level construction sites unchanged. The source diffs read against §2: the count's resolution at first persist — the singleton read is the config models module's `settings` attribute, the one `app/middleware/admin_auth.py:38` imports as `global_settings`, built on first access —, the three constants and the two subclasses' `__init__` overrides deleted; the timeout's chain — the field, the carrier's field, the mirror, the two mappings —, the store converting the configured seconds once (`raised_us`) for both its readers. The tests: no comment, no sleep, no sync test, no slice identifier or case code; the singleton patched through `monkeypatch` on the config models module, restored by its teardown.

**Where the delivered code stands**, on `85a1e2d`: `config/models.py` — the count's `Attributes:` entry at `:226-228` and its field at `:282-289`; the timeout's entry at `:721-723` and its field at `:752-759`. `config/section_admin.py` — the import at `:79`, the constructor at `:271`, its guard at `:284-288`, the override stored at `:295`, the resolution at `:468-475` (its read of the setting at `:474`), the pass at `:482`. `memory/seekdb_store.py` — the conversion at `:472`, the fallback at `:481`, the raise at `:491`. `memory/retrieval.py:696`; `pools/seekdb_compat.py:86` (the field) and `:134` (the mapping); `memory/retrieval_models.py:246-253`. The registration: `conftest.py:64`, `:173`; the template `:41`, `:242`; `docs/backend/config.md:46`, `:52` (and `:315`, `:343`); `docs/backend/llm.md:820`, `:844`; `docs/backend/memory.md:535`.

**The cases.** Thirteen: `test_config_settings.py:367` (D1), `:381` (D2), `:395` (D3); `test_config_section_admin.py:416` (W1), `:439` (W2), `:462` (X1); `test_models_api.py:788` (W3); `test_search_registry_admin.py:621` (W4); `test_memory_seekdb_store.py:370` (W5), `:387` (W6); `test_memory_retrieval_sql.py:542` (X2); `test_pools_seekdb.py:333` (W7), `:351` (W8). Two re-pointed: `test_models_api.py:775` — `test_backup_rotation_keeps_last_ten`, its imported constant replaced by the literals 12 and 10, the conftest override's value; and `ToySectionAdmin`'s default at `test_config_section_admin.py:76`, now `None`.

**Verified.** (`/tmp/opencode/s4c-probe/c2/gatesC/`, fifteen exit codes in `gatesC/rc.log`, thirteen of them 0): `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`; the directed run — twice the main agent named a neighbour file that does not exist (exit 4, no test ran), the third attempt the seven changed test files and three neighbours — 267 passed; the whole suite with coverage — 4604 passed, 24 groups (main: 4591); the todo freeze; the prose pins (71); the assertion baseline refreshed to 260 files, asserts 12750 and raises 966 (main: 12728 and 962); the root `gates` exit 0 — the sync-test ratchet with it. The commit `85a1e2d` holds 21 files, 347 insertions and 88 deletions, the baseline among them; without it 20 files, 328 and 69 — the implementer's counts.

**The matrix**, on `85a1e2d` (`.omo/handoff/s4c2/rows_s4c2.py`, fourteen rows; the sandbox `/tmp/opencode/s4c2`; each run's anchor check and baseline kept in files of their own, `run1-` to `run4-`, every anchor found in each — twelve in the first two runs, fourteen in the last two). A first run (`run1-matrix.log`, six test files, a baseline of 186) came out with nine rows consistent and three not: row 2 — an override ignored — turned the existing case that passes a count of 3; row 6 — the conversion dropped — turned the three existing cases that pin the 60000000 sequences; row 8 — the resolver's mapping handing over the default instead of the configured value — turned the store-mapping case too, for the store's config comes through the resolver: each the same fact's other pin, listed since. The second run (`run2-matrix.log`, the same six files, a baseline of 186): twelve rows consistent — row 1 three red (W1, W3, W4); row 2 two (W2 and the case of 3); row 3 one (X1); rows 4 and 5 one each (W5, W6); row 6 five (W5, W6 and the three sequence cases); row 7 one (W7); row 8 two (W7, W8); rows 9 and 10 two each (D1 with D3, D2 with D3); rows 11 and 12 one each (D1, D2). The first review's trail then showed the mirror's default and its bound without a row; two rows were added, and the matrix's files became seven (`test_memory_retrieval_sql.py`, the file of the mirror's bounds case, X2). The third run (`run3-matrix.log`, a baseline of 213) had thirteen rows consistent and one not: row 13 — the mirror's default changed — was planned for the three sequence cases and turned two of them and the bounds case, which pins the mirror's default too. The fourth run (`run4-matrix.log`, a baseline of 213): fourteen rows consistent — the twelve as in the second run; row 13 three red (the two sequence cases and the bounds case); row 14 one (the bounds case). The real tree untouched by every row.

**Review round 1 — no verdict (tree `83d0c55`).** The reviewer's last message carries a reasoning block and two tool parts and no report; its text is kept as the last message of its session in `.omo/handoff/s4c2/oracle-round-1.md` — 396 lines, blank at the first, 「[REASONING]」 at the second and 「[/REASONING]」 at the last, no report after it — no verdict line and no line of its own that counts the calls —, byte-identical with the exported text (`reports-identical.log`); 21 tool parts — the last two in that message — in 4 tool-bearing messages by the export (`/tmp/opencode/s4c-probe/c2/recount-r1.log`) against a budget of 22. The round passes nothing and fails nothing; it is recorded as void, and a second round was dispatched. What it read before it stopped is in that trail; the candidates the trail raised were each checked against the tree before anything was changed, and the five that held are corrected:

1. **§2.5 said `config.md:12` and `:13` would name the key beside the default; the tree's two rows name neither the constants nor the key** — their column lists a module's exports, so the design sentence was wrong, not the tree. *Corrected* in §2.5.
2. **§2.3's last sentence spoke of docstrings that described the 60 seconds**; none had — the constant's comment named no value of its own (only the engine's 10 seconds). *Corrected* in §2.3 to what was done.
3. **The matrix had no row for the mirror's default and none for its bound**, and its six files did not include the file of the mirror's bounds case. *Corrected:* two rows added and measured — the third and fourth runs, above.
4. **This record's sentence on the probe left the dry run's author unclear, and it gave a dispatch minute no log carries.** *Corrected* above.
5. **The ledger's opening entry named the first key as the audit's row writes it, without its prefix.** *Corrected* in the ledger.

The trail also weighed whether the rows 7 and 8 mutations 「drop」 the field or pass a literal: they pass the default literal, which is what a dropped keyword means to a field with that default; the two rows are worded so since. No code, no test and no gate changed with these corrections: the tree of `85a1e2d` stands as delivered.

**Review round 2 — FAIL (tree `2529d87`; P2 ×1, P3 ×1, no P1; by its own count 16 calls; 44 tool parts in 14 tool-bearing messages by the export (`/tmp/opencode/s4c-probe/c2/recount-r2.log`) against the same budget of 22; the verdict on the first line of its last message; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4c2/oracle-round-2.md` (`wc -l` 60), byte-identical with it (`reports-identical.log`). It held the code, the tests, the documents and the matrix — the scope, the two fields, the count's wiring, the timeout's chain, the four runs of the matrix, §6's numbers save one sentence, the five corrections of the first round, the documents with its three sweeps, the cases it read whole —, and it ran the seven matrix files (213 passed) and the checker; of the claims the tree does not support it named none. Two findings, each checked against the logs and the tree before it was acted on and each true:

1. **P2 — the round-1 record said the reviewer's last message was 「a reasoning block and nothing else」;** the export's count shows that message carried two tool parts as well. *Corrected* above, in the round-1 record.
2. **P3 — 「the constant's comment named no number」 read false: it named the engine's 10 seconds.** *Corrected* in §2.3 and in the round-1 record's second item.

It named as not checked: that the implementer itself ran the probe and did not run the whole suite; refusals in the implementer's export phrased other than 「blocked by the safety net」; `reports-identical.log` (it ran `cmp` itself) and the main-side figures (4591; 12728 and 962); the bodies of D1 to D3 and of W3 beyond its first lines, and of W4 to W8; the rows file beyond `MIRROR` and four keys, and the first round's trail beyond three lines; the gate logs under `gatesC/` beyond `rc.log` and the greps of three logs, the template beyond two lines, two documents beyond the sweep; and whether the brief's count of 21 files for the range `77b0d43..85a1e2d` counts the commit only — the range holds 23, the ledger and the book among them, and the book's 21 is the commit's. No code, no test and no gate changed with these corrections.

**Review round 3 — PASS (tree `334896d`; P3 ×3, no P1 and no P2; by its own count 11 calls; 21 tool parts in 5 tool-bearing messages by the export (`/tmp/opencode/s4c-probe/c2/recount-r3.log`); the verdict on the first line of its last message; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4c2/oracle-round-3.md` (`wc -l` 58), byte-identical with it (`reports-identical.log`). It held the two corrections of the second round — the first against the export's count, line by line, the second against the pre-fix file —, the round-2 record clause by clause save three wordings, the Status line, the scope, and it ran the seven matrix files (213 passed) and the checker; of the claims the tree does not support it named none. Three findings, each checked before it was acted on and each true:

1. **P3 — the round-2 record's 「named as not checked」 sentence dropped a name the report's list carried** (`MIRROR`, among what that round did read of the rows file). *Corrected* above.
2. **P3 — the round-2 record gave 44 tool parts without saying it is twice the budget**, as the round-1 sentence does. *Corrected* above.
3. **P3 — 「the documents with its own two sweeps」 could be read as two or as three; the report names three.** *Corrected* above.

It named as not checked: the content of `reports-identical.log` (it ran `cmp` for the second round's report only); the main-side figures, the gate logs beyond what the checker reads and the template's two lines — what the second round left unchecked; the ledger, not read that round and untouched since `2529d87`; the code, the tests' bodies, the documents and the matrix's four runs, held by the two earlier rounds. No code, no test and no gate changed with these corrections.

**Passing round.** The third dispatch, on `334896d`; the code it covers is at `85a1e2d`. After the passing round the tree changed by this record alone; from here it changes only — once the pull request is open — by the slice's record in the ledger.
