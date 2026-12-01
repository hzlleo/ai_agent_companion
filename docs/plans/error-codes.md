# Structured tool error codes — taskbook

> **Review state:** drafted by a Plan Agent, then audited line-by-line by a second reviewer against `main` @ `230fe66` (AST scan of every `.error` assert, prose-pin enumeration, StrEnum probe on Python 3.12.16). Fifteen corrections applied; the three that matter: (1) the chat short-circuit must emit `UNREGISTERED_TOOL`, not a distinct code — a distinct code in the LLM JSON would leak the existence of owner-only tools, breaking the documented invariant in `tools.md:141-143`; (2) prose-pin lands at 71, not ≤70 — the third `wire 契约破坏` assertion lives in `test_wechat_gui_client.py:169`, outside this slice; (3) `test_search_tool.py:133/156` map to `ARGUMENT_VALIDATION_FAILED` / `LLM_REQUEST_FAILED`, not to business codes the draft named. The architecture decisions (D1 hybrid `str` + pattern, D3 verbatim propagation + eight runtime codes, D6 no validator, sequential slices) were confirmed.

> **Target path in repo:** `docs/plans/error-codes.md`
> **Draft written to:** `/tmp/opencode/plans/error-codes.md` (repo untouched)
> **Branch base:** `main` @ `230fe66` (PR #52 merged; tree byte-identical to `8c85b3e`, every line number below verified on it).
> **Hard constraints:** `docs/LEDGER.md` §2 in full — 1.1–1.8, 2.1–2.3, 3.1–3.6, 4.1–4.3, 15.1–15.4, 20.

---

## 0. Background and scope

### 0.1 Verified current state

`ToolResultModel` is the process-internal result envelope for tool execution:

| Field | Type | Notes |
|---|---|---|
| `tool` | `str` | echo of the tool name |
| `ok` | `bool` | False = failure |
| `result` | `dict[str, Any]` | empty on failure |
| `error` | `str \| None` | human/LLM-readable Chinese text; None on success |
| `latency_ms` | `int` | epoch-ms delta; failure paths also timed |

Location: `backend/src/packages/harness/tools/tool_models.py:80-97`. The docstring explicitly declares three normalized failure classes: unknown tool, argument validation failure, executor exception, under a "never throws" contract.

**Correction to the brief:** `extension_tools.py` does **not** construct `ToolResultModel` directly. Its runtime failures raise `BusinessException(INTERNAL_ERROR, ...)` through `_extension_error` (`extension_tools.py:180-193`), which the registry normalizes at `registry.py:211-212`. Only the registry, the chat local short-circuit, and the sandbox/browser clients are direct `ToolResultModel(ok=False, ...)` constructors.

#### All production failure producers (verified)

| Producer | Site | Failure classes | Currently reaches `ToolResultModel` via |
|---|---|---|---|
| `ToolRegistry.execute` | `registry.py:201-215`, `_failure` `:268-285` | unregistered tool / argument validation (pydantic `ValidationError`) / validator self-defect / executor `BusinessException` / executor exception | direct |
| `ChatService._tool_loop` short-circuit | `chat/service.py:1706-1710` | tool name outside the round's executable set | direct (local model) |
| `ToolSandboxClient.invoke` | `sandbox.py:179-213`, `_failure` `:228-243` | token missing / unreachable / non-200 / wire contract broken / remote tool failed | direct |
| `BrowserSidecarClient.invoke` | `browser.py:193-227`, `_failure` `:242-257` | token missing / unreachable / non-200 / wire contract broken / remote tool failed | direct |
| `extension_tools.build_extension_tool` runtime | `_render_placeholders` `:1024-1046`, `_extract_result` `:1076-1083`, `_execute_http_call` `:1150-1177` | placeholder missing / placeholder newline / response too large / timeout / transport / non-2xx / invalid JSON / result_path miss | **indirect** via `BusinessException` → registry |
| `search` / `look_at` tools | `search/search_service.py`, `multimodal/look_at.py` | existing `ErrorCode` / `SEARCH_BUDGET_EXCEEDED` / `SEARCH_DISABLED` business codes | **indirect** via `BusinessException` → registry |
| sandbox/browser proxy executors | `sandbox.py:287-295`, `browser.py:384-392` (the `_execute` closures) | client `ok=False` → `BusinessException(INTERNAL_ERROR)` | **indirect** via `BusinessException` → registry |

`douyin_client.py:96-101` is a **consumer** of `ToolResultModel.error` text (raises `CHANNEL_API_ERROR`), not a producer.

#### Consumers (verified)

| Consumer | Site | Reads `error`? | Reads `error_code` today? | Action in this slice |
|---|---|---|---|---|
| chat LLM tool loop | `chat/service.py:431-459` (`model_dump()` → tool message) | yes (whole JSON) | no | add code to the JSON automatically; keep text |
| duty LLM tool loop | `duty/duty_prompts.py:145-163` (`model_dump()` → tool message) | yes (whole JSON) | no | same |
| duty report persistence | `duty/duty_service.py:370-390` (`details["steps"] = [step.model_dump() ...]`) | yes (JSON) | no | additive field; no DB migration |
| logs | `registry.py:203,214,255,260`; clients `logger.warning` | text prefix | no | add `error_code` to failure log fields |
| frontend | none — `ToolResultModel` is not in `frontend/src/types`, not in `dtoSchemas.json`, not in `export_dto_schemas.py` | no | no | no change |
| CLI | `chat/cli.py` only catches `BusinessException`; does not execute/print tool results | no | no | no change |
| douyin channel | `douyin_client.py:96-101` | yes (text) | no | keep text fallback; code-based mapping is a follow-up (non-goal) |

#### Test surface (measured on `main` @ `230fe66`)

- Raw `.error` substrings in `backend/src/tests/unit/`: **342** (includes `.errors()`, `error_code`, fake attributes, dict keys).
- AST assert nodes referencing `.error` (not `.errors()`) inside `test_*` functions: **112** (all functions: 114). Measured by `/tmp/opencode/review/scan_error_asserts.py`; six counting variants span 110–115, none gives 117 — the first draft's 117 was wrong.
- Of the 112: **70** are in the 11 tool-boundary files; **42** are HTTP/runner/dreaming/channel surfaces outside this slice.
- Of the 70: **67** assert `ToolResultModel.error`; **3** assert `DutyReportModel.error` (`test_duty_service.py:371,391,411`) and stay out of scope.
- Per-file counts are in §3.3.

#### Prose-pin gate (measured)

`pixi run python scripts/prose_pin_check.py --top 500` reports **75** prose-bucket entries. Tool-failure text entries directly removed by this slice:

| Literal | Count in bucket | Site(s) | Removing assertion |
|---|---|---|---|
| `wire 契约破坏` | 1 entry (x3) | `test_tools_browser_sidecar_client.py:194` | migrate to `BROWSER_WIRE_INVALID` |
| `token 未配置` | 1 entry (x2) | `test_tools_sandbox_client.py:91`, `test_tools_browser_sidecar_client.py:93` | migrate to `SANDBOX_TOKEN_MISSING` / `BROWSER_TOKEN_MISSING` |
| `sidecar 不可达` | 1 entry | `test_tools_browser_sidecar_client.py:187` | migrate to `BROWSER_UNREACHABLE` |
| `sidecar 工具执行失败` | 1 entry | `test_tools_browser_sidecar_client.py:168` | migrate to `BROWSER_TOOL_FAILED` |
| `沙盒工具执行失败` | 1 entry | `test_tools_sandbox_client.py:168` | migrate to `SANDBOX_TOOL_FAILED` |

Expected baseline after migration: **71** (75 − 4). It may only go down; never up. `wire 契约破坏` (x3) is **not** removed: its third assertion is `test_wechat_gui_client.py:169` against `wechat_gui_client.py`'s own `BusinessException` (implementation text `:207` stays), outside this slice.

#### Branch / PR state (verified)

- `HEAD = 230fe66` on `main` (PR #52 merged).
- `origin/main = e92cf34`; merge-base is `e92cf34`; PR #52 is 8 commits ahead.
- PR #52 rewrites `extension_tools.py` (schema compiler) and `registry._validate_args` (S1 boundary split). This slice touches both. **Do not develop this slice on old `main`.**

### 0.2 Problem

Tool failures are observable only through Chinese prose (`ToolResultModel.error`). Tests therefore pin implementation wording; the prose-pin ratchet carries tool-error entries. There is no machine-readable failure code, so logs, duty persistence, LLM feedback, and tests cannot classify failures without parsing text.

### 0.3 Goals

1. Add a machine-readable, bounded `error_code` to `ToolResultModel` for every production failure path.
2. Keep `error` text for LLM recovery and human diagnostics.
3. Make every existing tool-failure test assert a machine code instead of prose where the prose is not itself an invariant.
4. Lower the prose-pin baseline (75 → 71), never raise it.
5. Preserve the "execute/invoke never throws" contract and all HTTP API behavior.

### 0.4 Non-goals

- No change to `ErrorCode`, `BusinessException` semantics, or HTTP status mapping.
- No `error_code` on `ExtensionSkippedToolModel` (assembly skip reasons are startup diagnostics, not tool-execution results).
- No frontend type/DTO changes (not a wire surface).
- No DB migration (duty `details` is JSON; additive field).
- No new retry/backoff policy, no prompt-template rewrites.
- No code-based mapping in `douyin_client` (follow-up).

### 0.5 Resolved assumptions

- `error_code` is **not** a closed enum field; it is a bounded string whose canonical tool-mechanical vocabulary is a new `ToolErrorCode` enum, and whose business-failure values are the already-structured `BusinessException.code` values (see §1.1).
- `error_code` is included in LLM feedback JSON (it is a stable recovery hint; the text is preserved).
- Extension runtime failures change their `BusinessException.code` from `INTERNAL_ERROR` to specific `ToolErrorCode` values, so the registry can propagate specificity. Assembly-time `_extension_error` stays `INTERNAL_ERROR` (it never reaches `ToolResultModel`).
- The tool boundary is the root-fix point; producer services keep their existing HTTP-facing `ErrorCode` values.

---

## 1. Design decisions (Q1–Q4, Q6)

### 1.1 Q1 — type and ownership of `error_code`

**Decision: (a) + bounded pass-through.** Define `ToolErrorCode(StrEnum)` in `backend/src/packages/harness/tools/tool_models.py` (the Unit file that owns `ToolResultModel`). The model field is `error_code: str | None` with a strict machine-code pattern and a 64-char cap:

```python
error_code: str | None = Field(
    default=None,
    pattern=r"^[A-Z][A-Z0-9_]{0,63}$",
    description="失败错误码（机器值——ToolErrorCode 或传播的 BusinessException.code；成功为 None）",
)
```

**Why this and not the alternatives:**

| Option | Verdict | Reason |
|---|---|---|
| (b) reuse `ErrorCode` | reject | `ErrorCode` is an HTTP API vocabulary with `http_status`; tool execution is in-process. Several real tool codes are not `ErrorCode` members (`SEARCH_BUDGET_EXCEEDED`, `SEARCH_DISABLED`) — these are `str` constants because `search_service.py:81-82` notes `core/errors.py` was outside that slice's allowed file list, i.e. a historical scope limit, not a design principle. Folding them into `ErrorCode` needs `http_status` + an i18n 1:1 entry + the owner's three-option ruling and is an explicit follow-up, not part of this slice. Reusing `ErrorCode` here would force HTTP semantics into the tool boundary or lose codes. |
| (a) closed `ToolErrorCode` field | reject as the field type | Executor `BusinessException.code` is already a structured machine value and is the most specific signal (search budget vs provider failure). Coercing it to a generic `EXECUTOR_ERROR` loses information and reintroduces prose pins. A closed enum field would also require duplicating every foreign business code into the tool enum. |
| (c) free `str` with no vocabulary | reject alone | No canonical constants; typos and prose leak into a field meant to be machine-readable. |
| **(a)+pass-through (chosen)** | accept | `ToolErrorCode` gives a canonical, testable vocabulary for failures the tool layer itself originates. `BusinessException.code` is propagated as-is because it is already structured. The `pattern` prevents prose from entering `error_code`; the registry sanitizes unknown values (see §1.7). This matches the existing `llm_models.error_code: str | None` and `usage.error_code: str | None` convention. |

**Ownership:** `tool_models.py`. Do not create a new `tools/error_codes.py`; the enum is the value domain of the model in the same Unit file. Do not re-export it from other modules (LEDGER 15.1).

**Enum members (closed set for tool-originated failures):**

```python
class ToolErrorCode(StrEnum):
    # Registry mechanics.
    UNREGISTERED_TOOL = "UNREGISTERED_TOOL"
    ARGUMENT_VALIDATION_FAILED = "ARGUMENT_VALIDATION_FAILED"
    ARGUMENT_VALIDATION_ERROR = "ARGUMENT_VALIDATION_ERROR"
    EXECUTOR_ERROR = "EXECUTOR_ERROR"
    # Extension HTTP runtime (assembly errors stay INTERNAL_ERROR and never reach ToolResultModel).
    EXTENSION_PLACEHOLDER_MISSING = "EXTENSION_PLACEHOLDER_MISSING"
    EXTENSION_PLACEHOLDER_INVALID = "EXTENSION_PLACEHOLDER_INVALID"
    EXTENSION_TIMEOUT = "EXTENSION_TIMEOUT"
    EXTENSION_TRANSPORT_ERROR = "EXTENSION_TRANSPORT_ERROR"
    EXTENSION_HTTP_STATUS = "EXTENSION_HTTP_STATUS"
    EXTENSION_RESPONSE_TOO_LARGE = "EXTENSION_RESPONSE_TOO_LARGE"
    EXTENSION_INVALID_JSON = "EXTENSION_INVALID_JSON"
    EXTENSION_RESULT_PATH_MISSING = "EXTENSION_RESULT_PATH_MISSING"
    # Sandbox client (direct ToolResultModel producer).
    SANDBOX_TOKEN_MISSING = "SANDBOX_TOKEN_MISSING"
    SANDBOX_UNREACHABLE = "SANDBOX_UNREACHABLE"
    SANDBOX_HTTP_STATUS = "SANDBOX_HTTP_STATUS"
    SANDBOX_WIRE_INVALID = "SANDBOX_WIRE_INVALID"
    SANDBOX_TOOL_FAILED = "SANDBOX_TOOL_FAILED"
    # Browser sidecar client (direct ToolResultModel producer).
    BROWSER_TOKEN_MISSING = "BROWSER_TOKEN_MISSING"
    BROWSER_UNREACHABLE = "BROWSER_UNREACHABLE"
    BROWSER_HTTP_STATUS = "BROWSER_HTTP_STATUS"
    BROWSER_WIRE_INVALID = "BROWSER_WIRE_INVALID"
    BROWSER_TOOL_FAILED = "BROWSER_TOOL_FAILED"
```

Business codes intentionally **not** in `ToolErrorCode`: `VALIDATION_ERROR`, `PERSONA_CONTEXT_REQUIRED`, `LLM_CALL_FAILED`, `LLM_REQUEST_FAILED`, `LLM_API_KEY_MISSING`, `SEARCH_BUDGET_EXCEEDED`, `SEARCH_DISABLED`, `CONFIG_INVALID`. They are propagated from `BusinessException.code` by the registry (see §1.4).

### 1.2 Q2 — keep or remove `error` text

**Decision: keep `error` unchanged.** Evidence:

- `chat/service.py:456` and `duty/duty_prompts.py:161` serialize `result.model_dump()` into the tool-role message; the LLM consumes the JSON, including `error`, to choose its next action.
- `chat/service.py:447-455` uses `result.result.get("text")` on success; failures always take the JSON path.
- `douyin_client.py:96-101` reads `outcome.error` as human-readable diagnosis for `CHANNEL_API_ERROR`.

`error` is the LLM-facing explanation; `error_code` is the machine classification. Neither replaces the other. Do not remove or reformat `error`. Do not add `error_code` as a replacement in prompts.

### 1.3 Q3 — `BusinessException.code` → `error_code`

**Decision: propagate `str(exc.code)`; do not normalize to a generic executor error.** The registry's `except BusinessException` branch becomes:

```python
except BusinessException as exc:
    code = self._normalize_business_code(str(exc.code))
    return self._failure(name, started_ms, code, f"{exc.code}: {exc.message}")
```

Rules:

- If `str(exc.code)` matches the machine-code pattern, it is used verbatim. This preserves `PERSONA_CONTEXT_REQUIRED`, `VALIDATION_ERROR`, `SEARCH_BUDGET_EXCEEDED`, `SEARCH_DISABLED`, etc.
- If it does not match, fall back to `ToolErrorCode.EXECUTOR_ERROR` and log the original code. This protects the "never throws" contract from a malformed business code hitting the pydantic `pattern`.
- Extension/sandbox/browser producers raise `BusinessException` with a `ToolErrorCode` member so the propagated value is in the tool vocabulary.
- Non-`BusinessException` exceptions → `ToolErrorCode.EXECUTOR_ERROR`.
- `asyncio.CancelledError` is a `BaseException`, not caught; cancellation is not a tool failure.

**Why not normalize all business errors to `EXECUTOR_ERROR`:** it discards specific, already-structured causes and forces tests to keep asserting prose (e.g., search budget vs provider failure). It also makes logs less actionable.

### 1.4 Q4 — consumer surfaces

| Surface | Action | Detail |
|---|---|---|
| chat tool loop (`chat/service.py:431-459`) | **sync (automatic)** | `model_dump()` includes `error_code`; no code change beyond the model field. Keep `error`. Add a test that failure feedback JSON contains both fields. |
| duty tool loop (`duty/duty_prompts.py:145-163`) | **sync (automatic)** | same; update `docs/backend/duty.md` shape and the `details` example. |
| duty persistence (`duty/duty_service.py:370-390`) | **no migration** | `details["steps"]` is JSON; additive field. Old rows lack it and decode with `None`. Update the docs example. |
| logs (`registry.py`, `sandbox.py`, `browser.py`, `extension_tools.py`) | **sync (add field)** | Add `error_code={}` to failure warnings/debug. Do not log full payloads; existing truncation stays. |
| frontend | **no change** | `ToolResultModel` is not in `dtoSchemas.json`, `export_dto_schemas.py`, or `frontend/src/types`. Confirm `surface-check` stays green (it only scans `app/api/` route models). |
| CLI (`chat/cli.py`) | **no change** | It does not execute or render tool results. |
| douyin channel (`douyin_client.py:96-101`) | **no change (text fallback)** | Keep reading `error`; optional future mapping from `error_code` to `CHANNEL_TOKEN_MISSING`/`CHANNEL_API_ERROR` is a non-goal. |
| `ExtensionRegistrationReportModel.skipped` | **no change** | Assembly failures stay text-only; they never reach `ToolResultModel`. |

### 1.5 Q6 — serialization / compatibility

- `ToolResultModel` is **not** an HTTP wire DTO. It is embedded in `DutyStepModel` (`duty_models.py:90-96`) and persisted as JSON in the memory episode `details`; it is returned by the internal `ChatService.execute_call`.
- Adding `error_code` is backward-compatible: default `None`, old persisted JSON decodes, no DB migration.
- No frontend contract regeneration is required. `surface-check` does not scan this model.
- `error_code` is included in `model_dump()` and therefore in LLM feedback and duty persistence. This is intentional.
- The pydantic `pattern` is a contract guard; the registry sanitizes before construction so `execute` cannot throw on a malformed business code.
- **No `model_validator` enforcing `ok=False ⇒ error_code is not None`.** Reasons: historical duty `details` JSON has no such key; a validator would add a raise point to the never-raises contract; the invariant is audited in V by grep over every `ToolResultModel(ok=False` site plus the full test run. It may be added as a follow-up once every producer sets a code.

### 1.6 Q5 — test migration policy (summary; details in §3)

1. **Migrate to code** when the assertion currently pins a registry/client/extension failure phrase. Assert `result.error_code == ToolErrorCode.X` (StrEnum equality with the stored string works) or `== ErrorCode.X` / `== "SEARCH_BUDGET_EXCEEDED"` for propagated business codes.
2. **Keep text** only when the text itself is the invariant: (a) the unregistered-tool result must not echo the tool list (`test_tools_registry.py:144-145`); (b) the response snippet/ENDMARK must not leak (`test_extension_tools.py:242`); (c) a provider-specific detail such as `UnicodeEncodeError` (`test_extension_tools.py:301`) may remain as a short detail assertion.
3. **Extend** success-path `error is None` assertions to also assert `error_code is None`.
4. **Out of scope:** `DutyReportModel.error` (`test_duty_service.py:371,391,411`) and all HTTP API/runner/dreaming `.error` assertions.
5. **Prose-pin:** migrate the four removable entries in §0.1; run `--gate` before and after; set the baseline to the measured value (71), never higher.

### 1.7 Invariants and safety

- `ToolRegistry.execute` and the three client `invoke` methods still never raise for ordinary failures. The new `error_code` construction must not introduce a raise path. The registry sanitizes unknown business codes before constructing the model.
- `ToolResultModel.error_code` is machine-only: uppercase snake, ≤64 chars, no spaces/CJK. The pattern rejects prose at construction in tests and tools.
- No secrets in codes. Codes are fixed enum values or business codes, never user input.
- The unregistered-tool text still does not echo the available tool list (R4-7 decision).
- `ToolErrorCode` is not an HTTP `ErrorCode`; `BusinessException.http_status` returns the default 400 for it. This is acceptable because these exceptions are caught inside tool execution and never reach the HTTP handler. Document this in `tool_models.py`.

---

## 2. Implementation checklist (file:line)

> Every slice is test-first. Implementer subagents do not run git; the main agent commits. Do not touch files outside the slice whitelist.

### 2.1 C0 — taskbook and ledger

| File | Change |
|---|---|
| `docs/plans/error-codes.md` | add this taskbook (copy from `/tmp/opencode/plans/error-codes.md`) |
| `docs/LEDGER.md` | add the slice row/status: "structured tool error codes — planned / in progress", with the branch and verification placeholders |

### 2.2 C1 — model, registry, chat local short-circuit (S1)

| File:line | Change |
|---|---|
| `backend/src/packages/harness/tools/tool_models.py:23-34` | add `from enum import StrEnum` |
| `tool_models.py:36-46` | add `ToolErrorCode` to `__all__` |
| `tool_models.py:48-49` (after `ToolExecutor`) | add `ToolErrorCode` enum with the §1.1 members and a Google-Style Chinese docstring; plain `StrEnum`, no `__str__`/`__format__` override (Python 3.12.16 probed: `str()`, f-string and `format()` all yield the value) so `str(member)` is the value |
| `tool_models.py:80-97` | add `error_code` field with `pattern=r"^[A-Z][A-Z0-9_]{0,63}$"` (the bound lives in the pattern; no separate `max_length`), default `None`; update the class docstring (failure classes + code/text split) |
| `backend/src/packages/harness/tools/registry.py:200-221` | unregistered → `_failure(..., ToolErrorCode.UNREGISTERED_TOOL, text)`; business exception → `_normalize_business_code(str(exc.code))` + unchanged text; generic exception → `ToolErrorCode.EXECUTOR_ERROR`; add `error_code` to log fields |
| `registry.py:238-266` | change `_validate_args` to return `tuple[dict[str, Any] | None, ToolErrorCode | None]`; `ValidationError` → `ARGUMENT_VALIDATION_FAILED`; other `Exception` → `ARGUMENT_VALIDATION_ERROR`; keep the same user-facing text; logs carry the code |
| `registry.py:268-285` | `_failure(name, started_ms, error_code, error)`; construct `ToolResultModel(..., error_code=error_code, error=error)` |
| `registry.py` (new helper near `_failure`) | `_normalize_business_code(raw: str) -> str`: return `raw` if it matches `^[A-Z][A-Z0-9_]{0,63}$`, else log and return `ToolErrorCode.EXECUTOR_ERROR.value` |
| `backend/src/packages/harness/chat/service.py:389-390` | import `ToolErrorCode` |
| `chat/service.py:1706-1710` | add `error_code=ToolErrorCode.UNREGISTERED_TOOL` to the local short-circuit result. **Same code as an unregistered tool, never a distinct one**: `tools.md:141-143` documents that the short-circuit feedback is indistinguishable from the unregistered path so the existence of owner-only tools does not leak; with `error_code` now inside the LLM JSON, a distinct code would let the model tell "hidden" from "absent". Guard: `test_chat_core_memory.py:446/513/550` add `'"error_code":"UNREGISTERED_TOOL"' in feedback` (the existing `:447 "可用" not in` is the text-level twin) |
| `backend/src/tests/unit/test_tools_error_codes.py` (new) | async tests: enum values are uppercase snake; `ToolResultModel` default `error_code is None`; prose is rejected; `model_dump()` includes the field; `ToolErrorCode` is a `str` |
| `backend/src/tests/unit/test_tools_registry.py` | migrate the 10 registry failure assertions to codes (§3.3); keep the two security negatives; add `error_code is None` to the success case; extend the existing parametrized `test_validate_args_validator_bug_isolated` (`:269`, already covers KeyError/AttributeError/IndexError/ZeroDivisionError/RecursionError) with `error_code == ARGUMENT_VALIDATION_ERROR` — do not add a new test |
| `backend/src/tests/unit/test_core_memory_tool.py:118,129` | assert `error_code == "PERSONA_CONTEXT_REQUIRED"` / `ToolErrorCode.ARGUMENT_VALIDATION_FAILED` |
| `backend/src/tests/unit/test_duty_service.py:438` | assert `error_code == ToolErrorCode.UNREGISTERED_TOOL` in addition to the short text |

**TDD red probe:** `cd backend && pixi run red-probe --symbol packages.harness.tools.registry:ToolRegistry.execute --tests tests/unit/test_tools_registry.py::<new_code_test>` must print `RED` before implementation.

### 2.3 C2 — sandbox and browser producers (S2a)

| File:line | Change |
|---|---|
| `backend/src/packages/harness/tools/sandbox.py:179` | `SANDBOX_TOKEN_MISSING` |
| `sandbox.py:192` | `SANDBOX_UNREACHABLE` |
| `sandbox.py:199` | `SANDBOX_HTTP_STATUS` |
| `sandbox.py:208` | `SANDBOX_WIRE_INVALID` |
| `sandbox.py:210-214` | `SANDBOX_TOOL_FAILED` (keep `wire.error` text) |
| `sandbox.py:228-243` | `_failure` takes the code; construct with `error_code` |
| `sandbox.py:287-295` | proxy raises `BusinessException(code=outcome.error_code or ToolErrorCode.SANDBOX_TOOL_FAILED, message=...)`; keep the message text |
| `sandbox_models.py:155-170` | update the protocol docstring: failure now carries `error_code` |
| `backend/src/packages/harness/tools/browser.py:193,206,213,222,224-228,242-257` | mirror sandbox with `BROWSER_*` codes |
| `browser.py:384-392` | proxy propagates `outcome.error_code` or `BROWSER_TOOL_FAILED` |
| `browser_models.py:165-180` | update the protocol docstring |
| `backend/src/tests/unit/test_tools_sandbox_client.py` | migrate 7 assertions to `SANDBOX_*` codes; extend success `error_code is None` |
| `backend/src/tests/unit/test_tools_sandbox_registry.py` | migrate 4 proxy assertions to codes; extend the success tuple |
| `backend/src/tests/unit/test_tools_sandbox_bili.py` | migrate 4 assertions to codes |
| `backend/src/tests/unit/test_tools_browser_sidecar_client.py` | migrate 7 assertions to `BROWSER_*` codes (removes 4 prose entries) |
| `backend/src/tests/unit/test_tools_browser_sidecar_registry.py` | migrate 3 assertions to codes |

**TDD red probe:** `--symbol packages.harness.tools.sandbox:ToolSandboxClient.invoke` and `--symbol packages.harness.tools.browser:BrowserSidecarClient.invoke` with the new code assertions; each must be `RED` before implementation.

### 2.4 C3 — extension runtime producers (S2b)

| File:line | Change |
|---|---|
| `backend/src/packages/harness/tools/extension_tools.py:180-193` | keep `_extension_error` for assembly (INTERNAL_ERROR) and fix its docstring: it says the registry normalises to `ok=False`, but assembly errors are caught by `extension_registry.py:93` into the skipped report and never pass through `ToolRegistry`; add `_extension_runtime_error(tool_name, code, message)` returning `BusinessException(code=code, message=f"扩展工具 {tool_name} {message}")` |
| `extension_tools.py:1024-1046` | missing arg → `EXTENSION_PLACEHOLDER_MISSING`; newline → `EXTENSION_PLACEHOLDER_INVALID` |
| `extension_tools.py:1076-1083` | `EXTENSION_RESULT_PATH_MISSING` |
| `extension_tools.py:1150-1157` | response over cap → `EXTENSION_RESPONSE_TOO_LARGE` |
| `extension_tools.py:1158-1161` | timeout → `EXTENSION_TIMEOUT` |
| `extension_tools.py:1162-1165` | transport/URL/Unicode → `EXTENSION_TRANSPORT_ERROR` |
| `extension_tools.py:1168-1173` | non-2xx → `EXTENSION_HTTP_STATUS` (keep the status + truncated snippet in the text) |
| `extension_tools.py:1174-1177` | invalid JSON → `EXTENSION_INVALID_JSON` |
| `backend/src/tests/unit/test_extension_tools.py` | migrate runtime assertions (15) to codes; keep `ENDMARK` and `UnicodeEncodeError` details; update the `INTERNAL_ERROR:` prefix assertions to the specific code prefix (`EXTENSION_*`) |

**TDD red probe:** `--symbol packages.harness.tools.extension_tools:_execute_http_call --tests tests/unit/test_extension_tools.py::<new_code_test>` must be `RED` before implementation.

### 2.5 C4 — residual test migration, docs, baselines (S3)

| File:line | Change |
|---|---|
| `backend/src/tests/unit/test_look_at_tool.py:139-140,181-182,190` | `error_code == "VALIDATION_ERROR"` / `"CONFIG_INVALID"`; unregistered → `UNREGISTERED_TOOL`; keep a short detail assertion only where it is a real detail |
| `backend/src/tests/unit/test_extension_tools.py:210-228` | a failure case that binds `error = result.error` to a local first (so it is not in the 70); add `result.error_code == ToolErrorCode.EXTENSION_HTTP_STATUS` |
| `backend/src/tests/unit/test_look_at_tool.py:145-166` | two cases asserting only `ok is False`; add `error_code == ToolErrorCode.ARGUMENT_VALIDATION_FAILED` |
| `backend/src/tests/unit/test_search_tool.py:133,145,156` | `ARGUMENT_VALIDATION_FAILED` / `"SEARCH_BUDGET_EXCEEDED"` / `ErrorCode.LLM_REQUEST_FAILED` respectively (see §3.3) as appropriate; extend the success `error_code is None`; keep `provider` only if it is the actual detail |
| `docs/backend/tools.md:138-144` | add one sentence next to the documented short-circuit invariant: its `error_code` is `UNREGISTERED_TOOL`, the same as an unregistered tool (pairs with the §2.2 chat rule) |
| `docs/backend/tools.md:201-206` | replace the prose-only error semantics with a code table: `UNREGISTERED_TOOL`, `ARGUMENT_VALIDATION_FAILED`, `ARGUMENT_VALIDATION_ERROR`, `EXECUTOR_ERROR`, `EXTENSION_*`, plus the `BusinessException.code` pass-through rule |
| `docs/backend/duty.md:12,39` and the `details` example near `:122-140` | add `error_code` to the `ToolResultModel` shape and the persisted `steps` example; note additive JSON compatibility |
| `docs/backend/tools-sandbox.md:28` | document `SANDBOX_*` codes and proxy propagation |
| `docs/backend/tools-browser.md:28` | document `BROWSER_*` codes and proxy propagation |
| `docs/backend/chat.md:274` (tool-feedback section) | note that failure feedback carries `error` + `error_code`; no prompt-template change |
| `scripts/.prose_pin_baseline.json` | set `prose_pin_count` to the measured value (71) after `--gate` passes; if the measured value is not 71, stop and re-verify, never adjust the baseline to match |
| `scripts/.assertion_baseline.json` | `python scripts/assertion_freeze.py --update` after review (new tests raise the count; the gate reds on decreases, and new files are red until updated) |
| `docs/LEDGER.md` | record the slice result, commands, and canonical evidence sha8 (evidence files are not committed) |

**Acceptance:** `pixi run gates` 0 with the prose-pin baseline at 71.

---

## 3. Test migration

### 3.1 Classification counts (authoritative for this plan)

| Class | Count | Treatment |
|---|---|---|
| AST assert nodes referencing `.error` in unit tests (`test_*` functions) | 112 | measured (70 tool-boundary + 42 outside) |
| Assert lines referencing `.error` (not `.errors()`) | 114 | measured |
| In tool-boundary files | 70 | this slice |
| Assert `ToolResultModel.error` | 67 | migrate/keep/extend |
| Assert `DutyReportModel.error` | 3 | out of scope |
| Non-tool `.error` assertions (HTTP/runner/dreaming/channel) | 47 | out of scope |
| **Tool-result assertions to migrate to codes** | **60** | C1–C4 |
| **Tool-result assertions to keep as text invariants** | **3** | security/detail only |
| **Success-path assertions to extend with `error_code is None`** | **4** | C1/C2/C4 |
| **Prose-pin entries removed** | **4** | baseline 75 → 71 (`wire 契约破坏` stays: third site is wechat_gui, out of scope) |

> The brief's "141" is a raw-estimate figure. The measured AST/assert-line numbers above are the authoritative classification; the implementation must re-run the same AST scan and attach the counts to the slice evidence. Do not silently reclassify.

### 3.2 Migration rules

1. Never weaken a failure assertion to a mere `error is not None`. Replace the prose with a code equality and, only where it adds information, a short detail substring.
2. Never assert a long Chinese sentence when a `ToolErrorCode` member exists.
3. For propagated business codes, assert the exact string (`ErrorCode.X` or the search code literal). These are already machine tokens and are counted in the `field_or_code` bucket, not prose.
4. Keep the two unregistered-tool security negatives (`"可用" not in error`, `"echo" not in error`) and the `ENDMARK` no-snippet check. These are invariants, not prose pins (their literals are also below the 8-char threshold).
5. Success-path `error is None` must be paired with `error_code is None`.
6. All tests stay `async def` and use existing fixtures; no real network/config (LEDGER 1.4/1.6).
7. Do not change implementation behavior to make a migration pass; if a code is missing, add it at the producer (root fix).

### 3.3 Per-file migration table

| File | Assert lines on `.error` | Migrate to code | Keep invariant | Extend `error_code is None` | Out of scope | Notes |
|---|---:|---:|---:|---:|---:|---|
| `test_tools_registry.py` | 13 | 10 | 2 | 1 | 0 | unregistered / arg-validation / business / executor; keep no-tool-list echo |
| `test_extension_tools.py` | 15 | 14 | 1 | 0 | 0 | runtime `EXTENSION_*`; keep ENDMARK / UnicodeEncodeError detail |
| `test_tools_sandbox_client.py` | 8 | 7 | 0 | 1 | 0 | `SANDBOX_*`; removes `token 未配置` / `沙盒工具执行失败` prose entries |
| `test_tools_sandbox_registry.py` | 5 | 4 | 0 | 1 | 0 | proxy propagation |
| `test_tools_sandbox_bili.py` | 4 | 4 | 0 | 0 | 0 | proxy propagation |
| `test_tools_browser_sidecar_client.py` | 7 | 6 | 0 | 1 | 0 | `BROWSER_*`; removes `token 未配置` / `sidecar 不可达` / `sidecar 工具执行失败` (`wire 契约破坏` survives via wechat_gui); `:148 error is None` is a success path → extend |
| `test_tools_browser_sidecar_registry.py` | 3 | 3 | 0 | 0 | 0 | proxy propagation |
| `test_look_at_tool.py` | 5 | 5 | 0 | 0 | 0 | `VALIDATION_ERROR` / `CONFIG_INVALID` / `UNREGISTERED_TOOL` |
| `test_search_tool.py` | 4 | 3 | 0 | 1 | 0 | `:133` → `ARGUMENT_VALIDATION_FAILED` (`test_invalid_query_args_isolated` is an args_model validation failure, not a business code); `:145` → `"SEARCH_BUDGET_EXCEEDED"`; `:156` → `ErrorCode.LLM_REQUEST_FAILED`. No `SEARCH_DISABLED` assertion exists in this file |
| `test_core_memory_tool.py` | 2 | 2 | 0 | 0 | 0 | `PERSONA_CONTEXT_REQUIRED` / `ARGUMENT_VALIDATION_FAILED` |
| `test_duty_service.py` | 4 | 1 | 0 | 0 | 3 | `report.error` stays out of scope |
| **Total** | **70** | **59** | **3** | **5** | **3** | |

### 3.4 Prose-pin execution

- Before: `pixi run python scripts/prose_pin_check.py --gate` (expects 75 baseline).
- After C2/C4: `pixi run python scripts/prose_pin_check.py --top 500` must show no tool-failure prose entries from §0.1.
- Update `scripts/.prose_pin_baseline.json` to the measured `prose_pin_count` (expected exactly 71; if the count differs, stop and re-verify, do not adjust the baseline to match; if it is genuinely lower because an extra entry became unreachable, record the lower value).
- Re-run `pixi run gates`; the tail marker `[prose_pin_check] 报告完成` must appear. Never raise the baseline to hide a new prose pin.

---

## 4. Acceptance criteria (machine DoD)

### 4.1 Per-slice

| Slice | Acceptance |
|---|---|
| C0 | `docs/plans/error-codes.md` present; LEDGER row added; no source changes |
| C1 | New tests RED before implementation; `cd backend && pixi run pytest src/tests/unit/test_tools_error_codes.py src/tests/unit/test_tools_registry.py src/tests/unit/test_core_memory_tool.py -q --asyncio-mode=auto` green; `pixi run lint` / `typecheck` green; `execute` never throws on validator `KeyError`/`AttributeError`/`RecursionError`; success `error_code is None`; no producer changes |
| C2 | New sandbox/browser tests RED before implementation, then green; every client failure path carries `SANDBOX_*`/`BROWSER_*`; proxy preserves the code; `pixi run pytest src/tests/unit/test_tools_sandbox_*.py src/tests/unit/test_tools_browser_sidecar_*.py -q --asyncio-mode=auto` green; lint/typecheck green |
| C3 | New extension runtime tests RED before implementation, then green; every runtime branch carries `EXTENSION_*`; assembly skips unchanged; `pixi run pytest src/tests/unit/test_extension_tools.py -q --asyncio-mode=auto` green; lint/typecheck green |
| C4 | Residual assertions migrated; docs updated; prose-pin 71; `pixi run gates` 0; `pixi run assertion_freeze` green after reviewed `--update`; `surface-check` unchanged; `docs-truth`/`doc-counts` green |

### 4.2 Final canonical verification (main agent only)

Run and attach the outputs (evidence files stay untracked):

1. `cd backend && pixi run tests-all` → exit 0; `== N passed` (N from the run).
2. `cd backend && pixi run coverage-gates` → exit 0; 24 groups ≥80 (tools/registry/chat/duty included).
3. `cd backend && pixi run lint` → exit 0; `pixi run typecheck` → exit 0.
4. `cd backend && pixi run verify-slice -- --slice tool-error-codes` → exit 0; `result=pass`; every `summary_matched=true`; evidence JSON under `docs/evidence/` is **not** committed.
5. `cd backend && pixi run red-probe --symbol packages.harness.tools.registry:ToolRegistry.execute --tests tests/unit/test_tools_registry.py::<new_code_test>` → `RED`; repeat for sandbox/browser/extension symbols used in C2/C3.
6. Root `pixi run gates` → exit 0; prose-pin tail marker; assertion-freeze green; surface-check green; sandbox-drift green; docs-truth green.
7. `cd backend && pixi run gen-examples` → idempotent; `git status` shows no example-template changes (this slice adds no env keys).
8. Frontend: no change; run `cd frontend && pixi run test` only if a DTO fixture unexpectedly changes (it should not).
9. `git status` must not list `docs/evidence/`; `git add` only the whitelisted paths.

---

## 5. Risks and ordering (Q7)

### 5.1 Ordering vs PR #52

- PR #52 (`fix/schema-compiler`) rewrote `extension_tools.py` and `registry._validate_args`; it is **merged** as `230fe66`. This slice edits the same regions and branches from that `main` — no conflict, no stacking.
- Never edit `extension_tools.py` schema-compiler logic in this slice; only the runtime failure sites and the `_extension_runtime_error` helper.

### 5.2 Risks and mitigations

| Risk | Severity | Mitigation |
|---|---|---|
| PR #52 conflict in `extension_tools.py` / `registry.py` | — | resolved: PR #52 merged as `230fe66`; this slice branches from it |
| `error_code` leaks into LLM feedback and changes model behavior | medium | keep `error` text unchanged; add only a stable code; test the feedback JSON; no prompt-template edits |
| `execute`/`invoke` throws on a malformed business code | high | registry `_normalize_business_code` + pydantic pattern; test a non-conforming code falls back to `EXECUTOR_ERROR` |
| Persisted duty `details` shape change breaks a consumer | low | additive JSON, default `None`; update duty docs and persistence tests; frontend does not consume it |
| `ToolErrorCode` used as an HTTP-facing code (wrong status) | low | in-process only; document in `tool_models.py`; do not change `ErrorCode` |
| Prose-pin baseline silently raised | medium | run `--gate` before/after; expect 71; reviewer checks the diff |
| Assertion freeze updated silently | medium | `--update` only with reviewed test diffs; counts must not drop |
| Over-broad test rewrite (weakening assertions) | medium | rules in §3.2; reviewer checks each migrated assertion still targets the failure behavior |
| Extension assembly skips accidentally lose their text | low | `_extension_error` stays unchanged; only runtime sites use `_extension_runtime_error` |
| New enum breaks `surface-check` | low | `ToolErrorCode` is a StrEnum, not an `app/api` route model; confirm the gate stays green |
| Scope creep into douyin/channel mapping | low | explicit non-goal; keep the text fallback |

---

## 6. Discipline

- **Root fix only (LEDGER 20):** the code must be produced at the failure site, not reconstructed from text downstream. No regex parsing of `error` in registry/consumers.
- **No parallel implementation subagents (LEDGER 3.6).** Reading/exploration may parallelize (3.1, ≤5, no nested agents 3.3). Implementation slices run sequentially.
- **Implementers do not run git (3.4).** The main agent commits; implementers run only their scoped tests and cannot touch out-of-scope files or stash/pop.
- **All tests via pixi (1.2), all-native async (1.4), no real config/network (1.6), shared fixtures (1.7).**
- **Google Style Chinese comments (15.1); no metadata in code comments (15.2); no mechanical sed rewrites (15.3); complete, self-contained comments (15.4).** The plan document may reference the user decision; code comments must not.
- **Do not rewrite prompts for length (1.5).** The tool feedback JSON is dynamic; no template byte changes.
- **Evidence files are not committed (16).** `docs/evidence/` stays ignored; `git add` explicit paths.
- **Prose-pin only down; assertion-freeze only up after review.** No silent baseline edits.
- **No dead code / no shim / no re-export / no lazy import (15.1).** `ToolErrorCode` is defined once in `tool_models.py`.

---

## 7. Task dependency graph

| Task | Depends on | Reason |
|---|---|---|
| C0 — taskbook + ledger | None | starting point; no code prerequisites |
| C1 — model + registry + chat local | C0 | needs the committed taskbook/branch; defines the field and canonical codes |
| C2 — sandbox/browser producers | C1 | needs `ToolErrorCode` and the model field; proxy propagation uses the registry mapping |
| C3 — extension runtime producers | C1 | needs `ToolErrorCode`; independent of C2 files |
| C4 — residual tests + docs + baselines | C2, C3 | needs all producer codes present; docs must describe the final vocabulary; prose baseline can only be measured after the migrations |
| V — final verification/commit | C4 | needs the full slice |

## 8. Parallel execution graph

```
Wave 1 (start):            C0 (docs only)
Wave 2 (after C0):         C1
Wave 3 (after C1):         C2
Wave 4 (after C2):         C3
Wave 5 (after C3):         C4
Wave 6 (after C4):         V (main-agent full gates + commit review)
```

Critical path: **C0 → C1 → C2 → C3 → C4 → V**.

C2 and C3 are file-disjoint and could run in parallel, but **LEDGER 3.6 forbids parallel implementation subagents**. Keep them sequential unless the user explicitly waives 3.6. Read-only exploration (e.g., an `explore` agent re-checking line numbers) may run in parallel with any wave.

## 9. Tasks, delegation, and skills

### Task C1 — model + registry + chat local (S1)

**Description:** add `ToolErrorCode` and `ToolResultModel.error_code`; make every registry failure branch emit a code; add the chat local short-circuit code; write failing tests first.

**Delegation recommendation:**
- Category: `deep-low` — backend/logic work whose decisions are settled by the code and the enum contract; not a hard research problem.
- Skills: `programming`, `python-pro`, `test-driven-development`, `python-testing-patterns` — typed errors/tests, pydantic/typing, red-green discipline, async pytest fixtures.

**Skills evaluation:**
- ✅ `programming`: typed error handling and the "test must be able to fail" gate.
- ✅ `python-pro`: pydantic v2 field constraints, `StrEnum`, async.
- ✅ `test-driven-development`: mandatory red-before-green.
- ✅ `python-testing-patterns`: async tests, fixtures, no real I/O.
- ❌ `frontend` / `tailwind-patterns` / `react-best-practices`: no UI change.
- ❌ `database-design` / `postgres-best-practices`: no SQL/migration; duty `details` JSON only.
- ❌ `docker-*` / `cicd-*` / `observability-engineer`: no infra change in this slice.
- ❌ `api-design-principles` / `rest-api-design` / `api-error-handling`: no HTTP surface change; `ErrorCode` is untouched.
- ❌ `security-research`: no new attack surface; the unregistered-tool text invariant is preserved.
- ❌ `docx` / `pdf` / `xlsx` / `web-research`: not document/data/research tasks.

### Task C2 — sandbox/browser producers (S2a)

**Description:** add `SANDBOX_*`/`BROWSER_*` codes to the direct clients, propagate them through the proxy `BusinessException`, and migrate the client/proxy tests.

**Delegation recommendation:**
- Category: `deep-low` — bounded backend producer work; same model/contract as C1.
- Skills: `programming`, `python-pro`, `test-driven-development`, `python-testing-patterns`, `backend-dev-guidelines` — producer/proxy boundary discipline.

**Skills evaluation:**
- ✅ all five above: typed transport failure mapping, pydantic model construction, tests, service/proxy boundary.
- ❌ `api-error-handling` / `api-rate-limiting`: no HTTP retry/rate policy change; transport codes only.
- ❌ `log-analysis`: no log-pipeline work; only structured `error_code` log fields.
- ❌ `docker-expert`: the sandbox/browser images are not rebuilt; only the backend clients change.
- ❌ frontend/UI/data/DB/docs skills: no overlap.

### Task C3 — extension runtime producers (S2b)

**Description:** add `_extension_runtime_error` and specific `EXTENSION_*` codes at the runtime sites; leave assembly-time failures as `INTERNAL_ERROR`; migrate the runtime tests.

**Delegation recommendation:**
- Category: `deep-low` — bounded backend work with a precise call-site map.
- Skills: `programming`, `python-pro`, `test-driven-development`, `python-testing-patterns` — same rationale; no extra skill needed.

**Skills evaluation:**
- ✅ the four above.
- ❌ `api-design-principles`: the extension HTTP tool is not a public API; no route/contract change.
- ❌ `api-error-handling`: the retry/timeout policy is unchanged; only the failure classification is added.
- ❌ all UI/DB/infra/docs skills: no overlap.

### Task C4 — residual tests + docs + baselines (S3)

**Description:** migrate the remaining legal/friendly tests (look_at/search), update the tool/duty/sandbox/browser/chat docs, set the prose-pin baseline to 71, update the assertion freeze, and run the full gates.

**Delegation recommendation:**
- Category: `deep-low` — requires judgment about which text assertions are invariants; not a trivial quick edit.
- Skills: `programming`, `python-testing-patterns`, `markdown-documentation`, `test-driven-development`, `code-review` — test judgment, docs truth, review discipline.

**Skills evaluation:**
- ✅ `programming` / `python-testing-patterns`: assertion migration and test quality.
- ✅ `markdown-documentation`: docs tables and the taskbook/ledger truth.
- ✅ `test-driven-development`: no behavior change without a failing test; the residual migrations must still be behavior-targeted.
- ✅ `code-review`: check that no strong assertion was downgraded.
- ❌ `frontend` / `tailwind-patterns`: no UI.
- ❌ `database-*`: no schema change.
- ❌ `docker-*` / `cicd-*`: no infra.
- ❌ `deep-research` / `web-research`: no external research needed.

### Task V — final verification (main agent)

**Description:** run the canonical gates, inspect the diff, confirm evidence is untracked, commit atomically, and hand off to review.

**Delegation recommendation:**
- Category: `unspecified-high` (main agent; no subagent for final verification).
- Skills: `verification-before-completion`, `git`, `code-review`/`review-work`, `systematic-debugging` (conditional).

**Skills evaluation:**
- ✅ `verification-before-completion`: no success claim without command output.
- ✅ `git`: atomic commits, explicit paths, no `-A`, no evidence files.
- ✅ `code-review` / `review-work`: gate review before PR.
- ✅ `systematic-debugging`: only if a gate fails.
- ❌ implementation skills: not needed at this stage.

## 10. Commit strategy (atomic, explicit paths)

> Main agent only. Subagents do not run git. Never `git add -A`; never stage `docs/evidence/`.

| Commit | Message | Paths |
|---|---|---|
| C0 | `docs(plans): Add the structured tool error codes taskbook` | `docs/plans/error-codes.md`, `docs/LEDGER.md` |
| C1 | `feat(tools): Add structured error codes to the tool execution boundary` | `backend/src/packages/harness/tools/tool_models.py`, `backend/src/packages/harness/tools/registry.py`, `backend/src/packages/harness/chat/service.py`, `backend/src/tests/unit/test_tools_error_codes.py`, `backend/src/tests/unit/test_tools_registry.py`, `backend/src/tests/unit/test_core_memory_tool.py`, `backend/src/tests/unit/test_duty_service.py`, `scripts/.assertion_baseline.json` (reviewed update) |
| C2 | `feat(tools): Emit structured codes from sandbox and browser clients` | `backend/src/packages/harness/tools/sandbox.py`, `browser.py`, `sandbox_models.py`, `browser_models.py`, the five sandbox/browser test files, `scripts/.assertion_baseline.json` (reviewed update) |
| C3 | `feat(tools): Classify extension runtime failures with structured codes` | `backend/src/packages/harness/tools/extension_tools.py`, `backend/src/tests/unit/test_extension_tools.py`, `scripts/.assertion_baseline.json` (reviewed update) |
| C4 | `test(tools): Migrate tool-error assertions to codes and lower the prose-pin baseline` | `backend/src/tests/unit/test_look_at_tool.py`, `test_search_tool.py`, `docs/backend/tools.md`, `duty.md`, `tools-sandbox.md`, `tools-browser.md`, `chat.md`, `scripts/.prose_pin_baseline.json`, `scripts/.assertion_baseline.json`, `docs/LEDGER.md` |

Rules:

- Each commit must pass its scoped tests and lint/typecheck before the next slice starts.
- Do not squash C1–C4 into one commit; each has an independent rollback/review boundary.
- The prose-pin baseline update must be in the C4 diff with the exact measured count and a review note; never a silent `--update`.
- The final PR description must state the base (`fix/schema-compiler` or merged `main`), the PR #52 dependency, the test counts, and the prose-pin delta.

## 11. Success criteria

1. Every production `ToolResultModel(ok=False, ...)` constructor passes a code; a grep audit shows no failure constructor without `error_code` in the touched files.
2. `ToolRegistry.execute` and the three `invoke` methods still never raise for ordinary failures, including a validator that raises `KeyError`/`AttributeError`/`RecursionError` and a business code that does not match the pattern (falls back to `EXECUTOR_ERROR`).
3. `error` text is preserved and still reaches the LLM in chat and duty feedback; `error_code` is included in the serialized feedback.
4. All 67 tool-result `.error` assertions are migrated, kept as explicit invariants, or extended; no assertion is weakened to bare existence.
5. Prose-pin count is 71 and only down; no tool-failure prose entry from §0.1 remains.
6. `pixi run tests-all`, `coverage-gates` (24 groups ≥80), `lint`, `typecheck`, `gates`, `verify-slice`, `docs-truth`, `doc-counts`, `surface-check`, `sandbox-drift`, `red-probe` all pass.
7. No frontend/DTO/DB changes; no `docs/evidence/` commits; no env-key changes; `gen-examples` idempotent.
8. The branch is based on `main` @ `230fe66` (PR #52 merged), and the final diff has no schema-compiler regressions.

## 12. TODO list (add these)

> Execute by wave. Implementation waves are sequential because LEDGER 3.6 forbids parallel implementation subagents. Read-only exploration may parallelize.

### Wave 1 (start immediately — docs only)

- [ ] **C0. Commit the taskbook and ledger row**
  - What: copy `/tmp/opencode/plans/error-codes.md` to `docs/plans/error-codes.md`; add the LEDGER slice row (planned/in progress, branch base, verification placeholders).
  - Depends: None
  - Blocks: C1
  - Category: `deep-low`
  - Skills: [`markdown-documentation`]
  - QA: `git diff --stat` shows only the two docs files; `pixi run docs-truth` still green after the row is added.

### Wave 2 (after C0)

- [ ] **C1. Model + registry + chat local**
  - What: add `ToolErrorCode`/`error_code`; make registry failure branches emit codes; add the chat short-circuit code; write the new async tests and migrate the registry/core-memory/duty-tool assertions; run the red probe.
  - Depends: C0
  - Blocks: C2, C3
  - Category: `deep-low`
  - Skills: [`programming`, `python-pro`, `test-driven-development`, `python-testing-patterns`]
  - QA: red probe `RED` before implementation; `pixi run pytest src/tests/unit/test_tools_error_codes.py src/tests/unit/test_tools_registry.py src/tests/unit/test_core_memory_tool.py -q --asyncio-mode=auto` green; `pixi run lint` + `typecheck` green; `execute` never throws on validator `KeyError`.

### Wave 3 (after C1)

- [ ] **C2. Sandbox and browser producers**
  - What: add `SANDBOX_*`/`BROWSER_*` codes, proxy propagation, and migrate the five sandbox/browser test files.
  - Depends: C1
  - Blocks: C4
  - Category: `deep-low`
  - Skills: [`programming`, `python-pro`, `test-driven-development`, `python-testing-patterns`, `backend-dev-guidelines`]
  - QA: red probes `RED` before implementation; `pixi run pytest src/tests/unit/test_tools_sandbox_*.py src/tests/unit/test_tools_browser_sidecar_*.py -q --asyncio-mode=auto` green; `pixi run prose-pin` shows the five entries gone; lint/typecheck green.

### Wave 4 (after C2)

- [ ] **C3. Extension runtime producers**
  - What: add `_extension_runtime_error` and the eight `EXTENSION_*` runtime codes; migrate the runtime tests; keep assembly `INTERNAL_ERROR`.
  - Depends: C1
  - Blocks: C4
  - Category: `deep-low`
  - Skills: [`programming`, `python-pro`, `test-driven-development`, `python-testing-patterns`]
  - QA: red probe `RED` before implementation; `pixi run pytest src/tests/unit/test_extension_tools.py -q --asyncio-mode=auto` green; assembly skip tests unchanged; lint/typecheck green.

### Wave 5 (after C3)

- [ ] **C4. Residual tests, docs, baselines, full gates**
  - What: migrate look_at/search, update the five docs, set the prose-pin baseline to the measured 71, run `assertion_freeze --update` after review, update LEDGER, run `verify-slice`.
  - Depends: C2, C3
  - Blocks: V
  - Category: `deep-low`
  - Skills: [`programming`, `python-testing-patterns`, `markdown-documentation`, `test-driven-development`, `code-review`]
  - QA: `pixi run gates` 0; prose-pin 71 with the tail marker; `pixi run verify-slice -- --slice tool-error-codes` exit 0 / `result=pass`; `surface-check`/`docs-truth`/`doc-counts` green.

### Wave 6 (after C4 — main agent only)

- [ ] **V. Final verification and atomic commits**
  - What: run `tests-all`, `coverage-gates`, `lint`, `typecheck`, `gates`, `verify-slice`, `gen-examples`; inspect the diff; confirm no `docs/evidence/`; commit C0–C4 with explicit paths; open the PR with the PR #52 dependency note.
  - Depends: C4
  - Blocks: None
  - Category: `unspecified-high`
  - Skills: [`verification-before-completion`, `git`, `code-review`]
  - QA: every canonical command exit 0 with the expected tail summary; `git status` clean except the whitelisted files; PR description includes the base, the PR #52 dependency, the test counts, and the prose-pin delta.

## Main-Agent Summary (≤15 lines)

Add `ToolErrorCode(StrEnum)` + `ToolResultModel.error_code` (bounded `str`, machine-only pattern) and keep `error` text for the LLM. Propagate `BusinessException.code` verbatim; use `ToolErrorCode` for registry/sandbox/browser/extension runtime failures; sanitize non-conforming codes to `EXECUTOR_ERROR` so `execute`/`invoke` never throw. Migrate 59 of 70 tool-result `.error` assertions to codes, keep 3 invariants, extend 5 success cases, leave 3 duty-report and 42 non-tool assertions out of scope (112 `.error` assert nodes total). Prose-pin: 75 → 71 (four tool-error entries removed; `wire 契约破坏` stays because of wechat_gui); only down. No frontend/DTO/DB changes; duty `details` is additive JSON. Branch from `main` @ `230fe66` (PR #52 merged). Execute C0→C1→C2→C3→C4→V sequentially (LEDGER 3.6 forbids parallel implementation); each slice is test-first with a red probe. Main agent owns git and the canonical `pixi` verification; evidence files stay untracked.
