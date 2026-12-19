# The channels' ten per-channel caps become configuration (audit S4-b)

## 0. Summary

Ten numbers are written into the channel code as constants: three webhook body caps (8 MiB and two of 64 KiB, in `app/api/inbound_body.py`), the SmsForwarder content-dedup window (120,000 ms), the WhatsApp Graph API request timeout (15 s), the Douyin page-evaluate character cap and timeout (262,144 and 15,000 ms), the Telegram Retry-After floor and ceiling (1 s and 30 s), and the GUI-WeChat title-mismatch disable threshold (3). The audit's S4 names them (verdicts `docs/plans/hardcoded-limits-verdicts.md:973`; the rows at `:317-318`, `:353-354`, `:368`, `:378`, `:391`, `:561-563`, `:583-585`). This slice, the second of five under S4, moves each into the channel's existing settings class — ten fields, six classes, no new class — with defaults equal to the current values, bounds where zero or a too-small value would break the channel, and the constants deleted. Behaviour does not change on the defaults.

## 1. Measured before the fix (main agent's probe and the exploration; tree `745e440`)

`probe_pre.py` (`/tmp/opencode/s4b-probe/probe_pre.log`); the pin sites by the exploration (`/tmp/opencode/s4b-probe/pins.md`).

**1.1 The six owner classes today.** None of the ten keys exists on any of them. `TelegramSettings` (`config/models.py:990`, `env_prefix="TELEGRAM_"` at `:1037-1042`; a cross-value validator `_verify_backoff_bounds` at `:1059-1075`); `QqChannelSettings` (`:1078`, `:1128-1133`; its `request_timeout_seconds` is `gt=0` at `:1126`); `DouyinChannelSettings` (`:1238`, `:1286-1291`); `SmsForwarderChannelSettings` (`:1331`, `:1383-1388`); `WhatsAppChannelSettings` (`:1391`, `:1452-1457`); `WechatGuiSettings` — in `channels/wechat_gui/wechat_gui_models.py:356`, not in `config/models.py` (`env_prefix="WECHAT_GUI_"` at `:402-407`; attached to `ChannelsSettings` at `config/models.py:1546-1547`).

**1.2 The ten constants and their readers.**

| # | constant | defined | read at |
|---|---|---|---|
| 1 | `QQ_MAX_BODY_BYTES` (8 MiB) | `app/api/inbound_body.py:50` (comment `:49`; `__all__` `:41`) | `app/api/channels_qq.py:143` (`limit=QQ_MAX_BODY_BYTES`); imported `:54`, re-exported `:63`, docstring `:23` |
| 2 | `SMS_FORWARDER_MAX_BODY_BYTES` (64 KiB) | `inbound_body.py:53` (`__all__` `:42`) | `app/api/channels_sms_forwarder.py:192`; imported `:55`, re-exported `:68`, docstring `:25` |
| 3 | `WHATSAPP_MAX_BODY_BYTES` (64 KiB) | `inbound_body.py:56` (`__all__` `:43`) | `app/api/channels_whatsapp.py:253`; imported `:66`, re-exported `:80`, docstrings `:12`, `:33` |
| 4 | `SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS` (120,000) | `channels/sms_forwarder/sms_models.py:68` (comment `:66-67`; `__all__` `:50`) | `sms_models.py:476`, inside `parse_sms_forwarder_payload` when `msgid` is missing (`:471-476`); the parsed model's `dedup_ttl_ms` at `:205-207`; the window's `remember` at `:253-266` (`expires_at` at `:266`), `contains` at `:248-250`; called from `sms_runner.py:152` and the direct path `sms_models.py:545`; the class docstring `:215` |
| 5 | `WHATSAPP_API_TIMEOUT_SECONDS` (15.0) | `channels/whatsapp/whatsapp_client.py:49` (comment `:48` — 「代码常量——本通道配置面只保留凭据 / 端点」; `__all__` `:46`) | the constructor default `:71`, stored `:88` (`httpx.Timeout`), used `:151` |
| 6 | `DOUYIN_MAX_CHARS` (262144) | `channels/douyin/douyin_client.py:47` (`__all__` `:41`) | `:186` — the `invoke` args of `_evaluate` (`:182-189`); not a constructor parameter |
| 7 | `DOUYIN_EVALUATE_TIMEOUT_MS` (15000) | `douyin_client.py:50` (`__all__` `:40`) | the constructor default `:86`, stored `:97`, used `:187` |
| 8 | `_RETRY_AFTER_MIN_SECONDS` (1.0) | `channels/telegram/tg_client.py:112` (comment `:111`; not in `__all__`) | the clamp at `:604` in `_retry_after_seconds` (`:580-604`); the retry `:527-534` |
| 9 | `_RETRY_AFTER_MAX_SECONDS` (30.0) | `tg_client.py:115` (comment `:114`) | the same clamp `:604` |
| 10 | `_TITLE_MISMATCH_DISABLE_AFTER` (3) | `channels/wechat_gui/wechat_gui_runner.py:72` (comment `:71` — 「模块常量——不引入新 env 键」) | `:179` (`disabled_targets`), `:267-268` (the skip gate), `:381` (the warning); docstring `:28` |

