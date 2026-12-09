# Task book — Model entries carry their capability limits: three fields, their rules on the model, and the wizard's back-fill (T39)

## Summary (12 lines)

1. Scope: ledger T39 — `LlmModelEntry` gains three required integer fields, `max_context_length` (C), `max_input_tokens` (I) and `max_output_tokens` (O), and the audit's three rules hold on the model itself, so that every way an entry comes into being validates the same way: `config.yaml`, the multimodal fallback chain, the admin API, and the intimate channel's code-built entry. Branch `fix/llm-model-entry-limits-t39` on main `52252d2`; slice name `llm-model-entry-limits`.
2. The user's decision and two defaults. The user confirmed the fields belong to the original design — 「如果没有是违规」 — and the ledger's T39 row lists the surfaces: the entry model and its rules, the registry API, the admin console form, the config wizard, the example template, and a migration strategy for existing files. Two readings were put to the user on 2026-12-08 and not answered; this slice proceeds on the audit's recommended defaults and puts them before the user again (§1.9): O may be 0 for an entry that only serves `embed`; an existing `config.yaml` is migrated by the audit's 甲 — the loader refuses it and names every offending entry, and the wizard back-fills the numbers.
3. What an operator sees. A `config.yaml` whose entries lack the fields no longer loads; the error lists every offending entry — models and the fallback chain together — with every failing location and the file's path. `pixi run setup` then asks for the three numbers of each such entry, validates the whole section through the loader's own parse, writes the file back atomically and keeps `config.yaml.bak`; `pixi run setup -- --dry-run` lists what would be asked. A file the loader would still reject ends the wizard with exit 1 and nothing written to `config.yaml`. The admin console and the API require the three numbers. The example template carries illustrative numbers for every entry.
4. The rules live on `LlmModelEntry` as a model validator: R1 — the three are required integers, C ≥ 1, I ≥ 1, O ≥ 0, and O = 0 only for an entry whose declared roles are non-empty and all `embed`; R2 — I + O ≤ C; R3 — `default_params.max_tokens`, when set, ≤ O.
5. The loader names every offending entry instead of failing on the first; the fallback chain's two entries are reported the same way. The admin API maps a rule violation to a 422 `VALIDATION_ERROR` (the `look_at` precedent); a request body that lacks the fields is a 400 from the request-validation handler, as today for any missing field.
6. The intimate channel's entry is built in code from an env-driven configuration that carries no limits today — the audit's list of surfaces did not include it. Three new keys, `LLM_INTIMATE_MAX_CONTEXT_LENGTH`, `LLM_INTIMATE_MAX_INPUT_TOKENS`, `LLM_INTIMATE_MAX_OUTPUT_TOKENS`, feed it; missing keys — and empty values, the form the template and the wizard write — take the channel's existing half-configured path (disabled, one warning per process); an inconsistent triple is a `CONFIG_INVALID`.
7. The wizard's back-fill is new: before this slice the wizard copied the example file verbatim and never looked at a model entry. The new step runs after the three files are written, reads the existing `config.yaml` through the loader's own reader, asks for the missing numbers key by key with the audit's hints, validates each completed entry and then the whole section through the loader's own parse, and writes the file back atomically with a `.bak`. `--dry-run` reports the gaps and checks that the loader would accept the file. It queries no endpoint in this slice.
8. No request-time behaviour changes: nothing reads the three numbers yet. The derived-limits slice that follows this one is their first consumer; this slice only adds the fields, the rules and the surfaces.
9. Tests: eighty-three backend cases and eight frontend cases are added across eight files; the existing helpers of every test file that builds an entry gain the three keys. The matrix has sixty-one rows — fifty-six on the backend, five on the frontend — written before the implementation where it could be, extended after each review round and after the PASS, and corrected by observation wherever a wording could not express its clause (§3.3).
10. Out of this slice: every derived limit of the audit's S1 (request `max_tokens`, budgets, trimming, R4); the admin page's table (the numbers are editable in the dialog and not shown as columns); endpoint queries in the wizard; the three audit calibrations still open for the user (validation bounds, sandbox trees, dead code).
11. Six readings are put before the user (§1.9), the two defaults first.
12. Commits as landed: ledger first (`c7c0912`, `34bf6e3`), then this book, the implementation with the regenerated examples and DTO fixture, the review records; the LEDGER slice record last.

---

## §0 Background and measured data

### §0.1 Why the rules sit on the model

The user's T11 principle, verbatim: 「重发预算 和 其他类似地方都要做成基于模型 上下文长度、最大输入输出 和 对应公式派生的（如果不适合做成公式派生的，那就必须做成可配置的，当前值为默认值）。」 The formulas need the three numbers per model entry, and the ledger's T39 row records the user's confirmation that the fields were part of the original design: 「如果没有是违规」. The audit (`docs/plans/hardcoded-limits-verdicts.md` §Q2.3–Q2.4) fixed the rules R1–R3, the migration options, and the registration surfaces. An entry reaches the system by four roads (§0.2); rules written in `parse_model_entry` would cover one of them. A pydantic model validator covers all four, and `LlmConfig._validate_role_bindings` is the file's precedent for one.

### §0.2 Measured facts (main agent; tree `52252d2`)

**The entry model and its parse.** `backend/src/packages/harness/config/model_entry.py`: `ModelRole` 48–62 (`chat` / `duty` / `dream` / `look_at` / `embed`); `SUPPORTED_MODEL_ROLES` 66; `LlmModelEntry` 69–101 — `name`, `provider`, `base_url`, `api_key_env`, `model`, `roles`, `concurrency` (None or ≥ 1), `multimodal`, `default_params: ChatRequestParams | None`; `_strip_non_empty` 103–120. `parse_model_entry` 148–217: rejects a non-mapping and a non-list `roles` with `CONFIG_INVALID`, builds with `str(raw.get(...))` for the text fields, `int(concurrency_raw)` when present, `ChatRequestParams.model_validate` for `default_params`, and constructs at 207–217. `ChatRequestParams.max_tokens` (`backend/src/packages/harness/llm/llm_models.py:287`): None by default, `ge=1`.

**Four roads by which an entry comes into being.** (1) `parse_model_entry`, called from one place outside tests: `backend/src/packages/harness/config/loader.py:316`, a list comprehension inside `_parse_llm_section` (295–357). (2) The fallback chain: `MultimodalFallbackConfig` (`backend/src/packages/harness/config/models.py:1698–1716`) holds `local` and `remote` as `LlmModelEntry | None` and is parsed by `MultimodalFallbackConfig.model_validate(raw_fallback)` at `loader.py:337` — directly, not through `parse_model_entry`. (3) The admin API: `RegistryAdminService.create_entry` (`backend/src/packages/harness/config/registry_admin.py:315–363`) constructs from the DTO at 341–350; `update_entry` (365–418) merges the provided fields into `dict(entry.model_dump())` and re-validates the whole entry with `LlmModelEntry.model_validate(merged)` — its comment at 393 says `model_copy(update=)` is not used because it bypasses validation. (4) The intimate channel: `build_intimate_entry` (`backend/src/packages/harness/llm/intimate_router.py`, constructs at 60–67) builds an entry from `IntimateChannelConfig` with `name`, `provider`, `base_url`, `api_key_env`, `model` only.

**The loader.** `load_config_yaml` (`loader.py:157–230`): a missing file is legal and returns `runtime_llm_config` (the default `LlmConfig()`, line 102); a YAML error, a non-mapping top level or a non-mapping `llm` section becomes `CONFIG_INVALID` through `_wrap_config_invalid`; `_parse_llm_section` is called at 222–226 with `except BusinessException: raise` and any other exception wrapped; `_rebuild_runtime_resolver` runs at 229, outside that `try`. A failing entry today raises `ValidationError` from the comprehension and is wrapped with the whole message — the first bad entry stops the load and the message does not say which entry it was.

**The intimate channel's configuration.** `IntimateChannelConfig` (`backend/src/packages/harness/llm/intimate_models.py:55–125`): a `BaseSettings` with `env_prefix="LLM_INTIMATE_"`; fields `enabled`, `base_url`, `api_key`, `model`, `temperature`, `min_intimacy_level`; `is_configured` (128–134) is "no missing key"; `missing_env_keys` (137–151) lists `BASE_URL`, `API_KEY`, `MODEL` in that order. The keys reach the example env template and the docs table by generation — `scripts/generate_examples_env.py:72` holds the section whose title says 「base_url / api_key / model 三项齐全且开关开启才生效」, and `backend/.env.example:152–167` lists the six keys. `backend/src/conftest.py:117` hard-overrides the seven `LLM_INTIMATE_*` names. `backend/src/tests/unit/test_llm_intimate_channel.py:297–343` asserts the exact `missing_env_keys` tuples and the six-key env mapping.

**The admin API and its errors.** DTOs (`backend/src/packages/harness/config/registry_admin_dtos.py`): `ModelEntryCreateDTO` 68 (`name` 1–128, `model` 1–256, `concurrency` None or ≥ 1), `ModelEntryUpdateDTO` 147 (None = unchanged), `ModelEntryMaskedDTO` 243 (adds `resolved_roles`), `RegistryStateDTO` 276, `RoleBindingDTO` 292. The endpoints (`backend/src/app/api/models.py`: 44, 58, 69, 89, 116) do no error mapping of their own. `_mask_entry` (`registry_admin.py:223–244`) maps field by field; `_entry_to_section` (102–125) persists field by field and `_fallback_to_section` (128–141) reuses it. `ErrorCode.VALIDATION_ERROR` is 422 and `CONFIG_INVALID` 422 (`backend/src/packages/harness/core/errors.py:150, 164`); a request body that fails validation is an HTTP 400 with `code=VALIDATION_ERROR` from `validation_exception_handler` (`backend/src/app/middleware/error_handler.py:77–100`). The precedent for a model's own `ValidationError` is `backend/src/app/api/look_at.py:218`: `BusinessException(code=ErrorCode.VALIDATION_ERROR, …, details={"reason": str(exc)[:300]})`.

**Generated files that guard themselves.** The example trio is regenerated by `pixi run gen-examples` (`backend/pixi.toml:219`) and compared byte for byte with the committed files by `backend/src/tests/unit/test_config_examples_generation.py` (6 cases). `LlmConfig.default_models()` (`models.py:1803`–) feeds `generate_config_example_yaml()` (`scripts/generate_examples_yaml.py:225`–): `_model_entry_lines` (166–192) renders the keys of a model entry explicitly, `generate_yaml_field_comments(LlmModelEntry)` (93) renders every field's description automatically, and the fallback example is a block of literal lines at the end of the function. The DTO JSON-schema fixture is regenerated by `pixi run export-dto-schemas` (`backend/pixi.toml:222`) into `frontend/src/test/contract/dtoSchemas.json` and compared by `frontend/src/test/contract/dtoContract.test.ts` and `backend/src/tests/unit/test_dto_schema_fixture.py` (2 cases).

**The wizard.** `run_wizard` (`backend/src/packages/harness/config/wizard.py:251–357`): checks the three example files exist, parses the env template, loads the existing `.env` values as defaults, collects the answers per step — injected `answers` or `_prompt_field` (96–162), which re-asks a boolean up to `_BOOL_PROMPT_MAX_ATTEMPTS` times — prints the summary, returns after a preview in `--dry-run`, asks for confirmation, then calls `write_config_files(values, confirm_overwrite=…)` (`wizard_generators.py:231`–): `.env` from the template, `config.yaml` copied verbatim from `config.example.yaml` (an existing file with different content is kept unless the overwrite is confirmed; non-interactive keeps it), `extensions_config.json` copied. `main()` (359–) parses `--dry-run` and `--non-interactive`. `wizard_paths.CONFIG_FILE` is `backend/config.yaml` (`wizard_paths.py:49`). No file under `wizard*.py` looks at a model entry. `pixi run setup` runs the wizard (`backend/pixi.toml:226`). `backend/src/tests/unit/test_config_wizard.py` has 51 cases.

**The frontend.** `frontend/src/types/model-registry.ts`: `ModelEntryMasked` 23, `ModelEntryCreateRequest` 67, `ModelEntryUpdateRequest` 93. `frontend/src/pages/models/modelsFormModel.ts`: `ModelEntryFormState` 33–52, `createEmptyEntryForm` 58, `entryToFormState` 73, `validateEntryForm` 110–137 (name 1–128, model 1–256, `base_url` http(s), `concurrency` a positive integer when filled), `formToCreateRequest` 154, `formToUpdateRequest` 168. `ModelEntryDialog.tsx`: the `concurrency` input at 206–228 is the numeric-input pattern, roles 241, multimodal 249. `ModelsPage.tsx` lists the entries in a table (181–190) and is not touched.

