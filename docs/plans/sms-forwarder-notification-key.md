# Task book — SmsForwarder notification senders: the session key follows the declared kind (T13, decision 乙′)

## Summary (12 lines)

1. Scope: ledger T13 (P2) — two App notifications whose package names differ only in dot positions (`com.example.app` and `com.exampleapp`) share one session. Branch `fix/sms-forwarder-notification-key-t13` on main `cad6e3a`; slice name `sms-forwarder-notification-key`. The user's decision of 2026-12-06 (乙′, LEDGER §4 "T13 乙′" and the T13 row of §6): split by the `kind` the message declares — a notification whose sender has the shape of an Android package name takes the raw string as its key (dots and case preserved); everything else keeps today's phone normalization.
2. Measured before the change (§0.2): `com.example.app` and `com.exampleapp` both give `sms:comexampleapp`; `Com.Example.App` loses its case; a notification without `kind` is handled as an SMS and lands on the same key; without `msgid`, the same text from the two apps is deduplicated against each other.
3. The change is three functions' worth: `is_android_package_name` and `normalize_notification_sender` in `channels/phone_numbers.py`, and the notification branch of `parse_sms_forwarder_payload`, which picks between the two normalizations by `kind`. `normalize_phone_identifier` and its two callers do not change.
4. Safeguard one, from the decision: a message with no `kind` whose raw sender has the package-name shape is still handled as an SMS — and the process logs one WARNING, the first time only, saying that the forwarding template must carry `kind`. The shape is judged on the raw string, before any normalization.
5. Safeguard two: `docs/backend/channels.md` states that the forwarding template for App notifications must carry `kind`, and the sentence that today records the collision as a locked decision is rewritten.
6. Safeguard three: the Live acceptance checklist gains one entry — "confirm that the SmsForwarder template carries `kind`; no such WARNING in the logs after deployment confirms it". No Live acceptance checklist exists in the repository (§0.2), and the decision names no file; the entry goes into a new subsection of LEDGER §6, which is the deployment ledger, when the slice closes.
7. What does not change: the SMS path, including the merging of dotted and undotted contact names (`John.Smith` ≡ `JohnSmith` — a decided stance); the owner list's normalization and the dedup-key function; sessions that already exist under `sms:comexampleapp`. One outcome does change with the key and is put before the user (§1.7, reading 6): a package name written into the owner list matched that app's notifications before and no longer does.
8. Tests: twelve cases are added across three files — two parametrized matrices of seventeen and eight instances for the two new functions, nine cases on the parser, one on the real runner — and one red probe is registered for the new normalization.
9. Out of this slice: WhatsApp's normalization (it keeps the country code by design); a separate key prefix or owner rule for notifications (another product decision); any migration of old sessions.
10. Five readings are put before the user, and one limitation restated (§1.7): where the Live checklist entry lives; the exact condition of the once-per-process WARNING; the old sessions left as they are; that the key is the raw string stripped of its surrounding whitespace; that a package name written into the owner list no longer matches its app's notifications that declare `kind` — and, as the limitation, that the fix holds only for a template that carries `kind`.
11. The matrix has twenty rows — nineteen on the unit cases and one on the probe. Fifteen were written before the implementation; three were added after the first review (the whole-segment match, the every-segment rule, the WARNING's level) and two after the second (the ASCII letters, a blank `kind`).
12. Commits as landed: ledger first (`84c01e0`), the audit of hard-coded limits (`12405df`, not part of this slice — it had waited on this branch for a home), then this book, the implementation, the review records; the LEDGER slice record last.

---

## §0 Background and measured data

### §0.1 The decision and why it is shaped this way

The user first chose 甲 — split by shape alone: keep the dots of a package-name-shaped sender, leave phone numbers and contact names as they are. The Oracle's second review rejected it: a two-segment package name and a dotted ASCII contact name have the same shape (`com.whatsapp` and `John.Smith`), so shape alone cannot keep contact names as they are — `John.Smith` and `JohnSmith` would become two senders on the SMS path, and the owner list would split with them. The user then chose 乙′: the declared `kind` is what tells the two apart, because an App notification's sender is the app's package name and an SMS sender never is. The user did not know whether the phone's templates carry `kind`; `kind` is optional today (a missing `kind` means SMS — `channels.md`: "kind 缺省即短信"), so a template without it is a legal configuration. That is why the decision adds the three safeguards of the summary.

### §0.2 Measured facts (main agent; tree `cad6e3a`)

**Before the change** (`.omo/handoff/t13/probe_sender.py`, run through `parse_sms_forwarder_payload` with notifications enabled):

| Payload | Result |
|---|---|
| notification, `from=com.example.app` | `sms:comexampleapp` |
| notification, `from=com.exampleapp` | `sms:comexampleapp` — the same session |
| notification, `from=Com.Example.App` | `sms:comexampleapp` — case lost |
| no `kind`, `from=com.example.app` | `sms:comexampleapp` — handled as an SMS |
| SMS, `from=John.Smith` / `from=JohnSmith` | `sms:johnsmith` for both |
| SMS, `from=+86 138-0013-8000` | `sms:13800138000` |
| two notifications without `msgid`, same text, the two package names | the same dedup key — the second is absorbed in the 120-second window |
| the dedup-key function called with the two raw package names | two different keys |

**Where the collision comes from.** `backend/src/packages/harness/channels/phone_numbers.py`: `_SEPARATORS_RE` (32) is `[\s\-().]` — the dot is a display separator; `normalize_phone_identifier` (35–71) strips it at 55 and lowercases whatever is not all digits (64, 71). The function serves SMS senders — phone numbers and contact names — where that is right. `parse_sms_forwarder_payload` (`backend/src/packages/harness/channels/sms_forwarder/sms_models.py:381–458`) calls it for every kind through `normalize_sms_sender` (292–306) at 428–430; the session key is `f"sms:{sender_key}"` (447) and `is_owner` is `sender_key in owner_numbers` (454).

**The order of the drops, which the change keeps:** unknown `kind` → `None` (412–416); a notification with notifications disabled → `None` (417–419); empty body → `None` (420–427); only then the sender. `_KIND_ALIASES` (82–90) maps the empty string to SMS (83). The sender is `from_value or sender or contact` (429).

**Process-level state in the module.** `_DEDUP_WINDOW` (461–463) is reset by `reset_sms_forwarder_state()` (466–469), which the test fixture `_reset_direct_dedup` of `tests/unit/test_sms_forwarder_models.py` (68–71) calls before every case. A module-level flag reset by the same function is the shape the once-per-process WARNING takes.

**Tests that exist.** Baseline of the eight files the slice touches — `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_phone_numbers.py src/tests/unit/test_sms_forwarder_models.py src/tests/unit/test_sms_forwarder_runner.py src/tests/unit/test_sms_forwarder_settings.py src/tests/unit/test_sms_forwarder_adapter.py src/tests/unit/test_channels_sms_forwarder_api.py src/tests/unit/test_app_sms_forwarder_lifespan.py src/tests/unit/test_channel_router_owner_flag.py -q --asyncio-mode=auto` → **104 passed** (19 + 29 + 14 + 9 + 2 + 26 + 2 + 3). `test_phone_numbers.py`: two parametrized matrices of eight instances each and three single cases. `test_sms_forwarder_models.py`: `_Clock` (36), the autouse fixture `_reset_direct_dedup` (68–71), `_payload(**overrides)` (74–85; `"from"` cannot be passed as a keyword — a case that needs another sender builds the dict and sets the key), `RecordingRouter`. `test_sms_forwarder_runner.py`: `_payload(*, msgid="m-1", text="你好", kind="SMS", sender="13800138000")` (86–100), `_runner(*, router, clock, inbound_queue_size=4, worker_count=1, notifications_enabled=False, owner_numbers=frozenset())` (103–120), `RecordingRouter` with `received` and `started`, `_WAIT_TIMEOUT = 5.0`. Log records are captured with `capture_log_records()` (`tests/log_capture.py`) and filtered by `record["level"].name` and `record["function"]`.

**The red-probe registry.** `backend/red_manifest.toml` holds one probe per public function of `phone_numbers.py` (322–334); a new public function there gets one too.

**Documents.** `docs/backend/channels.md`: the module table's row for `phone_numbers.py` (11); the SmsForwarder section from 1423 — the notification example (1474–1485, `"from": "com.example.app"`, `"kind": "notification"`), the field table (`from` 1491, `kind` 1499), "归一与来源语义（锁定决策）" (1507) whose session-key bullet (1509–1513) records the collision as a locked decision, the 来源分级 bullet (1516–1519), the dedup bullet under "去重 / 队列 / 丢弃" (1528–1531); the test table's row for `test_phone_numbers.py` (2018).

**No Live acceptance checklist exists.** `docs/ACCEPTANCE_SOP.md` (127 lines) is the review procedure — three fixed steps, the reviewer's prompt, the review template — and has never mentioned Live (its git history has no such change); nothing under `docs/` is a Live checklist. LEDGER §6 is titled "遗留与部署台账" and holds the debt table, the mitigation table and one closed-limit record.

### §0.3 Out of this slice

WhatsApp's `normalize_whatsapp_wa_id` (keeps the country code — a different stance, by design); `parse_phone_owner_numbers` and `parse_owner_numbers`; `sms_runner.py`, the API module and the lifespan wiring (they call the parser and need no change); a separate key prefix or an owner rule for notifications; the old sessions under `sms:comexampleapp`; the length of `chat_id` (no cap today, the column is 255 — a gap unrelated to dots, recorded as an observation).

---

## §1 Design decisions

### §1.1 `is_android_package_name(raw) -> bool` — `backend/src/packages/harness/channels/phone_numbers.py`

The Android applicationId rule, exactly as the decision states it: split the stripped string on `.`; at least two segments; every segment matches `^[A-Za-z][A-Za-z0-9_]*$` **as a whole** — `Pattern.fullmatch`, not `match`. The decision's pattern ends in `$`, which also matches just before a trailing newline; the first delivery applied it with `match`, as the main agent's brief to the implementer had spelled out — the book itself named only the pattern — and a segment ending in `\n` passed as valid, so a line break could enter the session key. It was the first way a line break could. Other control characters (NUL, ESC, DEL) already reached `sms:` keys through the phone normalization, on the tree before this slice as on it — the normalization the decision keeps (first review, finding 1; second review, finding 12; §7). A module constant `_ANDROID_PACKAGE_SEGMENT_RE: Final[re.Pattern[str]]` holds the segment rule (`re` is already imported). The function judges shape only, and its docstring says so: a two-segment package name and a dotted ASCII contact name have the same shape, which is why a caller must have the declared `kind` before it uses the function.

### §1.2 `normalize_notification_sender(raw) -> str` — the same file

When `is_android_package_name(raw)` is true the key is `raw.strip()` — the dots and the case as they came; otherwise `normalize_phone_identifier(raw)`. The docstring states the reason (phone normalization strips dots and lowercases, so package names that differ only in dot positions collide), and that the SMS branch must not use this function. Both functions join `__all__`; the module docstring gains a paragraph for the notification rule.

### §1.3 The notification branch of `parse_sms_forwarder_payload` — `sms_models.py`

After the three drops, in this order:

```python
raw_sender = parsed_payload.from_value or parsed_payload.sender or parsed_payload.contact
if not parsed_payload.kind.strip() and is_android_package_name(raw_sender):
    _warn_package_sender_without_kind_once(raw_sender)
if kind is SmsForwarderKind.NOTIFICATION:
    sender_key = normalize_notification_sender(raw_sender)
else:
    sender_key = normalize_sms_sender(raw_sender)
if not sender_key:
    sender_key = "unknown"
```

`chat_id`, `sender_id`, `is_owner` and the dedup key are built from `sender_key` exactly as today. `normalize_sms_sender`, `normalize_phone_identifier`, `parse_owner_numbers` and `parse_phone_owner_numbers` do not change. The docstring of `parse_sms_forwarder_payload` describes the branch: a notification whose sender has the package-name shape keeps the raw string; every other message keeps the phone normalization.

**Why the raw string and not a normalized package name:** Android package names are case-sensitive in practice and the decision says 保留点与大小写; nothing on this side may rewrite what the phone sent. Whether a package name's case is significant on the platform was not verified, and the outcome does not depend on it. **Why the fallback chain stays `from or sender or contact`:** the decision changes the notification branch only; the existing alias cases pin the chain.

### §1.4 The once-per-process WARNING — `sms_models.py`

A module-level flag `_PACKAGE_SENDER_WITHOUT_KIND_WARNED: bool = False` next to `_DEDUP_WINDOW`, and a private function `_warn_package_sender_without_kind_once(raw_sender: str) -> None` that returns at once when the flag is set, sets it, and writes one WARNING at the message's source: `SmsForwarder 转发模板未携带 kind——请补上，否则仅点位置不同的包名通知会共用会话（本条已按短信归一处理）: from={!r}`. The condition is the decision's: `kind` missing or blank, and the **raw** sender — before any normalization — of the package-name shape. The message is handled as an SMS exactly as today; the WARNING is the only difference. The check comes after the three drops: a message that is dropped — an empty body, an unknown `kind` — is never reported; only one that passes the three drops is. A duplicate absorbed later by the dedup window, or a message whose routing then fails, has already been reported. `reset_sms_forwarder_state()` also resets the flag, and its docstring says so; the test fixture that calls it before every case keeps the cases independent.

**Why the shape is judged on the raw string:** after the phone normalization there is no dot left to see. **Why a kind present as `sms` does not warn:** the decision names the missing `kind`; a template that writes `kind` for every message has made its choice explicit. **What else fires it:** an SMS without `kind` from a contact whose name is a dotted ASCII name of two segments or more (`John.Smith`) — the same shape, indistinguishable; one line per process.

### §1.5 Documents — `docs/backend/channels.md`

Read each whole paragraph before editing it (LEDGER 15.3–15.4).

1. The module table's row for `phone_numbers.py` (11): the description and the function list gain the two functions.
2. The field table: the `from` row says that a notification's package-name-shaped sender is taken as the raw string (dots and case kept); the `kind` row says that **the forwarding template for App notifications must carry `kind`** — a notification without it is handled as an SMS, its sender loses its dots, and package names that differ only in dot positions share one session; the process warns once.
3. "归一与来源语义（锁定决策）", the session-key bullet: the sentence that records the collision as a locked decision is replaced by the rule — `kind=notification` and a package-name-shaped sender → the raw string, `com.example.app` → `sms:com.example.app`, `Com.Example.App` → `sms:Com.Example.App`; a number or a contact name in a notification keeps the phone normalization; a notification without `kind` takes the SMS rule.
4. The 来源分级 bullet gains one clause: a package-name key contains dots and every owner-list entry is normalized without them, so a notification's package-name sender never matches the owner list.
5. The dedup bullet gains one clause: the sender of a notification is its package name, so without `msgid` the same text from two apps is no longer absorbed across apps — with the same `msgid` it still is, since that key is the message number alone.
6. The test table's row for `test_phone_numbers.py` (2018) names the two new matrices.

### §1.6 The Live acceptance entry — LEDGER, at closing (main agent)

The closing ledger commit adds to §6 a subsection "Live 阶段验收清单（部署时逐条确认）" with one entry: confirm that the SmsForwarder forwarding template for App notifications carries `kind`; after deployment, the absence of the WARNING "SmsForwarder 转发模板未携带 kind" in the logs confirms it.

**Why there and not `docs/ACCEPTANCE_SOP.md`:** the decision says "Live 验收清单加一条" and names no file; no such list exists. The ledger is the single source of truth and §6 is its deployment ledger; the SOP file is the review procedure, a different activity. The main agent's own note of the second review pointed at the SOP file — a list that was never there.

### §1.7 Readings put before the user

The decision's words and the code differ, or the decision leaves something open, in five places — items 1, 2, 3, 5 and 6. Item 4 is not a reading: it restates a limitation the decision itself accepted, and is told to the user all the same because the user did not know whether the phone's templates carry `kind`. Each is put before the user when the slice closes; the default is the code as it stands.

1. The Live checklist entry lives in a new subsection of LEDGER §6 (§1.6); the decision says "Live 验收清单加一条" and names no file, and no such list existed.
2. The WARNING fires for any message without `kind` whose raw sender has the package-name shape — including an SMS from a dotted ASCII contact name on a template that carries no `kind` (§1.4); one line per process. And it comes after the three drops, so a dropped message is never reported.
3. Sessions that already exist under `sms:comexampleapp` stay; the router does not restore a session by key, and a mixed history cannot be split.
4. A limitation restated, not a reading. The fix holds only for a template that carries `kind`: a notification without it is still handled as an SMS, and package names that differ only in dot positions still share a session — accepted by the decision, which adds the three safeguards for exactly that.
5. 「键取原串」 is `raw.strip()`: the surrounding whitespace is removed, nothing else. What lets `" com.example.app "` be recognised at all; the docstring states it.
6. The owner list's normalization does not change; one outcome does. The list's entries are normalized without dots, so for an operator who wrote an app's package name into `SMS_FORWARDER_OWNER_NUMBERS`: a notification from that app that declares `kind`, with notifications enabled and a body, was `is_owner=True` before and is `False` now (S6); a kind-less notification from the same app is still `True`. The decision did not foresee a package name in the owner list, and its text does not say 「属主清单不变」 — that phrase was the first draft of this book (§7, round 1, finding 3).

---

## §2 Implementation checklist

### §2.1 `backend/src/packages/harness/channels/phone_numbers.py`

- §1.1 and §1.2: `_ANDROID_PACKAGE_SEGMENT_RE`, `is_android_package_name`, `normalize_notification_sender`; `__all__`; one paragraph in the module docstring.

### §2.2 `backend/src/packages/harness/channels/sms_forwarder/sms_models.py`

- §1.3 and §1.4: the import of the two functions; the flag; `_warn_package_sender_without_kind_once`; the branch in `parse_sms_forwarder_payload`; the reset in `reset_sms_forwarder_state`; the docstrings.

### §2.3 `backend/red_manifest.toml`

- One `[[probes]]` entry in the format of the two above it: `name = "notification-sender-normalize-removal"`, `symbol = "packages.harness.channels.phone_numbers:normalize_notification_sender"`, tests = the matrix of §3.2's P2 and the case S1.

### §2.4 Tests — §3. `backend/src/tests/unit/test_phone_numbers.py`, `test_sms_forwarder_models.py`, `test_sms_forwarder_runner.py`.

### §2.5 Documents — §1.5. The LEDGER entry (§1.6) is the main agent's, at closing.

---

## §3 Tests

### §3.1 Targeted command (the implementer runs this, `cd backend && pixi run lint` and `pixi run typecheck` — nothing else)

```bash
cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest \
  src/tests/unit/test_phone_numbers.py \
  src/tests/unit/test_sms_forwarder_models.py \
  src/tests/unit/test_sms_forwarder_runner.py \
  src/tests/unit/test_sms_forwarder_settings.py \
  src/tests/unit/test_sms_forwarder_adapter.py \
  src/tests/unit/test_channels_sms_forwarder_api.py \
  src/tests/unit/test_app_sms_forwarder_lifespan.py \
  src/tests/unit/test_channel_router_owner_flag.py -q --asyncio-mode=auto
```

Expected: exit 0, `139 passed` — the 104 that exist today and the 35 added (§0.2 counts the eight files).

### §3.2 Cases

Every case is `async def`, asserts machine values — never log text — and waits only through `wait_until` and `asyncio.wait_for` with the file's budget. Log records are observed through `capture_log_records()` and filtered by `record["level"].name == "WARNING"` and `record["function"] == "_warn_package_sender_without_kind_once"`; where a case proves that nothing is logged, the sink captures every level.

**`tests/unit/test_phone_numbers.py`** — two parametrized matrices, in the style of the two that exist:

| Case | Instances (raw → expected) |
|---|---|
| P1 `test_is_android_package_name_matrix` | `com.example.app` → True · `com.whatsapp` → True · `Com.Example.App` → True · `com.example_app` → True · ` com.example.app ` → True · `john.smith` → True (the shape alone — the reason a caller needs the `kind`) · `comexampleapp` → False (no dot — one segment) · `john` → False · `138.0013.8000` → False (a segment that starts with a digit) · `com.1example` → False · `com.example-app` → False · `com.example.` → False · `.com.example` → False · `com.example.app\n.evil` → False (a newline inside a segment: `$` also matches before a trailing newline, so this pins the whole-segment match) · `com\n.example` → False · `Jöhn.Smith` → False (a non-ASCII letter — the rule's letters are ASCII) · `""` → False |
| P2 `test_normalize_notification_sender_matrix` | `com.example.app` → `com.example.app` · `Com.Example.App` → `Com.Example.App` · ` com.whatsapp ` → `com.whatsapp` · `comexampleapp` → `comexampleapp` · `+86 138-0013-8000` → `13800138000` · `Alice Wang` → `alicewang` · `John.Smith` → `John.Smith` (package-name shape — raw) · `""` → `""` |

**`tests/unit/test_sms_forwarder_models.py`** — through `parse_sms_forwarder_payload` with notifications enabled and an empty owner list unless stated:

| Case | Arrangement and action | Expected |
|---|---|---|
| S1 `test_notifications_from_package_names_differing_in_dots_get_their_own_sessions` | two notifications, `from=com.example.app` and `from=com.exampleapp` | `sms:com.example.app` and `sms:com.exampleapp`; `sender_id` likewise |
| S2 `test_notification_package_name_keeps_its_case` | a notification from `Com.Example.App` | `chat_id == "sms:Com.Example.App"` |
| S3 `test_notification_from_a_number_or_a_contact_name_keeps_the_phone_normalization` | a notification from `+86 138-0013-8000`, then one from `Alice` | `sms:13800138000`, then `sms:alice` |
| S4 `test_sms_contact_name_with_dots_keeps_todays_normalization` | an SMS from `John.Smith`, then one from `JohnSmith` | `sms:johnsmith` for both |
| S5 `test_notifications_without_msgid_from_two_apps_are_not_deduped_together` | two notifications without `msgid`, the same text, the two package names | the two dedup keys differ |
| S6 `test_a_package_name_sender_is_never_an_owner` | the owner list parsed from `com.example.app, comexampleapp` — both entries normalize to `comexampleapp`; a notification from `com.example.app` | `is_owner is False` — the key keeps its dots, the list has none |
| S7 `test_a_missing_kind_with_a_package_name_sender_warns_once_per_process` | a sink for every level; a payload without `kind` from `com.example.app`, parsed three times, with `reset_sms_forwarder_state()` between the second and the third | every parse routes it as an SMS: `sms:comexampleapp`; after the second parse exactly one WARNING from `_warn_package_sender_without_kind_once`; after the reset and the third parse exactly two |
| S8 `test_no_warning_without_the_shape_or_with_a_kind` | a sink for every level; three parses: without `kind` from `+86 138-0013-8000`; without `kind` from `妈妈`; with `kind="sms"` from `com.example.app` | all three route; no record from `_warn_package_sender_without_kind_once` |
| S10 `test_a_blank_kind_with_a_package_name_sender_warns_once_per_process` | a sink for every level; a payload with `kind="   "` from `com.example.app` | routed as an SMS: `sms:comexampleapp`; exactly one record from `_warn_package_sender_without_kind_once` — a blank `kind` is a missing `kind` |

**`tests/unit/test_sms_forwarder_runner.py`**, class `TestRouting` or the class that holds `test_notifications_enabled_accepts_notification`:

| Case | Arrangement and action | Expected |
|---|---|---|
| S9 `test_notifications_from_two_apps_are_both_delivered` | the real `SmsForwarderWebhookRunner` through `_runner(notifications_enabled=True)` and a `RecordingRouter`; `run()` as a task; two submissions without `msgid`, the same text, `kind="notification"`, the two package names; `wait_until(len(router.received) == 2)`; the runner stopped in `finally` | both submissions return True; the two chat ids, in order, `sms:com.example.app` and `sms:com.exampleapp` |

The docstring of each new case states the property, conditions included; the coverage docstring at the top of each file gains the new cases.

### §3.3 Mutation matrix (one row per clause of §1; rows 1–14 and 20 written before the implementation, the others after a review; observed by the main agent with a local executor, then reverted)

Codes as in §3.2; "P1 (n)" is instance n of a matrix. The two existing cases named in row 14 are `test_extra_fields_ignored_and_sender_alias` and `test_owner_numbers_match_phone_and_contact_name`.

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | the shape needs at least two valid segments | `phone_numbers`: `is_android_package_name` always True | P1 (7–17); P2 (5, 6) — a number and a two-word contact name in a notification are kept raw; S3; S8 — a kind-less SMS from a number now warns |
| 2 | and accepts a package name | `phone_numbers`: `is_android_package_name` always False | P1 (1–6); P2 (1, 2, 3, 7); S1, S2, S5, S6, S7, S9, S10 — S6 because the phone normalization puts the package name on the owner list's key |
| 3 | at least two segments | `phone_numbers`: the count check changed to `>= 1` | P1 (7, 8); S3 — a one-segment contact name becomes package-shaped and keeps its case |
| 4 | each segment starts with a letter | `phone_numbers`: the segment rule changed to `^[A-Za-z0-9][A-Za-z0-9_]*$` | P1 (9, 10) |
| 5 | the raw string, stripped | `phone_numbers`: `normalize_notification_sender` returns `raw` instead of `raw.strip()` | P2 (3) |
| 6 | case preserved | `phone_numbers`: `normalize_notification_sender` returns `raw.strip().lower()` | P2 (2, 7); S2 |
| 7 | the SMS branch does not use the notification rule | `sms_models`: the notification normalization used for every kind | S4; S7, S10 — a kind-less or blank-kind package-shaped message would keep its dots instead of taking the SMS rule |
| 8 | the notification branch does | `sms_models`: the phone normalization used for every kind (the code before the change) | S1, S2, S5, S6, S9 |
| 9 | a kind-less package-shaped sender is reported | `sms_models`: the call of the WARNING removed | S7, S10 |
| 10 | once per process | `sms_models`: the flag never set | S7 — two records after the second parse |
| 11 | only for the package-name shape | `sms_models`: the shape condition removed from the WARNING | S8 — the kind-less SMS from the number warns |
| 12 | only when `kind` is missing | `sms_models`: the `kind` condition removed from the WARNING | S8 — the explicit SMS from the package name warns |
| 13 | and again after a reset | `sms_models`: the flag not reset by `reset_sms_forwarder_state` | S7, S10 — one record after the reset |
| 14 | the sender chain is `from or sender or contact` | `sms_models`: `raw_sender = parsed_payload.from_value` only | the two existing cases |
| 15 | a segment must match as a whole | `phone_numbers`: `fullmatch` replaced by `match` | P1 (14, 15) — a segment ending in a newline passes again |
| 16 | and every segment must | `phone_numbers`: `all` replaced by `any` | P1 (10–16) |
| 17 | the report is a WARNING | `sms_models`: the report written at INFO | S7, S10 — their sinks keep WARNING records only |
| 18 | the rule's letters are ASCII | `phone_numbers`: the segment rule widened to `^\w[\w]*$` | P1 (9, 10, 16) — a digit-led segment and a non-ASCII letter both pass |
| 19 | a blank `kind` is a missing `kind` | `sms_models`: `.strip()` removed from the `kind` condition of the WARNING | S10 |
| 20 | the decision, end to end | the probe of §0.2 on the implementation | the first three rows `sms:com.example.app`, `sms:com.exampleapp`, `sms:Com.Example.App`; the kind-less one `sms:comexampleapp` with one WARNING; the two dedup keys differ; the three SMS rows unchanged |

Row 20 is observed by the main agent with the probe, not by the unit executor.

### §3.4 Observed

Rows 1–19 were run by the main agent with a local executor (`.omo/handoff/t13/mutate.py`; not in the repository), the last time on the tree after the fixes of the two reviews: each row applied to one file with its anchor required to match exactly once, the eight test files run in a process group of their own without fail-fast under a limit, the file restored and its digest compared, the working tree's status compared before and after — `rows=19 rows_mismatched=0`, every row restored clean. The parametrized matrices were compared instance by instance, on the node ids pytest gives them (measured first with `--collect-only`: the raw strings, a newline escaped as `\n`, a non-ASCII letter as `\xf6`).

The sets in §3.3 are the observed ones. The list written before the implementation was narrower in five rows, each for a mechanism the first run showed: row 1 — with the shape always true, a number and a two-word contact name in a notification are kept raw too (P2 5, 6); row 2 — S6 goes red as well, because the phone normalization puts the package name on the owner list's key; row 3 — S3 goes red, because a one-segment contact name becomes package-shaped and keeps its case; row 6 — P2 7 as well, since `John.Smith` loses its case; row 7 — S7 goes red, because a kind-less package-shaped message would keep its dots instead of taking the SMS rule. The first run also raised a false alarm of the executor's own making — matrix codes compared by instance were reported a second time as unexpected failures — removed before the second run. The second review found the instance numbers of rows 15 and 16 off by one in the book: the executor compares by needles and could not see a wrong number, and the book had not been checked against `--collect-only` after the instances were added. The numbers were corrected, and the instance and the two rows added after that review — S10, rows 18 and 19 — were checked against `--collect-only` first; S10 went red in five more rows than expected on its first run (2, 7, 9, 13, 17), each for the mechanism that makes S7 red there, and was entered in their sets.

The probe (`.omo/handoff/t13/probe_sender.py`) on the delivered tree, against the nine rows of §0.2: `com.example.app` → `sms:com.example.app`; `com.exampleapp` → `sms:com.exampleapp`; `Com.Example.App` → `sms:Com.Example.App`; no `kind` → `sms:comexampleapp`, handled as an SMS as before; `John.Smith` and `JohnSmith` → `sms:johnsmith`; `+86 138-0013-8000` → `sms:13800138000`; the two apps' same text without `msgid` → two different dedup keys. The probe silences the logger, so the once-per-process WARNING is observed by S7, S8 and S10, not by it.

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 139 passed |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` (after the assertion baseline refresh) | exit 0 |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | clean |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0; the `harness/channels` group ≥ 80 % |
| Red probe | `cd backend && pixi run red-probe --symbol packages.harness.channels.phone_numbers:normalize_notification_sender` | RED through assertion failures, no collection error |
| Mutations | §3.3 | every row red for the stated reason |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice sms-forwarder-notification-key` | 8/8 PASS on the final tree |

Acceptance narrative for the LEDGER: "An App notification forwarded by SmsForwarder now gets a session of its own: when the message declares `kind=notification` and its sender has the shape of an Android package name, the sender is the key exactly as the phone sent it — `com.example.app` and `com.exampleapp` are two sessions, `Com.Example.App` keeps its case — and, without `msgid`, the same text from two apps is no longer deduplicated across them. SMS messages, numbers and contact names keep today's normalization. A message without `kind` whose sender has that shape is still handled as an SMS, and the process warns once that the forwarding template must carry `kind`; the channel document says the same, and the Live acceptance checklist asks for it to be confirmed at deployment."

---

## §5 Risks and mitigations

1. **A template that carries no `kind`.** Its notifications are still handled as SMS senders and package names that differ only in dot positions still share a session — the decision accepts this and adds the WARNING, the document and the Live entry. The ledger keeps the row's status honest about the condition (§1.6, at closing).
2. **The WARNING also fires for an SMS from a dotted ASCII contact name on a template without `kind`.** The shape cannot tell the two apart — the reason 甲 was rejected. One line per process.
3. **A notification whose sender is a dotted contact name would keep its dots.** An App notification's sender is the app's package name; the case is not reachable from the SmsForwarder notification template.
4. **Sessions that already exist under `sms:comexampleapp`** keep their mixed history; nothing is migrated, by the second review's conclusion.
5. **`chat_id` has no length cap while the column is 255.** Unrelated to this slice; recorded in §0.3.
6. **Whether package names are case-sensitive on the platform was not verified.** The key keeps whatever came; the outcome does not depend on the answer.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new test is `async def`; no sleep; every wait bounded.
- **1.5 / 15.x**: Google-style Chinese docstrings; no metadata in comments (no date, no slice or ledger identifier such as T13, no review reference); read the whole docstring or comment block before editing it; no mechanical replacement.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `gates`, `red-probe`, `docs-truth`, or any gate other than the named commands — the main agent does that.
- Do **not** create any file.
- **Whitelist (edit only these)**: `backend/src/packages/harness/channels/phone_numbers.py`, `backend/src/packages/harness/channels/sms_forwarder/sms_models.py`, `backend/red_manifest.toml` (the one probe entry), `backend/src/tests/unit/test_phone_numbers.py`, `backend/src/tests/unit/test_sms_forwarder_models.py`, `backend/src/tests/unit/test_sms_forwarder_runner.py`, `docs/backend/channels.md`.
- **Out of scope**: `normalize_phone_identifier`, `normalize_whatsapp_wa_id`, `parse_phone_owner_numbers`, `parse_whatsapp_owner_numbers` and `_parse_owner_list`; everything under `channels/whatsapp/`; `sms_runner.py`, `sms_adapter.py`, `app/api/channels_sms_forwarder.py`, `app/main.py`; `docs/LEDGER.md`, `scripts/.assertion_baseline.json`, `frontend/`.

---

## §7 Review record

### Main-agent review before Oracle

The delivery was read against this book before any gate was run: eleven cases added — 31 instances — inside the whitelist, no new file, `135 passed`, lint and typecheck clean. The implementer reported one point on which the book contradicted itself, and it was right.

| # | Finding | Resolution |
|---|---|---|
| 1 | The matrices marked `com.exampleapp` as not package-shaped, with the note "no dot". The string has a dot and splits into two valid segments — the same shape as `com.whatsapp`, which the same matrix marks True. Under §1.1's rule it is package-shaped, so a notification from it keeps the raw string: `sms:com.exampleapp`, not `sms:comexampleapp`. No function could have satisfied both `com.whatsapp → True` and `com.exampleapp → False`; the book's own rows 2 and 3 already pointed at a dotless input. Both readings end the collision — `sms:com.example.app` is either way distinct from the twin — but the book's was false about the shape. | The implementer kept every case name and arrangement and changed the two matrix inputs to a genuinely dotless `comexampleapp` (P1, P2) and the expectations of S1 and S9 to `sms:com.exampleapp`; the book follows, §3.2 and row 20. The main agent had written the expected values without running the rule on them. |

### Oracle reviews

#### Round 1 — FAIL: P0 0, P1 0, P2 3, P3 7 (the report is kept verbatim in `.omo/handoff/t13/oracle-round-1.md`)

The reviewer ran the targeted command (135 passed), lint and typecheck, the three WhatsApp test files (93 passed), the red probe, the main agent's probe, all fourteen rows of the matrix, and probes of its own: a walk of 960 combinations of kind, sender, sender field, the notifications flag and an empty body with zero violations of the rule; an AST comparison of the sixteen existing functions and classes of the two modules between the two commits with zero changes; the owner list sampled twenty thousand times without one entry containing a dot; the real runner delivering two apps' same text twice. What held: the rule, the WARNING (once per process, on the raw string, rearmed only by the reset that no production code calls), the owner-list and dedup claims, every new case failing for its stated reason, no assertion weakened.

| # | Sev | Finding | Fix |
|---|---|---|---|
| 1 | P2 | `$` also matches before a trailing newline, so with `match` a segment ending in `\n` passed as valid and a line break could enter the session key. The book had prescribed the pattern; the main agent's brief to the implementer spelled out `match`. | `fullmatch`; the two inputs `com.example.app\n.evil` and `com\n.example` join P1 as False; §1.1 says why; rows 15, 16 and 18 pin the rule. |
| 2 | P2 | The book's anchor for the `from` row was off by one (1491, not 1492). | Corrected in §0.2. |
| 3 | P2 | 「the owner list and its matching do not change」 misled: a package name written into the owner list matched its app's notifications before and does not now. | Summary item 7 reworded; reading 6 of §1.7; the PR body and the ledger record follow at closing. No code change. |
| 4 | P3 | S1's docstring claimed the case was preserved; S1 asserts lowercase inputs only. | The clause dropped — the case is S2's. |
| 5 | P3 | The fixture's docstring named only the dedup window. | It names both. |
| 6 | P3 | 「不同 App 的同文通知不再互相吸收」 holds only without `msgid`. | Scoped in `channels.md` and §1.5. |
| 7 | P3 | The book said three readings, the drafts four, and two more were in neither list; a fifth surfaced in this round. | One list, §1.7 — of six at this round, of five readings and one limitation after the second. |
| 8 | P3 | `from_value` was documented as a phone number or a contact name. | The package name added, in the docstring and the field's description. |
| 9 | P3 | The WARNING's 「否则 App 通知之间共用会话」 over-generalised. | 「否则仅点位置不同的包名通知会共用会话」; no case asserts the text. |
| 10 | P3 | No row for "every segment" or for the WARNING's level. | Rows 16 and 17. |

After the fixes: `137 passed` three times in a row, lint and typecheck clean, rows 1–17 all red for their stated reasons.

#### Round 2 — PASS: P0 0, P1 0, P2 3, P3 10 (the report is kept verbatim in `.omo/handoff/t13/oracle-round-2.md`)

The scope was the delta `4dd7f7c..bc22ad6`. The reviewer ran the targeted command (137 passed, three times), lint and typecheck, the three WhatsApp test files (105 passed), the red probe, the main agent's probe, all seventeen rows of the matrix, round 1's own probes on the new tree, and new ones: a differential of the new tree against `31d9fc2` — both imported side by side from `git archive`, 106,450 parses over kinds, sender fields, the notifications flag, a body, `msgid`, fourteen owner lists and 946 senders — whose 2,469 key differences all fall in the class "notification, enabled, a body, a raw sender of the package-name shape", with none on the 61,632 SMS-path parses or on any non-package notification, 4,932 warnings in the new tree against none in the old, and identical exceptions; and a walk of every code point in nine placements (524,321 checks), 200,000 fuzzed strings and all strings of length four or less over seven symbols, with no non-whitespace code point judged package-shaped and every package-shaped key matching `[A-Za-z0-9_.]+`. All ten findings of round 1 held in code and tests; the record around them was wrong in three places.

| # | Sev | Finding | Fix |
|---|---|---|---|
| 11 | P2 | The instance numbers of rows 15 and 16 were off by one — the executor compares by needles and could not see it. | Rows 15 and 16 corrected; the instance and the two rows added after this review were checked against `--collect-only` first (§3.4). |
| 12 | P2 | 「the first way a control character could」 was false: NUL, ESC and DEL already reached `sms:` keys through the phone normalization, on the tree before the slice as on it. The sentence had been copied from round 1's report without being checked. | §1.1 and the table above say what is true: the first way a line break could. |
| 13 | P2 | §7's pointer to the probe row named the row that is now the whole-segment mutation. | It points at row 20. |
| 14 | P3 | 「as this book had prescribed」: the book named the pattern; the main agent's brief to the implementer spelled out `match`. | Reworded in §1.1 and above. |
| 15 | P3 | 「only one that is routed」 was false on two edges — a duplicate absorbed later by the dedup window, a message whose routing then fails. | 「only one that passes the three drops」, with the two edges named. |
| 16 | P3 | The matrix header's 「written before the implementation」 was false for rows 15–17. | Scoped to rows 1–14 and 20. |
| 17 | P3 | Reading 4 restated the decision and was not a reading. | Five readings and one limitation restated, §1.7. |
| 18 | P3 | `channels.md` kept 「点被剥离、包名之间共用会话」, the over-generalisation round 1 had removed from the log line. | 「仅点位置或大小写不同的包名共用会话」. |
| 19 | P3 | Reading 6 lacked the qualifier 「notifications that declare `kind`」, and attributed 「属主清单不变」 to the decision, whose text does not say it. | Both corrected, §1.7. |
| 20 | P3 | The closing draft (untracked) still carried the old log line, the unscoped dedup sentence and a description of the shape function without the whole-segment rule. | Corrected before the ledger entry. |
| 21 | P3 | P1's docstring did not state the whole-segment condition its new instances pin. | It states both conditions. |
| 22 | P3, optional | Two clauses of the decision were unpinned: the ASCII letters of the rule (no instance with a non-ASCII letter — `^\w` passed all 137) and a blank `kind` being a missing one (S7 and S8 used `""` only). | Taken: P1 gains `Jöhn.Smith` → False; S10 parses a `kind="   "` payload; rows 18 and 19. Tests only — no production code changed after the PASS, so no third review was sent, on the precedent of the second review of the seekdb slice. |

Two things the reviewer put outside the delta and did not count, both present on the tree before the slice and reproduced by the main agent (`.omo/handoff/t13/probe_surrogate.py`, identical on `cad6e3a` and on this branch): a lone surrogate in the sender or the body makes `parse_sms_forwarder_payload` raise — `UnicodeEncodeError` without `msgid`, when the content key is encoded, `ValidationError` with one — so the parser's 「恒不抛」 does not hold on that input; and control characters reach `sms:` keys through the phone normalization, which the decision keeps. The first is registered as a debt row at closing; the second is an observation.

After the fixes: `139 passed` three times in a row, lint and typecheck clean, rows 1–19 all red for their stated reasons.
