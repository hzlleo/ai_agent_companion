# The rhythm and reminder numbers become configuration (audit S4-d)

## 0. Summary

Eight numbers that govern how the companion paces itself are code constants: how many delivery failures retire a reminder (3), how many due reminders one scan picks up (100), how often the scan runs (60 seconds), the random delay before an intent shortcut answers (800 to 1500 milliseconds), the cap on the simulated typing duration (8000 milliseconds), and how many arrivals and buffered texts the flow gate remembers (32 and 32). The audit (`docs/plans/hardcoded-limits-verdicts.md:973`; the rows at `:405`, `:406`, `:409`, `:281`, `:282`, `:293`, `:139`, `:140`) names all eight. This slice moves each into a settings class with its current value as the default and a bound where zero would break the mechanism, and takes the constants away. On the defaults nothing changes.

## 1. Measured before the fix (tree `35a4bd9`; the main agent's probe and one exploration)

`/tmp/opencode/s4d-probe/probe_pre.log`; the pins by the exploration (`/tmp/opencode/s4d-probe/pins.md`).

**1.1 The reminders.** `reminders/service.py` — `DELIVERY_FAILURE_LIMIT: int = 3` at `:63` (comment `:62`; `__all__` `:55-60`), its one reader the compare `if attempts >= DELIVERY_FAILURE_LIMIT:` at `:350` after `attempts = row.delivery_attempts + 1` at `:347`; `SCAN_BATCH_LIMIT: int = 100` at `:66` (comment `:65`), its readers the narrowing argument `limit: int = SCAN_BATCH_LIMIT,` at `:259` and the floor `batch = max(1, min(limit, SCAN_BATCH_LIMIT))` at `:276`; the model docstring names the first at `reminders/models.py:22`. `reminders/job.py` — `REMINDER_SCAN_INTERVAL_SECONDS: float = 60.0` at `:53` with the comment at `:52` that calls it 「非 env 键」 (`__all__` `:46-50`); its one reader the registration `"reminders", reminder_job, every_seconds=REMINDER_SCAN_INTERVAL_SECONDS` at `app/main.py:1568` (the import at `:217`), guarded by `reminder_delivery_ready` (`:1463-1467`). The scheduler refuses a non-positive interval at registration — `scheduler.py:226` the signature, `:238` the guard — and the job never sees the interval. `ReminderService` has no constructor and is built twice: `app/main.py:1559` inside a function whose docstring (`:1452-1453`) lists the settings sections it holds, and `app/api/reminders.py:47` at module level with no `Settings` in hand. The scan is called at `reminders/job.py:94`, `mark_failed` at `:152`.

**1.2 No reminder settings class.** `class Reminder*` matches DTOs, enums, rows and the service only; no `REMINDER_` prefix exists. The neighbours: `DutySettings` (`config/models.py:831`), `DreamScheduleSettings` (`:894`), `SchedulerSettings` (`:933`, its `tick_seconds` `Field(default=1.0, gt=0, …)` at `:945` — the precedent for a positive interval), aggregated at `:2112-2114`.

**1.3 The intent delay.** `intent/service.py` — `INTENT_SHORTCUT_DELAY_MIN_MS: int = 800` at `:51` (comment `:50`), `INTENT_SHORTCUT_DELAY_MAX_MS: int = 1500` at `:54` (comment `:53`); `__all__` `:43-48`; their one reader `delay_ms = self._rng.randint(INTENT_SHORTCUT_DELAY_MIN_MS, INTENT_SHORTCUT_DELAY_MAX_MS)` at `:192`, then the sleep at `:193`. Nothing enforces min ≤ max: a min above the max raises `ValueError` on every call, and that call's exceptions are not swallowed. `IntentSettings` (`intent/intent_models.py:81`, `env_prefix="INTENT_"` at `:97-102`) carries one field, `enabled` (`:95`), and no validator; it is aggregated at `config/models.py:2126`. `IntentShortcutService` (`intent/service.py:61`, its constructor `intent/service.py:70`) is built once in production, `app/main.py:751-753`, in a function that holds a `Settings` (the gate `if settings.intent.enabled:` at `:750`), and bare in a dozen test constructions.

