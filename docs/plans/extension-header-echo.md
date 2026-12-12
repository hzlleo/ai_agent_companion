# T58 — the extension-tool header refusal states the rule and never the value, and a startup refusal reports a validation error by its places and rules

## Summary

1. Scope: ledger T58 (P3), found by the sweep of slice 20 and registered by it. One file of the configuration surface: `extensions_config.json`.
2. Three defects, measured: the validator's message for a malformed `{env:}` placeholder embeds the whole header value; the startup wrapper reports a pydantic validation error with pydantic's own text, which repeats the input of the failing validator next to the error; and the wrapper keeps the pydantic error as the cause of its refusal, so the same text reaches the terminal once more in the traceback a server prints when the startup fails. Even the refusal that was written never to echo a value (「疑似直接写入密钥」) put the end of an inline secret into the startup message, the reason and the traceback — never into its own message.
3. Fix: the refusal names the header and states the rule; the wrapper reports a pydantic `ValidationError` through `format_validation_reason` — every error as 「位置: 规则」 — and raises the refusal without a cause; any other exception is reported as before and keeps its cause.
4. Tests: one model case over four shapes, one loader case over five shapes, one control for a non-pydantic error, one for the `llm` section's path through the same wrapper, one for the bound of the reason. No existing assertion changes.
5. Documents: one sentence in 密钥规则 of `docs/backend/tools.md`.
6. Out of this slice: the seven other sites that put pydantic's `str(exc)` into a `reason`; the run-time twin of this check already names the header only; a YAML syntax error echoes the line it is on (§5).
7. Commits as landed: ledger first (`d8d3ded`), this book (`c077362`), the change (`34d3dd1`), its record (`c98ab74`), the corrections of the first review (`6a1e1ae`), then the records of the review rounds — from `6a1e1ae` to the one that carries this sentence, every commit changes this book only — until the ledger's slice record.

## §0 Measured before the fix (main agent; tree `d8d3ded`)

The probes are under `/tmp/opencode/t58-probe/` (`probe_pre3.py`, `probe_pre4.py`), their outputs next to them (`probe_pre3.log`, `probe_pre4.log`). They build models in memory and read scratch files under `/tmp`; nothing in the repository is written. The secret is `sk-live-SECRET1234567890`; 「its end」 below means its last sixteen characters, `SECRET1234567890`.

**The code.**