**1.3 The paths the values take today.** The three endpoints already hold the settings object — `channels_qq.py:136-146` resolves `request.app.state.settings` and reads `settings.channels.qq`; `channels_sms_forwarder.py:184-195` the same for its section; `channels_whatsapp.py:248-255` with `_resolve_settings` at `:106-117` — and then pass the constant to the shared bounded reader (`inbound_body.py:59-126`; the declared-length check `:59-70`, the accumulation `:111-112`). The bounded read of WhatsApp (`:251-255`) precedes the signature verification (`:256-264`). The constructors: `WhatsAppCloudClient` takes `request_timeout_seconds: float = WHATSAPP_API_TIMEOUT_SECONDS` and `app/main.py:957-963` does not pass it; `DouyinWebClient` takes `evaluate_timeout_ms: int = DOUYIN_EVALUATE_TIMEOUT_MS` and `main.py:1135-1138` does not pass it, and has no parameter for the character cap; `TelegramClient` (`tg_client.py:174-182`) has no retry-after parameter and `main.py:882-887` passes none; `WechatGuiChannelRunner` (`wechat_gui_runner.py:82-98`) has no threshold parameter and `main.py:1223-1235` passes none; `parse_sms_forwarder_payload` takes `notifications_enabled` and `owner_numbers` as plain arguments and reads the window from the module — no constructor carries it.

**1.4 The wire contract the Douyin knobs feed.** The evaluate tool's argument model (`packages/harness/tools/browser_models.py:511-519`) bounds `max_chars` to 1024–1,048,576 and `timeout_ms` to 100–120,000; the Douyin client forwards its two numbers into it without a check of its own.

**1.5 The registration surfaces.** The test environment's override blocks in `backend/src/conftest.py`: `TELEGRAM_` `:189-203`, `QQ_` `:205-220`, `DOUYIN_` `:243-253`, `WECHAT_GUI_` `:255-270` (`:270` already sets the sibling `WECHAT_GUI_TITLE_MISMATCH_ACTION`), `SMS_FORWARDER_` `:272-280`, `WHATSAPP_` `:282-294`. The generator's `_ENV_SECTIONS` (`scripts/generate_examples_env.py:69`, the six entries `:78-84`) and the wizard's step rows (`config/wizard_generators.py:67-73`) already cover the six prefixes — the classes exist; only their output changes. None of the ten env names stands anywhere under `backend/src`.

**1.6 The tests that pin the numbers.** The caps: `test_channels_qq_api.py:26` (import), `:315-336`, `:338-362`, `:364-384`; `test_channels_sms_forwarder_api.py:20`, `:404-416`, `:493-519` (the class docstring `:471` says 「64 KiB」); `test_channels_whatsapp_api.py:22`, `:473-485`, `:487-500`, `:559-584`; and the structure guard `test_inbound_body_structure.py:147-173`, which requires the three endpoints to call the shared reader. The window: `test_sms_forwarder_models.py:24`, `:111`; `test_sms_forwarder_runner.py:20`, `:188`. The Douyin knobs: `test_douyin_client.py:20-21`, `:53-68` (asserts the two invoke arguments against the constants), and constructions without the parameter at `:32`, `:37`, `:46`, `:59`, `:75`, `:86`, `:96`, `:107`, `:118`, `:124`; `test_douyin_runner.py:54`, `:235`. The Telegram clamp: `test_tg_client.py:590-605`, `:607-620` (120 → 30.0), `:622-635` (0.2 → 1.0), `:637-654`, `:656-669`, every client built by the file's helper without a bound. The threshold: `test_wechat_gui_runner.py:200-213`, `:216-233`, `:236-252`, `:255-282`, all through the helper at `:40-61`. The WhatsApp timeout: no test names it; `test_whatsapp_adapter.py:78-84` constructs the client without it.

**1.7 The documents.** `docs/backend/channels.md`: the Telegram sentences at `:456` and `:470` (「1..30 秒」); the three caps in one sentence at `:551-554`; the GUI-WeChat threshold at `:1310` (「连续 3 轮」); the SmsForwarder flow line `:1439` and table row `:1567` (「64 KiB」); the content window `:1538` (「120 秒」); the WhatsApp flow lines `:1659-1660` and table row `:1711` (「64 KiB」). No sentence of `channels.md` states the WhatsApp request timeout, the Douyin character cap or the Douyin evaluate timeout — `docs/backend/tools-browser.md:62` states the last two as the evaluate tool's own defaults, a different surface. The same digits for other mechanisms — the request timeouts of QQ, WeCom and GUI-WeChat, the common attachment cap, the WeCom heartbeat — are not this slice's.

