# The channels' six common caps become configuration (audit S4-a)

## 0. Summary

Six numbers are written into the channel packages once per channel: the dedup ring's size (1024, eight definitions), the inbound queue's size (64, four), the inbound worker count (2, four), the queue-stats interval (60,000 ms, four), the media redirect cap (3, one) and the outbound attachment cap (8 MiB, one) — twenty-four constants across ten modules, each new channel copying the block again. The audit's S4 names them as one class, `ChannelCommonSettings` (verdicts `docs/plans/hardcoded-limits-verdicts.md:973`, the channel rows `:303-392`). This slice, the first of five under S4, moves them: one class, six keys, defaults equal to the current values; the six runner construction sites pass the values; the constants go. Behaviour does not change on the defaults.

## 1. Measured before the fix (main agent; tree `f54fc44`)

`probe_pre.py` (`/tmp/opencode/s4a-probe/probe_pre.log`); the pin sites by the exploration (`/tmp/opencode/s4a-probe/pins.md`).

**1.1 The settings class today.** `ChannelsSettings` (`config/models.py:1460-1500`) is a plain `BaseModel` with seven sub-settings attached by `default_factory` — telegram `:1480`, qq `:1483`, wecom `:1484`, douyin `:1487`, wechat_gui `:1490`, sms_forwarder `:1493`, whatsapp `:1497`; no common face, and no sub-settings carries a dedup or queue field. Its class docstring (`:1466-1468`) states the convention: the env faces are `BaseSettings`, the aggregate a `BaseModel`. The shape to mirror is `QqChannelSettings` (`:1078-1133`, `env_prefix="QQ_"` at `:1128-1133`).

**1.2 The twenty-four definitions.** The ring's size: `QQ_DEDUP_WINDOW_SIZE` (`channels/qq/qq_runner.py:59`), `qq_webhook._SEEN_MESSAGE_CAP` (`qq_webhook.py:72`), `WECOM_DEDUP_WINDOW_SIZE` (`wecom/wecom_runner.py:118`), `whatsapp_models.WHATSAPP_DEDUP_WINDOW_SIZE` (`whatsapp/whatsapp_models.py:81`), `DOUYIN_DEDUP_WINDOW_SIZE` (`douyin/douyin_runner.py:76`), `SMS_FORWARDER_DEDUP_WINDOW_SIZE` (`sms_forwarder/sms_runner.py:52` and `sms_models.py:70`), `tg_runner._SEEN_UPDATE_CAP` (`telegram/tg_runner.py:108`). The queue's size 64 and the worker count 2: `qq_runner.py:62` / `:64`, `wecom_runner.py:121` / `:123`, `sms_runner.py:55` / `:57`, `whatsapp_runner.py:61` / `:63`. The stats interval 60,000: `qq_runner.py:66`, `wecom_runner.py:125`, `sms_runner.py:59`, `whatsapp_runner.py:65`. The redirect cap: `wecom_runner.py:129`. The attachment cap: `outbound_guard.py:46` (the same name in `wecom_runner.py:83` is an import).

**1.3 The readers.** The runners' constructors take the numbers as defaults — `QqWebhookRunner` (`qq_runner.py:84`, `dedup_capacity` / `inbound_queue_size` / `worker_count` at `:91-93`), `WeComChannelRunner` (`wecom_runner.py:180`, `:202-204`), `SmsForwarderWebhookRunner` (`sms_runner.py:62`, `:71-73`), `WhatsAppWebhookRunner` (`whatsapp_runner.py:68`, `:77-79`), `DouyinChannelRunner` (`douyin_runner.py:139`, `dedup_capacity` at `:156`); the stats gates compare the module constant (`qq_runner.py:236`, `wecom_runner.py:421`, `sms_runner.py:219`, `whatsapp_runner.py:266`); the redirect cap at `wecom_runner.py:682` / `:687`; `validate_attachment_size` (`outbound_guard.py:211`) reads the cap at `:222` / `:227` and `wecom_runner.py:755` reads it for the bounded read; Telegram's seen-update ring is trimmed against the module constant at `tg_runner.py:530`. Five dedup-window classes default their capacity (`qq_runner.py:110` builds `QqMessageDedupWindow`; `wecom_runner.py:141` / `:232`; `sms_models.py:221`; `whatsapp_models.py:487` / `whatsapp_runner.py:100`; `douyin_runner.py:93` / `:188`).

**1.4 The module-level singletons.** The webhook-direct paths keep a process-level dedup window built at import with the default cap — `qq_webhook.py:158` (reset at `:167`), `whatsapp_models.py:804` (reset at `:810`), `sms_models.py:501` (reset at `:512`).

**1.5 The construction sites.** `app/main.py`: Telegram `:887`, QQ `:913` (router and the worker-drain bound only), SMS `:928`, WhatsApp `:955`, WeCom `:1059`, Douyin `:1115`. None passes a common cap today; each runner falls back to its constants.

