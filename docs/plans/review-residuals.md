# T55–T57 — review residuals: validators that state the rule without the value, a toast that stays inside the viewport, a back-fill verdict that knows when no fill can work

## Summary (12 lines)

1. Scope: ledger T55 and T56 (P3; found by the reviewer of T48) and T57 (P3; measured and registered by the main agent in slice 19). Three small defects in three places: the admin DTOs' validators, the toast component, the wizard's back-fill verdict.
2. No new decision by the owner: the three rows were registered with their fix direction; this book settles the details — the URL message states the rule and echoes nothing, not even the scheme; the search provider's `kind` validators get the same rule; the toast gets one viewport-safe maximum width and the canonical Tailwind v4 wrapping utility; the verdict tries fills against the registry's own judgement.
3. T55 — `_validate_http_base_url` builds its message with the rejected value. It exists twice (the model entry DTOs and the search provider DTOs), and a URL with credentials puts them into the 400 body, the console toast and the handler's warning log. **Fix:** the message is 「base_url 必须为 http(s) URL」, in both copies.
4. The sweep the row asks for: the two `kind` validators of the search provider DTOs echo the raw value the same way — same rule. The other sites that interpolate input into a message name an entity (a 409 / 404) or carry no credential class — recorded, left.
5. T56 — the toast row has a 300 px floor and no ceiling, and its message span has no wrapping utility. Measured in a real browser: a 439-character URL makes a row 3331 px wide whose left edge is 2067 px off the screen. **Fix:** `max-w-[min(28rem,calc(100vw-2rem))]` on the row; `min-w-0 wrap-break-word` on the span.
6. T57 — the verdict judges a gap entry with one placeholder triple and treats every model-level rule failure as something answers may fix; the in-place judgement covers only entries whose output is already present. **Fix:** every gap entry is judged with a fill — for a missing output, two candidates in increasing order; the first that passes the registry's own judgement decides; when none passes, the run is refused before the first question.
7. Measured with a prototype on twelve shapes: four shapes that were asked and refused after the questions are now refused at once; the seven shapes that are asked today are still asked; the two refused today are still refused.
8. Tests: HTTP-level cases for T55 (the body of the real handlers), one component case for T56 (class strings — the house idiom; jsdom lays nothing out), verdict cases and a `run_wizard` case for T57. No existing case changes.
9. By hand: the real `ToastProvider` in a headless Chrome, before and after.
10. Out of this slice: a valid `https` URL with credentials is accepted, stored and echoed as it is (put before the owner); entity names in 409 / 404 messages; the eight existing `break-words` usages; the identity churn of `useToast()`.
11. Frontend: one component file and its test. Backend: two DTO modules and the wizard verdict. No new dependency.
12. Commits as landed: ledger first (`a53d8ed`, which also records slice 19's merge point and places T57 after T56 in the table), this book (`0e74f15`), the three changes (`ba04e41`, `bd45d7e`, `b054784`), the review records; the LEDGER slice record last.

## §0 Background and measured data

### §0.1 What is wrong today

**A validator that repeats what it rejects.** The URL validator of the admin write surface puts the rejected value into its message: `base_url 必须为 http(s) URL（实际: 'ftp://alice:s3cret@example.com/v1'）`. The value travels in the 400 body, the console shows it in a toast, and the exception handler writes the same list to the log.

**A toast without a ceiling.** The toast row has a minimum width of 300 px and no maximum; the message is a flex child that cannot shrink and carries no wrapping utility. A long unbroken string — a URL, a file name, a base64 blob — stretches the row far beyond the viewport, and since the stack is anchored at the right edge the text leaves the screen on the left.

**A verdict that cannot say 「no fill exists」.** The back-fill pre-check fills a gap entry's missing keys with one fixed triple (C = 2 / I = 1 / O = 1) and treats a rule failure that lands on no field as something the operator's answers may fix. When the present numbers leave no room for any answer — a context length of 1 on a generating entry — the entry passes the verdict, the operator is asked, and the run is refused only at the final whole-section check.

### §0.2 Measured facts (main agent; tree `a53d8ed`; probes under `/tmp/opencode/t55-probe/`)

**T55 — the validators.**
- `registry_admin_dtos.py:38-54` is `_validate_http_base_url`; the message is at `:53`. `ModelEntryCreateDTO._validate_base_url` (`:126-140`) and `ModelEntryUpdateDTO._validate_base_url` (`:211-227`) call it.
- `search_registry.py:273-289` is an identical copy; the message is at `:288`. `SearchProviderCreateDTO._validate_base_url` (`:358-374`, an empty string passes) and `SearchProviderUpdateDTO._validate_base_url` (`:447-463`, `None` or empty passes) call it.
- `SearchProviderCreateDTO._validate_kind` (`:339-356`) and `SearchProviderUpdateDTO._validate_kind` (`:426-445`) raise 「未知搜索 provider kind: {value!r}（合法值: …）」 (`:355`, `:444`).
- Through the DTOs: `ftp://alice:s3cret@example.com/v1` is refused with the credentials in the message; `example.com/v1` is refused with the value in the message; `https://alice:s3cret@example.com/v1` is **accepted** and kept as it is; a padded valid URL is accepted and stripped.
- Through the real exception handlers (`error_handler.py:76-109`, a probe app with the DTOs as routes): the body is `{"success":false,"code":"VALIDATION_ERROR","message":"请求校验失败","data":{"errors":[{"loc":["body","base_url"],"msg":"Value error, base_url 必须为 http(s) URL（实际: 'ftp://alice:s3cret@example.com/v1'）","type":"value_error"}]}}`; the same body shape for the search provider create and update routes and for the `kind` field (`"msg":"Value error, 未知搜索 provider kind: 'ALICE-S3CRET'（合法值: ['bocha', 'zhipu']）"`).
- The handler builds the list with `validation_error_items` (`error_handler.py:94`, `core/errors.py:234-261`, `msg` copied at `:257`), logs it (`:95-99` — the probe run shows the credentials in the WARNING line) and returns it (`:100-109`).
- The frontend renders `msg` as it is: `apiErrorDetailHint` (`frontend/src/api/errorDetails.ts:119-126`), the model entry dialog's toast (`ModelEntryDialog.tsx:51-52`), the models page (`ModelsPage.tsx:82`).
- Tests: `test_models_api.py:266-282` (`test_create_entry_invalid_payloads_400`) posts `ftp://127.0.0.1:9000/v1` and asserts the status and the code; `:339-345` (`test_update_entry_invalid_base_url_400`) posts `not-a-url` and does the same; `test_search_api.py:191-205` does the same for `kind` `bing` and `base_url` `ftp://bad.test`. No backend case asserts either message. On the frontend, `ModelEntryDialog.test.tsx:18` matches the form model's own message (`modelsFormModel.ts:158`), and `:96` pins the 409 message 「模型条目名已存在: main」 — not touched by this slice.
- No living document quotes either message (`docs/backend/llm.md:706` states the rule — 「`base_url` 须 http(s) URL」 — and stays true).

**T55 — the sweep (every raise site in `backend/src` whose message embeds a request value).**

| Site | What it echoes | Class | Decision |
|---|---|---|---|
| `registry_admin_dtos.py:53`, `search_registry.py:288` | the whole URL | may carry credentials | fixed |
| `search_registry.py:355`, `:444` | the raw `kind` | a free string, no credential class, same DTO family and the same shape | fixed |
| `mm_models.py:122`, `:180` | the MIME type of an image | a content type; the first reaches a 422 through `details.reason`, the second is a tool argument | left — recorded |
| `registry_admin.py:423`, `:486`, `:560`, `:567`; `search_registry.py:576`, `:655`, `:707`, `:774`, `:784` | an entry's name | an identifier the operator must see to know which entry | left |
| `app/api/personas.py:181` | a card file's parse error | the uploaded file's own text, to the uploader | left — recorded |
| `config/models.py:2133` | a `kind` | internal: the entry's `kind` is a `Literal` (`:2157`), so the branch is unreachable from a request | left |

**T56 — the component.**
- `frontend/src/components/ui/Toast.tsx` (the ledger row says `Toast.tsx:77` — the line is right, the directory is `components/ui/`). The stack is `:69` 「fixed bottom-4 right-4 z-[100] flex flex-col gap-2」 (no portal — the stack renders next to the children). The row is `:76-79`: 「flex items-center gap-2 px-4 py-3 rounded-lg border bg-[var(--color-surface)] shadow-lg min-w-[300px]」 merged with the variant's border colour. The message span is `:82` 「text-sm text-[var(--color-text)] flex-1」. The close button is `:83-91`. The variants carry an icon and a border colour only (`toast-context.tsx:25-42`).
- The global `overflow-wrap: break-word` covers `p` and `h1`–`h6` only (`frontend/src/index.css:96-104`) — a `span` is not covered.
- Measured in a headless Chrome on the real `ToastProvider` (a harness page under the git-ignored `frontend/dist/`, built with the app's own Vite and Tailwind configuration; measured through the DevTools protocol):

| Message | Viewport | Row width | Row left edge | Span client / scroll width | Span height |
|---|---|---|---|---|---|
| 3 characters | 1280 | 300 | 964 | 214 / 214 | 20 |
| 439 characters, an unbroken URL | 1280 | **3331** | **−2067** | 3245 / 3245 (no wrap) | 60 |
| 373 characters, Chinese prose | 1280 | **1264** (the whole viewport minus the inset) | 0 | 1178 / 1178 | 100 |
| 3 characters | 360 | 300 | 44 | 214 / 214 | 20 |
| 439 characters, an unbroken URL | 360 | **3331** | **−2987** | 3245 / 3245 | 60 |
| 373 characters, Chinese prose | 360 | 344 | 0 | 258 / 258 | 420 |

- 130 toast calls in 24 files (`toast.success|error|warning|info(`), 128 of them in 23 source files; the longest texts are backend messages and the model entry dialog's 「message（every validation item joined by ；）」 (`ModelEntryDialog.tsx:51-52`).
- Tailwind 4.3.5, tailwind-merge 2.6.1, Vite 6.4.6 (`frontend/node_modules/*/package.json`; `frontend/package.json:25`, `:28`, `:48` state `^2.5.0`, `^4.0.0`, `^4.0.0`). From the Tailwind documentation and source: `wrap-break-word` is `overflow-wrap: break-word` and is the canonical name; `break-words` still compiles as a deprecated alias (the source's `DEPRECATION_MAP` maps it to `wrap-break-word`); `wrap-anywhere` is `overflow-wrap: anywhere`, which also lets a flex child shrink; `max-w-[<value>]` is `max-width: <value>`; two `max-w-*` classes on one element do not combine — the smaller limit has to be written as one `min()`. Sources: https://tailwindcss.com/docs/overflow-wrap , https://tailwindcss.com/docs/max-width , and `packages/tailwindcss/src/canonicalize-candidates.ts` of the Tailwind source.
- Precedents in the frontend: the idiom for a text block that must shrink and wrap is a `min-w-0 flex-1` wrapper next to `break-words` text (`SkillsPanel.tsx:272-276`, `DirectivesPanel.tsx:164-165`, `FactsPanel.tsx:235-236`); `break-words` appears eight times in six files and `wrap-*` nowhere; the dialog sizes are `max-w` tiers (`Dialog.tsx:24-30`).
- Tests: `Toast.test.tsx` has three suites and six cases, all on text, roles and timers; no class assertion. The house idiom for a class assertion is `expect(element.className).toContain('…')` — six uses in five files (`AppShell.test.tsx:28-30`, `Button.test.tsx`, `display.test.tsx`, `ConfirmDialog.test.tsx`, `CuratedTab.test.tsx`); `toHaveClass` is not used. No storybook, no screenshot test, no computed-style assertion anywhere. Baseline: `cd frontend && pixi run test -- Toast` → 6 passed (1 file).

**T57 — the rules and the verdict.**
- `LlmModelEntry`: `max_context_length` ≥ 1 (`model_entry.py:111`), `max_input_tokens` ≥ 1 (`:112`), `max_output_tokens` ≥ 0 (`:113`), `default_params: ChatRequestParams | None` (`:119`). `_validate_capability_limits` (`:144-170`) raises three rules, each a model-level failure: output 0 only for an embed-only entry (`:162`), input + output ≤ context (`:164`), `default_params.max_tokens` ≤ output (`:170`). `ChatRequestParams.max_tokens` is ≥ 1 or `None` (`llm_models.py:287`); the class has no rule of its own.
- The verdict (`wizard_limits.py`): `_validate_entry` `:300`; `_PLACEHOLDER_LIMITS` `:331-335`; `_IN_PLACE_CONTEXT_PLACEHOLDER` `:340`; `_fault_outside_gaps` `:420`; `_pre_check_unfixable_reason` `:605`; `_validation_failure_is_unfixable` `:656`; `_filled_copy` `:686`; `_judge_back_fill` `:711`. In `_judge_back_fill` the pre-check runs for every gap entry (`:779-782`); the in-place judgement runs only when the output is present (`:783-801`).
- Measured today (`judge_back_fill_text`): a gap entry passes the verdict (`ok=True`) in each of these shapes — context 1 with a generating role and input and output missing; input 5 over context 4 with the output missing; a fallback level with context 1 and input and output missing; default `max_tokens` 500 with context 100 present; and — correctly — an embed-only entry with context 1 (input 1 and output 0 fit) and default `max_tokens` 500 with output and context missing. A present output of 0 on a generating entry is refused.
- Measured with a prototype of §1.3 (the existing `_fault_outside_gaps` given the filled copies):

| Shape | Today | With the fill search |
|---|---|---|
| context 1, generating role, input and output missing | asked | refused (the sum rule) |
| input 5 over context 4, output missing | asked | refused |
| fallback level, context 1, input and output missing | asked | refused |
| embed-only entry bound to a generating role, context 1 | asked | refused (the binding rule refuses output 0; the sum rule refuses output 1) |
| default `max_tokens` 500, context 100 present | asked | refused |
| embed-only entry, unbound, context 1 | asked | asked (output 0 passes on the first trial) |
| default `max_tokens` 500, output and context missing | asked | asked (output 500 passes on the second trial) |
| all three missing, generating role | asked | asked (output 1) |
| all three missing, embed-only | asked | asked (output 0) |
| output 100 present, context and input missing | asked | asked |
| output 0 present, generating role | refused | refused |
| output 100 present, context 4 present, input missing | refused | refused |

- Baseline: `cd backend && pixi run pytest src/tests/unit/test_models_api.py src/tests/unit/test_search_registry_admin.py src/tests/unit/test_search_api.py src/tests/unit/test_config_wizard.py src/tests/unit/test_core_errors.py src/tests/unit/test_app_error_handler.py -q --asyncio-mode=auto -p no:cacheprovider` → 295 passed.

### §0.3 Out of this slice

- A valid `https` URL with credentials in its userinfo is accepted by the validator, stored in `config.yaml` and returned by the masked DTO as it is (§0.2: `https://alice:s3cret@example.com/v1` → accepted). Whether that is wanted is the owner's call (§5).
- The entity names in the 409 / 404 messages and the three other echo sites of the sweep table.
- The eight `break-words` usages (a deprecated alias that still compiles).
- `useToast()` returns a new object whenever the toast list changes (the context value is rebuilt on every render of the provider); no page puts it in an effect's dependency list today (grep: none), so nothing loops.

## §1 Design decisions

### §1.1 A validator states its rule (`registry_admin_dtos.py`, `search_registry.py`)

- Both copies of `_validate_http_base_url` raise 「base_url 必须为 http(s) URL」. The value is not echoed — not even its scheme: the scheme is user text too, and the rule is clear without it.
- Both `_validate_kind` validators raise 「未知搜索 provider kind（合法值: ['bocha', 'zhipu']）」 — the legal values stay (they are constants), the submitted value goes.
- Each validator's docstring says that its message never carries the submitted value, and why: a URL can carry credentials, and the message reaches the response, the console and the log.
- **Why not merge the two copies of the URL validator into one function:** the duplication predates this slice and lives in two registries that do not import each other; merging them is a refactor, not the fix. Each copy gets its own failing case instead.
- **Why the other sites stay:** an identifier in a 409 / 404 message is how the operator learns which entry is meant; a MIME type and a card file's own parse error carry no credential and go back to the caller who sent them. None is the defect the row names.

### §1.2 A toast with a ceiling (`Toast.tsx`)

- The row (`:77`) gains `max-w-[min(28rem,calc(100vw-2rem))]`: 28 rem (448 px) is Tailwind's `max-w-md`, between the dialog's `sm` and `md` tiers; `calc(100vw-2rem)` keeps the row inside a narrow viewport — the stack sits one rem from the right edge, so two rem leave one rem on the left as well. One class carries both limits, because two `max-w-*` classes do not combine.
- The message span (`:82`) gains `min-w-0 wrap-break-word`: `min-w-0` lets the flex child shrink below its longest token — the idiom the other text blocks already use; `wrap-break-word` breaks a token that still does not fit. It is the canonical name in Tailwind v4 (4.3.5 is installed); `break-words`, which the rest of the codebase uses, is the deprecated alias of the same utility.
- tailwind-merge 2.6.1 does not know `wrap-*`; it passes a class it does not know through unchanged, so `cn()` keeps it next to the variant's border colour.
- **Why not `wrap-anywhere` alone:** it also lets the child shrink, and would work; the pair names the two things that must happen — the child may shrink, the text may break — and matches the idiom of the other text blocks.
- Nothing else changes: the stack, the minimum width, the variants, the timers.
- **What a test can prove:** jsdom lays nothing out, so the component case asserts the class strings, in the house idiom. The layout itself is checked by hand in a real browser (§3.4).

### §1.3 A verdict that tries the fill (`wizard_limits.py`)

- Every gap entry is judged as it would stand after a fill, kept in place in the section copy, with the bindings that name it — the judgement the slice before this one used for entries whose output is present. It now runs for every gap entry.
- The fill: a missing input becomes 1; a missing context becomes `_IN_PLACE_CONTEXT_PLACEHOLDER` (a context that is missing never fails the sum rule); a missing output takes, one after the other, two candidates — 0, then the smallest value that can generate: `default_params.max_tokens` when the entry carries one, else 1. An output that is present is the only candidate.
- The candidates are exact: output 0 is legal only for an embed-only entry that no generating binding names and that is not a fallback level — the registry's own rules refuse it otherwise, so trying it first never lets an entry through that has no fill. When some output above 0 would fit, the smallest generating value fits too (it leaves the most room under the sum rule and satisfies the default-`max_tokens` rule).
- The first candidate that passes ends the search; when both are refused, the entry is refused with the heading the in-place judgement already uses and the reason of the **last** candidate — the one that failed on the numbers rather than on the zero-output rules.
- The pre-check does not change: it still refuses a nameless entry, a structure fault, and a failure on a field the questions cannot reach, with its own messages. The fill search runs after it.
- `_output_candidates(raw_entry)` and `_fill_refusal(data, gap_pairs, config_path, gap, raw_entry)` are private; `_filled_copy` takes the candidate output.
- **Why not decide the rule in the wizard:** the registry owns the rules and their messages; the wizard only proposes fills and asks. A rule written twice would drift.
- **What the operator sees:** an entry whose present numbers leave no room is refused before the first question, with the rule in the reason; an entry for which a fill exists is asked as before, and the operator must still type values that fit.

### §1.4 Documents

- `docs/backend/config.md`, the back-fill section (`:484-545`): the in-place judgement of the entries whose output is present becomes the fill search of every gap entry — the candidates, the order, the reason reported.
- The docstrings of `_filled_copy`, the loop comment of `_judge_back_fill`, the rule list of `judge_back_fill`, `back_fill_model_limits` and the module; `_IN_PLACE_CONTEXT_PLACEHOLDER`'s comment was checked and stays.
- `docs/backend/config.md`, the back-fill section: its 中止语义 list names the new class of a pre-write refusal — an entry whose present numbers rule out every answer.
- `frontend/README.md` needs no change: it says nothing about the toast's layout. `docs/backend/llm.md:706` and `docs/backend/search.md` state the rules, not the messages.

## §2 Implementation checklist

Three implementers, in parallel — their files do not overlap.

### §2.1 T55, backend (deep-low). `backend/src/packages/harness/config/registry_admin_dtos.py`, `config/search_registry.py`; tests `backend/src/tests/unit/test_models_api.py`, `test_search_api.py`.

### §2.2 T56, frontend (visual-engineering). `frontend/src/components/ui/Toast.tsx`, `Toast.test.tsx`.

### §2.3 T57, backend (deep-low). `backend/src/packages/harness/config/wizard_limits.py`; tests `backend/src/tests/unit/test_config_wizard.py`; `docs/backend/config.md` (the back-fill section).

### §2.4 Out of the whitelist: `core/errors.py`, `app/middleware/error_handler.py`, `config/registry_admin.py`, `config/model_entry.py`, `llm/llm_models.py`, `frontend/src/api/`, every page, the other `break-words` usages, `package.json` and the lock file.

## §3 Tests

### §3.1 Targeted commands

Backend (in `backend/`): `pixi run pytest src/tests/unit/test_models_api.py src/tests/unit/test_search_registry_admin.py src/tests/unit/test_search_api.py src/tests/unit/test_config_wizard.py src/tests/unit/test_core_errors.py src/tests/unit/test_app_error_handler.py -q --asyncio-mode=auto -p no:cacheprovider` — 295 passed before the slice. Frontend (in `frontend/`): `pixi run test -- Toast` — 6 passed before the slice. Static: backend `pixi run lint && pixi run typecheck`; frontend `pixi run lint`.

The six consumer paths of the task-book template (`reply`, `stream_reply`, the tool loop, the compliance retry, `swipe`, `duty`) are not touched: no file under `packages/harness/chat/` changes in this slice.

### §3.2 Cases

**`test_models_api.py`**

| Case | Arrangement | Expected |
|---|---|---|
| A1 (new) `test_a_rejected_base_url_is_not_echoed_in_the_400_body` (parametrized: `create-ftp-with-credentials`, `create-no-scheme`, `update-ftp-with-credentials`, `update-no-scheme`) | POST `/api/v1/models/entries` with `base_url` `ftp://alice:s3cret@example.com/v1`, then `example.com/v1`; PUT the same two on an existing entry | 400; `data.errors` equals `[{"loc": ["body", "base_url"], "msg": "Value error, base_url 必须为 http(s) URL", "type": "value_error"}]` as a whole; the submitted URL is nowhere in the response text |

**`test_search_api.py`**

| Case | Arrangement | Expected |
|---|---|---|
| A2 (new) `test_a_rejected_provider_field_is_not_echoed_in_the_400_body` (parametrized: `create-base-url`, `update-base-url`, `create-kind`, `update-kind`) | POST `/api/v1/search/providers` with `base_url` `ftp://bob:hunter2@example.com/v1` or `kind` `ALICE-S3CRET`; PUT the same two on the seeded provider | 400; `data.errors` equals the one-item list as a whole — `loc` `["body", "base_url"]` or `["body", "kind"]`, `msg` 「Value error, base_url 必须为 http(s) URL」 or 「Value error, 未知搜索 provider kind（合法值: ['bocha', 'zhipu']）」, `type` `value_error`; the submitted value is nowhere in the response text |
| existing `test_create_unknown_kind_rejected`, `test_create_invalid_base_url_rejected` (`:191-205`) | — | assertions unchanged (400); their docstrings say 422 where the cases assert 400 — corrected to 400 |

**`Toast.test.tsx`**

| Case | Arrangement | Expected |
|---|---|---|
| F1 (new) 「长消息：提示条有最大宽度、消息可换行」 | a third probe button fires one error toast with a 400-character unbroken URL | the `status` row's class contains `max-w-[min(28rem,calc(100vw-2rem))]`; the message element's class contains `min-w-0` and `wrap-break-word` |

**`test_config_wizard.py`**

| Case | Arrangement | Expected |
|---|---|---|
| W1 (new) `test_judge_back_fill_refuses_a_gap_entry_no_fill_can_satisfy` (parametrized: `context-one-with-a-generating-role`, `input-over-context`, `fallback-level-context-one`, `embed-only-bound-with-context-one`, `default-max-tokens-over-context`) | the five shapes of the §0.2 table; every entry is named `probe` | `ok=False`; the gap is collected with the stated missing keys; the message names the entry |
| W2 (new) `test_judge_back_fill_still_asks_when_a_fill_fits` (parametrized: `embed-only-context-one`, `default-max-tokens-respected`) | the two positive controls | `ok=True`; the gap is collected with the stated missing keys |
| W3 (new) `test_run_wizard_writes_nothing_when_no_fill_can_satisfy_a_gap_entry` | a preserved `config.yaml` with the first shape of W1; a real run | `SystemExit(1)`; the three files untouched; the probe never called |

**Existing assertions that change.** None. Every existing case of the six backend files and of the Toast suite passes as it is; an implementer who finds one that does not stops and reports it.

### §3.3 Mutation matrix (written before the implementation)

The six files of the backend command are 311 tests after the slice (295 before); the Toast suite is 7 (6 before).

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | the model entry DTOs' URL message carries no value | `{value!r}` back in `registry_admin_dtos.py` | A1 ×4 |
| 2 | the search provider DTOs' URL message carries no value | `{value!r}` back in `search_registry.py` | A2 `create-base-url`, `update-base-url` |
| 3 | the create `kind` message carries no value | `{value!r}` back in the create validator | A2 `create-kind` |
| 4 | the update `kind` message carries no value | `{value!r}` back in the update validator | A2 `update-kind` |
| 5 | the toast row has a maximum width | the `max-w-…` class removed from the row | F1 |
| 6 | the message can shrink | `min-w-0` removed from the span | F1 |
| 7 | the message can break a token | `wrap-break-word` removed from the span | F1 |
| 8 | every gap entry is judged with its fill | the search limited again to entries whose output is present | W1 ×5, W3 |
| 9 | output 0 is tried first | the candidate 0 dropped | W2 `embed-only-context-one` |
| 10 | the default `max_tokens` is a candidate | the second candidate made a plain 1 | W2 `default-max-tokens-respected` |
| 11 | a missing context never fails the sum rule | the placeholder no longer written for a missing context | the existing `test_judge_back_fill_still_asks_about_present_limits_a_fill_can_satisfy` — its `output-present-context-and-input-missing` and `alias-under-models-and-fallback` instances |

### §3.4 Observed (main agent; the sandbox executors on the committed tree `b054784`)

The backend executor exports the committed tree, applies one mutation at a time and compares the failed set with 「must fail ∪ explained」; the frontend executor does the same on the six files under `src/components/ui`. The real tree was untouched in every row. Baseline in the sandboxes: 311 passed (backend, the six files) and 30 passed (frontend).

| Row | Red | Planned cases | Connected cases that went red with them |
|---|---|---|---|
| 1 | 4 | A1 ×4 (`create-ftp-with-credentials`, `create-no-scheme`, `update-ftp-with-credentials`, `update-no-scheme`) | — |
| 2 | 2 | A2 `create-base-url`, `update-base-url` | — |
| 3 | 1 | A2 `create-kind` | — |
| 4 | 1 | A2 `update-kind` | — |
| 5 | 1 | F1 — the row's class no longer contains `max-w-[min(28rem,calc(100vw-2rem))]` | — |
| 6 | 1 | F1 — the message's class no longer contains `min-w-0` | — |
| 7 | 1 | F1 — the message's class no longer contains `wrap-break-word` | — |
| 8 | 6 | W1 ×5, W3 | — |
| 9 | 1 | W2 `embed-only-context-one` | — |
| 10 | 1 | W2 `default-max-tokens-respected` | — |
| 11 | 42 | the three instances of `test_judge_back_fill_still_asks_about_present_limits_a_fill_can_satisfy` (`zero-output-embed-only-unbound`, `output-present-context-and-input-missing`, `alias-under-models-and-fallback`) and W2 `default-max-tokens-respected` | the 38 existing cases listed below |

The plan (row 11) named two of the three instances of that case; the observation shows all three, W2's instance, and the 38.

**Row 11's 38 connected cases** — each has a gap entry without a context length; under the mutation the fill copy goes without one too, the loader refuses it, and the run stops before the first question:
`test_an_alias_across_models_and_a_fallback_level_is_asked_once`, `test_back_fill_aborts_when_an_injected_answer_is_absent`, `test_back_fill_accepts_a_whitespace_only_answer_as_enter`, `test_back_fill_asks_again_when_the_prefill_breaks_the_sum`, `test_back_fill_asks_plainly_when_the_endpoint_does_not_report`, `test_back_fill_cleans_its_temp_file_when_the_final_replace_fails`, `test_back_fill_dry_run_reports_and_writes_nothing`, `test_back_fill_fills_a_fallback_level_gap_entry`, `test_back_fill_fills_a_gap_entry_named_by_a_padded_binding`, `test_back_fill_is_not_stopped_by_a_raising_probe`, `test_back_fill_judges_duplicate_names_like_the_loader`, `test_back_fill_judges_the_rest_without_the_gap_entries`, `test_back_fill_keeps_a_typed_value_over_the_prefill`, `test_back_fill_keeps_an_older_backup_when_the_temp_write_fails`, `test_back_fill_leaves_no_temporary_file`, `test_back_fill_makes_no_query_in_a_dry_run_or_in_the_non_interactive_mode[dry-run]`, `test_back_fill_non_interactive_with_gaps_fails_loud`, `test_back_fill_offers_the_reported_context_length_and_enter_accepts_it`, `test_back_fill_prints_one_probe_line_per_gap_entry_without_the_key`, `test_back_fill_probes_once_per_gap_entry_before_the_first_prompt`, `test_back_fill_probes_the_endpoint_the_runtime_uses`, `test_back_fill_reasks_a_non_integer_then_aborts`, `test_back_fill_reasks_an_empty_answer_when_nothing_is_reported`, `test_back_fill_reasks_an_inconsistent_entry_then_aborts`, `test_back_fill_reasks_only_the_bad_key`, `test_back_fill_reports_a_write_failure_and_leaves_no_temp_file`, `test_back_fill_resolves_the_probe_key_like_the_runtime[declared-variable-unset]`, `test_back_fill_resolves_the_probe_key_like_the_runtime[keyless]`, `test_back_fill_still_reasks_a_fixable_inconsistent_entry`, `test_back_fill_treats_a_probe_result_of_another_length_as_not_reported`, `test_back_fill_writes_the_limits_and_keeps_a_backup`, `test_judge_back_fill_accepts_a_file_that_may_be_asked_about`, `test_judge_back_fill_refuses_a_zero_output_gap_entry_bound_to_a_generating_role`, `test_run_wizard_back_fills_the_preserved_config`, `test_run_wizard_dry_run_lists_gaps_and_writes_nothing`, `test_run_wizard_exits_when_the_back_fill_fails`, `test_run_wizard_passes_its_probe_to_the_back_fill`, `test_the_gap_pairs_are_collected_once_per_entry_object`.

**Why the 38 are known to fail for that reason.** The executor's log shows the refusal only where a case prints or introspects the report. So the row's mutation was applied once more in the sandbox and the wizard file was run with a plugin that records every refusal `_fill_refusal` returns, per case; the sandbox was restored afterwards and checked byte-identical to the committed file. Of the 42 failures, 41 recorded 「… max_context_length: Input should be a valid integer」; `test_back_fill_fills_a_fallback_level_gap_entry` recorded 「multimodal_fallback: local.max_context_length: Field required」 — the same missing context on a fallback-level entry.

**What the matrix found.** No weak case: every planned case went red under its own row on the first pass. The first pass reported row 11's 38 failures as undeclared; they are declared since, with the reason above.

**Gates on `b054784`.** The backend's six files: 311 passed (295 before the slice). `coverage-gates` — 4320 passed in the full suite with coverage (4304 before the slice), all 24 module groups ≥ 80 %. `lint` and `typecheck` clean; comment gates 0 violations; `red-probe-gate` passes; the document gates pass; prose pins 71; the assertion freeze 11776 / 881 (11758 / 880 before the slice); root `gates` exit 0. Frontend: the Toast suite 7 passed (6 before the slice); the whole suite 737 passed (736 before the slice) with every file ≥ 80 %; lint clean.

**By hand.**
- T55, through the real exception handlers (the probe of §0.2, run again on this tree): the four bodies carry 「Value error, base_url 必须为 http(s) URL」 and 「Value error, 未知搜索 provider kind（合法值: ['bocha', 'zhipu']）」; neither the credentials nor the submitted URL is anywhere in a body. The handler logs the same list, so its warning line carries them no more either.
- T56, the real `ToastProvider` in the headless Chrome on the harness of §0.2, before the slice → after it:

| Message | Viewport | Row width | Row left edge | Span client / scroll width | Span height |
|---|---|---|---|---|---|
| 3 characters | 1280 | 300 → 300 | 964 → 964 | 214 / 214 → 214 / 214 | 20 → 20 |
| 439 characters, an unbroken URL | 1280 | 3331 → 448 | −2067 → 816 | 3245 / 3245 → 362 / 362 | 60 → 220 |
| 373 characters, Chinese prose | 1280 | 1264 → 448 | 0 → 816 | 1178 / 1178 → 362 / 362 | 100 → 300 |
| 3 characters | 360 | 300 → 300 | 44 → 44 | 214 / 214 → 214 / 214 | 20 → 20 |
| 439 characters, an unbroken URL | 360 | 3331 → 328 | −2987 → 16 | 3245 / 3245 → 242 / 242 | 60 → 320 |
| 373 characters, Chinese prose | 360 | 344 → 328 | 0 → 16 | 258 / 258 → 242 / 242 | 420 → 440 |

  After the slice no row is wider than 448 px or than the viewport minus 32 px, no row starts left of 16 px, the message's scroll width equals its client width, and the close button keeps its 16 px inside the row.
- T57, the seven shapes of §0.2 through `judge_back_fill_text` on this tree: the four shapes with no fill are `ok=False`, each naming the sum rule; the two with a fill are `ok=True` with the stated missing keys; a present output of 0 on a generating entry is refused as before.

## §4 Acceptance (machine-checkable; main agent)

| What | Command | Expected |
|---|---|---|
| Unit, backend (targeted) | §3.1 | exit 0, all passed |
| Unit, frontend (targeted) | §3.1 | exit 0, all passed |
| Static | backend `pixi run lint && pixi run typecheck`; frontend `pixi run lint` | clean |
| Coverage | backend `pixi run coverage-gates`; frontend `pixi run coverage` | every module group ≥ 80 %; every file ≥ 80 % |
| Red probes | `pixi run red-probe-gate` | passes — the slice adds no public function; the touched modules are already in the baseline or under a probe |
| Documents | `cd backend && pixi run docs-truth && pixi run doc-counts`; `python3 scripts/todo_freeze_check.py --enforce` at the root | clean |
| Root gates | `pixi run gates` | exit 0 |
| Mutations | §3.3 | every row red for the stated reason |
| By hand | the real `ToastProvider` in a headless Chrome, on the harness of §0.2: the URL and the prose message at 1280 and 360 | after the fix: no row wider than 448 px or than the viewport minus two rem; no row starting left of one rem; the span's scroll width equals its client width |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice review-residuals` | 8/8 PASS on the final tree |

## §5 Risks, recorded observations and mitigations

1. **A message that no longer shows the value.** An operator who typed a wrong scheme sees the rule, not their URL; the field still holds what they typed.
2. **A valid URL with credentials is stored and echoed as it is.** `https://user:password@host` passes the validator (§0.2). Whether the registry should refuse userinfo in a URL is the owner's decision — put before them in the pull request; not changed here.
3. **A toast is now at most 448 px wide.** A long message wraps into several lines instead of one wide one; on a phone it already did.
4. **The verdict refuses earlier.** An entry whose present numbers leave no room for any answer is refused before the first question instead of after three rounds of them; the reason names the rule. The four shapes are measured (§0.2).
5. **The fill search is per entry.** Two gap entries that each fit alone and only conflict together are still judged together by the final whole-section check, after the questions — as before.
6. **The reason of a refusal is the last candidate's.** For an entry refused by both candidates the message shows the sum rule (or the rule that refused output 1), not the zero-output rule that refused output 0.
7. **A quoted number in `default_params.max_tokens`.** The candidate is read through `ChatRequestParams`, so `max_tokens: "500"` gives the candidate 500, as the registry reads it.

## §6 Discipline (verbatim constraints for implementers)

- **Whitelist.** T55: `backend/src/packages/harness/config/registry_admin_dtos.py`, `config/search_registry.py`, `backend/src/tests/unit/test_models_api.py`, `test_search_api.py`. T56: `frontend/src/components/ui/Toast.tsx`, `Toast.test.tsx`. T57: `backend/src/packages/harness/config/wizard_limits.py`, `backend/src/tests/unit/test_config_wizard.py`, `docs/backend/config.md` (the back-fill section only).
- Every existing assertion stays. No `noqa`, `type: ignore`, `eslint-disable`, skip, xfail, sleep, real network, new dependency, no change to an implementation to make a test pass.
- Every backend test `async def … -> None` with a Chinese docstring; Chinese Google-style docstrings on every function; Model Classes in unit files. On the frontend, Chinese comments, the lint baseline of `frontend/README.md` (no `any`, no `@ts-ignore`).
- Assert machine values: whole-item equality for an `errors` list, absence of the submitted value in the response text, class strings. Never a sentence of an implementation message as a fragment test.
- No defensive branch, helper or abstraction beyond what §1 names. Comments state why, never the slice or the review.
- Report every place where this book and the code disagree.

## §7 Review record

**Implementation — three implementers in parallel (`ba04e41`, `bd45d7e`, `b054784`).** Each delivery was read against the book diff by diff and every gate was re-run by the main agent. The T57 report was retrieved; the T55 and T56 reports could not be — the background channel and the session reader both returned an error — so for those two the evidence is the diff and the gates, not a report. T57's report named three judgment calls, all accepted: the rule list that §1.4 first attributed to `_judge_back_fill` lives in `judge_back_fill`'s docstring (§1.4 is corrected); the fallback-level entry of W1 is named `probe`; the 中止语义 list of the back-fill section gained the new refusal class (§1.4).

**Next:** the first review round, on the tree that carries the implementation, this record and the by-hand record.
