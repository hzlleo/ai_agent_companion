# The default endpoint becomes a real fallback entry with a validated URL (T63)

## 0. Summary

`LlmEndpointConfig` — the `LLM_` env face, three keys `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` — has been documented since the first commit as 「未配置 config.yaml 模型注册表时的兜底端点」. It never was: nothing in the backend reads its `base_url` or its `model`, so a deployment without a registry has no entry at all and fails at its first request. And its `base_url` has no rule of any kind.

The user's choice, 2026-12-15 evening (甲): wire the default endpoint as a real fallback entry and validate its URL. Three new keys carry the entry's capability limits, as the intimate channel's do; the entry is built only when the endpoint is configured; the loader hands it to the resolver after the registry's entries, so it takes every role the registry leaves unbound and nothing else; and `base_url` refuses a URL with userinfo (the earlier slice's rule) or without an http(s) scheme and host.

## 1. Measured before the fix (main agent; tree `bbffa8c`)

**1.1 The URL has no rule.** `probe_pre.py` (`/tmp/opencode/t63-probe/probe_pre.log`): `LlmEndpointConfig(base_url=…)` accepts 「https://user:password@api.example.com/v1」, 「ftp://api.example.com/v1」, 「not a url at all」 and 「https://」 — and the empty string.

**1.2 The endpoint has no reader.** The same probe: a `git grep` over `backend/src` and `scripts` for reads of the default endpoint's fields finds 「llm\.base_url: 0 hit(s)」 and 「llm\.model\b: 0 hit(s)」; the fields that are read are the key (「fallback_key = settings.llm.api_key.get_secret_value() or None」, `llm/gateway.py:931`), the two logprobs knobs (`app/main.py:309-310`) and the daily budgets. `git log -Sllm.base_url` under `backend/src` names one commit only — the first (`067848d`, 2026-11-12): the field was declared and never read.

**1.3 A deployment without a registry.** `probe_pre2.py` (`probe_pre2.log`): with the three keys and the three limits set in the environment and no `config.yaml`, `load_config_yaml` returns at its missing-file branch (`config/loader.py:343-349`) without touching the resolver; `get_model_resolver().resolve(ModelRole.CHAT)` raises `MODEL_NOT_FOUND`, reason 「角色未绑定模型条目」, `known_entries = []`. The class has seven fields today, none a capability limit.

**1.4 Where the promise is written.** The class docstring (`config/models.py:422-428`; the sentence at `:426`); the generated section title of the template and of `docs/backend/config.md:50` (「LLM — 默认端点 env 面（模型注册表经 config.yaml 配置）」, `scripts/generate_examples_env.py:73`); `config/wizard_limits.py:525-527`, which describes the key fallback only.

**1.5 The precedent.** `IntimateChannelConfig` (`llm/intimate_models.py:57-199`): six required items — base_url, api_key, model and three capability limits, each `int | None` with a blank-string-to-`None` before-validator (`:145-166`), `is_configured` (`:168-175`) and `missing_env_keys` (`:177-199`). `build_intimate_entry` (`llm/intimate_router.py:44-106`) turns it into an `LlmModelEntry`, refusing `CONFIG_INVALID` when the limits disagree or the input cap does not clear the compose floor. The resolver injects that entry as a route target that only fills a gap (`config/model_resolver.py:158-161`).

**1.6 The resolver's rules and the loader's paths.** `ModelResolver.rebuild` (`config/model_resolver.py:88-175`) binds explicit role bindings first (`:119-133`), then each entry's declared roles, the first registered winning (`:135-147`); `resolve` raises `MODEL_NOT_FOUND` for an unbound role (`:190-201`). The loader rebuilds the resolver on three paths: `load_config_yaml` through `_rebuild_runtime_resolver` (`config/loader.py:365`, the call at `:402-407`), `apply_llm_config_to_runtime` (`:687-705`), and `reset_config_runtime_state` (`:659-668`).

**1.7 The registration surfaces of a new `LLM_` key.** The test environment's overrides (`backend/src/conftest.py:114-123`; the intimate limits at `:139-141` are the shape for blank-to-unset values); the template generator's section (`scripts/generate_examples_env.py:73`); the wizard's step table, where the `LLM_INTIMATE_` step must stay before the `LLM_` step (`config/wizard_generators.py:61-62`); the generated row (`docs/backend/config.md:50`); and the tests that enumerate the keys: `test_config_settings.py:68`, `:264`, `:293`, `:322`; `test_config_examples_generation.py:42`, `:61`; `test_config_wizard.py:240`; `test_conftest_env_hardening.py:72`, `:77`. No README names `LLM_MODEL` or `LLM_BASE_URL`.

**1.8 Who assumes a role without an entry fails.** Eighteen `MODEL_NOT_FOUND` in seven test files; the representative cases build a resolver directly (`test_config_model_resolver.py:47` `test_resolve_missing_role_raises_model_not_found`, `:58` `test_resolve_optional_returns_none`) or go through the loader (`test_llm_gateway.py:304`, `test_llm_embeddings.py:328`) with no limit set in the environment. The root conftest sets the three keys (`backend/src/conftest.py:115-117`) and no limit; the only other writer is `test_config_wizard.py:4175`, which sets `LLM_API_KEY` alone.

**1.9 The rule for a new source file.** `backend/red_manifest.toml:3-5`: a new implementation must register a probe — `symbol = "<module>:<attr>"` and the test node ids expected to turn red — and may not join the grandfathered list.

## 2. Design

**2.1 Three capability limits on the default endpoint.** `LlmEndpointConfig` gains `max_context_length`, `max_input_tokens` and `max_output_tokens` — `int | None`, `ge=1`, a blank string read as `None` by the same before-validator the intimate config uses — under the keys `LLM_MAX_CONTEXT_LENGTH`, `LLM_MAX_INPUT_TOKENS` and `LLM_MAX_OUTPUT_TOKENS`. Two properties beside them: `is_configured` — base_url, model and the three limits all set; `LLM_API_KEY` is not required, a local endpoint may need no key, and the entry names `LLM_API_KEY` as its key variable — and `missing_env_keys`, in the fixed order base_url, model, context, input, output.

**2.2 The URL rule.** A field validator on `base_url`: the empty string passes (unset); anything else is stripped, refused with the earlier slice's message `BASE_URL_USERINFO_MESSAGE` (`config/model_entry.py:228`) when `url_has_userinfo` holds, and refused unless the scheme is `http` or `https` and the host is not empty — the extension tools' rule (`config/models.py:2553`). The messages state the rule and never carry the value. The validator runs at construction, so a bad `LLM_BASE_URL` refuses startup as `CONFIG_INVALID`, the settings builder naming the field.

**2.3 The builder.** A new module, `backend/src/packages/harness/llm/default_endpoint.py`: `DEFAULT_ENDPOINT_ENTRY_NAME = "llm-default-endpoint"` and `build_default_endpoint_entry(config: LlmEndpointConfig) -> LlmModelEntry | None`. `None` when the endpoint is not configured; otherwise an entry with all five registry roles, `provider="openai_compatible"`, `api_key_env="LLM_API_KEY"` and the three limits. The entry model's own rules decide the rest — the input cap must clear the compose floor, input plus output must not exceed the context — and the builder turns their failure into `CONFIG_INVALID` naming the env key, as the intimate builder does. The module is registered in `backend/red_manifest.toml` with a probe.

**2.4 The injection.** `_rebuild_runtime_resolver` appends the built entry after `config.models` before it calls `rebuild_model_resolver` — unless a registry entry already carries that name, in which case nothing is appended and the rebuild logs a warning. Nothing in the resolver changes: its rules bind the registry's entries and the explicit bindings first, and the appended entry takes only the roles they left unbound. The entry's name joins the loader's known names: a binding of a role outside the five that names it is no longer warned about when the endpoint is configured, and a route policy on that role binds to it as to any other name; when the endpoint is not configured, the binding is warned about and left unbound, as before. `load_config_yaml`'s missing-file branch rebuilds the resolver with no models, the entry and the intimate channel's config when the endpoint is configured — and, when it is not, leaves the resolver untouched, as today. `apply_llm_config_to_runtime` goes through the same function. `reset_config_runtime_state` stays a pure reset: no entry. A half-configured endpoint — some of the five required items set and the rest not — builds nothing and logs one warning per process naming the missing keys.

**2.5 The registration.** Three overrides in `backend/src/conftest.py`, set to the empty string: the fallback is off under the tests, and every test of §1.8 keeps its meaning. The template and the config document regenerate from the class; the wizard's `LLM_` step takes the three keys without a new step.

**2.6 The documents.** The class docstring says when the fallback holds: the three limits set, the registry's own entries and bindings winning. `docs/backend/llm.md` names the entry and the order; `README.md`'s model bullet names the fallback in one sentence.

**2.7 What does not change.** The key fallback of `llm/gateway.py:931`. The intimate channel and its step. The registry entries' validation. The behaviour of every deployment that sets none of the three limits, with two exceptions: a malformed `LLM_BASE_URL` — userinfo, a scheme that is not http or https, an empty host — is now refused at startup (§2.2), where before it was stored and never read; and a URL or a model set without the limits now draws one warning per process naming the missing keys, where before it drew nothing.

## 3. Whitelist

**Source.** `backend/src/packages/harness/config/models.py`; `config/loader.py`; `backend/src/packages/harness/llm/default_endpoint.py` (new); `backend/red_manifest.toml`; `backend/src/conftest.py`; `scripts/generate_examples_env.py` and `config/wizard_generators.py` only if a line must move.

**Generated, never hand-edited.** `backend/.env.example`; the generated table of `docs/backend/config.md`.

**Documents.** `docs/backend/llm.md`; `README.md`.

**Tests.** `test_config_settings.py`; `test_config_model_resolver.py`; `test_config_loader.py`; `test_config_examples_generation.py`; `test_config_wizard.py`; `test_conftest_env_hardening.py`; a new `test_default_endpoint.py`; a new `test_app_default_endpoint_startup.py`; and a test file that fails to import.

**Not allowed.** Any baseline. Git. The frontend. The resolver's own module except for a docstring made false. The wizard's other modules. Anything under `app/`.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- A configured endpoint with context 32768, input 30720 and output 2048 builds an entry named `llm-default-endpoint`, roles chat, duty, dream, look_at and embed, `api_key_env` `LLM_API_KEY`.
- An input cap of 9702 — the compose floor — is refused with a message naming `LLM_MAX_INPUT_TOKENS`; input 31000 with context 32768 and output 2048 (33048 over 32768) is refused by the limits' rule.
- With the registry declaring a chat entry and the endpoint configured, `resolve(CHAT)` returns the registry's entry and `resolve(EMBED)` the fallback's; `bound_roles` lists all five.

**4.2 Cases.** Each asserts structure and machine values. Every module-level helper that builds a fixture carries its own distinct name — `_endpoint` once, in `test_config_settings.py`, imported by `test_default_endpoint.py`; no test name or docstring carries a slice identifier or a case code. A rule sentence that appears verbatim in the implementation is not asserted as a literal inside an `assert` (the prose-pin ratchet, §1.9 of the previous book); the located values are pinned on the exception's `details`.

*C — `test_config_settings.py`*

| id | case | what it pins |
|---|---|---|
| C1 | `test_default_endpoint_limits_default_to_unset_and_map_from_env` | the three defaults are `None`; the three env keys map; a blank value reads as `None`; `0` is refused on each |
| C2 | `test_default_endpoint_base_url_refuses_userinfo_and_non_http_urls` | the empty string passes; `http://127.0.0.1:9/v1` passes stripped; a URL with userinfo, `ftp://…`, `https://` and a non-URL are each refused, and neither the refused value nor its userinfo and host parts are in the messages |
| C3 | `test_default_endpoint_is_configured_needs_the_url_the_model_and_the_limits` | the five required items set → configured; each one missing → its key in `missing_env_keys`, in the fixed order; the key is not among the five |

*B — `test_default_endpoint.py`*

| id | case | what it pins |
|---|---|---|
| B1 | `test_build_default_endpoint_entry_builds_a_five_role_entry` | the entry of §4.1: name, five roles, provider, key variable, the three limits |
| B2 | `test_build_default_endpoint_entry_is_none_when_unconfigured` | no limits → `None`; limits but no model → `None` |
| B3 | `test_an_input_cap_at_the_compose_floor_is_refused_naming_the_key` | `CONFIG_INVALID`; `LLM_MAX_INPUT_TOKENS` in the details; the numbers nowhere they need not be |
| B4 | `test_limits_that_disagree_are_refused` | input plus output over the context → `CONFIG_INVALID` |

*R — `test_config_model_resolver.py` and `test_config_loader.py`*

| id | case | what it pins |
|---|---|---|
| R1 | `test_the_default_endpoint_fills_only_the_unbound_roles` | a registry with a chat entry and the endpoint configured: chat is the registry's entry, the other four the fallback's |
| R2 | `test_an_empty_registry_with_the_default_endpoint_resolves_every_role` | `load_config_yaml` on a file with no models and the endpoint configured: all five resolve to the fallback |
| R3 | `test_a_missing_config_file_with_the_default_endpoint_rebuilds_the_resolver` | the branch of §1.3: no file, the endpoint configured → the resolver holds the fallback |
| R4 | `test_a_missing_config_file_without_the_default_endpoint_leaves_the_resolver_untouched` | no file, no limits → the resolver is as it was |
| R5 | `test_reset_clears_the_default_endpoint` | after `reset_config_runtime_state` no role resolves, with the endpoint configured |
| R6 | `test_an_explicit_binding_wins_over_the_default_endpoint` | `role_bindings` naming a registry entry for a role the fallback also declares |
| R7 | `test_a_registry_entry_named_like_the_fallback_keeps_its_name` | a registry entry that carries the fallback's name: nothing is appended, and the name resolves to the registry's entry |
| R8 | `test_a_missing_config_file_wires_the_intimate_channel` | no file, the endpoint configured and an intimate config passed: the resolver holds the fallback and the intimate channel |

*S — the real startup, `test_app_default_endpoint_startup.py` (new)*

| id | case | what it pins |
|---|---|---|
| S1 | `test_startup_without_a_config_file_resolves_chat_from_the_default_endpoint` | the real `create_app()` through uvicorn's `LifespanOn` from an empty scratch directory with the endpoint configured: startup succeeds and the resolver's chat entry is the fallback |
| S2 | `test_a_refused_base_url_refuses_startup` | the same with `LLM_BASE_URL` carrying userinfo: startup fails and the terminal text names the field, not the value |

*G — registration, `test_config_examples_generation.py`*

| id | case | what it pins |
|---|---|---|
| G1 | `test_the_template_lists_the_three_limit_keys_as_unset` | the three keys in `.env.example` with empty defaults, and in the generated row of `config.md` |

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices.

| # | mutation | must turn red |
|---|---|---|
| 1 | the loader does not append the entry | R1, R2 |
| 2 | the missing-file branch is left as it was | R3, S1, R5, R8 — the reset case fetches its entry back through that branch, and the intimate-channel case needs its rebuild |
| 3 | the entry is placed before the registry's entries | R1 |
| 4 | the reset keeps the entry | R5, S2 — the refused-URL startup builds the endpoint in its cleanup |
| 5 | the builder returns an entry whatever the configuration | B2, R4, and the thirteen loader cases that go through the builder with no limit set |
| 6 | the userinfo rule is dropped from the validator | C2, S2 |
| 7 | the scheme-and-host rule is dropped | C2 |
| 8 | the floor check is gone from the builder | B3 |
| 9 | `is_configured` ignores the output cap | C3 |
| 10 | the name guard is removed | R7 |
| 11 | the missing-file rebuild drops the intimate config | R8 |

One more mutation was tried and withdrawn: the blank-to-`None` validator removed from the three limits kills import under the test environment — the three blank overrides make it load-bearing at import — so the suite cannot start and no case can turn red; C1's blank assertion and the import itself are its guards.

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, `red-probe-gate`, then the touched test files. From the root: `python3 scripts/count_sync_tests.py --enforce`, `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **Choosing which roles the fallback takes.** It takes every unbound role; an operator who wants it for one role only leaves the registry to cover the rest.
- **Requiring the key.** `LLM_API_KEY` stays optional for the fallback; the intimate channel keeps requiring its own.
- **The wizard's probe.** The back-fill reads the key the way it did; it does not read the fallback's limits.
- **Other env faces' URLs.** The search providers and the tool extensions have their rules; whether every env face that carries a URL has one was not looked at beyond the default endpoint.

## 6. Record of the work and the review rounds

**Status.** Delivered on `a1ca4ce`; the ten findings of the first review corrected on `6cf9f4c`; the second round's three findings corrected — the loader's two docstrings on `e6303fa`, the book on `d6b1361` and `4c4319d`, the matrix builder's docstring on disk (it is not in the tree); the third round's two findings corrected in this book, with its record; the fourth round's four corrected in this book and in the checker's list on disk, with the record; the fifth round's two corrected in this book, with its record; the sixth round passed on `3d51e91`. Measured before the fix on `bbffa8c` (`/tmp/opencode/t63-probe/probe_pre.log`, `probe_pre2.log`).

**The delivery.** One implementer (deep-low), about a quarter of an hour by the main agent's clock; its report is kept in `.omo/handoff/t63/impl-report.md`. Fifteen files, all inside §3 — seven source and generated files, two documents, four test files changed and two new. It confirmed the expected values of §4.1 against the tree — the compose floor printed from the tree before pinning — and found no discrepancy. It pointed out that the brief sent to it said eighteen cases while the book's tables define sixteen; the book is right (the eighteen of §1.8 is the count of `MODEL_NOT_FOUND` in the tests, not of cases). Its red probe, `default-endpoint-entry-removal`, turned nine cases red with no import-caused red. Its own gates: `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `conftest-env` (253 keys), `docs-truth`, `doc-counts`, `surface-check`, `red-probe-gate` (68 probes), the eight test files of §3 — six touched, two adjacent — 329 passed; the root `gates` stopped at the assertion freeze, two new test files outside the baseline, and at the hash-roots gate, three untracked files — both the main agent's to settle.

**The intake.** The source diffs read against §2: the validator (`config/models.py:499-526`) lets the empty string through, strips, refuses userinfo with the earlier slice's message and refuses a scheme that is not http or https or an empty host, neither message carrying the value; the three limits (`:459-467`) carry the blank-to-`None` validator (`:530`); `build_default_endpoint_entry` (`llm/default_endpoint.py:147`) builds the five-role entry and checks the compose floor with the block settings read from the environment, line for line as the intimate builder does (`:175-176`). No test file lost a line; nothing added carries a slice identifier or a case code.

**Where the delivered code stands**, on `e6303fa`: `config/models.py` — `LlmEndpointConfig` at `:422`, the three limits from `:459`, `_validate_base_url` at `:499` (the userinfo rule `:521-522`, the scheme-and-host rule `:524-525`), `_blank_limit_env_to_none` at `:530`, `is_configured` at `:568`, `missing_env_keys` at `:580`; `llm/default_endpoint.py` — `DEFAULT_ENDPOINT_ENTRY_NAME` at `:53`, the five roles at `:56`, the key variable at `:65`, `build_runtime_endpoint_config` at `:81`, `is_partially_configured` at `:108`, `log_incomplete_default_endpoint_once` at `:129`, `build_default_endpoint_entry` at `:147`; `config/loader.py` — the name imported at `:76`, the contract's clauses at `:346-349` and `:702-704`, the missing-file branch's rebuild at `:366-376`, `_rebuild_runtime_resolver` at `:406` with the name guard at `:443-444` and the append at `:451-453`, the known names at `:460`, the reset at `:712` untouched; `backend/src/conftest.py:127-129` (three blank overrides); `backend/red_manifest.toml:805-806` (the probe); `backend/.env.example:137-143` and `docs/backend/config.md:50` (generated).

**The cases.** Eighteen on `6cf9f4c` — sixteen delivered, two added with the first review's corrections: `test_config_settings.py:303` (C1), `:333` (C2), `:358` (C3); `test_default_endpoint.py:16` (B1), `:39` (B2), `:45` (B3), `:61` (B4); `test_config_loader.py:247` (R1), `:266` (R2), `:278` (R3), `:291` (R4), `:306` (R5), `:320` (R7), `:343` (R8); `test_config_model_resolver.py:78` (R6); `test_app_default_endpoint_startup.py:32` (S1), `:64` (S2); `test_config_examples_generation.py:61` (G1).

**Verified by the main agent on the delivered tree** (`/tmp/opencode/t63-probe/gatesD/`): the new files staged, the hash-roots closed set holds — 931 files; `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `conftest-env`, `red-probe-gate`; the ten touched and adjacent test files — 376 passed (`ten.log`); the whole suite with coverage — 4539 passed, 24 groups (`coverage.log`; main: 4523); the assertion baseline refreshed to 260 files, asserts 12459 and raises 941 (was 258 files, 12401 and 937); the root `gates` exit 0. The commit holds 16 files, 832 insertions and 24 deletions.

**The matrix.** `.omo/handoff/t63/rows_t63.py` through the executor of the earlier slices (`build_t63.py`, the sandbox `/tmp/opencode/t63`). Baseline, no mutation, on the delivered tree: 113 passed — that log was overwritten by the rerun's, which shows 115. The first run (`/tmp/opencode/t63-probe/matrix-run1.log`): rows 1, 3, 6, 7 and 8 consistent; five not. Two for collateral the table had not named — R5 fetches its entry back through the missing-file branch (row 2), and the refused-URL startup builds the endpoint in its own cleanup (row 4); one for collateral inherent to the mutation — with the entry built whatever the configuration, every loader case that passes through the builder crashes, thirteen of them (row 5); one that kills import outright and was withdrawn (the tenth mutation of the paragraph under the table); one narrowed to the output cap (row 9). The lists completed by what the runs showed — the executor then numbered its rows by its own keys, 1 to 8 and 10, so `matrix-run2.log` shows its rows 2, 4, 5 and 10 consistent and its row 9 the one mismatch, the withdrawn mutation; the counts of red in those two runs, by the table's rows 1 to 9: 2 / 3 / 1 / 2 / 15 / 2 / 1 / 1 / 1. After the first review's corrections the rows file was numbered as the table and two rows added; on `6cf9f4c` the whole table was run again (`matrix-run3.log`, after a baseline of 115 passed in `matrix-baseline.log`): eleven rows consistent, the counts of red 2 / 4 / 1 / 2 / 15 / 2 / 1 / 1 / 1 / 1 / 1.

**Verified again on the corrected tree `6cf9f4c`** (`/tmp/opencode/t63-probe/gatesF/`): `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `docs-truth`, `doc-counts`, the prose-pin gate (71), the hash-roots closed set (931 files); the eight test files of §3 — 331 passed (`eight.log`); the whole suite with coverage — 4541 passed, 24 groups (`coverage.log`); the assertion baseline refreshed to 260 files, asserts 12466 and raises 941 (`baseline.log`); every exit code 0 (`rc.log`). The commit holds 6 files, 84 insertions and 38 deletions.

**Review round 1 — FAIL (tree `10b4e99`; P2 ×4, P3 ×6, no P1; by its own count 22 calls — the whole of its budget; 38 tool parts in 8 tool-bearing messages by the export (`/tmp/opencode/t63-probe/recount-r1.log`); the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/t63/oracle-round-1.md`, byte-identical with it (`reports-identical.log`). Its verdict on the code: 「The code does what the book says.」 Ten findings, each checked against the tree before it was acted on and each true:

1. **P2 — §2.7 said 「The behaviour of every deployment that does not set the three limits.」;** the validator runs at construction on both load paths, so a malformed `LLM_BASE_URL` now refuses startup with or without the limits. *Corrected:* the sentence carried one exception — the second round found it one short (its record below).
2. **P2 — the delivery record said 「the eight touched test files」;** six test files were touched; the other two of §3's eight are adjacent. *Corrected* above.
3. **P2 — the matrix record cited 「rows 2, 4, 5 and 9 consistent」 from the second run;** the executor's row 9 in that log is the withdrawn mutation and its one mismatch — the consistent narrowed row was its row 10. *Corrected:* the executor's numbering is stated, and the rows file is now numbered as the table.
4. **P2 — the third settings case's docstring and its table row said six items;** `is_configured` covers five — the key is not among them. *Corrected:* the docstring and the row.
5. **P3 — the fallback's name joins the loader's known names, so an alias binding that names it is registered when the endpoint is configured;** neither §2.4 nor the docstring said so. *Corrected:* one sentence in each.
6. **P3 — a registry entry already named `llm-default-endpoint` would be replaced by the appended fallback for lookups by name;** *Corrected:* nothing is appended when a registry entry carries the name, and the rebuild warns; the case R7 and the matrix row 10 pin it.
7. **P3 — the README's note on the startup refusals did not name the default endpoint's URL rule;** *Corrected:* one sentence (`README.md:78`).
8. **P3 — the missing-file rebuild did not pass the intimate channel's config;** *Corrected:* it does; the case R8 and the matrix row 11 pin it.
9. **P3 — the second settings case's no-leak check looked for the whole URL only;** *Corrected:* the URL's own credential values and host are asserted absent.
10. **P3 — three loose statements.** 「Every fixture row carries its own name」 said nothing about which rows; the settings helper was defined twice; the record's range for the three limits ran two fields too far. *Corrected:* the sentence names the module-level helpers; the helper is defined once and imported; `:459-467`.

Before the second round the main agent read what the first had named as not checked and changed one thing: the citation of the extension tools' rule in §2.2 moved from the pre-fix line to the delivered tree's (`config/models.py:2553`). The wizard's key read needs no change — a construction failure returns no key, as before (`config/wizard_limits.py:532-535`).

**Verified again on `e6303fa`** (`/tmp/opencode/t63-probe/gatesI/`): `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `docs-truth`, `doc-counts`, the prose-pin gate (71), the hash-roots closed set (931 files); the six test files — 125 passed (`six.log`); the whole suite with coverage — 4541 passed, 24 groups (`coverage.log`). The commit holds 1 file, 4 insertions and 2 deletions. The matrix was not run again: the commit changes two docstrings and no line of code.

**Review round 2 — FAIL (tree `0047ddb`; P2 ×1, P3 ×2, no P1; by its own count 22 calls — the whole of its budget; 38 tool parts in 8 tool-bearing messages by the export (`/tmp/opencode/t63-probe/recount-r2.log`); the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/t63/oracle-round-2.md`, byte-identical with it (`reports-identical.log`); its verdict stands on the report's two-hundred-fifty-second line, the lines before it being its working. Of the first round's ten corrections it wrote that each does what its finding asked, and of the two cases and the two matrix rows added with them that they are true and discriminating; every count and line number of §6 that it read held. Three findings, each checked against the tree before it was acted on and each true:

1. **P2 — §2.7, corrected for the first round's finding 1, named one exception where the tree has two;** `is_partially_configured` is true when any of the five required items is set, so a deployment that sets the URL or the model and none of the limits now draws one warning per process at startup, where on main it drew nothing — and §2.4 described a half-configured endpoint as limits set with the URL or the model blank, so the mirror shape was named nowhere. *Corrected:* two exceptions in §2.7, and the half-configured endpoint defined as some of the five set and the rest not.
2. **P3 — the `Raises` clauses of `load_config_yaml` and of `load_all_config` still said a file must exist before `CONFIG_INVALID` can be raised;** since the slice the default endpoint's env face refuses with no file at all. *Corrected:* one cause added to each (`config/loader.py:346-349`, `:702-704`).
3. **P3 — the matrix builder's docstring (`.omo/handoff/t63/build_t63.py`, a local tool) still said ten rows, a sandbox under t61 and its predecessor's name.** *Corrected* there before it is reused.

It named as not checked: the first attempt at the first round's finding 9 — no artifact of it exists, and the record's clause about it is removed above; the `gatesD/` logs behind the delivered tree's numbers (held by the first round); `backend/.env.example:137-143` and the cases R6 and G1 (unchanged since the first round's tree, which read them); `rejection_reason` and `rejection_cause`; the loop of the third settings case (the matrix's row 9 turns it red); the sandbox's per-row logs; and which tree `matrix-run3.log` was run on — it was run on `6cf9f4c` (the run's log names no tree).

**Review round 3 — FAIL (tree `4c4319d`; P2 ×1, P3 ×1, no P1; by its own count 22 calls — the whole of its budget; 40 tool parts in 9 tool-bearing messages by the export (`/tmp/opencode/t63-probe/recount-r3.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/t63/oracle-round-3.md`, byte-identical with it (`reports-identical.log`). It held the second round's three corrections and every count and line number of §6 that it read — among them the sandbox's per-row logs against `matrix-run3.log` and the tree of that run by its marks. Two findings, each checked against the tree before it was acted on and each true:

1. **P2 — the Status line put all three of the second round's corrections on `e6303fa`, a commit of one file of docstrings;** that commit holds the second finding's correction only, the first's is on `d6b1361`, its record's last clause on `4c4319d`, and the third's is in the matrix builder, which is not in the tree. *Corrected* in the Status line.
2. **P3 — §2.7's 「every deployment that does not set the three limits」 read literally leaves out a third shape;** a limit set alone, with neither the URL nor the model, draws the warning too and was named by neither exception. *Corrected:* 「every deployment that sets none of the three limits」 — under that reading the two exceptions are complete.

It named as not checked: the commit the sandbox copy of the third matrix run was taken from — the run's log names no tree; the commit times are now beside it (`/tmp/opencode/t63-probe/matrix-run3-tree.log`: `6cf9f4c` committed at 15:31:38, the run's two logs written at 15:31:58 and 15:32:56, the next commit at 15:38:22); that main drew nothing for a half-configured endpoint (`main_half_configured.log`: `is_partially_configured`, `log_incomplete_default_endpoint_once` and `build_default_endpoint_entry` — none of the three exists on `9b1e205`); the exit codes of the `gatesI/` runs (`gatesI/rc.log`: every one 0); and the rest of its list — `format_validation_reason` and the body of S2, the `def` line above the second `Raises` clause (`load_all_config`, `config/loader.py:684`), two clauses that rest on the earlier reports, and line numbers it did not open (each checked on `e6303fa` by `book_check.py`).

**Review round 4 — FAIL (tree `6b05196`; P2 ×1, P3 ×4, no P1; by its own count 22 calls — the whole of its budget; 36 tool parts in 7 tool-bearing messages by the export (`/tmp/opencode/t63-probe/recount-r4.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/t63/oracle-round-4.md`, byte-identical with it (`reports-identical.log`). It held the third round's two corrections, read every sentence added since that round, and wrote that the code is unchanged since `e6303fa` and that its six test files pass. Five findings; four were checked against the tree and the logs and are true, one is not:

1. **P2 — the round-3 record gave the next commit's time as 15:41:20;** the next commit after `6cf9f4c` is `5523a12`, at 15:38:22 — 15:41:20 is the one after it — and the log beside the record listed three commits, not that one. The bracket stands (the run's logs precede 15:38:22 by more than five minutes); the figure did not. *Corrected* above, and the log now lists the four commits after `10b4e99`, up to `e6303fa`.
2. **P3 — the record was said to call a report's line 「the last line but two」 at two places;** neither line carries the phrase — it is the brief's wording, not the book's (a search of the book for it finds nothing outside this quotation). Nothing to correct.
3. **P3 — the round-3 record's item 1 said the second round's first finding was corrected on `d6b1361` and `4c4319d`;** the correction of §2.7 and §2.4 is on `d6b1361` alone, and `4c4319d` holds one clause removed from that round's record. *Corrected* above.
4. **P3 — the round-3 record said every line number the third round did not open is checked on `e6303fa` by `book_check.py`;** `config/models.py:422` was checked against `bbffa8c` only, of `:459-467` the first line only, and `backend/src/conftest.py:128` not at all. *Corrected:* three line references added to the script's list for `e6303fa`.
5. **P3 — the round-3 record's clause on `main_half_configured.log` said 「none of the three names」 and named none, nor did the log.** *Corrected:* the three names are in the record and in the log.

**Review round 5 — FAIL (tree `f540ffc`; P2 ×1, P3 ×1, no P1; by its own count 20 calls, of the 22 its brief allowed; 34 tool parts in 7 tool-bearing messages by the export (`/tmp/opencode/t63-probe/recount-r5.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/t63/oracle-round-5.md`, byte-identical with it (`reports-identical.log`). It held the fourth round's four corrections and every figure the record added, and wrote that the code is unchanged since `e6303fa` and that its six test files pass; it also took four of the six items the fourth round had named as not checked — `is_configured` covers the five items, so §2.7's two exceptions are complete, and a rendered validation reason carries no submitted limit value. Two findings, each checked against the tree and the reports before it was acted on and each true:

1. **P2 — the round-4 record's second sentence credited that round with holding every other sentence added since the third;** its report did not hold five of them — they were its findings. *Corrected:* it read every sentence added since that round.
2. **P3 — the round-4 record's item 2 said a search of the book for the phrase finds nothing;** at HEAD the search finds that item's own quotation. *Corrected:* nothing outside this quotation.

One sentence it read as true but did not grade was made exact: the log lists the four commits after `10b4e99`, up to `e6303fa`.

It named as not checked: what pydantic's own messages for the limits carry — now measured (`/tmp/opencode/t63-probe/limits_reason.log`): five malformed limit values rendered through `format_validation_reason` on the real `LlmEndpointConfig`, the submitted value in none; and the other items of its list — the three references are the three the round-4 record's item 4 names; the fifty old references are the checker's; the fourth round's report was compared with its export when it was saved (`reports-identical.log`, its fourth line); the matrix builder's docstring was held by the third round, `gatesI/rc.log` by the fourth.

**Review round 6 — PASS (tree `3d51e91`; P3 ×1, no P1 and no P2; by its own count 19 calls, of the 22 its brief allowed; 31 tool parts in 6 tool-bearing messages by the export (`/tmp/opencode/t63-probe/recount-r6.log`); the last `git status --porcelain`, empty; its verdict on the report's first line).** Its report is kept as exported from the session's last message in `.omo/handoff/t63/oracle-round-6.md`, byte-identical with it (`reports-identical.log`). It held both of the fifth round's corrections and every figure of the round-5 record, compared the fifth round's report with its export itself, and wrote that the code is unchanged since `e6303fa` and that its six test files pass; of the claims the tree does not support it named none. One finding, checked against the fourth and the fifth reports before it was acted on and true:

1. **P3 — the round-5 record's second sentence said the fifth round took what the fourth had named as not checked;** the fourth's list has six items and the fifth took four of them. *Corrected:* four of the six.

**Passing round.** The sixth dispatch, on `3d51e91`; the code it covers is at `e6303fa`. After the passing round the tree changed by that one phrase of the round-5 record, this record and the Status line; from here it changes only — once the pull request is open — by the slice's record in the ledger.
