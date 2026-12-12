# T49–T54 — config entry parity: one entry rule for both sections, binding targets that bind, one question per entry object, a wizard that judges before it writes

## Summary (12 lines)

1. Scope: ledger T49–T54 (all P3; found in the reviews of T47, reproduced and registered by the main agent). Five defects in `backend/src/packages/harness/config/` and one stale sentence about the pools.
2. No new decision by the owner: the rows were registered with the fix method left to this slice; the fixes below follow the registered directions (「与回退链两级同口径」「按对象身份去重」「裁决提到写任何文件之前」「改准 docstring」; for the binding target the row offers stripping or refusing, and this book strips).
3. T49 / T52 — `parse_model_entry` stringifies raw values before the model sees them: `base_url: null` becomes the string `"None"`, `model: 7` becomes `"7"`, `api_key_env: null` becomes a declared variable named `"None"` that receives the runtime fallback key — all accepted by the loader, while the same shapes on a fallback level are refused. **Fix:** `parse_model_entry` hands the raw values to pydantic, which refuses every non-string shape (`string_type`) for both sections alike.
4. The same constructor coerced three more fields (`provider` with `str()`, `concurrency` with `int()`, `multimodal` with `bool()`): `concurrency: 2.5` became 2, `concurrency: "abc"` and `concurrency: "8.0"` escaped as bare `ValueError`s, `multimodal: "false"` became `True`. Same root cause, same fix — the raw value goes to the model, which reads `concurrency` as an integer and `multimodal` as a boolean by its own rules (measured in §0.2).
5. T54 — the container compares a stripped entry name with an unstripped binding target, so `chat: " dup "` is accepted, never binds, and raises nothing. **Fix:** `LlmConfig` itself strips a string binding target in a field validator (the function `binding_target`), so every path that builds a container gets the same form, and a non-string target is refused there instead of being stringified.
6. T50 — a YAML alias that repeats a gap entry is asked twice and probed twice. **Fix:** `_collect_gap_pairs` keeps the first occurrence of each entry object.
7. T51 — a real run writes `.env` and `extensions_config.json` before the back-fill's verdict, so an abort leaves them written. **Fix:** the three files are planned first (the overwrite question included), the content that will stay on disk as `config.yaml` is judged before anything is written, and only then are the files written.
8. The judgement is one function — `judge_back_fill` — used by the wizard before writing and by `back_fill_model_limits`; as a consequence `--dry-run` and the non-interactive mode now also refuse a gap entry the back-fill cannot fix (they returned the gap list first). A gap entry whose `max_output_tokens` is already set is judged once more in place, as it will stand after the fill — the back-fill only asks for missing keys, so its present numbers are final.
9. T53 — three places say the LLM gateway builds a client per entry; it takes the pool manager's client. **Fix:** the sentences are corrected.
10. Tests: backend only. The wizard tests run the real `run_wizard` with redirected paths; the loader tests the real `parse_llm_config_section`. No case makes a real call.
11. Out of this slice: `roles` coercion in `parse_model_entry` (it already refuses, naming the offending value); the loader's rejection message hint 「常见原因：能力字段缺失或不一致」; `T55` / `T56` (slice 20).
12. Commits as landed: ledger first (`6930eff`, which also records T48's merge point), then this book (`d266bb9`), the implementation (parsing `8b9539a`, then the wizard `f1b1474`), one case strengthened (`4536ad9`), the first record (`3044813`), the README note (`f06462c`, `be1af93`); then the first review round's fixes (`4e35837`, `bf61fa1`, `b31205a`), the second round's (`3ae51cb`), the third round's (`07a5721`, `0456e2d`), and from the fourth round on the review records, which change the book only (`6d5ecc9`, `12de6fa`, `8ae35f2`, `34d89cf`, and those that follow); the LEDGER slice record last.

## §0 Background and measured data

### §0.1 What is wrong today

**Two entry rules for one entry.** Under `models`, `parse_model_entry` turns every raw value into a string before `LlmModelEntry` validates it; under `multimodal_fallback` the loader calls `LlmModelEntry.model_validate` on the raw mapping. So `base_url: null` is `"None"` in one section and a rejection in the other, and `api_key_env: null` is a declared variable that silently resolves to the global fallback key.

**A binding that binds nothing.** Entry names are stripped by the entry model; a binding target is not. `role_bindings: {chat: " gen "}` passes the container's zero-output rule (the padded target matches no name), is logged by the resolver as 「指向不存在的条目名」, and never binds.

**A wizard that writes before it judges.** In a real run `write_config_files` writes `.env` unconditionally and the two managed files through the overwrite channel, and only then does `back_fill_model_limits` run. A fault outside the gap entries, or a gap entry no number can fix, stops the wizard after those files were written.

**An alias asked twice.** `yaml.safe_load` resolves an alias to the same dict object; `_collect_gap_pairs` yields it once per position, so the operator answers the same three questions twice and the endpoint is probed twice.

### §0.2 Measured facts (main agent; tree `6930eff`; probes under `/tmp/opencode/t49-probe/`)

**`parse_model_entry` (`model_entry.py:198-276`).**
- The five string fields are coerced at 262-266: `name=str(raw.get("name", ""))`, the same for `provider` (default `openai_compatible`), `base_url`, `api_key_env`, `model`. The docstring states it (203-205): 「值统一字符串化后交由模型校验」.
- `concurrency = int(concurrency_raw) if concurrency_raw is not None else None` (252); `multimodal=bool(raw.get("multimodal", False))` (274); `roles = [str(role) for role in roles_raw]` (238).
- Through it today: `base_url: 5` with `model: 7` → accepted as `'5'` / `'7'`; `api_key_env: None` → `'None'`; `provider: None` → `'None'`; `concurrency: "8"` → 8, `2.5` → 2, `True` → 1, `"abc"` → a bare `ValueError` (`invalid literal for int() with base 10: 'abc'`) that is neither `BusinessException` nor `ValidationError`; `multimodal: "false"` → `True`, `"no"` → `True`, `1` → `True`, `None` → `False`.
- pydantic 2.14.3 with the raw value: every non-string shape on a `str` field is refused with `string_type` — `5`, `True`, a list, `None` (probe on `base_url`, `model`, `api_key_env`, `provider`, `name`); `concurrency: "8"` → 8, `"8.0"` → 8, `2.0` → 2 (whole floats and their strings read as integers), `2.5` → `int_from_float`, `"abc"` → `int_parsing`, `[]` → `int_type`, `True` → 1; `multimodal: "false"` → `False`, `"no"` → `False`, `"off"` → `False`, `0` → `False`, `1` → `True`, `2` → `bool_parsing`, `"maybe"` → `bool_parsing`, `None` / `[]` / `{}` → `bool_type` (probes `probe_design.py`, `probe_round1.py`). A `dict[str, str]` field refuses a non-string key and a non-string value with `string_type`.
- `LlmModelEntry._strip_non_empty` (123-140) strips and emptiness-checks `name` / `base_url` / `model`; `api_key_env` is `str = ""` with no validator (108); there is no URL-format check on the entry model.
- The fallback levels: `MultimodalFallbackConfig.model_validate(raw_fallback)` (`loader.py:418-433`), no coercion — `base_url: null` there is `('base_url',), 'string_type'` today.
- Call sites in `backend/src`: `loader.py:389` and `wizard_limits.py:288` (`_validate_entry`, which dispatches `models` to `parse_model_entry` and the fallback levels to `model_validate`). The admin API builds entries through its DTOs, a third normalisation (strip + http(s) scheme, `registry_admin_dtos.py:107-153`), and never calls `parse_model_entry`.
- Consumers of a parsed entry's fields: `resolve_entry_api_key` (`llm_wire.py:40-61`; a truthy junk name is looked up as an environment variable, unset → the fallback key), the gateway's wire build (`gateway.py:772-773`), the pool key (`llm_pool.py:63`, `base_url.rstrip("/")`), the admin registry's serialization and masked views (`registry_admin.py:131-157`, `259-283`) — none re-normalises.
- No template, example, script, document or test in the repository carries `base_url: null`, `api_key_env: null`, `multimodal: null`, a quoted boolean or a quoted `concurrency` (grep over `backend/config.example.yaml`, `backend/src/tests`, `scripts/`, `docs/`): nothing in the repository relies on the coerced shapes.

**Binding targets.**
- `loader.py:416`: `bindings = {str(key): str(value) for key, value in raw_bindings.items()}` — no strip. Keys are checked against the role set (`models.py:1925-1931`: an unknown role key is rejected, so a padded key fails loudly today).
- The container's zero-output rule (`models.py:1934-1943`) builds its map from stripped `entry.name` and looks the raw target up; the resolver (`model_resolver.py:112-133`) indexes stripped names and looks the raw target up, warning 「显式角色绑定指向不存在的条目名，按未绑定处理」; the admin registry compares exactly (`registry_admin.py:340-351`) and passes `current.role_bindings` — the loader's output — into its container build (`444`, `518`), so a strip at the loader reaches it.
- The wizard's outside judgement compares a stripped name with the raw target and says so (`wizard_limits.py:396-399`, `437-449`).
- Probe: `binding chat -> ' gen '` is accepted by the container and the padded target resolves to nothing explicit (the role falls back to the entry's declared role, or to none); `chat: " dup "` on a zero-output entry is accepted, where `chat: "dup"` is refused.
- `test_config_loader.py:220-255` pins `config.role_bindings == {"chat_night": "missing-night"}` verbatim (no padding — unchanged by this slice).

**The alias.** Probe: the same dict twice under `models`, and once under `models` and once under `multimodal_fallback.local` — six prompts, two probe targets, one write. `_iter_candidate_entries` (`wizard_limits.py:163-189`) and `_collect_gap_pairs` (192-211) never look at identity; `_fault_outside_gaps` already removes by identity and tolerates the duplicate.

**The wizard's order (`wizard.py:349-516`, `wizard_generators.py:196-299`).**
- A real run: confirm gate (493-495) → `_refuse_blank_env_names` (499) → `write_config_files` (501) → `back_fill_model_limits` (506-511) → on `ok=False`, `_print_error` and `sys.exit(1)` (512-514). `write_config_files` writes `.env` unconditionally (295) and `config.yaml` / `extensions_config.json` through `_write_managed_file` (196-229: absent or identical → written; different → warning, the confirmation channel, written only when approved).
- A dry run judges the on-disk file first (474-482) and writes nothing.
- `back_fill_model_limits` refuses before any question when: the file cannot be parsed (721-728), the `llm` section is not a mapping (736-740), a file without gaps is refused by the loader (745-754), a fault lies outside the gap entries (771-777), or a gap entry cannot be fixed (801-804). The last check runs after the dry-run and non-interactive returns (779-796), so those two modes never reach it.
- `test_run_wizard_exits_when_the_back_fill_fails` (`test_config_wizard.py:3418-3443`) runs the non-interactive mode over a preserved file with fixable gaps and asserts `.env` is written before exit 1 — the non-interactive gap-list exit, which this slice keeps; it does not pin the defect.
- `write_config_files` is called directly by seven cases (`test_config_wizard.py:301-444`); `_redirect_wizard_files` (3341-3368) points the three templates and the three outputs at a temporary directory; its `config.yaml` template has no `llm` section.
- The real `config.example.yaml` carries complete entries, so a first run's generated file has no gaps.
- Baseline: `cd backend && pixi run pytest src/tests/unit/test_config_model_entry.py src/tests/unit/test_config_loader.py src/tests/unit/test_config_wizard.py src/tests/unit/test_models_api.py src/tests/unit/test_config_model_resolver.py src/tests/unit/test_pools_manager.py -q --asyncio-mode=auto -p no:cacheprovider` → 264 passed.

**The stale sentence.** `pools/http_pool.py:8-9` (module docstring) 「LLM 端点专用连接隔离由 LLM 网关按模型条目自建 client 承担（带 per-entry 超时）」; the same in `docs/backend/pools.md:62` and in a comment at `pools/manager.py:123`. The gateway builds `LlmHttpClient(wire, self._require_pool_manager().get_http_client(), request_timeout_seconds=…)` per call (`gateway.py:775-784`); the entry-level isolation is the entry pool (`manager.py:126`), and `docs/backend/llm.md:706` already says the registry has no per-entry timeout field.

### §0.3 Out of this slice

- `roles: [str(role) …]`: a non-string role is refused today with the offending value in `details["invalid_roles"]`.
- The loader's rejection message hint 「常见原因：能力字段缺失或不一致」, shown for any entry failure.
- `T55` (the URL validator echoes the rejected value) and `T56` (the toast box has no maximum width).

## §1 Design decisions

### §1.1 One entry rule for both sections (`model_entry.py`)

- `parse_model_entry` no longer coerces: `name`, `provider`, `base_url`, `api_key_env` and `model` are passed to `LlmModelEntry` as they came; so are `concurrency` and `multimodal`. pydantic's own validation decides — a non-string shape on a string field is `string_type`, exactly as on a fallback level.
- The structure guards stay (non-mapping, `roles` not a list, unknown roles → `CONFIG_INVALID`), and so does the `roles` coercion: an unknown role is already refused with its value in `details["invalid_roles"]`.
- The docstring's rule list says what the function does now: values are handed to the model as they came. The five string fields refuse every non-string shape; `concurrency` is read as an integer (an integer, a whole float and a numeric string become `int`; a fraction, a non-numeric text and a list are refused); `multimodal` is read as a boolean (`true` / `false` and their common spellings, `0` / `1` are accepted; `null`, any other string, other numbers and lists are refused).
- **Why not a stricter mode or a new validator:** the entry model already refuses these shapes — the fallback levels prove it every time a file loads. The only difference between the two sections was the coercion in front of the model.
- **What changes for a running deployment:** a `config.yaml` with `api_key_env: null` runs today on the fallback key by accident and will be refused at startup after this slice, with `entries[0].reason` naming `api_key_env`. The same for a null, numeric, boolean or list shape of `name` / `base_url` / `model` / `provider`, for `multimodal: null` and for `concurrency: 2.5` (today 2). One change does not fail: `multimodal: "false"` was read as `True` and is now `False` (and `concurrency: "8.0"`, which escaped as a bare `ValueError`, is now 8 — a shape no running deployment carried). Nothing in the repository has such a value; the README's upgrade note says so.
- **A number that is meant as text** (a model id like `1.5`) is quoted in YAML from now on; unquoted it is a float and is refused.

### §1.2 A binding target is compared like a name (`model_entry.py`, `models.py`, `loader.py`, `wizard_limits.py`)

- `binding_target(value: str) -> str` in `model_entry.py`: `value.strip()` — the same surrounding-whitespace rule the entry model applies to a name. It takes a string only; nothing turns a non-string into one. Exported.
- `LlmConfig` strips its binding targets itself, in a field validator on `role_bindings` that applies `binding_target` to every string value and leaves every other value for the field's own validation, which refuses it with `string_type`. So every path that builds a container — the loader, the admin registry's container build, a test — gets the same form, and the zero-output rule cannot be bypassed by a padded target. (The first implementation stripped in the loader only; the first review round showed that its `str(value)` turned `chat: null` into a target named `"None"` and that a container built directly kept its padding — §7.)
- The loader hands the raw mapping to the container; it no longer stringifies keys or targets. A non-string key or target is refused by the field validation, at `role_bindings.<role>`.
- The wizard's outside judgement compares through the same function, and only for strings: a non-string name or target takes no part in the comparison and is left for the container to refuse (`wizard_limits.py::_fault_outside_gaps`).
- Everything downstream reads the container's output: the zero-output rule, the resolver, the admin registry's container build and its delete guard. A padded target on a zero-output entry is refused at load; a padded target on a normal entry binds; the admin delete guard sees it.
- **Why strip and not refuse:** a name with surrounding whitespace is read as the name; a target is a name. Refusing would turn a formatting slip into a startup failure where the meaning is not in doubt.
- A target that is empty after the strip stays what it is today: unbound.

### §1.3 One question per entry object (`wizard_limits.py`)

- `_collect_gap_pairs` keeps a set of the `id()` of the entry objects it has already collected and skips a repeat. Discovery order decides which occurrence is kept — `models` first, then the fallback levels — so the kept pair carries the first section's label and rule.
- The write fills the one object, and `yaml.safe_dump` renders it in both positions.
- **What the first-occurrence rule leaves:** a dict that is both a `models` member and a fallback level is validated during the questions by the `models` rule only. When its `max_output_tokens` is already set, the in-place judgement of §1.4 still sees it at its fallback position and refuses what the fallback rule refuses; when the output is missing and the operator types 0 for it, the fallback rule is decided by the final whole-section judgement, after the questions — `.env` and `extensions_config.json` are written by then, `config.yaml` is not. Recorded in §5.

### §1.4 The wizard judges before it writes (`wizard_limits.py`, `loader.py`, `wizard_generators.py`, `wizard.py`)

- `parse_config_text(text, *, source) -> dict[str, object]` in `loader.py`: the parsing half of `load_config_structures`, which becomes `read_text` plus this function. Pure, same exceptions.
- `judge_back_fill(data, *, config_path) -> BackFillReport` in `wizard_limits.py`: the read-only verdict — every reason a real run aborts before its first question, and nothing else. In order: the `llm` section is a mapping; the gap pairs; with no gaps, the whole section through the loader; a fault outside the gap entries; a gap entry no number can fix. `ok=True` with the gaps when the questions may begin, `ok=True` with no gaps when there is nothing to ask. No endpoint, no prompt, no write, no mode. **Its refusal messages do not name the source:** the judged `config.yaml` is the file on disk or the text about to be written — the loader's reason carries the path, and an unparseable text is named by `judge_back_fill_text`'s label. The three messages of the verdict lost the word 「既有」 they carried (the non-mapping `llm` section, the no-gap refusal, the fault outside the gaps). A private body returns the verdict together with the gap pairs, so the back-fill's question loop collects the pairs once. After the pre-check, **a gap entry whose `max_output_tokens` is already set is judged once more in place**: the back-fill only asks for missing keys, so its present numbers are final — the entry is filled (a missing input with 1, a missing context with a large number, so that the sum rule never fails on a placeholder) and kept in the copy at every position it occupies, with the bindings that name it, and the loader judges that. It refuses a zero-output entry that sits under a fallback level or is bound to a generating role, a zero-output entry with a generating role of its own or with a larger `default_params.max_tokens`, and present numbers no fill can reconcile (a context length smaller than the present output). The pre-check itself also refuses a failure on a capability field that is not missing — the back-fill never asks for it.
- `judge_back_fill_text(content, *, config_path, label) -> BackFillReport`: `parse_config_text` then `judge_back_fill`; a text that cannot be parsed is `ok=False` with 「{label} config.yaml 无法解析：…」.
- `judge_back_fill_file(config_path) -> BackFillReport`: the file on disk read through the loader, then `judge_back_fill`; a file that cannot be read or parsed is `ok=False` with 「既有 config.yaml 无法解析：…」. The wizard uses it when the overwrite was declined; before, a `config.yaml` that was not valid UTF-8 raised `UnicodeDecodeError` out of a real run while the dry run refused it cleanly (§7).
- `back_fill_model_limits` loads, calls the verdict, returns it when it is a refusal or there are no gaps, then keeps its two mode returns and its questions as they are. **The order changes for two modes:** the dry-run and the non-interactive return now come after the unfixable-entry check, so a gap entry no number can fix stops them too — the same verdict in all three modes, which is what the dry run promises. (The no-gap refusal had no prefix in the dry run; its wording is now the same in every mode.)
- `wizard_dtos.py` carries the `ConfigFilePlan` model (`env_content`, `config_content`, `extensions_content`, `write_config`, `write_extensions`) — the unit file of the wizard's models; the first implementation left it in the logic module (`wizard_generators.py`, §7). `wizard_generators.py`: `_render_config_files(values, …) -> dict[str, str]` (private, pure — the three contents in the shape `write_config_files` has always returned); `plan_config_files(values, *, confirm_overwrite, …templates, config_output, extensions_output) -> ConfigFilePlan` (renders, then decides the two managed files through `_confirm_managed_overwrite` — the decision step `_write_managed_file` used to carry: absent or identical → written; different, or unreadable (no permission, not UTF-8) and therefore not comparable (`_is_absent_or_identical`) → the warning and the question, written only when approved); `apply_config_files(plan, *, env_output, config_output, extensions_output)` (writes `.env`, then the two managed files the plan approved). `write_config_files` keeps its signature and its result: with `dry_run` the render, otherwise plan then apply — the seven cases that call it directly see no difference.
- `run_wizard`, real run: `_refuse_blank_env_names` → `plan_config_files` with the overwrite channel (both managed files are asked about here) → the verdict on the `config.yaml` that will stay on disk (the plan's content through `judge_back_fill_text` when the plan writes it, otherwise the existing file through `judge_back_fill_file`) → on `ok=False`, the error and `sys.exit(1)` with nothing written → `apply_config_files` → `back_fill_model_limits` as today, which repeats the same verdict on the identical text and then asks.
- **Why the plan comes before the verdict:** which `config.yaml` stays on disk is decided by the overwrite question, so the question has to be asked before the content can be judged. With the plan in hand the judgement sees exactly the bytes the real back-fill will read.
- **Why the real back-fill still repeats the verdict:** it reads the file, not the plan; the two cannot disagree in one process, and the repetition costs nothing.
- **The non-interactive exit on a file with fixable gaps stays after the writes:** gaps that questions can fix are not a refusal — the file is written, then the non-interactive back-fill exits 1 with the gap list, as today.

### §1.5 The stale sentence (`http_pool.py`, `manager.py`, `pools.md`)

The three places say what the gateway does: it builds an `LlmHttpClient` per call on the pool manager's shared client, with the global request timeout; the per-entry isolation is the entry pool's semaphore and breaker.

### §1.6 Documents

- `docs/backend/config.md`: the entry field table gains a paragraph on shapes — what each field refuses and what it reads, as §1.1, the same under `models` and under the fallback levels; a number meant as text is quoted. The loader API table lists `parse_config_text`. The role resolution chain says a binding target is stripped by the container and that a non-string target is refused. The wizard's 主流程 line and the back-fill section say the real run plans, judges and only then writes; what the verdict checks (the pre-check and the in-place judgement); that both overwrite questions precede the verdict; that an unreadable managed file goes through the confirmation; and which aborts come before a write and which after.
- `docs/backend/pools.md:62`: the corrected sentence.
- `README.md`, the 「升级注意」 paragraphs: the real run judges before it writes, and the two modes that read no stdin refuse an unfixable entry too; the upgrade note names every startup refusal the slice introduces, and the two changes that do not fail (`multimodal: "false"` is now `False`; a padded binding target now binds).
- The docstrings of `parse_model_entry`, `run_wizard` (steps 5 to 7), the wizard module docstring, `back_fill_model_limits`, `_collect_gap_pairs`, `_fault_outside_gaps`; the dry-run descriptions in `run_wizard` and `back_fill_model_limits`; the comment at `manager.py:123`.

## §2 Implementation checklist

### §2.1 Parsing (first implementer). `backend/src/packages/harness/config/model_entry.py`, `config/loader.py` (the binding line, `parse_config_text`, `load_config_structures`), `config/wizard_limits.py` (only the target comparison inside `_fault_outside_gaps` and its docstring), `pools/http_pool.py`, `pools/manager.py`; tests `backend/src/tests/unit/test_config_model_entry.py`, `test_config_loader.py`, `test_models_api.py`; `test_config_wizard.py` (W15 only); `docs/backend/config.md` (the field table and the role resolution chain), `docs/backend/pools.md`, `README.md`.

### §2.2 The wizard (second implementer, after the first is verified). `config/wizard_limits.py`, `config/loader.py` (`parse_config_text` if the first implementer left it), `config/wizard_generators.py`, `config/wizard.py`; tests `test_config_wizard.py`; `docs/backend/config.md` (the back-fill section); `backend/red_manifest.toml` (one `[[probes]]` for each new public function — `binding_target`, `parse_config_text`, `judge_back_fill`, `judge_back_fill_text`, `judge_back_fill_file`, `plan_config_files`, `apply_config_files` — naming only the cases the one-shot probe turns red).

### §2.3 Out of the whitelist of the implementers: `config/models.py`, `config/registry_admin*.py`, `config/model_resolver.py`, `config/llm_wire.py`, `llm/*`, the admin API, `frontend/`, `scripts/`, the loader's rejection messages.

### §2.4 The review-fix round (main agent; §7). `config/models.py` (the `role_bindings` validator), `config/model_entry.py`, `config/loader.py`, `config/wizard_limits.py`, `config/wizard_generators.py`, `config/wizard_dtos.py`, `config/wizard.py`, `pools/http_pool.py`; the three unit files; `backend/red_manifest.toml`; `docs/backend/config.md`, `README.md`. The first review round showed that the strip of a binding target belongs on the container (§1.2), so the round took `config/models.py`, which §2.3 had closed to the implementers, for that one validator.

## §3 Tests

### §3.1 Targeted command

Backend (in `backend/`): `pixi run pytest src/tests/unit/test_config_model_entry.py src/tests/unit/test_config_loader.py src/tests/unit/test_config_wizard.py src/tests/unit/test_models_api.py src/tests/unit/test_config_model_resolver.py src/tests/unit/test_pools_manager.py -q --asyncio-mode=auto -p no:cacheprovider` - 264 passed before the slice, 334 after it. Static: `pixi run lint && pixi run typecheck`.

### §3.2 Cases

**`test_config_model_entry.py`**

| Case | Arrangement | Expected |
|---|---|---|
| E1 (new) `test_parse_model_entry_refuses_a_non_string_base_url_or_model` (parametrized: `base_url-none`, `base_url-number`, `base_url-bool`, `base_url-list`, `model-number`) | a complete entry with the field replaced | `ValidationError` with exactly one error, `loc == (field,)`, `type == "string_type"` |
| E2 (new) `test_parse_model_entry_refuses_a_non_string_api_key_env` (parametrized: `none`, `number`, `bool`, `list`) | — | one error, `loc == ("api_key_env",)`, `type == "string_type"` |
| E3 (new) `test_parse_model_entry_refuses_a_null_provider` | `provider: None` | one error, `loc == ("provider",)`, `type == "string_type"` |
| E16 (new, review-fix round) `test_parse_model_entry_refuses_a_non_string_name` (parametrized: `none`, `number`, `bool`, `list`) | — | one error, `loc == ("name",)`, `type == "string_type"` |
| E4 (new; extended in the review-fix round) `test_parse_model_entry_hands_concurrency_and_multimodal_to_the_model` (parametrized, fourteen instances) | `concurrency`: `"8"` → 8, `"8.0"` → 8, `2.0` → 2, `2.5` → `int_from_float`, `"abc"` → `int_parsing`, `[]` → `int_type`; `multimodal`: `"false"` → `False`, `"no"` → `False`, `"off"` → `False`, `0` → `False`, `"maybe"` → `bool_parsing`, `2` → `bool_parsing`, `None` → `bool_type`, `1` → `True` | the value, or one error with that `type` at that `loc` |
| E5 (existing) `test_parse_model_entry_strips_whitespace` | — | unchanged: real strings are still stripped |
| E12 (new, review-fix round) `test_the_container_strips_binding_targets_itself` | `LlmConfig` built directly with `role_bindings={"chat": " gen "}`, then with a zero-output entry and `{"chat": " emb0 "}` | the target comes out stripped; the zero-output rule fires and its message carries `[('chat', 'emb0')]` |
| E13 (new, review-fix round) `test_the_container_refuses_a_non_string_binding_target` (parametrized: `null`, `number`, `list`) | `LlmConfig` built directly with the non-string target | one error, `loc == ("role_bindings", "chat")`, `type == "string_type"` |

**`test_config_loader.py`**

| Case | Arrangement | Expected |
|---|---|---|
| E6 (new) `test_both_sections_refuse_a_null_base_url` | `base_url: null` on a `models` entry; then on a fallback level | `CONFIG_INVALID`; from `models`: `details["entries"] == [{"name": "probe", "index": 0, "reason": <names base_url>}]`; from the fallback level: `details["multimodal_fallback"]["reason"]` names `base_url` |
| E7 (new) `test_the_loader_refuses_a_null_api_key_env_on_a_models_entry` | `api_key_env: null` | `details["entries"][0]["reason"]` names `api_key_env` |
| E8 (new) `test_a_padded_binding_target_binds_like_the_entry_name` | two entries with no declared roles; `role_bindings: {chat: " b "}` | `config.role_bindings == {"chat": "b"}`; the global resolver resolves `chat` to the entry named `b` |
| E9 (new) `test_a_padded_binding_to_a_zero_output_entry_is_refused` | a zero-output embed-only entry; `role_bindings: {chat: " dup "}` | `CONFIG_INVALID`; `details["reason"]` carries `('chat', 'dup')` — the container strips the target before its zero-output rule sees it |
| E11 (new, review-fix round) `test_the_loader_refuses_a_non_string_binding_target` (parametrized: `null`, `number`, `list`) | `role_bindings: {chat: <non-string>}` | `CONFIG_INVALID`; `details["reason"]` carries `role_bindings.chat` |

**`test_models_api.py`**

| Case | Arrangement | Expected |
|---|---|---|
| E10 (new) `test_the_delete_guard_sees_a_padded_binding` | a config with a complete entry `aux` and `role_bindings: {chat_night: " aux "}`; `delete_entry("aux")` | `CONFLICT`; `details["bound_roles"] == ["chat_night"]` |

**`test_config_wizard.py`**

| Case | Arrangement | Expected |
|---|---|---|
| W1 (new) `test_the_gap_pairs_are_collected_once_per_entry_object` | the same dict twice under `models` through a YAML anchor | three prompts; one probe target; written; the rendered file has the numbers in both positions |
| W2 (new) `test_an_alias_across_models_and_a_fallback_level_is_asked_once` | one dict under `models` and under `multimodal_fallback.local` | three prompts; one probe target; written |
| W3 (new) `test_find_entries_missing_limits_lists_an_aliased_entry_once` | — | one gap |
| W4 (new) `test_judge_back_fill_refuses_a_fault_outside_the_gap_entries` | `models: [gap, over]` (`over` breaks the sum rule) | `ok=False`, `gaps` has the one gap, the message carries `("over", "#1")` |
| W5 (new) `test_judge_back_fill_refuses_an_unfixable_entry` | a gap entry without a name | `ok=False`; the message carries `<未命名条目>` |
| W6 (new) `test_judge_back_fill_accepts_a_file_that_may_be_asked_about` | one fixable gap | `ok=True`, `gaps` has it, `written=False` |
| W7 (new) `test_dry_run_and_non_interactive_refuse_an_unfixable_entry` (parametrized: `dry-run`, `non-interactive`) | a nameless gap entry; a counting probe and a recording reader; the interactive refusal of the same file taken as the reference | `ok=False`; the message equals the reference's, and the reference names its gap; the probe and the reader never called; the bytes unchanged |
| W8 (new) `test_run_wizard_writes_nothing_when_the_back_fill_would_abort` | a preserved `config.yaml` with a gap entry and a non-mapping member; the overwrite declined; a real run with injected answers | `SystemExit(1)`; no `.env`; `config.yaml` byte-identical; no `extensions_config.json` |
| W9 (new) `test_run_wizard_writes_nothing_when_a_gap_entry_is_unfixable` | a preserved file with a nameless gap entry; a real run | `SystemExit(1)`; nothing written |
| W10 (new; strengthened in the review-fix round) `test_run_wizard_judges_the_generated_config_before_writing_it` | no existing `config.yaml`; the `config.yaml` template carries a non-mapping member | `SystemExit(1)`; nothing written; the refusal names the template's own fault (`index=0` in the output), not the absence of a file |
| W11 (new) `test_run_wizard_judges_the_generated_config_when_the_overwrite_is_approved` | a valid existing `config.yaml` that differs from a faulty template; `confirm_overwrite` approved | `SystemExit(1)`; nothing written; the existing file byte-identical |
| W12 (new) `test_plan_config_files_decides_before_writing` | an existing `config.yaml` different from the template; a declining channel, then an approving one | `write_config` `False`, then `True`; nothing on disk until `apply_config_files` |
| W13 (new) `test_apply_config_files_writes_the_planned_files` | a plan with `write_config=False`, `write_extensions=True` | `.env` and `extensions_config.json` written, `config.yaml` untouched |
| W14 (new) `test_judge_back_fill_text_names_the_source_of_an_unparseable_text` | `llm: [unclosed` with the label `待写入的` | `ok=False`; the message starts with `待写入的 config.yaml 无法解析` |
| W15A (new; one half of the case the first implementer wrote as a boolean-flag pair) `test_back_fill_refuses_a_padded_binding_to_a_kept_zero_output_twin` | `[gap "dup" (roles [chat]), complete "dup" (roles [embed], 8192 / 7168 / 0)]` with `role_bindings: {chat: " dup "}` | refused before any question — the last bearer of the name is a kept zero-output entry, so the copy keeps the binding and the container refuses it; the message carries `('chat', 'dup')`; the probe and the reader never called; nothing written |
| W15B (new; the other half) `test_back_fill_fills_a_gap_entry_named_by_a_padded_binding` | the reverse order: `[complete "dup" (zero output), gap "dup" (roles [chat])]` with the same binding | asked (three prompts), one probe target, written — the last bearer is the gap, so the copy re-points the binding, and after the fill the last bearer is the filled entry |
| W16 (new, review-fix round) `test_judge_back_fill_refuses_a_fallback_gap_entry_that_cannot_generate` | a fallback level whose gap entry already carries `max_output_tokens: 0` | `ok=False`; the gap is collected; the message carries `multimodal_fallback` (the registry's own rule) |
| W17 (new, review-fix round) `test_judge_back_fill_refuses_an_aliased_gap_entry_that_cannot_generate_as_a_fallback_level` | one object under `models` and under `multimodal_fallback.local`, with `max_output_tokens: 0` | `ok=False`; the gap is collected once, under `models`; the message carries `multimodal_fallback` |
| W18 (new, review-fix round) `test_judge_back_fill_refuses_a_zero_output_gap_entry_bound_to_a_generating_role` | a `models` gap entry with `max_output_tokens: 0`, `roles: [embed]`, and `role_bindings: {chat: " dup "}` | `ok=False`; the message carries `('chat', 'dup')` |
| W19 (new, review-fix round) `test_judge_back_fill_refuses_a_gap_entry_whose_present_limits_break_a_rule` (parametrized: `zero-output-with-a-generating-role`, `zero-output-under-a-larger-default-max-tokens`, `context-too-small-for-the-present-output`) | a `models` gap entry whose present numbers break a rule of the entry model | `ok=False`; the gap is collected with the stated missing keys; the message names the entry |
| W20 (new, review-fix round) `test_judge_back_fill_still_asks_about_present_limits_a_fill_can_satisfy` (parametrized: `zero-output-embed-only-unbound`, `output-present-context-and-input-missing`, `alias-under-models-and-fallback`) | present numbers that break no rule | `ok=True`; the gap is collected once with the stated missing keys — the in-place judgement does not over-refuse |
| W21 (new, review-fix round) `test_judge_back_fill_refuses_a_present_invalid_limit` | `max_context_length: 0` on a gap entry whose input and output are missing | `ok=False`; the gap is collected; the message names `max_context_length` |
| W22 (new, review-fix round) `test_run_wizard_writes_nothing_when_a_present_limit_makes_the_entry_unfixable` | a preserved file whose fallback level carries the W16 shape; a real run | `SystemExit(1)`; nothing written; the probe never called |
| W23 (new, review-fix round) `test_run_wizard_refuses_cleanly_when_the_existing_config_is_not_utf8` | a preserved `config.yaml` with bytes that are not UTF-8; `--non-interactive`, then `--dry-run` | `SystemExit(1)` both times, no exception; the three files untouched |
| W24 (new, review-fix round) `test_plan_config_files_treats_an_unreadable_file_as_different` | an existing output that is not UTF-8; a declining channel, then an approving one | `write_config` `False`, then `True`; the file untouched; the skip line printed |
| existing `test_run_wizard_exits_when_the_back_fill_fails` | non-interactive, preserved file with fixable gaps | unchanged — `.env` written, exit 1 |
| existing `test_back_fill_aborts_at_once_on_a_gap_entry_that_cannot_be_parsed` (`concurrency-string`, `concurrency-list`) | a gap entry with `concurrency: four` / `[4]` | changed: the abort still comes at once with no question and the bytes unchanged, and its message now carries `concurrency: Input should be a valid integer` — the entry model judges the field — where it carried the bare exception's class name |

**Existing assertions that change.** The two instances of `test_back_fill_aborts_at_once_on_a_gap_entry_that_cannot_be_parsed` (the last row of the table above) asserted the class name of the bare exception the slice removes; they now assert the field-level reason, and their docstring says why. No other existing case changed. Of the slice's own cases, W7 and W10 were strengthened and W15 was split after observation — W7 and W10 in §3.4, W15 in §7.

### §3.3 Mutation matrix

Rows 1–16 were written before the implementation; where the observation disagreed with a cell, the cell was corrected and the correction is recorded in §3.4 (rows 3, 4 and 11 name the instances that really change their reading; rows 6 and 7 follow the strip of the binding target to the container, where the first review round moved it). Rows 17–22 were written with the fixes of that round.

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | a non-string `base_url` / `model` is refused | `str()` back on those two fields | E1, E6 |
| 2 | a non-string `api_key_env` is refused | `str()` back on that field | E2, E7 |
| 3 | `concurrency` is judged by the model | `int()` back | E4 — four of its six `concurrency` instances change their reading (`"8.0"`, `2.5`, `"abc"`, `[]`); `"8"` and `2.0` read the same either way and stay green |
| 4 | `multimodal` is judged by the model | `bool()` back | E4 — six of its eight `multimodal` instances change their reading; `0` and `1` read the same either way and stay green |
| 5 | a non-string `provider` is refused | `str()` back on that field | E3 |
| 6 | a binding target is stripped where the container reads it | the strip removed from the `LlmConfig` validator | E8, E9, E10, E12, W15A, W18 |
| 7 | the wizard compares a target like the container | `str(target)` instead of `binding_target(target)` in `_fault_outside_gaps` | W15B — under the mutation its copy keeps the binding and is refused, where the case expects a successful fill |
| 8 | an entry object is collected once | the skip by identity disabled | W1, W2, W3 |
| 9 | the verdict refuses a fault outside the gap entries | the outside check removed from the verdict | W4, W8 |
| 10 | the verdict refuses an unfixable entry | the pre-check removed from the verdict | W5, W7, W9 |
| 11 | the three modes share the verdict | the two mode returns moved back before the pre-check | W5, W7, W9 |
| 12 | the real run writes only after the verdict | `apply_config_files` called before the verdict | W8, W9, W10, W11, W22, W23 |
| 13 | the verdict sees the `config.yaml` that will stay on disk | the verdict always reads the existing file | W10, W11 |
| 14 | the plan asks before a managed file is overwritten | a decline not honoured: `_confirm_managed_overwrite` returns `True` after the channel declined | W12, W24 |
| 15 | the plan decides what is written | `apply_config_files` writes `config.yaml` regardless | W13 |
| 16 | an unparseable text is a refusal that names its source | the label dropped from the message | W14 |
| 17 | a non-string `name` is refused | `str()` back on that field | E16 |
| 18 | a non-string binding target is refused, not stringified | the loader stringifies keys and targets again | E11 |
| 19 | present numbers are judged as final | the in-place judgement removed from the verdict | W16, W17, W18, W19, W22 |
| 20 | a failure on a capability field that is not missing is final | that clause removed from the pre-check | W21 |
| 21 | an unreadable managed file goes through the confirmation | the comparison raises again | W23, W24 |
| 22 | the declined branch reads through the loader | the raw text read again | W23 |

### §3.4 Observed (main agent; the sandbox executor on the committed tree `07a5721`, re-observed there with the same counts as on `bf61fa1`; first observed on `4536ad9`, before the review-fix round added rows 17–22)

The executor exports the committed tree, applies one mutation at a time and compares the failed set with 「must fail ∪ explained」; the real tree was untouched in every row. Baseline in the sandbox: 334 passed (264 before the slice, 70 new instances).

| Row | Red | Planned cases | Connected cases that went red with them |
|---|---|---|---|
| 1 | 6 | E1 ×5, E6 | — |
| 2 | 5 | E2 ×4, E7 | — |
| 3 | 6 | E4 ×4 (`concurrency-float-string`, `concurrency-fraction`, `concurrency-non-numeric`, `concurrency-list`) | the two instances of `test_back_fill_aborts_at_once_on_a_gap_entry_that_cannot_be_parsed` — the bare exception is back |
| 4 | 6 | E4 ×6 (`multimodal-false-string`, `multimodal-no-string`, `multimodal-off-string`, `multimodal-other-string`, `multimodal-two`, `multimodal-null`) | — |
| 5 | 1 | E3 | — |
| 6 | 6 | E8, E9, E10, E12, W15A, W18 | — |
| 7 | 1 | W15B | — |
| 8 | 5 | W1, W2, W3 | W17 and the `alias-under-models-and-fallback` instance of W20 — the alias is in the gap list twice |
| 9 | 17 | W4, W8 | W15A — the padded binding to the kept zero-output entry, a case of this slice; fourteen that have pinned the outside judgement since T47: the nine instances of `test_back_fill_aborts_before_any_question_on_a_fault_outside_the_gap_entries`; `test_back_fill_dry_run_reports_a_fault_outside_the_gap_entries`; `test_back_fill_non_interactive_reports_a_fault_outside_the_gap_entries`; `test_back_fill_sees_a_fault_in_a_complete_entry_beside_a_gap_entry`; the two of `test_back_fill_reports_file_positions_in_the_outside_fault` — a run that should stop before the first question started asking and probing, or the gap list came in place of the refusal |
| 10 | 18 | W5, W7 ×2, W9 | W21 (its 「并不缺项」 rule lives in the pre-check); the two instances of `test_back_fill_aborts_at_once_on_a_gap_entry_that_cannot_be_parsed`; eleven existing cases that pin the pre-check (eight instances from T39, three from T47): `test_back_fill_aborts_at_once_on_an_unfixable_entry` ×2, `test_back_fill_makes_no_query_for_an_unfixable_entry` ×3, `test_back_fill_aborts_at_once_on_a_gap_entry_with_a_non_limit_fault` ×3, `test_back_fill_refuses_a_fallback_entry_with_an_unknown_role`, `test_back_fill_message_names_the_offending_entry_and_role[pre-check-unknown-role]`, `test_back_fill_refuses_the_whole_file_before_any_question` — among these thirteen, seven instances raised an uncaught `ValidationError` and four a `BusinessException` while the probe targets were being built; the two `default_params` instances passed that step, ran the probe and asked a question, so their assertions that neither happened failed |
| 11 | 5 | W5, W7 ×2, W9 | W21 — the same |
| 12 | 6 | W8, W9, W10, W11, W22, W23 | — |
| 13 | 16 | W10, W11 | the fourteen first-run cases (no `config.yaml` on disk: `test_run_wizard_non_interactive_writes_defaults`, `test_run_wizard_injected_answers_flow_to_output`, `test_run_wizard_injected_bool_answer_normalized`, `test_run_wizard_injected_invalid_bool_falls_back_with_warning`, `test_run_wizard_existing_env_used_as_defaults`, `test_wizard_keeps_the_current_name_when_a_comment_is_typed`, `test_wizard_writes_an_optional_env_name_as_the_service_reads_it`, `test_wizard_says_so_when_a_typed_name_is_discarded`, `test_wizard_says_so_when_a_typed_optional_name_is_discarded`, `test_wizard_writes_an_optional_env_name_from_the_template_as_the_service_reads_it`, `test_wizard_writes_a_decoded_env_name`, `test_wizard_accepts_a_typed_env_name`, `test_wizard_decodes_a_typed_quoted_env_name`, `test_the_wizard_output_constructs_settings`) — under the mutation the file entry reads a missing file and the first run is refused, exit 1, before any write |
| 14 | 14 | W12, W24 | twelve cases of a declined overwrite: W8, W9, W22, W23 (the judged content became the template's, so nothing was refused), `test_write_config_files_overwrite_declined_skips`, `test_write_config_files_overwrite_default_declines_without_channel`, `test_run_wizard_injected_overwrite_default_declines_skips_config`, `test_run_wizard_injected_overwrite_invalid_bool_declines`, `test_run_wizard_non_interactive_never_overwrites_diverged_config`, `test_run_wizard_back_fills_the_preserved_config`, `test_run_wizard_exits_when_the_back_fill_fails`, `test_run_wizard_passes_its_probe_to_the_back_fill` — the preserved file was replaced by the template text |
| 15 | 9 | W13 | the same eight existing declined-overwrite cases — the same reason |
| 16 | 1 | W14 | — |
| 17 | 4 | E16 ×4 | — |
| 18 | 3 | E11 ×3 | — |
| 19 | 7 | W16, W17, W18, W19 ×3, W22 | — (the three controls of W20 stay green) |
| 20 | 1 | W21 | — |
| 21 | 2 | W23, W24 | — |
| 22 | 1 | W23 | — |

**What the matrix found.**
- On the first pass (tree `f1b1474`) the `non-interactive` instance of W7 stayed green under rows 10 and 11: a non-interactive refusal with the gap list carries the same marks as the unfixable refusal (`ok=False`, the gap named, no probe, no prompt). The case now takes the interactive refusal of the same file as its reference and asserts that the message of both modes equals it; both instances have been red under rows 10 and 11 since `4536ad9`.
- Row 3 turned a fourth instance red once E4 pinned the boundary: `concurrency: "8.0"`. `int("8.0")` raises; the model reads 8 — a refusal shape the slice removes, which the first record did not know.
- Row 13 stopped turning W10 red once the declined branch of the verdict reads the file through the loader (a missing file is refused cleanly instead of raising). W10 now also asserts that the refusal names the template's own fault (`index=0`), so it tells 「the template was judged」 from 「no file was there」.
- Row 6 turned W18 red as well as its planned cases: the in-place judgement recognises a padded target only because the container strips it. W18 is a planned case of the row since.

**Gates on `07a5721`.** The targeted command 334 passed; `lint` and `typecheck` clean; `coverage-gates` — 4304 passed in the full suite with coverage, all 24 module groups ≥ 80 %; `red-probe-gate` passes (seven probes for the new public functions, each red through assertion failures); root `gates` exit 0 (comment gates 0 violations, assertion freeze 11758 / 880, prose pins 71, the ratchets unchanged).

**By hand** (a scratch copy of `07a5721` exported with `git archive`, its own environment, the real templates; scripts outside the repository).
- `--non-interactive` over a preserved `config.yaml` with a gap entry and a non-mapping member: 「已跳过覆写（未确认）」, then exit 1 with 「config.yaml 存在缺口条目之外的缺陷（回填无法修复），已中止（未提问、未写盘）」 and the loader's reason (`index=1`); the three files untouched.
- `--dry-run --non-interactive` over a preserved file with a nameless gap entry: exit 1 with the pre-check's own reason, not the gap list; the three files untouched.
- The interactive path over a preserved file whose gap entry is one object in two positions (a YAML anchor), driven with injected answers and the real endpoint probe against a closed loopback port: one probe target (「端点未报告 max_model_len（ConnectError）」), both positions filled with 8192 / 7168 / 1024, the `.bak` left, the other two files written, stdin never touched.
- `--non-interactive` as a first run: exit 0, the three files written, `config.yaml` equal to the template; a dry run over that state: exit 0, no gap reported.
- `--non-interactive` over a preserved file with a fixable gap: exit 1 with the gap list, the other two files written, `config.yaml` preserved.
- The section parser on the real tree: `api_key_env: null` refused with the field in the reason; `chat: " gen "` read as `{"chat": "gen"}`.
- A real run over a `config.yaml` that is not valid UTF-8: 「已跳过覆写（未确认）」, then exit 1 with 「既有 config.yaml 无法解析：… 'utf-8' codec can't decode byte 0xff …」; no traceback; the three files untouched — the same file a dry run refuses.
- A real run over a fallback level whose gap entry already carries `max_output_tokens: 0`: exit 1 before any question, with the registry's own reason (「回退链条目必须能够生成（vis）：max_output_tokens 不得为 0」); the three files untouched.
- A null binding target (`chat: null`): the dry run exits 1 with `role_bindings.chat` in the refusal; the three files untouched.
- A residual, measured and not fixed here: a present `max_context_length: 1` on a generating entry whose input and output are missing — the verdict lets the questions begin (with the placeholders the entry fails the sum rule, but the failure lands on no field, which the pre-check treats as something real numbers may fix, and the in-place judgement skips an entry whose output is missing), and the questions end in a refusal with `config.yaml` untouched. Recorded in §5.

## §4 Acceptance (machine-checkable; main agent)

| What | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, all passed |
| Static | backend `pixi run lint && pixi run typecheck` | clean |
| Coverage | backend `pixi run coverage-gates` | every module group ≥ 80 % |
| Red probes | one per new public function (seven, §2.2), then `pixi run red-probe-gate` | each RED through assertion failures, `errors=0`; the gate passes |
| Documents | `cd backend && pixi run docs-truth && pixi run doc-counts`; `python3 scripts/todo_freeze_check.py --enforce` at the root | clean |
| Root gates | `pixi run gates` | exit 0 |
| Mutations | §3.3 | every row red for the stated reason |
| By hand | the real wizard in a scratch copy: a preserved file with an outside fault → the reason and exit 1, the three files untouched; a clean file → written and complete; the cases of §7 on the real surface | as §1.4 |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice config-entry-parity` | 8/8 PASS on the final tree |

## §5 Risks, recorded observations and mitigations

1. **A running deployment with a null `api_key_env` stops at startup after the upgrade.** It ran on the fallback key by accident; the refusal names the field; the README's upgrade note says what to write instead. The same for the other refused shapes of §1.1.
2. **An unquoted number that was meant as text** is refused; the refusal names the field.
3. **Two changes do not fail but change what a running deployment does.** `multimodal: "false"` (and `"no"`, `"off"`, `"0"`) was read as `True` and is now `False` — an entry that reached the vision model directly now goes through the fallback chain; a padded binding target (`chat: " gen "`) was silently unbound and now binds. The README's upgrade note names both. (One reading changed in the other direction: `concurrency: "8.0"` escaped as a bare `ValueError` and is now 8 — such a deployment was not running before, so the note does not list it.)
4. **A padded binding on a zero-output entry is refused at startup** where it was silently accepted; the refusal carries the binding pair. A non-string binding target (`chat: null`) is refused at startup where it was read as a target named `"None"`.
5. **A dict that is both a `models` member and a fallback level** is validated during the questions by the `models` rule only. With its output already set, the in-place judgement refuses it at its fallback position before anything is written. With the output missing and 0 typed for it, the fallback rule is decided by the final whole-section judgement, after the questions: `.env` and `extensions_config.json` are written by then, `config.yaml` is not.
6. **The dry run and the non-interactive mode refuse an unfixable entry earlier than before** — a deliberate change (§1.4); the message changes from the gap list to the refusal.
7. **The wizard asks both overwrite questions before it can refuse the run.** Which `config.yaml` stays on disk is decided by the first; the second (`extensions_config.json`) does not affect the verdict, so a doomed run costs one extra answer.
8. **The verdict is not a solver.** The pre-check fills the missing keys with a self-consistent placeholder triple and treats a rule failure that lands on no field as something the real numbers may fix. Present numbers that make the rules unsatisfiable only when the output is missing (a context length of 1 on a generating entry — the in-place judgement does not apply to an entry whose output is missing) therefore pass the verdict and are refused after the questions. Measured in §3.4; registered as a ledger item at closing.
9. **T53 is three sentences and no test.**

## §6 Discipline (verbatim constraints for implementers)

- **Whitelist.** First implementer: `backend/src/packages/harness/config/model_entry.py`, `config/loader.py`, `config/wizard_limits.py` (only the target comparison inside `_fault_outside_gaps` and its docstring), `pools/http_pool.py`, `pools/manager.py`, `backend/src/tests/unit/test_config_model_entry.py`, `test_config_loader.py`, `test_models_api.py`, `test_config_wizard.py` (W15 only), `docs/backend/config.md` (the field table and the role resolution chain), `docs/backend/pools.md`, `README.md`. Second: `config/wizard_limits.py`, `config/loader.py`, `config/wizard_generators.py`, `config/wizard.py`, `test_config_wizard.py`, `docs/backend/config.md` (the back-fill section), `backend/red_manifest.toml`.
- Every existing assertion stays, except a case named in §3.2 under 「Existing assertions that change」.
- No `noqa`, `type: ignore`, skip, xfail, sleep, real network, new dependency, no change to an implementation to make a test pass.
- Every test `async def … -> None` with a Chinese docstring; Chinese Google-style docstrings on every function and class; Model Classes in unit files; structured data through a model, not a bare dict.
- Assert machine values: field names, error types, exit codes, bytes, counts, the binding pair a message carries. Never a sentence of an implementation message.
- No defensive branch, helper or abstraction beyond what §1 names. Comments state why, never the slice or the review.
- Report every place where this book and the code disagree.

## §7 Review record

**Round 1 — FAIL (P2 8 / P3 5), on `be1af93`.** The report: `.omo/handoff/t49/oracle-round-1.md`. Every finding held against the code; the fixes are in `4e35837` and `bf61fa1`.
1. (P2) The documents and the `parse_model_entry` docstring overstated what the model refuses (`multimodal: "false"` is read as `False`, not refused; `concurrency: "8.0"` is read as 8) and did not name `name`. — Rewritten from the probe (§0.2, §1.1); E4 pins the boundary with seven more instances; the README names the two changes that do not fail.
2. (P2) `config.md` still stated the old order in its 主流程 line, and its abort paragraph missed two buckets. — Both rewritten.
3. (P2) Stale docstrings: 「`concurrency` 不可解析」 in three places; `--dry-run` described as the outside check only; two references to `write_config_files` on the real path. — All corrected.
4. (P2) `binding_target` did `str(value).strip()` — `chat: null` became a target named `"None"`, the very coercion T49 removes — and the strip lived in the loader only, so a container built directly kept its padding and bypassed the zero-output rule. — The strip moved onto `LlmConfig` (§1.2); a non-string target is refused by the field validation; the loader hands the raw mapping over; the wizard compares strings only. E11, E12, E13; rows 6, 18.
5. (P2) `ConfigFilePlan` sat in the logic module and `render_config_files` was a public function returning a bare dict. — The model moved to `wizard_dtos.py`; the render is private.
6. (P2) A `config.yaml` that is not valid UTF-8 raised `UnicodeDecodeError` out of a real run while the dry run refused it. — The comparison treats an unreadable file as different; the declined branch reads through `judge_back_fill_file`. W23, W24; rows 21, 22.
7. (P2) The verdict passed a gap entry whose `max_output_tokens` was already 0 under a fallback level or behind a generating binding: the real run wrote two files, asked, and failed at the end. — The in-place judgement (§1.4), which also covers a zero output with a generating role of its own or with a larger `default_params.max_tokens`, and present numbers no fill can reconcile; the pre-check refuses a failure on a capability field that is not missing. W16–W22; rows 19, 20.
8. (P2) A non-string `name` had no case. — E16; row 17.
9. (P3) A duplicated comment block. — Removed.
10. (P3) W15 branched on a boolean flag. — Split into W15A and W15B.
11. (P3) `render_config_files` had no probe; `parse_config_text` was missing from the loader API table and the module docstring. — The render is private; the table and the docstring list the function.
12. (P3) Both overwrite prompts precede the verdict. — Kept (one plan asks everything, one apply writes everything) and documented in §5 and `config.md`.
13. (P3) An unreachable `except Exception` in the pre-check; `LlmEntryPool` cited under the wrong module. — The branch is removed; the path is corrected.

**Claims of this book the round showed unsupported** — the 「non-boolean `multimodal`」 wording, a probe for every public function, three cells of the matrix plan that did not match the observation (rows 3, 4, 11), 「Nothing is written」 for the aliased dict, 「every entry no number can fix」, and the model-class rule the first implementation broke — are corrected in §1, §3 and §5 above.

**Round 2 — PASS (P3 2), on `b31205a`.** The report: `.omo/handoff/t49/oracle-round-2.md`. All thirteen findings of round 1 held as fixed at the root, each reproduced on that tree; the first round's scenarios (the non-UTF-8 file, the zero-output gap entries, the null binding target) behave as §1 says.
14. (P3) The pre-check's refusal said 「校验失败指向能力字段之外」 also for a failure on a capability field that is present. — The parenthetical now says the failure lies where the questions cannot reach.
15. (P3) The unreadable-file report was written twice, in `judge_back_fill_file` and in `back_fill_model_limits`. — One private constructor, `_unreadable_file_report`.
16. (Book) §1.6 and §5 said the README names `concurrency: "8.0"` among the changes that do not fail; it names the binding target instead. — The book now says what the README says.

**Round 3 — PASS (P3 1), on `3ae51cb`.** The report: `.omo/handoff/t49/oracle-round-3.md`. The three dispositions of round 2 held; the correction commit touched exactly the two files it names.
17. (P3) The refusal of the outside judgement said 「存在能力字段之外的缺陷」; it also fires for a complete entry whose sole defect is a capability-field rule (the sum rule), so the heading contradicted the reason printed beneath it. — The heading now says 「存在缺口条目之外的缺陷」, the name the documents and the docstrings already used. The wording is older than this slice (T47); its book quotes the old sentence as what T47 shipped.
18. (Book) The Summary said the six items were found in the reviews of T47 and T48, and counted six defects plus one sentence. — All six come from T47's reviews: five defects and one sentence.

**Round 4 — PASS (no finding), on `0456e2d`.** The report: `.omo/handoff/t49/oracle-round-4.md`. The two dispositions of round 3 held; the two commits since round 3 touched exactly what they name; on that tree the reviewer re-ran the targeted command, `lint`, `typecheck`, root `gates`, the seven probes, and two outside-fault runs of the real wizard (a non-mapping member, and a complete entry that breaks the sum rule — both refused under the new heading, nothing written). Three statements of this book were wrong: the first two were corrected in `6d5ecc9` (row 3 of §3.3 counted a `multimodal` instance among the `concurrency` ones; the Summary's commit list stopped at the first review round); the third — a cross-reference to a row that had moved — was corrected wrongly there, as round 5 found.

**Round 5 — FAIL (P2 3 / P3 1), on `6d5ecc9`.** The report: `.omo/handoff/t49/oracle-round-5.md`. The code is the tree round 4 verified; every finding is a statement of this book.
19. (P2) The cross-reference said the changed existing case was 「the last row of this table」; it was the second-to-last. — The two rows are swapped, so the case is the last row of the wizard table, and the row itself no longer says where it sits.
20. (P2) The observed table called two instances 「planned」 in rows 3 and 10 that the plan does not name, under a label the book never defines, and listed W24 as 「connected」 in row 14 where the plan names it. — Rows 3 and 10 count those instances as connected, by name; row 14 counts W24 as planned.
21. (P2) Row 9 counted W15A among the cases that 「have pinned the outside judgement since T47」; W15A is a case of this slice. — It is named apart from the fourteen that date from T47.
22. (P3) The heading of §3.4 could be read as 「`bf61fa1` had the counts of `4536ad9`」. — It now says which tree was re-observed and whose counts it repeats.

**Round 6 — FAIL (P2 2 / P3 2), on `12de6fa`.** The report: `.omo/handoff/t49/oracle-round-6.md`. The four dispositions of round 5 held — all twenty-two rows of the observed table match the plan, and no undefined label is left. Every finding is again a statement of this book: 23 was brought in by the round-5 corrections and 24 by the record of the first fix round.
23. (P2) Row 10's connected column said of the two instances of the concurrency case 「the bare exception is back」 — true of row 3's mutation, copied into row 10, where no bare exception occurs. — The clause is removed.
24. (P2) 「What the matrix found」 dated W7's weakness to `4536ad9`; that is the commit that fixed it — the first pass ran on `f1b1474`. — Both trees are named.
25. (P3) Row 10 called eleven pre-check cases 「since T47」; eight of them date from T39. — They are named by their two slices of origin, checked against the commits that introduced them.
26. (P3) The residual's parenthetical said the placeholders are self-consistent; the entry with a present context length of 1 fails the sum rule under them and passes only because the pre-check treats a failure on no field as fixable. — The sentence and §5 item 8 say so.

**Between round 6 and round 7 — an audit of the book against the tree (main agent).** Every line citation of §0.2 was printed from `6930eff` and compared: three ranges were off by a line or two and are corrected (`model_entry.py:262-266`, `registry_admin_dtos.py:107-153`, `models.py:1934-1943`); the rest hold. The failure reasons recorded in the observed table were compared with the executor's logs of the last run (rows 8, 13, 14, 15), and the origin of every existing case a row calls 「since T47」 with the commit that introduced it.

**Round 7 — FAIL (P2 1 / P3 1), on `1eb41b8`.** The report: `.omo/handoff/t49/oracle-round-7.md`. The four dispositions of round 6 held, and so did the audit recorded between the rounds — every line citation of §0.2, the four failure reasons it had compared, the origin of every case a row dates. Both findings are failure reasons of the observed table that the audit had not compared: rows 9 and 10 were left out of it.
27. (P2) Row 10's reason said the thirteen connected cases beside W21 「reached the probe or the questions and failed there on its own validation error」. Among those thirteen, the log of the row shows eleven uncaught exceptions while the probe targets were being built (seven `ValidationError`, four `BusinessException`) and two instances that ran the probe and asked a question. — The cell says what the log shows.
28. (P3) Row 9's reason ended with 「or a file was written」 — true of W8, a planned case, of none of the connected ones. — The clause is removed.

**Audit after round 7 (main agent).** Every failure reason the book states was compared with the executor's logs of the last run, not with a sample of them: in the observed table, the reasons of rows 3, 8, 9, 10, 13, 14, 15 and 19 and row 11's 「the same」; in the plan, row 7's reason and the notes of rows 3 and 4 on which instances change their reading; and the four bullets of 「What the matrix found」. (As first written this line left out rows 7 and 11 and named row 6, which carries no reason in the table; round 8 found that, and rows 7 and 11 were compared after it.)

**Round 8 — FAIL (P2 2 / P3 1), on `1b3c6c7`.** The report: `.omo/handoff/t49/oracle-round-8.md`. The two dispositions of round 7 held; the reviewer compared every failure reason the book states and every row's failed set with the logs and found them true. Three statements were wrong, two of them written by the record of round 7 itself.
29. (P2) The audit line named nine rows as 「every row that carries a reason」, leaving out rows 7 and 11 and naming row 6, which carries none in the table. — It now names, by place, every reason that was compared; rows 7 and 11 were compared after this round.
30. (P2) Item 27 said 「every connected case」 where the report of round 7 and the log speak of the thirteen cases beside W21. — It says thirteen.
31. (P3) Row 14 of the plan described its mutation as 「`write_config` set to `True` without the channel」; the executor's mutation asks the channel, prints the skip notice, and returns `True` after a decline. — The cell says that. The other twenty-one cells of the plan were then read against the executor's row definitions as well: one more was imprecise in the same way (row 8 said 「the identity set removed」; the executor disables the skip and keeps the set) and is corrected; the rest describe what the executor does.

**Round 9 — PASS (no finding), on `9cb3886`.** The report: `.omo/handoff/t49/oracle-round-9.md`. The three dispositions of round 8 held; every cell of the plan's 「Mutation」 column describes what the executor does; §7 was read whole against the eight reports, the history and the logs, and nothing in the book was found that the tree does not support.

**The pass round is round 9.** The code does not change after it: what follows is the full-chain evidence, the LEDGER entries and the pull request.
