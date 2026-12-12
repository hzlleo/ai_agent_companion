# T58 — the extension-tool header refusal states the rule and never the value, and a startup refusal reports a validation error by its places and rules

## Summary

1. Scope: ledger T58 (P3), found by the sweep of slice 20 and registered by it. One file of the configuration surface: `extensions_config.json`.
2. Two defects, measured: the validator's message for a malformed `{env:}` placeholder embeds the whole header value; and the startup wrapper reports a pydantic validation error with pydantic's own text, which repeats the input of the failing validator next to the error — so even the refusal that was written never to echo a value (「疑似直接写入密钥」) puts the end of an inline secret into the startup message and reason.
3. Fix: the refusal names the header and states the rule; `_wrap_config_invalid` reports a pydantic `ValidationError` through `format_validation_reason` — every error as 「位置: 规则」 — and any other exception as before.
4. Tests: one model case over four shapes, one loader case over five shapes, one control for a non-pydantic error, one for the `llm` section's path through the same wrapper. No existing assertion changes.
5. Documents: one sentence in 密钥规则 of `docs/backend/tools.md`.
6. Out of this slice: the seven other sites that put pydantic's `str(exc)` into a `reason` (§5); the run-time twin of this check already names the header only.
7. Commits as landed: ledger first (`d8d3ded`), this book (`c077362`), the change (`34d3dd1`), then the records of the review rounds — from `34d3dd1` to the commit that carries this sentence, every commit changes this book only — until the ledger's slice record.

## §0 Measured before the fix (main agent; tree `d8d3ded`)

The probes are under `/tmp/opencode/t58-probe/` (`probe_pre3.py`, `probe_pre4.py`), their outputs next to them (`probe_pre3.log`, `probe_pre4.log`). They build models in memory and read scratch files under `/tmp`; nothing in the repository is written. The secret is `sk-live-SECRET1234567890`; 「its end」 below means its last sixteen characters, `SECRET1234567890`.

**The code.**

