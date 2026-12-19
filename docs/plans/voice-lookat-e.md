# The voice and look-at numbers become configuration (audit S4-e)

## 0. Summary

Six numbers that bound what the companion can say and see are code constants: how large an image the look-at face accepts (10 MiB), how long its focusing question may be (200 characters), how much text one synthesis accepts (500 characters), how many frames the streaming recogniser's send queue holds (32), how long a closing handshake may take (1 second), and how many audio frames the realtime session buffers while a stream connects (50). The audit (`docs/plans/hardcoded-limits-verdicts.md:447`, `:457`, `:462`, `:487`, `:508`, `:509`) names all six. This slice, the last of S4, moves each into a settings class with its current value as the default and a bound where zero would break the mechanism, takes the constants away, and makes every sentence that stated one of the numbers name its key instead. On the defaults nothing changes.

## 1. Measured before the fix (tree `1561dd3`; the main agent's probe and one exploration)

`/tmp/opencode/s4e-probe/probe_pre.log`; the pins by the exploration (`/tmp/opencode/s4e-probe/pins.md`).

**1.1 The look-at pair.** `multimodal/mm_models.py` — `LOOK_AT_IMAGE_MAX_BYTES: int = 10 * 1024 * 1024` at `:60` (comment `:59`), `LOOK_AT_QUESTION_MAX_CHARS: int = 200` at `:63` (comment `:62`); `__all__` `:41-52` (`:43`, `:44`). Their readers: the image compare `if len(value) > LOOK_AT_IMAGE_MAX_BYTES:` at `:101` inside `_check_image` (the `@field_validator("image")` at `:85`), whose message at `:102` ends with a literal 「10MB」, and the empty-payload message at `:97`; the question's `Field(max_length=LOOK_AT_QUESTION_MAX_CHARS, …)` on `LookAtRequestModel.question` (`:81-83`, the class at `:69`) and on `LookAtToolArgsModel.question` (`:159-161`, the class at `:142`). Both models are validated in production without a `Settings` in hand: the route `app/api/look_at.py:217` (`payload = LookAtRequestModel(image=image, mime_type=mime_type, question=question)`), the service `multimodal/look_at.py:167` (`LookAtService.describe`, the class at `:112`, its constructor `:121-135` taking a gateway only; built bare at `app/api/look_at.py:231`), and the tool's `args_model` (`multimodal/look_at.py:292`, the registration `:285-294`), registered at `app/main.py:1507`. The route reads the body with no byte pre-check (`app/api/look_at.py:138`); the webhooks' own body caps (`app/api/inbound_body.py:14-25`) do not reach it; the tool's JSON schema carries a literal 「≤200 字符」 in its description (`multimodal/look_at.py:103`).

**1.2 No look-at settings class.** `class LookAtSettings` matches nothing; no `LOOK_AT_` prefix exists in `config/`, `conftest.py`, the generator or the wizard. The nearest settings text is `AsrSettings.max_upload_bytes`' docstring and description, which state the look-at cap as a bare 「10MB」 (`config/models.py:1864`, `:1898-1899`).

**1.3 The repository's one form for a bound that follows a setting.** A pydantic request model takes its bound from settings in one way only — a `field_validator` that rebuilds the settings class when the validation runs: `voice/voiceprint_models.py:261-283` (「长度帽在**校验运行时**经 ``base64_length_cap(VoiceprintSettings().max_upload_bytes)`` 派生——设置类每次校验时重新构建」; the helper at `llm/limits.py:324`), the same form in `multimodal/sticker_models.py:162-182`. Request models are built per request, never at import, so this form carries no import-time trap. There is no precedent of a model validator on the request model reading the singleton, and none of a per-request model factory.