**1.6 The registration surfaces.** The test environment's QQ and WeCom override blocks (`backend/src/conftest.py:195-231`); the gate that requires an override per generated key (`scripts/conftest_env_check.py`); the template's sections (`scripts/generate_examples_env.py:68`, the channel entries `:76-82`); the wizard's step table — one row per channel prefix and **no `CHANNEL_` row** (`config/wizard_generators.py:54-91`, the rows at `:64-70`); no env prefix `CHANNEL_` stands among the twenty `env_prefix` values of `config/models.py` (`:281` to `:1770`) — the `CHANNEL_` tokens in the tree are error codes and constant names, not env keys, so a `CHANNEL_` row overlaps no other row; the generated template and the generated rows of `docs/backend/config.md:53-59`.

**1.7 The tests that pin the numbers.** `test_qq_runner.py:120-121` (the queue size is 64) and its stats cases (`:260`, `:277`, `:290` — they advance the clock by the constant); `test_whatsapp_runner.py:153-156` (64 and 2) and `:414` / `:433`; `test_sms_forwarder_runner.py:124-126` (64) and `:302` / `:321`; `test_wecom_runner.py:37` (the cap imported), `:1267` / `:1291` (the cap's boundary), `:667` / `:711` / `:750` / `:776` (the redirect hops), `:1331` / `:1352` (stats); `test_outbound_guard.py:229-233` (the cap's boundary). The dedup windows are tested with explicit small caps (`test_qq_webhook.py:245`, `test_whatsapp_models.py:376`, `test_sms_forwarder_models.py:521`, `test_douyin_runner.py:252`); the settings-test pattern to mirror is `test_channels_settings.py:21-63`. No test names a `CHANNEL_*` key.

**1.8 The documents.** `docs/backend/channels.md`: the module-table rows at `:20`, `:37`, `:42` (the constants by name); the numbers in the Telegram (`:431`), QQ (`:488`, `:491`, `:492`, `:539`, `:542`, `:551-552`), WeCom (`:681`, `:686`, `:689`, `:859-860`), Douyin (`:1026`, `:1124`), SmsForwarder (`:1533`, `:1538`, `:1543`) and WhatsApp (`:1847`, `:1851`, `:1856`) sections — among them three sentences that say 「代码常量非 env」 and one that says 「不可配置」.

## 2. Design

**2.1 One class, six keys.** `ChannelCommonSettings` (`BaseSettings`, `env_prefix="CHANNEL_"`, beside `ChannelsSettings`): `dedup_window_size` (1024), `inbound_queue_size` (64), `inbound_worker_count` (2), `stats_interval_ms` (60,000), `media_max_redirects` (3), `outbound_attachment_max_bytes` (8,388,608) — each `ge=1`; attached as `ChannelsSettings.common` by `default_factory`.

**2.2 The readers take the values; the constants go.** The six construction sites pass the common caps from `settings.channels.common`. The runner constructors' cap parameters, the five dedup-window classes' capacity parameters, `validate_attachment_size`'s cap (a new required `max_bytes`) and the two module-level readers (the redirect cap and Telegram's seen-update ring) take the value as a required keyword or attribute — the twenty-four constants are deleted. No default remains in a signature: a direct construction names its caps.

**2.3 The webhook-direct singletons.** The three process-level windows (`qq_webhook.py:158`, `whatsapp_models.py:804`, `sms_models.py:501`) and their reset functions build the window from `ChannelCommonSettings().dedup_window_size` — the environment as it stands when the module is imported, the same source the runners' values come from.

**2.4 The registration.** Six overrides in `backend/src/conftest.py`; a `CHANNELS.COMMON` entry in `_ENV_SECTIONS` before the per-channel entries; a `("通道公共配置", ["CHANNEL_"])` row in the wizard's step table before the per-channel rows (`CHANNEL_` overlaps no other prefix); the template and the generated rows regenerate.

**2.5 The documents.** `channels.md`: the three module-table rows name the keys; every sentence that states one of the six numbers names the key beside it, and the three 「代码常量非 env」 sentences and the 「不可配置」 clause say the opposite.

**2.6 What does not change.** The per-channel keys and classes (S4-b). The runners' stop and drain semantics. `inbound_workers.py`. The 60-second heartbeat and the other timeouts. `channel_models.ATTACHMENT_BASE64_SIZE_GUIDE_BYTES` (a guide, not a check).

## 3. Whitelist

**Source.** `backend/src/packages/harness/config/models.py`; `channels/qq/qq_runner.py`; `channels/qq/qq_webhook.py`; `channels/wecom/wecom_runner.py`; `channels/sms_forwarder/sms_runner.py`; `channels/sms_forwarder/sms_models.py`; `channels/whatsapp/whatsapp_runner.py`; `channels/whatsapp/whatsapp_models.py`; `channels/douyin/douyin_runner.py`; `channels/telegram/tg_runner.py`; `channels/outbound_guard.py`; `backend/src/app/main.py`; `backend/src/conftest.py`; `backend/src/packages/harness/config/wizard_generators.py`; `scripts/generate_examples_env.py`.

