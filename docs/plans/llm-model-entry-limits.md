# Task book — Model entries carry their capability limits: three fields, their rules on the model, and the wizard's back-fill (T39)

## Summary (12 lines)

1. Scope: ledger T39 — `LlmModelEntry` gains three required integer fields, `max_context_length` (C), `max_input_tokens` (I) and `max_output_tokens` (O), and the audit's three rules hold on the model itself, so that every way an entry comes into being validates the same way: `config.yaml`, the multimodal fallback chain, the admin API, and the intimate channel's code-built entry. Branch `fix/llm-model-entry-limits-t39` on main `52252d2`; slice name `llm-model-entry-limits`.
2. The user's decision and two defaults. The user confirmed the fields belong to the original design — 「如果没有是违规」 — and the ledger's T39 row lists the surfaces: the entry model and its rules, the registry API, the admin console form, the config wizard, the example template, and a migration strategy for existing files. Two readings were put to the user on 2026-12-08 and not answered; this slice proceeds on the audit's recommended defaults and puts them before the user again (§1.9): O may be 0 for an entry that only serves `embed`; an existing `config.yaml` is migrated by the audit's 甲 — the loader refuses it and names every offending entry, and the wizard back-fills the numbers.
3. What an operator sees. A `config.yaml` whose entries lack the fields no longer loads; the error lists every offending entry by name. `pixi run setup` then asks for the three numbers of each such entry, validates them, writes them back and keeps `config.yaml.bak`. The admin console and the API require the three numbers. The example template carries illustrative numbers for every entry.
4. The rules live on `LlmModelEntry` as a model validator: R1 — the three are required integers, C ≥ 1, I ≥ 1, O ≥ 0, and O = 0 only for an entry whose declared roles are non-empty and all `embed`; R2 — I + O ≤ C; R3 — `default_params.max_tokens`, when set, ≤ O.
5. The loader names every offending entry instead of failing on the first; the fallback chain's two entries are reported the same way. The admin API maps a rule violation to a 422 `VALIDATION_ERROR` (the `look_at` precedent); a request body that lacks the fields is a 400 from the request-validation handler, as today for any missing field.
6. The intimate channel's entry is built in code from an env-driven configuration that carries no limits today — the audit's list of surfaces did not include it. Three new keys, `LLM_INTIMATE_MAX_CONTEXT_LENGTH`, `LLM_INTIMATE_MAX_INPUT_TOKENS`, `LLM_INTIMATE_MAX_OUTPUT_TOKENS`, feed it; missing keys take the channel's existing half-configured path (disabled, one warning per process); an inconsistent triple is a `CONFIG_INVALID`.
7. The wizard's back-fill is new: today the wizard copies the example file verbatim and never looks at a model entry. The new step runs after the three files are written, finds the entries of the existing `config.yaml` that lack a field, asks for the missing numbers with the audit's hints, validates the completed entry through the same rules, writes the file back and keeps a `.bak`. It queries no endpoint in this slice.
8. No request-time behaviour changes: nothing reads the three numbers yet. The derived-limits slice that follows this one is their first consumer; this slice only adds the fields, the rules and the surfaces.
9. Tests: thirty-nine backend cases and eight frontend cases are added across eight files; the existing helpers of every test file that builds an entry gain the three keys. The matrix has thirty-seven rows, written before the implementation and corrected by observation where the first wording could not express its clause (§3.3): thirty-two on the backend, five on the frontend.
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

`_parse_llm_section` replaces the comprehension with a loop that validates each raw entry and collects its `ValidationError`: `{"name": <the entry's name or None>, "index": <position>, "reason": str(exc)[:200]}`. After the loop, if anything was collected, one `BusinessException` with `CONFIG_INVALID`, message 「llm.models 中 N 个条目未通过校验（能力字段 max_context_length / max_input_tokens / max_output_tokens 必填且须一致）」 and `details={"entries": [...]}` — every offending entry, not the first. A raw entry that is not a mapping keeps today's `CONFIG_INVALID` from `parse_model_entry`. The fallback chain gets the same treatment: a `ValidationError` from `MultimodalFallbackConfig.model_validate(raw_fallback)` becomes `CONFIG_INVALID` with `details={"section": "multimodal_fallback", "reason": str(exc)[:300]}` — the location in the message names `local` or `remote`.