**1.4 The TTS cap.** `voice/voice_models.py` — `TTS_TEXT_MAX_CHARS: int = 500` at `:48` (comment `:47`; `__all__` `:36`); its readers `text: str = Field(min_length=1, max_length=TTS_TEXT_MAX_CHARS, …)` on `TtsRequestModel.text` (`:65`, the class at `:51`) and on `VoiceTtsRequestDTO.text` (`:84`, the class at `:73`). It is a rejection bound, not a truncation (`docs/plans/hardcoded-limits-verdicts.md:948`): the batch client constructs the model and maps the failure (`voice/tts_client.py:117-124`, the message at `:122` 「文本 1-500 字符」), the streaming client the same (`voice/tts_stream_client.py:293-302`, the message at `:300`); the API route (`app/api/voice.py:201`) reaches the model through the module-level service (`app/api/voice.py:65-70`). The CLI sends a whole reply to synthesis (`chat/cli.py:484-491` → `_speak_reply` at `:219`, the failure printed at `:220-222`), so a reply above the cap fails on the CLI's voice face — a fact of the cap, not of this slice. `TtsSettings` (`config/models.py:1750`, `env_prefix="VOICE_TTS_"` at `:1840-1846`, `Attributes:` `:1758-1784`, fields `:1786-1838`) carries no such field and no validator; it sits under the aggregate's `voice` section (`:2165`).

**1.5 The cap's frozen mirror.** `RealtimeVoiceSettings.sentence_max_chars` is bounded `le=500` (`voice/realtime_models.py:611-613`) — the TTS cap written a second time, frozen at class definition. The class (`:526`, `env_prefix="REALTIME_VOICE_"` at `:644-649`, `Attributes:` `:541-574`) carries five cross-field invariants (`_validate_invariants`, `:651-685`) and the queue precedent `tts_queue_max` `ge=1, le=4096` (`:617-619`); the frame precedent `vad_start_consecutive_frames` `ge=1, le=100` (`:587-589`); it is aggregated at `config/models.py:2166`.

**1.6 The stream pair.** `voice/asr_stream_client.py` — `_DEFAULT_SEND_QUEUE_MAX: Final[int] = 32` at `:116` (comment `:115`; not in `__all__` `:82-92`); the constructor's `send_queue_max: int = _DEFAULT_SEND_QUEUE_MAX` at `:234` (the signature `:226-235`), its guard 「流式识别发送队列上限必须为正」 at `:240-241`, the queue `asyncio.Queue(maxsize=send_queue_max)` at `:501`, the drop-oldest lines at `:539-543`. `voice/stream_transport.py` — `_DEFAULT_CLOSE_TIMEOUT_SECONDS: Final[float] = 1.0` at `:49` (comment `:48`; not in `__all__` `:44`); the reader `else min(open_timeout_seconds, _DEFAULT_CLOSE_TIMEOUT_SECONDS)` at `:172-176` inside `make_websocket_connector` (`:153-154`, `close_timeout_seconds: float | None = None`), used at `:184`; the module docstring states the default as 「``min(open_timeout, 1s)``」 at `:16-17`. `AsrSettings` (`config/models.py:1849`, `env_prefix="VOICE_ASR_"` at `:1937-1943`, `Attributes:` `:1856-1880`, fields `:1882-1935`) carries neither field; its one validator is `_empty_language_to_none` (`:1945-1958`).

**1.7 The one construction site of the pair.** `app/api/realtime_voice.py:262-270` — `Qwen3AsrStreamClient(make_websocket_connector(asr_config.streaming_base_url, open_timeout_seconds=asr_config.streaming_timeout_seconds), …)` — inside `_build_voice_service(settings)` (`:245`; `voice_settings = settings.voice` at `:258`, `asr_config` at `:261`): a `Settings` in hand, neither parameter passed. The TTS stream client built beside it (`:274-283`) shares the connector, so the close budget acts on both. The probe script `scripts/probe_voice_streaming.py:90`, `:147` calls the connector too.

**1.8 The connect buffer.** `voice/realtime_session.py` — `_STREAM_CONNECT_BUFFER_FRAMES: int = 50` at `:160` (comment `:158-159`, 「5 秒 @100ms 帧」; not in `__all__` `:140-145`); its readers the seeding slice `list(preroll_frames)[-_STREAM_CONNECT_BUFFER_FRAMES:]` at `:971` and the cap check `if len(pending) >= _STREAM_CONNECT_BUFFER_FRAMES: pending.pop(0)` at `:1034-1036` (the docstring naming it at `:957`). The session is constructed with the settings it needs: `app/api/realtime_voice.py:355-362` passes `realtime_settings=realtime_settings` (`:311`) and `voice_settings=settings.voice`.

