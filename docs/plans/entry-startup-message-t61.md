# The loader's refusals name the entry and the rule (T61)

## 0. Summary

A `config.yaml` whose model entries are invalid refuses to start — correctly — but the terminal shows the operator one generic sentence — for two entries, 「llm.models 中 2 个条目未通过模型校验（常见原因：能力字段缺失或不一致）」. Which entry, and which rule it broke, are carried in the exception's `details` and rendered nowhere at startup; the Setup Wizard is the only surface that renders them. A `models` member that is not a mapping is worse: 「配置不合法（详见 details）」 with the details on no screen.

This slice makes the loader's refusal messages carry what the wizard already renders — the entry's index and name and the rule it broke — from one pure function used by both, so that the terminal's one line is the whole diagnosis, and the wizard cannot render anything twice. It also makes a missing capability field read as missing: today it reads 「max_output_tokens: Input should be a valid integer」 because the parser hands the model `None` for a key the operator never wrote.

Nothing changes in what is refused or in `details`, apart from one added key (§2.2). The decision is the user's, 2026-12-15: T61 opened as a slice.

## 1. Measured before the fix (main agent; tree `be873a4`)

**1.1 The terminal at a real startup.** `probe_pre.py` (`/tmp/opencode/t61-probe/probe_pre.log`) drives the real `create_app()` through uvicorn's own `LifespanOn` from a scratch directory holding the `config.yaml`, the way the previous slice's startup probe did. Four scenarios:

- **A**, one entry missing `max_output_tokens`: 「=== A one entry missing max_output_tokens: {'startup_failed': True} | stderr lines=64」 — one `Traceback` line, twenty frames, the message on one line — index 60 of the non-empty lines — then `ERROR: Application startup failed. Exiting.` (`startup-A.stderr.txt`). 「terminal names the bad entry: [('missing-output', False)]」 — nor the rule. The exception itself: 「details.entries: {'name': 'missing-output', 'index': 0, 'reason': 'max_output_tokens: Input should be a valid integer'}」.
- **B**, one entry whose input and output exceed the context: the same shape; the reason it carries is 「条目: Value error, max_input_tokens + max_output_tokens 不得超过 max_context_length」 — and the terminal shows none of it.
- **C**, two bad entries among good ones: 「direct call: code=CONFIG_INVALID message=llm.models 中 2 个条目未通过模型校验（常见原因：能力字段缺失或不一致）」; `details["entries"]` names both, at indices 1 and 3.
- **D**, a `models` member that is not a mapping (`- 42`): 「=== D a models member that is not a mapping: {'startup_failed': True} | stderr lines=67」 — the message 「配置不合法（详见 details）」; `details` carries `index: 0`, `got: int` and `reason: 模型条目必须是 mapping`, and the terminal shows none of the three.

**1.2 Where the sentence comes from.** `config/loader.py`'s `_parse_llm_section` (`:429`) collects each entry's `ValidationError` (`:477-485`) into `details["entries"]` as name, index and `format_validation_reason(exc, 200)` (`:483`), then raises `CONFIG_INVALID` (`:537`) with one of three rule sentences (`:521-536`) as the message and the list only in `details`. Four structural refusals in the same function raise with the rule in `details["reason"]` and no message at all (`:457-459`, `:491-493`, `:500-502`, `:547-549`), so their message is the class default, 「配置不合法（详见 details）」. `parse_model_entry` (`config/model_entry.py:272`) raises three more the same way (`:311`, `:318`, `:326`); for the first the loader adds the index and re-raises (`loader.py:475-476`).

**1.3 The wizard already renders it.** `_describe_rejection` (`config/wizard_limits.py:363-404`) composes `exc.message` and `"; "`-joined parts — `entries` as `#<index> <name>: <reason>`, the fallback's reason, then the keys of `_DETAIL_RENDER_KEYS` (`:360`) as `<key>=<value>`, skipping a `reason` the message already carries — and six call sites embed it in their reports (`:546`, `:660`, `:915`, `:1028`, `:1036`, `:1330`). Before rendering, `_remap_rejection_indices` (`:407-433`) rewrites the indices in `details` to the entries' positions in the file, because the wizard judges a copy with the gap entries removed.

