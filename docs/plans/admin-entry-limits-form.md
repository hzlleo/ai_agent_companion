# T48 — the admin console's model entry dialog: a cleared capability number is refused and named; a server refusal names its rule

## Summary (12 lines)

1. Scope: ledger T48 (P3; found in the fourth review of T39) — the admin console's create / edit dialog for an LLM model entry (`frontend/src/pages/models/`), and the payload of the two admin API refusals that dialog can still receive.
2. The owner's decision, verbatim: 「“管理台编辑时故意清空某个数值，只有服务端会校验，提示比较笼统” -> 细化/明确化。」 The ledger's registered fix: in edit mode the console itself refuses a cleared number and names the field and the reason; when the server refuses, `details.reason` is rendered as a readable, field-level hint.
3. What is wrong today, in one paragraph: in edit mode a cleared capability number passes the console's validation; the request omits the field, the server reads 「缺席 = 不变」, and the console reports success while the entry keeps its old number. And a server refusal (422 `VALIDATION_ERROR`) carries only pydantic's prose, which the console never reads — the operator sees one sentence, 「模型条目能力字段非法」.
4. The console now refuses a cleared number in both modes: the error sits under the field and reads 「最大输出（token）不能留空：每个模型条目必须带全部三个能力数值」. A form that passes validation always carries the three numbers, so the sum rule has been decided before any request leaves. The three inputs lose the placeholder 「留空 = 保持不变」.
5. The API is unchanged. `ModelEntryUpdateDTO` keeps absent / null = unchanged for scripts; the console simply always sends the three numbers.
6. The server carries the structure it used to throw away: beside `name` and `reason`, a 422 entry refusal carries `errors: [{loc, msg, type}]` — the same shape the 400 request-validation path has had all along, built by the same function.
7. The console renders that structure: every error as readable text beside the message — a rule about the whole entry as its sentence, a field-located one as `字段路径: 信息` — in place of the generic sentence alone.
8. What an operator sees: a cleared number → an inline error and no request; a refused save → 「模型条目能力字段非法（Value error, default_params.max_tokens 不得超过 max_output_tokens）」.
9. Behaviour that does not change: the three entry rules and where they are enforced; the 400 path's output (byte for byte); `ModelEntryCreateDTO` / `ModelEntryUpdateDTO`; the loader, the wizard, the gateway.
10. Tests: the console's cases run on msw and jsdom; the backend's on the ASGI test client and the service. No case makes a real call. The matrix is in §3.3.
11. Out of this slice: pydantic's `Value error, ` prefix in messages (§1.4 — put before the owner); inline errors mapped from the server onto inputs (no reachable refusal names one field — §1.5); `default_params` in the dialog; the loader's and the wizard's error surfaces.
12. Commits as landed: ledger first (`af2ca1d`, which also records T47's merge point), then this book, the implementation, the review records; the LEDGER slice record last.

## §0 Background and measured data

### §0.1 What is wrong today

The dialog (`ModelEntryDialog.tsx`) and its typed form model (`modelsFormModel.ts`) treat a cleared capability number as 「留空 = 不变」 when an existing entry is edited. Two things follow. First, the clear does nothing: the request leaves the field out, the server keeps the old number, and the console reports 「模型条目「…」已更新」. Second, the console checks the sum rule only when all three numbers are filled, so with one cleared it lets a combination through that the server then refuses — and that refusal reaches the operator as one sentence, 「模型条目能力字段非法」, because the server's 422 payload carries pydantic's prose under `reason` and the console reads only structured `errors`.

### §0.2 Measured facts (main agent; tree `af2ca1d`)

**The console.**
- `validateEntryForm` (`modelsFormModel.ts:135-197`): a blank capability field is an error in create mode — `'能力字段必填（正整数上限，留空 = 编辑时不变）'` (168) — and `continue` in edit mode (166-171). The sum rule runs only when the three values parsed (187-195).
- `capabilityLimitToRequestValue` (213-220) turns a blank into `undefined`; `formToUpdateRequest` leaves undefined fields out (253-255); `formToCreateRequest` falls back to `?? 0` (233-235).
- Probe (the module loaded in Node, no runtime imports): an edit form prefilled from an entry of 131072 / 122880 / 8192 with the output cleared → `validateEntryForm(form, 'edit')` returns `{}`, and `formToUpdateRequest(form)` has no own key `max_output_tokens`. A create form with the three blank → three errors and a create body of 0 / 0 / 0.
- The three inputs are `type="number"` with the placeholder 「留空 = 保持不变」 in edit mode (`ModelEntryDialog.tsx:199`, `218`, `237`). On a server error both handlers toast `` `${apiError.message}${apiErrorFieldSuffix(apiError)}` `` (84-88, 98-102).
- `apiErrorFieldSuffix` (`frontend/src/api/errorDetails.ts:87-97`) reads only `details.errors[]`; it returns `''` when the list is missing and when the first error's path is empty. `toApiError` (`frontend/src/api/client.ts:106-127`) puts the envelope's `data` into `ApiError.details` (123), typed `unknown` (62).
- `modelsFormModel.test.ts:99-109` (`treats empty limits as unchanged in edit mode`) asserts that a blank limit in edit mode gives no error: it pins the behaviour this slice removes.
- No form library and no i18n layer: plain `useState`, a typed form model per page, Chinese strings inline. Tests are vitest + jsdom + testing-library + msw; there are no end-to-end tests. `cd frontend && pixi run test -- src/pages/models src/api/errorDetails.test.ts src/api/models.test.ts` → 49 passed (5 files) on `af2ca1d`.

**The server.**
- `registry_admin.py` builds a `BusinessException(code=VALIDATION_ERROR, details={"name": …, "reason": str(exc)[:300]})` at three sites: `_build_container_or_reject` (363-368, message 「角色绑定与条目能力字段冲突」), `create_entry` (414-419) and `update_entry` (491-496) (message 「模型条目能力字段非法」). The status is 422 and the body is the `ResultDTO` envelope with `data` = the details (`app/middleware/error_handler.py:44-73`).
- `validation_exception_handler` (`error_handler.py:76-112`) builds the 400 path's `data.errors` inline: `[{loc, msg, type}]` from `exc.errors()`.
- FastAPI's `RequestValidationError` (`fastapi.exceptions`, 0.162.4) derives from `ValidationException`, not from pydantic's `ValidationError`, and its `errors()` is typed `Sequence[Any]`. `pydantic.ErrorDetails` is not importable in pydantic 2.14.3; `pydantic_core.ErrorDetails` is (probe). The repository imports from `pydantic_core` directly in two modules (`voice/realtime_models.py:37`, `tools/extension_tools.py:58`).
- The three entry rules (`model_entry.py:142-170`) raise `ValueError` inside a model validator. Probe: pydantic reports each as `{"type": "value_error", "loc": [], "msg": "Value error, <the rule's sentence>", "ctx": {"error": "<the same sentence>"}}` and adds the whole entry under `input`. A field-bound violation is `{"type": "greater_than_equal", "loc": ["max_input_tokens"], "msg": "Input should be greater than or equal to 1"}`. `str(exc)[:300]` for the sum rule is pydantic's own text, 274–295 characters for the three rules: it elides the entry's dump itself to its first and its last two dozen characters — `input_value={'name': 'main', 'provide... 'max_output_tokens': 5}, input_type=dict` — and ends with pydantic's documentation URL; `[:300]` shortens none of the three and only caps a longer text.
- `ModelEntryUpdateDTO` (`registry_admin_dtos.py`): the three are `int | None = None`; absent or null means unchanged (the docstring; the merge at `registry_admin.py:477-482`). A blank or an out-of-range number in the request body fails the DTO's own bounds and takes the 400 path.
- Tests: `test_models_api.py` asserts `data["name"]` for the 422 cases (688-709, 780-803, 838-859, 862-888) and nothing about `reason`; `test_app_error_handler.py:122-139` pins the 400 shape (`loc`, `type`). `cd backend && pixi run pytest src/tests/unit/test_models_api.py src/tests/unit/test_app_error_handler.py src/tests/unit/test_core_errors.py src/tests/unit/test_config_model_entry.py src/tests/unit/test_config_section_admin.py -q --asyncio-mode=auto -p no:cacheprovider` → 118 passed on `af2ca1d`.
- Two refusals stay reachable after the console validates all three numbers: (a) the entry's stored `default_params.max_tokens` is above the new output — the dialog does not edit `default_params`; (b) an explicit `role_bindings` entry in config.yaml names this entry with a generating role while the entry is saved with output 0 (`models.py:1943`).
- No gate covers `BusinessException.details` (an untyped dict). The registered DTOs do not change in this slice, so the schema fixture gate stays green; `ValidationErrorItemModel` appears in no route signature, so `surface_check.py` does not ask for it.
- `BusinessException`'s own docstring (`core/errors.py:51-59`) shows the error envelope with a `details` key and `"data": null`; the handler puts the details under `data`. The example is wrong today.
- The 400 suffix keeps pydantic's `Value error, ` prefix on other pages too (`PersonaFormPage.test.tsx:158`).

### §0.3 Out of this slice

- `default_params` in the dialog; the table columns of the models page (T39's scope note); the loader's and the wizard's error text; `LlmModelEntry`'s rules and the `loc` they report (a change there moves the config-file and wizard messages).

## §1 Design decisions

### §1.1 The form model — a cleared number is refused in both modes (`modelsFormModel.ts`)

- `CAPABILITY_LABELS` is exported: the three labels the dialog shows — `上下文总长（token）` / `最大输入（token）` / `最大输出（token）` — one source for the labels and the messages.
- `validateEntryForm`: a capability field that is blank after `trim()` is an error in create mode and in edit mode, `` `${CAPABILITY_LABELS[key]}不能留空：每个模型条目必须带全部三个能力数值` ``. The create-mode message 「能力字段必填（正整数上限，留空 = 编辑时不变）」 goes.
- The integer and bound checks and the embed-only rule for an output of 0 stay as they are, and so does the sum rule with its condition: it needs the three parsed numbers, and a field that is blank or not an integer already carries its own error. What changes is that a blank number no longer passes validation in edit mode — so a form that reaches the request builders always carries three parsed numbers, and the sum rule has been decided. (The first draft of this bullet said the condition could go; it cannot: a non-blank value that is not an integer still leaves its slot unset, and strict TypeScript refuses arithmetic on it. Corrected when the main agent verified the delivery.)
- `capabilityLimitToNumber(raw)` (`Number(raw.trim())`) serves both builders. `formToCreateRequest` loses `?? 0`; `formToUpdateRequest` always carries the three numbers and loses its conditional spreads. Its JSDoc states the precondition: the form has passed `validateEntryForm`. The dialog is the only caller and validates first.
- The API does not change: `ModelEntryUpdateDTO` keeps absent / null = unchanged for scripts.
- **Why not keep 「留空 = 不变」 and only add a hint:** an entry must carry all three numbers (the owner's 「如果没有是违规」, T39), so a cleared number can never be a valid edit; the affordance could only ever produce a silent no-op or a request the console could not check.
- **Why a blank is not handled in the builders:** blank is a state of the form, and the form's validation is the one place that knows it. A blank that reached a builder despite the precondition would be sent as `0`; the precondition is written where the builder is defined, not guarded again inside it.

### §1.2 The dialog (`ModelEntryDialog.tsx`)

- The three labels come from `CAPABILITY_LABELS`.
- The three inputs carry one placeholder each, the same in both modes: `提示 + 补全的上限` / `提示侧上限` / `生成侧上限（0 仅限 embed 专用）`. 「留空 = 保持不变」 goes.
- Both handlers report a failure through one module-level function, `toastSubmitError(toast, error)`: the `ApiError`, the hint of §1.5, then `` toast.error(`${apiError.message}${hint === '' ? '' : `（${hint}）`}`) ``. **Why one function:** the first implementation wrote the clause twice, once per handler, and only the edit copy had a case that could fail — although a whole-entry refusal is reachable in create mode too (an embed-only entry with output 0, named by a dangling generating binding), the create handler's cases, a 409 without `errors` and a 400 with one field-located item, render identically through the old suffix. The first review round found it (§7). The clause now has one home, and each handler's wiring has its own case (D3, D6).
- The component's JSDoc (44-49) no longer says 「编辑留空 = 不变」.

### §1.3 The server carries the structure beside the prose

- `core/dtos.py` gains `ValidationErrorItemModel(BaseModel)`: `loc: list[str | int]`, `msg: str`, `type: str` — one validation error on the wire.
- `core/errors.py` gains `validation_error_items(errors: Iterable[ErrorDetails]) -> list[ValidationErrorItemModel]` — `ErrorDetails` from `pydantic_core`, which the repository already imports for `PydanticCustomError` and `SchemaError`: one item per entry of an `errors()` list, with exactly `loc`, `msg` and `type`, `msg` verbatim. Never `input`, `ctx` or `url`: the first is a dump of the whole entry. **Why the list and not the exception:** a pydantic `ValidationError` and FastAPI's `RequestValidationError` share no base class in the installed versions, so the `errors()` list is what they have in common — every caller passes `exc.errors()`.
- `registry_admin.py`: the three sites put `"errors": [item.model_dump() for item in validation_error_items(exc.errors())]` beside `name` and `reason`; one private helper builds the exception, so the three sites share a line. `reason` stays as it is — the payload keeps its keys, and nothing in the repository reads it after this slice.
- `error_handler.py`: `validation_exception_handler` builds its list through the same function, with `exc.errors()`. Its output does not change by one byte; `test_app_error_handler.py`'s two existing cases are the proof.
- `BusinessException`'s docstring example is corrected to the envelope the handler sends.
- **Why one function for both paths:** the 400 path already sends `[{loc, msg, type}]` and the console already reads that shape. A second builder of the same list is a second place for the two to drift apart.

### §1.4 Why the message keeps pydantic's 「Value error, 」 prefix

The clean sentence is available — pydantic keeps it under `ctx.error` — and dropping the prefix is one line in the shared builder. That line would change the text of every endpoint's 400 toast for a custom validator, which this slice was not asked to do. Recorded in §5 and put before the owner in §1.7.

### §1.5 The console renders the structure (`errorDetails.ts`, the dialog)

- `apiErrorDetailHint(error: ApiError): string`: every well-formed item of `details.errors` as text — a non-empty path → `${formatFieldLoc(loc)}: ${msg}`; an empty path, a rule about the whole object → `msg`; items joined with `；`; `''` when the list is absent or malformed. `apiErrorFieldSuffix` keeps serving the pages that use it through the same reader: for every list the server sends, whose items are all well-formed, its output is identical; a list that mixes well-formed and malformed items now yields the first well-formed item instead of nothing — a shape the server cannot send, since every item is built by the model.
- The dialog: `` toast.error(`${apiError.message}${hint === '' ? '' : `（${hint}）`}`) ``.
- **What an operator sees:** 「模型条目能力字段非法（Value error, default_params.max_tokens 不得超过 max_output_tokens）」 and 「角色绑定与条目能力字段冲突（Value error, 输出为 0 的条目不能绑定生成角色: [('chat', 'x')]）」.
- **Why not under the field:** every refusal the console can reach after its own validation is a rule about the whole entry (`loc: []`). A field-located error on this form comes only from the DTO's bounds, which the 400 path already locates — and the hint shows it as `max_output_tokens: Input should be greater than or equal to 0`. No reachable refusal names one field, so nothing maps errors onto inputs.

### §1.6 Documents

- `docs/backend/llm.md`, the registry section: the 422 payload with a JSON example and a field list (`name`, `reason`, `errors[].loc` / `msg` / `type`), and a sentence that the console always sends the three numbers on update while the API keeps absent = unchanged.
- The JSDoc of `modelsFormModel.ts` (1-14, 47-52, 121-134, 212, 242), of `ModelEntryDialog.tsx` (44-49) and of `errorDetails.ts` (1-9); the docstrings of `registry_admin.py` (340, 353-354, 384-385, 450-451) and of `core/errors.py` (`BusinessException`).
- `frontend/README.md` needs no change: its sentences about the typed form model and the toast of a failure stay true.

### §1.7 Readings put before the user

1. **「留空 = 保持不变」 goes for the three numbers.** An entry must carry all three, so clearing one is never a valid edit; the console says so under the field. The API keeps absent = unchanged for scripts.
2. **The server-refusal hint keeps pydantic's 「Value error, 」 prefix** (§1.4). Three ways, should the owner want it gone: (甲) the shared builder emits `ctx.error`'s sentence — one place, consistent, and every endpoint's 400 toast for a custom validator loses the prefix; (乙) the console strips the prefix when rendering — no API change, but the client learns pydantic's wording; (丙) leave it.
3. **`reason` stays in the 422 payload** although nothing reads it after this slice: it is a public key, and removing it is a breaking change.

## §2 Implementation checklist

### §2.1 Backend — §1.3. `backend/src/packages/harness/core/dtos.py`, `core/errors.py`, `app/middleware/error_handler.py`, `config/registry_admin.py`; tests `backend/src/tests/unit/test_models_api.py`, `test_app_error_handler.py`, `test_core_errors.py`; `backend/red_manifest.toml` (one `[[probes]]` for `packages.harness.core.errors:validation_error_items`, naming only the cases the one-shot probe turns red); `docs/backend/llm.md`.

### §2.2 Frontend — §1.1, §1.2, §1.5. `frontend/src/pages/models/modelsFormModel.ts`, `modelsFormModel.test.ts`, `ModelEntryDialog.tsx`, `ModelEntryDialog.test.tsx`, `frontend/src/api/errorDetails.ts`, `errorDetails.test.ts`.

### §2.3 Out of the whitelist: `registry_admin_dtos.py`, `frontend/src/types/model-registry.ts`, `model_entry.py`, `models.py`, `client.ts`, `test/server.ts`, the loader, the wizard, the gateway.

### §2.4 Order: backend first — it fixes the payload the console renders — then the frontend; one implementer at a time.

## §3 Tests

### §3.1 Targeted commands

- Backend (in `backend/`): `pixi run pytest src/tests/unit/test_models_api.py src/tests/unit/test_app_error_handler.py src/tests/unit/test_core_errors.py src/tests/unit/test_config_model_entry.py src/tests/unit/test_config_section_admin.py -q --asyncio-mode=auto -p no:cacheprovider` — 118 passed before the slice.
- Frontend (in `frontend/`): `pixi run test -- src/pages/models src/api/errorDetails.test.ts src/api/models.test.ts` — 49 passed before the slice; `pixi run lint` (`tsc --noEmit` + eslint); `pixi run coverage` (every file ≥ 80 %).
- Backend static: `pixi run lint && pixi run typecheck`.

### §3.2 Cases

**Backend — `test_models_api.py`**

| Case | Arrangement | Expected |
|---|---|---|
| B1 (existing, strengthened) `test_create_entry_with_inconsistent_limits_is_rejected` | create with I + O > C | 422 as before, and `data["errors"] == [{"loc": [], "msg": "Value error, max_input_tokens + max_output_tokens 不得超过 max_context_length", "type": "value_error"}]`; `data["reason"]` is a `str` |
| B2 (existing, strengthened) `test_update_entry_rejects_a_sum_over_the_context` | update I so that I + O > C | 422 as before, and the same equality on `data["errors"]` |
| B3 (existing, strengthened) `test_update_entry_to_zero_output_while_bound_to_a_generating_role_is_rejected` and `test_create_entry_named_by_a_dangling_binding_is_rejected` | the binding-conflict config of both cases | as before, and `details["errors"] == [{"loc": [], "msg": "Value error, 输出为 0 的条目不能绑定生成角色: [('chat', 'flex-embed')]", "type": "value_error"}]` — `[('dream', 'future-entry')]` in the create case |
| B4 (new) `test_update_entry_refused_by_the_default_params_rule_lists_the_rule` | a config whose entry carries `default_params: {max_tokens: 4096}` with numbers 16384 / 4096 / 8192; `update_entry(name, {"max_output_tokens": 1024})` | `VALIDATION_ERROR`; `details["name"]`; `details["errors"] == [{"loc": [], "msg": "Value error, default_params.max_tokens 不得超过 max_output_tokens", "type": "value_error"}]`; the file byte-identical |
| B5 (new) `test_entry_refusal_details_carry_exactly_name_reason_and_errors` | the response of B1 | `set(data) == {"name", "reason", "errors"}`; every error item has exactly the keys `loc`, `msg`, `type` |

**Backend — `test_core_errors.py`**

| Case | Arrangement | Expected |
|---|---|---|
| B6 (new) `test_validation_error_items_keeps_loc_msg_and_type_only` | an entry with `max_input_tokens = 0`; an entry that breaks the sum rule; an entry with `max_context_length = 0` and `max_input_tokens = 0` | `[{"loc": ["max_input_tokens"], "msg": "Input should be greater than or equal to 1", "type": "greater_than_equal"}]`; one item with `loc == []` and pydantic's `msg` verbatim; two items, `max_context_length` first |

**Backend — `test_app_error_handler.py`**

| Case | Arrangement | Expected |
|---|---|---|
| B7 (new) `test_validation_error_custom_rule_400_keeps_pydantic_msg_verbatim` | a probe route whose query model has a validator that raises `ValueError` for a value containing `x`; `GET` with `q=x` | 400; `data["errors"] == [{"loc": ["query", "q"], "msg": "Value error, <the validator's sentence>", "type": "value_error"}]` |

**Frontend — `modelsFormModel.test.ts`**

| Case | Arrangement | Expected |
|---|---|---|
| F1 (existing, strengthened) `requires each capability limit in create mode` | each key blank in turn | that key's error contains its label and 「不能留空」 |
| F2 (replaces `treats empty limits as unchanged in edit mode`) `requires each capability limit in edit mode as well` | a form prefilled from `mockModelEntry()`; each key cleared in turn | that key's error contains its label and 「不能留空」; the other two keys have no error |
| F3, F4, F5 (existing) | zero context or input; output 0 only for embed-only; the sum over the context | unchanged |
| F6 (new) `checks the sum in edit mode` | the prefilled form with `max_context_length: '20000'` (122880 + 8192 > 20000) | the error on `max_context_length` contains 「不得超过上下文总长」 |
| F7 (existing) `formToCreateRequest sends the three limits as numbers` | — | unchanged |
| F8 (new) `formToUpdateRequest carries the three limits as numbers` | the prefilled form | `131072`, `122880`, `8192`, each of type `number` |

**Frontend — `ModelEntryDialog.test.tsx`**

| Case | Arrangement | Expected |
|---|---|---|
| D1 (new) `edit: a cleared limit is refused before any request` | the edit dialog on `mockModelEntry()`; clear `最大输出（token）`, click 保存; the PUT handler counts its calls | an alert reading 「最大输出（token）不能留空：每个模型条目必须带全部三个能力数值」; the input has `aria-invalid="true"`; the toast 「表单校验未通过，请检查标红字段」; the count is `0` |
| D2 (new) `the limit inputs carry no leave-blank placeholder` | the edit dialog on `mockModelEntry()` | the three placeholders are `提示 + 补全的上限`, `提示侧上限`, `生成侧上限（0 仅限 embed 专用）` |
| D3 (new) `a refusal about the whole entry shows its rule beside the message` | the edit dialog; PUT answers 422 with `data = {name: 'main', reason: '1 validation error for LlmModelEntry …', errors: [{loc: [], msg: 'Value error, default_params.max_tokens 不得超过 max_output_tokens', type: 'value_error'}]}` | one toast whose text is 「模型条目能力字段非法（Value error, default_params.max_tokens 不得超过 max_output_tokens）」 |
| D4 (new) `a request-validation refusal names its field` | the create dialog, filled valid; POST answers 400 with `data = {errors: [{loc: ['body', 'max_output_tokens'], msg: 'Input should be greater than or equal to 0', type: 'greater_than_equal'}]}` | the toast text is 「请求校验失败（max_output_tokens: Input should be greater than or equal to 0）」 |
| D5 (existing) `创建重名（409）→ toast 呈现后端 message` | 409 with `data = {name: 'main'}` | unchanged: the toast is the bare message — a payload without `errors` gives no hint |
| D6 (new) `create: a refusal about the whole entry shows its rule beside the message` | the create dialog filled as the arrangement that can be refused this way — name `aux`, roles embed only, output `0`; POST answers 422 with `errorResult('角色绑定与条目能力字段冲突', 'VALIDATION_ERROR', { name: 'aux', reason: '1 validation error for LlmConfig …', errors: [{ loc: [], msg: "Value error, 输出为 0 的条目不能绑定生成角色: [('dream', 'aux')]", type: 'value_error' }] })` | one toast whose text is exactly `角色绑定与条目能力字段冲突（Value error, 输出为 0 的条目不能绑定生成角色: [('dream', 'aux')]）` |

**Frontend — `errorDetails.test.ts`**

| Case | Arrangement | Expected |
|---|---|---|
| E1 (new) `apiErrorDetailHint` | one item with an empty path; one item with `['body', 'max_output_tokens']`; two items; `errors` not a list; an item without `msg`; `details` null | `msg`; `max_output_tokens: msg`; the two joined with `；`; `''`; `''`; `''` |
| E2 (existing) `apiErrorFieldSuffix` | — | unchanged |

**Existing assertions that change.** One case is replaced: F2 takes the place of `treats empty limits as unchanged in edit mode`, whose three assertions pinned the behaviour the owner asked to remove. B1-B3 and F1 gain assertions and lose none; every other existing assertion stays.

### §3.3 Mutation matrix (written before the implementation against the code paths of §1)

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | a blank limit is an error in edit mode | the old `continue` for edit mode is back | F2, D1 |
| 2 | the blank error names the field | a generic text for every key | F1, F2, D1 |
| 3 | the sum rule decides a form that carries three numbers | the sum check skipped | F5, F6 |
| 4 | the update body carries the three numbers | `formToUpdateRequest` without `max_output_tokens` | F8, D `编辑保存：roles=[] 清空声明（解绑语义）→ 成功 toast` |
| 5 | the create body carries the three numbers | `formToCreateRequest` without `max_output_tokens` | F7, D `submits the three limits on a valid create` |
| 6 | no leave-blank placeholder | the edit-mode placeholder 「留空 = 保持不变」 is back | D2 |
| 7 | the shared function shows the hint | `toastSubmitError` toasts `apiErrorFieldSuffix` again | D3, D6 |
| 8 | a rule about the whole entry is shown | `apiErrorDetailHint` returns `''` for an empty path | E1, D3, D6 |
| 9 | every error is shown | `apiErrorDetailHint` returns only the first item | E1 |
| 10 | an entry refusal carries `errors` | the key dropped at the create and update sites | B1, B2, B4, B5 |
| 11 | a container refusal carries `errors` | the key dropped at `_build_container_or_reject` | B3 (both cases) |
| 12 | the message is pydantic's, verbatim | the builder strips the 「Value error, 」 prefix | B1, B2, B3, B4, B6, B7 |
| 13 | an item is `loc`, `msg`, `type` and nothing else | the builder adds `input` | B1, B2, B3, B4, B5, B6, B7 |
| 14 | an item's `loc` is the error's own | the builder returns `[]` for every item | B6, B7, `test_validation_error_missing_query_400` |
| 15 | every error becomes an item | the builder returns only the first | B6 (the two-violation arrangement) |
| 16 | the 400 path is built by the shared function | the handler drops `type` from its items | B7, `test_validation_error_missing_query_400` |
| 17 | the create handler reports through the shared function | the create handler toasts the bare `apiError.message` | D4, D6 |
| 18 | the edit handler reports through the shared function | the edit handler toasts the bare `apiError.message` | D3 |

### §3.4 Observed (main agent; the sandbox executors on the committed tree `d36f2b5`)

The backend rows run through the pytest sandbox executor on the five files of §3.1 (122 cases on the unmutated tree); the frontend rows through a vitest sandbox executor on the five files of §3.1 (60 cases on the unmutated tree). All 18 rows are consistent with "must fail ∪ explained".

| Row | Failed / passed | Red, as specified — and what else went red with it |
|---|---|---|
| 1 | 2 / 58 | F2, D1 |
| 2 | 3 / 57 | F1, F2, D1 |
| 3 | 2 / 58 | F5, F6 |
| 4 | 2 / 58 | F8, and the existing `编辑保存：roles=[] 清空声明（解绑语义）→ 成功 toast` through its body assertion |
| 5 | 2 / 58 | F7, and the existing `submits the three limits on a valid create` |
| 6 | 1 / 59 | D2 |
| 7 | 2 / 58 | D3, D6 — the one function behind both handlers |
| 8 | 4 / 56 | E1 `[整体规则条目（loc 为空）→ 信息本身]`, E1 `[多条目 → 以「；」相接]` (its second item has an empty path), D3, D6 |
| 9 | 1 / 59 | E1 `[多条目 → 以「；」相接]` |
| 10 | 4 / 118 | B1, B2, B4, B5 |
| 11 | 2 / 120 | B3 (both cases) |
| 12 | 7 / 115 | B1, B2, B3 (both cases), B4, B6, B7 |
| 13 | 8 / 114 | B1, B2, B3 (both cases), B4, B5, B6, B7 |
| 14 | 3 / 119 | B6, B7, and the existing `test_validation_error_missing_query_400` through its `loc` assertion |
| 15 | 1 / 121 | B6 (the two-violation arrangement) |
| 16 | 2 / 120 | B7, and `test_validation_error_missing_query_400` through its `type` assertion |
| 17 | 2 / 58 | D6, and D4 — the create handler's field-located refusal goes through the same function |
| 18 | 1 / 59 | D3 |

**What the observation corrected.** Rows 12, 13 and 14 of the first draft named fewer cases than go red: the API cases that compare `data["errors"]` with an exact list (B1, B2, B4 — and B3 once it was strengthened, below) go red with any change to an item's message or keys, and the existing 400 case goes red when `loc` is no longer the error's own — §3.3 lists them now. Row 8 also turns E1's two-item case red, since its second item has an empty path. Row 9's first anchor did not match the committed text (`.map((item) => {`, not `.map(`); the anchor was corrected and the row is as planned. No case stayed green where it had to go red.

The root gates refused the first form of B3: `「不能绑定生成角色」 in errors[0]["msg"]`, twice, is a fragment of an implementation string, and the prose-pin ratchet rose from 71 to 72. B3 now compares the whole list, as B1, B2 and B4 do — a stronger assertion, and the ratchet stays at 71. The backend rows were observed a second time on the tree that carries it (`1f125a3`): rows 12 and 13 gained B3's two cases, as every exact-list comparison does; the frontend tree was byte-identical to the first observation. A third observation (`d36f2b5`, after the first review round) covers the eleven frontend rows and the seven backend rows: row 8 gained D6, and row 17 turns D4 red as well as D6 — both the same clauses — and rows 7 and 18 are the shared function and its two wirings.

## §4 Acceptance (machine-checkable; main agent)

| What | Command | Expected |
|---|---|---|
| Unit (backend, targeted) | §3.1 | exit 0, all passed |
| Unit (frontend, targeted) | §3.1 | exit 0, all passed |
| Static | backend `pixi run lint && pixi run typecheck`; frontend `pixi run lint` | clean |
| Coverage | backend `pixi run coverage-gates`; frontend `pixi run coverage` | every backend module group ≥ 80 %; every frontend file ≥ 80 % |
| Red probe | `cd backend && pixi run red-probe --symbol packages.harness.core.errors:validation_error_items`, then `pixi run red-probe-gate` | RED through assertion failures, `errors=0`; the gate passes |
| Documents | `cd backend && pixi run docs-truth && pixi run doc-counts`; `python3 scripts/todo_freeze_check.py --enforce` at the root | clean |
| Root gates | `pixi run gates` | exit 0 |
| Schema fixture | `test_dto_schema_fixture.py` and `dtoContract.test.ts` | green without a re-export — no registered DTO changes |
| Mutations | §3.3 | every row red for the stated reason |
| Real payload, real dialog | the 422 body taken from the real service for B4's arrangement, rendered by the real dialog component against an msw handler that returns it | the toast of D3, with the body's own `msg` |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice admin-entry-limits-form` | 8/8 PASS on the final tree |

## §5 Risks, recorded observations and mitigations

1. **An operator who relied on 「留空 = 不变」 to leave a number alone.** The edit dialog prefills every number; leaving the prefilled value alone keeps it. Clearing it now stops the save with a reason under the field.
2. **A blank that reaches a builder despite the precondition is sent as `0`.** The dialog is the only caller and validates first; the precondition is stated at the builder (§1.1).
3. **`reason` keeps pydantic's text of the refusal.** It shows the entry's name and the last two dozen characters of its dump, as pydantic elides them, and pydantic's documentation URL — no key material (the entry carries a variable name, not a key) and, given the field order, neither `base_url` nor `api_key_env`. It stays for compatibility (§1.7, reading 3).
4. **pydantic's 「Value error, 」 prefix stays in the hint** (§1.4). Outside this slice's ask; three ways before the owner (§1.7, reading 2).
5. **No gate covers `BusinessException.details`.** The shape of `errors` is pinned by B1-B7 and the document, not by a schema gate.
6. **The models page's toast for a 409 (delete guard) does not change:** `extractBoundRoles` reads `details.bound_roles`, which this slice does not touch.

## §6 Discipline (verbatim constraints for implementers)

- **Whitelist (edit only these).** Backend: `backend/src/packages/harness/core/dtos.py`, `backend/src/packages/harness/core/errors.py`, `backend/src/app/middleware/error_handler.py`, `backend/src/packages/harness/config/registry_admin.py`, `backend/src/tests/unit/test_models_api.py`, `backend/src/tests/unit/test_app_error_handler.py`, `backend/src/tests/unit/test_core_errors.py`, `backend/red_manifest.toml`, `docs/backend/llm.md`. Frontend: `frontend/src/pages/models/modelsFormModel.ts`, `frontend/src/pages/models/modelsFormModel.test.ts`, `frontend/src/pages/models/ModelEntryDialog.tsx`, `frontend/src/pages/models/ModelEntryDialog.test.tsx`, `frontend/src/api/errorDetails.ts`, `frontend/src/api/errorDetails.test.ts`.
- Every existing assertion stays, except the three of `treats empty limits as unchanged in edit mode`, which F2 replaces.
- No `any`, `@ts-ignore` or `eslint-disable`; no `noqa`, `type: ignore`, skip or xfail; no sleep, no real network, no new dependency, no change to an implementation to make a test pass.
- Backend: every test `async def`; Chinese Google-style docstrings on every function and class; Model Classes in unit files, no bare dict where a model is the right shape; `app/` stays the API layer — the builder lives in harness.
- Frontend: typed form model pattern as in the file; structured data through interfaces; Chinese JSDoc; UI strings Chinese and inline, as everywhere in the console.
- No defensive branch, helper or abstraction beyond what §1 names. Comments state why, never the slice or the review.
- Report every place where this book and the code disagree.

## §7 Review record

**Delivery — two implementers in series, each inside the whitelist and without git; verified by the main agent.**

- *Backend (`d1d6fde`).* One implementer wrote the model, the builder, the handler change, the helper and its three call sites, B1-B7, the manifest probe and the `llm.md` payload. It proved the 400 path byte-identical (the two existing 400 bodies, 144 and 203 characters, equal before and after) and found one fact for the record: a query-parameter model is flattened to `loc: ["query", "q"]` only when the route's parameter itself carries the model annotation.
- *Frontend (`eef6ed0`).* One implementer wrote the form model, the dialog, the error reader and F1-F8, D1-D4, E1, and ran D1-D4 against the unchanged dialog first: D1, D2 and D3 failed for the reason each is named for; D4 passed — the 400 suffix already produced that text, so D4 pins behaviour that already held, as F6 does for the sum check on a filled edit form.
- *What the main agent changed while verifying.* The sum rule's condition was restored: the first draft of §1.1 said it could go, and it cannot — a non-blank value that is not an integer leaves its slot unset, and strict TypeScript refuses arithmetic on it; the implementer had bridged that with `NaN` defaults, which an explicit condition says more plainly. `formToCreateRequest`'s JSDoc states the precondition too. §1.5 says exactly how `apiErrorFieldSuffix` behaves through the shared reader. B3 compares whole lists after the prose-pin ratchet refused a fragment (§3.4). Before any code was written, the builder's parameter was corrected from the exception to the `errors()` list — FastAPI's `RequestValidationError` is not a pydantic `ValidationError` (commit `d2db085`).

**First review round — tree `c1694cd`, 2026-12-12 10:31 (oracle; the report is kept verbatim in `.omo/handoff/t48/oracle-round-1.md`, its probes in `oracle-round-1-probes/`).**

*Verdict:* FAIL — P0 0 / P1 0 / P2 1 / P3 3. What held: no path takes a cleared number to a request — the dialog has no `<form>`, so Enter submits nothing; `handleConfirm` validates before either mutation; whitespace is refused; an embed-only entry stored with output 0 prefills `0` and passes. The API contract is unchanged: a PUT that omits a capability field kept the stored value, with an explicit null as well. The 400 path is byte-identical to `a860fb6`. `reason` can show neither `base_url` nor `api_key_env` given the field order, and it was the same expression before the slice. `apiErrorFieldSuffix` is identical on every list the server can send, and the four other pages' 24 cases pass. The toast renders text, never markup. All 16 matrix rows are as §3.4 records. By hand: the real 422 body rendered by the real dialog gives the toast of §1.5; a cleared number gives the inline error and no request; a 400 with a field-located error and a 409 without `errors` give their texts.

*The main agent checked every finding before acting: all four hold.* P2-1 was reproduced in the sandbox first — with only the create handler put back on the old suffix, all 59 frontend cases stayed green.

- **P2-1** (`behaviour`, `in-class`): the clause 「both handlers render the hint」 was written twice, once per handler, and only the edit copy had a case that could fail — although a whole-entry refusal is reachable in create mode too (an embed-only entry with output 0, named by a dangling generating binding), the create handler's cases render identically through the old suffix. Fix (§1.2, commit `f25e7e4`): one module-level function, `toastSubmitError`, behind both handlers; a create-mode case for the whole-entry refusal (D6); rows 7 (the function), 17 (the create handler's wiring) and 18 (the edit handler's wiring).
- **P3-1** (`record`): the `llm.md` example abbreviated `reason`, and the sentence before it still said 「`details` 携带条目名」. The example is now a real response, byte for byte — parsed and compared with the captured body — and the sentence names the three keys.
- **P3-2** (`record`): §1.5 said that only a list whose first item is malformed changed under the per-item reader; any mixed list did. The sentence says so now.
- **P3-3** (`record`): §0.2 called `str(exc)[:300]` 「a dump of the entry, cut mid-way」; pydantic elides the dump itself, and the text is 274–295 characters for the three rules, so nothing is cut. §0.2 and §5 say so now.

*Pre-existing, not introduced by this slice*, to be reproduced and registered when the slice closes: `_validate_http_base_url` (`registry_admin_dtos.py:53`) puts the rejected value into its 400 message, so a URL with credentials that fails validation is echoed back; the toast box (`Toast.tsx:77`) has a minimum width and no maximum, so a very long message widens it.

**Second review round — tree `e9adb40`, 2026-12-12 10:44 (oracle; the report is kept verbatim in `.omo/handoff/t48/oracle-round-2.md`).**

*Verdict:* PASS — P0 0 / P1 0 / P2 0 / P3 0; the reviewer's next-round scope: none. All four findings of the first round are closed. In the reviewer's own scratch copy each of the three mutations went red for its stated reason — the create handler on the bare message turns D4 and D6 red, the edit handler on the bare message turns D3 red, and the shared function on the old suffix turns D3 and D6 red. D6's arrangement is the one the backend refuses for a dangling binding, and its mocked `errors` is byte-equal to the real refusal's. The `llm.md` example parses equal to the real response of its arrangement; the three entry rules measure 274, 283 and 295 characters, as §0.2 says. The sampled rows 7, 8, 17 and 18 are as §3.4 records, and nothing that was on `c1694cd` went unreported.

Two rounds in all: FAIL (P2 1 / P3 3) → PASS (P3 0). The two pre-existing defects the first round listed are reproduced and registered when the slice closes.