**Generated, never hand-edited.** `backend/.env.example`; the generated table of `docs/backend/config.md`.

**Documents.** `docs/backend/channels.md`.

**Tests.** `test_channels_settings.py`; `test_qq_runner.py`; `test_whatsapp_runner.py`; `test_sms_forwarder_runner.py`; `test_wecom_runner.py`; `test_outbound_guard.py`; `test_qq_webhook.py`; `test_whatsapp_models.py`; `test_sms_forwarder_models.py`; `test_douyin_runner.py`; `test_tg_runner.py`; `test_inbound_workers.py`; and test files that fail to import.

**Not allowed.** The per-channel settings classes. The webhook API modules (`app/api/channels_*.py`) unless a construction there needs a cap. `inbound_workers.py`. The frontend. Any baseline. Git.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- The six defaults: 1024, 64, 2, 60,000, 3 and 8,388,608; each reads its env key; zero is refused on each.
- `ChannelsSettings().common` is a `ChannelCommonSettings` with those defaults.
- The stats gate logs at most once per interval: a runner built with `stats_interval_ms=1_000` logs no stats at 999 ms and logs at 1,000.

**4.2 Cases.** Each asserts structure and machine values; no test name or docstring carries a slice identifier or a case code; a number that appears verbatim in the implementation is not asserted as a literal inside an `assert` unless it is the default the case exists for.

*D — `test_channels_settings.py`*

| id | case | what it pins |
|---|---|---|
| D1 | `test_common_caps_defaults_and_env` | the six defaults with the override removed; each reads its env key; zero refused on each |
| D2 | `test_channels_settings_embeds_the_common_face` | `ChannelsSettings().common` is a `ChannelCommonSettings`; a nested override reaches it |
| D3 | `test_the_common_keys_are_registered_and_claimed` | the template and the generated row carry the six keys with their defaults |

*W — the wiring, in each runner's test file*

| id | case | what it pins |
|---|---|---|
| W1 | `test_the_qq_runner_carries_the_configured_common_caps` | a runner built with distinctive caps: its queue's size, its worker count, its stats interval and its dedup window carry them |
| W2 | `test_the_wecom_runner_carries_the_configured_common_caps` | the same for WeCom, with the redirect cap and the attachment cap |
| W3 | `test_the_sms_forwarder_runner_carries_the_configured_common_caps` | the same for SmsForwarder |
| W4 | `test_the_whatsapp_runner_carries_the_configured_common_caps` | the same for WhatsApp |
| W5 | `test_the_douyin_runner_carries_the_configured_dedup_window` | Douyin's dedup window |
| W6 | `test_the_telegram_runner_carries_the_configured_dedup_window` | the seen-update ring keeps the configured count |
| W7 | `test_the_startup_passes_the_common_caps_to_every_runner` | through `startup_app_state` with distinctive caps: each runner the app state holds carries them |

*X — the singletons and the boundaries*

| id | case | what it pins |
|---|---|---|
| X1 | `test_the_webhook_direct_dedup_windows_honour_the_env` | with the env key at 3, the three process-level windows evict at 3; their reset functions keep the cap |
| X2 | `test_attachment_size_cap_boundary` (reworked) | `validate_attachment_size(…, max_bytes=N)` passes at N and raises at N + 1 |
| X3 | `test_redirect_hops_capped_at_the_configured_value` | a runner with `media_max_redirects=1` follows one hop and fails controlled at two |

*P — the existing pins, re-pointed*: `test_default_queue_capacity_matches_wecom_style`, `test_default_queue_and_worker_constants`, `test_default_queue_capacity_matches_qq_style` assert the settings' defaults (or the runner built from them); the stats cases build their runner with a small explicit interval and advance by that value — no test imports a module constant of the six.

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices.

| # | mutation | must turn red |
|---|---|---|
| 1 | the QQ construction site passes a literal 64 again | W1, W7 |
| 2 | the WeCom construction site passes a literal 3 again | W2, W7 |
| 3 | the SMS construction site passes a literal 64 again | W3, W7 |
| 4 | the WhatsApp construction site passes a literal 64 again | W4, W7 |
| 5 | Douyin's runner keeps a literal 1024 | W5, W7 |
| 6 | Telegram's ring keeps a literal 1024 | W6, W7 |
| 7 | the webhook-direct window keeps a literal 1024 | X1 |
| 8 | `validate_attachment_size` keeps a literal cap | W2, X2 |
| 9 | a default is changed on the class | D1, D3 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `python3 scripts/count_sync_tests.py --enforce`, `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The per-channel keys** (S4-b): body caps, request timeouts, retry clamps, the SMS content-dedup window.
- **A per-channel override of a common cap.** The common caps are one value for all channels; a channel that needs another queue size is a later design.
- **`inbound_workers.py`'s own numbers.** It has none of the six.

## 6. Record of the work and the review rounds

**Status.** The book is written; nothing is implemented. Measured before the fix on `f54fc44` (`/tmp/opencode/s4a-probe/probe_pre.log`).