**1.8 Zero, today.** A cap of 0 refuses every request (`_declared_length_exceeds`, `inbound_body.py:59-70`) — for WhatsApp before the signature is checked. A window of 0 never absorbs a duplicate (`expires_at = now + max(0, 0)` at `sms_models.py:266`; `contains` treats `now_ms >= expires_at` as expired, `:248-250`). A timeout of 0.0 fails every Graph API call. The Douyin numbers have no check of their own; the wire model would refuse them at the sidecar. A Retry-After floor of 0 removes the floor; a ceiling of 0 with the floor at 1.0 inverts the clamp — every limited retry would fire at once. A threshold of 0 skips every target from the first poll — the channel goes dark.

## 2. Design

**2.1 Ten fields in six existing classes.**

| field | env key | default | bound |
|---|---|---|---|
| `QqChannelSettings.max_body_bytes` | `QQ_MAX_BODY_BYTES` | 8,388,608 | `ge=1` |
| `SmsForwarderChannelSettings.max_body_bytes` | `SMS_FORWARDER_MAX_BODY_BYTES` | 65,536 | `ge=1` |
| `SmsForwarderChannelSettings.content_dedup_window_ms` | `SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS` | 120,000 | `ge=0` — 0 does no content dedup: a payload without `msgid` is routed again on a resend |
| `WhatsAppChannelSettings.max_body_bytes` | `WHATSAPP_MAX_BODY_BYTES` | 65,536 | `ge=1` |
| `WhatsAppChannelSettings.request_timeout_seconds` | `WHATSAPP_REQUEST_TIMEOUT_SECONDS` | 15.0 | `gt=0`, as the sibling classes' request timeouts |
| `DouyinChannelSettings.evaluate_max_chars` | `DOUYIN_EVALUATE_MAX_CHARS` | 262,144 | `ge=1024`, `le=1048576` — the wire contract's bounds (§1.4) |
| `DouyinChannelSettings.evaluate_timeout_ms` | `DOUYIN_EVALUATE_TIMEOUT_MS` | 15,000 | `ge=100`, `le=120000` — the wire contract's bounds |
| `TelegramSettings.retry_after_min_seconds` | `TELEGRAM_RETRY_AFTER_MIN_SECONDS` | 1.0 | `gt=0` |
| `TelegramSettings.retry_after_max_seconds` | `TELEGRAM_RETRY_AFTER_MAX_SECONDS` | 30.0 | `gt=0` |
| `WechatGuiSettings.title_mismatch_disable_after` | `WECHAT_GUI_TITLE_MISMATCH_DISABLE_AFTER` | 3 | `ge=1` |

**2.2 Two checks on the classes.** `TelegramSettings` refuses a floor above its ceiling, naming both keys — the shape of `_verify_backoff_bounds` beside it. The Douyin bounds equal the wire model's; a case asserts the equality from the two models' metadata, so the two cannot drift apart silently.

**2.3 The readers take the values; the constants go.** The three endpoints pass the cap from the settings object they already hold (`channels_qq.py:143`, `channels_sms_forwarder.py:192`, `channels_whatsapp.py:253`), still through the shared bounded reader. `parse_sms_forwarder_payload` gains a required `content_dedup_window_ms` and both callers pass it — the runner from a new required constructor keyword, the direct path from the endpoint's settings. `WhatsAppCloudClient`'s `request_timeout_seconds` loses its default; `DouyinWebClient` gains a required `evaluate_max_chars` and its `evaluate_timeout_ms` loses its default; `TelegramClient` gains two required keywords and its clamp reads them; `WechatGuiChannelRunner` gains a required `title_mismatch_disable_after` and its three readers read the attribute. `app/main.py` passes each from its section at the five construction sites. The ten constants are deleted with their `__all__` entries and re-exports; the comments that called them constants go with them.

**2.4 The registration.** Ten overrides in the six existing blocks of `backend/src/conftest.py`; the template and the generated rows regenerate — no new section, no new wizard row.

**2.5 The documents.** `channels.md`: each sentence of §1.7 names the key beside the default; the source docstrings that called a number a constant say the key instead.

**2.6 What does not change.** The shared bounded reader and the structure guard. The evaluate tool's own defaults and bounds (`tools-browser.md:62`, `browser_models.py:511-519`). The retry count. `ChannelCommonSettings`. The frontend. The compose files.

## 3. Whitelist

**Source.** `backend/src/packages/harness/config/models.py`; `backend/src/packages/harness/channels/wechat_gui/wechat_gui_models.py`; `backend/src/app/api/inbound_body.py`; `backend/src/app/api/channels_qq.py`; `backend/src/app/api/channels_sms_forwarder.py`; `backend/src/app/api/channels_whatsapp.py`; `channels/sms_forwarder/sms_models.py`; `channels/sms_forwarder/sms_runner.py`; `channels/whatsapp/whatsapp_client.py`; `channels/douyin/douyin_client.py`; `channels/telegram/tg_client.py`; `channels/wechat_gui/wechat_gui_runner.py`; `backend/src/app/main.py`; `backend/src/conftest.py`.

**Generated, never hand-edited.** `backend/.env.example`; the generated table of `docs/backend/config.md`.

**Documents.** `docs/backend/channels.md`.