- `backend/src/packages/harness/config/models.py:2375-2416` is `_validate_headers` of `HttpToolTargetModel`. The malformed-placeholder refusal (`:2398-2401`) renders, for the header `Authorization`, as 「扩展工具请求头 Authorization 的 {env:} 占位语法非法: 'Bearer sk-live-SECRET1234567890 {env:}'」 — the header's whole value at the end. The inline-secret refusal (`:2411-2415`) names the header and the limit only. The placeholder pattern is at `:2260`: `\{env:[A-Za-z_][A-Za-z0-9_]*\}`.
- `backend/src/packages/harness/config/loader.py:155-169` is `_wrap_config_invalid`: message 「配置解析失败（{source}）: {exc}」 and `details={"source": …, "reason": str(exc)}`. It has eight call sites — `:193`, `:198`, `:223`, `:250`, `:257`, `:543`, `:546`, `:553`. Five of them raise its result `from exc` (`:193`, `:223`, `:257`, `:543`, `:553`); three construct a `ValueError` and raise the result without a cause (`:198`, `:250`, `:546` — a top level or an `llm` section that is not a mapping). Two of them pass a pydantic `ValidationError`: `:553` (`except ValidationError`, the extensions load) and `:257` (the catch-all of `parse_llm_config_section`, which two constructions in no `try` reach — `LlmConfig(…)` at `:505-510`, a container rule, and the route policies' own validation at `:501`, `policies = [RoutePolicyModel.model_validate(item) for item in raw_policies]`). The `llm` section's violation list makes the other choice: it raises `from None` (`:491`).
- `backend/src/packages/harness/config/validation_reason.py:19-38` is `format_validation_reason(exc, limit)`: 「位置: 规则」 for every error, no input, cut to `limit` characters. The loader uses it for the `llm` section (`loader.py:433`, `:461`) and the settings' startup refusal uses it with a limit of 2000 and raises `from None` (`config/models.py:1765`, `:1772`).
- `backend/src/packages/harness/tools/extension_tools.py:1017-1021` is the same check at run time; its message renders as 「请求头 Authorization 的 {env:} 占位语法非法」 — the header's name only.
- The server: Starlette formats the whole exception chain into `lifespan.startup.failed` — its `routing.py`, lines 669–675, in the installed Starlette 1.10.0, with `traceback.format_exc()` in its `lifespan` — and uvicorn logs that text at `ERROR` — its `lifespan/on.py`, lines 115–121, in uvicorn 0.54.0 — before 「Application startup failed. Exiting.」. Also installed: pydantic 2.14.3, pyyaml 6.0.3.

**`extensions_config.json`, through `load_extensions_config`.** A scratch file built from `ExtensionsConfig.default_tools()` with the first tool's `http.headers` replaced. Every shape below is refused with `CONFIG_INVALID`, and `message` and `details["reason"]` are both pydantic's text:

| The header value | The validator's own message | The startup message and reason |
|---|---|---|
| `Bearer sk-live-SECRET1234567890 {env:}` | carries the secret in full | carry it in full |
| `sk-live-SECRET1234567890{ENV:KEY}` | carries the secret in full | carry it in full |
| `{env:1BAD}sk-live-SECRET1234567890` | carries the secret in full | carry it in full |
| `Bearer {env:}` | — | — |
| `Bearer sk-live-SECRET1234567890` (no placeholder) | does not carry it — 「疑似直接写入密钥」 | carry its end: `input_value={'Authorization': 'Bearer...-live-SECRET1234567890'}` |

**`config.yaml`'s `llm` section, through `parse_llm_config_section`.** The entries' `base_url` carried userinfo, `https://u:sk-live-SECRET1234567890@h/v1`:

| What fails | The startup message today | What the formatter gives |
|---|---|---|
| a binding target that is not a string (`{"chat": 5}`) | 「配置解析失败（config.yaml）: 1 validation error for LlmConfig / role_bindings.chat / Input should be a valid string [type=string_type, input_value=5, input_type=int] …」 | 「role_bindings.chat: Input should be a valid string」 |
| a zero-output entry bound to a generating role | 「配置解析失败（config.yaml）: 1 validation error for LlmConfig / Value error, 输出为 0 的条目不能绑定生成角色: [('chat', 'dup')] [type=value_error, input_value={'models': [LlmModelEntry...), 'route_policies': []}, input_type=dict] …」 | 「条目: Value error, 输出为 0 的条目不能绑定生成角色: [('chat', 'dup')]」 |

In the middle column pydantic's line breaks are written as 「 / 」; everything else is as the probe printed it. Neither the secret nor its end appeared on this path: pydantic prints the input of the failing validator — a field's own value, or a head of the constructor's arguments that stops before an entry's fields.

**A route policy's own validation, through the same catch-all** (measured on `c98ab74`, after the first two fixes; `probe_paths.py`, output `probe_paths.log`). A policy whose `target_role` equals its `source_role` is refused with 「配置解析失败（config.yaml）: 条目: Value error, target_role 不得等于 source_role: 'chat'」; the refusal's cause carries `input_value={'name': 'night', 'source... 'timezone': 'No/Such'}}` — the head and the tail of the policy. A policy that is not a mapping is refused with 「条目: Input should be a valid dictionary or instance of RoutePolicyModel」.

**What the server prints at startup** (measured on an export of `34d3dd1`'s `backend/src` — after the first two fixes; `probe_startup_full.py` under `/tmp/opencode/t58-probe/startup/`, its complete output `probe_startup_pre_full.log`. A first probe, `probe_startup_pre.log`, had printed of each startup only the lines that carry `input_value`, the refusal and the exit line — not the line the first row below quotes; the complete output was taken again after the third review). The real `create_app()` driven by uvicorn's `Config` and `LifespanOn` in the default `auto` mode, from a scratch working directory that holds the refused `extensions_config.json`:

| The header value | The last line of the startup output | The cause printed above it |
|---|---|---|
| `Bearer sk-live-SECRET1234567890` (no placeholder) | 「…BusinessException: 配置解析失败（extensions_config.json）: tools.0.http.headers: Value error, 扩展工具请求头 Authorization 疑似直接写入密钥；请改用 {env:VAR_NAME} 占位（值长度上限 32）」 | 「pydantic_core._pydantic_core.ValidationError: 1 validation error for ExtensionsConfig / tools.0.http.headers / Value error, … [type=value_error, input_value={'Authorization': 'Bearer...-live-SECRET1234567890'}, input_type=dict]」 — the end of the secret |
| `Bearer sk-live-SECRET1234567890 {env:}` | the same line, with the refusal of §1 | 「…input_value={'Authorization': 'Bearer...ECRET1234567890 {env:}'} …」 — the secret's end without its first character |

In both rows the message and the reason are clean; the cause stands above them, behind Python's connector 「The above exception was the direct cause of the following exception:」 — the value reaches the terminal through the chain alone.

**The refusal's cause at the eight call sites** (measured twice with `probe_sites.py`: on an export of `d8d3ded`'s `backend/src`, `probe_sites_first.log`, and on `6a1e1ae`, `probe_sites_head.log`):

| Site on the first tree | What reaches it | First tree | Now |
|---|---|---|---|
| `:193` | a YAML syntax error | `ScannerError` | `ScannerError` |
| `:198` | a top level that is not a mapping — a `ValueError` the loader constructs | none | `ValueError` |
| `:223` | a file that cannot be read | `FileNotFoundError` | `FileNotFoundError` |
| `:250` | an `llm` section that is not a mapping — a `ValueError` the loader constructs | none | `ValueError` |
| `:257` | the catch-all — a route policy's own validation error | `ValidationError` | none |
| `:543` | malformed JSON | `JSONDecodeError` | `JSONDecodeError` |
| `:546` | an extensions top level that is not a mapping — a `ValueError` the loader constructs | none | `ValueError` |
| `:553` | a refused header | `ValidationError` | none |

**Tests and documents.** `backend/src/tests/unit/test_extension_models.py:50-91` (three cases on the header rules) assert `ValidationError` only; `test_config_loader.py:393-405` (malformed JSON, a non-mapping top level) assert the code or the raise only; `test_config_loader.py:812-817` asserts `"[('chat', 'dup')]" in reason` and `:841-846` `"role_bindings.chat" in reason` — both fragments are in the formatter's output too. No test pins the text that changes. The three files `test_extension_models.py`, `test_config_loader.py`, `test_config_validation_reason.py` are 52 tests before the slice. `docs/backend/tools.md:120-130` (密钥规则) states the rules and quotes no message.

## §1 Design

- **The refusal** (`config/models.py`, the one `raise`): for the header `Authorization` it will read 「扩展工具请求头 Authorization 的 {env:} 占位语法非法；须写作 {env:VAR_NAME}（小写 env，变量名以字母或下划线开头、只含字母数字下划线）」. The header's name stays — it is how the operator finds the header — and the rule stated is the pattern at `:2260`.
- **The wrapper** (`config/loader.py::_raise_config_invalid`): a pydantic `ValidationError` is reported as `format_validation_reason(exc, 2000)` in the message and in `details["reason"]`; any other exception keeps `str(exc)`. After the change the scratch file of §0 is refused with 「配置解析失败（<path>）: tools.0.http.headers: Value error, 扩展工具请求头 Authorization 的 {env:} 占位语法非法；须写作 {env:VAR_NAME}（…）」, the two `llm` cases of §0 with 「配置解析失败（config.yaml）: 」 followed by the right-hand column of the second table, and the route policy with 「配置解析失败（config.yaml）: 条目: Value error, target_role 不得等于 source_role: 'chat'」. 「条目」 is the formatter's label for a rule that has no field — its convention wherever it is used. The wrapper raises instead of returning, and its eight call sites call it; no call site decides the chain any more.
- **The chain:** for a pydantic `ValidationError` the refusal is raised `from None`; any other exception keeps its cause. Why: a server prints the whole chain when the startup fails — Starlette formats it into `lifespan.startup.failed` and uvicorn logs that text — so a cause whose text carries the validated input reaches the terminal whatever the message says. Any other exception keeps its cause so that the operator can locate the fault; their texts come from the parser or the system, and a YAML syntax error among them carries the line it is on (§5). The settings' startup refusal (`config/models.py:1772`) and the `llm` section's violation list (`loader.py:491` on the first tree) make the same choice. Of the eight call sites (the table in §0): the three that used to raise a constructed `ValueError` without a cause now carry it as the cause — it was never raised, so it brings no traceback section of its own: a formatted traceback has one header as before, and before it four lines that were not there — the `ValueError` and its text, a blank line, Python's connector 「The above exception was the direct cause of the following exception:」, and a blank line (measured on the three sites, `probe_cause2.log`); the two that catch a pydantic `ValidationError` no longer carry it; the other three keep the exception they caught, as before.
- **Why the wrapper and not the text of pydantic:** pydantic prints the input of the failing validator next to every error, and no refusal inside a validator can stop that. The house already has the formatter; the `llm` section's own refusals and the settings' refusal report through it.
- **Why 2000:** the limit the settings' startup refusal uses (`config/models.py:1765`). The reason of a long refusal is cut at that many characters, possibly in the middle of a rule — as the settings' refusal is.
- **Document:** `docs/backend/tools.md`, 密钥规则 — one sentence: a refusal at load names the place and the rule; the value of a header never enters the startup error.
- **Not changed:** the run-time twin (`tools/extension_tools.py:1017-1021`); what the validator refuses and in which order.

## §2 Whitelist

`backend/src/packages/harness/config/models.py` (the one `raise` and its docstring), `backend/src/packages/harness/config/loader.py` (the wrapper and its eight call sites), `backend/src/tests/unit/test_extension_models.py`, `backend/src/tests/unit/test_config_loader.py`, `docs/backend/tools.md` (密钥规则 only).

## §3 Tests

**Commands.** In `backend/`: `TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_extension_models.py src/tests/unit/test_config_loader.py src/tests/unit/test_config_validation_reason.py -q --asyncio-mode=auto -p no:cacheprovider` — 52 before the slice; `pixi run lint && pixi run typecheck`. The six consumer paths of the task-book template (`reply`, `stream_reply`, the tool loop, the compliance retry, `swipe`, `duty`) are not touched: no file under `packages/harness/chat/` changes.

**Cases.** In the expectations below 「the refusal」 is the validator's message as §1 states it, and 「the inline-secret refusal」 is 「扩展工具请求头 Authorization 疑似直接写入密钥；请改用 {env:VAR_NAME} 占位（值长度上限 32）」.

| Case | Arrangement | Expected |
|---|---|---|
| H1 (new, `test_extension_models.py`) `test_header_malformed_placeholder_refusal_states_the_rule_without_the_value` — parametrized over the first three rows of the first table and the fourth | `HttpToolTargetModel(url=…, headers={"Authorization": <the value>})` | one error, `loc == ("headers",)`, `msg` equals the whole string 「Value error, 」 + the refusal; the secret is nowhere in it |
| L1 (new, `test_config_loader.py`) `test_load_extensions_config_refusal_names_the_place_and_the_rule_not_the_value` — parametrized over the five rows of the first table | a scratch `extensions_config.json` under `tmp_path`, built as in §0 | `CONFIG_INVALID`; `details["source"]` names the file; `details["reason"]` equals the whole string 「tools.0.http.headers: Value error, 」 + the refusal (the last row: the inline-secret refusal); neither the secret nor its end is in `message` or in `reason`; `input_value` is nowhere in `message`; the text `traceback.format_exception` returns for the refusal carries neither the secret, nor its end, nor `input_value` |
| L2 (new, `test_config_loader.py`) `test_load_extensions_config_non_mapping_keeps_the_plain_text` | `[1, 2]` as the file | `details["reason"] == "顶层结构非 mapping（实际 list）"`; the refusal's cause is the `ValueError`, and its text is the same string |
| L3 (new, `test_config_loader.py`) `test_llm_section_container_failure_names_the_place_and_the_rule` | `parse_llm_config_section` on an `llm` section whose binding target is `5` | `CONFIG_INVALID`; `details["reason"] == "role_bindings.chat: Input should be a valid string"`; `input_value` is nowhere in the text `traceback.format_exception` returns |
| L4 (new, `test_config_loader.py`) `test_load_extensions_config_refusal_is_bounded` | forty tools, each with the header `Bearer {env:}` | `CONFIG_INVALID`; `len(details["reason"]) == 2000`; `message` ends with the reason |
| existing | — | no assertion changes |

**Mutation matrix (written before the implementation; rows 4–7 before the corrections of the first review).**

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | the refusal carries no value | `{header_value!r}` back in the `raise` | H1 — its three secret shapes |
| 2 | a validation error is reported by places and rules | the wrapper back to `str(exc)` for every exception | L1 — its five shapes; L3 |
| 3 | another exception keeps its own text | the formatter applied to every exception | L2, and the existing `test_load_extensions_config_malformed_json_raises` |
| 4 | a refusal of a validation error carries no chain | `from (None if isinstance(exc, ValidationError) else exc)` back to `from exc` | L1 — its five shapes |
| 5 | another exception keeps its cause | `from None` for every exception | L2 |
| 6 | the reason is bounded at 2000 characters | the limit made 20000 | L4 |
| 7 | the message carries the rule, not pydantic's text | the message built with `str(exc)` | L1 — its five shapes |

**First pass, on `34d3dd1`** (main agent; the sandbox executor and the probes on the committed tree). The executor exports the committed tree, applies one mutation at a time to it and compares the failed set with 「must fail ∪ explained」; it runs the three files of the command above — 63 tests in the sandbox; the rest of the suite is not run under mutation. The real tree was untouched in every row.

| Row | Red | Planned cases | Connected cases that went red with them |
|---|---|---|---|
| 1 | 8 | H1 ×4 | L1's four malformed shapes — their expected reason contains the refusal, so the echoed value turns the whole-string comparison |
| 2 | 6 | L1 ×5, L3 | — |
| 3 | 6 | L2, `test_load_extensions_config_malformed_json_raises`, `test_load_extensions_config_non_mapping_raises` | `test_load_config_yaml_malformed_yaml_raises`, `test_load_config_yaml_non_mapping_top_level_raises`, `test_load_config_yaml_llm_section_not_mapping_raises` — the same wrapper wraps the parse errors of `config.yaml` |

The plan named three of H1's four instances for row 1 (the fourth fails on the whole-string equality as well) and two cases for row 3; the observation shows what the two mechanisms take down.

**Why each went red** (read from the executor's logs): row 1 — every failure is the comparison of the message or of the reason with the expected string, whose other side now ends with the echoed value; row 3 — every failure ends in `AttributeError: 'ValueError' object has no attribute 'errors'`, the same for a `JSONDecodeError` and for pyyaml's `ParserError`, raised by the formatter so that no `BusinessException` reaches the test (for the YAML case pytest prints the original `ParserError` first; the chain ends at `validation_reason.py:37`).

**Gates on `34d3dd1`.** The three files: 63 passed (52 before the slice). `coverage-gates` — 4337 passed in the full suite with coverage (4326 before the slice), all 24 module groups ≥ 80 %. `lint` and `typecheck` clean; comment gates 0 violations; `red-probe-gate` passes; the document gates pass; prose pins 71; the assertion freeze 11803 / 885 (11781 / 881 before the slice); root `gates` exit 0. (A first form of H1 wrote its expectation as 「Value error, 」 followed by a second literal; the prose-pin ratchet counted the first fragment and stopped the root gates at 72 — the expectation became one literal, and the count is 71 again.)

**By hand** — the probes of §0, run again on `34d3dd1` (`probe_post3.log`, `probe_post4.log` under `/tmp/opencode/t58-probe/`):

| Path | Before | After |
|---|---|---|
| `extensions_config.json`, the four malformed shapes | the secret in full in `message` and in `details["reason"]` | `CONFIG_INVALID`; `details["reason"]` is 「tools.0.http.headers: Value error, 」 + the refusal; neither the secret nor its end is in `message` or in the reason |
| `extensions_config.json`, the inline secret alone | its end in both — `input_value={'Authorization': 'Bearer...-live-SECRET1234567890'}` | `details["reason"]` is 「tools.0.http.headers: Value error, 」 + the inline-secret refusal; neither the secret nor its end is in either |
| the `llm` section, a binding target that is not a string | pydantic's text | 「配置解析失败（config.yaml）: role_bindings.chat: Input should be a valid string」 |
| the `llm` section, a zero-output entry bound to a generating role | pydantic's text | 「配置解析失败（config.yaml）: 条目: Value error, 输出为 0 的条目不能绑定生成角色: [('chat', 'dup')]」 |

The model alone still behaves as pydantic does: `str(exc)` of the model repeats the value's head and tail in `input_value=` — the end of the secret for `{env:1BAD}sk-live-…` and for the inline secret alone, a shorter fragment for the other two malformed shapes. The formatter's output carries none of it, and nothing on the load path puts pydantic's text into a message any more. On this tree the chain still carried it to the terminal (§0, 「What the server prints at startup」).

**Second pass, on `6a1e1ae`** — after the corrections of the first review (main agent; the same executor, the same three files, 64 tests in the sandbox).

| Row | Red | Planned cases | Connected cases that went red with them |
|---|---|---|---|
| 1 | 8 | H1 ×4 | L1's four malformed shapes — as in the first pass |
| 2 | 7 | L1 ×5, L3 | L4 — the reason is pydantic's text again, 11631 characters instead of 2000 |
| 3 | 6 | L2, `test_load_extensions_config_malformed_json_raises`, `test_load_extensions_config_non_mapping_raises` | the three `config.yaml` parse cases of the first pass |
| 4 | 6 | L1 ×5, L3 | — |
| 5 | 1 | L2 | — |
| 6 | 1 | L4 | — |
| 7 | 7 | L1 ×5, L4 | L3 — the traceback's last line is the message, so it carries pydantic's text too |

**Why each went red** (read from the executor's logs): row 4 — three of L1's instances fail on `input_value` in the formatted traceback and two on the end of the secret (the shapes whose truncated `input_value` shows it), and L3 on `input_value`; row 5 — L2's refusal has no cause; row 6 — L4's reason is 4988 characters long; row 7 — three of L1's instances on `input_value` in the message and two on the end of the secret in it (the same shapes as in row 4), L4 because the message no longer ends with the reason, L3 on `input_value` in its traceback. The first form of rows 2, 4 and 7 named another set — L4 under row 4, and missing from rows 2 and 7; L3 missing from row 7. L4 asserts nothing about the traceback: the main agent had taken the last added line of the diff for L4's, and it is L3's.

**Gates on `6a1e1ae`.** The three files: 64 passed. `coverage-gates` — 4338 passed in the full suite with coverage, all 24 module groups ≥ 80 %. `lint` and `typecheck` clean; comment gates 0 violations; `red-probe-gate` passes; the document gates pass; prose pins 71; the assertion freeze 11815 / 886; root `gates` exit 0.

**By hand, after the chain was cut.** The startup probe of §0, run again on `6a1e1ae` (`probe_startup_post.log`, and the complete output `probe_startup_post_full.log`): for both shapes the startup output carries neither the secret, nor its end, nor `input_value`; what uvicorn prints of the refusal is one traceback section with no cause behind it, ending in one line — 「…BusinessException: 配置解析失败（extensions_config.json）: tools.0.http.headers: Value error, …」 — followed by 「ERROR:    Application startup failed. Exiting.」. The probes of §0 on the same tree (`probe_final3.log`, `probe_final4.log`): the five shapes and the two `llm` cases give the same message and reason as on `34d3dd1`; the model alone still shows the value's head and tail in pydantic's own text, which nothing on the load path uses.

## §4 Acceptance (machine-checkable)

| What | Command | Expected |
|---|---|---|
| Unit, targeted | the command of §3 | exit 0 |
| Static | backend `pixi run lint && pixi run typecheck` | clean |
| Coverage | backend `pixi run coverage-gates` | every module group ≥ 80 % |
| Documents | backend `pixi run docs-truth && pixi run doc-counts` | clean |
| Root gates | `pixi run gates` | exit 0 |
| Mutations | the seven rows of §3 | every row red for the stated reason |
| By hand | the two probes of §0, run again on the final tree; and the startup probe of §0 on it — the real `create_app()` through uvicorn's `Config` and `LifespanOn` in the default mode, from a scratch working directory | no shape puts the secret or its end into `message` or `details["reason"]`; the startup output carries neither the secret, nor its end, nor `input_value` |
| Full chain | `verify-slice --with-seekdb --with-frontend --slice extension-header-echo` | 8/8 on the final tree |

## §5 Observations (not changed)

1. **Seven other sites put pydantic's `str(exc)` into a `reason`** — the first row of the second table in `docs/plans/review-residuals.md` §0.2. Each prints the input of the failing validator. A secret can reach them only through a URL that carries userinfo — the T59 decision.
2. **The run-time twin** (`tools/extension_tools.py:1017-1021`) detects `{env:` case-sensitively, the load-time validator case-insensitively: `{ENV:KEY}` is refused at load and would pass at run time unexpanded. Not this slice's defect.
3. **A header refused for its placeholder syntax is not examined for an inline secret in the same pass.** The operator fixes the placeholder and is refused again by 「疑似直接写入密钥」 if a literal secret remains — two steps, each naming the header.
4. **A YAML syntax error echoes the line it is on.** Measured on `c98ab74` (`probe_yaml.py`, output `probe_yaml.log`): for the line `api_key: "sk-live-SECRET1234567890` with no closing quote, the refusal's reason is pyyaml's text — 「while scanning a quoted scalar / in "<unicode string>", line 5, column 16: / api_key: "sk-live-SECRET1234567890 / … / found unexpected end of stream / in "<unicode string>", line 6, column 1:」 — and for `api_key: sk-live-SECRET1234567890: [x` it ends with 「… pi_key: sk-live-SECRET1234567890: [x」. The secret is in the message and in the reason. This is pyyaml's context for a syntax error on the `config.yaml` surface, another mechanism than this slice's and another file; the wrapper keeps the text of every exception that is not a validation error (L2, row 3), so this slice leaves it — it goes to the ledger's table.
5. **Two things a name can carry.** Measured on the current tree (`probe_names.py`, output `probe_names.log`): a header name that is not a token is refused with 「扩展工具请求头名称非法: 'Bad sk-live-SECRET1234567890'」 (`config/models.py:2397` — the name the operator wrote); and an extra key in `http` is named in the location — 「tools.0.http.sk-live-SECRET1234567890: Extra inputs are not permitted」 — by pydantic itself. Both are names, not values; this slice is about the value of a header.
6. **The formatter's label and its cap.** A rule without a field is labelled 「条目」 — for a rule of the `LlmConfig` container and for a route policy's own rule it reads 「条目: …」. A reason longer than 2000 characters is cut in the middle: sixty refused tools give 60 errors and 5988 characters, and the reason ends with 「…（值长度上限 32）; tools.20.h」. Both are the formatter's own behaviour, shared with the settings' refusal.

## §6 Discipline

- Whitelist as §2. No `noqa`, `type: ignore`, skip, new dependency; no change to an implementation to make a test pass.
- Chinese Google-style docstrings, completely true; no slice or review reference in the code.
- Assert machine values: whole-string equality for a message or a reason, absence of the secret and of its end.
- **Never run the wizard in the real workspace**; the loader is driven with scratch files under pytest's `tmp_path`.

## §7 Review record

**Implementation (`34d3dd1`).** One implementer (deep-low) delivered the change from the book; its report named no disagreement between the book and the code, and the main agent read the diff against the whitelist and re-ran every gate. One thing the report did not contain and the gates found: H1's expectation was first written as two literals, and the prose-pin ratchet counts a fragment of implementation prose that stands alone in an assertion; the expectation became one literal. The matrix, the probes and the gates are recorded in §3.

**First review session (tree `c98ab74`; 29 minutes; no verdict).** The session ended without a report: its last message is an analysis of 118,502 characters that stops in mid-sentence. It is kept verbatim in `.omo/handoff/t58/oracle-round-1.session-log.txt`. What its analysis had established up to the cut, each reproduced by the main agent before anything was changed:

1. **The chain carried the value to the terminal.** With the refusal raised `from exc`, the pydantic error stayed its cause, and a server prints the whole chain when the startup fails (§0, 「What the server prints at startup」). The sentence the slice had added to `docs/backend/tools.md` — 「请求头的值不进入启动期报错」 — was not true. *Fixed:* the wrapper raises the refusal itself and cuts the chain for a validation error; L1 and L3 gained the formatted traceback and L2 the cause; rows 4, 5 and 7 of the matrix.
2. **A third input reaches the catch-all** — a route policy's own validation; the book had named only the container's rules. *Recorded* in §0 and §1.
3. **The bound of the reason had no case that could fail.** *Fixed:* L4 and row 6.
4. **A stale line in this section** named the implementation as what comes next, after it had landed. *Replaced* by this record.

What the analysis had started and not finished at the cut: whether any of the seven other `str(exc)` sites of §5 can carry a secret through something else than a URL with userinfo. Measured by the main agent after the cut and recorded in §5: a YAML syntax error echoes the line it is on; a header name and an extra key are named.

**The corrections (`6a1e1ae`).** One implementer (deep-low) cut the chain at the wrapper and extended the cases from this section's list; the main agent read the diff against the whitelist, rewrote two sentences of the wrapper's docstring that the brief had worded wider than what was measured — that every server prints the whole chain, and that the text of other exceptions carries nothing of the kind — and re-ran every gate, the matrix and the probes (§3, second pass). One slip of the main agent's on the way, caught by the executor: the first form of three matrix rows named L4 where the traceback is asserted, and L4 asserts nothing about the traceback.

**Review round 2 — FAIL (tree `ce17004`; P2 ×2, both in this book; 4 minutes).** The reviewer confirmed the code: the chain is gone on the server path (it ran the startup probe itself), the refusal of a pydantic error leaves the two callers of `load_all_config` with no cause, the bullet of `docs/backend/tools.md` is true, the seven rows' counts and names match the logs, and leaving the YAML line echo out of this slice is defensible. The report is kept verbatim in `.omo/handoff/t58/oracle-round-2.md`. The two findings, both reproduced by the main agent from the logs and the first tree before the book was corrected:
1. **P2 — a wrong reason for five failures.** The record said all of L1's instances went red in row 7 on `input_value` in the message; three did, and two on the end of the secret in it. *Corrected.*
2. **P2 — 「each raises its result `from exc`」.** Three of the eight call sites on the first tree raised a constructed `ValueError` with no cause. The same sentence hid a change the book had not named: the wrapper now makes that `ValueError` the cause. *Corrected* in §0 and §1, with a measurement.

**Review round 3 — FAIL (tree `734a951`; P2 ×6, P3 ×1, all in this book; 9 minutes).** The code was not touched and the two findings of round 2 were found corrected; what failed is the wording — one sentence of the last correction and five places the rounds before had left. The report is kept verbatim in `.omo/handoff/t58/oracle-round-3.md`. Each finding was reproduced from the logs or the tree before the book was changed:
1. **P2 — 「gains one line … (measured on `6a1e1ae`, `probe_cause.log`)」.** Measured again on the three sites (`probe_cause2.log`): one header as before, and four lines before it — the `ValueError` and its text, a blank line, Python's connector, a blank line; the first probe had not printed those lines and had covered two sites. *Corrected.*
2. **P2 — 「Not changed: … the cause of any other exception」** stood four lines below the sentence that says three sites gained a cause. *Corrected*: the cause of every exception a call site caught.
3. **P2 — §7 said L2 gained the formatted traceback;** L2 gained the cause. *Corrected.*
4. **P2 — the Summary said the clean refusal put the end of the secret 「into all three」;** never into its own message. *Corrected.*
5. **P2 — `validation_reason.py:19-40`;** the file has 38 lines. *Corrected.*
6. **P2 — the `llm` row of §0's second table quoted the in-memory `input_value` under a line that says everything is as the probe printed it;** through the loader the tail is different. *Corrected.*
7. **P3 — a closing brace missing in a quoted fragment.** *Corrected.*

**What the four rounds say about the record.** The code needed one correction and has been confirmed since; the book has been corrected after each of the first three rounds, each round finding sentences that a lookup would have caught — a count not added up, a quote taken from the neighbouring line of a log, a universal that had one exception. So after the third round a script was written that checks the quoted machine fragments of this book against what was measured: every 「…」 quote of twelve characters or more and every backticked string that carries one of its markers, each cut at 「 / 」 and 「…」, every piece searched — spaces and bars ignored — in the probe logs, the executor's logs and the source of the touched files on the first tree and the current one (`book_quotes.py` under `/tmp/opencode/t58-probe/`). What it does not see: quotes shorter than twelve characters, quotes without a marker, pieces shorter than eight characters; and the probes' own text is part of what it searches, so a quote can be matched by the probe that produced it. Its run before this record was committed: 41 fragments, 49 pieces — 48 found verbatim, and one not found: L3's expectation as the cases table writes it, `details["reason"] == "…"`, whose left-hand side no log or source line carries though its value is in both; two fragments that are design text carrying a placeholder are listed apart. Its first run found one more: the startup table of §0 quoted a line of pydantic's error that the log it cited had not kept. The complete output was measured again, on an export of `34d3dd1`, and the table cites that.

**Fourth review session (tree `541ef82`; 10 minutes; no verdict).** The session ended as the first one had: its last message is an analysis of 125,345 characters that stops in mid-sentence, while it reads the account of the script. It is kept verbatim in `.omo/handoff/t58/oracle-round-4.session-log.txt`. Two things its analysis had reached are findings, each reproduced by the main agent before the book was changed:
1. **The correction of 「Not changed」 had made another universal.** 「The cause of every exception a call site caught」 reads, in this book's idiom, as the refusal's cause — and at two of the five caught sites, the ones that catch a pydantic `ValidationError`, that cause is exactly what the slice cut. *Corrected:* the item is gone; 「The chain」 and a table in §0 state the eight sites — three gained a cause, two lost it, three keep theirs (measured on both trees).
2. **The account of the script said more than the script prints.** 「Every piece that is a quote found verbatim」, where its run reports one piece not found, and the limits of the script were not stated. *Corrected* above.

**Review round 5 — PASS (tree `32c9695`; one P3; 6 minutes).** The reviewer checked the eight items of its list: the table of the eight sites row by row against the two logs, §1's account, the first probe's parenthetical, the script's counts and limits, the record of the fourth session, the rest of the diff, the book once over, and the unit tests. Its one P3: the script searched every `.py` file under `/tmp/opencode/t58-probe/` — the checker itself and the notes scripts among them — where the book says 「the probes' own text」; no found piece depended on them (47 of the 48 found pieces match in the logs or the touched sources; one, an input line of the YAML probe, only in that probe). *Corrected:* the script's glob narrowed to `probe_*.py`; its result is unchanged. The report is kept verbatim in `.omo/handoff/t58/oracle-round-5.md`.

**Passing round.** The fifth, on `32c9695`; the code it covers is at `6a1e1ae`. After it the tree changes only by this record and — once the pull request is open — by the slice's record in the ledger.