**1.9 Zero, today.** An image cap of 0 refuses every image and a question cap of 0 every non-empty question; a TTS cap of 0 contradicts the field's `min_length=1`, refusing every text; a send queue of 0 fails the constructor's guard; a close budget of 0 gives the handshake no time; a buffer of 0 seeds the whole preroll (`[-0:]` is the whole list) and makes the cap check pop from an empty list. The verdict adds one constraint: the image cap must not fall below the browser sidecar's screenshot cap of 6 MiB (`docker/browser-sidecar/src/browser_sidecar/browser.py:196`; the verdicts' note at `docs/plans/hardcoded-limits-verdicts.md:955`).

**1.10 Every bare statement of the numbers.** In source: `multimodal/mm_models.py:16`, `:76`, `:97`, `:102`, `:152`, `:284`; `multimodal/look_at.py:6`, `:103`, `:149`, `:151`; `app/api/look_at.py:21-22`; `app/api/voice.py:25`; `config/models.py:1864`, `:1898-1899`; `voice/voice_models.py:23-24`, `:55`, `:77`, `:193`; `voice/tts_client.py:102`, `:122`; `voice/tts_stream_client.py:116`, `:210`, `:300`; `voice/voice_service.py:156`, `:429`; `voice/stream_transport.py:16-17`; `voice/realtime_session.py:158-159`, `:957`; and the bound `le=500` of §1.5. The send queue's 32 is stated nowhere outside the tests. In the documents: `docs/backend/voice.md:80` (the 500), `:82`, `:84` (the look-at 10MB, twice); `docs/backend/multimodal.md:55-56`, `:151` (the 10MB and the 200), `:314` (the 10MB). `docs/backend/realtime-voice.md:203` names the handshake buffer without a number.

**1.11 The registration surfaces.** `backend/src/conftest.py` — the `VOICE_TTS_` block (`:365-376`, the streaming part `:394-398`; `:369` `VOICE_TTS_ENABLED`), `VOICE_ASR_` (`:377`, `:386` the upload cap, `:390-393` the streaming keys), `REALTIME_VOICE_` (`:404-426`); no `LOOK_AT_` block. `_ENV_SECTIONS` (`scripts/generate_examples_env.py:93`, `:94`, `:95`) and `_STEP_DEFINITIONS` (`config/wizard_generators.py:80`, `:81`, `:82`) list the three classes and no look-at class; the generated rows of `docs/backend/config.md:69` follow them. `build_isolated_settings` has no `look_at` parameter.

**1.12 The red probes.** No entry of `backend/red_manifest.toml` names one of the six constants; the neighbouring ones are `voice-stream-frame-model-removal` (`:267-272`), `voice-stream-websocket-connector-removal` (`:274-278`) and `voice-asr-stream-client-removal` (`:281-285`).