**Tests.** The files of §1.6; `test_channels_settings.py`; `test_whatsapp_adapter.py`; `test_app_channels_lifespan.py`; `test_app_douyin_channels_lifespan.py`; `test_app_wecom_channels_lifespan.py`; `test_wechat_gui_models.py`; and test files whose fakes or direct constructions need a cap.

**Not allowed.** `ChannelCommonSettings`. The browser evaluate tool's models. `inbound_body.py`'s reader beyond its docstrings. `tools-browser.md`. The frontend. Any baseline. Git.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- The ten defaults as §2.1 lists them; each reads its env key.
- The bounds refuse: 0 on each cap, the threshold and the two Telegram keys; 0.0 on the WhatsApp timeout; 1023 and 1,048,577 on the Douyin character cap; 99 and 120,001 on the Douyin timeout. The content window accepts 0.
- `TelegramSettings(retry_after_min_seconds=31.0)` is refused with the ceiling at its default; `30.0` with `30.0` is accepted.
- A cap of 4096 on the QQ endpoint: a body of 4096 bytes is accepted and one of 4097 is refused before the stream is read.
- A content window of 0: the same payload without `msgid` is routed twice.

**4.2 Cases.** Each asserts structure and machine values; no test name or docstring carries a slice identifier or a case code; a number that appears verbatim in the implementation is not asserted as a literal inside an `assert` unless it is the default the case exists for.

*D — the settings, in `test_channels_settings.py`*

| id | case | what it pins |
|---|---|---|
| D1 | `test_the_ten_channel_caps_defaults_and_env` | the ten defaults with the overrides removed; each reads its env key; the bounds of §4.1 |
| D2 | `test_the_douyin_evaluate_bounds_equal_the_wire_contract` | the two Douyin bounds equal the evaluate model's, read from the two models' metadata |
| D3 | `test_telegram_retry_after_floor_above_ceiling_is_refused` | the floor above the ceiling refused, both keys in the message; equal values accepted |
| D4 | `test_the_ten_channel_caps_are_registered_and_claimed` | the template and the generated rows carry the ten keys with their defaults |

*W — the wiring*

| id | case | file | what it pins |
|---|---|---|---|
| W1 | `test_the_qq_webhook_cap_comes_from_settings` | `test_channels_qq_api.py` | a cap of 4096: 4096 accepted, 4097 refused |
| W2 | `test_the_sms_forwarder_webhook_cap_comes_from_settings` | `test_channels_sms_forwarder_api.py` | the same for SmsForwarder |
| W3 | `test_the_whatsapp_webhook_cap_comes_from_settings` | `test_channels_whatsapp_api.py` | the same for WhatsApp |
| W4 | `test_the_content_dedup_window_comes_from_settings` | `test_sms_forwarder_runner.py` | a window of 0 routes the duplicate twice; a wide window absorbs it once |
| W5 | `test_the_content_dedup_window_comes_from_settings_on_the_direct_path` | `test_sms_forwarder_models.py` | the same through the harness's direct function |
| W6 | `test_the_direct_path_takes_the_content_window_from_settings` | `test_channels_sms_forwarder_api.py` | the same through the endpoint's direct path, no runner mounted — added by the main agent on `35de7c0` (§6) |
| W7 | `test_the_whatsapp_client_carries_the_configured_request_timeout` | `test_whatsapp_adapter.py` | the client's timeout equals the configured one |
| W8 | `test_the_douyin_client_passes_the_configured_evaluate_limits` | `test_douyin_client.py` | the invoke arguments carry the configured cap and timeout |
| W9 | `test_retry_after_clamps_to_configured_bounds` | `test_tg_client.py` | a floor of 2.0 and a ceiling of 5.0: 1 → 2.0, 120 → 5.0 |
| W10 | `test_the_wechat_gui_runner_disables_after_the_configured_streak` | `test_wechat_gui_runner.py` | a threshold of 2 disables the target after two mismatches |
| W11 | `test_the_startup_passes_the_channel_caps_to_every_consumer` | `test_app_channels_lifespan.py` | through startup with distinctive values: the clients and runners carry them — for Telegram, the values a stand-in client recorded |

*P — the existing pins, re-pointed*: P1 `test_sms_payload_routes_with_normalized_chat_key` (the parsed window at a configured 55,555); P2 `test_content_dedup_within_window_then_expires` (the expiry at a configured 90,000 ms); P3 `test_fetch_snapshot_passes_script_and_limits` (the two invoke arguments at configured limits); the Telegram clamp cases build their client with the default bounds explicitly; the GUI threshold cases through their helper; no test imports one of the ten constants.

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices. The table is the measured one (§6). The first draft gave the startup case to rows it cannot reach — for Telegram that case asserts the values a stand-in recorded, not the real client's — and gave the default row the registration case, which compares the static generated files; and it had no row for the endpoint's direct path, which no case reached before `35de7c0`.