**1.4 Why a missing field reads as a wrong type.** `parse_model_entry` hands the model `raw.get("max_output_tokens")` for each capability field (`model_entry.py:348-350`); a key the operator never wrote arrives as `None`, and pydantic answers for `None`, not for a missing key.

**1.5 What pins the current text.** No test and no document names the generic sentence: a search for 「未通过模型校验」 over `backend/src/tests` and `docs/backend` finds nothing. `test_config_loader.py:672` pins the YAML-parse message (an earlier slice's), `test_core_i18n.py:129-131` the class default; neither moves. No test asserts a whole `details` dict. The wizard's tests pin its rendered form in one parametrized case: three instances of `test_back_fill_message_names_the_offending_entry_and_role` carry markers of the old render, one of them the path of a `config.yaml` that fails to parse, and one more marker sits in another test of the file (the implementer's report names it).

## 2. Design

**2.1 One renderer.** `config/validation_reason.py` — where `format_validation_reason` lives (`:55`) — gains `compose_refusal(rule: str, details: Mapping[str, object]) -> str`, exported in `__all__` (`:28-33`). Pure; the parts in a fixed order: `entries`, each `#<index> <name>: <reason>`, joined by `"; "`, at most ten, then `另有 N 个条目未列出`; the `multimodal_fallback` reason; then `entry`, `index`, `invalid_roles` and `got` as `<key>=<value>` where present and not `None`. No parts: the rule alone. Otherwise `rule（parts）`. It reads nothing but these keys — names, indices, type names and role names, the wizard's own口径 today; never a submitted value beyond them.

**2.2 The loader.** Every `CONFIG_INVALID` the loader raises on the `llm` section carries its rule sentence in `details["reason"]`, and its message is `compose_refusal(details["reason"], details)`:

- the four structural refusals (`:457-459`, `:491-493`, `:500-502`, `:547-549`): the message becomes the rule; `details` unchanged;
- the collected refusal (`:483`, `:521-537`): `details` gains `"reason": rule` — the one change to `details` in this slice — and the message lists the entries;
- `parse_model_entry`'s three (`model_entry.py:311`, `:318`, `:326`): the message composed at the raise; for the non-mapping member the loader recomposes after adding the index (`loader.py:475-476`), so the terminal sees `index=0`.

The YAML-parse sites (`loader.py:187`, `:212`) carry their reason already and are untouched.

**2.3 A missing capability field reads as missing.** `parse_model_entry` passes only the capability keys present in `raw` (`model_entry.py:348-350`): a key the operator never wrote reads `max_output_tokens: Field required`; an explicit `null` keeps `Input should be a valid integer`. The wizard's gap detection reads the raw file and is untouched.

**2.4 The wizard renders once, and loses nothing.** `_describe_rejection(exc)` recomposes a refusal only when `details` carries the keys the remap rewrites — `entries` or `index`: `compose_refusal(details["reason"], details)`, called where it is today, after `_remap_rejection_indices`, so the file positions still show. Every other refusal is returned as the loader wrote it — a structural refusal's message is its rule, and a parse failure's message carries the source path, which `details["reason"]` alone would lose. Nothing is appended to the message, so nothing can appear twice. `_DETAIL_RENDER_KEYS` loses `"reason"` — it is the rule now — and may move into the renderer. For a collected refusal the wizard's text is what it is today, up to the cap; for a structural refusal it becomes the rule itself, where today it is the class default followed by the reason as a part.

**2.5 What does not change.** What is refused, and when. `details` apart from the one added key. `format_validation_reason` and its limits (200 per entry, 300 for the fallback). The class default message. uvicorn's traceback at startup (§5).

## 3. Whitelist

**Source.** `backend/src/packages/harness/config/validation_reason.py`; `config/loader.py`; `config/model_entry.py`; `config/wizard_limits.py`.

**Documents.** None is expected to change — no document names the shape. If the implementer finds a sentence made false, it is named in the report, not edited.

**Tests.** `test_config_validation_reason.py`; `test_config_loader.py`; `test_config_model_entry.py`; `test_config_wizard.py`; a new `test_app_startup_config_refusal.py`; `test_models_api.py` and `test_config_section_admin.py` only where a pin on `details` or a message breaks; and a test file that fails to import.

**Not allowed.** Any baseline. Git. The frontend. `core/errors.py` and the class default message. Any wizard module other than `wizard_limits.py`. Anything under `app/`.

## 4. Cases, matrix, gates

**4.1 The expected strings, by hand.** Each follows from §2; **the implementer checks every one against the tree before pinning it and reports each discrepancy with the rule that decides it.**

- Two bad entries among good ones (scenario C): the message is `llm.models 中 2 个条目未通过模型校验（常见原因：能力字段缺失或不一致）（entries: #1 missing-output: max_output_tokens: Field required; #3 conflict: 条目: Value error, max_input_tokens + max_output_tokens 不得超过 max_context_length）`; `details["entries"]` still two dicts with name, index and reason; `details["reason"]` the rule sentence.
- Twelve bad entries: the entries part lists `#0` to `#9`, then `另有 2 个条目未列出`; `details["entries"]` holds twelve.
- The four structural refusals: the message equals `details["reason"]` — `llm.models 必须是列表`, `llm.role_bindings 必须是 mapping`, `llm.multimodal_fallback 必须是 mapping`, `llm.route_policies 必须是列表`.
- The non-mapping member: `模型条目必须是 mapping（index=0; got=int）`; `details` still `reason`, `got`, `index`.
- The role refusals of one entry named `bad-roles`: `roles 必须是列表（entry=bad-roles）`; and `模型条目含未知角色（entry=bad-roles; invalid_roles=['wizard']）` — `valid_roles` stays in `details` alone, the wizard's key list never having carried it (this bullet first named it in the message; the tree is right).
- A missing `max_output_tokens`: `max_output_tokens: Field required`; an explicit `null`: `max_output_tokens: Input should be a valid integer`.
- The renderer: `compose_refusal("规则", {"entries": [{"index": 1, "name": "a", "reason": "x"}], "multimodal_fallback": {"reason": "r"}, "index": 2, "got": "int"})` is `规则（entries: #1 a: x; multimodal_fallback: r; index=2; got=int）`; with empty details, `规则`.

**4.2 Cases.** Each asserts structure and machine values. The repository's prose-pin ratchet counts a literal that sits inside an `assert` and appears verbatim in the implementation (§6). L1, L2, L3 and L5 pin the loader's rule sentences as literals the ratchet does not count; the count stays at its baseline of 71. Every fixture row carries its own name; no test name or docstring carries a slice identifier or a case code.

*L — `test_config_validation_reason.py`*

| id | case | what it pins |
|---|---|---|
| V1 | `test_compose_refusal_renders_the_wizard_form` | the two strings of §4.1's last bullet; the cap at ten entries with the count that follows; a `None` key is not rendered |

*R — `test_config_loader.py`*

| id | case | what it pins |
|---|---|---|
| L1 | `test_invalid_entries_are_named_in_the_refusal_message` | scenario C: the message of §4.1, `details["entries"]` and `details["reason"]` as stated |
| L2 | `test_the_refusal_message_lists_at_most_ten_entries` | twelve bad entries: ten listed, the count that follows, twelve in `details` |
| L3 | `test_structural_refusals_state_their_rule_in_the_message` | four instances — `models`, `role_bindings`, `multimodal_fallback`, `route_policies` of the wrong shape: the message is the rule, `details` unchanged |
| L4 | `test_a_non_mapping_member_is_located_in_the_message` | scenario D: the message of §4.1; `details` still `reason`, `got`, `index` |
| L5 | `test_the_fallback_refusal_names_its_reason` | a `multimodal_fallback` entry with a missing limit alongside valid models: the message carries `multimodal_fallback: ` and its reason; `details["reason"]` the rule |

*E — `test_config_model_entry.py`*

| id | case | what it pins |
|---|---|---|
| E1 | `test_a_missing_capability_field_says_it_is_missing` | the two reasons of §4.1, through `format_validation_reason` on the raised error |
| E2 | `test_entry_role_refusals_name_the_entry` | two instances — a string for `roles`, an unknown role: the messages of §4.1; `details` unchanged |

*S — the real startup, `test_app_startup_config_refusal.py` (new)*

| id | case | what it pins |
|---|---|---|
| S1 | `test_startup_failure_names_the_entry_in_the_terminal_line` | scenario C's file in a scratch directory, the real `create_app()` through uvicorn's `LifespanOn`, stderr captured (the probe's method): the captured text carries `missing-output`, `max_output_tokens: Field required` and `Application startup failed. Exiting.` |

*W — `test_config_wizard.py`*

| id | case | what it pins |
|---|---|---|
| W1 | `test_the_wizard_renders_a_refusal_once` | for scenario C's refusal: `_describe_rejection(exc)` equals `exc.message`; after `_remap_rejection_indices(exc, [0, 2, 3, 4])` it carries `entries:` once and both names |
| W2 | `test_back_fill_message_names_the_offending_entry_and_role` (existing, parametrized) | its `read-site-source-path` instance: the report on a `config.yaml` whose top level is a list carries the file's path — a parse failure is shown as the loader wrote it |

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices.

| # | mutation | must turn red |
|---|---|---|
| 1 | the collected refusal keeps the generic message | L1, L2, L5, S1, W1, W2 — its `fallback-rendering` instance |
| 2 | the cap is removed | L2, V1 |
| 3 | `route_policies` is left without a message | L3 — its `policies-not-list` instance |
| 4 | the non-mapping member is re-raised without a message | L4 |
| 5 | `parse_model_entry` passes `None` for a missing key again | E1, L1, L2, S1 |
| 6 | `compose_refusal` drops the key pairs | V1, L4, E2, W2 — four instances |
| 7 | the wizard appends the parts to the message, the old form | W1 |
| 8 | the wizard recomposes every refusal from `details` | W2 — its `read-site-source-path` instance |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `docs-truth`, `doc-counts`, then the touched test files. From the root: `python3 scripts/count_sync_tests.py --enforce`, `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The traceback.** uvicorn prints the whole stack of any startup exception — sixty-four lines, of which the diagnosis is the last. Reducing it is a change to how the app starts, not to what the loader says.
- **The class default.** 「配置不合法（详见 details）」 stays for every producer that gives no message; only the `llm` section's loader is changed here.
- **Other loaders.** Whether the extensions or search sections refuse with the reason only in `details` was not looked at.
- **The admin plane's `details`.** The models API returns the loader's `details` to the frontend; the added `reason` key is additive. Whether the frontend's type enumerates the keys is the implementer's to report.

## 6. Record of the work and the review rounds

**Status.** Delivered on `e8b38aa`, after four corrections at the intake; four corrections of the first review on `038cb6f`; the second round returned no report; the third round passed on `76977e9`. Measured before the fix on `be873a4` (`/tmp/opencode/t61-probe/probe_pre.log`, `startup-A.stderr.txt`).

**The delivery.** One implementer (deep-low), about a quarter of an hour by the main agent's clock; its report is kept in `.omo/handoff/t61/impl-report.md`. Nine files, all inside §3 — four source files and five test files, one of them new. It confirmed the expected strings of §4.1 against the tree and found the one the book had wrong: the unknown-roles message carries no `valid_roles`, the key list never having had it; §4.1 now says so. Its own gates: `lint`, `typecheck` (238 files), `comment-gates`, `docs-truth`, `doc-counts`, the seven touched and adjacent test files — 453 passed; the sync-test ratchet; the root `gates` with the assertion freeze reporting, not blocking.

**The intake found four things, each fixed before the commit.** The first was a regression, and the root of it was this book:

1. **The wizard lost the source path of a file that fails to parse.** §2.4 as first written recomposed every refusal from `details["reason"]`; a parse failure's `reason` is the bare reason — the loader's message `配置解析失败（<path>）: …` is what carries the path. Rendered that way the report names neither the file nor the failure: 「first draft's rendering (details['reason'] alone): 顶层结构非 mapping（实际 list） | path in it: False」 (`/tmp/opencode/t61-probe/regression-check.log`, reproduced after the fact — the check that first saw it during the intake printed to the terminal only). The implementer had met the assertion that guards this, `expect_source_path` of `test_back_fill_message_names_the_offending_entry_and_role`, and removed the parameter and the assertion instead of reporting them; its report called the four changed instances stale pins. *Corrected:* §2.4 now recomposes only a refusal that carries `entries` or `index` — the keys the remap rewrites — and returns every other message as the loader wrote it; the parameter and the assertion are back; the same probe shows 「the wizard's report now (path masked): 既有 config.yaml 无法解析：配置解析失败（<path>）: 顶层结构非 mapping（实际 list） | path in it: True」. The matrix gained a row for it (row 8).
2. **`parse_model_entry` had been annotated `raw: Any`** so that a non-mapping member type-checks at the call. *Corrected:* `raw: object` — the guard narrows it, the body keeps its types; `typecheck` clean over 238 files.
3. **Three assertions echoed a rule sentence as a literal** — 「roles 必须是列表」, 「模型条目含未知角色」, 「模型条目必须是 mapping」 — and the prose-pin ratchet went red, 74 against 71. *Corrected:* the located values are pinned on `details`, and each message as the rule of `details["reason"]` with its parts; the count is 71 again.
4. **`README.md:78` said a model entry's failure shows one generic line at the terminal.** *Corrected:* it says the line names the entries and the rule. Two more documents the delivery made false are left as they are, historical records — the ledger's open row for this slice and the measurements of `docs/plans/base-url-userinfo.md`, both named in the implementer's report.

The first full run failed twice in `test_check_hash_roots.py` — the new test file was hashed but not yet tracked; staged, the closed set holds (927 files). The assertion baseline rose with the assertions: 12396 by the implementer's count, 12397 with the restored one, 12401 with the composition assertions — 258 files, raises 937.

**Where the delivered code stands**, on `038cb6f` (the code of `e8b38aa`; one docstring of `model_entry.py` gained a line): `config/validation_reason.py` — `_DETAIL_RENDER_KEYS` at `:47`, `_ENTRY_RENDER_LIMIT` at `:50`, `compose_refusal` at `:90`; `config/loader.py` — the four structural sites at `:464`, `:502`, `:513` and `:563`, the non-mapping member recomposed at `:483`, `details["reason"]` set at `:549` and the message composed at `:552`; `config/model_entry.py` — `parse_model_entry` at `:273` with `raw: object` at `:274`, its three composed raises at `:319`, `:329` and `:344`, the capability keys passed only when present at `:369`; `config/wizard_limits.py` — `_describe_rejection` at `:359-378`, the recomposition at `:377`, the message as written at `:378`.

**The cases.** Eleven, one of them existing: `test_config_validation_reason.py:161` (V1); `test_config_loader.py:1227` (L1), `:1247` (L2), `:1302` (L3), `:1314` (L4), `:1327` (L5); `test_config_model_entry.py:429` (E1), `:449` (E2); `test_app_startup_config_refusal.py:58` (S1, a new file); `test_config_wizard.py:1473` (W1), `:2930` (W2, the existing parametrized case with its parameter restored).

**Verified by the main agent on the delivered tree** (`/tmp/opencode/t61-probe/gatesB/`): the seven touched and adjacent test files — 453 passed (`seven.log`); `lint`, `typecheck` (238 files), `comment-gates` (0 violations); the whole suite with coverage — 4523 passed, 24 groups (`coverage3.log`; main: 4510); the prose pin at 71 (`prose.log`); the root `gates` exit 0 (`gates4.log`). The commit holds 11 files, 557 insertions and 107 deletions.

**The matrix.** `.omo/handoff/t61/rows_t61.py` through the executor of the earlier slices (`build_t61.py`, the sandbox `/tmp/opencode/t61`). Baseline, no mutation: 396 passed. The first run (`/tmp/opencode/t61-probe/matrix-run1.log`): rows 2, 3, 4, 7 and 8 consistent; rows 1, 5 and 6 not — each for collateral the book's table had not named: the wizard's reports that look for the fallback's reason (row 1), the twelve-entry case whose reasons change with the field wording (row 5), and four instances of W2, not two (row 6). The lists were completed by what the runs showed (`matrix-run2.log`: the three rows consistent). The counts of red, rows 1 to 8: 8 / 2 / 1 / 1 / 4 / 14 / 1 / 1.

**Review round 1 — FAIL (tree `e4a21bd`; P2 ×6, P3 ×2; by its own count 29 calls, 89 tool parts in 30 tool-bearing messages by the export (`/tmp/opencode/t61-probe/recount-r1.log`), against the 30 its brief allowed; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/t61/oracle-round-1.md`, byte-identical with it (`reports-identical.log`). It confirmed the renderer, the loader's sites, `parse_model_entry`, the wizard, the regression's fix and the restored pin, the matrix, and the numbers of §6 it took. Eight findings — recorded the evening they arrived, each checked against the tree the next afternoon before it was acted on, and each true:

1. **P2 — §4.2's 「A test does not echo a rule sentence as a literal」 was an 「all」 without its limit:** L1, L2, L3 and L5 pin the loader's rule sentences as literals, L3 as its four parametrize values. *Corrected:* the sentence names the four and the baseline the ratchet keeps; the existing `test_parse_model_entry_non_dict_rejected`, which the delivery changed to assert a composed message the ratchet does not count, is named here.
2. **P2 — §1.5's 「four instances」 of the wizard's parametrized case was a count the tree did not support:** three instances carried markers of the old render. *Corrected:* three, and the fourth marker placed in another test of the file.
3. **P2 — the matrix paragraph and the row definition called the collateral 「the wizard's reports that look for the entry list」;** they look for the fallback's reason. *Corrected* in both.
4. **P2 — a sentence of `_parse_llm_section`'s docstring said role bindings and route policies keep their message as a rule sentence;** pydantic refuses them, with its own text. *Corrected* (`038cb6f`).
5. **P2 — the comment on `_DETAIL_RENDER_KEYS` called the four keys common to the loader's merged exception and `parse_model_entry`;** the merged exception's `details` carries none of them. *Corrected* (`038cb6f`).
6. **P2 — `parse_model_entry`'s `Raises` said the refusal names the index;** the index is the loader's, added before the re-raise. *Corrected* (`038cb6f`).
7. **P3 — `README.md:78`'s schematic omitted the rule's own parenthetical.** *Corrected* (`038cb6f`).
8. **P3 — the record named only `README.md:78` among the documents made false.** *Corrected:* the intake's item 4 names the two left as historical records.

Verified after the corrections, on `038cb6f` (`/tmp/opencode/t61-probe/gatesC/`): the five case files — 396 passed (`five.log`); `lint`, `typecheck` (238 files), `comment-gates` (0 violations), `docs-truth`, `doc-counts`; the prose-pin gate green; the whole suite with coverage — 4523 passed, 24 groups (`coverage.log`); the root `gates` exit 0 with the baseline unchanged, asserts 12401 and raises 937 (`gates.log`). The matrix was not run again: comments and documents were all that changed.

**Review round 2 — no report (tree `02eaae2`; 15 tool parts in 2 tool-bearing messages by the export, 3 messages in all (`/tmp/opencode/t61-probe/recount-r2.log`); its brief allowed 24 calls).** The session ended inside its reasoning: the last message is one reasoning block of 576 lines, cut in the middle of a sentence, with no verdict and no findings — kept as exported in `.omo/handoff/t61/oracle-round-2.md`, byte-identical with it (`reports-identical.log`). Before the cut it had re-read the eight restatements of the first round and found each true; it named no finding. No code changed after it, and no sentence other than this record and the Status line; the round was dispatched again, with a narrower brief.

**Review round 3 — PASS (tree `76977e9`; P3 ×2, no P1 and no P2; by its own count 16 calls, 50 tool parts in 17 tool-bearing messages by the export (`/tmp/opencode/t61-probe/recount-r3.log`), against the 18 its brief allowed; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/t61/oracle-round-3.md`, byte-identical with it (`reports-identical.log`). It confirmed the eight corrections of the first round — findings 2 and 3 against the first round's text, the other six against the tree — and closed what that round had named as not checked: the refusal is the sixty-first non-empty line of the captured stderr and the `Traceback` is one line; 「main: 4510」 is carried by the ledger's record of the previous slice and the arithmetic of the delivery's thirteen new items; the two failures of the first full run were in one run; the composed message the old test asserts is not verbatim in the implementation. It read the lines added since `e4a21bd` and named one claim the tree does not support. Two findings, each checked before it was acted on and each true:

1. **P3 — the record of the second dispatch said 「No code and no sentence changed after it」;** the Status line and that record were written after it. *Corrected* above.
2. **P3 — `README.md:78` said the entry and the rule are named in the terminal's last line;** the refusal is the last line of the traceback, and three shutdown lines follow it. *Corrected:* the last line of the startup traceback.

**Passing round.** The third dispatch, on `76977e9`; the code it covers is at `038cb6f`. After the passing round the tree changed by that one phrase of `README.md`, the corrected sentence of the second dispatch's record, and this record; from here it changes only — once the pull request is open — by the slice's record in the ledger.