**Why collect instead of failing fast:** the operator fixing a file by hand, and the wizard that back-fills it, need the whole list. **Why the loop lives in the loader and not in `parse_model_entry`:** only the loader knows the entry's position.

### §1.3 The intimate channel's limits — `intimate_models.py`, `intimate_router.py`

`IntimateChannelConfig` gains `max_context_length: int | None = Field(default=None, ge=1)`, `max_input_tokens` and `max_output_tokens` likewise — env `LLM_INTIMATE_MAX_CONTEXT_LENGTH`, `LLM_INTIMATE_MAX_INPUT_TOKENS`, `LLM_INTIMATE_MAX_OUTPUT_TOKENS` through the existing prefix, no default: there is no current value to keep. `missing_env_keys` appends them, in that order, after `MODEL`. The consequence is the channel's existing one for a half-configured channel: `is_configured` is false, the channel is off, the once-per-process warning names the keys. `build_intimate_entry` passes the three values, and converts a `ValidationError` of the built entry — the three are present but break R2 — into `BusinessException(code=CONFIG_INVALID, message=「亲密通道能力字段非法」, details={"reason": str(exc)[:300]})`. Docstrings that count the required keys say six; the section title at `generate_examples_env.py:72` says so too.

**Why new keys and not the chat entry's numbers:** the intimate endpoint is a different model on a different endpoint; its limits are its own. **Why missing keys disable the channel instead of refusing to start:** that is this channel's contract for every missing key today — it is opt-in, and a half-configured channel has always been treated as off. It is put before the user as a reading (§1.9). **Why the conversion inside `build_intimate_entry`:** the startup path calls it at `loader.py:229`, outside the `try` that wraps into `CONFIG_INVALID`.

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
- `back_fill_model_limits` reads the file (`yaml.safe_load`); no `llm` section or no gaps → `ok=True, written=False`, and the file is not touched. Otherwise, for each gap and each missing key it prompts 「{section} · {name} · {key}」 once per entry with the audit's hints printed before the first prompt (「查证方法：vLLM 的 --max-model-len；模型卡的 context length；GET /v1/models 的 max_model_len」), reads an integer, re-asks a value that is not an integer up to three times, then aborts; when an entry's three values are complete it validates the completed entry — `parse_model_entry` for a model entry, `LlmModelEntry.model_validate` for a fallback entry — and on a `ValidationError` prints the reason and asks the entry again as a whole, up to three times, then aborts. An abort writes nothing and creates no backup. On success it copies the file to `config.yaml.bak` beside it (overwriting an older backup), writes `yaml.safe_dump(data, allow_unicode=True, sort_keys=False)` — comments in the file are lost; the backup keeps them — and returns `ok=True, written=True`.
- `answers`, when given, is the injected mode the rest of the wizard uses: the value for a prompt is `answers["{name}.{key}"]`; an absent key makes that entry unfilled and the run aborts with the list. `non_interactive` with gaps returns `ok=False, written=False` and the gaps in the message — nothing is asked. `dry_run` reports the gaps and writes nothing.
- `run_wizard` calls it after `write_config_files` and before the success line, with `dry_run=dry_run`, `non_interactive=non_interactive`, `answers=injected`; when `not report.ok` it prints the message with `_print_error` and exits with status 1 — the configuration on disk is invalid for the loader, and the wizard must not end with 「配置已保存」. The module docstring's list of steps and `run_wizard`'s docstring gain the step.
- No endpoint is queried in this slice: the hints are printed, the numbers are typed. The audit listed a pre-fill from the endpoint as optional (「可预填」).

**Why a new module:** `wizard.py` is the interactive facade over env fields; reading and rewriting YAML entries is a different job and gets its own file — and a new source file needs its red probe. **Why `config.yaml.bak` and not a timestamped name:** one backup, always the state just before the last back-fill, is easy to find and easy to reason about; it is put before the user as a reading. **Why the loader's rules and not a copy of them:** the completed entry is validated by `parse_model_entry`, so the wizard cannot write an entry the loader would refuse.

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

Expected: `382 passed` — the 343 that exist today and the thirty-nine added; and `36 passed` in the frontend — the 28 that exist today and the eight added.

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