| # | mutation | must turn red |
|---|---|---|
| 1 | the QQ endpoint passes a literal cap again | W1 |
| 2 | the SmsForwarder endpoint passes a literal cap again | W2 |
| 3 | the WhatsApp endpoint passes a literal cap again | W3 |
| 4 | the SmsForwarder endpoint passes a literal window into its direct path again | W6 |
| 5 | the parser ignores its window argument | W4, W5, W6, P1, P2 |
| 6 | the WhatsApp client ignores its timeout argument | W7, W11 |
| 7 | the Douyin client ignores its character cap | W8, P3 |
| 8 | the Douyin client ignores its timeout argument | W8, P3 |
| 9 | the Telegram client ignores its floor argument | W9 |
| 10 | the Telegram clamp reads a literal floor | W9 |
| 11 | the GUI runner ignores its threshold argument | W10, W11 |
| 12 | the startup passes a literal for the Douyin character cap | W11 |
| 13 | the startup passes a literal for the GUI threshold | W11 |
| 14 | the SMS runner ignores its window argument | W4, W11, P2 |
| 15 | the Telegram cross-value check is removed | D3 |
| 16 | a Douyin bound is moved off the wire's | D2 |
| 17 | a default is changed on a class | D1 |
| 18 | the startup passes a literal for the Telegram floor | W11 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The LLM retry keys, the usage budget, rhythm, reminders, voice, look_at** — the other three sub-slices of S4.
- **A per-channel retry count for Telegram.** One retry stays.
- **The evaluate tool's defaults.** The Douyin channel's two keys feed the tool; the tool's own defaults belong to the browser sidecar's contract.

## 6. Record of the work and the review rounds

**Status.** Delivered on `3002303`; the endpoint's direct path pinned on `35de7c0`; the matrix measured; the first round's two findings corrected on `88c9691`; the second round's two corrected on `9c88989` and in this book; the third round's two corrected in this book; the fourth round's one corrected in this book; the fifth round passed on `fa9472d`, its three findings corrected in this book. Measured before the fix on `745e440` (`/tmp/opencode/s4b-probe/probe_pre.log`).

**The delivery.** The implementer (category deep; dispatched at 14:41, its report exported at 15:14) left the tree uncommitted — thirty-two files, 1091 insertions and 197 deletions by the main agent's `git diff --stat` at the time, not kept as a log: the committed tree differs from it by the main agent's one docstring sentence and the baseline file (33 files, 1123 and 228) — with a report that declares every assertion it changed. Its report is kept as exported from the last message of its session in `.omo/handoff/s4b/impl-report.md` (109 lines; a reasoning block of eleven lines stands above the report, which begins at its line 13; the hundred-and-fortieth message holds the first version). The export holds no acknowledgement of a refused call: nothing was blocked this time and nothing was worked around. The main agent's probe, run by the implementer, stopped at a tuple the main agent had written without its comma; the implementer left it alone and said so.

**The intake**, on the working tree before the commit. The probe (`/tmp/opencode/s4b-probe/probe_post.log`, its comma restored): ten fields with the defaults and bounds of §2.1; eleven refusals — 0 on each cap, on the threshold and on the two Telegram keys; 0.0 on the WhatsApp timeout; 1023 and 1048577 on the Douyin cap; 99 and 120001 on its timeout; the window of 0 accepted; a floor of 31.0 above the ceiling of 30.0 refused, 30.0 with 30.0 accepted; the two Douyin bounds equal to the wire model's; the keys read from the environment with distinctive values; thirteen old names looked up on nine modules, none standing; seven parameters required; the seven passes in `app/main.py`; the three endpoints passing their caps; ten keys in the template, ten overrides in `conftest.py`, ten keys in `config.md`. The source diffs read against §2: the six classes, the validator beside `_verify_backoff_bounds`, the three endpoints still through the shared reader, the parser and its two callers, the four constructors, the clamp, the three readers of the threshold, the seven passes; the GUI runner's guard of its threshold matches the three guards its constructor already kept. The tests: no slice identifier or case code; six annotations added — three on the settings file's tables, three on helper defaults — and one `sleep(0)` yield in a fake. `channels.md`: the nine places of §1.7 name the key beside the default, and a sweep for the ten numbers finds no line that states one without a key.

**Two corrections by the main agent.** (1) Before the commit: one sentence of `inbound_body.py`'s module docstring still named the outbound attachment cap by a bare number; it names `CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES` now. (2) After it: the SmsForwarder endpoint passes the content window into its direct path (`channels_sms_forwarder.py:212`), and no case went through that path — the direct-path case of §4.2 calls the harness function itself. On `35de7c0` a case sends two identical payloads without `msgid` through the endpoint with no runner mounted: a window of 0 routes both, a wide window routes one.