**1.13 The tests that pin the numbers.** `test_mm_models.py:60-64` (the image at the constant + 1) and `:67-70` (a literal 201); `test_look_at_api.py:212-224` (the constant + 1 → 422) and `:197`; `test_look_at_service.py:323-333` and `:347`; `test_voice_clients.py:109-114` (a literal 501); `test_voice_api.py:279-287` (a literal 501 → 400); `test_voice_stream_clients.py:59-84` (the helper mirrors `send_queue_max: int = 32` at `:64`) and `:452-470` (drop-oldest with an explicit 1); `test_voice_stream_transport.py:154-163` (the close bounded with `open_timeout_seconds=0.2` — which bounds the close by the open timeout, so the budget's own default is not what it pins) and `:166-176`; `test_realtime_session_streaming.py:395-422` (sixty frames → fifty, literals) and `:455-472`. No helper builds the settings with `model_construct`.

## 2. Design

**2.1 The keys and their homes.**

| key | class | default | bound |
|---|---|---|---|
| `LOOK_AT_IMAGE_MAX_BYTES` | a new `LookAtSettings` | 10485760 | `ge=1` — 0 refuses every image |
| `LOOK_AT_QUESTION_MAX_CHARS` | `LookAtSettings` | 200 | `ge=1` |
| `VOICE_TTS_TEXT_MAX_CHARS` | `TtsSettings` | 500 | `ge=1` — 0 contradicts the field's `min_length=1` |
| `VOICE_ASR_STREAM_SEND_QUEUE_MAX` | `AsrSettings` | 32 | `ge=1`, `le=4096` — the form of `tts_queue_max` |
| `VOICE_ASR_STREAM_CLOSE_TIMEOUT_SECONDS` | `AsrSettings` | 1.0 | `gt=0` — the form of every seconds field |
| `REALTIME_VOICE_STREAM_CONNECT_BUFFER_FRAMES` | `RealtimeVoiceSettings` | 50 | `ge=1`, `le=1000` — 0 seeds the whole preroll |

**2.2 `LookAtSettings`.** A new `LookAtSettings(BaseSettings)`, `env_prefix="LOOK_AT_"`, in `config/models.py`; aggregated as `look_at: LookAtSettings = LookAtSettings()`; its row in `_ENV_SECTIONS`, a wizard row `("看图配置", ["LOOK_AT_"])`, a new `conftest.py` block with the two defaults, and a `look_at` parameter on `build_isolated_settings`. The image field's description states the verdict's constraint — the cap must not fall below the browser sidecar's screenshot cap, or every screenshot is refused — as a relation, not as a bound (§2.9).

**2.3 The request models' bounds.** In the repository's one form (§1.3): the `max_length` keyword goes from the four fields, and a `field_validator` on each rebuilds the settings class when the validation runs and refuses a value above it — `LookAtRequestModel.image` (the compare at `:101` reads `LookAtSettings().image_max_bytes`), `LookAtRequestModel.question` and `LookAtToolArgsModel.question` (`LookAtSettings().question_max_chars`), `TtsRequestModel.text` and `VoiceTtsRequestDTO.text` (`TtsSettings().text_max_chars`; `min_length=1` stays). The refusal messages carry the effective limit and no literal: `mm_models.py:97`, `:102`, `tts_client.py:122`, `tts_stream_client.py:300`. The tool's schema description (`look_at.py:103`) names the key and its default in place of 「≤200 字符」. The four constants and their `__all__` entries go.

**2.4 The cap's mirror.** The `le=500` of `RealtimeVoiceSettings.sentence_max_chars` (`voice/realtime_models.py:611-613`) goes — `ge=10` stays — and the aggregate `Settings` gains a `@model_validator(mode="after")` shaped like `_daily_budgets_within_ceiling`: a sentence cap above `voice.tts.text_max_chars` is refused, the message naming `REALTIME_VOICE_SENTENCE_MAX_CHARS` and `VOICE_TTS_TEXT_MAX_CHARS`.

**2.5 The stream pair.** `AsrSettings` gains the two fields. `Qwen3AsrStreamClient`'s `send_queue_max` becomes `int | None = None` — `None` resolves the setting at construction, the form `ConfigSectionAdmin` keeps its backup count in — and its guard stays; `make_websocket_connector`'s `close_timeout_seconds` stays `float | None = None` with `None` resolving the setting, and the result is still bounded by the open timeout as before. The assembly passes both from the settings it holds — `send_queue_max=asr_config.stream_send_queue_max` at `app/api/realtime_voice.py:262-270` and `close_timeout_seconds=asr_config.stream_close_timeout_seconds` at both connectors (`:262-270` and `:274-283`), as the verdict asks. The two constants and their comments go; the module docstring's 「1s」 follows.

**2.6 The connect buffer.** `RealtimeVoiceSettings` gains the field; the session reads its own settings at the two readers (`:971`, `:1034`) — the `RealtimeVoiceSettings` it holds (`self._settings`). The constant and its comment go.

**2.7 Every bare statement.** Each of §1.10 names its key and its default and keeps its reason; the two in other modules' docstrings (`app/api/voice.py:25`, `config/models.py:1864`, `:1898-1899`) with them.

**2.8 What does not change.** The drop-oldest behaviour of the send queue and of the buffer. The CLI's whole-reply synthesis. The realtime sentence cap's default of 80. The browser sidecar's 6 MiB cap. The route's body read. The frontend. The compose files.

**2.9 Considered and rejected — the image cap's lower bound at the sidecar's 6 MiB.** A `ge=6291456` on the image cap would freeze another service's number into a bound — the form this audit removes. The description states the constraint instead.

## 3. Whitelist

**Source.** `backend/src/packages/harness/config/models.py`; `config/settings.py`; `config/wizard_generators.py`; `multimodal/mm_models.py`; `multimodal/look_at.py`; `voice/voice_models.py`; `voice/tts_client.py`; `voice/tts_stream_client.py`; `voice/voice_service.py`; `voice/asr_stream_client.py`; `voice/stream_transport.py`; `voice/realtime_session.py`; `voice/realtime_models.py`; `backend/src/app/api/look_at.py`; `app/api/voice.py` (its one docstring line); `app/api/realtime_voice.py`; `backend/src/conftest.py`; `scripts/generate_examples_env.py`.

**Generated, never hand-edited.** `backend/.env.example`; the generated table of `docs/backend/config.md`.

**Documents.** `docs/backend/voice.md`; `docs/backend/multimodal.md`.

**Tests.** `test_config_settings.py`; `test_mm_models.py`; `test_look_at_api.py`; `test_look_at_service.py`; `test_voice_clients.py`; `test_voice_api.py`; `test_voice_stream_clients.py`; `test_voice_stream_transport.py`; `test_realtime_session_streaming.py`; `test_realtime_models.py`; and test files that import one of the six constants.

**Not allowed.** The drop-oldest lines of the queue and of the buffer. The route's body read and its error mapping. The tool's execution. `app/main.py`. The CLI. The sidecar. The frontend. Any baseline. Git.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- Every default as §2.1 lists it; each key read from the environment; 0 refused on each.
- An image cap at 100: 101 bytes refused, the message carrying 100; 100 accepted. A question cap at 5: six characters refused, on both models.
- A TTS cap at 10: eleven characters refused on both models, the message carrying 10.
- A send queue cap at 1 on a bare client: the second frame drops the first (`frames_dropped == 1`).
- A close budget at 0.05 with an open timeout of 1.0: the close returns within 0.4 seconds against a peer that ignores the handshake; the assembly hands the connector and the stream client the settings' values.
- A buffer cap at 7: sixty frames leave seven pending, the last seven replayed.
- A sentence cap of 600 with the TTS cap at its default: refused, naming both keys; with the TTS cap at 1000: accepted.

**4.2 Cases.** Each asserts structure and machine values; no test name or docstring carries a slice identifier or a case code; the six env keys are literals in the tests. **Every new test is `async def`.**

*D — the keys, in `test_config_settings.py`*

| id | case | what it pins |
|---|---|---|
| D1 | `test_look_at_settings_defaults_and_env` | the two defaults with the override removed; each key read; 0 refused on each |
| D2 | `test_look_at_settings_are_registered_and_claimed` | the template and the generated row carry the two keys with their defaults; the wizard's step list claims `LOOK_AT_` |
| D3 | `test_tts_text_max_chars_default_and_env` | the default; the key read; 0 refused |
| D4 | `test_asr_stream_keys_defaults_and_env` | the two defaults; each key read; 0 refused on each |
| D5 | `test_realtime_stream_connect_buffer_frames_default_and_env` | the default; the key read; 0 refused |
| D6 | `test_a_realtime_sentence_above_the_tts_cap_is_refused` | 600 against the default cap refused, the message naming both keys; 600 against a cap of 1000 accepted |

*W — the readers and the hand-overs*

| id | case | file | what it pins |
|---|---|---|---|
| W1 | `test_the_look_at_request_refuses_an_image_above_the_settings_cap` | `test_mm_models.py` | cap 100: 101 refused with 100 in the message; 100 accepted |
| W2 | `test_the_look_at_request_refuses_a_question_above_the_settings_cap` | `test_mm_models.py` | cap 5: six refused on `LookAtRequestModel` and on `LookAtToolArgsModel` |
| W3 | `test_the_tts_request_refuses_text_above_the_settings_cap` | `test_voice_clients.py` | cap 10: eleven refused on `TtsRequestModel` and by the client, the message carrying 10 |
| W4 | `test_the_tts_endpoint_refuses_text_above_the_settings_cap` | `test_voice_api.py` | cap 10: eleven → 400 |
| W5 | `test_the_stream_client_defaults_its_queue_to_the_settings_cap` | `test_voice_stream_clients.py` | cap 1 on a bare client: the second frame drops the first |
| W6 | `test_the_connector_defaults_its_close_budget_to_the_settings_cap` | `test_voice_stream_transport.py` | budget 0.05 with an open timeout of 1.0: the close returns within 0.4 seconds |
| W7 | `test_the_assembly_hands_the_stream_settings_to_the_connector` | `test_app_realtime_voice.py` | the connector and the stream client the assembly builds receive the isolated settings' budget (0.07) and cap (3) — recorded through a delegating wrapper, the form of S4-c3's wiring case |
| W8 | `test_the_session_buffers_at_the_settings_frame_cap` | `test_realtime_session_streaming.py` | cap 7: sixty frames leave seven pending, the last seven replayed |

*X — the existing pins re-pointed*: the literal 201, 501 and 50 of §1.13 read the settings classes' defaults; the helper's mirrored `32` goes; the close-bounded case keeps its assertion (the open timeout bounds it, as before); each old assertion declared and mapped.

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices.

| # | mutation | must turn red |
|---|---|---|
| 1 | the image compare keeps a literal 10 MiB | W1 |
| 2 | the request model's question validator admits an over-cap value | W2, the existing question case |
| 3 | the tool args model's question validator admits an over-cap value | W2, the existing tool-args case |
| 4 | `TtsRequestModel`'s text validator admits an over-cap value | W3, the existing client case |
| 5 | `VoiceTtsRequestDTO`'s text validator admits an over-cap value | W4, the existing endpoint case |
| 6 | the stream client's queue cap keeps a literal 32 | W5 |
| 7 | the connector's close budget keeps a literal 1.0 | W6 |
| 8 | the assembly hands both connectors a literal close budget | W7 |
| 9 | the assembly hands the stream client a literal queue cap | W7 |
| 10 | the session's seeding slice keeps a literal 50 | W8 |
| 11 | the session's cap check keeps a literal 50 | W8 |
| 12 | the aggregate validator admits a sentence cap above the TTS cap | D6 |
| 13 | a default is changed on `LookAtSettings` | D1, D2 |
| 14 | the TTS cap's default is changed | D3 |
| 15 | a default is changed on `AsrSettings` | D4 |
| 16 | the buffer's default is changed | D5 |
| 17 | the image cap's bound is moved (`ge=1` to `ge=0`) | D1 |
| 18 | the TTS cap's bound is moved (`ge=1` to `ge=0`) | D3 |
| 19 | the buffer's bound is moved (`ge=1` to `ge=0`) | D5 |

The table is the measured one (§6): the plan gave rows 2 to 5 the new case alone and row 8 one connector.

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **A truncating TTS face for long replies** — the CLI's whole-reply synthesis fails above the cap today and keeps doing so; chunking is a separate change.
- **A byte pre-check on the look-at route's body** — the request model's validator is the only guard, as before.
- **A cap shared with the sidecar** — the screenshot cap is S5's.

## 6. Record of the work and the review rounds

**Status.** Delivered on `d4fafda`; the matrix measured — nineteen rows; the first round's three findings corrected — two in this book, one in the local rows file — and the second round's two in both; the second round passed on `e6399e3`. Measured before the fix on `1561dd3` (`/tmp/opencode/s4e-probe/probe_pre.log`); the pins by one exploration (`/tmp/opencode/s4e-probe/pins.md`), every line the book cites checked against the tree before the book was committed.

**The delivery.** The implementer (category deep; its report exported at 05:00) left thirty-two files uncommitted, 753 insertions and 131 deletions by the main agent's `git diff --stat`, with a report that declares thirteen assertions changed and proves each of its eight reader cases red under a scratch mutation of its reader — the mutation §4.3 names for W1, W5, W6, W7 and W8, the compare flipped (`>` to `<`) for W2, W3 and W4; the mutations §4.3 names for those three are the matrix's, in its fourth run. Its report is kept as exported from the last message of its session in `.omo/handoff/s4e/impl-report.md` (`wc -l` 123; a reasoning block of three lines above it, the report from its line 5; the export 166 messages, the report in the last of them, `message-165`, a first version at `message-160`; no acknowledgement of a refused call — and the export holds message texts only, so whether any call was refused cannot be settled from it: its message 66 weighs the net's rule and chooses a script file). It named one deviation and none outside the whitelist: the session keeps its realtime settings as `self._settings`, where the book had written `self._realtime_settings` — the tree is right and §2.6 says so since. It also ran the plain whole suite once (4653 passed), the main agent's brief having asked for it in one place and forbidden it in another — a fault of the brief, not of the run; the suite with coverage below is the carrier. Its sweep found two bare statements the book's list had not: `docs/backend/voice.md:164` and `docs/backend/multimodal.md:120`, both named since. **The main agent's own count went wrong once more**: the last line of `gatesC/rc.log`, hand-written before the lines were counted, said twelve exit codes; thirteen carry one. The line was recounted and says so.

**Where the delivered code stands**, on `d4fafda`: `config/models.py` — `LookAtSettings` at `:2058`, its fields at `:2075` and `:2084`; `TtsSettings.text_max_chars` at `:1806`; `AsrSettings.stream_send_queue_max` at `:1959` and `stream_close_timeout_seconds` at `:1965`; the aggregate's `look_at` at `:2245`; the validator `_realtime_sentence_cap_within_tts_cap` at `:2358` (its compare at `:2376`); `config/settings.py:60`. `multimodal/mm_models.py` — the image cap read at `:102` (the compare at `:103`), the request model's question validator at `:111` (its cap at `:130`), the tool args model's at `:196` (its cap at `:211`); `multimodal/look_at.py:105` (the schema description naming the key). `voice/voice_models.py` — `TtsRequestModel`'s text validator at `:73` (its cap at `:90`), `VoiceTtsRequestDTO`'s at `:120` (its cap at `:137`). `voice/asr_stream_client.py:234` (the `None` default) and `:243` (the resolution); `voice/stream_transport.py:176` (the resolution) and `:177` (the `min` kept); `app/api/realtime_voice.py:266` and `:281` (the close budget at both connectors) and `:271` (the queue cap); `voice/realtime_session.py:968-969` (the seeding slice) and `:1032` (the cap check); `voice/realtime_models.py:651` (the buffer field; `sentence_max_chars` at `:617`, `ge=10` alone since). The registration: `backend/src/conftest.py:436`, `:375`, `:395`, `:430`; the template `backend/.env.example:812`, `:581`, `:644`, `:722`; `scripts/generate_examples_env.py:99`; `config/wizard_generators.py:85`; `docs/backend/config.md:72`; `docs/backend/voice.md:80`, `:164`, `:82`, `:84`; `docs/backend/multimodal.md:56`, `:152`, `:315`, `:57`, `:120`; `app/api/voice.py:26`.

**The cases.** Fourteen: `test_config_settings.py:930` (D1), `:953` (D2), `:974` (D3), `:988` (D4), `:1011` (D5), `:1027` (D6); `test_mm_models.py:118` (W1), `:130` (W2); `test_voice_clients.py:119` (W3); `test_voice_api.py:291` (W4); `test_voice_stream_clients.py:478` (W5); `test_voice_stream_transport.py:166` (W6); `test_app_realtime_voice.py:443` (W7); `test_realtime_session_streaming.py:493` (W8). The re-pointed pins are as §4.2's `X` says, each declared in the first report (its lines 40-54).

**Verified.** (`/tmp/opencode/s4e-probe/gatesC/`, thirteen exit codes in `gatesC/rc.log`, all 0): `lint`; `typecheck` (239 files); `comment-gates` (0 violations); `conftest-env`; `docs-truth`; `doc-counts`; `surface-check`; the directed run — 235 passed over twelve files; the whole suite with coverage — 4653 passed, 24 groups (main: 4639, by the coverage line of S4-d's `/tmp/opencode/s4d-probe/verify-slice.log`); the todo freeze; the prose pins (71); the assertion baseline at 260 files, 12917 and 987 (main: 12872 and 975); the root gates. `d4fafda` holds 34 files, 775 insertions and 153 deletions — without the baseline 33 files, 754 and 132.

**The matrix**, on `d4fafda` (`.omo/handoff/s4e/rows_s4e.py`, nineteen rows; eight test files; each run's anchor check and baseline in files of their own, twenty-two edits checked in each — rows 3, 5 and 8 carry two). The two question validators and the two text validators are identical in their code, and the executor replaces the first occurrence only; so rows 3 and 5 first mark the first validator with a trailing comment and then mutate the second, and the executor's two anchor guards read an `occurrences` count since. Four runs, each after a baseline of 180 passed. The first (`run1-*`) came out with fifteen rows consistent and four not: rows 2 and 4 turned the re-pointed old case too, row 3 both old cases — the same fact's other pins —; row 5 turned two cases it should not have, for its first edit renamed a variable the refusal message still named. The second (`run2-*`), the required lists completed: eighteen consistent, row 5 not, for the same rename. The third (`run3-*`), the marker changed to a trailing comment: eighteen consistent — row 3 turned only the tool-args old case, as it should, and its required list still named the request model's. The fourth (`run4-*`): nineteen rows consistent — rows 2, 3, 4, 5 and 13 two red each, the other fourteen one each. The real tree untouched by every row.

**Review round 1 — FAIL (tree `595b3b7`; P2 ×1, P3 ×2, no P1; by its own count 16 calls; 30 tool parts in 7 tool-bearing messages by the export (`/tmp/opencode/s4e-probe/recount-r1.log`); the verdict not on the first line of its last message — 「[REASONING]」 at the second line, 「[/REASONING]」 at the 157th and 「VERDICT: FAIL」 at the 158th; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4e/oracle-round-1.md` (`wc -l` 228), byte-identical with it (`reports-identical.log`). It held the code, the tests, the registration and the matrix — the scope, the six keys with their bounds, the four request-model bounds with both greps empty and no validator reading the singleton, the mirror and the aggregate validator, the stream pair with the `min` kept, the six constants gone, every bare statement of §1.10 with its own two sweeps, `W2`, `W6` and `W7` read whole, the discipline scan, the matrix's four runs with their red counts, §6 number by number but two sentences —, and it ran the eight matrix files (180 passed) and the checker. Three findings, each checked against the carriers before it was acted on and each true:

1. **P2 — 「proves each of its eight reader cases red under the mutation §4.3 names for it」:** the first report's lines 107-109 show the implementer flipped the compare for `W2`, `W3` and `W4` — a different mutation from the 「admits an over-cap value」 of §4.3; only five of the eight were proven under the named one. *Corrected* above, in the delivery's first sentence; the named mutations are the matrix's.
2. **P3 — the rows file's docstring said 「九个测试文件」 where `TESTS` lists eight** (a local file, outside the tracked tree). *Corrected* there.
3. **P3 — the matrix's first-run sentence said rows 2, 3 and 4 turned 「the re-pointed old case」;** row 3 turned both old cases (`failed=3`). *Corrected* above.

It named as not checked: `LookAtRequestModel.question`'s field line — read by the main agent since: `mm_models.py:79` carries `default=None` and no `max_length`, the three `max_length` left in the two files being the speaker's 128 (twice) and the instruct text's 2000; whether any call of the implementer was refused, the export holding message texts only — weighed above; the kept report's first version; the book's §1 references (carried by the checker); the two 「main」 figures (S4-d's verify-slice log); the anchor logs' edit count and the fourth run's per-row codes; the eleven cases beyond the three it read. No code, no test and no gate changed with these corrections.

**Review round 2 — PASS (tree `e6399e3`; P3 ×2, no P1 and no P2; by its own count 9 calls; 21 tool parts in 6 tool-bearing messages by the export (`/tmp/opencode/s4e-probe/recount-r2.log`); the verdict on the first line of its last message; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4e/oracle-round-2.md` (`wc -l` 50; its 23rd line carries a reasoning tag inside a restated quote), byte-identical with it (`reports-identical.log`). It held the three corrections of the first round — each against its carrier —, the round-1 record clause by clause with the main agent's two answers read for itself (`mm_models.py:79` and the three `max_length` left), the Status line as to the three corrections, the scope, and it ran the eight matrix files (180 passed) and the checker; of the claims the tree does not support it named none. Two findings, each checked before it was acted on and each true:

1. **P3 — the rows file's docstring still described the first two runs' method, 「改名」, where the third run replaced it with a trailing comment** (a local file, outside the tracked tree). *Corrected* there.
2. **P3 — the Status line said the first round's three findings were corrected in this book; one of them landed in the local rows file.** *Corrected* in the Status line.

It named as not checked: whether the implementer's own scratch edit for `W7` covered both connectors (its report names one edit; the matrix's row 8 carries two, and its fourth run is the carrier); the export beyond its message 66; the intake figure 「thirty-two files」; the checker's own body; the rows file beyond its twelfth row and the fourth run's per-row codes; what the first round held. No code, no test and no gate changed with these corrections.

**Passing round.** The second dispatch, on `e6399e3`; the code it covers is at `d4fafda`. After the passing round the tree changed by this record alone; from here it changes only — once the pull request is open — by the slice's record in the ledger.
