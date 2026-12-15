# The injection blocks' caps move into configuration (the audit's S2)

## 0. Summary

The audit (`docs/plans/hardcoded-limits-audit.md:37`) splits the limit work into seven pieces and says of this one: 「其余都是搬常量、缺省等于现值」. Five character caps bound the blocks the chat composition injects after the persona's own prompt — the directives, the facts, the core memory, the relationship and the skills. Today each is a module constant; the composition never consults anything else. This slice moves the five numbers into one env-backed settings class, `ComposeBlockSettings` (keys `COMPOSE_BLOCK_*`), and threads the effective values through the three places that need them: the composition, the facts read side, and the compose floor that decides whether a model entry may serve chat.

Nothing changes at the defaults. The five numbers stay 2000 / 1500 / 2400 / 1200 / 2000, the floor stays 9702, every rendered block is byte for byte what it is today. What changes is that an operator can raise or lower a cap, and that the floor — the guard that refuses an entry too small for the composition — follows the cap instead of a constant frozen at 9100.

Not in this slice (§5): the count caps beside these five, the default 2400 itself (the audit's 「只够 1.2 个满块」), the uncapped inputs, and the thin margin an entry one above the floor lives with.

## 1. Measured before the fix (main agent; tree `83b375e`)

**1.1 The five caps and where each is applied.** Three renderers already take the cap as a keyword with the constant as its default: `render_core_memory_block` (`chat/prompts.py:601`, cap `CORE_MEMORY_COMPOSE_MAX_CHARS` declared at `persona/core_memory_models.py:62`), `render_relationship_block` (`chat/prompts.py:649`, cap at `persona/relationship_models.py:111`), `render_skills_block` (`chat/prompts.py:718`, cap at `persona/skills_models.py:95`). The directives' cap is read inside the function body with no parameter at all: `DIRECTIVES_MAX_CHARS` (`chat/prompts.py:204`) in `render_directives_block` (`chat/prompts.py:541`). The facts' cap is applied at the read side, before the renderer: `FactsService.top_facts_for_compose` (`persona/facts.py:500`) takes `max_chars` with `FACT_COMPOSE_MAX_CHARS` (`persona/facts_models.py:66`) as its default — and its only production caller, `ChatService._current_facts` (`chat/service.py:2342`; the call at `:2360`), passes nothing. The protocol that caller is typed against, `FactsReaderFace.top_facts_for_compose` (`chat/service.py:991`), has no such keyword.

**1.2 What each cap cuts today.** `probe_pre.py` (`probe_pre.log`, run from `backend/` with the backend's python; pure functions, the facts read side over a fake session):

- Directives, thirty of 200 CJK characters: 「[kept] of 30: 9 lines | inner chars 1817 (cap 2000) | rendered 1836」 — the ninth line fills the cap to within 183 characters, the tenth would not fit.
- Core memory, four blocks of the 2000 characters a block can store: 「[sections] 2 of 4 blocks rendered | section lengths [2009, 389]」 — the first block whole, the second cut to 380, the third and fourth dropped. The audit's defect, measured: 「[defect] a full block is ~2009 chars with its header; the cap 2400 holds 1.19 such blocks」.
- Facts, twenty of 200 characters through the read side: 「[kept] of 20: 7 lines | inner chars 1434 (cap 1500)」.
- Relationship, thirty events of 100 characters and one boundary: 「[kept] of 30 events: 12 lines | rendered 1200 (cap 1200)」.
- Skills, two of 3000 characters: 「[sizes] inner 2000 (cap 2000) | header 7 | rendered 2007 | second skill chars kept 0」.

**1.3 The floor, and whether it holds.** `chat_compose_floor()` (`llm/limits.py:227`) is the sum of two constants: `CHAT_INJECTION_BLOCK_TOKENS` (`llm/limits.py:75`, 9100 — the five caps as tokens, one per CJK character) and `CHAT_FIXED_TEMPLATE_TOKENS` (`llm/limits.py:82`, 602). 「[floor] 9702 = 9100 + 602」. It is consulted in three places: the model container's rule for entries that serve chat (`LlmConfig._validate_role_bindings`, `config/models.py:1976`, the judgement at `:2042`), the wizard's placeholder copy for a gap entry (`_filled_copy`, `config/wizard_limits.py:774`), and the intimate channel's entry (`llm/intimate_router.py:73`).

A second probe fills every cap to the brim and composes the whole system prompt (`probe_pre2.py`, `probe_pre2.log`). The five blocks then cost 「9019 (the floor counts 9100)」 tokens — the floor over-counts them by 81 — while the fixed templates cost 646 composed against 602 declared. The two errors offset: 「[all five at the brim] 9665 tokens over 9948 chars」 against the floor of 9702, a margin of 37. **The floor is a true upper bound of the fixed part at the defaults** — but by 37 tokens, and only because two errors cancel. This slice keeps the formula and pins the measurement (§4.2 L3), so that a template growing past the margin is caught by a test rather than by an endpoint.

**1.4 The margin an entry lives with.** The floor bounds the fixed part alone. An entry one above it — `max_input_tokens` 9703, the smallest the rule admits — with every block at the brim: 「[max_input 9703] input budget 9703 | reserve 486 | request cost 9683 | under the budget: True | under budget - reserve: False」. The request fits the entry's input budget but not the 5% reserve the history trimming works inside; with the current turn at its own cap the request is 「11681 against input budget 9703」. The gateway's final check (`llm/gateway.py:748-750`) judges against the context total, not the input budget, so nothing is refused locally; the endpoint decides. That is the rule's definition, not this slice's defect (§5).

**1.5 The settings convention this slice follows.** A domain's env-backed settings are a `BaseSettings` with its own prefix, physically defined in the domain (`InjectionGuardSettings`, `chat/injection_models.py:143`, prefix `INJECTION_`) and constructed where used: `ChatService.__init__` takes `injection_settings: InjectionGuardSettings | None = None` (`chat/service.py:1127`) and falls back to a fresh instance (`:1208`). The llm package has the same shape in `IntimateChannelConfig` (`llm/intimate_models.py`, keys `LLM_INTIMATE_*`). The rule that binds every key is the ledger's sixth hard constraint (`docs/LEDGER.md:42`): every setting must be manageable through `.env.example`, the example config and the Setup Wizard. A new prefix is registered in two tables and pinned in one file: the template generator's section list (`_ENV_SECTIONS`, `scripts/generate_examples_env.py:67`; the INJECTION and COMPLIANCE entries at `:98-99`), the wizard's step list (`_STEP_DEFINITIONS`, `config/wizard_generators.py:54`; the two chat steps at `:87-88`), and the test environment's hard overrides (`backend/src/conftest.py:500` is the compliance one). Two existing tests enforce the tables: every key in `.env.example` must be claimed by a step prefix, and the committed trio must equal what the generator produces.

## 2. Design

**2.1 The five numbers move to `llm/limits.py`.** The constants keep their names and values and lose their old homes: `DIRECTIVES_MAX_CHARS` (2000), `FACT_COMPOSE_MAX_CHARS` (1500), `CORE_MEMORY_COMPOSE_MAX_CHARS` (2400), `RELATIONSHIP_BLOCK_MAX_CHARS` (1200), `SKILL_COMPOSE_MAX_CHARS` (2000), each `Final[int]`, each in `__all__`. The reason is the module's own, stated at `llm/limits.py:73-74`: llm cannot import the chat composition, while chat, persona and config all import llm. No old module re-exports its constant.

**2.2 One settings class beside them.** `ComposeBlockSettings(BaseSettings)` in the same module, prefix `COMPOSE_BLOCK_`, the same `SettingsConfigDict` shape as its siblings. Five fields, each an `int` with `ge=1` and the moved constant as its default:

| field | key | default |
|---|---|---|
| `directives_max_chars` | `COMPOSE_BLOCK_DIRECTIVES_MAX_CHARS` | 2000 |
| `facts_max_chars` | `COMPOSE_BLOCK_FACTS_MAX_CHARS` | 1500 |
| `core_memory_max_chars` | `COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS` | 2400 |
| `relationship_max_chars` | `COMPOSE_BLOCK_RELATIONSHIP_MAX_CHARS` | 1200 |
| `skills_max_chars` | `COMPOSE_BLOCK_SKILLS_MAX_CHARS` | 2000 |

`ge=1` because a cap of zero would blank a block silently — the renderers return an empty string and the composition skips it — and no one asked for that switch. Like the two guard settings, the class is not aggregated into `Settings`: it is constructed where used.

**2.3 Pure functions keep pure defaults; the boundaries pass the settings.** Every function that takes a cap today still defaults to the moved constant — the four renderers, `top_facts_for_compose` — so direct tests see today's numbers without reading the environment. The effective values arrive as arguments:

- `compose_messages` gains `block_settings: ComposeBlockSettings | None = None`; `None` means the built-in defaults and the function stays free of I/O. Given, its four caps go to the four renderers it calls (`chat/service.py:660-672`); `render_directives_block` gains the `max_chars` keyword the other three already have. The facts cap is not used here — the lines arrive already trimmed.
- `compose_for_generation` (`chat/service.py:813`) gains `block_settings: ComposeBlockSettings` as a required keyword, as `injection` is: a production path that forgot it would silently compose with the built-in numbers instead of the configured ones, and the type checker refuses the omission.
- `ChatService.__init__` and `SwipeService.__init__` gain `block_settings: ComposeBlockSettings | None = None`, falling back to a fresh instance, exactly as they do for `injection_settings`. `reply`, `stream_reply` and the swipe service hand theirs to `compose_for_generation`; `_current_facts` passes `max_chars=self._block_settings.facts_max_chars` to the reader. `FactsReaderFace.top_facts_for_compose` gains the required keyword `max_chars: int` — required, so that a reader cannot silently trim with the built-in number — while `FactsService.top_facts_for_compose` keeps its `int` default for direct callers: an implementation with a default is compatible with a protocol that requires the keyword, and the reverse is not true. The six test fakes that stand in for the reader (four files) accept the keyword.
- `chat_compose_floor(block_settings: ComposeBlockSettings | None = None)` and `affords_chat_compose(max_input_tokens, block_settings=None)`: `None` sums the constants (9702, as today); given, the settings' five values. The three production callers pass a fresh `ComposeBlockSettings()` — the container's rule, the wizard's copy (which then gives floor + 1 of the configured floor), and the intimate channel's entry. Each of the three constructs it once and uses it for both the judgement and the number in the message.

**2.4 `CHAT_INJECTION_BLOCK_TOKENS` is removed.** The floor sums the five constants; nothing else reads the 9100.

**2.5 The registration surfaces.** One entry in `_ENV_SECTIONS` after the compliance one, `("COMPOSE_BLOCK — 对话组装注入块字符帽（缺省等于内置值）", [ComposeBlockSettings])`; one step in `_STEP_DEFINITIONS` after the compliance step, `("对话组装注入块帽配置", ["COMPOSE_BLOCK_"])`; five hard overrides in `backend/src/conftest.py` beside `COMPLIANCE_MAX_RETRIES`, equal to the defaults; `backend/.env.example` regenerated with `pixi run gen-examples` from `backend/` and never edited by hand; the generated block of `docs/backend/config.md` rewritten with `python ../scripts/generate_examples_env.py --sync-docs` from `backend/`.

**2.6 Documents.** `docs/backend/chat.md:101` and `:108` (the facts and core-memory caps) name the keys; the key table at `docs/backend/chat.md:433` gains the five rows in the form the compliance key has. `docs/backend/persona.md:504`, `:584` and `:853` name the keys, and `:853` points its constant at the new home. `docs/backend/llm.md` lists the class and the five constants among the module's exports and says the floor follows them. `docs/backend/README.md:19` mentions the section where it lists the guard settings. The mentions of the constants under their old module — sixteen in `chat/prompts.py`, three each in `persona/core_memory_models.py` and `persona/skills_models.py`, three in `persona/facts.py`, two each in `persona/facts_models.py` and `persona/relationship_models.py` — point at the new one, and each old module's `__all__` drops the name; the composition's own docstring (`chat/service.py:571-582`) says the caps come from the settings.

**2.7 What does not change.** The count caps beside the five — `DIRECTIVES_MAX_ENTRIES` (20), `FACT_COMPOSE_MAX_FACTS` (12), `SKILL_COMPOSE_MAX_SKILLS` (2). The storage bound `CORE_MEMORY_CONTENT_MAX_LENGTH` (2000). The templates, byte-locked. `CHAT_FIXED_TEMPLATE_TOKENS` (602), the estimator, the 64-turn window, the 2000-character turn cap, the budget trimming of the previous slice. The rendered blocks at the defaults.

## 3. Whitelist

**Source.** `backend/src/packages/harness/llm/limits.py`; `llm/intimate_router.py`; `chat/prompts.py`; `chat/service.py`; `chat/swipe.py`; `persona/facts.py`; `persona/facts_models.py`; `persona/core_memory_models.py`; `persona/relationship_models.py`; `persona/skills_models.py`; `config/models.py` (the one rule); `config/wizard_limits.py` (`_filled_copy` only); `config/wizard_generators.py` (`_STEP_DEFINITIONS` only); `backend/src/conftest.py` (the five overrides); `scripts/generate_examples_env.py` (one import, one entry).

**Generated, never hand-edited.** `backend/.env.example`; `docs/backend/config.md` (the generated block only); `backend/config.example.yaml` and `backend/extensions_config.example.json` if the generator changes them.

**Documents.** `docs/backend/chat.md`; `docs/backend/persona.md`; `docs/backend/llm.md`; `docs/backend/README.md`.

**Tests.** `test_llm_limits.py`; `test_config_settings.py`; `test_config_model_entry.py`; `test_config_wizard.py`; `test_llm_intimate_channel.py`; `test_chat_service.py`; `test_chat_swipe.py`; `test_chat_directives.py`; `test_chat_relationship.py`; `test_chat_intimate_channel.py` (its reader fake accepts the required keyword); `test_facts_service.py`; `test_chat_facts.py`; `test_chat_stream_gate.py`; and a test file that fails to import because a constant moved.

**Not allowed.** Any baseline (`scripts/.assertion_baseline.json`, `scripts/.todo_baseline.json`) — the main agent refreshes them. Git. The frontend. The templates' text. `core/text_tokens.py`. The gateway, the tool loops, the dream, the duty service. Any wizard module other than the two named.

## 4. Cases, matrix, gates

**4.1 The arithmetic, by hand.** Every number below follows from the renderers' rules as read this session; **the implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it** — three of the previous slice's hand-computed expectations were wrong.

- A core-memory section is its header plus its body; the header is `### `, a four-character label and a newline, nine characters. Two blocks of 2000 against 2400: the first is 2009 whole; the second has `2400 − 2009 − 2 = 389` left, 380 of body. Against 4400 both are whole: `2009 + 2 + 2009 = 4020`.
- A directives line is `- ` and the text: 202 characters for a text of 200, and one more between lines. Against 2000 nine lines fit (`202 + 8 × 203 = 1826`; ten would be 2029); against 1000 four fit (`202 + 3 × 203 = 811`; five would be 1014). A cut appends the note.
- A relationship block opens with 24 characters (`【关系进展】\n当前阶段：亲近（亲密等级 2/3）`), the events header costs 7, and an event line of a 97-character summary costs 100. Against 1200 eleven events fit whole and the twelfth is cut to 68; against 600 five fit and the sixth is cut to 68; a cut ends the block.
- A skills section is eight characters of header plus the body. Against 2000 the first skill keeps 1992 and the second nothing; against 6100 both are whole (`3008 + 2 + 3008 = 6018`).
- A fact line is `【偏好】` and the content: 204 characters for a content of 200, and one more between lines. Against 1500 seven lines fit (`204 + 6 × 205 = 1434`); against 800 three fit (`204 + 2 × 205 = 614`; four would be 819).
- The floor: 9702 at the defaults; with the core-memory cap at 4400, 11702.

**4.2 Cases.** Each asserts structure and machine values; no sentence is pinned. Every fixture row carries its own distinct text, and each case asserts that what is kept is the newest or the first — never only a count.

*L — `test_llm_limits.py`*

| id | case | what it pins |
|---|---|---|
| L1 | `test_compose_block_settings_defaults_env_and_bounds` | `ComposeBlockSettings()` gives the five defaults; with `COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS=4400` in the environment that field is 4400 and the other four unchanged; `0`, `-5` and `abc` on one key are each refused with a validation error naming the field |
| L2 | `test_chat_compose_floor_follows_the_block_settings` | `chat_compose_floor()` and `chat_compose_floor(ComposeBlockSettings())` are 9702; with the core-memory cap at 4400 it is 11702; `affords_chat_compose` is false at a floor and true one above it, for both floors |
| L3 | `test_chat_compose_constants_match_the_chat_composition` | the five constants sum to `chat_compose_floor() − 602` (9100); the four fixed templates still sum to 602; and the brim: the composition of §1.3, rebuilt exactly, costs 646 tokens over 775 characters with no blocks and 9665 over 9948 with all five at the brim — and 9665 is below the floor |
| L4 | `test_the_old_homes_no_longer_export_the_caps` | `chat.prompts` has no `DIRECTIVES_MAX_CHARS`, `persona.core_memory_models` no `CORE_MEMORY_COMPOSE_MAX_CHARS`, `persona.facts_models` no `FACT_COMPOSE_MAX_CHARS`, `persona.relationship_models` no `RELATIONSHIP_BLOCK_MAX_CHARS`, `persona.skills_models` no `SKILL_COMPOSE_MAX_CHARS`; `llm.limits.__all__` carries the five names, `ComposeBlockSettings` and `ContextBudgetModel` |

The brim fixture of L3, exactly: a card named 「大肥鱼」, one user turn 「在吗」, `wrap_current_message=False`, no budget. Directives — nine of `指` + two digits + `令` × 196, then one of `令` × 180, then one of `令` × 200 (the eleventh is what triggers the note). Facts — twelve lines built as the read side builds them, `【偏好】` + `好` + two digits + `的` × 117. Relationship — stage close, level 2, score 42.0, forty events of `变` + two digits + `化` × 96, one boundary of `边` × 80. Core memory — the four keys in their fixed order, each `记` × 2000, each locked. Skills — two named `技能1` and `技能2`, each `能` × 3000.

*S — the settings, the registry and the three callers of the floor*

| id | file | case | what it pins |
|---|---|---|---|
| S1 | `test_config_settings.py` | `test_the_block_keys_are_registered_and_claimed` | `.env.example`, parsed the way the wizard parses it, carries the five keys with 2000 / 1500 / 2400 / 1200 / 2000; `_STEP_DEFINITIONS` has a step whose prefixes are `["COMPOSE_BLOCK_"]` |
| S2 | `test_config_model_entry.py` | `test_the_chat_rule_follows_the_block_settings` | mirrors `test_a_chat_entry_above_the_compose_floor_passes` (`:53`): with the core-memory cap at 4400 in the environment an entry at 9703 is refused and the message carries `11702`, an entry at 11703 passes; without it the entry at 9703 passes |
| S3 | `test_config_wizard.py` | `test_the_placeholder_copy_follows_the_block_settings` | mirrors `test_w1_the_copy_gives_a_chat_serving_gap_entry_the_floor_plus_one` (`:1788`): with the cap at 4400 the copy of a chat-serving gap entry gets 11703, of any other 1 |
| S4 | `test_llm_intimate_channel.py` | `test_the_intimate_entry_follows_the_block_settings` | mirrors `test_intimate_entry_at_the_compose_floor_is_config_invalid` (`:510`): with the cap at 4400 a channel at 9703 is refused with `CONFIG_INVALID` and `11702` in the reason; one at 11703 builds |
| S5 | `test_config_model_entry.py` | `test_a_refused_block_cap_is_refused_where_it_is_read` | with `COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS` at `0`, `-5` and `abc` (three instances) a chat entry's container is refused and the message names `core_memory_max_chars` |

*C — the composition and the two services*

| id | file | case | what it pins |
|---|---|---|---|
| C1 | `test_chat_service.py` | `test_compose_core_memory_block_follows_the_block_settings` | two blocks, `甲` × 2000 and `乙` × 2000: by default the first is whole and the second keeps 380 of its body; with the core-memory cap at 4400 both are whole |
| C2 | `test_chat_service.py` | `test_compose_directives_block_follows_the_block_settings` | twelve distinct directives of 200: by default nine lines and the note; with the cap at 1000 four lines and the note, the fifth directive absent |
| C3 | `test_chat_service.py` | `test_compose_relationship_block_follows_the_block_settings` | forty events of 97 and one boundary: by default the twelfth event is cut to 68 characters and the thirteenth absent; with the cap at 600 the sixth is cut to 68, the seventh and the boundary absent, and the block is 600 long |
| C4 | `test_chat_service.py` | `test_compose_skills_block_follows_the_block_settings` | two skills of 3000, `能` and `量`: by default the first keeps 1992 and the second's name is absent; with the cap at 6100 both are whole |
| C5 | `test_facts_service.py` | `test_top_facts_for_compose_takes_its_cap_from_the_caller` | twenty facts of 200 with descending confidences: the default keeps seven, the first seven by confidence; `max_chars=800` keeps the first three and the fourth's text is absent |
| C6 | `test_chat_service.py` | `test_reply_hands_its_block_settings_to_the_composition` | through `reply` with a core-memory reader wired: a service given settings that raise the cap to 4400, under the default environment, has the request's system prompt carry both blocks whole — its own settings, not the environment's; and a service built without the argument under the environment value 4400 composes the same |
| C7 | `test_chat_service.py` | `test_reply_hands_the_facts_cap_to_the_reader` | a reader that records the `max_chars` it is given: 900 from a service configured so, 1500 from one left to default |
| C8 | `test_chat_swipe.py` | `test_swipe_hands_its_block_settings_to_the_composition` | the swipe service's request reflects its own settings, not the built-in numbers — shown on a block the swipe path composes |

For C8 read `regenerate_variants` (`chat/swipe.py:142`) first: the path derives the relationship summary (`chat/swipe.py:230`) and may compose other blocks. Show the pass-through on whichever block it composes most directly, and say in the report which and why.

**4.3 Matrix.** Each row names the cases that must turn red when the mutation is applied; the count is taken by the main agent in a sandbox copy, the real tree untouched. The executor runs nine test files — the eight of the cases and `test_config_examples_generation.py`; two existing tests outside the case list carry codes for the registry rows: G1, `test_generated_trio_matches_committed_files`, and W1, `test_step_definitions_match_env_example_key_surface`.

| # | mutation | must turn red |
|---|---|---|
| 1 | the constants move but the floor keeps a hard-coded 9100 | L2, S2, S3, S4 |
| 2 | `compose_messages` ignores its `block_settings` | C1, C2, C3, C4, C6, C8 — the swipe path composes through the same function |
| 3 | `render_directives_block` ignores its `max_chars` | C2 |
| 4 | `render_core_memory_block` ignores its `max_chars` | C1, C6 |
| 5 | `ChatService` passes a fresh default instance instead of its own to the composition | C6 |
| 6 | `ChatService` passes nothing to the facts reader | C7 |
| 7 | `SwipeService` passes a fresh default instance | C8 |
| 8 | the container's rule judges with the built-in floor | S2, S5 |
| 9 | the wizard's copy uses the built-in floor | S3 |
| 10 | the intimate channel judges with the built-in floor | S4 |
| 11 | one field loses its `ge=1` | L1; S5 — its zero and negative instances |
| 12 | the section is left out of `_ENV_SECTIONS` | G1 — the committed template still carries the keys, so S1, which reads that file, stays green |
| 13 | the step is left out of `_STEP_DEFINITIONS` | S1, W1 |
| 14 | an old module re-exports its constant | L4 |
| 15 | the class reads under another prefix | L1, S2, S3, S4, S5, C6, G1 — every case that reads a cap from the environment, and the generated template, which would carry the other key |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `python3 scripts/count_sync_tests.py --enforce` (a new case is `async def`), `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The count caps** beside the five — 20 directives, 12 facts, 2 skills. Not in the audit's list; they bound rows, not the context.
- **The default 2400.** The audit calls it a defect (「只够 1.2 个满块」, measured 1.19). This slice makes it tunable and leaves the default: raising it raises the floor and refuses entries that pass today — a product decision for the user.
- **The uncapped inputs** the audit lists as omissions: the card's own fields, the world book's constant entries, the tool schema. They have no constant to move.
- **The margin of §1.4.** An entry within about 2000 tokens above the floor can still send a request over its input budget when every block is at the brim and the current turn at its cap; the 5% reserve cannot be honoured there. The rule's definition; changing it refuses entries that pass today.
- **The offsetting errors of §1.3.** The floor over-counts the blocks by 81 and under-counts the templates by 44. Sound as it stands, pinned by L3.
- **A gate that looks one way.** `scripts/conftest_env_check.py` reports a registered key without a hard override (`:198`) and not an override whose key was never registered — so a section left out of `_ENV_SECTIONS` passes that gate, and its keys never reach `.env.example`. S1 is what catches it here; making the gate look both ways is a change to the gate, not to this slice.
- **A code of another plan in an older comment.** `backend/src/conftest.py:493` still says 「S3 硬覆盖模式」 in the compliance comment — older than this slice and outside its whitelist; the comment gate's residue check does not see it. The second review found the same code copied into this slice's comment; that copy is gone.

## 6. Record of the work and the review rounds

**Status.** Delivered on `aefe571`, one case strengthened on `9091d88` after the matrix, four corrections of the first review on `ec8e3c4`, two of the second on `2027331`; the third round is not begun. Measured before the fix on `83b375e` (`/tmp/opencode/s2-probe/probe_pre.log`, `probe_pre2.log`).

**The delivery.** One implementer (deep-low), thirty-one minutes; its report is kept in `.omo/handoff/s26/impl-report.md`. Thirty-three files plus the assertion baseline refreshed by the main agent: 「34 files changed, 1033 insertions(+), 160 deletions(-)」. Thirty-two of the thirty-three were inside §3 as the book then read; the thirty-third, `test_chat_intimate_channel.py`, whose reader fake gained the required keyword, was not in §3's test list — §2.3 asked for six fakes in four files and the list named three of the files. The first review caught it; §3 names the file now. It confirmed every expected value of §4.1 against the tree with the real functions — the book's own reckoning script, run on the delivered tree, with no mismatch — and showed C8 on the relationship block, the one capped block the swipe path composes: `regenerate_variants` derives the relationship summary and composes no directives, facts, core memory or skills.

**Where the delivered code stands**, on `2027331` (the lines of `llm/limits.py` moved down by one when the first review restored an export, and those of `chat/service.py` after `:1246` by one when the second restored a comment): `llm/limits.py` — `DIRECTIVES_MAX_CHARS` at `:86`, `FACT_COMPOSE_MAX_CHARS` at `:92`, `CORE_MEMORY_COMPOSE_MAX_CHARS` at `:97`, `RELATIONSHIP_BLOCK_MAX_CHARS` at `:102`, `SKILL_COMPOSE_MAX_CHARS` at `:107`, `ComposeBlockSettings` at `:110`, `compose_block_caps` at `:155` (the one fallback: no settings given means the built-in constants, and no environment is read), `CHAT_FIXED_TEMPLATE_TOKENS` at `:190`, `chat_compose_floor` at `:335`, `affords_chat_compose` at `:355`; `chat/prompts.py` — `render_directives_block` at `:533` with the keyword the other three already had, `render_core_memory_block` at `:600`, `render_relationship_block` at `:648`, `render_skills_block` at `:717`; `chat/service.py` — `compose_messages` at `:538` with `block_settings` at `:548`, `compose_for_generation` at `:833` with it required, `FactsReaderFace` at `:1006` with `max_chars` required, the service's own settings at `:1247`, handed to the composition at `:1533` and `:1656` and to the reader at `:2402`; `chat/swipe.py:141` and `:251`; `persona/facts.py:500`; `config/models.py:2044`; `config/wizard_limits.py:776`; `llm/intimate_router.py:79`; `scripts/generate_examples_env.py:101`; `config/wizard_generators.py:89`; `backend/src/conftest.py:507-511`.

**The cases.** Sixteen new test functions and none removed — L3 keeps its name — and no test name defined twice in any touched file. `test_llm_limits.py:148` (L1), `:175` (L2), `:271` (L3), `:315` (L4); `test_config_settings.py:327` (S1); `test_config_model_entry.py:857` (S2), `:872` (S5); `test_config_wizard.py:1810` (S3); `test_llm_intimate_channel.py:525` (S4); `test_chat_service.py:814` (C1), `:836` (C2), `:856` (C3), `:883` (C4), `:930` (C6), `:993` (C7); `test_facts_service.py:528` (C5); `test_chat_swipe.py:415` (C8). The documents name the keys where the numbers stood: `docs/backend/chat.md:102`, `:110`, and after the first review `:121` and `:162`, and the key table at `:450`; `docs/backend/persona.md`, `llm.md` and `README.md` in the same form. L1 and S5 refuse their three values one after another inside one function, not as three parametrized instances — a failure of the first hides the other two.

**Verified by the main agent on the delivered tree** (`/tmp/opencode/s2-probe/gatesA/`): the twelve touched test files with four neighbours — 591 passed (`sixteen.log`); `lint`, `typecheck` (238 files), `comment-gates` (0 violations), `conftest-env` (250 keys, 250 overrides), `docs-truth`, `doc-counts` (33 sections), `surface-check`, the sync-test ratchet (0); the whole suite with coverage — 4510 passed (main: 4494), 24 groups (`coverage.log`); the assertion baseline refreshed to 257 files, asserts 12341, raises 927 (was 12257 and 923), then the root `gates` exit 0 (`gates2.log`). The delivery commit was checked against §3 by a script whose whitelist was wider than §3 — any file under the tests directory passed — so it let the one file of the first review's finding through; against that wider list no file was outside, and no test function was removed.

**The main agent's corrections before the commit**, after reading the diff: the five constants' attribute comments named the renderers by a path one package short (`chat.render_directives_block`); they now carry the full dotted path. One sentence of `compose_messages`' docstring read as broken; reworded. The third was a mistake: the `#:` attribute comment the implementer had put above `self._block_settings` in `ChatService.__init__` was removed on the ground that its siblings do not carry that form — a ground taken without looking, and false: nine attributes in that constructor carry it, the injection and compliance settings among them. The second review caught it; the comment is back (`2027331`) in the form of its neighbours.

**Left as found.** `docs/plans/context-budget-derivation.md` still describes `CHAT_INJECTION_BLOCK_TOKENS` as a live constant: the record of an earlier slice, true of its own tree; §3 does not list it. The ledger's branch line for this slice still gives the five constants' old homes; the ledger is rewritten at the closing.

**Not begun** — paused by the user after this delivery: the review rounds, the closing chain.

**The matrix.** `.omo/handoff/s26/rows_s26.py` through the executor of the earlier slices (`build_s26.py`, the sandbox `/tmp/opencode/s26`). Baseline, no mutation: 510 passed. The first run (`/tmp/opencode/s2-probe/matrix-run1.log`): thirteen rows consistent, two not. Row 2 turned C8 red as well — the swipe path composes through `compose_messages` — and C8 is now in the row. Row 5 turned nothing red: C6 had set the environment to 4400 before either half, so a service handing the composition a fresh instance read the same 4400 and passed. The case could not tell its service's own settings from a fresh one. *Corrected before the matrix was accepted* (`9091d88`): the first half now runs under the default environment with the cap raised by the constructor's argument, the second under the environment value without it; the assertion count is unchanged. Rows 2 and 5 were run again (`matrix-run2.log`), then rows 4 and 15, whose red lists carry C6 (`matrix-run3.log`): all consistent on `9091d88`. The counts of red, rows 1 to 15: 4 / 6 / 1 / 2 / 1 / 1 / 1 / 2 / 1 / 1 / 2 / 1 / 2 / 1 / 7. Row 12 had named S1 in the table as first written; the committed template does not change when the registry loses its entry, so S1 stays green and G1, which regenerates and compares, is the case that turns red — the table says so now.

**Review round 1 — FAIL (tree `96e8c7b`; P2 ×1, P3 ×3; within its budget of 32 tool calls, the last `git status --porcelain`, empty).** Its report is kept verbatim in `.omo/handoff/s26/oracle-round-1.md`. It confirmed the scope apart from the one file below, the module and its threading, the three callers of the floor, the text of the registry entry, the wizard step and the five overrides, all seventeen cases with the book's values, and the gate numbers its filter caught — 591, 238 files, 0 violations, 257 files, 12341 and 927, 4510. It left open, by its own list: the position of the entry and the step beside their neighbours and the import line; the rest of the comment above the overrides; the parameter lists of five fakes; duplicate names among class methods; that each matrix anchor occurs once; and the gate numbers its filter missed. Its claim that every `required` list equalled the table was wrong for row 15 — the second review found the table stale. Four findings, each checked against the tree before it was acted on and each true:

1. **P2 — §3's test list did not name `test_chat_intimate_channel.py`,** which the delivery changed: its reader fake gained the required keyword. The record's 「all inside §3」 was false by the letter, and the script that had checked the delivery against §3 used a whitelist wider than §3. *Corrected:* §3 names the file, and the two sentences of this section say what happened.
2. **P3 — `ContextBudgetModel` had fallen out of `llm/limits.py`'s `__all__`** while the list was reordered for the new names: one line replaced two. Nothing star-imports the module and no gate reads `__all__`, so nothing caught it, and the main agent had read past it in the diff. *Corrected* (`ec8e3c4`): the name is back, and L4 pins it beside the five.
3. **P3 — two codes of an earlier plan's book named one test from two places:** L3's docstring opened with 「R4 对账：」 and a constant's comment ended with 「（L5）」. *Corrected* (`ec8e3c4`): both gone; the comment names the test file.
4. **P3 — two sentences of `docs/backend/chat.md` stated the relationship and skills caps as bare numbers** while the keys listed in the same document override them. *Corrected* (`ec8e3c4`): both name their key, in the form the facts sentence uses.

Verified after the corrections, on `ec8e3c4` (`/tmp/opencode/s2-probe/gatesC/`): `test_llm_limits.py` 28 passed; `lint`, `typecheck` (238 files), `comment-gates` (0 violations), `doc-counts` (33 sections), `docs-truth`, the prose pin (71); the whole suite with coverage — 4510 passed, 24 groups (`coverage.log`); the root `gates` exit 0 with the baseline unchanged, asserts 12341 and raises 927 (`gates.log`) — L4 gained a name inside an existing loop, not an assertion. The matrix was not run again: no anchor and no behaviour changed.

**Review round 2 — FAIL (tree `85dc1c3`; P2 ×2, P3 ×4; within its budget of 24 tool calls, the last `git status --porcelain`, empty).** Its report is kept verbatim in `.omo/handoff/s26/oracle-round-2.md`. It confirmed the four corrections of the first round, and closed what that round had left open: the import of `ComposeBlockSettings` stands beside its sibling imports, the registry entry directly after the compliance entry, the wizard step directly after the compliance step; the comment above the overrides true in every word but one; all six fakes accept the keyword; the three settings classes carry the same four `model_config` keys in the same order; no test name is defined twice in the thirteen files, class methods included. Six findings, each checked against the tree and each true:

1. **P2 — the record of the first round said it had confirmed 「the gates' numbers」 and the rest,** which that round's own list named as not checked. *Corrected* above: the sentence says what was confirmed and what was left open.
2. **P2 — the third of the main agent's corrections claimed the attribute comment it removed was a form 「its siblings do not carry」.** Nine attributes in that constructor carry it. *Corrected*: the comment is back (`2027331`), and the paragraph says it was a mistake.
3. **P3 — the same attribute without its comment** — closed by the same commit.
4. **P3 — the comment above the five overrides in `backend/src/conftest.py` carried a code of another plan, 「S3」, copied from the compliance comment above it.** *Corrected* (`2027331`): the code is gone from this slice's comment; the compliance comment's own copy is older than this slice and stays — §5.
5. **P3 — the table's row 15 still named the two cases of the design, L1 and S2,** while the run turns seven red. *Corrected:* the row lists the seven and why.
6. **P3 — the record's list of the places `docs/backend/chat.md` names a key was two short** after the first round's fourth correction. *Corrected:* `:121` and `:162` added.

Verified after the corrections, on `2027331` (`/tmp/opencode/s2-probe/gatesD/`): `lint`, `typecheck` (238 files), `comment-gates` (0 violations), `conftest-env`; the whole suite with coverage — 4510 passed, 24 groups (`coverage.log`); the root `gates` exit 0 with the baseline unchanged (`gates.log`). The matrix was not run again: no anchor and no behaviour changed.