**Where the delivered code stands**, on `35de7c0`: `config/models.py` — `TelegramSettings`' two fields at `:1037-1046` and its validator at `:1091-1109`; `QqChannelSettings.max_body_bytes` at `:1164-1168`; `DouyinChannelSettings`'s two at `:1330-1341`; `SmsForwarderChannelSettings`'s two at `:1446-1455`; `WhatsAppChannelSettings`'s two at `:1530-1537`; `wechat_gui_models.py:404-408`. `app/api/channels_qq.py:141`; `channels_sms_forwarder.py:190` and `:212`; `channels_whatsapp.py:248`; `sms_models.py:476`; `sms_runner.py:86`; `whatsapp_client.py:87`; `douyin_client.py:93`, `:183`, `:184`; `tg_client.py:214`, `:608`; `wechat_gui_runner.py:140`; `app/main.py:887`, `:888`, `:940`, `:966`, `:1142`, `:1143`, `:1239`. The registration: `conftest.py:218`, `:287`, `:288`, `:303`, `:304`, `:255`, `:256`, `:200`, `:201`, `:276`; the template's ten keys at `:302`, `:428`, `:431`, `:461`, `:464`, `:362`, `:365`, `:275`, `:278`, `:410`.

**The cases.** Fifteen new: `test_channels_settings.py:243` (D1), `:293` (D2), `:305` (D3), `:318` (D4); `test_channels_qq_api.py:413` (W1); `test_channels_sms_forwarder_api.py:525` (W2), `:573` (W6); `test_channels_whatsapp_api.py:589` (W3); `test_sms_forwarder_runner.py:393` (W4); `test_sms_forwarder_models.py:627` (W5); `test_whatsapp_adapter.py:92` (W7); `test_douyin_client.py:87` (W8); `test_tg_client.py:644` (W9, delivered under a shorter name than §4.2 first gave); `test_wechat_gui_runner.py:287` (W10); `test_app_channels_lifespan.py:727` (W11, in `TestChannelCapsWiring` at `:726`). Three re-pointed: `test_sms_forwarder_models.py:94` (P1), `test_sms_forwarder_runner.py:182` (P2), `test_douyin_client.py:69` (P3). On `88c9691` the first round's correction moved the Telegram client's lines by one — the attribute at `tg_client.py:215`, the clamp at `:609` — and its three descriptions of the clamp say the default (`:34`, `:67`, `:507`): the module docstring names both keys, the send method's docstring points to them, the table cell says the default alone; `inbound_body.py:20` names the sibling caps by their default alone.

**Verified.** On the tree of `3002303` (`/tmp/opencode/s4b-probe/gatesC/`, its thirteen exit codes in `gatesC/rc.log`, every one 0): `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`; the fifteen changed test files and four neighbours — 344 passed; the whole suite with coverage — 4584 passed, 24 groups (main: 4570); the todo freeze; the prose pins (71); the assertion baseline refreshed to 260 files, asserts 12707 and raises 960 (main: 12649 and 949); the root `gates` exit 0; the commit `3002303` — 33 files, 1123 insertions, 228 deletions, the baseline among them. With the direct-path case (`gatesD/`, four exit codes): its file — 28 passed; `lint`, `typecheck`, `comment-gates`; the commit `35de7c0` — 1 file, 33 insertions, 1 deletion. The whole suite was not run again after that commit; it runs at the slice's verification. The assertion baseline was refreshed with this record for the added case's assertions.

**The matrix**, on `35de7c0` (`.omo/handoff/s4b/rows_s4b.py`, eighteen rows; the sandbox `/tmp/opencode/s4b`; the anchors each occurring once — `anchor-check.log`, eighteen of eighteen). A first run of seventeen rows (`matrix-run1.log`) came out with fourteen consistent and three not: row 9 expected the startup case red when the Telegram client ignores its floor, but for Telegram that case asserts the values a stand-in client recorded — the real client's attribute is the clamp case's to pin; row 14 turned a third case red, `test_content_dedup_within_window_then_expires`, an existing case that builds its runner with a window of 90000 ms — the same fact's other pin, listed since; row 17 expected the registration case red when a default changes — that case compares the static generated files with literals, the previous slice's lesson learned again. A row for the Telegram pass at startup was added. The second run (`matrix-run2.log`, after a baseline of 256 passed in `matrix-baseline.log`): eighteen rows consistent — rows 1 to 4, 9, 10, 12, 13 and 15 to 18 one red each; row 5 five (W4, W5, W6, P1, P2); rows 6, 7, 8 and 11 two each; row 14 three (W4, W11, P2). The real tree untouched by every row.

