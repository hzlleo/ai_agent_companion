# T55–T57 — review residuals: validators that state the rule without the value, a toast that stays inside the viewport, a back-fill verdict that knows when no fill can work

## Summary (12 lines)

1. Scope: ledger T55 and T56 (P3; found by the reviewer of T48) and T57 (P3; measured and registered by the main agent in slice 19). Three small defects in three places: the admin DTOs' validators, the toast component, the wizard's back-fill verdict.
2. No new decision by the owner: the three rows were registered with their fix direction; this book settles the details — the URL message states the rule and echoes nothing, not even the scheme; the search provider's `kind` validators get the same rule; the toast's stack carries a viewport-safe minimum and maximum width and the message gets the canonical Tailwind v4 wrapping utility; the verdict tries fills against the registry's own judgement.
3. T55 — `_validate_http_base_url` builds its message with the rejected value. It exists twice (the model entry DTOs and the search provider DTOs), and a URL with credentials puts them into the 400 body, the console toast and the handler's warning log. **Fix:** the message is 「base_url 必须为 http(s) URL」, in both copies.
4. The sweep the row asks for: the two `kind` validators of the search provider DTOs echo the raw value the same way — same rule. The sweep (§0.2) runs four mechanical passes over `backend/src` and keeps, in two tables, the sites that echo what a caller sent into a message or a `reason`; none of the others carries a credential class — they name an entity, a content type, a tag or the caller's own text — recorded, left.
5. T56 — the toast row has a 300 px floor and no ceiling, and its message span has no wrapping utility. Measured in a real browser: a 439-character URL makes a row 3331 px wide whose left edge is 2067 px off the screen. **Fix:** the stack that positions the toasts carries `min-w-[min(300px,calc(100%-2rem))] max-w-[min(28rem,calc(100%-2rem))]` — percentages of the layout viewport, so neither a scrollbar nor a very narrow viewport can push the row out; the message span gets `min-w-0 wrap-break-word`.
6. T57 — the verdict judges a gap entry with one placeholder triple and treats every model-level rule failure as something answers may fix; the in-place judgement covers only entries whose output is already present. **Fix:** every gap entry is judged with a fill — for a missing output, two candidates in increasing order; a missing context is filled so that the sum rule can never fail on it; the first fill the registry's own judgement accepts decides; when none is accepted, the run is refused before the first question.
7. Measured with a prototype on twelve shapes: five shapes that were asked and refused after the questions are now refused at once; five shapes that are asked today are still asked; the two refused today are still refused.
8. Tests: HTTP-level cases for T55 (the body of the real handlers), one component case for T56 (class strings — the house idiom; jsdom lays nothing out), verdict cases and a `run_wizard` case for T57. The first review round added the large-number cases (W4) and a case for `default_params` given as a model instance (W5), one assertion to W1 and one to F1. No assertion of a case that predates the slice changes.
9. By hand: the real `ToastProvider` in a headless Chrome on thirteen cases across five viewport widths (1280, 460, 360, 320, 300), with and without a vertical scrollbar — six of them before the slice and at every stage since, all thirteen after the first implementation and after the review round.
10. Out of this slice: a valid `https` URL with credentials is accepted, stored and echoed as it is (measured; put before the owner); entity names in 409 / 404 messages; the other echo sites of the sweep's tables; the twenty-two places that put an exception's text (`str(exc)`) into a `reason` (listed, measured on one site); the eight existing `break-words` usages; the identity churn of `useToast()`.
11. Frontend: one component file and its test. Backend: two DTO modules and the wizard verdict. No new dependency.
12. Commits as landed: ledger first (`a53d8ed`, which also records slice 19's merge point and places T57 after T56 in the table), this book (`0e74f15`), the three changes (`ba04e41`, `bd45d7e`, `b054784`), the first record (`d458959`), the corrections of the first review round (`cb24dd5`, `a90863a`, `a0cd232`), the records of the review rounds — from `325abbe` to the commit that carries this sentence, every commit changes this book only; the LEDGER slice record has not been written — it closes the slice after the last review round.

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
- Tests: `test_models_api.py:266-282` (`test_create_entry_invalid_payloads_400`) posts `ftp://127.0.0.1:9000/v1` and asserts the status and the code; `:339-345` (`test_update_entry_invalid_base_url_400`) sends `not-a-url` with a PUT and asserts the status and the code; `test_search_api.py:191-205` posts `kind` `bing` and `base_url` `ftp://bad.test` and asserts the status only. No backend case asserts either message. On the frontend, `ModelEntryDialog.test.tsx:18` matches the form model's own message (`modelsFormModel.ts:158`), and `:96` pins the 409 message 「模型条目名已存在: main」 — not touched by this slice.
- No living document quotes either message (`docs/backend/llm.md:706` states the rule — 「`base_url` 须 http(s) URL」 — and stays true).
- A valid URL with credentials, measured through the real router on `b054784` (a scratch configuration directory, removed afterwards): `POST /api/v1/models/entries` with `base_url` `https://alice:s3cret@example.com/v1` returns 200, and the URL is in the create response, in the masked list and in the stored `config.yaml` as it is; the pre-write backup made by that call does not contain it.
- The entry-level refusal (a capability rule) builds its `reason` with pydantic's `str(exc)` (`config/registry_admin.py:120`), whose text carries a truncated repr of the validated entry. Measured on `b054784` on the four shapes that reach it — the sum rule on create with a four-character and with a one-character name, a zero output on a chat role, the sum rule on update — the `reason` shows the entry's name and about the first twenty-five and the last twenty-five characters of the repr; the URL never appears, because pydantic keeps the head and the tail of a long repr and elides the middle, and `base_url` is the third of the entry's twelve fields. (A fifth shape, with `default_params` in the body, is refused by the DTO with 400 and never reaches it.) The warning line of that refusal logs the message only, not the details.

**T55 — the sweep.** Method — an AST sweep of `backend/src` outside the tests, in four passes, plus every `details` that carries `str(exc)`.

- **Pass 1.** Every `raise` whose exception call carries an f-string with an interpolation, at any depth — 213 statements — and every `message`, `error_message` or `msg` keyword outside a `raise` that carries one directly — 45.
- **Pass 2.** Every other value a `raise` call or such a keyword receives — neither a string constant nor such an f-string — 815 in all, 608 of them outside `channels/` and `tools/`. Those 608 were sorted by where the value comes from: an attribute, for the most part an `ErrorCode` constant (292); a dictionary — 204 a `details`, one a `headers`, one a custom validator's context (206); an exception object passed on, a non-string constant, a concatenation, arithmetic, a truncated text or an item of a mapping or of a helper's result (68); a call (18 — `str` of an exception, a path or an upstream message, a validator's message, an i18n lookup, `details.model_dump`, two helpers that join an upstream service's error code and message, and two one-offs); a parameter (18 — a message, a source label, a channel label, a limit, a name, a reason); a code constant (5); and one name bound to an f-string (`app/api/memories.py:959-964`: a dream run's error text, or its counts in a success message).
- **Pass 3.** Every call a pass-2 origin makes — directly, through the name it is bound to, or inside a concatenation — is resolved to its definition by function name across modules, same-named functions included, and followed through what those helpers return or store under a message-like name. Nine helpers return or store an interpolated string. Five are in the read scope: `_decode_card_file` (`app/api/personas.py:163` — a card file's parse error), `annotate` (`multimodal/sticker_service.py:601` — the text of a failure and a model entry's name), `format_validation_reason` (`config/validation_reason.py:19` — a validation summary that the startup error concatenates, `config/models.py:1765`), `_normalize_tags` (`multimodal/sticker_service.py:1072` — a tag and a count) and `_validate_sample` (`voice/voiceprint_service.py:692` — a sample's content type, sizes and measures, and the text of two exceptions, the second being the `ValueError` of `probe_audio`, which carries the format number read from a WAV header, `voice/voiceprint_audio.py:88`). Four sit under `tools/` and `channels/`, which were not read: `execute`, two `invoke`, and `_method_url` (`channels/telegram/tg_client.py:434` — the Bot API request URL, not a message).
- **Pass 4.** Every call site of a function one of whose parameters is used, as a bare name, in a `raise` argument or a message keyword inside it — 35 function names, a call matched by the function's bare name — and every argument in that parameter's position that is not a string constant. Outside `channels/` and `tools/` there are 35 such arguments — fifteen f-strings, eleven names, six calls, three attributes: counts, a constant text, settings, configuration paths, names read from the configuration, the text of an exception, a message parameter forwarded to a parent class (`llm/client.py:146`; no call site passes it), and the names of entries (`app/api/models.py:124`, `config/registry_admin.py:442`, `:516`).

The two other ways a message can be built were checked apart from the passes: `.format` builds no error message outside the prompt templates (its other uses are chat replies, a response header, a data URL, a reminder's text and a privacy notice), `%` builds no message at all, and no text of the i18n message table has a placeholder (`core/i18n_messages.py`), so the resolver that fills a code's text from `details` cannot carry a value into a message.

Every hit outside `channels/` and `tools/` was read one by one on the current tree — pass 2's by the kind of its origin; the hits under `channels/` and `tools/` were listed and not read. (Before the second review round the sweep was a single-line grep, `message=f"…"`, 97 hits, which missed the multi-line forms.) A `details` dictionary carries values as structured fields, not as message text, and was not read as a message — except its `reason` key (the second table).

The first table keeps the sites where a value the caller sent — a field of an HTTP request, or an argument of an LLM tool call — appears in a message that goes back to a caller or into the log of a handled exception. Identifiers of the server's own configuration, counts, limits and settings are not echoes of what the caller sent and are not listed.

| Site | What it echoes | Class | Decision |
|---|---|---|---|
| `registry_admin_dtos.py:53`, `search_registry.py:288` (on `a53d8ed`) | the whole URL | may carry credentials | fixed |
| `search_registry.py:355`, `:444` (on `a53d8ed`) | the raw `kind` | a free string, no credential class, same DTO family and the same shape | fixed |
| `voice/voiceprint_service.py:462` (the verify route) and `:323-333` (the enroll route, one message per sample) — the messages are built at `:727` and at `:764` | the audio `content_type` of a sample; and, for a WAV header that names an unsupported format, the format number read from the file (`voice/voiceprint_audio.py:88`) | a content type; a number read from the uploaded bytes | left — recorded |
| `multimodal/sticker_service.py:520-524` (the patch route) and `:854-860` (the upload route, one message per item) — the message is built at `:1091-1094` | a tag the caller submitted | the caller's own text | left — recorded |
| `multimodal/sticker_service.py:825` | the image `content_type` of an upload item | a content type; a per-item result message, not a raise | left — recorded |
| `multimodal/mm_models.py:122` — `LookAtRequestModel`, validated by the look-at route (`app/api/look_at.py:217`) and by `describe` (`multimodal/look_at.py:167`) | the MIME type of an image | a content type; reaches a 422 through `details.reason` | left — recorded |
| `app/api/personas.py:181`, which feeds the raise at `:232-239` (`details.reason`) and the batch-import result at `persona/service.py:1058` | a card file's parse error | the uploaded file's own text, to the uploader | left — recorded |
| `registry_admin.py:423`, `:486`, `:560`, `:567`; `search_registry.py:658`, `:710`, `:777`, `:787`; `config/models.py:1967` | an entry's name from the body or the path; a binding pair — the role and the entry the caller named | identifiers the caller must see to know which one | left |
| `search/search_service.py:174` — reached from the web-search tool (`search/tool.py:105`), not from a route | pydantic's text for an invalid search query — measured: a query over 256 characters appears in the message as its head and its tail | the model's own search text | left — recorded |
| `multimodal/mm_models.py:180` — `LookAtToolArgsModel`, a tool argument | the MIME type of an image | a content type | left — recorded |
| `persona/core_memory.py:353`, `:364-367`, `:391` — the `edit_core_memory` tool (`:572`) | a memory block's label — one of a fixed four-entry dict (`persona/core_memory.py:349`) | an identifier from a fixed vocabulary | left |

Not in the table: the configuration-file surface — the loader, the registries' file parse and the wizard echo the operator's own file. So do the trait library's validators: they check the official preset files, and the import route puts their text into a `reason` when those files fail to load (`app/api/personas.py:535-540`). So do two container validators of `config/models.py` that the admin routes cannot reach, because those routes never write `multimodal_fallback` or `role_bindings` (`:1831`, `:1955`). Identifiers of the server's own configuration are not echoes of what the caller sent: a model entry's name in an annotation result (`multimodal/sticker_service.py:676`, returned by `app/api/stickers.py:252`), a provider's name and the name of its key's environment variable (`search/search_service.py:364`), and the duplicate names of a section no route writes (`config/search_registry.py:579` — reached only through `mutate_section`, which nothing calls outside the tests). Nor is a provider `kind` (`config/models.py:2133`, `search/search_service.py:409`): `SearchProviderEntry.kind` is a `Literal` (`config/models.py:2157`), so neither branch is reachable from a request. The extension-tool models of `config/models.py:2336-2416` belong to the configuration-file surface too: they are validated only when `extensions_config.json` is loaded (the admin routes never touch that file — `app/api/models.py:16`, `config/registry_admin.py:40`); they name a header or a query parameter and never a value, except `:2399-2400`, which echoes a header value whose `{env:}` placeholder is malformed.

The second table lists the sites that put `str(exc)` into a `reason` — 22 in 13 files — by what the exception is.

| The exception | Sites | Where it comes from |
|---|---|---|
| a pydantic `ValidationError` — its text carries a truncated repr of the validated input | `app/api/look_at.py:222`; `multimodal/look_at.py:172`; `app/api/personas.py:159`; `voice/tts_client.py:123`; `voice/tts_stream_client.py:301`; `config/registry_admin.py:120`; `llm/intimate_router.py:85` | the look-at route; the `describe` service (the route and the tool); the import route; the speech route (`app/api/voice.py:214`), the console and the realtime session; the realtime session alone; the model-entry routes; the configuration |
| a JSON decode error — its text carries a position | `app/api/personas.py:151`; `memory/dreaming.py:493`, `:542`, `:591` | the import route's body; a model's output |
| a `ValueError` | `multimodal/look_at.py:276`; `app/api/personas.py:483`, `:539` | a tool argument (base64); the preset library |
| whatever a catch-all caught | `config/search_registry.py:155`, `:181`; `config/section_admin.py:124`, `:438`, `:461`; `memory/models.py:230`; `persona/service.py:328` | the configuration file; its persistence; a stored row being read (`memory/service.py:160`); a card merged on the update route |
| whatever a wrapper caught | `config/loader.py:167` | the configuration file |

Of these only the registry site was measured (above). A catch-all that caught a pydantic error carries the same truncated repr.

Not read: the channel adapters (`channels/`) and the tool layer (`tools/`). One observation from their listing: `channels/wecom/wecom_runner.py:699`, `:716` put the URL of an inbound attachment into the exception message and `details.url`; whether such a URL carries a credential was not examined.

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
- Tailwind 4.3.5, tailwind-merge 2.6.1, Vite 6.4.6 (`frontend/node_modules/*/package.json`; `frontend/package.json:25`, `:28`, `:48`, `:50` state `^2.5.0` for tailwind-merge, `^4.0.0` for `@tailwindcss/vite`, `^4.0.0` for tailwindcss, `^6.0.0` for vite). From the Tailwind documentation and source: `wrap-break-word` is `overflow-wrap: break-word` and is the canonical name; `break-words` still compiles as a deprecated alias (the source's `DEPRECATION_MAP` maps it to `wrap-break-word`); `wrap-anywhere` is `overflow-wrap: anywhere`, which also lets a flex child shrink; `max-w-[<value>]` is `max-width: <value>`; two `max-w-*` classes on one element do not combine — the smaller limit has to be written as one `min()`. Sources: https://tailwindcss.com/docs/overflow-wrap , https://tailwindcss.com/docs/max-width , and `packages/tailwindcss/src/canonicalize-candidates.ts` of the Tailwind source.
- Precedents in the frontend: the idiom for a text block that must shrink and wrap is a `min-w-0 flex-1` wrapper next to `break-words` text (`SkillsPanel.tsx:272-276`, `DirectivesPanel.tsx:164-165`, `FactsPanel.tsx:235-236`); `break-words` appears eight times in six files and `wrap-*` nowhere; the dialog sizes are `max-w` tiers (`Dialog.tsx:24-30`).
- Tests: `Toast.test.tsx` has three suites and six cases, all on text, roles and timers; no class assertion. The house idiom for a class assertion is `expect(element.className).toContain('…')` — six uses in five files (`AppShell.test.tsx:28-30`, `Button.test.tsx`, `display.test.tsx`, `ConfirmDialog.test.tsx`, `CuratedTab.test.tsx`); `toHaveClass` is not used. No storybook, no screenshot test, no computed-style assertion anywhere. Baseline: `cd frontend && pixi run test -- Toast` → 6 passed (1 file).

**T57 — the rules and the verdict.**
- `LlmModelEntry`: `max_context_length` ≥ 1 (`model_entry.py:111`), `max_input_tokens` ≥ 1 (`:112`), `max_output_tokens` ≥ 0 (`:113`), `default_params: ChatRequestParams | None` (`:119`). `_validate_capability_limits` (`:144-170`) raises three rules, each a model-level failure: output 0 only for an embed-only entry (`:162`), input + output ≤ context (`:164`), `default_params.max_tokens` ≤ output (`:170`). `ChatRequestParams.max_tokens` is ≥ 1 or `None` (`llm_models.py:287`); the class has no rule of its own.
- The verdict (`wizard_limits.py`): `_validate_entry` `:300`; `_PLACEHOLDER_LIMITS` `:331-335`; `_IN_PLACE_CONTEXT_PLACEHOLDER` `:340`; `_fault_outside_gaps` `:420`; `_pre_check_unfixable_reason` `:605`; `_validation_failure_is_unfixable` `:656`; `_filled_copy` `:686`; `_judge_back_fill` `:711`. In `_judge_back_fill` the pre-check runs for every gap entry (`:779-782`); the in-place judgement runs only when the output is present (`:783-801`).
- Measured before the slice (`judge_back_fill_text`, seven shapes): a gap entry passes the verdict (`ok=True`) in each of these shapes — context 1 with a generating role and input and output missing; input 5 over context 4 with the output missing; a fallback level with context 1 and input and output missing; default `max_tokens` 500 with context 100 present; and — correctly — an embed-only entry with context 1 (input 1 and output 0 fit) and default `max_tokens` 500 with output and context missing. A present output of 0 on a generating entry is refused. (This list has seven shapes; the prototype table below has twelve rows.)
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

- A valid `https` URL with credentials in its userinfo is accepted by the validator, stored in `config.yaml` and returned as it is by the create response and the masked list (measured — §0.2). Whether that is wanted is the owner's call (§5).
- The entity names in the 409 / 404 messages and the other echo sites of the sweep's two tables.
- The eight `break-words` usages (a deprecated alias that still compiles).
- `useToast()` returns a new object whenever the toast list changes (the context value is rebuilt on every render of the provider); no page puts it in an effect's dependency list today (grep: none), so nothing loops.

## §1 Design decisions

### §1.1 A validator states its rule (`registry_admin_dtos.py`, `search_registry.py`)

- Both copies of `_validate_http_base_url` raise 「base_url 必须为 http(s) URL」. The value is not echoed — not even its scheme: the scheme is user text too, and the rule is clear without it.
- Both `_validate_kind` validators raise 「未知搜索 provider kind（合法值: ['bocha', 'zhipu']）」 — the legal values stay (they are constants), the submitted value goes.
- Each validator's docstring says that its message never carries the submitted value, and why: a URL can carry credentials, and the message reaches the response, the console and the log.
- **Why not merge the two copies of the URL validator into one function:** the duplication predates this slice and lives in two registries that do not import each other; merging them is a refactor, not the fix. Each copy gets its own failing case instead.
- **Why the other sites stay:** an identifier in a 409 / 404 message is how the operator learns which entry is meant; a content type, a search text and a card file's own parse error carry no credential and go back to the caller who sent them (the sweep's first table, §0.2). None is the defect the row names. The `reason` sites of the second table are a pattern of their own — an exception's text, with a truncated input repr where the exception is pydantic's — and are listed, not changed: on the registry site the URL cannot appear (§0.2).

### §1.2 A toast that stays inside the viewport (`Toast.tsx`)

- The stack that positions the toasts (`:69` on `a53d8ed`, `:74` on the current tree) — the fixed box one rem from the right edge — carries the width contract: `min-w-[min(300px,calc(100%-2rem))] max-w-[min(28rem,calc(100%-2rem))]`. The rows stretch to the stack's width, so the row itself carries no width class. 28 rem (448 px) is Tailwind's `max-w-md`, between the dialog's `sm` and `md` tiers; 300 px is the floor the row had before the slice.
- **Why percentages and not `100vw`:** a percentage of a fixed box resolves against the viewport without a classic scrollbar, while `100vw` includes it — on a page with a vertical scrollbar the row's left inset shrank from one rem to one pixel (measured on the first implementation: 360 and 460 px viewports with a 15 px scrollbar).
- **Why the minimum is a `min()` of its own:** a fixed 300 px floor beat the maximum below a 332 px viewport and pushed 16 px of the row off the screen (measured on the first implementation: a 300 px viewport). Now the row simply gets narrower.
- The message span (`:82` on `a53d8ed`, `:87` on the current tree) gains `min-w-0 wrap-break-word`: `min-w-0` lets the flex child shrink below its longest token — the idiom the other text blocks already use; `wrap-break-word` breaks a token that still does not fit. It is the canonical name in Tailwind v4 (4.3.5 is installed); `break-words`, which the rest of the codebase uses, is the deprecated alias of the same utility.
- **Why not `wrap-anywhere` alone:** it also lets the child shrink, and would work; the pair names the two things that must happen — the child may shrink, the text may break — and matches the idiom of the other text blocks.
- **Why not a full-width strip with `left-4`, `items-end` and a `pointer-events` switch:** a strip that spans the viewport must hand pointer events back to every row, and with `items-end` stacked rows no longer share one width — keeping that would take a second box; the limits on the existing box reach the same contract with two classes and no new element.
- Nothing else changes: the variants, the close button, the timers; two stacked rows still share one width.
- **What a test can prove:** jsdom lays nothing out, so the component case asserts the class strings of the stack and of the span, in the house idiom. The layout itself is checked by hand in a real browser (§3.4).

### §1.3 A verdict that tries the fill (`wizard_limits.py`)

- Every gap entry is judged as it would stand after a fill, kept in place in the section copy, with the bindings that name it — the judgement the slice before this one used for entries whose output is present. It now runs for every gap entry.
- The fill: a missing input becomes 1; a missing context becomes the larger of `_IN_PLACE_CONTEXT_PLACEHOLDER` (`2**31`) and the filled input + output — the two read as integers the way the entry model reads them (`TypeAdapter(int)`), a step that cannot fail because the pre-check has already validated them — so a context that is missing never fails the sum rule, whatever the other numbers are; a missing output takes, one after the other, two candidates — 0, then the smallest value that can generate: `default_params.max_tokens` when the entry carries one (a mapping or an already-built `ChatRequestParams` — both forms the registry accepts), else 1. An output that is present is the only candidate.
- The candidates are exact: output 0 is legal only for an embed-only entry that no generating binding names and that is not a fallback level — the registry's own rules refuse it otherwise, so trying it first never lets an entry through that has no fill. When some output above 0 would fit, the smallest generating value fits too (it leaves the most room under the sum rule and satisfies the default-`max_tokens` rule). A probe of 490 shapes — seven subsets of missing keys across fourteen placements, with ordinary and with large values, each compared with an independent feasibility test — shows no false refusal and no false acceptance once the context fill is as above (§7).
- The first candidate that passes ends the search; when both are refused, the entry is refused with the heading the in-place judgement already uses and the reason of the **last** candidate. For a missing output the last candidate generates, so when it is refused it is by the sum rule: the message names the numbers that do not fit, not the refusal of output 0. When the output is present, the single candidate's reason is whatever rule refused it.
- The pre-check does not change: it still refuses a nameless entry, a structure fault, and a failure on a field the questions cannot reach, with its own messages. The fill search runs after it.
- `_output_candidates(raw_entry)` and `_fill_refusal(data, gap_pairs, config_path, gap, raw_entry)` are private; `_filled_copy` takes the candidate output.
- **Why not decide the rule in the wizard:** the registry owns the rules and their messages; the wizard only proposes fills and asks. A rule written twice would drift.
- **Why the placeholder is a floor and not the fill:** the registry puts no upper bound on the limits. With the constant alone, an entry whose input, output or default `max_tokens` is at or above `2**31` and whose context is missing was refused although a context above the sum would pass — 81 false refusals in the 490 shapes, found by the first review (§7).
- **What the operator sees:** an entry whose present numbers leave no room is refused before the first question, with the sum rule in the reason; an entry for which a fill exists is asked as before, and the operator must still type values that fit.

### §1.4 Documents

- `docs/backend/config.md`, the back-fill section: the in-place judgement of the entries whose output is present becomes the fill search of every gap entry — the candidates, the order, the context fill, the reason reported; its 中止语义 list names the new class of a pre-write refusal — an entry whose present numbers rule out every answer.
- The docstrings of the module, `_output_candidates`, `_filled_copy`, `_fill_refusal`, `judge_back_fill`, the loop comment of `_judge_back_fill`, and the comments of `_IN_PLACE_CONTEXT_PLACEHOLDER` and `_INT`. `_pre_check_unfixable_reason`'s docstring no longer calls the pre-check the single decision point nor reserves the in-place judgement for entries whose output is present — the first implementation left it on the old rule because the main agent had told its implementer not to touch that function; it was corrected in the review round. `back_fill_model_limits`'s docstring states no rule that changed and stays as it is.
- `frontend/README.md` needs no change: it says nothing about the toast's layout. `docs/backend/llm.md:706` and `docs/backend/search.md` state the rules, not the messages.

## §2 Implementation checklist

Three implementers, in parallel — their files do not overlap.

### §2.1 T55, backend (deep-low). `backend/src/packages/harness/config/registry_admin_dtos.py`, `config/search_registry.py`; tests `backend/src/tests/unit/test_models_api.py`, `test_search_api.py`.

### §2.2 T56, frontend (visual-engineering). `frontend/src/components/ui/Toast.tsx`, `Toast.test.tsx`.

### §2.3 T57, backend (deep-low). `backend/src/packages/harness/config/wizard_limits.py`; tests `backend/src/tests/unit/test_config_wizard.py`; `docs/backend/config.md` (the back-fill section).

### §2.4 Out of the whitelist: `core/errors.py`, `app/middleware/error_handler.py`, `config/registry_admin.py`, `config/model_entry.py`, `llm/llm_models.py`, `frontend/src/api/`, every page, the other `break-words` usages, `package.json` and the lock file.

## §3 Tests

### §3.1 Targeted commands

Backend (in `backend/`): `pixi run pytest src/tests/unit/test_models_api.py src/tests/unit/test_search_registry_admin.py src/tests/unit/test_search_api.py src/tests/unit/test_config_wizard.py src/tests/unit/test_core_errors.py src/tests/unit/test_app_error_handler.py -q --asyncio-mode=auto -p no:cacheprovider` — 295 passed before the slice, 311 after the first implementation, 317 after the review round (twenty-two more than before the slice: A1 ×4, A2 ×4, W1 ×5, W2 ×2, W3, W4 ×5, W5). Frontend (in `frontend/`): `pixi run test -- Toast` — 6 passed before the slice, 7 after it. Static: backend `pixi run lint && pixi run typecheck`; frontend `pixi run lint`.

The six consumer paths of the task-book template (`reply`, `stream_reply`, the tool loop, the compliance retry, `swipe`, `duty`) are not touched: no file under `packages/harness/chat/` changes in this slice.

### §3.2 Cases

**`test_models_api.py`**

| Case | Arrangement | Expected |
|---|---|---|
| A1 (new) `test_a_rejected_base_url_is_not_echoed_in_the_400_body` (parametrized: `create-ftp-with-credentials`, `create-no-scheme`, `update-ftp-with-credentials`, `update-no-scheme`) | POST `/api/v1/models/entries` with `base_url` `ftp://alice:s3cret@example.com/v1`, then `example.com/v1`; PUT the same two on an existing entry | 400; `data.errors` equals `[{"loc": ["body", "base_url"], "msg": "Value error, base_url 必须为 http(s) URL", "type": "value_error"}]` as a whole; the submitted URL is nowhere in the response text |

**`test_search_api.py`**

| Case | Arrangement | Expected |
|---|---|---|
| A2 (new) `test_a_rejected_provider_field_is_not_echoed_in_the_400_body` (parametrized: `create-base-url`, `update-base-url`, `create-kind`, `update-kind`; a module-level case — it was first written inside `TestCreateProvider` and moved to module scope because two of its instances exercise PUT) | POST `/api/v1/search/providers` with `base_url` `ftp://bob:hunter2@example.com/v1` or `kind` `ALICE-S3CRET`; PUT the same two on the seeded provider | 400; `data.errors` equals the one-item list as a whole — `loc` `["body", "base_url"]` or `["body", "kind"]`, `msg` 「Value error, base_url 必须为 http(s) URL」 or 「Value error, 未知搜索 provider kind（合法值: ['bocha', 'zhipu']）」, `type` `value_error`; the submitted value is nowhere in the response text |
| existing `test_create_unknown_kind_rejected`, `test_create_invalid_base_url_rejected` (`:191-205`) | — | assertions unchanged (400); their docstrings said 422 where the cases assert 400 — corrected to 400 |
| existing `test_create_unknown_field_rejected` (`:206`), `test_update_name_field_rejected` (`:263`) | — | assertions unchanged (400); their docstrings said 422 where the cases assert 400 — corrected to 400 in the review round |

**`Toast.test.tsx`**

| Case | Arrangement | Expected |
|---|---|---|
| F1 (new) 「长消息：提示条宽度有上下限、消息可换行」 | a third probe button fires one error toast with a 400-character unbroken URL | the stack's class (the parent of the `status` row) contains `max-w-[min(28rem,calc(100%-2rem))]` and `min-w-[min(300px,calc(100%-2rem))]`; the message element's class contains `min-w-0` and `wrap-break-word` |

**`test_config_wizard.py`**

| Case | Arrangement | Expected |
|---|---|---|
| W1 (new) `test_judge_back_fill_refuses_a_gap_entry_no_fill_can_satisfy` (parametrized: `context-one-with-a-generating-role`, `input-over-context`, `fallback-level-context-one`, `embed-only-bound-with-context-one`, `default-max-tokens-over-context`) | the five shapes of the §0.2 table; every entry is named `probe` | `ok=False`; the gap is collected with the stated missing keys; the message names the entry and names the field of the sum rule (`"max_context_length"` — the refusal of candidate 0 names no such field; this assertion was added in the review round) |
| W2 (new) `test_judge_back_fill_still_asks_when_a_fill_fits` (parametrized: `embed-only-context-one`, `default-max-tokens-respected`) | the two positive controls | `ok=True`; the gap is collected with the stated missing keys |
| W3 (new) `test_run_wizard_writes_nothing_when_no_fill_can_satisfy_a_gap_entry` | a preserved `config.yaml` with the first shape of W1; a real run | `SystemExit(1)`; the three files untouched; the probe never called |
| W4 (new, review round) `test_judge_back_fill_asks_when_the_numbers_only_fit_above_the_placeholder` (parametrized: `input-at-the-placeholder`, `quoted-input-at-the-placeholder`, `default-max-tokens-at-the-placeholder`, `input-over-the-placeholder-embed-only`, `output-at-the-placeholder`) | a present input, output or default `max_tokens` at or above `2**31` with the context missing (in the last instance the context and the input); in the second instance the number is quoted in the YAML | `ok=True`; the gap is collected with the stated missing keys |
| W5 (new, review round) `test_judge_back_fill_reads_a_default_params_model_instance` | the public `judge_back_fill` on data whose entry carries `ChatRequestParams(max_tokens=500)` as its `default_params`, the three limits missing | `ok=True`; the three limits are the missing keys |

**Existing assertions that change.** None. Every case of the six backend files and of the Toast suite that predates the slice passes as it is; an implementer who finds one that does not stops and reports it. Two assertions were added in the review round — one to W1, one to F1 — both to cases of this slice.

### §3.3 Mutation matrix (written before the implementation; rows 12–15 and the wording of rows 5, 11 and 13 corrected in the review round)

The six files of the backend command are 317 tests after the review round (295 before the slice); the Toast suite is 7 (6 before).

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | the model entry DTOs' URL message carries no value | `{value!r}` back in `registry_admin_dtos.py` | A1 ×4 |
| 2 | the search provider DTOs' URL message carries no value | `{value!r}` back in `search_registry.py` | A2 `create-base-url`, `update-base-url` |
| 3 | the create `kind` message carries no value | `{value!r}` back in the create validator | A2 `create-kind` |
| 4 | the update `kind` message carries no value | `{value!r}` back in the update validator | A2 `update-kind` |
| 5 | the toast's stack has a maximum width | the `max-w-…` class removed from the stack | F1 |
| 6 | the message can shrink | `min-w-0` removed from the span | F1 |
| 7 | the message can break a token | `wrap-break-word` removed from the span | F1 |
| 8 | every gap entry is judged with its fill | the search limited again to entries whose output is present | W1 ×5, W3 |
| 9 | output 0 is tried first | the candidate 0 dropped | W2 `embed-only-context-one` |
| 10 | the default `max_tokens` is a candidate | the second candidate made a plain 1 | W2 `default-max-tokens-respected` |
| 11 | a missing context never fails the sum rule | nothing written for a missing context | the existing `test_judge_back_fill_still_asks_about_present_limits_a_fill_can_satisfy` — its `output-present-context-and-input-missing` and `alias-under-models-and-fallback` instances |
| 12 | the toast's stack has a minimum width | the `min-w-…` class removed from the stack | F1 |
| 13 | the reason reported is the last candidate's | the first refusal kept and returned while every candidate is still tried | W1 ×5 |
| 14 | the context fill follows the numbers | the fill back to the constant | W4 ×5 |
| 15 | `default_params` is read in both of its forms | the read limited again to a mapping | W5 |

### §3.4 Observed (main agent; the sandbox executors)

The backend executor exports the committed tree, applies one mutation at a time and compares the failed set with 「must fail ∪ explained」; the frontend executor does the same on the six files under `src/components/ui`. The real tree was untouched in every row.

**First pass, on `b054784`.** Baseline: 311 passed (backend) and 30 passed (frontend). Rows 1–10 went red exactly as first planned (4, 2, 1, 1, 1, 1, 1, 6, 1, 1). Row 11 went red 42 times: the three instances of `test_judge_back_fill_still_asks_about_present_limits_a_fill_can_satisfy` (`zero-output-embed-only-unbound`, `output-present-context-and-input-missing`, `alias-under-models-and-fallback`) and W2 `default-max-tokens-respected`, and 38 existing cases that nobody had declared — the plan had named two of the three instances. The matrix found no weak case. It did not find what the first review found (§7): no planned row touched a number at or above the placeholder, a scrollbar, or a viewport narrower than 332 px. (The executor logs of this pass were overwritten by the second pass; the reviewer of the first round read them from disk before that, and the numbers here are the main agent's observations of that run.)

**Row 11's 38 connected cases** — each has a gap entry without a context length; under the mutation the fill copy goes without one too, the loader refuses it, and the run stops before the first question:
`test_an_alias_across_models_and_a_fallback_level_is_asked_once`, `test_back_fill_aborts_when_an_injected_answer_is_absent`, `test_back_fill_accepts_a_whitespace_only_answer_as_enter`, `test_back_fill_asks_again_when_the_prefill_breaks_the_sum`, `test_back_fill_asks_plainly_when_the_endpoint_does_not_report`, `test_back_fill_cleans_its_temp_file_when_the_final_replace_fails`, `test_back_fill_dry_run_reports_and_writes_nothing`, `test_back_fill_fills_a_fallback_level_gap_entry`, `test_back_fill_fills_a_gap_entry_named_by_a_padded_binding`, `test_back_fill_is_not_stopped_by_a_raising_probe`, `test_back_fill_judges_duplicate_names_like_the_loader`, `test_back_fill_judges_the_rest_without_the_gap_entries`, `test_back_fill_keeps_a_typed_value_over_the_prefill`, `test_back_fill_keeps_an_older_backup_when_the_temp_write_fails`, `test_back_fill_leaves_no_temporary_file`, `test_back_fill_makes_no_query_in_a_dry_run_or_in_the_non_interactive_mode[dry-run]`, `test_back_fill_non_interactive_with_gaps_fails_loud`, `test_back_fill_offers_the_reported_context_length_and_enter_accepts_it`, `test_back_fill_prints_one_probe_line_per_gap_entry_without_the_key`, `test_back_fill_probes_once_per_gap_entry_before_the_first_prompt`, `test_back_fill_probes_the_endpoint_the_runtime_uses`, `test_back_fill_reasks_a_non_integer_then_aborts`, `test_back_fill_reasks_an_empty_answer_when_nothing_is_reported`, `test_back_fill_reasks_an_inconsistent_entry_then_aborts`, `test_back_fill_reasks_only_the_bad_key`, `test_back_fill_reports_a_write_failure_and_leaves_no_temp_file`, `test_back_fill_resolves_the_probe_key_like_the_runtime[declared-variable-unset]`, `test_back_fill_resolves_the_probe_key_like_the_runtime[keyless]`, `test_back_fill_still_reasks_a_fixable_inconsistent_entry`, `test_back_fill_treats_a_probe_result_of_another_length_as_not_reported`, `test_back_fill_writes_the_limits_and_keeps_a_backup`, `test_judge_back_fill_accepts_a_file_that_may_be_asked_about`, `test_judge_back_fill_refuses_a_zero_output_gap_entry_bound_to_a_generating_role`, `test_run_wizard_back_fills_the_preserved_config`, `test_run_wizard_dry_run_lists_gaps_and_writes_nothing`, `test_run_wizard_exits_when_the_back_fill_fails`, `test_run_wizard_passes_its_probe_to_the_back_fill`, `test_the_gap_pairs_are_collected_once_per_entry_object`.

**Why the 38 are known to fail for that reason.** The executor's log shows the refusal only where a case prints or introspects the report. So the row's mutation was applied once more in the sandbox and the wizard file was run with a plugin that records every refusal `_fill_refusal` returns, per case; the sandbox was restored afterwards and checked byte-identical to the committed file. Of the 42 failures, 41 recorded 「… max_context_length: Input should be a valid integer」; `test_back_fill_fills_a_fallback_level_gap_entry` recorded 「multimodal_fallback: local.max_context_length: Field required」 — the same missing context on a fallback-level entry.

**After the review round, on `a0cd232`.** Baseline: 317 passed (backend) and 30 passed (frontend).

| Row | Red | Planned cases | Connected cases that went red with them |
|---|---|---|---|
| 1 | 4 | A1 ×4 (`create-ftp-with-credentials`, `create-no-scheme`, `update-ftp-with-credentials`, `update-no-scheme`) | — |
| 2 | 2 | A2 `create-base-url`, `update-base-url` | — |
| 3 | 1 | A2 `create-kind` | — |
| 4 | 1 | A2 `update-kind` | — |
| 5 | 1 | F1 — the stack's class no longer contains `max-w-[min(28rem,calc(100%-2rem))]` | — |
| 6 | 1 | F1 — the message's class no longer contains `min-w-0` | — |
| 7 | 1 | F1 — the message's class no longer contains `wrap-break-word` | — |
| 8 | 6 | W1 ×5, W3 | — |
| 9 | 1 | W2 `embed-only-context-one` | — |
| 10 | 4 | W2 `default-max-tokens-respected`, W1 `default-max-tokens-over-context`, W4 `default-max-tokens-at-the-placeholder`, W5 | — |
| 11 | 48 | the three instances of `test_judge_back_fill_still_asks_about_present_limits_a_fill_can_satisfy`, W2 `default-max-tokens-respected`, W4 ×5, W5 | the 38 existing cases |
| 12 | 1 | F1 — the stack's class no longer contains `min-w-[min(300px,calc(100%-2rem))]` | — |
| 13 | 5 | W1 ×5 | — |
| 14 | 5 | W4 ×5 | — |
| 15 | 1 | W5 | — |

The plan named one case for row 10; the observation shows four — every case whose output floor comes from the default `max_tokens` (once the candidate is a plain 1, W1's instance is refused by the `max_tokens` rule, so its message no longer names the field of the sum rule). The plan named two instances for row 11; the observation shows ten planned cases — every case of this slice whose gap entry has a missing context — and the 38.

**Row 13's mutation.** The first form written for it returned after the first candidate; that changes the search itself and turned 41 cases red — W1's five, the instances of W2, W4 and W5 that need the second candidate, and the existing cases that need it as well (that run's log was overwritten by the corrected one, so the split of the 41 is not on record). The form that was kept still tries every candidate and only returns the first refusal; under it exactly W1's five instances went red.

**What the matrix found.** No weak case in either pass: every planned case went red under its own row. What the passes showed is where the plan was narrower than the mechanisms — the 38 of row 11 in the first pass, rows 10 and 11 again in the second.

**Gates on `a0cd232`.** The backend's six files: 317 passed (295 before the slice, 311 on `b054784`). `coverage-gates` — 4326 passed in the full suite with coverage (4304 before the slice, 4320 on `b054784`), all 24 module groups ≥ 80 %. `lint` and `typecheck` clean; comment gates 0 violations; `red-probe-gate` passes; the document gates pass; prose pins 71; the assertion freeze 11781 / 881 (11758 / 880 before the slice, 11776 / 881 on `b054784`); root `gates` exit 0. Frontend: the Toast suite 7 passed (6 before the slice); the whole suite 737 passed (736 before the slice) with every file ≥ 80 %; lint clean.

**By hand** (every run in a fresh browser profile — one run after the change reproduced the old numbers, because the page came from the profile's cache).
- T55, through the real exception handlers (the probe of §0.2, run on `b054784` and on `a0cd232`): the four bodies carry 「Value error, base_url 必须为 http(s) URL」 and 「Value error, 未知搜索 provider kind（合法值: ['bocha', 'zhipu']）」; neither the credentials nor the submitted URL is anywhere in a body. The handler logs the same list, so its warning line carries them no more either.
- T56, the real `ToastProvider` in the headless Chrome on the harness of §0.2 — before the slice → the first implementation (`b054784`) → the review round (`a0cd232`). The six cases measured at every stage:

| Message | Viewport | Row width | Row left edge | Span client / scroll width | Span height |
|---|---|---|---|---|---|
| 3 characters | 1280 | 300 → 300 → 300 | 964 → 964 → 964 | 214 / 214 throughout | 20 → 20 → 20 |
| 439 characters, an unbroken URL | 1280 | 3331 → 448 → 448 | −2067 → 816 → 816 | 3245 / 3245 → 362 / 362 → 362 / 362 | 60 → 220 → 220 |
| 373 characters, Chinese prose | 1280 | 1264 → 448 → 448 | 0 → 816 → 816 | 1178 / 1178 → 362 / 362 → 362 / 362 | 100 → 300 → 300 |
| 3 characters | 360 | 300 → 300 → 300 | 44 → 44 → 44 | 214 / 214 throughout | 20 → 20 → 20 |
| 439 characters, an unbroken URL | 360 | 3331 → 328 → 328 | −2987 → 16 → 16 | 3245 / 3245 → 242 / 242 → 242 / 242 | 60 → 320 → 320 |
| 373 characters, Chinese prose | 360 | 344 → 328 → 328 | 0 → 16 → 16 | 258 / 258 → 242 / 242 → 242 / 242 | 420 → 440 → 440 |

  The seven cases the first review added — the first implementation → the review round (the first implementation's numbers were measured by the main agent on its page before the correction, the row widths and left edges twice, with the same result):

| Message | Viewport | Vertical scrollbar | Row width | Row left edge | Span client / scroll width |
|---|---|---|---|---|---|
| 439 characters, an unbroken URL | 320 | no | 300 → 288 | 4 → 16 | 214 / 214 → 202 / 202 |
| 3 characters | 320 | no | 300 → 288 | 4 → 16 | 214 / 214 → 202 / 202 |
| 439 characters, an unbroken URL | 300 | no | 300 → 268 | −16 → 16 | 214 / 214 → 182 / 182 |
| 439 characters, an unbroken URL | 1280 | 15 px | 448 → 448 | 801 → 801 | 362 / 362 → 362 / 362 |
| 439 characters, an unbroken URL | 460 | 15 px | 428 → 413 | 1 → 16 | 342 / 342 → 327 / 327 |
| 439 characters, an unbroken URL | 360 | 15 px | 328 → 313 | 1 → 16 | 242 / 242 → 227 / 227 |
| 373 characters, Chinese prose | 360 | 15 px | 328 → 313 | 1 → 16 | 242 / 242 → 227 / 227 |

  On `a0cd232`, in all thirteen cases, the row's right edge is the viewport's client width minus 16 px and its left edge is never left of 16 px — exactly 16 px in the eight cases where the viewport bound decides the width, further right in the five where the 300 px floor or the 28 rem ceiling decides it (964, 816, 816, 44 and 801 px); the message's scroll width equals its client width; the icon stays at 20 px and the close button at 16 px. Two stacked rows — the URL and the prose message — share one width: 448 px at 1280 (left edge 816 px) and 328 px at 360 (left edge 16 px).
- T57, the seven shapes of §0.2 through `judge_back_fill_text` on `a0cd232`: the four shapes with no fill are `ok=False`, each naming the sum rule; the two with a fill are `ok=True` with the stated missing keys; a present output of 0 on a generating entry is refused as before. The reviewer's probe on the same tree: 490 shapes, no mismatch (81 on `d458959`).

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
| By hand | the real `ToastProvider` in a headless Chrome, on the harness of §0.2: the short message, the URL and the prose message at 1280 and 360; the URL and the short message at 320; the URL at 300; and, on a page with a vertical scrollbar, the URL at 1280, 460 and 360 and the prose message at 360 | in every case no row wider than 448 px or than the viewport minus two rem; the row's left edge never left of 16 px and its right edge at the viewport's client width minus 16 px; the span's scroll width equals its client width |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice review-residuals` | 8/8 PASS on the final tree |

## §5 Risks, recorded observations and mitigations

1. **A message that no longer shows the value.** An operator who typed a wrong scheme sees the rule, not their URL; the field still holds what they typed.
2. **A valid URL with credentials is stored and echoed as it is.** `https://user:password@host` passes the validator, is written to `config.yaml` and comes back as it is in the create response and in the masked list (measured — §0.2). Whether the registry should refuse userinfo in a URL is the owner's decision — put before them in the pull request; not changed here.
3. **The toast's width has a floor and a ceiling that follow the viewport.** A long message wraps into several lines instead of one wide one; below a 332 px viewport the row is narrower than 300 px (268 px at 300), and on a page with a vertical scrollbar it is narrower by the scrollbar's width (313 px instead of 328 at 360).
4. **The verdict refuses earlier.** An entry whose present numbers leave no room for any answer is refused before the first question instead of after the questions; the reason names the sum rule. The five shapes are measured (§0.2).
5. **The fill search is per entry.** Two gap entries that each fit alone and only conflict together are still judged together by the final whole-section check, after the questions — as before.
6. **The reason of a refusal is the last candidate's.** For an entry refused by both candidates the message shows the sum rule, not the rule that refused output 0. It does not say what ruled output 0 out: for an embed-only entry bound to a generating role the operator is not told about the binding, for an entry with a default `max_tokens` above the context not about the default, and for a fallback level not that a fallback level has to generate. For the other two shapes — context 1 on a generating entry, input over the context — the sum rule alone shows what does not fit. A summary of every candidate's refusal was not added — it would lengthen the message for three shapes.
7. **A quoted number in `default_params.max_tokens`.** The candidate is read through `ChatRequestParams`, so `max_tokens: "500"` gives the candidate 500, as the registry reads it.
8. **Large numbers.** The registry puts no upper bound on the three limits. The fill for a missing context is the larger of the placeholder (`2**31`) and the filled input + output, coerced the way the entry model coerces them; below the placeholder nothing changed, and an entry whose numbers only fit above it is asked (W4).
9. **`default_params` given as a model instance.** Only a Python caller of the public `judge_back_fill` can hand one in; the candidate is read from it as from a mapping (W5).
10. **`shrink-0` was not added to the icon and the close button.** They keep their width down to a 300 px viewport because the span may shrink to zero. Measured below that (a fresh browser profile, on `a0cd232`): at a 128 px row (a 160 px viewport) the span is 42 px wide; at an 86 px row (118 px) it is 0; below that the icon gives way — 18 px at a row of 84, 2 px at 68, 0 px at 48 (an 80 px viewport) — while the close button keeps its 16 px throughout. Nothing was changed for viewports under 160 px.
11. **`str(exc)` in a `reason`.** Twenty-two sites put an exception's text into a `reason` (§0.2, the second table): at seven it is a pydantic `ValidationError`, whose text carries a truncated repr of the validated input. They are listed, not changed; only the registry site was measured.

## §6 Discipline (verbatim constraints for implementers)

- **Whitelist.** T55: `backend/src/packages/harness/config/registry_admin_dtos.py`, `config/search_registry.py`, `backend/src/tests/unit/test_models_api.py`, `test_search_api.py`. T56: `frontend/src/components/ui/Toast.tsx`, `Toast.test.tsx`. T57: `backend/src/packages/harness/config/wizard_limits.py`, `backend/src/tests/unit/test_config_wizard.py`, `docs/backend/config.md` (the back-fill section only).
- Every existing assertion stays. No `noqa`, `type: ignore`, `eslint-disable`, skip, xfail, sleep, real network, new dependency, no change to an implementation to make a test pass.
- Every backend test `async def … -> None` with a Chinese docstring; Chinese Google-style docstrings on every function; Model Classes in unit files. On the frontend, Chinese comments, the lint baseline of `frontend/README.md` (no `any`, no `@ts-ignore`).
- Assert machine values: whole-item equality for an `errors` list, absence of the submitted value in the response text, class strings. Never a sentence of an implementation message as a fragment test.
- No defensive branch, helper or abstraction beyond what §1 names. Comments state why, never the slice or the review.
- Report every place where this book and the code disagree.

## §7 Review record

**Implementation — three implementers in parallel (`ba04e41`, `bd45d7e`, `b054784`).** Each delivery was read against the book diff by diff and every gate was re-run by the main agent. The T57 report was retrieved; the T55 and T56 reports could not be — the background channel and the session reader both returned an error — so for those two the evidence is the diff and the gates, not a report. T57's report named three judgment calls, all accepted: the rule list that §1.4 first attributed to `_judge_back_fill` lives in `judge_back_fill`'s docstring (§1.4 is corrected); the fallback-level entry of W1 is named `probe`; the 中止语义 list of the back-fill section gained the new refusal class (§1.4).

**Review round 1 — FAIL (tree `d458959`; P2 ×5, P3 ×5).** The report is kept verbatim in `.omo/handoff/t55/oracle-round-1.md`, its probes next to it. The main agent reproduced every finding before acting on it.

1. **P2 — false refusals for large numbers.** The registry puts no upper bound on the limits; a missing context was always filled with `2**31`, so an entry whose input, output or default `max_tokens` is at or above it was refused although a context above the sum passes. The reviewer's probe: 81 false refusals in 490 shapes. *Fixed* (`a90863a`): the fill is the larger of the placeholder and the filled input + output; W4 ×5; matrix row 14; the same probe on `a0cd232` finds no mismatch.
2. **P2 — statements that were not true.** `_pre_check_unfixable_reason`'s docstring still stated the old rule, and four places said that the earlier candidates fail on the zero-output rules and the last one on the numbers — untrue for an unbound embed-only entry whose input is over its context (candidate 0 fails on the sum rule), and impossible for the `max_tokens` rule when the output is missing. *Fixed* (`a90863a`): the docstrings, the two comments and the paragraph of `config.md` say what the code does (§1.3, §1.4).
3. **P2 — the toast's width contract did not hold under a scrollbar or below a 332 px viewport** (a 1 px left inset with a 15 px scrollbar at 360 and 460 px; 16 px of the row off the screen at 300 px). *Fixed* (`cb24dd5`): the limits moved from the row to the stack and are percentages of the layout viewport (§1.2); F1 asserts the stack's two classes; rows 5 and 12. The reviewer's own suggestion — a full-width strip with `left-4`, `items-end` and a `pointer-events` switch — was not taken: stacked rows would no longer share one width without a second box (§1.2).
4. **P2 — the sweep table was not complete.** It omitted `voiceprint_service.py:462` (a content type in a refusal message), mislabelled `app/api/personas.py:181`, omitted its twin `multimodal/sticker_service.py:825`, and said nothing about the sites that put `str(exc)` into a `reason`. *Fixed* in §0.2: a method and a scope, a first table of nine rows, a second table of the twenty-two `reason` sites, and two measurements — a URL with credentials is stored and returned as it is, and on the registry site the `reason` cannot show it.
5. **P2 — four untrue statements in this book:** the twelve-shape arithmetic (five refused, five asked, two refused — not four and seven), 「the four shapes」 where the table has five, the `package.json` lines (`:48` is tailwindcss and `:50` is vite), and a PUT called a post beside a status-only assertion called more. *Corrected* in place.
6. **P3 — W1 did not prove which candidate's reason is reported.** *Fixed* (`a90863a`): W1 asserts the field of the sum rule; row 13.
7. **P3 — the reason does not say what ruled output 0 out** for a bound embed-only entry or for an entry with a default above the context. *Not changed*; recorded as §5 #6.
8. **P3 — `default_params` given as a `ChatRequestParams` instance was not read** (a Python caller of the public `judge_back_fill`). *Fixed* (`a90863a`): read whenever it is not `None`; W5; row 15.
9. **P3 — no `shrink-0` on the icon and the close button.** *Not taken*, with the numbers (§5 #10).
10. **P3 — two sibling docstrings in `test_search_api.py` said 422, and A2 sat in the create class** although two of its instances exercise PUT. *Fixed* (`a0cd232`).

**The corrections (`cb24dd5`, `a90863a`, `a0cd232`).** T56 and the tidy of `test_search_api.py` were done by the main agent; T57 by one implementer (deep-low) from a brief that named the four defects, the tests and the sentences to rewrite. Its report named two places where the brief's conditional instruction did not apply (the loop comment and `back_fill_model_limits`'s docstring carry no stale claim) and one it changed beyond the brief's list (`_filled_copy`'s own docstring, which would otherwise have stayed untrue). Every gate was re-run by the main agent; the matrix and the by-hand runs were repeated (§3.4).

**The main agent's own errors, all caught in this round.** The first design of T56 put the limits on the row with `100vw` and was measured at two viewports without a scrollbar. The instruction to the first T57 implementer not to touch `_pre_check_unfixable_reason` left that function's docstring on the old rule. The first mutation written for matrix row 13 changed the search instead of the reported reason. One measurement run reused a browser profile and showed the cached page. The sweep table was compiled from a delegate's listing without a second pass of the main agent's own. The first record in this book carried four untrue statements.

**Review round 2 — FAIL (tree `7584b36`; P2 ×4, P3 ×3, every one of them in this book).** The reviewer confirmed eight of the first round's ten findings fixed at the root and two fixed as a patch — the sweep record and the four untrue sentences, each patch leaving a residual defect that this round raised — and wrote 「zero P1 / P2 defects」 for all production code, unit tests, living docs and baselines. The report is kept verbatim in `.omo/handoff/t55/oracle-round-2.md`; each finding was reproduced by the main agent before the book was corrected.

1. **P2 — 「the row's left edge is 16 px in all thirteen cases」** (§3.4, §4) — untrue for five of the thirteen and for the stacked rows at 1280. *Corrected:* the right edge is always the client width minus 16 px, the left edge never left of 16 px — exactly 16 px in the eight cases where the viewport bound decides the width.
2. **P2 — the record of the `reason` sites.** 「Twenty-two places that put pydantic's text」 — at seven the exception is pydantic's, at four a JSON decode error, at three a `ValueError`, at eight whatever a catch-all or a wrapper caught; and three sites classed as API requests are not (`multimodal/look_at.py:276` a tool argument, `voice/tts_stream_client.py:301` the realtime session, `memory/models.py:230` a stored row being read). *Corrected* in the Summary, §1.1, §5 #11 and the second table, which is now arranged by exception.
3. **P2 — the parenthetical on the seven-shape list** said the twelve-row table adds one refused and two asked shapes; it does not add up. *Replaced* by a sentence without arithmetic.
4. **P2 — the first sweep table** claimed the scope of API requests but held three sites reached only from LLM tools (`search/search_service.py:174`, `persona/core_memory.py:353`, `:391`), omitted the multi-line `persona/core_memory.py:364` and the enroll caller of the voiceprint message, and spoke of two `kind` fields where there is one. *Corrected:* the method is now an AST sweep (the single-line grep of the first record had missed the multi-line forms), the table is arranged by surface, and each row was rewritten from the code — the third round found three more defects in that sweep record; they are recorded below. One observation came with it: `config/models.py:2399-2400` echoes a header value of `extensions_config.json` when an `{env:}` placeholder is malformed — the configuration-file surface, recorded, not changed.
5. **P3 — a paragraph of §3.4 stood twice.** *Deleted.*
6. **P3 — §5 #10 said the close button would shrink.** Measured again in a fresh profile: the icon gives way below an 86 px row, the button keeps its 16 px. *Corrected* with the numbers.
7. **P3 — four imprecisions:** 「thirteen viewports」 (thirteen cases on five widths, six of them measured before the slice); the `Toast.tsx` line numbers of §1.2 without their tree; the reason given for not taking the reviewer's strip (it is the shared width of stacked rows, not pointer events); and §5 #6, which counted the fallback-level shape among those the sum rule explains. *All corrected.*

**What the second round says about the first record.** It was written from memory of measurements instead of from their logs, and each of its seven defects is a sentence that a lookup would have caught: a number generalized from eight cases to thirteen, a count attributed to the wrong class, a difference that was never added up, a scope wider than the method behind it. The corrections were written from a script's output this time — the AST sweep, the `except` clause of every `reason` site, the callers of every function whose surface was in question, and a fresh measurement of the seven tiny viewports.

**An independent audit before the third round** (read-only, eighteen minutes; its report is in `.omo/handoff/t55/audit-r2.session-log.txt`) checked every sentence of this book against the tree, the named trees, the logs and the two verbatim reports. It found two untrue statements — the LEDGER slice record named as landed under 「Commits as landed」, and 「each finding of the first round fixed at the root」 where the second review marks two of the ten as patches — both corrected above; everything else it found true. It also named what it could not check: numbers whose logs are no longer on disk — the row measured before the slice, the first pass of the matrix — which are stated here as observations, not as logs.

**Review round 3 — FAIL (tree `e7f309b`; P2 ×4, P3 ×1, every one of them in this book).** The report is kept verbatim in `.omo/handoff/t55/oracle-round-3.md`; each finding was reproduced by the main agent before the book was corrected.

1. **P2 — a caller that is not one.** The table named `tools/registry.py:429` as a second caller of the search service; it is the memory-search tool calling `MemorySearchService.search`. The only production caller of `SearchService.search` is `search/tool.py:105`. *Corrected.* It happened because a text search for `.search(` matched another service's method and the line was taken for the answer.
2. **P2 — a message built by a helper and passed under a plain name was missing.** The tag message of `multimodal/sticker_service.py:1091-1094` — raised on the patch route (`:520-524`), returned per item on the upload route (`:854-860`) — was not in the table, because the method looked only at f-strings sitting directly in a `raise` or a `message` keyword. *Corrected:* the method is now four passes (§0.2) — the second sorts every other value by where it comes from, the third follows the helpers, the fourth the message parameters; the site is in the table, and the Summary no longer claims more than the passes do.
3. **P2 — the method paragraph misdescribed the sweep.** 「359 hits」 counted a `raise` with a `message` keyword twice and included `reason` and `detail` keywords and assignments, and 「the two voiceprint files」 stood where three have hits. *Corrected* with the numbers of the four passes.
4. **P2 — a wrong explanation of a right number.** §3.4 put the five cases whose left edge is further right among those 「where the content」 decides the width; two are held by the 300 px floor and three by the 28 rem ceiling. *Corrected.*
5. **P3 — sites that are not echoes of what a caller sent** sat in the first table: two container validators no route can reach (`config/models.py:1831`, `:1955`), identifiers of the server's configuration (`multimodal/sticker_service.py:676`, `search/search_service.py:364`), and a duplicate check on a path no route takes (`config/search_registry.py:579`). *Moved out*, each with its reason. The four passes added what the table had lacked: the tag sites, and the batch-import result that carries a card file's parse error (`persona/service.py:1058`).

**What the third round says about the second record.** The independent audit had checked that every citation of the sweep table pointed at a line that exists; it did not check — and had not been asked to check — whether each line meant what the sentence said. One citation named a line of another service, and the completeness claim rested on a method that could not see what it claimed to cover. The sweep is now generated: the counts of the four passes are the script's output, and the table is written from that output row by row.

**Review round 4 — FAIL (tree `ba79ba8`; P2 ×3, P3 ×2, every one of them in this book).** The reviewer rebuilt the passes with an audit of its own: pass 1 (213 / 45) and pass 2 (815 / 608, every bucket) matched, no qualifying site was missing from the first table, and one row did not belong. What failed is the description of passes 3 and 4 — the bullets said what the main agent meant the scripts to do, not what they did. The report is kept verbatim in `.omo/handoff/t55/oracle-round-4.md`; each finding was reproduced by the main agent before the book was corrected.

1. **P2 — pass 4 was described by what a filter let through.** 「35 functions one of whose parameters is used as a message」 were 35 function names, most of them under `channels/` and `tools/`; 「24 non-constant arguments」 were the ones the script kept. *Corrected:* the pass now lists every non-string-constant argument, and the bullet gives the read scope's 35 by kind and by content.
2. **P2 — pass 3 claimed more than the script did.** It looked for helpers in the same module only, and 「no helper returns another helper's message」 was untrue: `_validate_sample` returns the `ValueError` of `probe_audio`, which carries a WAV header's format number. *Corrected:* the pass resolves helpers across modules and follows the names inside a value; the bullet names the nine helpers that build an interpolated string, and the voiceprint row of the first table carries the format number.
3. **P2 — the Summary's list of commits** named twelve of the fourteen. *Corrected.*
4. **P3 — the `kind` row** stayed in the first table although its own cell says no request can reach it. *Moved* to 「Not in the table」.
5. **P3 — three imprecisions of pass 2** — 「a constant」 where the script skips string constants only, 204 `details` dictionaries among 206, one name bound in two branches. *Corrected.*

**Review round 5 — FAIL (tree `c145438`; P2 ×1, P3 ×1, both in this book).** The reviewer rebuilt passes 3 and 4 with an audit of its own and re-ran the sweep scripts: the nine helpers and the 35 arguments matched the book's, and the scripts' output was byte-identical to the main agent's. It confirmed the five findings of round 4 corrected, found no qualifying site missing from the first table and no row amiss, and verified the 23 citations the last commits had added. The report is kept verbatim in `.omo/handoff/t55/oracle-round-5.md`.

1. **P2 — a record named an archive that had not been written.** §7 said the round-4 report was kept verbatim in `.omo/handoff/t55/oracle-round-4.md`; the probes of that round had been archived, the report not. *Corrected:* the report is on disk.
2. **P3 — one of pass 4's 35 arguments was not in its list of contents.** `llm/client.py:146` forwards a `message` parameter to a parent class and matches only because the pass resolves a call by bare function name. *Corrected.*

**Review round 6 — PASS (tree `1179c57`; one P3, in a local archive).** The reviewer confirmed the two findings of round 5 corrected, read the book end to end — the Summary against the body, every sum (the buckets of pass 2, the kinds of pass 4, the second table's 22 sites, the test delta), the list of 38 names, the cross-references — and sampled the logs of §3.4 and §5 against the figures. Its one P3 is a transcription slip in the local archive of the round-4 report — a dropped 「(Finding 4)」 —, corrected in the archive. The report is kept verbatim in `.omo/handoff/t55/oracle-round-6.md`.

**Passing round.** The sixth, on `1179c57`; the code it covers is at `a0cd232`. After it the tree changes only by this record and — once the pull request is open — by the slice's record in the ledger.