**`backend/src/tests/unit/test_config_loader.py`** (the file builds `config.yaml` files under `tmp_path` and loads them with `load_config_yaml`):

| Case | Arrangement and action | Expected |
|---|---|---|
| L1 `test_loader_names_every_entry_missing_limits` | a file with two entries lacking different keys and a third complete | `BusinessException` with `CONFIG_INVALID`; `details["entries"]` has two members, whose `name` values are the two bad entries and not the third |
| L2 `test_loader_names_an_inconsistent_entry` | one entry with I + O > C | `CONFIG_INVALID`; the member's `reason` carries R2's message |
| L3 `test_loader_round_trips_limits_into_the_runtime_config` | a valid file | the loaded entries carry the three fields |
| L4 `test_loader_reports_a_bad_fallback_entry_by_section` | `multimodal_fallback.local` lacking the fields | `CONFIG_INVALID`; `details["section"] == "multimodal_fallback"` |

**`backend/src/tests/unit/test_models_api.py`** (the file drives the endpoints through `RegistryAdminService` or the app client as its existing cases do):

| Case | Arrangement and action | Expected |
|---|---|---|
| A1 `test_create_entry_without_limits_is_rejected` | a create request missing the three | rejected by the request validation with `VALIDATION_ERROR`; the registry unchanged |
| A2 `test_create_entry_with_inconsistent_limits_is_rejected` | I + O > C | `VALIDATION_ERROR` (422) with the entry's name in `details`; nothing persisted |
| A3 `test_created_entry_persists_its_limits` | create with the three; read the state; re-read the section from disk | the three in the state and on disk |
| A4 `test_update_entry_changes_one_limit_and_keeps_the_others` | update only `max_output_tokens` | the other two unchanged in the state and on disk |
| A5 `test_update_entry_rejects_a_sum_over_the_context` | stored I = 5, O = 5, C = 10; update I to 7 | `VALIDATION_ERROR`; the file unchanged |

**`backend/src/tests/unit/test_llm_intimate_channel.py`**:

| Case | Arrangement and action | Expected |
|---|---|---|
| I1 `test_missing_limits_are_missing_env_keys` | the six existing keys set, the three new ones not | `missing_env_keys == ("LLM_INTIMATE_MAX_CONTEXT_LENGTH", "LLM_INTIMATE_MAX_INPUT_TOKENS", "LLM_INTIMATE_MAX_OUTPUT_TOKENS")` |
| I2 `test_configured_limits_reach_the_built_entry` | all nine set | `build_intimate_entry(config)` carries the three values |
| I3 `test_inconsistent_intimate_limits_are_config_invalid` | the three set with I + O > C | `BusinessException` with `CONFIG_INVALID` |

The existing cases at 297–343 that assert an exact `missing_env_keys` tuple set the three new keys so that only the key under test is missing; the six-key mapping case becomes nine.

**`backend/src/tests/unit/test_config_wizard.py`** (the file drives `run_wizard` with injected answers and `wizard_paths` under `tmp_path`; a local helper writes a `config.yaml` whose `llm.models` entries lack the fields):

| Case | Arrangement and action | Expected |
|---|---|---|
| W1 `test_find_entries_missing_limits_lists_models_and_fallback` | a raw section with one complete model entry, one lacking two keys, and a fallback `remote` lacking one | two gaps, with the right names and `missing` tuples |
| W2 `test_back_fill_writes_the_limits_and_keeps_a_backup` | a file with two entries lacking fields; injected answers; `back_fill_model_limits` | `ok` and `written`; both entries carry the three keys; every other key and value of the file unchanged; `config.yaml.bak` byte-identical to the file before |
| W3 `test_back_fill_without_gaps_leaves_the_file_untouched` | a complete file | `ok`, `written` False; the file's bytes unchanged; no `.bak` |
| W4 `test_back_fill_non_interactive_with_gaps_fails_loud` | gaps; `non_interactive=True` | `ok` False, `written` False; the message names the entries; the file unchanged |
| W5 `test_back_fill_dry_run_reports_and_writes_nothing` | gaps; `dry_run=True` | `ok` False with the gaps listed; the file unchanged; no `.bak` |
| W6 `test_back_fill_reasks_a_non_integer_then_aborts` | injected answers give `"abc"` three times for one key | `ok` False, `written` False; the input function called three times for that key; the file unchanged |
| W7 `test_back_fill_reasks_an_inconsistent_entry_then_aborts` | answers with I + O > C three rounds | `ok` False; the entry asked three times; the file unchanged |
| W8 `test_run_wizard_back_fills_the_preserved_config` | an existing `config.yaml` lacking limits, `run_wizard(answers=…)` with `confirm="y"` and no injected overwrite consent — the existing file is kept — and the limit answers injected | the file on disk carries the limits afterwards; the `.bak` exists |
| W9 `test_run_wizard_exits_when_the_back_fill_fails` | the same with `non_interactive=True` | `SystemExit` with code 1; the file unchanged; the `.env` already written — the only exit after the write is the back-fill's |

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