**1.4 The typing cap.** `rhythm/core.py` — `TYPING_DURATION_CAP_MS: Final[int] = 8000` at `:49` (comment `:48`); `__all__` `:39-46`; its one reader `duration = min(raw, TYPING_DURATION_CAP_MS)` at `:177` inside `typing_duration_ms` (`:162-178`), which takes an `EffectiveRhythm` and reads its typing fields. The cap is the one typing number that does not ride `EffectiveRhythm` (`rhythm/rhythm_models.py:194`, its typing fields `:220-221`): `resolve_effective` (`rhythm/core.py:209-245`) maps the settings' typing fields into it (`:241-242`) and is its only construction (`:234`). `RhythmSettings` (`rhythm/rhythm_models.py:67`, `env_prefix="RHYTHM_"` at `:115-120`) carries `typing_speed_ms_per_char` (`ge=1`, `:109`) and `typing_base_ms` (`ge=0`, `:110`) and the cross-field validator `_validate_delay_bounds` (`:138-153`) — the precedent for a bound that depends on another field; its red face is `test_rhythm_settings.py:68-73`. It is aggregated at `config/models.py:2123`; the service is built with a `Settings` in hand (`app/main.py:723-728`).

**1.5 The flow limits.** `chat/flow_models.py` — `FLOW_ARRIVAL_HISTORY_LIMIT: int = 32` at `:36` (comment `:35`), `FLOW_BUFFERED_TEXT_LIMIT: int = 32` at `:39` (comment `:38`); `__all__` `:22-33`; their one reader each, the slices `[*state.recent_arrival_ms, now_ms][-FLOW_ARRIVAL_HISTORY_LIMIT:]` at `chat/flow_gate.py:190` and `[*state.buffered_texts, text][-FLOW_BUFFERED_TEXT_LIMIT:]` at `:192`, inside `record_inbound` (`:162-164`), whose one production caller passes no limit (`channels/channel_service.py:642`) while holding the settings (`:266` the constructor parameter, `:308-310` the member). `FlowGateSettings` (`chat/flow_models.py:42`, `env_prefix="FLOW_"` at `:94-99`) carries ten fields and no validator; `merge_max_messages` is `ge=1, le=20` (`:75-77`); aggregated at `config/models.py:2124`.

**1.6 Zero, today.** A failure limit of 0 or 1 retires the reminder on its first failure; a batch of 0 does not scan nothing — the `max(1, …)` floor degrades it to 1; an interval of 0 fails the application's start at registration; a min above the max raises on every shortcut; a typing cap of 0 silences the simulation and a negative one violates `TypingSimulation.duration_ms` (`ge=0`, `rhythm/rhythm_models.py:235`); a flow limit of 0 slices `[-0:]` and keeps the whole list, a negative one drops the wrong end.

**1.7 The registration surfaces.** `backend/src/conftest.py` — the `DUTY_` block `:315-321`, `SCHEDULER_` `:328-330` (`:329` the tick), `RHYTHM_` `:436-448`, `FLOW_` `:450-462`, `INTENT_` `:506-510`; no `REMINDER_` block. `_ENV_SECTIONS` (`scripts/generate_examples_env.py:70-106`) lists the five classes at `:86`, `:88`, `:98`, `:99`, `:101` and no reminder class; `_STEP_DEFINITIONS` (`config/wizard_generators.py:54-95`) likewise (`:74`, `:76`, `:86`, `:87`, `:89`). `build_isolated_settings` (`config/settings.py:40-121`) takes `rhythm` and `intent` (`:58`, `:59`) and no `flow` and no reminder section.

**1.8 The red probes.** No entry of `backend/red_manifest.toml` names one of the eight constants or a test that pins them; the nearest is `flow-gate-removal` (`:207-213`) on `evaluate_flow_gate`. The gate's rule is per file, and every file this slice touches is in its frozen list (`backend/red_manifest.toml:205`) — S4-c3 added three symbols to such files and passed; no probe is owed for a new symbol in a listed file.