**Tests that exist.** Baseline of the nineteen backend files the slice touches — `cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_config_model_entry.py src/tests/unit/test_config_llm_wire.py src/tests/unit/test_config_model_resolver.py src/tests/unit/test_config_multimodal_fallback.py src/tests/unit/test_models_api.py src/tests/unit/test_config_loader.py src/tests/unit/test_config_wizard.py src/tests/unit/test_llm_intimate_channel.py src/tests/unit/test_llm_gateway.py src/tests/unit/test_llm_embeddings.py src/tests/unit/test_llm_route_policy.py src/tests/unit/test_llm_tool_calling.py src/tests/unit/test_pools_llm_pool.py src/tests/unit/test_look_at_service.py src/tests/unit/test_sticker_api.py src/tests/unit/test_sticker_service.py src/tests/unit/test_wechat_gui_reader.py src/tests/unit/test_dto_schema_fixture.py src/tests/unit/test_config_examples_generation.py -q --asyncio-mode=auto` → **343 passed** — in the command's order: 12, 7, 14, 10, 20, 21, 51, 27, 31, 12, 33, 12, 23, 17, 7, 30, 8, 2, 6. Every one of these files builds an entry — a local helper around `parse_model_entry`, a direct `LlmModelEntry(` in five of them — and each helper must gain the three keys. Frontend, through the project's task: `cd frontend && pixi run test -- src/pages/models src/test/contract` → **28 passed** (10 + 6 + 10 + 2). On this machine the bare `node` on the PATH is v26 while the project pins Node 22: `npx vitest` outside the pixi task fails twelve of the twenty-eight for a reason that is not in the repository. Go through the task.

**Documents.** `docs/backend/config.md`: the module table's row for the wizard (20) and for `model_entry.py` (16); the `config.yaml — llm 段` example (128–166); the `LlmModelEntry 字段表` (168–180); the wizard section (388–412). `README.md:72` mentions `pixi run setup`. The `LLM_INTIMATE` section of the env table is generated.

### §0.3 Out of this slice

Everything the audit's S1 does with the three numbers; R4 (the injected blocks against I); the `ModelsPage.tsx` table; endpoint queries in the wizard; the three audit calibrations still open for the user.

---

## §1 Design decisions

### §1.1 The fields and the rules — `LlmModelEntry` (`model_entry.py`)

Three fields, no defaults:

```python
max_context_length: int = Field(ge=1, description="上下文总长（token——提示 + 补全的上限）")
max_input_tokens: int = Field(ge=1, description="最大输入 token 数（提示侧上限）")
max_output_tokens: int = Field(ge=0, description="最大输出 token 数（生成侧上限；只承接 embed 角色的条目可为 0）")
```

and one model validator, `_validate_capability_limits` (`@model_validator(mode="after")`, raising `ValueError` like `LlmConfig._validate_role_bindings`), in this order:

1. `max_output_tokens == 0` is allowed only when `roles` is non-empty and every role is `ModelRole.EMBED` — else 「max_output_tokens 为 0 仅限只承接 embed 角色的条目」.
2. `max_input_tokens + max_output_tokens > max_context_length` → 「max_input_tokens + max_output_tokens 不得超过 max_context_length」.
3. `default_params` set, `default_params.max_tokens` set and greater than `max_output_tokens` → 「default_params.max_tokens 不得超过 max_output_tokens」.

`parse_model_entry` passes the three raw values through (`raw.get(key)`) so that a missing key fails as a `ValidationError` whose location is the field's name, and a numeric string is coerced as `concurrency`'s is. The class docstring's `Attributes` and the parse function's key list gain the three.

**Why the field bound for O is 0 and the embed rule sits in the validator:** the bound belongs to the field, the rule depends on `roles`, which only the model sees. **Why an entry with no declared roles may not have O = 0:** it can be bound to a generating role by `role_bindings`; only an entry that declares `embed` and nothing else is certain never to generate.

### §1.2 The loader names every offending entry — `loader.py`

Two public pure functions carry what `load_config_yaml` used to do inline, so that another consumer — the wizard — can read and judge a file without touching runtime state: `load_config_structures(config_path)` reads the file and returns its top-level mapping (a YAML error or a non-mapping top level is a `CONFIG_INVALID` through the existing `_wrap_config_invalid`, which carries `source` and `reason`); `parse_llm_config_section(data, *, source)` returns the `llm` section as an `LlmConfig` (absent → the default; not a mapping → `CONFIG_INVALID`; everything else as `load_config_yaml` behaved). `load_config_yaml` keeps the missing-file branch, the unknown-top-level-keys warning and the runtime writes, and calls the two for the rest — its behaviour for a file that loads today is unchanged.

`_parse_llm_section` validates each raw model entry and collects its `ValidationError` as `{"name": <the entry's name or None>, "index": <position>, "reason": <every failing location and message, cut at 200>}` — built by the public `format_validation_reason(exc, limit)` from `exc.errors()`, no pydantic URL, a model-level rule named 「条目」. The fallback chain's `ValidationError` is collected the same way (cut at 300). When either list is non-empty, **one** `CONFIG_INVALID` is raised: `details = {"source": <file, when the caller gave one>, "entries": [...], "multimodal_fallback": {"reason": …}}` with the last two present when they failed, and a message that says what failed — 「llm.models 中 N 个条目未通过模型校验（常见原因：能力字段缺失或不一致）」, the fallback's counterpart, or both. A raw entry that is not a mapping keeps `parse_model_entry`'s immediate `CONFIG_INVALID`, with the member's `index` added to its `details`; an unknown role, a malformed `role_bindings` or `route_policies` keep their own `CONFIG_INVALID` / `ValidationError` exactly where they raise today.

**Why collect instead of failing fast:** the operator fixing a file by hand, and the wizard that back-fills it, need the whole list — models and fallback chain in one round, since every file from before this slice lacks the fields in both places. **Why pure functions and not `load_config_yaml` from the wizard:** `load_config_yaml` writes the runtime configuration, rebuilds the resolver and builds the intimate channel's settings; a CLI step must judge a file without any of that. **Why the loop lives in the loader and not in `parse_model_entry`:** only the loader knows the entry's position.

### §1.3 The intimate channel's limits — `intimate_models.py`, `intimate_router.py`

`IntimateChannelConfig` gains `max_context_length: int | None = Field(default=None, ge=1)`, `max_input_tokens` likewise and `max_output_tokens` with `ge=1` — this channel's entry declares no roles, so 0 could never pass the first rule — env `LLM_INTIMATE_MAX_CONTEXT_LENGTH`, `LLM_INTIMATE_MAX_INPUT_TOKENS`, `LLM_INTIMATE_MAX_OUTPUT_TOKENS` through the existing prefix, no default: there is no current value to keep. One `mode="before"` field validator, on these three and on `temperature`, turns a string that is blank after `strip()` into `None`, by the precedent of `_blank_logprobs_to_none` in `models.py`: the generated template ships the keys empty, `pixi run setup` writes them empty, and an empty value must mean 「未配置」, not a raw `ValidationError` on the startup path (`temperature` had the same defect against its documented 「空 = 不注入」). `missing_env_keys` appends the three, in that order, after `MODEL`. The consequence is the channel's existing one for a half-configured channel: `is_configured` is false, the channel is off, the once-per-process warning names the keys. `build_intimate_entry` passes the three values, and converts a `ValidationError` of the built entry — the three are present but break the second rule — into `BusinessException(code=CONFIG_INVALID, message=「亲密通道能力字段非法」, details={"reason": …})`. Docstrings that count the required keys say six; the section title at `generate_examples_env.py:72` says so too.

**Why new keys and not the chat entry's numbers:** the intimate endpoint is a different model on a different endpoint; its limits are its own. **Why missing keys disable the channel instead of refusing to start:** that is this channel's contract for every missing key today — it is opt-in, and a half-configured channel has always been treated as off. It is put before the user as a reading (§1.9). **Why blank means missing:** the template and the wizard both write the empty form; a key whose documented meaning is 「空=未配置」 must survive that form. **Why the conversion inside `build_intimate_entry`:** the startup path calls it from `_rebuild_runtime_resolver`, outside the `try` that wraps into `CONFIG_INVALID`.

### §1.4 The admin API — `registry_admin_dtos.py`, `registry_admin.py`

- `ModelEntryCreateDTO` gains `max_context_length: int = Field(ge=1)`, `max_input_tokens: int = Field(ge=1)`, `max_output_tokens: int = Field(ge=0)`; `ModelEntryUpdateDTO` gains the three as `int | None = Field(default=None, ge=…)` — None or absent means unchanged; `ModelEntryMaskedDTO` gains the three as `int`.
- `_mask_entry`, `_entry_to_section` and `create_entry` carry the three. `update_entry` sets `merged[key]` when the request's value is not None, then re-validates the merged entry as it does today.
- In `create_entry` and `update_entry`, a `ValidationError` of the entry becomes `BusinessException(code=VALIDATION_ERROR, message=「模型条目能力字段非法」, details={"name": …, "reason": str(exc)[:300]})` — the `look_at` precedent, 422. A request body that lacks a field or breaks a bound is the 400 of the request-validation handler, as every missing field is today. The endpoints' docstrings say both.
- `pixi run export-dto-schemas` regenerates the fixture; `dtoContract.test.ts` then holds the frontend types to the new schema.

### §1.5 The example template — `models.py`, `scripts/generate_examples_yaml.py`

`default_models()` and the fallback example carry three keys per entry. The numbers are illustrative and chosen to satisfy the rules: `main-chat`, `dream-writer` and the commented night entry 131072 / 122880 / 8192; `local-vision` 8192 / 7168 / 1024 — its context equals the `-c 8192` of the compose service (`docker/docker-compose.yml:171`), as the audit's rows ask; `local-embed` 8192 / 8192 / 0 — the embed-only entry; the fallback's local entry as `local-vision`, its remote entry 65536 / 61440 / 4096. `_model_entry_lines` renders the three after `model`; `LlmConfig`'s docstring example gains them. `pixi run gen-examples` rewrites the committed trio. A new case parses every example entry through the rules, and another loads the example through the loader, so that a template that cannot load is caught by a test and not by an operator.

### §1.6 The wizard's back-fill — a new module `backend/src/packages/harness/config/wizard_limits.py`, called from `run_wizard`

```python
LIMIT_KEYS: Final[tuple[str, ...]] = ("max_context_length", "max_input_tokens", "max_output_tokens")

class EntryLimitsGap:  # section ("models" | "multimodal_fallback.local" | "multimodal_fallback.remote"), name, missing: tuple[str, ...]

def find_entries_missing_limits(llm_section: dict[str, object]) -> list[EntryLimitsGap]: …

class BackFillReport:  # ok: bool; gaps: tuple[EntryLimitsGap, ...]; written: bool; message: str

def back_fill_model_limits(
    config_path: Path, *, non_interactive: bool, dry_run: bool,
    input_fn: Callable[[str], str] | None = None, answers: dict[str, str] | None = None,
) -> BackFillReport: …
```