- `backend/src/packages/harness/config/models.py:2375-2416` is `_validate_headers` of `HttpToolTargetModel`. The malformed-placeholder refusal (`:2398-2401`) renders, for the header `Authorization`, as 「扩展工具请求头 Authorization 的 {env:} 占位语法非法: 'Bearer sk-live-SECRET1234567890 {env:}'」 — the header's whole value at the end. The inline-secret refusal (`:2411-2415`) names the header and the limit only. The placeholder pattern is at `:2260`: `\{env:[A-Za-z_][A-Za-z0-9_]*\}`.
- `backend/src/packages/harness/config/loader.py:155-169` is `_wrap_config_invalid`: message 「配置解析失败（{source}）: {exc}」 and `details={"source": …, "reason": str(exc)}`. It has eight call sites — `:193`, `:198`, `:223`, `:250`, `:257`, `:543`, `:546`, `:553`. Two of them pass a pydantic `ValidationError`: `:553` (`except ValidationError`, the extensions load) and `:257` (the catch-all of `parse_llm_config_section`, which a container-level rule of `LlmConfig` reaches — that construction at `:505-510` sits in no `try`).
- `backend/src/packages/harness/config/validation_reason.py:19-40` is `format_validation_reason(exc, limit)`: 「位置: 规则」 for every error, no input. The loader uses it for the `llm` section (`loader.py:433`, `:461`) and the settings' startup refusal uses it with a limit of 2000 (`config/models.py:1765`).
- `backend/src/packages/harness/tools/extension_tools.py:1017-1021` is the same check at run time; its message renders as 「请求头 Authorization 的 {env:} 占位语法非法」 — the header's name only.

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
| a zero-output entry bound to a generating role | 「配置解析失败（config.yaml）: 1 validation error for LlmConfig / Value error, 输出为 0 的条目不能绑定生成角色: [('chat', 'dup')] [type=value_error, input_value={'models': [LlmModelEntry...dings': {'chat': 'dup'}}, input_type=dict] …」 | 「条目: Value error, 输出为 0 的条目不能绑定生成角色: [('chat', 'dup')]」 |

In the middle column pydantic's line breaks are written as 「 / 」; everything else is as the probe printed it. Neither the secret nor its end appeared on this path: pydantic prints the input of the failing validator — a field's own value, or a head of the constructor's arguments that stops before an entry's fields.

**Tests and documents.** `backend/src/tests/unit/test_extension_models.py:50-91` (three cases on the header rules) assert `ValidationError` only; `test_config_loader.py:393-405` (malformed JSON, a non-mapping top level) assert the code or the raise only; `test_config_loader.py:812-817` asserts `"[('chat', 'dup')]" in reason` and `:841-846` `"role_bindings.chat" in reason` — both fragments are in the formatter's output too. No test pins the text that changes. The three files `test_extension_models.py`, `test_config_loader.py`, `test_config_validation_reason.py` are 52 tests before the slice. `docs/backend/tools.md:120-130` (密钥规则) states the rules and quotes no message.

## §1 Design

- **The refusal** (`config/models.py`, the one `raise`): for the header `Authorization` it will read 「扩展工具请求头 Authorization 的 {env:} 占位语法非法；须写作 {env:VAR_NAME}（小写 env，变量名以字母或下划线开头、只含字母数字下划线）」. The header's name stays — it is how the operator finds the header — and the rule stated is the pattern at `:2260`.
- **The wrapper** (`config/loader.py::_wrap_config_invalid`): a pydantic `ValidationError` is reported as `format_validation_reason(exc, 2000)` in the message and in `details["reason"]`; any other exception keeps `str(exc)`. After the change the scratch file of §0 is refused with 「配置解析失败（<path>）: tools.0.http.headers: Value error, 扩展工具请求头 Authorization 的 {env:} 占位语法非法；须写作 {env:VAR_NAME}（…）」, and the two `llm` cases of §0 with 「配置解析失败（config.yaml）: 」 followed by the right-hand column of the second table. 「条目」 is the formatter's label for a rule that has no field — its convention wherever it is used.
- **Why the wrapper and not the text of pydantic:** pydantic prints the input of the failing validator next to every error, and no refusal inside a validator can stop that. The house already has the formatter; the `llm` section's own refusals and the settings' refusal report through it.
- **Why 2000:** the limit the settings' startup refusal uses (`config/models.py:1765`).
- **Document:** `docs/backend/tools.md`, 密钥规则 — one sentence: a refusal at load names the place and the rule; the value of a header never enters the startup error.
- **Not changed:** the run-time twin (`tools/extension_tools.py:1017-1021`); what the validator refuses and in which order.

## §2 Whitelist

`backend/src/packages/harness/config/models.py` (the one `raise` and its docstring), `backend/src/packages/harness/config/loader.py` (`_wrap_config_invalid` only), `backend/src/tests/unit/test_extension_models.py`, `backend/src/tests/unit/test_config_loader.py`, `docs/backend/tools.md` (密钥规则 only).

## §3 Tests

**Commands.** In `backend/`: `TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_extension_models.py src/tests/unit/test_config_loader.py src/tests/unit/test_config_validation_reason.py -q --asyncio-mode=auto -p no:cacheprovider` — 52 before the slice; `pixi run lint && pixi run typecheck`. The six consumer paths of the task-book template (`reply`, `stream_reply`, the tool loop, the compliance retry, `swipe`, `duty`) are not touched: no file under `packages/harness/chat/` changes.

**Cases.** In the expectations below 「the refusal」 is the validator's message as §1 states it, and 「the inline-secret refusal」 is 「扩展工具请求头 Authorization 疑似直接写入密钥；请改用 {env:VAR_NAME} 占位（值长度上限 32）」.

| Case | Arrangement | Expected |
|---|---|---|
| H1 (new, `test_extension_models.py`) `test_header_malformed_placeholder_refusal_states_the_rule_without_the_value` — parametrized over the first three rows of the first table and the fourth | `HttpToolTargetModel(url=…, headers={"Authorization": <the value>})` | one error, `loc == ("headers",)`, `msg` equals the whole string 「Value error, 」 + the refusal; the secret is nowhere in it |
| L1 (new, `test_config_loader.py`) `test_load_extensions_config_refusal_names_the_place_and_the_rule_not_the_value` — parametrized over the five rows of the first table | a scratch `extensions_config.json` under `tmp_path`, built as in §0 | `CONFIG_INVALID`; `details["source"]` names the file; `details["reason"]` equals the whole string 「tools.0.http.headers: Value error, 」 + the refusal (the last row: the inline-secret refusal); neither the secret nor its end is in `message` or in `reason` |
| L2 (new, `test_config_loader.py`) `test_load_extensions_config_non_mapping_keeps_the_plain_text` | `[1, 2]` as the file | `details["reason"] == "顶层结构非 mapping（实际 list）"` |
| L3 (new, `test_config_loader.py`) `test_llm_section_container_failure_names_the_place_and_the_rule` | `parse_llm_config_section` on an `llm` section whose binding target is `5` | `CONFIG_INVALID`; `details["reason"] == "role_bindings.chat: Input should be a valid string"` |
| existing | — | no assertion changes |

**Mutation matrix (written before the implementation).**

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | the refusal carries no value | `{header_value!r}` back in the `raise` | H1 — its three secret shapes |
| 2 | a validation error is reported by places and rules | `_wrap_config_invalid` back to `str(exc)` for every exception | L1 — its five shapes; L3 |
| 3 | another exception keeps its own text | the formatter applied to every exception | L2, and the existing `test_load_extensions_config_malformed_json_raises` |

**Observed** (main agent; the sandbox executor and the probes on the committed tree `34d3dd1`). The executor exports the committed tree, applies one mutation at a time to it and compares the failed set with 「must fail ∪ explained」; it runs the three files of the command above — 63 tests in the sandbox; the rest of the suite is not run under mutation. The real tree was untouched in every row.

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

The model alone still behaves as pydantic does: `str(exc)` of the model repeats the value's head and tail in `input_value=` — the end of the secret for `{env:1BAD}sk-live-…` and for the inline secret alone, a shorter fragment for the other two malformed shapes. The formatter's output carries none of it, and nothing on the load path puts pydantic's text into a message any more.

## §4 Acceptance (machine-checkable)

| What | Command | Expected |
|---|---|---|
| Unit, targeted | the command of §3 | exit 0 |
| Static | backend `pixi run lint && pixi run typecheck` | clean |
| Coverage | backend `pixi run coverage-gates` | every module group ≥ 80 % |
| Documents | backend `pixi run docs-truth && pixi run doc-counts` | clean |
| Root gates | `pixi run gates` | exit 0 |
| Mutations | the three rows of §3 | every row red for the stated reason |
| By hand | the two probes of §0, run again on the final tree | no shape puts the secret or its end into `message` or `details["reason"]` |
| Full chain | `verify-slice --with-seekdb --with-frontend --slice extension-header-echo` | 8/8 on the final tree |

## §5 Observations (not changed)

1. **Seven other sites put pydantic's `str(exc)` into a `reason`** — the first row of the second table in `docs/plans/review-residuals.md` §0.2. Each prints the input of the failing validator. A secret can reach them only through a URL that carries userinfo — the T59 decision.
2. **The run-time twin** (`tools/extension_tools.py:1017-1021`) detects `{env:` case-sensitively, the load-time validator case-insensitively: `{ENV:KEY}` is refused at load and would pass at run time unexpanded. Not this slice's defect.
3. **A header refused for its placeholder syntax is not examined for an inline secret in the same pass.** The operator fixes the placeholder and is refused again by 「疑似直接写入密钥」 if a literal secret remains — two steps, each naming the header.

## §6 Discipline

- Whitelist as §2. No `noqa`, `type: ignore`, skip, new dependency; no change to an implementation to make a test pass.
- Chinese Google-style docstrings, completely true; no slice or review reference in the code.
- Assert machine values: whole-string equality for a message or a reason, absence of the secret and of its end.
- **Never run the wizard in the real workspace**; the loader is driven with scratch files under pytest's `tmp_path`.

## §7 Review record

**Implementation (`34d3dd1`).** One implementer (deep-low) delivered the change from the book; its report named no disagreement between the book and the code, and the main agent read the diff against the whitelist and re-ran every gate. One thing the report did not contain and the gates found: H1's expectation was first written as two literals, and the prose-pin ratchet counts a fragment of implementation prose that stands alone in an assertion; the expectation became one literal. The matrix, the probes and the gates are recorded in §3.

**Next:** the implementation, the main agent's gates and matrix, then the first review round.