### §3.3 Mutation matrix (written before the implementation; observed by the main agent with a local executor, then reverted — rows 1–32 on the backend, 33–37 on the frontend)

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | C is required | `model_entry`: `max_context_length` given a default, and `parse_model_entry` falling back to it — an explicit `None` defeats a field default, so the default alone changes nothing on the parse road | E2 (C), E7 (local / C), L4 (the report no longer names C), L1 (the first entry's reason no longer names C) |
| 2 | I is required | the same for `max_input_tokens` | E2 (I), E7 (local / I), L1 (the second entry's reason no longer names I) |
| 3 | O is required | the same for `max_output_tokens` | E2 (O), E7 (local / O) |
| 4 | C ≥ 1 | `ge=1` dropped from `max_context_length` | E3 (C = 0) |
| 5 | I ≥ 1 | `ge=1` dropped from `max_input_tokens` | E3 (I = 0) |
| 6 | O ≥ 0 | `ge=0` dropped from `max_output_tokens` | E3 (O = −1) |
| 7 | O = 0 only for embed-only entries | rule 1 of the validator removed | E6 (`[]`, `[embed, chat]`, `[chat]`) |
| 8 | and allowed for them | rule 1 inverted — O = 0 never allowed | E6 (`[embed]`), X1; and every fixture of an embed-only entry with O = 0 — X2, W2, W8 and eleven existing cases (two of the example file, seven of the embeddings client, two of the gateway), each rejected by the same message |
| 9 | I + O ≤ C | rule 2 removed | E4, L2, A2, A5, W7, I3 — the intimate channel's `CONFIG_INVALID` depends on the rule |
| 10 | inclusive | rule 2's `>` replaced by `>=` | E4; and 195 more as collateral of the same clause — every fixture whose triple sits on the boundary (the shared 131072 / 122880 / 8192, the conftest intimate triple, the `good` entry of L1, the wechat reader's module-level entry), each failure section checked for the rule's message or the loader's wrapper |
| 11 | `default_params.max_tokens` ≤ O | rule 3 removed | E5 |
| 12 | against O | rule 3 compares with C | E5 |
| 13 | every offending entry is named | the loader back to a comprehension | L1, L2 |
| 14 | every one, not the first | the loop breaks at the first failure | L1 (one member instead of two) |
| 15 | the fallback is reported by section | its `ValidationError` no longer wrapped | L4 |
| 16 | limits persist | `_entry_to_section` without the three keys | A3, A4; and A5 with six existing cases of the API file whose create-then-reload flows break when the persisted section lacks the fields |
| 17 | create passes them | `create_entry` without the three arguments | A3; and every existing case that creates an entry — A4, A5 and nine others |
| 18 | a violation is a 422 | `create_entry` without the `ValidationError` mapping | A2 |
| 19 | update passes them | `update_entry` ignoring the three request fields | A4, A5 |
| 20 | the merged entry is re-validated | `update_entry` building it with `model_construct` (no validation) | A5; and A4 with three existing update cases — the unvalidated entry keeps uncoerced field types |
| 21 | the intimate channel reports missing limits | `missing_env_keys` without the three | I1 |
| 22 | and passes them | `build_intimate_entry` with fixed, self-consistent numbers (4096 / 3072 / 1024) | I2, I3 — with the configuration's values no longer flowing in, an inconsistent triple no longer raises |
| 23 | an inconsistent triple is `CONFIG_INVALID` | the conversion removed | I3 |
| 24 | the back-fill sees the fallback chain | `find_entries_missing_limits` skipping `multimodal_fallback` | W1 |
| 25 | a backup is kept | the copy to `.bak` removed | W2 |
| 26 | non-interactive fails loud | the `non_interactive` branch returning `ok=True` | W4, W9 |
| 27 | dry-run writes nothing | `dry_run` ignored | W5 |
| 28 | a non-integer is re-asked | the attempt limit 3 → 1 (no re-ask) | W6, W7 — both count the prompts |
| 29 | the completed entry is validated | the validation of the completed entry removed | W7 |
| 30 | the wizard runs the back-fill | the call removed from `run_wizard` | W8, W9 |
| 31 | the example carries limits | `default_models()` without the three keys | X1; the two regeneration comparisons (`test_generated_trio_matches_committed_files`, `test_generated_trio_idempotent`) as collateral — X2 reads the committed file and does not see the function |
| 32 | the renderer writes them | `_model_entry_lines` without the three lines | the trio case of `test_config_examples_generation.py` |
| 33 | the form requires the three | the required rule removed | the first frontend case |
| 34 | the embed rule | the O = 0 rule removed | the third frontend case |
| 35 | the sum | the I + O ≤ C rule removed | the fourth frontend case |
| 36 | the inputs exist | the three inputs removed from the dialog | the seventh frontend case |
| 37 | the request carries them | `formToCreateRequest` without the three | the sixth and the eighth frontend cases |

### §3.4 Observed (main agent, tree of the delivery after review; local executors, every row restored byte-identical)

Backend — nineteen files, 382 cases on the unmutated tree; "red" is the set that failed, which must equal the row's must-fail set plus its explained collateral.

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

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 382 passed; frontend 36 passed |
| Repo gates | from the repository root: `TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run gates` (after the assertion baseline refresh; the task exists at the root only — `backend/` has the individual gates) | exit 0 |
| Static | `cd backend && pixi run lint`; `pixi run typecheck`; `cd frontend && pixi run lint` | clean |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0 |
| Red probe | `cd backend && pixi run red-probe --symbol packages.harness.config.wizard_limits:back_fill_model_limits` | RED through assertion failures |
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

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new backend case is `async def`; no sleep; every wait bounded.
- **1.5 / 15.x**: Google-style Chinese docstrings on the backend, the file's own comment style on the frontend; no metadata in comments (no date, no slice or ledger identifier such as T39, no review reference); read the whole docstring or comment block before editing it; no mechanical replacement.
- Do **not** run `assertion_freeze.py`, `coverage-gates`, `verify-slice`, `gates`, `red-probe`, `docs-truth`, `doc-counts`, or any gate — the main agent does that.
- Create exactly one file: `backend/src/packages/harness/config/wizard_limits.py`.
- **Whitelist (edit only these)**: `backend/src/packages/harness/config/model_entry.py`, `loader.py`, `registry_admin.py`, `registry_admin_dtos.py`, `wizard.py`, `wizard_limits.py` (new), `models.py` (`LlmConfig.default_models()` and the two docstring examples only), `backend/src/packages/harness/llm/intimate_models.py`, `backend/src/packages/harness/llm/intimate_router.py`, `backend/src/app/api/models.py` (docstrings only), `backend/src/conftest.py` (three hard overrides), `backend/red_manifest.toml` (one probe entry), `scripts/generate_examples_yaml.py`, `scripts/generate_examples_env.py` (the section title only), the generated `backend/config.example.yaml`, `backend/.env.example`, `frontend/src/test/contract/dtoSchemas.json` (through the two generator commands), the nineteen backend test files of §3.1, `frontend/src/types/model-registry.ts`, `frontend/src/pages/models/modelsFormModel.ts` and its test, `frontend/src/pages/models/ModelEntryDialog.tsx` and its test, the three frontend fixtures that build a masked entry or a create request (`frontend/src/test/server.ts`, `frontend/src/api/models.test.ts`, `frontend/src/hooks/useModelsApi.test.ts` — added by the main agent at review, see §7), `docs/backend/config.md`, `README.md`.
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

Recorded when they happen.
