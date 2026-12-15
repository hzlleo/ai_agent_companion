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

**1.5 What pins the current text.** No test and no document names the generic sentence: a search for 「未通过模型校验」 over `backend/src/tests` and `docs/backend` finds nothing. `test_config_loader.py:672` pins the YAML-parse message (an earlier slice's), `test_core_i18n.py:129-131` the class default; neither moves. No test asserts a whole `details` dict. The wizard's tests do not pin its rendered form.

## 2. Design

**2.1 One renderer.** `config/validation_reason.py` — where `format_validation_reason` lives (`:55`) — gains `compose_refusal(rule: str, details: Mapping[str, object]) -> str`, exported in `__all__` (`:28-33`). Pure; the parts in a fixed order: `entries`, each `#<index> <name>: <reason>`, joined by `"; "`, at most ten, then `另有 N 个条目未列出`; the `multimodal_fallback` reason; then `entry`, `index`, `invalid_roles` and `got` as `<key>=<value>` where present and not `None`. No parts: the rule alone. Otherwise `rule（parts）`. It reads nothing but these keys — names, indices, type names and role names, the wizard's own口径 today; never a submitted value beyond them.

**2.2 The loader.** Every `CONFIG_INVALID` the loader raises on the `llm` section carries its rule sentence in `details["reason"]`, and its message is `compose_refusal(details["reason"], details)`:

- the four structural refusals (`:457-459`, `:491-493`, `:500-502`, `:547-549`): the message becomes the rule; `details` unchanged;
- the collected refusal (`:483`, `:521-537`): `details` gains `"reason": rule` — the one change to `details` in this slice — and the message lists the entries;
- `parse_model_entry`'s three (`model_entry.py:311`, `:318`, `:326`): the message composed at the raise; for the non-mapping member the loader recomposes after adding the index (`loader.py:475-476`), so the terminal sees `index=0`.

The YAML-parse sites (`loader.py:187`, `:212`) carry their reason already and are untouched.

**2.3 A missing capability field reads as missing.** `parse_model_entry` passes only the capability keys present in `raw` (`model_entry.py:348-350`): a key the operator never wrote reads `max_output_tokens: Field required`; an explicit `null` keeps `Input should be a valid integer`. The wizard's gap detection reads the raw file and is untouched.

**2.4 The wizard renders once.** `_describe_rejection(exc)` becomes `compose_refusal(str(exc.details.get("reason", exc.message)), exc.details)`, called where it is today — after `_remap_rejection_indices`, so the file positions still show. Nothing is appended to the message, so nothing can appear twice. `_DETAIL_RENDER_KEYS` loses `"reason"` — it is the rule now — and may move into the renderer. For a collected refusal the wizard's text is what it is today, up to the cap; for a structural refusal it becomes the rule itself, where today it is the class default followed by the reason as a part.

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
- The role refusals of one entry named `bad-roles`: `roles 必须是列表（entry=bad-roles）`; and `模型条目含未知角色（entry=bad-roles; invalid_roles=['wizard']; valid_roles=['chat', 'dream', 'duty', 'embed', 'look_at']）`.
- A missing `max_output_tokens`: `max_output_tokens: Field required`; an explicit `null`: `max_output_tokens: Input should be a valid integer`.
- The renderer: `compose_refusal("规则", {"entries": [{"index": 1, "name": "a", "reason": "x"}], "multimodal_fallback": {"reason": "r"}, "index": 2, "got": "int"})` is `规则（entries: #1 a: x; multimodal_fallback: r; index=2; got=int）`; with empty details, `规则`.

**4.2 Cases.** Each asserts structure and machine values. Every fixture row carries its own name; no test name or docstring carries a slice identifier or a case code.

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

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices.

| # | mutation | must turn red |
|---|---|---|
| 1 | the collected refusal keeps the generic message | L1, S1, W1 |
| 2 | the cap is removed | L2 |
| 3 | `route_policies` is left without a message | L3 — its instance |
| 4 | the non-mapping member is re-raised without a message | L4 |
| 5 | `parse_model_entry` passes `None` for a missing key again | E1, L1, S1 |
| 6 | `compose_refusal` drops the key pairs | V1, L4, E2 |
| 7 | the wizard appends the parts to the message, the old form | W1 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `docs-truth`, `doc-counts`, then the touched test files. From the root: `python3 scripts/count_sync_tests.py --enforce`, `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The traceback.** uvicorn prints the whole stack of any startup exception — sixty-four lines, of which the diagnosis is the last. Reducing it is a change to how the app starts, not to what the loader says.
- **The class default.** 「配置不合法（详见 details）」 stays for every producer that gives no message; only the `llm` section's loader is changed here.
- **Other loaders.** Whether the extensions or search sections refuse with the reason only in `details` was not looked at.
- **The admin plane's `details`.** The models API returns the loader's `details` to the frontend; the added `reason` key is additive. Whether the frontend's type enumerates the keys is the implementer's to report.

## 6. Record of the work and the review rounds

**Status.** The book is written; nothing is implemented. Measured before the fix on `be873a4` (`/tmp/opencode/t61-probe/probe_pre.log`, `startup-A.stderr.txt`).