- `find_entries_missing_limits` walks `llm.models` (a list of mappings) and `multimodal_fallback.local` / `.remote` (mappings) of a raw section and returns every entry that lacks one of the three keys or holds `None`; a member that is not a mapping is left to the loader.
- `back_fill_model_limits` — the flow after the first review round; the invariant it keeps is that the wizard must not end with 「配置已保存」 while the on-disk `config.yaml` is a file the loader rejects:
  1. a missing file → `ok=True, written=False`;
  2. the file is read through `load_config_structures` — malformed YAML or a non-mapping top level → `ok=False` with the loader's reason; no exception escapes this function for any content of the file;
  3. an `llm` section that is not a mapping → `ok=False`;
  4. the gaps are found (`find_entries_missing_limits`);
  5. `dry_run` → with gaps `ok=True` and the gaps listed, with none the whole section is judged through `parse_llm_config_section` and a rejection is `ok=False`; dry-run asks nothing and writes nothing;
  6. `non_interactive` with gaps → `ok=False, written=False` and the list;
  7. before the first question — and before the lookup hint is printed — every gap entry is pre-checked in one pass; the pre-check is the single place that decides no number can fix an entry, for both sections: a copy of the entry with the placeholder triple (C = 2 / I = 1 / O = 1) in its missing keys is judged by the entry's own validator; no non-blank string `name`, a `BusinessException` (roles), a `ValidationError` whose failing locations reach outside the three limit keys — or an empty location that is not a model rule, a `default_params` of the wrong shape — or any other exception (a `concurrency` that is not an integer) aborts at once with the reason and nothing asked;
  8. per gap entry, key by key: one missing key is prompted 「{section} · {name} · {key}」 (the audit's hints are printed once before the first prompt: 「查证方法：vLLM 的 --max-model-len；模型卡的 context length；GET /v1/models 的 max_model_len」) and re-asked, that key only, while the answer is not an integer, up to three times, then the run aborts naming the key;
  9. the completed entry is validated — `parse_model_entry` for a model entry, `LlmModelEntry.model_validate` for a fallback entry; the pre-check has already removed every fault a number cannot reach, so a `ValidationError` here is about the limit keys and the rules, and asks the entry again as a whole, up to three rounds, then aborts;
  10. after every gap is filled — and, through step 5, when there were none — the whole section is judged through `parse_llm_config_section`, after the fill on the text that will be written; a rejection is `ok=False, written=False`;
  11. on success the content is rendered (`yaml.safe_dump(data, allow_unicode=True, sort_keys=False)` — comments in the file are lost; the backup keeps them), written to a temp file beside the target with `fsync`, the original copied to `config.yaml.bak` through a temp file and `os.replace` of its own (a failed temp write leaves an older backup intact, and a failed backup copy never truncates it), and the temp file replaces the target with `os.replace`; an `OSError` at any of these steps is `ok=False, written=False` with the original untouched, and no temp file remains either way.
- Every rejection the back-fill reports carries the loader's `details` — the offending entries with index and reason, the fallback chain's reason, the structural keys, a non-mapping member's position — through one private rendering helper; a bare error code is never the whole message, and a reason the message already contains is not repeated.
- `answers`, when given, is the injected mode the rest of the wizard uses: the value for a prompt is `answers["{name}.{key}"]`; an absent key makes that entry unfilled and the run aborts with the list.
- `run_wizard` calls it twice. In `--dry-run`, before the preview: `dry_run=True`; a report that is not ok is printed with `_print_error` and exits with status 1, gaps are printed as information. In a real run, after `write_config_files` and before the success line: a report that is not ok is printed and exits with status 1. The module docstring's list of steps and `run_wizard`'s docstring say so.
- An abort never writes `config.yaml` and never makes a backup. `.env` and `extensions_config.json` have already been rewritten by the preceding step when the back-fill runs in a real run — the documents say so.
- No endpoint is queried in this slice: the hints are printed, the numbers are typed. The audit listed a pre-fill from the endpoint as optional (「可预填」).

**Why a new module:** `wizard.py` is the interactive facade over env fields; reading and rewriting YAML entries is a different job and gets its own file — and a new source file needs its red probe. **Why `config.yaml.bak` and not a timestamped name:** one backup, always the state just before the last back-fill, is easy to find and easy to reason about; it is put before the user as a reading. **Why the loader's own parse and not a copy of its rules:** the completed entry and the whole section are judged by the loader's functions, so the wizard cannot end with success on a file the loader refuses. **Why judge the whole section and not only the entries it filled:** a hand-edited entry the back-fill never touched can be the reason the loader refuses. **Why the pre-check:** a number cannot fix a missing name or an unknown role, and an operator should not be asked for three numbers only to be told so.

### §1.7 The admin console form — `frontend/src/pages/models/`

- `types/model-registry.ts`: the three numbers on `ModelEntryMasked` and `ModelEntryCreateRequest`; `max_context_length?: number` and the two others on `ModelEntryUpdateRequest` (absent = unchanged).
- `modelsFormModel.ts`: `ModelEntryFormState` gains `max_context_length`, `max_input_tokens`, `max_output_tokens` as strings; empty on creation, `String(entry.…)` on edit. `validateEntryForm`: in create mode the three are required integers with the bounds of R1 and the embed rule for 0, and I + O ≤ C is checked; in edit mode a filled field is an integer with the same bounds, an empty one is unchanged, and the sum is checked only when all three are filled. `formToCreateRequest` sends the three numbers; `formToUpdateRequest` sends those that are filled.
- `ModelEntryDialog.tsx`: three number inputs after `model` — 上下文总长（token） / 最大输入（token） / 最大输出（token） — each with its error line, in the shape of the `concurrency` input.
- The frontend mirrors the backend's rules for the operator's convenience; the server decides.

### §1.8 Documents

1. `docs/backend/config.md`: the `LlmModelEntry 字段表` gains three rows; the `llm` example block carries the three keys for every entry including the fallback; the wizard section gains the back-fill — when it runs, what it asks, the `.bak`, that comments are lost, that non-interactive mode fails with the list; the module table's wizard row names `wizard_limits.py`; a sentence says where the intimate channel's limits come from.
2. `README.md:72`: one sentence — after an upgrade, the first `pixi run setup` back-fills the entries of an existing `config.yaml` that lack the fields.
3. The env table and `.env.example` follow the registry; the section title at `generate_examples_env.py:72` names six keys.

### §1.9 Readings put before the user

1. **O may be 0 for an embed-only entry** — the audit's recommendation, adopted because the user did not answer; the other reading is one bound away.
2. **Existing files are migrated by 甲** — the audit's recommendation; the audit judged 乙 and 丙 against the user's 「如果没有是违规」. It follows from the user's words; the wizard step is new work it implies.
3. **The intimate channel's limits are three new env keys**, missing ones disabling the channel with its existing warning — the audit's list of surfaces had no entry for this code-built one.
4. **The back-fill rewrites `config.yaml` with `yaml.safe_dump`: comments in the file are lost**, the backup `config.yaml.bak` keeps them.
5. **The wizard queries no endpoint** — the audit's optional pre-fill is not built; the hints are printed instead.
6. **The admin API's create is a breaking change for any script that posts entries**: the three fields are required; the console is the only client in the repository.

### §1.10 The container closes the first rule's one bypass — `LlmConfig._validate_role_bindings` (`models.py`)

The first rule lets an entry have O = 0 only when it declares `embed` and nothing else, on the ground that such an entry can never generate. An explicit `role_bindings` entry broke that ground: `{chat: emb}` bound an embed-only, O = 0 entry to a generating role and loaded. `LlmConfig._validate_role_bindings` now rejects any binding of a role other than `embed` to an entry that exists with `max_output_tokens == 0` — 「输出为 0 的条目不能绑定生成角色」. A binding of `embed` to such an entry stays legal, and a binding to a name that is not an entry stays ignored as before. The zero-output set is keyed by name with the last of duplicate names winning, as the resolver resolves them.

Two neighbours of that rule. The fallback chain's entries exist to generate a description, so `MultimodalFallbackConfig` rejects a present `local` or `remote` entry with `max_output_tokens == 0` — 「回退链条目必须能够生成（<name>）：max_output_tokens 不得为 0」, for either level. And the admin API rebuilds the container on every create and update: there the binding rule is a 422 `VALIDATION_ERROR` — 「角色绑定与条目能力字段冲突」, with the entry's name and the reason — raised before anything is persisted, when a stored binding names the updated entry or a dangling binding names the created one. One consequence for the operator: the delete guard's two-step release (「PUT … 置 roles: []」, then delete) cannot start on an entry with O = 0 — the first rule answers 422 — so the guard's text and `docs/backend/llm.md` say that such an entry must raise `max_output_tokens` above 0 in the same request.

**Why here and not in the resolver:** the container is where a binding is declared; the resolver only follows it. Nothing reads O in this slice, so the hole was latent — it is closed before the derived-limits slice gives it a reader. **Why the admin API maps it:** a rule added to a model is added to every surface that constructs the model; an unmapped `ValidationError` there is an unhandled 500.

---

## §2 Implementation checklist

### §2.1 `backend/src/packages/harness/config/model_entry.py`

- §1.1: the three fields, `_validate_capability_limits`, the docstrings, `parse_model_entry`'s three keys.

### §2.2 `backend/src/packages/harness/config/loader.py`

- §1.2: the loop with the per-entry list; the fallback's `CONFIG_INVALID`.

### §2.3 `backend/src/packages/harness/llm/intimate_models.py`, `backend/src/packages/harness/llm/intimate_router.py`

- §1.3: three fields, `missing_env_keys`, the docstrings, the limits on the built entry and its `CONFIG_INVALID`.

### §2.4 `backend/src/packages/harness/config/registry_admin_dtos.py`, `backend/src/packages/harness/config/registry_admin.py`

- §1.4. `backend/src/app/api/models.py`: the endpoints' docstrings.

### §2.5 `backend/src/packages/harness/config/models.py`, `scripts/generate_examples_yaml.py`, `scripts/generate_examples_env.py`

- §1.5 and the section title of §1.3. The main agent runs `pixi run gen-examples` and `pixi run export-dto-schemas` after the delivery; the implementer may run them to keep the two guard files green.

### §2.6 `backend/src/packages/harness/config/wizard_limits.py` (new), `backend/src/packages/harness/config/wizard.py`

- §1.6. One `[[probes]]` entry in `backend/red_manifest.toml` for `packages.harness.config.wizard_limits:back_fill_model_limits`, naming the cases that call it, each id carrying its class.

### §2.7 `backend/src/conftest.py`

- Three hard overrides for the new `LLM_INTIMATE_*` keys, beside the seven that exist.

### §2.8 Frontend — §1.7. Documents — §1.8.

### §2.9 Tests — §3. Every existing test helper that builds an entry gains the three keys.

---

## §3 Tests

### §3.1 Targeted commands (the implementer runs these, `cd backend && pixi run lint`, `pixi run typecheck`, `pixi run gen-examples`, `pixi run export-dto-schemas`, `cd frontend && pixi run lint` — nothing else)

```bash
cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest \
  src/tests/unit/test_config_model_entry.py src/tests/unit/test_config_llm_wire.py \
  src/tests/unit/test_config_model_resolver.py src/tests/unit/test_config_multimodal_fallback.py \
  src/tests/unit/test_models_api.py src/tests/unit/test_config_loader.py \
  src/tests/unit/test_config_wizard.py src/tests/unit/test_llm_intimate_channel.py \
  src/tests/unit/test_llm_gateway.py src/tests/unit/test_llm_embeddings.py \
  src/tests/unit/test_llm_route_policy.py src/tests/unit/test_llm_tool_calling.py \
  src/tests/unit/test_pools_llm_pool.py src/tests/unit/test_look_at_service.py \
  src/tests/unit/test_sticker_api.py src/tests/unit/test_sticker_service.py \
  src/tests/unit/test_wechat_gui_reader.py src/tests/unit/test_dto_schema_fixture.py \
  src/tests/unit/test_config_examples_generation.py -q --asyncio-mode=auto
cd frontend && pixi run test -- src/pages/models src/test/contract
```

Expected: `426 passed` — the 343 that exist today and the eighty-three added (thirty-nine with the first delivery, twenty-one with the first review round, eleven with the second, ten with the third, two pinned after the fourth); and `36 passed` in the frontend — the 28 that exist today and the eight added.

### §3.2 Cases

Every case is `async def` (the backend ones), asserts machine values — never log text — and waits through `wait_until` and bounded `wait_for`. Log records are observed through `capture_log_records()` and filtered by `record["level"].name` and `record["function"]`.

**`backend/src/tests/unit/test_config_model_entry.py`** (the file has `_entry`-style helpers that call `parse_model_entry`; they gain the three keys):

| Case | Arrangement and action | Expected |
|---|---|---|
| E1 `test_parse_model_entry_carries_capability_limits` | a full entry with the three keys as numeric strings | the three fields on the result, as `int` |
| E2 `test_capability_limits_are_required` (parametrized over the three keys) | a full entry minus one key | `ValidationError` whose error locations name that key |
| E3 `test_capability_bounds_are_enforced` (parametrized: C = 0, I = 0, O = −1) | a full entry with one value out of bounds | `ValidationError` naming that key |
| E4 `test_input_plus_output_must_not_exceed_context` | I = 5, O = 5, C = 9 raises; I = 5, O = 5, C = 10 parses | the first raises `ValidationError` with R2's message in `str(exc)`; the second parses |
| E5 `test_default_max_tokens_must_not_exceed_output` | O = 10 with `default_params.max_tokens` 11, 10 and absent | 11 raises; 10 and absent parse |
| E6 `test_zero_output_is_for_embed_only_entries` (parametrized: roles `[embed]` ok; `[]`, `[embed, chat]`, `[chat]` raise) | O = 0 with each role list | as stated per instance |
| E7 `test_fallback_chain_entries_validate_their_limits` (parametrized over the three keys) | `MultimodalFallbackConfig.model_validate` with a `local` entry lacking that one key, then with all three | raises with the location `local.<key>`, then passes |
| E8 `test_role_binding_rejects_a_zero_output_entry_for_a_generating_role` | an embed-only entry with O = 0; `role_bindings` `{"chat": …}`, then `{"embed": …}` | the first raises `ValidationError`; the second parses |
| E9 `test_fallback_chain_entries_must_be_able_to_generate` (parametrized: `local` / `remote`) | a fallback entry with `roles: ["embed"]` and O = 0 at that level, then with O = 1024 | the first raises one container-level `ValidationError` (location `()`) whose message names the entry; the second parses |
| E10 `test_binding_check_follows_the_last_of_duplicate_names` | two entries named `dup` — the first embed-only with O = 0, the second with O = 1024 — and the reverse order; `role_bindings: {"chat": "dup"}` | the first order parses; the reverse raises `ValidationError` |

**`backend/src/tests/unit/test_config_loader.py`** (the file builds `config.yaml` files under `tmp_path` and loads them with `load_config_yaml`):

| Case | Arrangement and action | Expected |
|---|---|---|
| L1 `test_loader_names_every_entry_missing_limits` | a file with two entries lacking different keys and a third complete | `BusinessException` with `CONFIG_INVALID`; `details["entries"]` has two members, whose `name` values are the two bad entries and not the third |
| L2 `test_loader_names_an_inconsistent_entry` | one entry with I + O > C | `CONFIG_INVALID`; one member at index 0 naming the entry; its `reason` a non-empty string of at most 200 characters — the other two rules hold by construction |
| L3 `test_loader_round_trips_limits_into_the_runtime_config` | a valid file | the loaded entries carry the three fields |
| L4 `test_loader_reports_a_bad_fallback_entry_by_section` | `multimodal_fallback.local` lacking the fields | `CONFIG_INVALID`; `details["multimodal_fallback"]["reason"]` contains `local` and `max_context_length`; `details["source"]` is the config path |
| L5 `test_loader_loads_when_limit_env_values_are_blank` | a valid file; the three `LLM_INTIMATE_MAX_*` keys set to the empty string | `load_config_yaml` returns the entry — no raw `ValidationError` |
| L6 `test_loader_reports_models_and_fallback_together` | the example file with one model entry's `max_output_tokens` deleted and a fallback `remote` lacking the fields | one `CONFIG_INVALID`; `details["entries"]` names that one model; `details["multimodal_fallback"]` is present; `details["source"]` is the path |
| L7 `test_loader_reason_names_every_failing_location` | an entry lacking two fields | its `reason` contains both field names and no `http` |
| L8 `test_loader_reason_covers_a_non_limit_failure` | an entry with a valid triple and an empty `name` | `CONFIG_INVALID`; the entry listed; its `reason` contains `name` |
| L9 `test_loader_reports_the_index_of_a_non_mapping_member` | `llm.models` holding a string at index 1 | `CONFIG_INVALID`; `details["index"] == 1`; `details["reason"]` a non-empty string |

**`backend/src/tests/unit/test_models_api.py`** (the file drives the endpoints through `RegistryAdminService` or the app client as its existing cases do):

| Case | Arrangement and action | Expected |
|---|---|---|
| A1 `test_create_entry_without_limits_is_rejected` | a create request missing the three | rejected by the request validation with `VALIDATION_ERROR`; the registry unchanged |
| A2 `test_create_entry_with_inconsistent_limits_is_rejected` | I + O > C | `VALIDATION_ERROR` (422) with the entry's name in `details`; nothing persisted |
| A3 `test_created_entry_persists_its_limits` | create with the three; read the state; re-read the section from disk | the three in the state and on disk |
| A4 `test_update_entry_changes_one_limit_and_keeps_the_others` | update only `max_output_tokens` | the other two unchanged in the state and on disk |
| A5 `test_update_entry_rejects_a_sum_over_the_context` | stored I = 5, O = 5, C = 10; update I to 7 | `VALIDATION_ERROR`; the file unchanged |
| A6 `test_update_entry_to_zero_output_while_bound_to_a_generating_role_is_rejected` | a stored entry bound to `chat` through `role_bindings`; update its `max_output_tokens` to 0 | 422 `VALIDATION_ERROR` with the name in `details`; the file byte-identical — red on the tree before the second review round's fix |
| A7 `test_create_entry_named_by_a_dangling_binding_is_rejected` | a config whose `role_bindings` names an entry that does not exist; create it embed-only with O = 0 | 422 `VALIDATION_ERROR`; the file byte-identical |

**`backend/src/tests/unit/test_llm_intimate_channel.py`**:

| Case | Arrangement and action | Expected |
|---|---|---|
| I1 `test_missing_limits_are_missing_env_keys` | the six existing keys set, the three new ones not | `missing_env_keys == ("LLM_INTIMATE_MAX_CONTEXT_LENGTH", "LLM_INTIMATE_MAX_INPUT_TOKENS", "LLM_INTIMATE_MAX_OUTPUT_TOKENS")` |
| I2 `test_configured_limits_reach_the_built_entry` | all nine set | `build_intimate_entry(config)` carries the three values |
| I3 `test_inconsistent_intimate_limits_are_config_invalid` | the three set with I + O > C | `BusinessException` with `CONFIG_INVALID`; a `reason` in `details` |
| I4 `test_blank_limit_env_values_are_unconfigured` | the three keys set to `""` through `monkeypatch.setenv` — the test root overrides them with numbers | the three fields are `None`; the three names are in `missing_env_keys` |
| I5 `test_blank_temperature_env_value_is_not_injected` | `LLM_INTIMATE_TEMPERATURE=""` | `temperature is None` |
| I6 `test_blank_limit_values_in_the_env_file_are_unconfigured` | a temporary env file with the three keys and the temperature blank, read through `IntimateChannelConfig(_env_file=…)` with the four keys removed from the process env | the four fields `None`; the three names in `missing_env_keys` |

The existing cases at 297–343 that assert an exact `missing_env_keys` tuple set the three new keys so that only the key under test is missing; the six-key mapping case becomes nine.

**`backend/src/tests/unit/test_config_wizard.py`** (the file drives `run_wizard` with injected answers and `wizard_paths` under `tmp_path`; a local helper writes a `config.yaml` whose `llm.models` entries lack the fields):

| Case | Arrangement and action | Expected |
|---|---|---|
| W1 `test_find_entries_missing_limits_lists_models_and_fallback` | a raw section with one complete model entry, one lacking two keys, and a fallback `remote` lacking one | two gaps, with the right names and `missing` tuples |
| W2 `test_back_fill_writes_the_limits_and_keeps_a_backup` | a file with two entries lacking fields; injected answers; `back_fill_model_limits` | `ok` and `written`; both entries carry the three keys; every other key and value of the file unchanged; `config.yaml.bak` byte-identical to the file before |
| W3 `test_back_fill_without_gaps_leaves_the_file_untouched` | a complete file | `ok`, `written` False; the file's bytes unchanged; no `.bak` |
| W4 `test_back_fill_non_interactive_with_gaps_fails_loud` | gaps; `non_interactive=True` | `ok` False, `written` False; the message names the entries; the file unchanged |
| W5 `test_back_fill_dry_run_reports_and_writes_nothing` | gaps; `dry_run=True` | `ok` True with the gaps in `gaps`; `written` False; the file unchanged; no `.bak` |
| W6 `test_back_fill_reasks_a_non_integer_then_aborts` | injected answers give `"abc"` three times for one key | `ok` False, `written` False; the input function called three times for that key; the file unchanged |
| W7 `test_back_fill_reasks_an_inconsistent_entry_then_aborts` | answers with I + O > C three rounds | `ok` False; the entry asked three times; the file unchanged |
| W8 `test_run_wizard_back_fills_the_preserved_config` | an existing `config.yaml` lacking limits, `run_wizard(answers=…)` with `confirm="y"` and no injected overwrite consent — the existing file is kept — and the limit answers injected | the file on disk carries the limits afterwards; the `.bak` exists |
| W9 `test_run_wizard_exits_when_the_back_fill_fails` | the same with `non_interactive=True` | `SystemExit` with code 1; the file unchanged; the `.env` already written — the only exit after the write is the back-fill's |
| W10 `test_back_fill_rejects_a_file_the_loader_rejects` (parametrized: top-level list / `llm` not a mapping / a complete entry with I + O > C / a complete entry with an unknown role) | the file as given | `ok` False, `written` False; the bytes unchanged; no `.bak` |
| W11 `test_back_fill_reports_malformed_yaml_cleanly` | `llm: [unclosed` | `ok` False; no exception; the bytes unchanged |
| W12 `test_back_fill_aborts_at_once_on_an_unfixable_entry` (parametrized: nameless / unknown role) | a gap entry that no number can fix | `ok` False; the input function called zero times; the bytes unchanged |
| W13 `test_back_fill_reasks_only_the_bad_key` | injected answers `"abc"` then `"8192"` for one key, integers for the rest | that key asked exactly twice, each other key once; `ok` True; the values written; the lookup hint printed exactly once |
| W14 `test_back_fill_still_reasks_a_fixable_inconsistent_entry` | three inconsistent rounds | abort; the entry asked three times |
| W15 `test_back_fill_leaves_no_temporary_file` | a successful back-fill | the directory holds exactly `config.yaml` and `config.yaml.bak` |
| W16 `test_run_wizard_dry_run_lists_gaps_and_writes_nothing` | `run_wizard(dry_run=True, non_interactive=True)` on a file with gaps, self-contained through `_redirect_wizard_files` | returns normally; the missing field is named in the output; no `.env`; the bytes unchanged; no `.bak` |
| W17 `test_run_wizard_dry_run_exits_on_a_file_the_loader_rejects` | the same on malformed YAML | `SystemExit` with code 1; nothing written |
| W18 `test_back_fill_rejects_a_file_still_invalid_after_the_fill` (added by the main agent at review) | one gap entry and one complete entry with I + O > C; injected answers | `ok` False, `written` False; the bytes unchanged; no `.bak` |
| W19 `test_back_fill_refuses_a_fallback_entry_with_an_unknown_role` (added by the main agent at the first review; renamed at the third to say what it now checks) | a fallback entry with an unknown role and no limits; injected answers | `ok` False; zero prompts — the pre-check refuses it before the first question; the bytes unchanged |
| W20 `test_back_fill_message_names_the_offending_entry_and_role` (parametrized over seven files — `no-gaps-unknown-role`, `after-fill-index`, `pre-check-unknown-role`, `fallback-rendering`, `read-site-source-path`, `non-mapping-member`, `structural-reason`) | a rejected file for each site that reports and each thing worth naming: no gaps, after the fill, at the pre-check, the fallback chain only, a top-level list, a member that is not a mapping, `roles` that is not a list | `report.message` contains the fixture's entry names, the role name, the index marker, the level and field, the file's path, the member's position with the `reason` key — never an implementation message |
| W21 `test_back_fill_aborts_at_once_on_a_gap_entry_that_cannot_be_parsed` (parametrized: `concurrency-string` / `concurrency-list`) | a gap entry whose `concurrency` is `four` / `[4]` | `ok` False; zero prompts; the bytes unchanged; no `.bak` |
| W22 `test_back_fill_aborts_at_once_on_a_gap_entry_with_a_non_limit_fault` (parametrized: `models-blank-base-url` / `fallback-blank-base-url` / `models-bad-default-params`) | a gap entry with a blank `base_url`, in each section, and one whose `default_params` is `5` | `ok` False; zero prompts; the bytes unchanged; no documentation URL in the message |
| W23 `test_back_fill_reports_a_write_failure_and_leaves_no_temp_file` | `os.replace` as seen by the module raises `OSError`; a sentinel `config.yaml.bak` exists | `ok` False, `written` False; the stub called exactly once; the original and the sentinel intact; no `config.yaml.tmp-*`, no `config.yaml.bak.tmp-*` |
| W24 `test_back_fill_keeps_an_older_backup_when_the_temp_write_fails` | `os.fsync` raises; a sentinel `config.yaml.bak` exists | `ok` False, `written` False; the stub called exactly once; the original intact; the sentinel intact; no temp file |
| W25 `test_back_fill_refuses_the_whole_file_before_any_question` (added by the main agent at the third review) | two gap entries, the second with an unknown role | `ok` False; zero prompts; nothing on standard output; the bytes unchanged |
| W26 `test_back_fill_cleans_its_temp_file_when_the_final_replace_fails` (added by the main agent at the third review) | the `os.replace` stub lets the backup's replace through and raises on the final one | `ok` False, `written` False; the stub called exactly twice; the original intact; no temp file of either pattern |

**`backend/src/tests/unit/test_config_examples_generation.py`**:

| Case | Arrangement and action | Expected |
|---|---|---|
| X1 `test_default_model_entries_carry_valid_limits` | every `LlmConfig.default_models()` entry through `parse_model_entry` | parses; the three fields present; `local-embed` has O = 0 and `roles == [embed]`; `local-vision` has C = 8192 |
| X2 `test_example_template_loads_through_the_loader` | `backend/config.example.yaml` copied to `tmp_path` and loaded with `load_config_yaml` | every entry and both fallback entries carry the three fields |

**Frontend** — `frontend/src/pages/models/modelsFormModel.test.ts` gains six cases and `ModelEntryDialog.test.tsx` two:

| Case | Expected |
|---|---|
| `validateEntryForm` — create mode with one of the three empty | an error for that field |
| `validateEntryForm` — create mode with C = 0 or I = 0 | an error for that field |
| `validateEntryForm` — O = 0 with roles `['embed']`, then with `[]` | no error, then an error for `max_output_tokens` |
| `validateEntryForm` — I + O > C in create mode | an error naming the sum |
| `validateEntryForm` — edit mode with the three empty | no error for the three |
| `formToCreateRequest` — the three filled | the three as numbers in the request |
| `ModelEntryDialog` — create mode renders three number inputs | three inputs with the labels |
| `ModelEntryDialog` — a valid create submits the three numbers | the create request carries them |

### §3.3 Mutation matrix (rows 1–37 written before the implementation, rows 38–46 added after the first review round, rows 47–52 after the second, rows 53–56 after the third, rows 57–61 after the fourth; observed by the main agent with a local executor, then reverted — fifty-six rows on the backend, five on the frontend). The must-fail sets below are as first written; where a later round's cases pin the same clause the observed set is larger — §3.4.5 lists it for every row, setup errors included.

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | C is required | `model_entry`: `max_context_length` given a default, and `parse_model_entry` falling back to it — an explicit `None` defeats a field default, so the default alone changes nothing on the parse road | E2 (C), E7 (local / C), L4 (the report no longer names C), L1 (the first entry's reason no longer names C), L7 |
| 2 | I is required | the same for `max_input_tokens` | E2 (I), E7 (local / I), L1 (the second entry's reason no longer names I), L7 |
| 3 | O is required | the same for `max_output_tokens` | E2 (O), E7 (local / O), L6 (the model entry no longer offends), L7 |
| 4 | C ≥ 1 | `ge=1` dropped from `max_context_length` | E3 (C = 0) |
| 5 | I ≥ 1 | `ge=1` dropped from `max_input_tokens` | E3 (I = 0) |
| 6 | O ≥ 0 | `ge=0` dropped from `max_output_tokens` | E3 (O = −1) |
| 7 | O = 0 only for embed-only entries | rule 1 of the validator removed | E6 (`[]`, `[embed, chat]`, `[chat]`) |
| 8 | and allowed for them | rule 1 inverted — O = 0 never allowed | E6 (`[embed]`), X1; and every fixture of an embed-only entry with O = 0 — X2, W2, W8, E8, W13, W15 and seventeen existing cases (two of the example file, seven of the embeddings client, two of the gateway, six wizard runs that since the first review round judge the example file through the loader), each rejected by the same message |
| 9 | I + O ≤ C | rule 2 removed | E4, L2, A2, A5, W7, I3 (the intimate channel's `CONFIG_INVALID` depends on the rule), W10 (sum-over), W14, W18 — a file whose only fault was the sum is no longer rejected |
| 10 | inclusive | rule 2's `>` replaced by `>=` | E4; and 206 more as collateral of the same clause — every fixture whose triple sits on the boundary (the shared 131072 / 122880 / 8192, the conftest intimate triple, the example file, the wechat reader's module-level entry), each failure section checked for the rule's message or the loader's, the few assertion-only sections listed by name |
| 11 | `default_params.max_tokens` ≤ O | rule 3 removed | E5 |
| 12 | against O | rule 3 compares with C | E5 |
| 13 | every offending entry is named | the loader back to a comprehension | L1, L2, L6, L7, L8 |
| 14 | every one, not the first | the loop breaks at the first failure | L1 (one member instead of two) |
| 15 | the fallback chain is reported in the same exception | its `ValidationError` no longer collected | L4, L6 |
| 16 | limits persist | `_entry_to_section` without the three keys | A3, A4; and A5 with six existing cases of the API file whose create-then-reload flows break when the persisted section lacks the fields |
| 17 | create passes them | `create_entry` without the three arguments | A3; and every existing case that creates an entry — A4, A5 and nine others |
| 18 | a violation is a 422 | `create_entry` without the `ValidationError` mapping | A2 |
| 19 | update passes them | `update_entry` ignoring the three request fields | A4, A5 |
| 20 | the merged entry is re-validated | `update_entry` building it with `model_construct` (no validation) | A5; and A4 with three existing update cases — the unvalidated entry keeps uncoerced field types |
| 21 | the intimate channel reports missing limits | `missing_env_keys` without the three | I1, I4 |
| 22 | and passes them | `build_intimate_entry` with fixed, self-consistent numbers (4096 / 3072 / 1024) | I2, I3 — with the configuration's values no longer flowing in, an inconsistent triple no longer raises |
| 23 | an inconsistent triple is `CONFIG_INVALID` | the conversion removed | I3 |
| 24 | the back-fill sees the fallback chain | `find_entries_missing_limits` skipping `multimodal_fallback` | W1; W19 as collateral — its entry is no longer a gap |
| 25 | a backup is kept | the copy to `.bak` removed | W2; W8 and W15 as collateral — both assert the backup exists |
| 26 | non-interactive fails loud | the `non_interactive` branch returning `ok=True` | W4, W9 |
| 27 | dry-run asks nothing and writes nothing | `dry_run` ignored — the flow falls through to the prompts | W5, W16 |
| 28 | a non-integer is re-asked | the attempt limit 3 → 1 (no re-ask) | W6, W7 — both count the prompts; W13 and W14 as collateral |
| 29 | the completed entry is validated | the validation of the completed entry removed | W7; W14 as collateral |
| 30 | the wizard runs the back-fill | the real-run call removed from `run_wizard` | W8, W9 |
| 31 | the example carries limits | `default_models()` without the three keys | X1; the two regeneration comparisons (`test_generated_trio_matches_committed_files`, `test_generated_trio_idempotent`) as collateral — X2 reads the committed file and does not see the function |
| 32 | the renderer writes them | `_model_entry_lines` without the three lines | the trio case of `test_config_examples_generation.py` |
| 33 | the form requires the three | the required rule removed | the first frontend case |
| 34 | the embed rule | the O = 0 rule removed | the third frontend case |
| 35 | the sum | the I + O ≤ C rule removed | the fourth frontend case |
| 36 | the inputs exist | the three inputs removed from the dialog | the seventh frontend case |
| 37 | the request carries them | `formToCreateRequest` without the three | the sixth and the eighth frontend cases |
| 38 | a blank value is 「未配置」 | the blank-to-`None` validator returning the value unchanged | I4, I5, L5 |
| 39 | the section is judged after the fill | that call removed | W18 |
| 40 | and when there were no gaps | that call replaced by `pass` | W10 (sum-over, unknown-role) |
| 41 | the file is read through the loader | `load_config_structures` replaced by a bare `yaml.safe_load` | W10 (top-list), W11, W17 |
| 42 | `--dry-run` reaches the back-fill | the dry-run call removed from `run_wizard` | W16, W17 |
| 43 | an O = 0 entry cannot serve a generating role | the binding check removed | E8 |
| 44 | a non-integer re-asks that key only | the per-key attempt loop cut to one attempt | W13, W6 |
| 45 | an unfixable entry is never asked | the pre-check neutralised | W12 (nameless, unknown-role) |
| 46 | a failure outside the limits aborts at once | the classification always answering "fixable" | W19 |
| 47 | a rejection names the entry and the rule | the rendering helper returning the bare message | W20 |
| 48 | the binding rule is a 422 on the admin API | the container construction's `ValidationError` no longer mapped | A6, A7 |
| 49 | a fallback entry must be able to generate | the fallback validator's raise removed | E9 |
| 50 | the last of duplicate names wins | the zero-output set built from the reversed list | E10 |
| 51 | a write failure is a report | the `OSError` branch no longer taken | W23, W24, W26 |
| 52 | no temp file remains when the final replace fails | that `os.replace` moved out of the `try` | W26 |
| 53 | an empty location is fixable only for a model rule | that half of the classification removed | W22 (`models-bad-default-params`) |
| 54 | a non-mapping member has a position | the `index` no longer added | L9 |
| 55 | the backup is atomic too | the backup written directly, without its temp file | W23, W26 |
| 56 | every gap entry is pre-checked before the first question | the pre-check pass removed | W12, W19, W21, W22, W25, W20 (`pre-check-unknown-role`) |
| 57 | a non-mapping member's position reaches the operator | `index` dropped from the rendering keys | W20 (`non-mapping-member`) |
| 58 | the structural `reason` key is rendered | `reason` dropped from the rendering keys | W20 (`non-mapping-member`, `structural-reason`) |
| 59 | the lookup hint is printed once | its call removed | W13 |
| 60 | a reason is printed in the loader's form, without pydantic's URL | `str(exc)` at the pre-check site | W22 ×3 |
| 61 | the fallback rule names the entry | the entry's name removed from its message | E9 (both levels) |

### §3.4 Observed (main agent; local executors, every row restored byte-identical)

#### §3.4.1 First delivery (382 cases on the unmutated tree, before the first review round)

Backend — nineteen files; "red" is the set that failed, which must equal the row's must-fail set plus its explained collateral.

| Row | Failed / passed | Red, as specified |
|---|---|---|
| 1 | 4 / 378 | E2 (C), E7 (local / C), L4, L1 |
| 2 | 3 / 379 | E2 (I), E7 (local / I), L1 |
| 3 | 2 / 380 | E2 (O), E7 (local / O) |
| 4 | 1 / 381 | E3 `[max_context_length-0]` |
| 5 | 1 / 381 | E3 `[max_input_tokens-0]` |
| 6 | 1 / 381 | E3 `[max_output_tokens--1]` |
| 7 | 3 / 379 | E6 `[roles1-False]`, `[roles2-False]`, `[roles3-False]` |
| 8 | 16 / 342 | E6 `[roles0-True]`, X1, and the fourteen explained |
| 9 | 6 / 376 | E4, L2, A2, A5, W7, I3 |
| 10 | 193 / 143, two setup errors | E4 and the 195 explained, every section carrying the rule's message |
| 11 | 1 / 381 | E5 |
| 12 | 1 / 381 | E5 |
| 13 | 2 / 380 | L1, L2 |
| 14 | 1 / 381 | L1 |
| 15 | 1 / 381 | L4 |
| 16 | 10 / 372 | A3, A4, and A5 with six explained |
| 17 | 12 / 370 | A3, and A4, A5 with nine explained |
| 18 | 1 / 381 | A2 |
| 19 | 2 / 380 | A4, A5 |
| 20 | 5 / 377 | A5, and A4 with three explained |
| 21 | 1 / 381 | I1 |
| 22 | 2 / 380 | I2, I3 |
| 23 | 1 / 381 | I3 |
| 24 | 1 / 381 | W1 |
| 25 | 2 / 380 | W2, W8 |
| 26 | 2 / 380 | W4, W9 |
| 27 | 1 / 381 | W5 |
| 28 | 2 / 380 | W6, W7 |
| 29 | 1 / 381 | W7 |
| 30 | 2 / 380 | W8, W9 |
| 31 | 3 / 379 | X1, T1, `test_generated_trio_idempotent` |
| 32 | 1 / 381 | T1 |

Frontend — `pixi run test -- src/pages/models src/test/contract`, 36 cases on the unmutated tree.

| Row | Failed / passed | Red, as specified |
|---|---|---|
| 33 | 1 / 35 | the first frontend case |
| 34 | 1 / 35 | the third frontend case |
| 35 | 1 / 35 | the fourth frontend case |
| 36 | 4 / 32 | the seventh, the eighth, and the two existing create cases of the dialog |
| 37 | 2 / 34 | the sixth and the eighth frontend case |

What the first run taught, and what changed in this book because of it: rows 1–3 originally gave the field a default alone — a no-op on the parse road, since `parse_model_entry` passes an explicit `None`; row 22's first fixed numbers (1 / 1 / 1) broke R2 themselves and reddened thirty-two intimate-channel cases; row 31 listed X2, which reads the committed file; row 28's first wording ("take the value as is") was not observable through a case that counts prompts. E7 was strengthened to one instance per key because the single all-missing case could not tell which field the fallback road requires.

#### §3.4.2 After the first review round (403 cases on the unmutated tree — the authoritative table)

Backend — the same nineteen files; every row of §3.3 re-observed on the tree that carries the round's fixes.

| Row | Failed / passed | Red, as specified |
|---|---|---|
| 1 | 5 / 398 | E2 (C), E7 (local / C), L4, L1, L7 |
| 2 | 4 / 399 | E2 (I), E7 (local / I), L1, L7 |
| 3 | 4 / 399 | E2 (O), E7 (local / O), L6, L7 |
| 4 | 1 / 402 | E3 `[max_context_length-0]` |
| 5 | 1 / 402 | E3 `[max_input_tokens-0]` |
| 6 | 1 / 402 | E3 `[max_output_tokens--1]` |
| 7 | 3 / 400 | E6 `[roles1-False]`, `[roles2-False]`, `[roles3-False]` |
| 8 | 25 / 354 | E6 `[roles0-True]`, X1, and the twenty-three explained |
| 9 | 9 / 394 | E4, L2, A2, A5, W7, I3, W10 `[sum-over]`, W14, W18 |
| 10 | 204 / 153, two setup errors | E4 and the 206 explained |
| 11 | 1 / 402 | E5 |
| 12 | 1 / 402 | E5 |
| 13 | 5 / 398 | L1, L2, L6, L7, L8 |
| 14 | 1 / 402 | L1 |
| 15 | 2 / 401 | L4, L6 |
| 16 | 10 / 393 | A3, A4, and A5 with six explained |
| 17 | 12 / 391 | A3, and A4, A5 with nine explained |
| 18 | 1 / 402 | A2 |
| 19 | 2 / 401 | A4, A5 |
| 20 | 5 / 398 | A5, and A4 with three explained |
| 21 | 2 / 401 | I1, I4 |
| 22 | 2 / 401 | I2, I3 |
| 23 | 1 / 402 | I3 |
| 24 | 2 / 401 | W1, and W19 as collateral |
| 25 | 3 / 400 | W2, and W8, W15 as collateral |
| 26 | 2 / 401 | W4, W9 |
| 27 | 2 / 401 | W5, W16 |
| 28 | 4 / 399 | W6, W7, and W13, W14 as collateral |
| 29 | 2 / 401 | W7, and W14 as collateral |
| 30 | 2 / 401 | W8, W9 |
| 31 | 3 / 400 | X1, T1, `test_generated_trio_idempotent` |
| 32 | 1 / 402 | T1 |
| 38 | 3 / 400 | I4, I5, L5 |
| 39 | 1 / 402 | W18 |
| 40 | 2 / 401 | W10 `[sum-over]`, `[unknown-role]` |
| 41 | 3 / 400 | W10 `[top-list]`, W11, W17 |
| 42 | 2 / 401 | W16, W17 |
| 43 | 1 / 402 | E8 |
| 44 | 2 / 401 | W13, W6 |
| 45 | 2 / 401 | W12 `[nameless]`, `[unknown-role]` |
| 46 | 1 / 402 | W19 |

Frontend — unchanged by the round; re-observed: 33 → 1 / 35, 34 → 1 / 35, 35 → 1 / 35, 36 → 4 / 32, 37 → 2 / 34, each as specified.

What this round's observation added: the new cases widened the collateral of the rows they pin — a rule removed or inverted now also reddens the cases that judge a whole file through the loader (W10, W14, W18) or build an embed-only entry (E8, W13, W15), and the six pre-existing wizard runs, which since this round judge the freshly copied example file through the loader. The loader's new message moved the marker the batch check looks for (「未通过模型校验」), and eight cases whose only visible failure is an assertion had to be listed by name for row 10.

#### §3.4.3 After the second review round (414 cases on the unmutated tree — the authoritative table)

Backend — every row of §3.3 re-observed on the tree that carries the second round's fixes; "red" is the set that failed.

| Row | Failed / passed | Red, as specified |
|---|---|---|
| 1 | 5 / 409 | E2 (C), E7 (local / C), L4, L1, L7 |
| 2 | 4 / 410 | E2 (I), E7 (local / I), L1, L7 |
| 3 | 4 / 410 | E2 (O), E7 (local / O), L6, L7 |
| 4 | 1 / 413 | E3 `[max_context_length-0]` |
| 5 | 1 / 413 | E3 `[max_input_tokens-0]` |
| 6 | 1 / 413 | E3 `[max_output_tokens--1]` |
| 7 | 3 / 411 | E6 `[roles1-False]`, `[roles2-False]`, `[roles3-False]` |
| 8 | 27 / 363 | E6 `[roles0-True]`, X1, and the twenty-five explained — the round-1 set plus E9 (its container-level error becomes an entry-level one) and E10 |
| 9 | 10 / 404 | E4, L2, A2, A5, W7, I3, W10 `[sum-over]`, W14, W18, W20 |
| 10 | 208 / 160, two setup errors | E4 and the 210 explained |
| 11 | 1 / 413 | E5 |
| 12 | 1 / 413 | E5 |
| 13 | 6 / 408 | L1, L2, L6, L7, L8, W20 |
| 14 | 1 / 413 | L1 |
| 15 | 2 / 412 | L4, L6 |
| 16 | 10 / 404 | A3, A4, and A5 with six explained |
| 17 | 12 / 402 | A3, and A4, A5 with nine explained |
| 18 | 1 / 413 | A2 |
| 19 | 3 / 411 | A4, A6, and A5 explained |
| 20 | 6 / 408 | A5, and A4, A6 with three explained |
| 21 | 3 / 411 | I1, I4, I6 |
| 22 | 2 / 412 | I2, I3 |
| 23 | 1 / 413 | I3 |
| 24 | 1 / 413 | W1 |
| 25 | 3 / 411 | W2, and W8, W15 as collateral |
| 26 | 2 / 412 | W4, W9 |
| 27 | 2 / 412 | W5, W16 |
| 28 | 4 / 410 | W6, W7, and W13, W14 as collateral |
| 29 | 2 / 412 | W7, and W14 as collateral |
| 30 | 2 / 412 | W8, W9 |
| 31 | 3 / 411 | X1, T1, `test_generated_trio_idempotent` |
| 32 | 1 / 413 | T1 |
| 38 | 4 / 410 | I4, I5, I6, L5 |
| 39 | 2 / 412 | W18, W20 |
| 40 | 3 / 411 | W10 `[sum-over]`, `[unknown-role]`, W20 |
| 41 | 3 / 411 | W10 `[top-list]`, W11, W17 |
| 42 | 2 / 412 | W16, W17 |
| 43 | 4 / 410 | E8, A6, A7, E10 |
| 44 | 2 / 412 | W13, W6 |
| 45 | 7 / 407 | W12 `[nameless]`, `[unknown-role]`, W19, W21 `[concurrency-string]`, `[concurrency-list]`, W22 `[models-blank-base-url]`, `[fallback-blank-base-url]` |
| 46 | 3 / 411 | W19, W22 `[models-blank-base-url]`, `[fallback-blank-base-url]` |
| 47 | 1 / 413 | W20 |
| 48 | 2 / 412 | A6, A7 |
| 49 | 1 / 413 | E9 |
| 50 | 1 / 413 | E10 |
| 51 | 1 / 413 | W23 |
| 52 | 1 / 413 | W23 |

Frontend — unchanged; re-observed: 33 → 1 / 35, 34 → 1 / 35, 35 → 1 / 35, 36 → 4 / 32, 37 → 2 / 34, each as specified.

What this round's observation added: the pre-check became the single decider of "no number can fix this entry", so the cases of a fault outside the limits (W19, W22) now redden with the pre-check neutralised (row 45) as well as with the classification neutralised (row 46); W20 pins the rendered rejection in three places (rows 9, 13, 39, 40); and the binding rule's removal (row 43) now also reddens the admin API cases and the duplicate-names case.

#### §3.4.4 After the third review round (424 cases on the unmutated tree — the authoritative table)

Backend — every row of §3.3 re-observed on the tree that carries the third round's fixes. From this table on, a test that errors at setup counts like one that fails: the executor compares both, and the earlier tables did not list setup errors — rows 8 and 10 had them all along, and they are accounted for here.

| Row | Failed / passed / setup errors | Red, as specified |
|---|---|---|
| 1 | 5 / 419 / 0 | E2 (C), E7 (local / C), L4, L1, L7 |
| 2 | 4 / 420 / 0 | E2 (I), E7 (local / I), L1, L7 |
| 3 | 4 / 420 / 0 | E2 (O), E7 (local / O), L6, L7 |
| 4 | 1 / 423 / 0 | E3 `[max_context_length-0]` |
| 5 | 1 / 423 / 0 | E3 `[max_input_tokens-0]` |
| 6 | 1 / 423 / 0 | E3 `[max_output_tokens--1]` |
| 7 | 3 / 421 / 0 | E6 `[roles1-False]`, `[roles2-False]`, `[roles3-False]` |
| 8 | 30 / 370 / 24 | E6 `[roles0-True]`, X1, and the explained — twenty-eight failures and twenty-four setup errors, every one a fixture of an embed-only entry with O = 0 (the API file's shared seed among them) |
| 9 | 11 / 413 / 0 | E4, L2, A2, A5, W7, I3, W10 `[sum-over]`, W14, W18, W20 `[after-fill-index]`, `[fallback-rendering]` |
| 10 | 210 / 168 / 39 | E4 and the collateral of the boundary — 209 more failures and 39 setup errors, each section checked for the rule's message or the loader's |
| 11 | 1 / 423 / 0 | E5 |
| 12 | 1 / 423 / 0 | E5 |
| 13 | 9 / 415 / 0 | L1, L2, L6, L7, L8, W18, W20 `[after-fill-index]`, W10 `[sum-over]` — an entry no longer listed is no longer rejected either — and the existing `test_load_config_yaml_invalid_entry_raises` |
| 14 | 1 / 423 / 0 | L1 |
| 15 | 3 / 421 / 0 | L4, L6, W20 `[fallback-rendering]` |
| 16 | 10 / 414 / 0 | A3, A4, and A5 with six explained |
| 17 | 12 / 412 / 0 | A3, and A4, A5 with nine explained |
| 18 | 1 / 423 / 0 | A2 |
| 19 | 3 / 421 / 0 | A4, A6, and A5 explained |
| 20 | 6 / 418 / 0 | A5, and A4, A6 with three explained |
| 21 | 3 / 421 / 0 | I1, I4, I6 |
| 22 | 2 / 422 / 0 | I2, I3 |
| 23 | 1 / 423 / 0 | I3 |
| 24 | 1 / 423 / 0 | W1 |
| 25 | 4 / 420 / 0 | W2, and W8, W15, W26 as collateral — W26 counts the two replaces |
| 26 | 2 / 422 / 0 | W4, W9 |
| 27 | 2 / 422 / 0 | W5, W16 |
| 28 | 4 / 420 / 0 | W6, W7, and W13, W14 as collateral |
| 29 | 2 / 422 / 0 | W7, and W14 as collateral |
| 30 | 2 / 422 / 0 | W8, W9 |
| 31 | 3 / 421 / 0 | X1, T1, `test_generated_trio_idempotent` |
| 32 | 1 / 423 / 0 | T1 |
| 38 | 4 / 420 / 0 | I4, I5, I6, L5 |
| 39 | 2 / 422 / 0 | W18, W20 `[after-fill-index]` |
| 40 | 4 / 420 / 0 | W10 `[sum-over]`, `[unknown-role]`, W20 `[fallback-rendering]`, `[no-gaps-unknown-role]` |
| 41 | 4 / 420 / 0 | W10 `[top-list]`, W11, W17, W20 `[read-site-source-path]` |
| 42 | 2 / 422 / 0 | W16, W17 |
| 43 | 4 / 420 / 0 | E8, A6, A7, E10 |
| 44 | 2 / 422 / 0 | W13, W6 |
| 45 | 10 / 414 / 0 | W12 ×2, W19, W21 ×2, W22 ×3, W25, W20 `[pre-check-unknown-role]` |
| 46 | 4 / 420 / 0 | W19, W22 ×3 |
| 47 | 4 / 420 / 0 | W20 `[no-gaps-unknown-role]`, `[after-fill-index]`, `[pre-check-unknown-role]`, `[fallback-rendering]` |
| 48 | 2 / 422 / 0 | A6, A7 |
| 49 | 2 / 422 / 0 | E9 `[local]`, `[remote]` |
| 50 | 1 / 423 / 0 | E10 |
| 51 | 3 / 421 / 0 | W23, W24, W26 |
| 52 | 1 / 423 / 0 | W26 |
| 53 | 1 / 423 / 0 | W22 `[models-bad-default-params]` |
| 54 | 1 / 423 / 0 | L9 |
| 55 | 2 / 422 / 0 | W23, W26 |
| 56 | 10 / 414 / 0 | W12 ×2, W19, W21 ×2, W22 ×3, W25, W20 `[pre-check-unknown-role]` |

Frontend — unchanged; re-observed: 33 → 1 / 35, 34 → 1 / 35, 35 → 1 / 35, 36 → 4 / 32, 37 → 2 / 34, each as specified.

What this round's observation added and corrected. Row 52 could no longer be observed through W23 once the backup had a replace of its own — W23's stub raises on the first call — so W26 was added to pin the final replace's place inside the `try`. W25 pins the one-pass pre-check: a second unfixable gap entry is found before the first is asked and before the hint is printed. And the executor now compares setup errors too: rows 8 and 10 had been carrying them unlisted through three tables.

#### §3.4.5 The final tree (426 cases on the unmutated tree — the table the merge rests on)

Backend — every row of §3.3 re-observed after the fourth review and the pins that followed it.

| Row | Failed / passed / setup errors | Red, as specified |
|---|---|---|
| 1 | 5 / 421 / 0 | E2 (C), E7 (local / C), L4, L1, L7 |
| 2 | 4 / 422 / 0 | E2 (I), E7 (local / I), L1, L7 |
| 3 | 4 / 422 / 0 | E2 (O), E7 (local / O), L6, L7 |
| 4 | 1 / 425 / 0 | E3 `[max_context_length-0]` |
| 5 | 1 / 425 / 0 | E3 `[max_input_tokens-0]` |
| 6 | 1 / 425 / 0 | E3 `[max_output_tokens--1]` |
| 7 | 3 / 423 / 0 | E6 `[roles1-False]`, `[roles2-False]`, `[roles3-False]` |
| 8 | 31 / 371 / 24 | E6 `[roles0-True]`, X1, and the explained — twenty-nine failures and twenty-four setup errors, every one a fixture of an embed-only entry with O = 0 |
| 9 | 11 / 415 / 0 | E4, L2, A2, A5, W7, I3, W10 `[sum-over]`, W14, W18, W20 `[after-fill-index]`, `[fallback-rendering]` |
| 10 | 211 / 169 / 39 | E4 and the collateral of the boundary — 210 more failures and 39 setup errors, each section checked for the rule's message or the loader's |
| 11 | 1 / 425 / 0 | E5 |
| 12 | 1 / 425 / 0 | E5 |
| 13 | 9 / 417 / 0 | L1, L2, L6, L7, L8, W18, W20 `[after-fill-index]`, W10 `[sum-over]`, and `test_load_config_yaml_invalid_entry_raises` |
| 14 | 1 / 425 / 0 | L1 |
| 15 | 3 / 423 / 0 | L4, L6, W20 `[fallback-rendering]` |
| 16 | 10 / 416 / 0 | A3, A4, and A5 with six explained |
| 17 | 12 / 414 / 0 | A3, and A4, A5 with nine explained |
| 18 | 1 / 425 / 0 | A2 |
| 19 | 3 / 423 / 0 | A4, A6, and A5 explained |
| 20 | 6 / 420 / 0 | A5, and A4, A6 with three explained |
| 21 | 3 / 423 / 0 | I1, I4, I6 |
| 22 | 2 / 424 / 0 | I2, I3 |
| 23 | 1 / 425 / 0 | I3 |
| 24 | 1 / 425 / 0 | W1 |
| 25 | 4 / 422 / 0 | W2, and W8, W15, W26 as collateral |
| 26 | 2 / 424 / 0 | W4, W9 |
| 27 | 2 / 424 / 0 | W5, W16 |
| 28 | 4 / 422 / 0 | W6, W7, and W13, W14 as collateral |
| 29 | 2 / 424 / 0 | W7, and W14 as collateral |
| 30 | 2 / 424 / 0 | W8, W9 |
| 31 | 3 / 423 / 0 | X1, T1, `test_generated_trio_idempotent` |
| 32 | 1 / 425 / 0 | T1 |
| 38 | 4 / 422 / 0 | I4, I5, I6, L5 |
| 39 | 2 / 424 / 0 | W18, W20 `[after-fill-index]` |
| 40 | 6 / 420 / 0 | W10 `[sum-over]`, `[unknown-role]`, W20 `[fallback-rendering]`, `[no-gaps-unknown-role]`, `[non-mapping-member]`, `[structural-reason]` |
| 41 | 4 / 422 / 0 | W10 `[top-list]`, W11, W17, W20 `[read-site-source-path]` |
| 42 | 2 / 424 / 0 | W16, W17 |
| 43 | 4 / 422 / 0 | E8, A6, A7, E10 |
| 44 | 2 / 424 / 0 | W13, W6 |
| 45 | 10 / 416 / 0 | W12 ×2, W19, W21 ×2, W22 ×3, W25, W20 `[pre-check-unknown-role]` |
| 46 | 4 / 422 / 0 | W19, W22 ×3 |
| 47 | 6 / 420 / 0 | W20 — six of its seven files; the read site is an equivalent mutation |
| 48 | 2 / 424 / 0 | A6, A7 |
| 49 | 2 / 424 / 0 | E9 `[local]`, `[remote]` |
| 50 | 1 / 425 / 0 | E10 |
| 51 | 3 / 423 / 0 | W23, W24, W26 |
| 52 | 1 / 425 / 0 | W26 |
| 53 | 1 / 425 / 0 | W22 `[models-bad-default-params]` |
| 54 | 2 / 424 / 0 | L9, W20 `[non-mapping-member]` |
| 55 | 2 / 424 / 0 | W23, W26 |
| 56 | 10 / 416 / 0 | W12 ×2, W19, W21 ×2, W22 ×3, W25, W20 `[pre-check-unknown-role]` |
| 57 | 1 / 425 / 0 | W20 `[non-mapping-member]` |
| 58 | 2 / 424 / 0 | W20 `[non-mapping-member]`, `[structural-reason]` |
| 59 | 1 / 425 / 0 | W13 |
| 60 | 3 / 423 / 0 | W22 ×3 |
| 61 | 2 / 424 / 0 | E9 `[local]`, `[remote]` |

Frontend — unchanged; re-observed: 33 → 1 / 35, 34 → 1 / 35, 35 → 1 / 35, 36 → 4 / 32, 37 → 2 / 34, each as specified.

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 426 passed; frontend 36 passed |
| Repo gates | from the repository root: `TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run gates` (after the assertion baseline refresh; the task exists at the root only — `backend/` has the individual gates) | exit 0 |
| Static | `cd backend && pixi run lint`; `pixi run typecheck`; `cd frontend && pixi run lint` | clean |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0 |
| Red probe | `cd backend && pixi run red-probe --symbol packages.harness.config.wizard_limits:back_fill_model_limits` | RED through assertion failures — every registered case failing, none erroring |
| Generated files | `pixi run gen-examples`, `pixi run export-dto-schemas` idempotent on the final tree | no diff |
| Mutations | §3.3 | every row red for the stated reason |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice llm-model-entry-limits` | 8/8 PASS on the final tree |
| The back-fill by hand | the main agent runs `pixi run setup -- --dry-run` against a copy of a `config.yaml` without limits under a temporary `wizard_paths` root | the gaps are listed; nothing written |

Acceptance narrative for the LEDGER: "Every model entry now carries its capability limits — `max_context_length`, `max_input_tokens`, `max_output_tokens` — and the three rules hold wherever an entry comes from: the configuration file, the multimodal fallback chain, the admin API and the intimate channel. A configuration file whose entries lack the fields is refused with the name of every offending entry, and `pixi run setup` back-fills the numbers, validating them and keeping a backup. The admin console and the API require the three numbers. Nothing reads them at request time yet; the derived limits that follow are their first consumer."

---

## §5 Risks and mitigations

1. **An existing deployment does not start after the upgrade** until its `config.yaml` carries the fields — the decision's intent; the error names every entry and the wizard fills them in one run. The release note is `README.md:72`.
2. **The back-fill drops the comments of `config.yaml`.** The backup keeps them; the wizard says so before writing; the example's comments are the only ones most files have.
3. **The intimate channel goes off for an operator who enabled it without the three new keys** — the existing half-configured path, with its once-per-process warning naming the keys. A reading put before the user.
4. **The admin API's create breaks any script that posts entries without the three fields.** The console is the only client in the repository; the API's docstrings and the schema fixture say so.
5. **The example numbers are illustrative.** A test makes sure they satisfy the rules and load; a sentence says they are examples.
6. **Nineteen test files build entries.** Each helper gains the three keys once; the targeted command covers all of them.
7. **Two generated files change.** Their guards fail until `gen-examples` and `export-dto-schemas` are run; the acceptance checks they are idempotent on the final tree.
8. **The back-fill runs after `.env` and `extensions_config.json` were rewritten.** An abort leaves those two new; only `config.yaml` keeps its bytes. The documents say so; a rerun after the operator fixes `config.yaml` is harmless.
9. **The wizard now judges every `config.yaml` it ends with through the loader.** An operator whose file is invalid for a reason the back-fill cannot fix gets exit 1 with the loader's reason instead of 「配置已保存」 — a behaviour the wizard did not have before this slice, wanted since the loader refuses such a file at startup.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new backend case is `async def`; no sleep; every wait bounded.
- **1.5 / 15.x**: Google-style Chinese docstrings on the backend, the file's own comment style on the frontend; no metadata in comments (no date, no slice or ledger identifier such as T39, no review reference); read the whole docstring or comment block before editing it; no mechanical replacement.
- Do **not** run `assertion_freeze.py`, `coverage-gates`, `verify-slice`, `gates`, `red-probe`, `docs-truth`, `doc-counts`, or any gate — the main agent does that.
- Create exactly one file: `backend/src/packages/harness/config/wizard_limits.py`.
- **Whitelist (edit only these)**: `backend/src/packages/harness/config/model_entry.py`, `loader.py`, `registry_admin.py`, `registry_admin_dtos.py`, `wizard.py`, `wizard_limits.py` (new), `models.py` (`LlmConfig.default_models()`, its two docstring examples, and — since the first review round — `LlmConfig._validate_role_bindings`), `backend/src/packages/harness/llm/intimate_models.py`, `backend/src/packages/harness/llm/intimate_router.py`, `backend/src/app/api/models.py` (docstrings only), `backend/src/conftest.py` (three hard overrides), `backend/red_manifest.toml` (one probe entry), `scripts/generate_examples_yaml.py`, `scripts/generate_examples_env.py` (the section title only), the generated `backend/config.example.yaml`, `backend/.env.example`, `frontend/src/test/contract/dtoSchemas.json` (through the two generator commands), the nineteen backend test files of §3.1, `frontend/src/types/model-registry.ts`, `frontend/src/pages/models/modelsFormModel.ts` and its test, `frontend/src/pages/models/ModelEntryDialog.tsx` and its test, the three frontend fixtures that build a masked entry or a create request (`frontend/src/test/server.ts`, `frontend/src/api/models.test.ts`, `frontend/src/hooks/useModelsApi.test.ts` — added by the main agent at review, see §7), `docs/backend/config.md`, `README.md`, and — since the first review round — `docs/backend/llm.md` and `.gitignore`.
- **Out of scope**: `chat/service.py`, `llm/llm_models.py` (`ChatRequestParams` is read, not changed), the gateway and every consumer of request parameters; `frontend/src/pages/models/ModelsPage.tsx`; `docs/LEDGER.md`, `scripts/.assertion_baseline.json`; any endpoint query in the wizard.

---

## §7 Review record

### Main-agent review before Oracle (tree of the delivery, 2026-12-08 evening)

**The delivery against the book.** Backend source, tests and generated files match §1 and §3.2 case by case: the validator's order and messages, the loader's `details` shape, the DTOs and the two mappings, the intimate channel's three keys and its conversion, the example numbers, the back-fill's abort semantics (nothing written, no backup), the call site in `run_wizard`. After review: backend 382 passed, frontend 36 passed, lint and typecheck clean on both sides, `gen-examples` and `export-dto-schemas` idempotent, the red probe RED through seven assertion failures.

**Three disagreements the implementer reported, and how they were settled.**

1. *The frontend types were shipped optional.* Required fields failed `tsc` in three files outside the whitelist, and the implementer made the three fields optional on `ModelEntryMasked` and `ModelEntryCreateRequest`, writing the reason into the type file's doc comments. Settled the other way round: the book's contract stands — the types are required, and compile time is where a fixture that lags behind the wire is caught — and the three fixture sites were fixed instead (the whitelist was the book's omission): `mockModelEntry` in `test/server.ts` carries the three defaults and merges its overrides with `Object.assign`, because a spread of `Partial<>` widens a required field to `| undefined`; the create-request literals of `api/models.test.ts` (two) and `hooks/useModelsApi.test.ts` (one) carry the three numbers. The deviation comments were removed — a review's reasoning is not source documentation. Two consequences of required types were handled: the `=== undefined` guards in `entryToFormState` became always-false under the strict lint and were dropped; and the edit-mode dialog case's three "not on the wire" assertions were the deviation's own reading — a masked entry always carries the three numbers, so the prefilled values go back unchanged — they now assert that.
2. *The generated env table in `config.md` was stale by process.* The implementer may not run the sync. The main agent ran it (`--sync-docs`); `docs-truth` passes.
3. *Read-only git by the implementer* (`status --porcelain`, `diff --stat`) to audit the whitelist, against the "no git" rule. No mutating command ran. Recorded; the rule stands as written, because the whitelist audit is the main agent's job and not the implementer's.

**A test strengthened by the main agent.** E7 became one instance per key. The fallback chain's entries are validated from the raw mapping, where a field default would apply — the single all-missing case could not tell which field that road requires, and the matrix's first run showed the gap.

**Matrix-design errors of the main agent, found by observation and corrected before any row was accepted** (§3.4): a field default alone is a no-op on the parse road; fixed numbers for the intimate entry must satisfy R2 themselves; X2 does not read `default_models()`; "take the value as is" is not observable through a case that counts prompts.

**Noted, not changed.** The shared fixture triple 131072 / 122880 / 8192 sits on the inclusive boundary (I + O == C) — legitimate under R2, and the reason row 10's collateral is large. `test_wechat_gui_reader.py` builds an entry at import time, so an entry that breaks a rule fails that file at collection. The admin page's table does not show the three numbers.

**What the root gates caught in the delivery, and what was done.** (1) The comment gate rejects the audit's rule numbers in source docstrings — thirteen places across `model_entry.py`, `models.py` and `wizard_limits.py` said `R1` / `R2` / `R3`; reworded to the rules themselves, numbers stay in the ledger. (2) The prose-pin ratchet was one over its baseline: four cases (E4, E6, L2, I3) quoted an implementation message; each now asserts the error's type and location or the report's shape — which rule failed is settled by the case's arrangement, the other two holding by construction — and the count is back at the baseline. The matrix rows that depend on those cases (7, 9, 22, 23) were re-observed after the change. (3) The hash-roots gate needs a new file in the index before the suite runs; `wizard_limits.py` was added. (4) The repository's `gates` task exists at the root only; §4 said so after a run from `backend/` returned "command not found".

**A false green the red probe exposed after the first commit.** The probe reported seven of its eight registered cases red and one green. The two integration cases (W8, W9) pointed only the three output files at the temporary directory and left the example paths where the source tree puts them; the probe runs in a copy that holds `src/` alone, so there `run_wizard` exited at its template check and never reached the back-fill — W8 failed for an environmental reason, and W9 passed because any `SystemExit(1)` satisfied it. W9 could have passed for the wrong reason anywhere the templates were missing. Both cases now carry three minimal templates of their own and redirect all six paths, and W9 asserts that the `.env` was written before the exit: after that write, the only exit in `run_wizard` is the back-fill's. The probe is RED through eight assertion failures, none through an error; rows 25, 26 and 30 were re-observed.

### Oracle reviews

**Round 1 — tree `a2da750`, 2026-12-09 10:16 — `VERDICT: FAIL`, `Counts: P0=1 P1=0 P2=4 P3=11`.** Report verbatim: `.omo/handoff/t39/oracle-round-1.md`. The reviewer reproduced the claimed checks (382 / 36 passed, lint and mypy clean, red probe 8 failed / 0 errors, six matrix rows sampled) and found the model, loader, admin API, console form and example true to the book. The main agent reproduced every finding below with its own probes before any fix.

- **P0 — an empty value for a `LLM_INTIMATE_MAX_*` key stopped the service from starting.** The three fields were `int | None` with no blank handling, so the empty string — the form the generated template ships and `pixi run setup` writes — raised a raw pydantic `ValidationError` from `IntimateChannelConfig()` on the startup path. The suite could not see it: the test root hard-overrides the three keys with numbers. The pre-existing `LLM_INTIMATE_TEMPERATURE=` had the same defect against its documented 「空 = 不注入」.
- **P2 — the wizard ended with 「配置已保存」 and exit 0 on files the loader rejects**: a top-level list, an `llm` that is not a mapping, a complete entry with I + O > C, a complete entry with an unknown role.
- **P2 — unhandled exceptions in the back-fill**: malformed YAML was a `ParserError` traceback; a gap entry with an unknown role took three numbers and then raised a raw `BusinessException`.
- **P2 — `--dry-run` never reached the back-fill**; the argument was dead and the documented gap listing untrue.
- **P2 — `docs/backend/llm.md` stale**: six keys listed for nine, the create and read examples without the three fields, no 422.
- **P3 (eleven)**: the loader's entry report misattributed non-limit failures, truncated `reason`, lost `source`, and never reported models and the fallback together; one typo restarted a whole entry; a nameless gap entry was asked three rounds; the write was not atomic and the backup preceded the render; `answers` keys collide for same-named entries; `.gitignore` missed `config.yaml.bak`; no upper bound and bools coerce; the first rule's rationale failed under an explicit binding of a generating role to an O = 0 entry; `?? 0` in the frontend create request; the intimate `max_output_tokens` allowed 0; three doc nits.

**What was done with each.** The P0 and the four P2s, and eight of the eleven P3s, were fixed at the root (tree of the round's delivery, then re-verified by the main agent): the blank-to-`None` validator on the intimate settings, covering `temperature` as well, and the intimate output bound raised to `ge=1` (§1.3); two public pure functions in the loader and `load_config_yaml` rebuilt on them, the loader's one exception carrying `source`, `entries` and `multimodal_fallback`, `reason` built from `exc.errors()` (§1.2); the back-fill's new flow — read through the loader, whole-section judgement after the fill and when there were no gaps, per-key re-ask, the unfixability pre-check, the abort on a failure outside the limits, the atomic write with the backup after the render — and `--dry-run` reaching it (§1.6); the binding check in the container (§1.10); the two `.gitignore` lines; `docs/backend/llm.md`, the dry-run sentence, the precise abort semantics and the `details` shape in `docs/backend/config.md`, and the upgrade note in `README.md`. Twenty-one cases were added (I4, I5, L5–L8, E8, W10–W19) and L4, W5 changed with the contract; nine matrix rows were added and thirteen re-derived (§3.3, §3.4.2). The main agent found two behaviours of the round's own delivery without a case — the judgement after the fill (W18) and the abort on a failure outside the limits (W19) — and cleaned the parametrisation ids of W10 and W12.

**Recorded, not fixed (P3).** (1) In the injected mode two entries with the same name — a model entry and a fallback entry — share their answer keys; test and automation input only. (2) The rules set no upper bound and pydantic's lax mode coerces `True` to 1 and `4096.0` to 4096; the audit defined the rules, and an upper bound would be a new rule — left for the derived-limits slice and the user. (3) In the console's edit mode a deliberately cleared limit is checked by the server only, with a generic toast.

**Lessons of the round.** The test root's hard override hid a defect in the very form the template ships: a new environment key must be run through the startup path with the value the template and the wizard actually write. The wizard's own output must be fed back into the loader before the wizard is called done. An invariant stated in a book has to be tested at its full scope, not at the case that suggested it — and a fix round needs its own matrix rows, or its new branches ship unobserved.

**Round 2 — tree `ed675ee`, 2026-12-09 12:09 — `VERDICT: FAIL`, `Counts: P0=0 P1=0 P2=4 P3=11`.** Report verbatim: `.omo/handoff/t39/oracle-round-2.md`. The reviewer confirmed round 1's P0 and its four P2s closed on the real surface — a fresh `pixi run setup` output gives `None` for the blank keys, every rejected shape ends the back-fill in a report, `--dry-run` reaches it — and reproduced the claimed checks. The four P2s were left by the fix round itself:

- **P2 — the wizard printed only `exc.message`**, which for seven loader rejections is the bare word `CONFIG_INVALID`: the reason lives in `details`, which the four report sites dropped.
- **P2 — a gap entry whose `concurrency` is not an integer ended the wizard in a raw traceback**: the pre-check caught two exception types, `int(concurrency_raw)` raises two others.
- **P2 — the container rule reached the admin API as an unhandled 500**: `create_entry` and `update_entry` build `LlmConfig` outside their `try`; the binding check added in round 1 made that construction raise. A regression of this slice's own fix.
- **P2 — the binding rule was in no module document.**
- **P3 (eleven)**: the pre-check let non-limit faults through to the prompts and gave fallback entries no pre-check; a gap entry no answer can complete was asked three rounds; with gaps present nothing else is judged before the first question; the atomic write left a temp file behind on a failed replace, surfaced an `OSError` raw, and judged the in-memory data rather than the text to be written; the binding check judged by the first of duplicate names; a fallback entry with `roles: [embed]` and O = 0 loaded; stale docstrings and help; injected keys use the raw name; `?? 0` in the frontend create request (a round-1 item neither fixed nor recorded); the three round-1 items.

**What was done with each.** The four P2s and the first eight P3s were fixed (tree of the round's delivery, re-verified by the main agent): one rendering helper puts the loader's `details` into every rejection the back-fill reports; the pre-check is the single decider of "no number can fix this entry" for both sections and takes any exception; the admin API maps the container's `ValidationError` to a 422 before anything is persisted; the binding rule is in `config.md` and `llm.md`; the write is temp → backup → `os.replace` with the replace inside the `try` and `OSError` as a report, and the section is judged on the rendered text; the binding check takes the last of duplicate names; `MultimodalFallbackConfig` refuses an entry with O = 0; the stale docstrings and the `--dry-run` help are corrected; a case pins the dotenv form of a blank value. Eleven cases were added (I6, A6, A7, E9, E10, W20–W23) and W19 changed with the contract; six matrix rows were added (§3.3, §3.4.3). The two admin API cases were red on the tree before the fix — the raw `ValidationError` the reviewer saw as a 500.

**Recorded, not fixed (P3).** (1) A gap entry whose present values leave no valid completion is asked three rounds and then aborted with the rule in the reason; present values are not re-asked. (2) `--dry-run` with gaps lists the gaps and does not pre-judge the rest of the file. (3) Injected answer keys use the raw `name` value, and two same-named entries share their keys — test and automation input only. (4) The rules set no upper bound and pydantic's lax mode coerces `True` to 1 and `4096.0` to 4096 — left for the derived-limits slice and the user. (5) In the console's edit mode a deliberately cleared limit is checked by the server only, with a generic toast. (6) `formToCreateRequest` sends `0` for an empty field — unreachable through the dialog.

**Found outside the slice, on `main` since before it — to be registered as its own debt row.** A fresh `pixi run setup` output cannot import `packages.harness.config.models`. The template ships seven environment-variable *names* blank — `backend/.env.example` lines 26, 209, 239, 242, 257, 431 and 446 — the fields behind them are `min_length=1` and are evaluated at import, and the first of them dates from `f18092e`. The first to raise is `SERVER_ADMIN_TOKEN_ENV` on `ServerConfig`; the others sit on `TelegramSettings`, `QqChannelSettings`, `WecomChannelSettings`, `ToolsSandboxSettings` and `ToolsBrowserSidecarSettings`. The test root hard-overrides these keys, so the suite cannot see any of it. The main agent reproduced the first. This branch's template diff adds only the three intimate keys. The round-2 record below named one key; round 3 found the other six.

**The user's decision on that row, verbatim (2026-12-09):** 「“SERVER_ADMIN_TOKEN_ENV 留空时配置模块导入即崩” 之后修为 Fail-Closed/Fail-Fast/拒绝启动。」 — the blank name is neither "authentication off" nor a silent default: the service refuses to start. Its own slice must apply that one way across all seven keys — the template's 「空 = 开发/测试鉴权关闭」 comment is untrue to that reading and changes with it — and must carry a case that runs the template's shipped form through the startup path.

**Round 3 — tree `cd100b7`, 2026-12-09 13:40 — `VERDICT: FAIL`, `Counts: P0=0 P1=0 P2=1 P3=14`.** Report verbatim: `.omo/handoff/t39/oracle-round-3.md`. The reviewer confirmed round 2's four P2s closed on the real CLI and over HTTP.

- **P2 — `docs/backend/config.md` still described the previous round's back-fill**: the write order (the code writes the temp file before the backup and reports an `OSError`) and the pre-check's reach (every non-limit fault and any other exception is refused before the first question).
- **P3 (fourteen)**: the pre-check let one non-limit fault through — a `models` gap entry whose `default_params` is not a mapping raises an empty-location `ValidationError`, read as a model rule; rejection text gaps (a reason printed twice for the wrapped shapes, a non-mapping member without a position, a fallback rule naming no level); five behaviours without a case (the `remote` level, the temp-before-backup order, the rendered-text judgement, two report sites, two rendering keys); W23 green without reaching the write; the two-step release of an O = 0 entry documented wrongly; the pre-check running per entry; stale docstrings and a case name; the book's record of the import defect naming one key of seven; two round-2 residuals neither fixed nor recorded (a string holding U+0085 written back as a space; a backup copy that fails mid-write truncating the older backup).

**What was done with each.** The P2 and the first eight P3s were fixed (tree of the round's delivery, re-verified by the main agent): the two paragraphs of `config.md`; the empty-location rule in the classification and the one-pass pre-check; the reason no longer repeated, the `index` on a non-mapping member, the entry's name in the fallback rule's message, the loader's `format_validation_reason` made public and used for every reason the wizard prints; E9 parametrized over both levels, W20 over five files, W23's stub counting its calls, W22's third instance, L9, W24, the rename of W19; the delete guard's text and `llm.md` on the O = 0 entry; the pre-check in one pass; the stale docstrings. The main agent added two cases the round's delivery had left unpinned — W25 (the one-pass pre-check) and W26 (the final replace's place in the `try`, which W23 could no longer observe once the backup had a replace of its own) — and made the backup itself atomic. Ten cases were added in all; four matrix rows were added and thirteen re-derived (§3.3, §3.4.4). `test_back_fill_keeps_an_older_backup_when_the_temp_write_fails` was green before the backup became atomic — it pins the temp-before-backup order; `test_back_fill_reports_a_write_failure_and_leaves_no_temp_file` was red before it.

**Recorded, not fixed (P3), in addition to the six of round 2.** (7) A string holding U+0085 is written back as a space — the only value change a round trip through `yaml.safe_dump` produced in 170 loadable snippets; the loader then judges the changed value. (8) Judging the section on the rendered text rather than the in-memory data has no case that can tell the two apart.

**Lessons of the round.** A fix round has to re-read its own documents: the second round changed the back-fill's flow in three places and left the paragraph that described it. When a step acquires a second call of a kind a test already stubs, the stub no longer reaches the second one — a case that pins one place must be re-pointed, or it passes without looking. And a matrix executor that compares failures but not setup errors has a blind spot exactly where fixtures build the thing under test.

**Round 4 — tree `bf3d708`, 2026-12-09 15:47 — `VERDICT: PASS`, `Counts: P0=0 P1=0 P2=0 P3=8`, next round scope none.** Report verbatim: `.omo/handoff/t39/oracle-round-4.md`. Round 3's P2 confirmed closed on the real CLI; the write fails safely at each of twelve injected points, a full disk during the backup copy included; every matrix row of §3.4.4 reproduced.

- **P3 (eight), none merge-blocking:** the red manifest did not name three cases that call the symbol; the member's position reached the loader's `details` but not the wizard's text; a `default_params` fault in the `models` section is reported without the key's name; W24 passed without reaching the write; five rendering behaviours without a case that can tell; a fault outside the gap entries is found only after the questions; the O = 0 clause missing from two docstrings and the guard text reading awkwardly; `.gitignore` not covering the write's temporary names.

**What was done after the PASS — by the main agent, not sent back for review** (the slice's rule: wording, registration and test-only pins stay with the main agent; a behaviour change goes back for a narrow review). The three manifest lines. `index` rendered by the wizard's helper, pinned by a seventh W20 file. W24's stub counts its calls. Four pins — the structural `reason` key (W20 `structural-reason`), the lookup hint printed exactly once (W13), no documentation URL in a reason (W22), the entry's name in the fallback rule's message (E9). The O = 0 clause in the two docstrings; the guard text reordered. Two `.gitignore` patterns, `**/config.yaml.tmp-*` and `**/config.yaml.bak.tmp-*`. `config.md`: the dry-run sentence made true when there are gaps, the loader's API table given `format_validation_reason`. Five matrix rows added (57–61).

**Recorded, not fixed (P3) after the PASS.** (9) A `default_params` fault in the `models` section is reported without the key's name — the fix belongs in `parse_model_entry`, a code change past the PASS; the fallback section names it. (10) A fault outside the gap entries — a non-mapping member, a complete invalid entry, a wrong-shaped container key — is found after the questions, and the typed answers are discarded; this is step 10's design, and the file is left untouched. (11) Without a case that can tell: the "reason already in the message" skip; the two wizard sites other than the pre-check that print a formatted reason; the backup's `fsync`.

**Two things the main agent got wrong in that pass, and the matrix caught.** The first entry-name assertion added to E9 was vacuous — pydantic's error text carries the whole input, so the name was there regardless; row 61 stayed green under a mutation it was written for, and the assertion now reads the error's message alone. And the first expectation for the `reason` key named two W20 files that do not assert that key; the files that do were the two added for it.

**Lessons of the round.** A rule added to a model is added to every surface that constructs the model — the admin API builds the container too, and an unmapped `ValidationError` there is a 500; the fix round wrote the rule and tested the loader, not the API. An error whose reason lives in `details` must be reported with its `details`, or the operator sees a bare code. And a catch that names two exception types is not "no exception escapes" — the pre-check had to take any.