**Review round 1 — FAIL (tree `9b9c5db`; P2 ×1, P3 ×1, no P1; by its own count 22 calls — the whole of its budget; 38 tool parts in 8 tool-bearing messages by the export (`/tmp/opencode/s4b-probe/recount-r1.log`); the verdict on the first line of its last message; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4b/oracle-round-1.md` (`wc -l` 70), byte-identical with it (`reports-identical.log`). It held the scope (35 files, five commits), the ten fields against §2.1 with every `Attributes:` block, the readers and the seven passes, the registration at the exact lines, the nine places of `channels.md` and its own sweep of eleven hits all keyed, the fifteen cases with their values and the discipline counts, the matrix row by row with the honesty of the three corrections, every number of §6 it re-read, the ledger's entry; and it ran the eleven matrix files (256 passed) and the checker. Two findings, each checked against the tree before it was acted on and each true:

1. **P2 — three descriptions of the retry clamp in `tg_client.py` (`:33`, `:66`, `:506`) still gave the interval as a bare 「1..30 秒」, naming no key** — the one mechanism of the ten whose source docstrings did not. *Corrected* on `88c9691`: the module docstring names both keys with the default; the send method's docstring says the default and points to them; the table cell says the default alone — the commit's subject says more than the cell carries.
2. **P3 — the QQ cap's rationale in `inbound_body.py:20` named the two sibling caps by their bare default** — which the first round called the one bare number of the ten left in a source docstring; the second round's sweep found two more, below. *Corrected* on the same commit: 「短文本帽（默认 64 KiB）」.

It named as not checked: main's whole-suite count (4570, carried by the previous slice's record); the counts of the uncommitted tree (consistent by arithmetic, carried by no log — the delivery paragraph says so now); the dispatch time; the record commit's own gate logs (`gatesE/`); the five test files read only through their helpers; which cases went red in each matrix row beyond the counts; the tails of five cases; the text of rule 15; `probe_pre.log`.

**Verified again on `88c9691`** (`/tmp/opencode/s4b-probe/gatesF/`, its nine exit codes in `gatesF/rc.log`, every one 0): `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `docs-truth`; the five test files around the two — 125 passed; the whole suite with coverage — 4585 passed, 24 groups (the limit the delivery record stated is lifted: the added case is in the count); the todo freeze; the prose pins; the root `gates` exit 0. The commit holds 2 files, 8 insertions and 7 deletions, descriptions only. No bare 「1..30」 remains under `backend/src` outside tests. The two rows that mutate the Telegram client were run again on `88c9691` (`matrix-run3.log`, the anchors still eighteen of eighteen in `anchor-check.log`): the clamp case red in both.

**Review round 2 — FAIL (tree `2220153`; P2 ×1, P3 ×1, no P1; by its own count 20 calls; 33 tool parts in 7 tool-bearing messages by the export (`/tmp/opencode/s4b-probe/recount-r2.log`); the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4b/oracle-round-2.md` (`wc -l` 195): the verdict stands at line 119 — a reasoning block of 117 lines precedes it, with a first draft of the report inside it — so the first line was not kept to; the report itself is `:119-196` — the file's last line carries no newline, hence 195 —, and the file is byte-identical with the export (`reports-identical.log`). It held the two corrections against the first round's findings, the moved lines, the round-1 record number by number (including the two answers the record gives), the delivery clause's arithmetic taken again from the tree (the baseline's 31 lines a side in `3002303`), the gates and the two matrix rows of `88c9691`, and its own sweep of the source — every hit outside tests read and sorted; and it ran the eleven matrix files (256 passed) and the checker. Two findings, each checked against the tree before it was acted on and each true:

1. **P2 — two sentences the record added said more than the Telegram table cell carries:** the cell (`tg_client.py:67`) reads 「（默认夹取 1..30s）」 and nothing else — no key, no pointer — while the record said all three descriptions name the keys, and the first round's restatement said the cell points to them. *Corrected* in this book: the two sentences now say what each place carries; the commit's subject is left as it stands, and the record says it overstates.
2. **P3 — two `Attributes:` lines of `config/models.py` (`:1147-1149`, `:1426-1427`) gave a body cap's default by its bare size** — 「字节——8 MiB 容纳」 and 「短文本载荷，64 KiB 足够」 — with no 「默认」; the first round's claim that one bare number alone was left did not hold of the tree. *Corrected* on `9c88989`: both say 「默认」.

It named as not checked: the implementer's pre-correction text of the sentence the delivery clause speaks of (in no export); which case went red in rows 9 and 10 of the rerun (counts only); that the tree the gates of `88c9691` ran on is byte for byte the commit (taken from the timestamps); the heads of the `gatesF` logs, and `gatesE/` and `gatesG/` not opened — the latter named by no part of the book: they hold the record commits' own doc gates and the root gates, exit 0 each time, listed nowhere by design; `channels.md`'s eleven hits and the rest of what the first round held; the ten `Field(description=…)` strings beyond the sweep's pattern; the ledger's entry; rule 15's text; `probe_pre.log`.

**Verified again on `9c88989`** (`/tmp/opencode/s4b-probe/gatesH/`, its nine exit codes in `gatesH/rc.log`, every one 0): `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `docs-truth`; the three test files around the two docstrings — 64 passed; the whole suite with coverage — 4585 passed, 24 groups; the todo freeze; the prose pins; the root `gates` exit 0. The commit holds 1 file, 4 insertions and 4 deletions, two class docstrings; no line number moved. The matrix was not run again: no anchor and no required case touches those two docstrings.

**Review round 3 — FAIL (tree `d8d0718`; P2 ×1, P3 ×1, no P1; by its own count 19 calls; 35 tool parts in 8 tool-bearing messages by the export (`/tmp/opencode/s4b-probe/recount-r3.log`); the verdict on the first line of its last message; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4b/oracle-round-3.md` (`wc -l` 60), byte-identical with it (`reports-identical.log`). It held the two corrections of the second round — each clause true of the tree —, the round-2 record clause by clause, the record's sentence on the gates of the record commits (three directories read, each of the six gate logs' last line a pass — no `rc.log` in any of the three), the figures of `9c88989` with the matrix sentence taken from the rows file's anchors, its own sweep of the source with every hit outside tests read; and it ran the eleven matrix files (256 passed) and the checker. Two findings, each checked against the book before it was acted on and each true:

1. **P2 — the round-2 record said three sentences were corrected for the Telegram table cell; the book holds two** — the last sentence of 「The cases」 and the first round's restatement. *Corrected* above: two.
2. **P3 — the round-2 report's range stopped one line short:** the file's last line carries no newline, so `wc -l` reads 195 while the numbering runs to 196. *Corrected* above: `:119-196`, with the reason.

It named as not checked: the body of the round-2 reasoning block; the heads of the logs of four gate directories and `gatesE/baseline.log`; that the gates of `9c88989` ran on a tree byte for byte the commit; whether any test reads the two class docstrings (taken from the rows file's anchors); what the two earlier rounds held; the ten `Field(description=…)` strings beyond the sweep's pattern and the round-2 second grep; the ledger's entry, rule 15's text, `probe_pre.log` and the two task-book commits' messages. Both findings are the book's alone; the tree of `9c88989` is unchanged since the second round's corrections, and so are its gates and its matrix.

**Review round 4 — FAIL (tree `2c97cfb`; P2 ×1, no P1 and no P3; by its own count 18 calls; 32 tool parts in 7 tool-bearing messages by the export (`/tmp/opencode/s4b-probe/recount-r4.log`); the verdict on the first line of its last message; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4b/oracle-round-4.md` (`wc -l` 47), byte-identical with it (`reports-identical.log`). It held the two corrections of the third round, the round-3 record clause by clause but one, the Status line, the scope — the book alone since `d8d0718`; `config/models.py` alone since the second round's tree `2220153`, and that change its own correction `9c88989`; nothing under `backend/` since —, and it ran the checker; the eleven test files it did not run, by its brief. One finding, checked against the logs before it was acted on and true:

1. **P2 — the round-3 record said of the three gate directories 「each gate's last line exit 0」;** in each, two of the six logs end with 「exit 0」 and the other four with a pass line or a plain output line and no exit code — as the third round's report had quoted them. *Corrected* above: 「each log's last line a pass」, no `rc.log` in any of the three — a breadth the fifth round narrowed to the six gate logs, below.

It named as not checked: the eleven test files (no test and no source changed since the third round ran them); pytest as a whole; the gates, the matrix executor and the red probe — not run; the third round's own run of 256 passed (taken from its report); the heads of the logs of four gate directories and `gatesE/baseline.log` — only the last lines of the eighteen were read; the body of `88c9691` (its subject alone); the branch's state before its run; the other eight messages of the round-3 session; the export's message count taken from `recount-r3.log`; and what the three earlier rounds held. No code, no test and no gate changed in this round: the tree of `9c88989` stands as the third round ran it.

**Review round 5 — PASS (tree `fa9472d`; P3 ×3, no P1 and no P2; by its own count 14 calls; 26 tool parts in 6 tool-bearing messages by the export (`/tmp/opencode/s4b-probe/recount-r5.log`); the verdict on the first line of its last message; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4b/oracle-round-5.md` (`wc -l` 54), byte-identical with it (`reports-identical.log`). It held the fourth round's correction, the round-4 record clause by clause, the Status line, the scope — the book alone since `9c88989` — and it ran the checker; of the claims the tree does not support it named one clause, the second of the three below. Three findings, each checked against the logs before it was acted on and each true:

1. **P3 — 「each log's last line a pass」 read over a nineteenth file no round had read:** `gatesE/baseline.log` ends with the refresh's count line, neither a pass line nor 「exit 0」. *Corrected* above: each of the six gate logs.
2. **P3 — the round-4 record's scope clause said 「`config/models.py` alone since the second round's corrections」, which reads as a change after them;** the diff holds the second round's own correction, and nothing under `backend/` changed since `9c88989`. *Corrected* above.
3. **P3 — two items of the round-4 record's 「named as not checked」 sentence carried less than their lines** — the matrix executor and the red probe; the export's message count taken from `recount-r3.log`. *Corrected* above.

It named as not checked: the eleven test files (no test and no source changed since the third round ran them); pytest as a whole; the gates, the matrix executor and the red probe; the third and fourth rounds' own runs (taken from their reports); the heads of the logs of three gate directories and of `gatesE/baseline.log` beyond its last line, and four earlier gate directories; the bodies of the twelve commits; the other seven messages of the round-4 session; the round-4 brief beyond one phrase and the third round's report beyond its lines 29 to 34; and what the four earlier rounds held. No code, no test and no gate changed with these corrections: the tree of `9c88989` stands as the third round ran it, and the matrix with it.

**Passing round.** The fifth dispatch, on `fa9472d`; the code it covers is at `9c88989`. After the passing round the tree changed by this record alone; from here it changes only — once the pull request is open — by the slice's record in the ledger.