**1.9 The tests that pin the numbers.** `test_intent_service.py:139-152` — the recorded `randint` call and the slept range, through the defaults; `:154-158` — `test_bounds_constants_locked`, the constants' values; `test_flow_gate.py:282-290` — `test_record_inbound_caps_history_and_buffer`, the lengths at the constants (its helper at `:39-43` builds settings with `model_construct`, which bypasses validation); `test_rhythm_core.py:163-167` — `test_capped_at_limit`, the cap's value; `test_reminders_service.py:196-209` — `test_mark_failed_counts_up_to_limit`, the limit by behaviour, and `:159-171` the batch narrowing with an explicit `limit=2`; `test_reminders_job.py:212-232` — the failure loop; `test_app_reminders_lifespan.py:148` — the registered `every_seconds` of 60.0.

**1.10 The documents.** `docs/backend/reminders.md:38`, `:46`, `:63` (the 3) and `:27`, `:137` (the 60.0); `docs/backend/intent.md:64`, `:75` (the range, `:75` calling them 「服务常量」); `docs/backend/README.md:30`; `docs/backend/rhythm.md:70`; `docs/backend/chat.md:564`, `:566`. In source, the same numbers in `intent/service.py:10`, `:12-13`, `:182-184`, `chat/service.py:269`, `:998`, `:1445` (the range stated as fixed in another module's docstrings), and `reminders/job.py:52`. The last two lists were completed by the first review: the main agent's book named `docs/backend/reminders.md:137` and not `docs/backend/reminders.md:27`, and the intent module's docstrings but not the chat module's.

## 2. Design

**2.1 The keys and their homes.**

| key | class | default | bound |
|---|---|---|---|
| `REMINDER_DELIVERY_FAILURE_LIMIT` | a new `ReminderSettings` | 3 | `ge=1` — 0 or 1 retires on the first failure |
| `REMINDER_SCAN_BATCH_LIMIT` | `ReminderSettings` | 100 | `ge=1` — the floor would turn 0 into 1 |
| `REMINDER_SCAN_INTERVAL_SECONDS` | `ReminderSettings` | 60.0 | `gt=0` — the scheduler refuses the rest; the precedent is `SchedulerSettings.tick_seconds` |
| `INTENT_SHORTCUT_DELAY_MIN_MS` | `IntentSettings` | 800 | `ge=0`, and a validator that refuses a max below the min |
| `INTENT_SHORTCUT_DELAY_MAX_MS` | `IntentSettings` | 1500 | `ge=0`, the same validator |
| `RHYTHM_TYPING_DURATION_CAP_MS` | `RhythmSettings` | 8000 | `ge=1` — 0 silences the simulation |
| `FLOW_ARRIVAL_HISTORY_LIMIT` | `FlowGateSettings` | 32 | `ge=1` — 0 keeps the whole list |
| `FLOW_BUFFERED_TEXT_LIMIT` | `FlowGateSettings` | 32 | `ge=1`, and a validator that refuses a value below `merge_max_messages` — the verdict's own constraint (`:140`) |

**2.2 `ReminderSettings`.** A new `ReminderSettings(BaseSettings)` in `config/models.py`, `env_prefix="REMINDER_"`, beside `DutySettings`; aggregated as `reminders: ReminderSettings = ReminderSettings()`; its row in `_ENV_SECTIONS`, a wizard row `("提醒投递配置", ["REMINDER_"])`, a new `conftest.py` block with the three defaults, and a `reminders` parameter on `build_isolated_settings`.

**2.3 The reminders' wiring.** `ReminderService` gains two optional overrides — `delivery_failure_limit: int | None = None`, `scan_batch_limit: int | None = None`; at use, each is the override when given, else the built singleton's `reminders` section read at that moment (the form `ConfigSectionAdmin` keeps its backup count in). The site that holds a `Settings` (`app/main.py:1559`) passes both from `settings.reminders`; the module-level site (`app/api/reminders.py:47`) stays bare. `scan_due_reminders`'s narrowing argument becomes `limit: int | None = None` — `None` is the cap itself, a number narrows below it; the floor stays. The interval reaches the scheduler from the `Settings` the assembly holds — `every_seconds=settings.reminders.scan_interval_seconds` at `app/main.py:1568` — and `REMINDER_SCAN_INTERVAL_SECONDS` goes with its comment. The three constants and their `__all__` entries go.

**2.4 The intent delay.** `IntentShortcutService` gains two optional overrides in the same form, resolved at the `randint` call; the site that holds a `Settings` (`app/main.py:751-753`) passes both from `settings.intent`; the bare test constructions stay bare and resolve through the singleton. `IntentSettings` gains the two fields and a `@model_validator(mode="after")` shaped like `_validate_delay_bounds` that refuses a max below the min, naming both keys. The two constants and their `__all__` entries go.

**2.5 The typing cap.** `RhythmSettings` gains `typing_duration_cap_ms`; `EffectiveRhythm` gains the same field as a required one (`ge=1`), filled by `resolve_effective` beside the typing fields (`rhythm/core.py:240-241`) — its only construction; `typing_duration_ms` clamps against `effective.typing_duration_cap_ms`. The constant and its `__all__` entry go.

**2.6 The flow limits.** `FlowGateSettings` gains the two fields with the validator of §2.1. `record_inbound` takes both as required keyword arguments — `arrival_history_limit: int`, `buffered_text_limit: int` — and its one production caller passes them from the settings it holds; the test's `model_construct` helper is replaced, where the new cases run, by a constructing one (`test_channel_router_flow.py:90-94`), so the bounds are validated. The two constants and their `__all__` entries go.

**2.7 The registration and the documents.** Three sections gain keys inside existing rows; `ReminderSettings` gains its three surfaces. Every sentence of §1.10 names its key and its default and keeps its reason; the comment that called the interval 「非 env 键」 goes with it; the docstrings that state the numbers follow.

**2.8 What does not change.** The `max(1, …)` floor of the scan. The scheduler's own guard. `EffectiveRhythm`'s other fields and the persona override. `record_inbound`'s `has_user_text`. The frontend. The compose files.

## 3. Whitelist

**Source.** `backend/src/packages/harness/config/models.py`; `config/settings.py`; `config/wizard_generators.py`; `reminders/service.py`; `reminders/job.py`; `reminders/models.py` (its one docstring line that named the old constant); `intent/service.py`; `intent/intent_models.py`; `rhythm/core.py`; `rhythm/rhythm_models.py`; `chat/flow_models.py`; `chat/flow_gate.py`; `chat/service.py` (its three docstring lines that stated the intent range as fixed); `channels/channel_service.py`; `backend/src/app/main.py`; `backend/src/conftest.py`; `scripts/generate_examples_env.py`.

**Generated, never hand-edited.** `backend/.env.example`; the generated table of `docs/backend/config.md`.

**Documents.** `docs/backend/reminders.md`; `docs/backend/intent.md`; `docs/backend/README.md`; `docs/backend/rhythm.md`; `docs/backend/chat.md`.

**Tests.** `test_reminders_service.py`; `test_reminders_job.py`; `test_app_reminders_lifespan.py`; `test_intent_service.py`; `test_rhythm_core.py`; `test_rhythm_settings.py`; `test_flow_gate.py`; `test_channel_router_flow.py`; and test files that import one of the eight constants or construct an `EffectiveRhythm`.

**Not allowed.** The scan's floor and query. The scheduler. `app/api/reminders.py`. The frontend. Any baseline. Git.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- Every default as §2.1 lists it; each key read from the environment; 0 refused on the two reminder limits and the interval, on the typing cap and on the two flow limits; a max below the min refused; a buffered limit below `merge_max_messages` refused.
- A fresh `ReminderService` with the singleton's limit at 5: the fifth failure is the first terminal one. With the singleton's cap at 3 and five due rows: three returned; `limit=2` still returns two.
- The scan job registered with an isolated `Settings` whose interval is 90: the registration carries 90.
- An `IntentShortcutService` with overrides 300 and 400: `randint` asked for (300, 400); the same through the assembly that holds a `Settings` whose section carries 300 and 400.
- `resolve_effective` on a `RhythmSettings` whose cap is 5000: an `EffectiveRhythm` carrying 5000; `typing_duration_ms` on it with a long text: 5000.
- `record_inbound` with limits 5 and 7 over twelve messages: five arrivals, seven buffered.

**4.2 Cases.** Each asserts structure and machine values; no test name or docstring carries a slice identifier or a case code; the eight env keys are literals in the tests. **Every new test is `async def`.**

*D — the keys and the registration, in `test_config_settings.py`*

| id | case | what it pins |
|---|---|---|
| D1 | `test_reminder_settings_defaults_and_env` | the three defaults with the override removed; each key read; 0 refused on each |
| D2 | `test_reminder_settings_are_registered_and_claimed` | the template and the generated row carry the three keys with their defaults; the wizard's step list claims `REMINDER_` |
| D3 | `test_intent_shortcut_delay_defaults_and_env` | the two defaults; each key read |
| D4 | `test_intent_shortcut_delay_max_below_min_is_refused` | max below min refused, the message naming both keys; equal accepted |
| D5 | `test_rhythm_typing_duration_cap_default_and_env` | the default; the key read; 0 refused |
| D6 | `test_flow_history_limits_defaults_and_bounds` | the two defaults; each key read; 0 refused on each |
| D7 | `test_flow_buffered_limit_below_merge_max_is_refused` | a buffered limit below `merge_max_messages` refused, naming both; equal accepted |

*W — the readers*

| id | case | file | what it pins |
|---|---|---|---|
| W1 | `test_mark_failed_retires_at_the_settings_limit` | `test_reminders_service.py` | the singleton's limit at 5: four failures pending, the fifth `failed` |
| W2 | `test_the_scan_returns_at_most_the_settings_cap` | `test_reminders_service.py` | the singleton's cap at 3 over five due rows: three; `limit=2`: two |
| W3 | `test_the_scan_job_is_registered_with_the_settings_interval` | `test_app_reminders_lifespan.py` | an isolated `Settings` at 90: the registration carries 90 |
| W4 | `test_the_intent_service_uses_the_settings_range` | `test_intent_service.py` | overrides 300 and 400: `randint(300, 400)`; the assembly in `app/main.py` hands the section's values over — recorded the way the application-factory case of S4-c3 records its wiring |
| W5 | `test_resolve_effective_carries_the_typing_duration_cap` | `test_rhythm_core.py` | a `RhythmSettings` at 5000: `EffectiveRhythm.typing_duration_cap_ms == 5000` |
| W6 | `test_typing_duration_clamps_at_the_effective_cap` | `test_rhythm_core.py` | the same effective with a long text: 5000 |
| W7 | `test_record_inbound_keeps_the_settings_limits` | `test_flow_gate.py` | limits 5 and 7 over twelve messages: five arrivals, seven buffered |
| W8 | `test_the_channel_service_keeps_the_flow_limits` | `test_channel_router_flow.py` | the same limits handed over by the channel service (`channels/channel_service.py:642`): five arrivals, seven buffered in the state it keeps |
| W9 | `test_the_app_hands_the_reminder_limits_to_the_service` | `test_app_reminders_lifespan.py` | the assembly passes the section's 5 and 7 to the reminder service it builds (`app/main.py:1559`) |

*X — the existing pins re-pointed*: `test_bounds_constants_locked` is replaced by D3 and D4; `test_delay_range_and_sleep_seconds` keeps its assertion with the two defaults as literals (the case exists for them); `test_record_inbound_caps_history_and_buffer`, `test_capped_at_limit`, `test_mark_failed_counts_up_to_limit`, the batch-narrowing case and the job's failure loop keep their claims with the defaults read from the settings classes; `test_app_reminders_lifespan.py:148` keeps its 60.0 (the conftest override holds the default). Each old assertion declared and mapped.

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices. The table is the plan; the measured one is §6's.

| # | mutation | must turn red |
|---|---|---|
| 1 | the failure compare keeps a literal 3 | W1 |
| 2 | the scan's cap keeps a literal 100 | W2 |
| 3 | the assembly registers the job at a literal 60.0 | W3 |
| 4 | the assembly hands literals 3 and 100 to the reminder service | W9 |
| 5 | the `randint` call keeps literals 800 and 1500 | W4 |
| 6 | the assembly passes literals 800 and 1500 for the intent range | W4 |
| 7 | the intent validator admits a max below the min | D4 |
| 8 | `resolve_effective` leaves the cap at a placeholder | W5, W6 |
| 9 | the clamp keeps a literal 8000 | W6 |
| 10 | `record_inbound` keeps literals 32 and 32 | W7, W8 |
| 11 | the channel service passes literals 32 and 32 | W8 |
| 12 | the flow validator admits a buffered limit below `merge_max_messages` | D7 |
| 13 | a default is changed on `ReminderSettings` | D1, D2 |
| 14 | a default is changed on `IntentSettings` | D3 |
| 15 | the typing cap's default is changed | D5 |
| 16 | a default is changed on `FlowGateSettings` | D6 |
| 17 | the failure limit's bound is moved (`ge=1` to `ge=0`) | D1 |
| 18 | the interval's bound is moved (`gt=0` to `ge=0`) | D1 |
| 19 | a flow limit's bound is moved (`ge=1` to `ge=0`) | D6 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **A scan that counts by SQL or a scheduler that re-reads its interval** — the job is registered once; a changed interval takes effect at the next start.
- **A per-channel or per-persona reminder policy.**
- **The voice and look-at keys** — S4-e.

## 6. Record of the work and the review rounds

**Status.** Delivered on `148bf6e` and `97bcf70`; the matrix measured — nineteen rows; the first round's four findings and the second round's one corrected in this book; the second round passed on `ef3f989`. Measured before the fix on `35a4bd9` (`/tmp/opencode/s4d-probe/probe_pre.log`); the pins by one exploration (`/tmp/opencode/s4d-probe/pins.md`), every line the book cites checked against the tree before the book was committed.

**The delivery, in two rounds and one correction.** The implementer (category deep; its report exported at 03:05) left twenty-nine files uncommitted, 786 insertions and 137 deletions by the main agent's `git diff --stat`, with a report that declares nine assertions changed and proves each of its seven reader cases red under the mutation §4.3 names for it. Its report is kept as exported from the last message of its session in `.omo/handoff/s4d/impl-report.md` (`wc -l` 95, the report from its first line; the export 222 messages, the report in the last of them, `message-221`; no acknowledgement of a refused call). It named two things outside its reach: a docstring at `reminders/models.py:22` that still named the deleted constant — a file outside the whitelist, left untouched and reported — and a crash in the main agent's probe after its first section. **The main agent corrected both**: the file joined the whitelist (§3) and the line now names the key; the probe set the intent pair one key at a time, which the ordered-pair validator refuses — it sets the pair together since. The first commit, `148bf6e`, carries the delivery, that line, the book's whitelist and the refreshed baseline. The continuation (the same session; `impl-report-2.md`, `wc -l` 20, a reasoning block of nine lines, the report from its line 13; the export 246 messages, the report in the last of them, `message-245`; no refusal) added `W8` and `W9` — two hand-over paths the main agent found unpinned while taking the matrix's anchors, before the matrix could say so —, each proven red under literals at its hand-over and green after; the second commit, `97bcf70`, carries them, the book's alignment and the baseline. **The first report's line numbers for the cases are not the tree's** (it places `D1` at 792; the tree has it at 875 on both commits); the lines below are the tree's.

**Where the delivered code stands**, on `97bcf70`: `config/models.py` — `ReminderSettings` at `:897`, its fields at `:915`, `:920`, `:925`, the aggregate's `reminders` at `:2162`; `config/settings.py:54` and `:62` (the two new parameters); `reminders/service.py` — the constructor at `:102`, the resolvers at `:119` and `:129`, the cap at `:313`, the compare at `:388`; `reminders/models.py:22`; `app/main.py:1561` (the limits handed to the service), `:1572` (the interval), `:752` (the intent range); `app/api/reminders.py:47` bare, as before; `intent/intent_models.py:100`, `:105` (the fields), `:129` (the validator); `intent/service.py:205` (the `randint` call); `rhythm/rhythm_models.py:113` (the setting) and `:230` (the required field of `EffectiveRhythm`); `rhythm/core.py:173` (the clamp) and `:239` (the mapping); `chat/flow_models.py:91`, `:96` (the fields), `:120` (the validator); `chat/flow_gate.py:198` (the slice); `channels/channel_service.py:647` (the hand-over). The registration: `backend/src/conftest.py:335`, `:455`, `:471`, `:521`; the template `backend/.env.example:521`, `:848`, `:887`, `:911`; `scripts/generate_examples_env.py:90`; `config/wizard_generators.py:77`; `docs/backend/config.md:64`; `docs/backend/reminders.md:38`, `:47`, `:65`, `:138`; `docs/backend/intent.md:12`, `:64`, `:76`; `docs/backend/README.md:30`; `docs/backend/rhythm.md:70`; `docs/backend/chat.md:564`.

**The cases.** Sixteen: `test_config_settings.py:875` (D1), `:906` (D2), `:928` (D3), `:942` (D4), `:957` (D5), `:971` (D6), `:992` (D7); `test_reminders_service.py:212` (W1), `:235` (W2); `test_app_reminders_lifespan.py:161` (W3), `:197` (W9); `test_intent_service.py:211` (W4); `test_rhythm_core.py:174` (W5), `:179` (W6); `test_flow_gate.py:300` (W7); `test_channel_router_flow.py:603` (W8). The re-pointed pins are as §4.2's `X` says, each declared in the first report (its lines 41-50).

**Verified.** The first commit (`/tmp/opencode/s4d-probe/gatesC/`, fourteen exit codes in `gatesC/rc.log`, thirteen of them 0 — the one that is not is the first attempt of the directed run, a neighbour file the main agent named wrongly, with no test run): `lint`; `typecheck` (239 files); `comment-gates` (0 violations); `conftest-env`; `docs-truth`; `doc-counts`; `surface-check`; the directed run on the second attempt — 175 passed over ten files; the whole suite with coverage — 4637 passed, 24 groups (main: 4624, by the coverage line of S4-c3's `/tmp/opencode/s4c-probe/c3/verify-slice.log`); the todo freeze; the prose pins (71); the assertion baseline at 260 files, 12864 and 975 (main: 12809 and 967); the root gates. The hand-written last line of that `rc.log` first said thirteen exit codes and twelve zeros; it was counted, corrected, and says so. The second commit (`gatesD/`, ten exit codes, all 0): `lint`; `typecheck`; `comment-gates`; the directed run — 63 passed; the whole suite — 4639 passed, 24 groups; the todo freeze; the prose pins; the baseline at 12872 and 975; the root gates; the commit guard compared those ten values against eleven zeros and refused, and the commit was made once the guard was corrected. `148bf6e` holds 32 files, 804 insertions and 155 deletions — without the baseline 31 files, 788 and 139; `97bcf70` holds 4 files, 92 and 18 — without the baseline 3 files, 87 and 13.

**The matrix**, on `97bcf70` (`.omo/handoff/s4d/rows_s4d.py`, nineteen rows; seven test files; each run's anchor check and baseline in files of their own, the anchors nineteen of nineteen in each). The first run (`run1-*`, a baseline of 145 passed) came out with seventeen rows consistent and two not — row 8 turned `W6` too, whose effective is built through `resolve_effective`; row 10 turned `W8` too, whose path runs through `record_inbound`: each the same fact's other pin, listed since. The second run (`run2-*`, a baseline of 145 passed): nineteen rows consistent — rows 8, 10 and 13 two red each (W5 with W6; W7 with W8; D1 with D2), the other sixteen one each. The real tree untouched by every row.

**Review round 1 — FAIL (tree `361311a`; P2 ×3, P3 ×1, no P1; by its own count 15 calls; 47 tool parts in 16 tool-bearing messages by the export (`/tmp/opencode/s4d-probe/recount-r1.log`); the verdict not on the first line of its last message — 「[REASONING]」 at the second line, 「[/REASONING]」 at the 88th and 「VERDICT: FAIL」 at the 89th, the export's text carrying two more tags at its 53rd and 125th lines; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4d/oracle-round-1.md` (`wc -l` 156), byte-identical with it (`reports-identical.log`). It held the code, the tests, the matrix and the scope — the five commits, the eight keys with their bounds, the eight constants gone, every reader and hand-over with the floor and the `None` default, the registration on its five surfaces, the documents it was pointed at, `D4`, `W8` and `W9` read whole, the discipline scan, the two runs' logs, §6 number by number but one sentence, the sixteen case lines and the claim about the first report's stale ones — and it ran the seven matrix files (145 passed) and the checker; its own two sweeps found what the main agent's book had not listed. Four findings, each checked against the carriers before it was acted on and each true:

1. **P2 — 「it was counted, corrected, and says so」: the last line of `gatesC/rc.log` said nothing of the correction.** *Corrected* in the log: the line now says it first said thirteen and twelve and was recounted.
2. **P2 — `docs/backend/reminders.md:27` still registered the job at a bare `every_seconds=60.0`,** a line the book's §1.10 had not named. *Corrected*: the line names the setting and the key with its default; §1.10 names it since.
3. **P2 — three docstrings of `chat/service.py` (`:269`, `:998`, `:1445` on the reviewed tree) stated the intent range as a fixed value,** in a file outside the whitelist — the same defect as `reminders/models.py:22` in the delivery's own account, reached by neither the book's list nor the main agent's sweep. *Corrected:* the file joined the whitelist (§3) and the three lines name the two keys with the default (at `chat/service.py:270`, `:999`, `:1447` since).
4. **P3 — 「the report the 221st」 and 「the 245th」 gave an export's index as an ordinal;** the exports number from zero, and the reports are the last messages. *Corrected* above.

It named as not checked: the bodies of `D1` to `D3`, `D5` to `D7` and `W1` to `W7`; the exports beyond the three report heads — 「no refused call」 by four phrases and the checker's `refusals 0` only; the first report's naming of `reminders/models.py:22` and of the probe crash, its 「twenty-nine files」 and the 「exported at 03:05」; 「main: 4624」 — its grep for `passed` found nothing, for the line says `tests=4624`; the gate logs behind `rc.log`'s hand-written lines and the matrix's row logs; `test_app_reminders_lifespan.py:148`, `reminders/job.py` and the template beyond the cited lines. No behaviour, no test and no gate changed with these corrections: three docstrings and one line of a document.

**Review round 2 — PASS (tree `ef3f989`; P3 ×1, no P1 and no P2; by its own count 9 calls; 29 tool parts in 10 tool-bearing messages by the export (`/tmp/opencode/s4d-probe/recount-r2.log`); the verdict not on the first line of its last message — 「[REASONING]」 at the second line and 「[/REASONING]」 at the 54th, 「VERDICT: PASS」 at the 55th, the export's text carrying two more tags at its 68th and 73rd lines; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4d/oracle-round-2.md` (`wc -l` 101), byte-identical with it (`reports-identical.log`). It held the four corrections of the first round — each against its carrier, the third with its own two sweeps finding no bare statement left —, the round-1 record clause by clause save one dropped clause, the Status line, the scope with the diff of the three docstrings read as docstrings only, and it ran the seven matrix files (145 passed) and the checker. One finding, checked against the first round's report before it was acted on and true:

1. **P3 — the round-1 record's 「named as not checked」 sentence dropped the clause that bounds this book's own refusal claims:** the first round had checked 「no refused call」 by four phrases and the checker's count only. *Corrected* above.

It named as not checked: the reach of the main agent's own sweep; the old last line of `gatesC/rc.log`, known only by the first round's quote; the two lines `ef3f989` changed, read in their final state only; what the first round had named as not checked — the case bodies, the gate logs behind `rc.log`, the row logs, the exports beyond the report heads; `intent/service.py:12`, held by the first round. It noted, not against the book, that the second export's last message opens with a reasoning block and not with the report — as the book's own sentence says. No code, no test and no gate changed with this correction.

**Passing round.** The second dispatch, on `ef3f989`; the code it covers is at `148bf6e`, the tests at `97bcf70`, the round-1 corrections at `03d9640`. After the passing round the tree changed by this record alone; from here it changes only — once the pull request is open — by the slice's record in the ledger.
