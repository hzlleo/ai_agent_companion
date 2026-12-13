# T59 — a URL that carries credentials is refused at every validation of base_url

## 0. Summary

- **The decision.** A model entry's or a search provider's `base_url` that carries userinfo (`https://user:password@host/v1`) is refused at validation, by the criterion the extension tools' URL rule already uses — the user's choice 甲, in the words 「带凭据的合法网址现在被原样保存并返回：甲 。」 (`docs/LEDGER.md` §4 「T59 修法拍板」, 2026-12-13). Nothing is written and nothing is echoed.
- **Measured before the fix** (§1): the four management write paths return 200 and echo the URL; it is stored in `config.yaml` and in the write-before backups; the two entry models accept it — and accept a non-http URL; a `config.yaml` that carries it loads, and the wizard's judgement passes it.
- **The design** (§2): one criterion, `url_has_userinfo`, beside `binding_target` in `config/model_entry.py`. The two entry models refuse through it — the layer every construction path goes through. The four validators of the management plane refuse through it — so a submitted URL never reaches a later path. The search section's loader and rebuild hook stop rendering pydantic's raw text, which carries the input dump: the refusal itself must not echo what it refuses. The frontend's form check is aligned with the rule it already claims to follow. Two backend documents, one field table and the README's upgrade notes state the rule.
- **An upgrade consequence, for the user to know.** A `config.yaml` that already carries such a URL is refused at startup, and no message carries a part of the URL. What the terminal shows differs by section (§6): for a search provider the last line names the field and the rule; for a model entry it is the generic line every entry fault gets — the entry and the rule are in the exception's `details`, which the terminal does not print — and the wizard's first judgement on the standing file names both.
- **Cases** (§4): sixteen backend cases, U1–U16, and two frontend cases; twelve mutation rows, ten backend and two frontend.

## 1. Measured before the fix (main agent; tree `4e116fc`)

**1.1 The management plane.** `probe_pre.py` ran the real models router and the real search router with the real exception handlers in-process, on a scratch directory that was removed at the end (`probe_pre.log`). The URL was `https://alice:s3cret@example.com/v1`, then `https://bob:hunter2@example.com/v1` for the two updates.

| Request | What came back |
|---|---|
| create a model entry | 「[A model create] status=200 secrets_in_body=['s3cret']」; the masked list: 「[A model list] status=200 echoed=['https://alice:s3cret@example.com/v1']」 |
| update a model entry (`PUT /api/v1/models/entries/{name}`) | 「[B model update] status=200 secrets_in_body=['hunter2']」 |
| create a search provider | 「[C search create] status=200」; the list: 「[C search list] status=200 secrets_in_body=['s3cret']」 |
| update a search provider (`PUT /api/v1/search/providers/{name}`) | 「[D search update] status=200 secrets_in_body=['hunter2']」 |

On disk: 「[A model stored in config.yaml] ['https://bob:hunter2@example.com/v1']」 and 「[C search stored in config.yaml] ['https://bob:hunter2@example.com/v1']」; of the four write-before backups, three carry a secret (「secrets in the other files:」 names them). The only refusal today is the scheme: 「[G model create, non-http] status=400 message='请求校验失败'」, the same for the update and for the search create; the handler's log line (`app/middleware/error_handler.py:76`) carries `loc`, `msg` and `type` and no input.

**1.2 The config side.** The same probe: 「[E startup load of a config.yaml carrying credentials] loads=True」; 「[F wizard judgement of a file carrying credentials] ok=True」; 「[G2 LlmModelEntry base_url with credentials] accepted=True」 and 「[G2 SearchProviderEntry base_url with credentials] accepted=True」 — and 「[G2 LlmModelEntry base_url non-http] accepted=True」, 「[G2 SearchProviderEntry base_url non-http] accepted=True」. The entry models read `base_url` for non-empty only (`config/model_entry.py:124-141`, `_strip_non_empty`); `SearchProviderEntry` fills the kind's default when it is empty (`config/models.py:2250`).

**1.3 What the criterion sees.** The extension tools' rule is one line, `parsed.username is not None or parsed.password is not None` (`config/models.py:2413`). `probe_edge.py` and `probe_criterion.py` gave it every form below, on python 3.12.16 (`probe_edge.log`, `probe_criterion.log`; 「true cases: 15 | false cases: 16 | wrong: []」).

- **True — refused, fifteen forms:** `https://alice:s3cret@example.com/v1`; a user name alone (`https://alice@example.com/v1`); a password alone (`https://:s3cret@example.com/v1`); an empty userinfo (`https://@example.com/v1` — the user name reads as the empty string, not as absent); an upper-case scheme (`HTTPS://alice:s3cret@example.com/v1`); a percent-encoded user name and password (`https://al%40ice:p%40ss@example.com/v1`); a literal IP with a port (`https://alice:s3cret@192.168.1.10:8000/v1`); two `@` signs (`https://alice:s3cret@example.com@evil.example/v1` — the last one separates the host); no host at all (`https://alice:s3cret@/v1`); no scheme (`//alice:s3cret@example.com/v1`); another scheme (`ftp://alice:s3cret@example.com/v1`); a leading space before the scheme; a tab and a line feed inside the password (`https://alice:s3c`, the character, `ret@example.com/v1`); a NUL inside the user name (`https://`, the character, `alice:s3cret@example.com/v1`). `urlparse` strips the leading space and removes the tab and the line feed before it reads the authority; the NUL it keeps — the user name reads as the character followed by `alice`, which is present.
- **False — not refused, fifteen forms here and the one below that raises — sixteen answered no in all:** an `@` in the path, the query or the fragment only (`https://example.com/users/@me`, `https://example.com/v1@x`, `https://example.com/@alice`, `https://example.com/v1?a=b@c.com`, `https://example.com/v1?next=https://alice:s3cret@x/v1`, `https://example.com/v1?u=alice%3As3cret%40x`, `https://example.com/v1#alice:s3cret@x`); `https://example.com/v1/`; `http://localhost:8000/v1`; an IPv6 literal host (`https://[::1]:8000/v1`); no authority (`https:///v1`); an oblique form that also reads as having no authority (`https:x//alice:s3cret@example.com/v1`, as it does for the extension tools' rule today); the empty string; a value with no scheme (`example.com/v1`, `not-a-url`).
- **One form raises.** `urlparse` itself raises `ValueError` for `https://[::1]:8000@evil.example/v1`: the bracketed text is not the host, and python checks a bracketed authority. The two `_validate_http_base_url` functions and the extension tools' validator call `urlparse` before any criterion, so this form is refused there today by python's own text. The entry models do not parse the URL at all — a criterion that raised would make them refuse this form with a text of python's, a change nobody asked for. So the criterion answers 「no」 when `urlparse` cannot read the value, and each layer keeps the behaviour it has for that form.

**1.4 How a refused value is rendered today.** `probe_echo.py` (`probe_echo.log`).

- **The search section's loader** (`load_search_config`, `config/search_registry.py:205-212`): a provider with `max_results: 99` gives 「[P1 search loader, a provider out of range] type=BusinessException cause=ValidationError」 and a message of 「search 段解析失败: 1 validation error for SearchConfig\nproviders.0.max_results\n  Input should be less than or equal to 20 [type=less_than_equal, input_value=99, input_type=int]」 — pydantic's whole text, with the input dump, in the message and in `details["reason"]` (「input_value in message=True in reason=True in str=True」). The two catches above it in the same function carry no input: a read failure renders through `rejection_reason` (`:178-180`), a parse failure through `yaml_failure_reason` (`:184-186`).
- **The search section's rebuild hook** (`_rebuild_runtime_from_yaml`, `config/search_registry.py:238-252`): the same file gives 「[P2 search rebuild hook, the same file] type=ValidationError cause=None」 — the raw pydantic exception, which the base class turns into the response and the log (「input_value in message=True in reason=False in str=True」). The base class, `_persist_and_rebuild` (`config/section_admin.py:478-497`), logs with the traceback at `:482` and puts 「"reason": str(exc),」 into `details` at `:493`.
- **The llm section's loader**, for contrast: 「[P4 llm loader, an entry whose limits conflict] type=BusinessException cause=None」, message 「llm.models 中 1 个条目未通过模型校验（常见原因：能力字段缺失或不一致）」, and 「input_value in message=False in reason=False in str=False」. Every path that renders an entry fault of the llm section — the loader, the wizard's judgement, the back-fill's re-query — goes through `format_validation_reason` (`config/validation_reason.py:55`), which takes `loc` and `msg` and nothing else.
- **The models management plane**, an entry whose URL carries credentials and whose limits conflict: 「[P3 models create, credentials + conflicting limits] status=422 code='VALIDATION_ERROR'」, and `details["reason"]` begins with 「1 validation error for LlmModelEntry\n  Value error, max_input_tokens + max_output_tokens 不得超过 max_context_length [type=value_error, input_value=」 and goes on with the abbreviated dump of the submitted entry — `_validation_refusal` cuts pydantic's text at 300 characters (`config/registry_admin.py:120`). In this measurement pydantic's abbreviation cut before the URL (「secret in response text=False」).

**1.5 Where the rule lives today.**

- `backend/src/packages/harness/config/registry_admin_dtos.py` — `_validate_http_base_url` at `:38` (refusal at `:56`); `ModelEntryCreateDTO` at `:72` (`base_url` at `:98`, validator at `:129`); `ModelEntryUpdateDTO` at `:159` (`base_url` at `:190`, validator at `:214`).
- `backend/src/packages/harness/config/search_registry.py` — `_validate_http_base_url` at `:303` (refusal at `:321`); `SearchProviderCreateDTO` at `:325` (`base_url` at `:343`, validator at `:391`); `SearchProviderUpdateDTO` at `:423` (`base_url` at `:443`, validator at `:480`); the entry constructions of the management plane at `:693` and `:762`.
- `backend/src/packages/harness/config/model_entry.py` — `LlmModelEntry` at `:74`, `base_url` at `:108`.
- `backend/src/packages/harness/config/models.py` — `SearchProviderEntry` at `:2210`, `base_url` at `:2232`; the extension tools' `_validate_url_scheme` at `:2397`.
- `frontend/src/pages/models/modelsFormModel.ts` — `isValidHttpBaseUrl` at `:115`, whose comment at `:114` says it is aligned with the backend's `_validate_http_base_url`; it reads `return (parsed.protocol === 'http:' || parsed.protocol === 'https:') && parsed.host !== ''` and passes a URL that carries credentials. Its message is at `:158`: 「API 基础 URL 必须为 http(s) URL（如 http://127.0.0.1:8001/v1）」. The frontend has no form for search providers.
- Tests that state the rule today: `tests/unit/test_models_api.py` — `test_create_entry_invalid_payloads_400` at `:266`, `test_update_entry_invalid_base_url_400` at `:339`, `test_a_rejected_base_url_is_not_echoed_in_the_400_body` at `:363`; `tests/unit/test_search_api.py` — `test_create_invalid_base_url_rejected` at `:198`, `test_a_rejected_provider_field_is_not_echoed_in_the_400_body` at `:225`. Every URL with credentials in them is an `ftp://` one (`ftp://alice:s3cret@example.com/v1` at `:351` and `:353` of the first file; `ftp://bob:hunter2@example.com/v1` at `:218` and `:219` of the second), refused today by the scheme; the two tests assert the message 「Value error, base_url 必须为 http(s) URL」 for every parameter. No test anywhere offers `https://user:pass@host/v1`.
- Documents: `docs/backend/llm.md` — 「`base_url` 须 http(s) URL」 at `:742` and 「校验（DTO：http(s) / 非空 / extra=forbid；服务：唯一 409 / 存在 404 / 删除守卫 409）」 at `:797`; `docs/backend/config.md` — the field table's 「API 基础 URL（含 `/v1`）」 at `:191`; `docs/backend/search.md` — no sentence states a rule for `base_url` (「## 管理 API」 at `:204`). `docs/backend/tools.md:126` states the extension tools' own rule, 「URL 禁止 userinfo（`http://user:pass@host`）。」, and stays as it is.

## 2. Design

**2.1 One criterion.** `config/model_entry.py` gains, beside `binding_target` (`:199`):

```python
BASE_URL_USERINFO_MESSAGE: Final = "base_url 不支持 userinfo（密钥请经 api_key_env 指向的环境变量提供）"


def url_has_userinfo(value: str) -> bool:
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.username is not None or parsed.password is not None
```

It is the extension tools' line moved into a function (§1.3), and `_validate_url_scheme` calls it in place of its own condition; the validator's three messages and its two tests do not change. 「同口径」 is then a fact of the code, not of a reading. Its password clause is redundant on every form — a password never comes without a user name, even an empty one — and stays because the line is the extension tools' verbatim; a mutation that drops it was measured and turns nothing red (§6).

**2.2 The two entry models — the root.** `LlmModelEntry` gains a second field validator on `base_url`, after `_strip_non_empty` so that it reads the stripped value; `SearchProviderEntry` gains one that lets an empty value through, as the kind's default is filled in after. Both raise `ValueError(BASE_URL_USERINFO_MESSAGE)`. The message names the field and the rule, and where the secret goes — both kinds of entry take their key from the variable `api_key_env` names — and no part of the value. After this: startup, the hot rebuild of either section, the wizard's judgement and its back-fill all refuse such a file, each through the loader's own shape (§1.4, the llm loader). No scheme rule is added at this layer — a non-http URL is accepted there today and still is (§5).

**2.3 The four validators of the management plane.** The two `_validate_http_base_url` functions refuse after their scheme check, with the same message. The two layers are both needed. The DTO refusal is the one that answers the request — 400, 「请求校验失败」, one error of `value_error` at `body.base_url` — before anything is persisted, and it is what keeps a submitted URL out of every later path: the models plane renders an entry-level refusal with the entry dump (`_validation_refusal`, §1.4), and the search plane does not map an entry-level refusal at all (`config/search_registry.py:693`, `:762`). The entry models are what refuse the file that was edited by hand.

**2.4 The search section's two failure paths.** The refusal of a credentials URL must not echo it.

- `load_search_config`: the catch of the entry validation takes its reason from `rejection_reason(exc)` and its cause from `rejection_cause(exc)`, in the message and in `details["reason"]`; the prefix 「search 段解析失败: 」 stays. It takes the shape the two catches above it have: a rule-only reason, and for a validation error no cause. For the file of §1.4 the message then reads 「search 段解析失败: providers.0.max_results: Input should be less than or equal to 20」, and for a credentials URL 「search 段解析失败: providers.0.base_url: Value error, 」 followed by the rule; `__cause__` is `None`.
- `_rebuild_runtime_from_yaml` calls `load_search_config(path=yaml_path)` instead of validating the section itself. The base class (`config/section_admin.py`) is not touched: it already puts `str(exc)` into the response, and `str` of a `BusinessException` is its message.

**2.5 The wizard — nothing to change.** The wizard never asks for a model entry's `base_url`: it copies `config.yaml` from the template and asks only for the three capability fields, judging each answer through the entry model (`wizard_limits.py`, `_validate_entry`) and the standing file through the loader; every text goes through `format_validation_reason`. The URL a user does type there is the `.env` default endpoint (§5).

**2.6 The frontend's form check.** `isValidHttpBaseUrl` keeps its contract — a boolean, false for what the backend refuses — and returns false when `parsed.username !== ''` or `parsed.password !== ''`. `validateEntryForm` tells the two refusals apart: the http(s) message stays for a URL without scheme or host, and a URL that carries credentials gets 「API 基础 URL 不能携带凭据（user:pass@）——密钥请经 API Key 环境变量名提供」. The form's parser was then run on the thirty-one forms of §1.3 (`probe_whatwg_all.js`, `probe_whatwg_all.log`, Node 22). The form and the management plane agree on the outcome of twenty-eight: the eleven credential forms the parser can read get the credentials message, the three without a host or without an http(s) scheme get the http(s) message, the empty string, `example.com/v1` and `not-a-url` likewise, the bracketed form gets the credentials message — and the plane refuses every one of them; ten ordinary URLs pass on both sides. They disagree on three. `https://@example.com/v1` is the one the rule of this slice makes matter: the parser gives the empty string for its user name (「"https://@example.com/v1" protocol=https: host=example.com username="" password=""」), where python's reads it as present — the form passes it and the server refuses it; the exception is written where the code is. The other two are older than this slice, a difference between the two parsers: `https:///v1` and `https:x//alice:s3cret@example.com/v1` have no authority to python's `urlparse`, which refuses them in `_validate_http_base_url` with the scheme message, and a host to the WHATWG parser, which passes them.

**2.7 Documents.** `docs/backend/llm.md:742` and `:797` state the rule next to the scheme; `docs/backend/config.md:191` states it in the field's cell, since the rule now holds at load; `docs/backend/search.md` gains the rule where the management API is described (`:204`). `README.md`'s second upgrade note (`:78`) gains a sentence: a `base_url` with userinfo — a model entry's or a search provider's — is refused from now on, at startup as at the management plane, and no message carries a part of the value; the credentials belong in the variable `api_key_env` names. The sentence says what the terminal shows in each section, as §6 measures it, and where the entry and the rule can be read when the terminal's last line is the generic one. The four DTO class docstrings state the rule in their `base_url` line. The contract fixture `frontend/src/test/contract/dtoSchemas.json` embeds those class docstrings verbatim — the first version of this book said the fixture would not change, which was wrong — so the main agent regenerates it with `pixi run export-dto-schemas`: two lines change, the descriptions of the two model-entry DTOs; the search-provider DTOs are not in the export registry (`scripts/export_dto_schemas.py:385-386`). The fields' own descriptions and constraints do not change.

## 3. Whitelist

Backend source: `backend/src/packages/harness/config/model_entry.py` (the constant, the criterion, the validator, `__all__`); `backend/src/packages/harness/config/models.py` (the import line at `:86`, the `SearchProviderEntry` validator, the one call in `_validate_url_scheme`); `backend/src/packages/harness/config/registry_admin_dtos.py` and `backend/src/packages/harness/config/search_registry.py` (`_validate_http_base_url`; in the second also the catch of the entry validation and the rebuild hook; the docstrings that state the rule).

Backend tests: `tests/unit/test_config_model_entry.py`, `tests/unit/test_search_settings.py`, `tests/unit/test_models_api.py`, `tests/unit/test_search_api.py`, `tests/unit/test_config_loader.py`, `tests/unit/test_search_registry_admin.py`, `tests/unit/test_config_wizard.py`.

Documents: `docs/backend/llm.md`, `docs/backend/search.md`, `docs/backend/config.md`, `README.md`.

Frontend: `frontend/src/pages/models/modelsFormModel.ts`, `frontend/src/pages/models/modelsFormModel.test.ts`; `frontend/src/test/contract/dtoSchemas.json` — regenerated by the main agent only (§2.7), never edited by hand.

Not allowed: `section_admin.py`, `registry_admin.py`, `validation_reason.py`, `loader.py`, `wizard.py`, `wizard_limits.py`, `error_handler.py`; `tests/unit/test_extension_models.py`; any DTO field definition; every baseline except the assertion baseline, which the main agent refreshes; git.

## 4. Cases, matrix, gates

**4.1 Cases.** Each new case asserts structure and machine values — the error's `loc` and `type`, a status, bytes, the absence of the two secrets — and no sentence: the word `userinfo` and field names are the only tokens it looks for inside a message. U7 and U8 extend two cases that already assert the exact `msg` for every parameter, and they keep that equality — the scheme message for the four old parameters and, for the two new ones, 「Value error, 」 before the shared constant: a shipped-copy equality, not a sentence retyped. Keep the prose-pin count at 71. U1, U3, U4 and U5 are parametrized; the list of each is the measured list of §1.3.

| Id | Where | What it pins |
|---|---|---|
| U1 | `test_config_model_entry.py` | `url_has_userinfo` on the fifteen forms of the true list and the sixteen of the false list — 31 instances |
| U2 | `test_config_model_entry.py` | `LlmModelEntry` refuses `https://alice:s3cret@example.com/v1`: one error, `loc == ("base_url",)`, `type == "value_error"`, the word `userinfo` in `msg`, neither `alice` nor `s3cret` in it |
| U3 | `test_config_model_entry.py` | `LlmModelEntry` accepts an `@` in the path and in the query — two instances |
| U4 | `test_config_model_entry.py` | `LlmModelEntry` refuses credentials under any scheme and inside surrounding whitespace (`//…`, `ftp://…`, with a leading and a trailing space) — three instances |
| U5 | `test_search_settings.py` | `SearchProviderEntry`: an empty `base_url` passes and takes the kind's default; a credentials URL is refused as in U2; `https://example.com/users/@me` passes — three instances |
| U6 | `test_models_api.py`, `test_search_api.py` | The four DTOs: a credentials URL is refused as in U2 (`None` still passes the two update DTOs); `https://example.com/users/@me` and `https://example.com/v1?a=b@c.com` pass the two create DTOs |
| U7 | `test_models_api.py` | `test_a_rejected_base_url_is_not_echoed_in_the_400_body` gains `create-https-with-credentials` and `update-https-with-credentials`, each with its expected `msg` as a parameter: 400, `code == "VALIDATION_ERROR"`, one error at `["body", "base_url"]` of `value_error`, neither secret in the response text |
| U8 | `test_search_api.py` | The same two parameters for `test_a_rejected_provider_field_is_not_echoed_in_the_400_body` |
| U9 | `test_models_api.py`, `test_search_api.py` | Through the real routers, on a scratch directory: the four requests of §1.1 with a credentials URL each return 400; `config.yaml` has the same bytes before and after; the directory has no new file; the two list responses contain neither secret |
| U10 | `test_config_loader.py` | `load_all_config` on a `config.yaml` whose entry carries a credentials URL: `BusinessException`, `CONFIG_INVALID`, the refusal names the entry's index and name and the word `userinfo`, `__cause__ is None`, neither secret in `message` nor in `details` |
| U11 | `test_search_registry_admin.py` | `load_search_config` on a `config.yaml` whose provider carries a credentials URL: `BusinessException`, `CONFIG_INVALID`, `details["reason"]` names `providers.0.base_url` and `userinfo`, `__cause__ is None`, neither secret in `message` nor in the reason |
| U12 | `test_search_registry_admin.py` | `load_search_config` on the provider with `max_results: 99`: `message` and `details["reason"]` name `providers.0.max_results` and carry neither `input_value` nor `errors.pydantic.dev`; `__cause__ is None` |
| U13 | `test_search_registry_admin.py` | `_rebuild_runtime_from_yaml` on the file of U11 raises the `BusinessException` of U11, not a `ValidationError` |
| U14 | `test_models_api.py` | `RegistryAdminService()._rebuild_from_disk` (`config/registry_admin.py:247`) on the file of U10 raises `BusinessException`, `CONFIG_INVALID`, neither secret in `message` nor in `details` |
| U15 | `test_config_wizard.py` | `judge_back_fill_text` on a text whose entry carries a credentials URL — the entry named differently from the judgement's label: `ok is False`, the message names the entry and `userinfo`, neither secret in it |
| U16 | `test_extension_models.py` | No change: `test_url_scheme_rejected` and `test_url_userinfo_and_secret_query_rejected` are the regression anchor of 「同口径」 |
| F1 | `modelsFormModel.test.ts` | `isValidHttpBaseUrl`: `https://alice:s3cret@example.com/v1` and `https://:s3cret@example.com/v1` are false; `https://example.com/users/@me` is true |
| F2 | `modelsFormModel.test.ts` | `validateEntryForm` with a credentials URL: `errors['base_url']` names credentials; with `ftp://example.com` it still names http(s) |

U9 needs the routers and a scratch directory: take the shape of `test_models_api.py`'s `client` and `config_dir` fixtures. U14 constructs `RegistryAdminService()` directly, as `test_models_api.py:484` does, and U10 sits beside `test_load_config_yaml_invalid_entry_raises` (`tests/unit/test_config_loader.py:268`).

**4.2 Matrix.** Twelve rows; each names the cases that must turn red when the mutation is applied. The counts are in §6.

| Row | Mutation | Must turn red |
|---|---|---|
| 1 | `url_has_userinfo` returns `False` | U1, U2, U4, U5, U6, U7, U8, U9, U10, U11, U13, U14, U15, `test_url_userinfo_and_secret_query_rejected` |
| 2 | the criterion drops its user-name clause | U1 (`https://alice@example.com/v1`, `https://@example.com/v1`) |
| 3 | the criterion reads presence as truth (`bool(parsed.username) or bool(parsed.password)`) | U1 (`https://@example.com/v1`) |
| 4 | `LlmModelEntry`'s validator returns the value | U2, U4, U10, U14, U15 |
| 5 | `SearchProviderEntry`'s validator returns the value | U5, U11, U13 |
| 6 | `registry_admin_dtos._validate_http_base_url` without its credential clause | U6 (the two model DTOs), U7, U9 |
| 7 | `search_registry._validate_http_base_url` without its credential clause | U6 (the two search DTOs), U8, U9 |
| 8 | `load_search_config` back to `str(exc)` and `from exc` | U11, U12, U13 — the rebuild hook goes through the loader |
| 9 | the rebuild hook back to the raw `SearchConfig.model_validate` | U13 |
| 10 | `_validate_url_scheme` without its userinfo refusal | `test_url_userinfo_and_secret_query_rejected` |
| 11 | frontend: `isValidHttpBaseUrl` without its credential clause | F1 |
| 12 | frontend: `validateEntryForm` without its credential branch | F2 |

The frontend writes the credential clause twice — in the exported function and in the form's validation, which tells two refusals apart — so each has its case and its row.

**4.3 Gates.** Backend: `pixi run lint`, `typecheck`, `comment-gates`, `coverage-gates` (the whole suite, 24 groups), `docs-truth`, `doc-counts`, the prose pin (71), the sync-test ratchet (every new case `async def`), and the root `gates`. Frontend: lint, the tests with coverage, the build. The assertion baseline is refreshed by the main agent with the backend's python.

## 5. Not in this slice

Measured on `4e116fc`; for the user, or for a later slice.

- **The `.env` default endpoint** (`LLM_BASE_URL`, `LlmEndpointConfig.base_url`, `config/models.py:436`) has no URL rule at all, and the wizard reads it with `.strip()` only (`config/wizard.py:199`). It is not a model entry; the decision does not name it.
- **`_validation_refusal`** (`config/registry_admin.py:120`) puts pydantic's abbreviated dump of the submitted entry into the 422 reason (§1.4). It is for a conflict of capability fields; a credentials URL no longer reaches it.
- **Search create and update** (`config/search_registry.py:693`, `:762`) do not map an entry-level refusal; no request reaches it while the DTO and the entry rules agree.
- **The entry models accept a non-http URL** (§1.2). No scheme rule is added there.
- **`https:x//alice:s3cret@example.com/v1`** reads as having no authority to the criterion — the extension tools' rule reads it so today.
- **pydantic's 「Value error, 」 prefix** — as before.
- **The llm section's startup failure for an entry fault is the generic line** 「llm.models 中 1 个条目未通过模型校验（常见原因：能力字段缺失或不一致）」 — the entry and the rule are in `details`, which the terminal does not print (§6, the real startup). Older than this slice, which gives it one more way to appear; for the ledger.

## 6. Record of the work and the review rounds

**Status.** Implemented on the tree that carries this record; the review has not begun. Measured before the fix on `4e116fc`.

**The delivery** (one implementer, deep-low, 22 minutes; seventeen files, all inside §3). The criterion and its message, the two entry models' validators, the four DTO validators, the search section's loader catch and rebuild hook, the frontend's form check, U1–U16 and F1–F2, and the five documents. Its report is not archived — the session store had cleared it when the main agent came to file it, and the probe's clean-up had removed the local copy; the main agent had read it whole before that, and its three points, on which it was right, are these:

1. **The contract fixture embeds the DTO class docstrings.** The book forbade the fixture and asked for the DTO docstrings in the same breath. The implementer kept the fixture and left the four class docstrings as they were. The main agent settled it the other way (§2.7): the rule in the four `base_url` lines, the fixture regenerated — two lines differ, the descriptions of the two model-entry DTOs.
2. **The book's first true form was wrong.** 「`user:password@`」 reads as having no authority on python 3.12.16; the first measured form is `https://alice:s3cret@example.com/v1`.
3. **The book described the thirty-one forms in prose** and named sixteen of them; the implementer rebuilt the rest for U1 and said so. The main agent replaced its two lists with the measured ones, and §1.3 now lists all thirty-one.

**The main agent's changes after the delivery.** The U1 lists; the four DTO class docstrings and the fixture; U15's entry is named `cred-entry` — it was `probe`, the judgement's label as well, so the assertion could not tell the entry's name from the label; and, from the tests' comments and docstrings, a section banner, the slice id and the case codes — from the two frontend `it` titles in the commit after.

**Where the delivered code stands**, on the tree that carries this record: `config/model_entry.py` — the message at `:227`, `url_has_userinfo` at `:232` with its line at `:251`, the validator of `LlmModelEntry` at `:148`; `config/models.py` — the validator of `SearchProviderEntry` at `:2257`, the call in `_validate_url_scheme` at `:2442`; `config/registry_admin_dtos.py` and `config/search_registry.py` — `url_has_userinfo(stripped)` at `:65` and at `:327`; `config/search_registry.py` — the loader's catch from `:209` to `:214`, the hook's one line at `:254`; `frontend/src/pages/models/modelsFormModel.ts` — `parseHttpBaseUrl` at `:115`, `isValidHttpBaseUrl` at `:136`, the message at `:178`.

**Verified** on the same tree: the seven test files of §3, the regression anchor and the fixture's test — 494 passed; `lint`, `typecheck` (238 files), `comment-gates` (0 violations), the prose pin (71), the sync ratchet, `docs-truth`, `doc-counts` and the root `gates` exit 0; the frontend's lint, tests (「Tests  739 passed (739)」) and build exit 0. The assertion baseline, refreshed with the backend's python: 257 files, 「asserts=12173」, 「raises=923」 — 12071 and 911 before.

**Measured after the fix** (`probe_post.py`, `probe_post.log` — the real routers, the real loaders, the real hooks; scratch directories removed at the end):

- **The management plane.** A model entry's create and update, a search provider's create and update, each with a credentials URL, and the two creates with an empty userinfo: six times 「status=400 code='VALIDATION_ERROR' secrets_in_text=[]」, one error each — 「loc=['body', 'base_url'] type=value_error」 and the rule. 「[config.yaml] bytes identical: True | files identical: True」; the two lists carry no secret. A URL with an `@` in the path and one with an `@` in the query are still created (「status=200 code='200'」).
- **The llm section.** The startup load and the rebuild hook on a file with a credentials URL: `BusinessException`, 「cause=None」, `details` naming the entry — 「{"name": "cred", "index": 0, "reason": "base_url: Value error, base_url 不支持 userinfo（密钥请经 api_key_env 指向的环境变量提供）"}」 — and no secret. The wizard's judgement: 「ok=False」, the entry named.
- **The search section.** The loader and the rebuild hook on that file: 「search 段解析失败: providers.0.base_url: Value error, base_url 不支持 userinfo（密钥请经 api_key_env 指向的环境变量提供）」, cause `None`; on the out-of-range provider: 「search 段解析失败: providers.0.max_results: Input should be less than or equal to 20」 — the two texts §2.4 predicted, now measured.
- **The entry models** refuse the credentials URL and the empty userinfo, accept an `@` in the path, and accept the bracketed form (「accepted=True」 — the criterion answers no; the management plane refuses that form by its own `urlparse`).

**The matrix** (§4.2), with the sandbox executors of `.omo/handoff/t59/` (`rows_t59.py` with `build_t59.py` for the backend, `rows_fe.py` with `fe_engine.py` for the frontend; the real tree untouched throughout). The baselines: backend on `7973fc5` — 「baseline: rc=0 failed=0 passed=494 unmapped=[]」; frontend on `fc5695a` — 「baseline: rc=0 failed=0 passed=43 unmapped=[]」. The rows on `fc5695a` (`matrix-run3.log`, `matrix-fe-run1.log`): twelve rows, none mismatched — 「rows=10 rows_mismatched=0」 with 34, 2, 1, 7, 3, 4, 4, 3, 1 and 1 red; 「rows=2 rows_mismatched=0」 with 1 and 1.

Two rows were written wrong the first time (`matrix-run1.log`) and corrected before the run above. Row 2 dropped the criterion's password clause and turned nothing red: the clause is redundant, as §2.1 now says; the row now drops the user-name clause. Row 9's text lacked the `global` line, so the hook's assignment went to a local name — a different defect, which turned ten cases of the search registry red as well; the row now carries the pre-fix code verbatim. Row 8 turns U13 red as well as U11 and U12, since the rebuild hook goes through the loader.

`fc5695a` differs from `7973fc5` in two frontend test titles only: the case codes were removed from the two `it` names, as they had been from the backend docstrings in `7973fc5`.

**Review round 1 — FAIL (tree `28f81d2`; P2 ×2, P3 ×5; 18 minutes; 34 tool calls against a budget of 30, which the reviewer named).** Its report is kept verbatim in `.omo/handoff/t59/oracle-round-1.md`. It confirmed the scope, the criterion and the two entry models, the four validators, the search section's two paths, the sixteen cases and the two frontend cases, the five documents and the two-line fixture, its own run of the nine files (494 passed), `lint`, `typecheck`, the probe, the book's references, and §6's numbers against the logs. Seven findings, all on wording — five the book's, two the frontend's comments — and one question it left open, which the main agent then measured:

1. **P2 — §1.3 said `urlparse` strips or removes the three whitespace forms.** False for the NUL: the user name reads as the character followed by `alice`. *Corrected.*
2. **P2 — §2.6 said every other form reads as the criterion does**, on a log of twelve forms. *Corrected* with a run of the form's parser on all thirty-one — and corrected again after the second round, which found the first count wrong: the form and the management plane agree on twenty-eight (§2.6).
3. **P3 — §0 said the startup message names the entry and the rule.** The llm loader's `message` is the generic line; the entry and the rule are in `details`. The reviewer did not check how the terminal renders it. **Measured on the real startup path** (`probe_startup.py`, `probe_startup.log`: the real `create_app()` driven through uvicorn's own `Config` and `LifespanOn`, no socket bound, a scratch directory holding the `config.yaml`). A model entry with a credentials URL: 64 lines on stderr, the last of them 「packages.harness.core.errors.BusinessException: llm.models 中 1 个条目未通过模型校验（常见原因：能力字段缺失或不一致）」, then 「ERROR: Application startup failed. Exiting.」 — and 「names base_url: False | names the rule: False | names the entry: False」, no secret. A search provider with one: 「packages.harness.core.errors.BusinessException: search 段解析失败: providers.0.base_url: Value error, base_url 不支持 userinfo（密钥请经 api_key_env 指向的环境变量提供）」 — the field and the rule named, no secret. An entry whose capability fields conflict gives the same generic line as the first: the shape is the loader's for every entry fault, older than this slice, and this slice gives it one more way to appear. *Corrected* in §0 and §2.7 and in the README's upgrade note, which now says what the terminal shows and where the entry and the rule can be read: the wizard's first judgement on the standing file — measured (`probe_wizard_point.log`): 「ok=False written=False」, its message naming `#0 cred`, `base_url` and the rule, no secret. The generic line itself is recorded in §5 for the ledger.
4. **P3 — §1.3's false list said sixteen and enumerated fifteen.** The sixteenth is the bracketed form of the next paragraph. *Corrected.*
5. **P3 — three cases pinned a message's prefix** through a module constant whose name carried the slice id, against the rule of §4.1 that a case never pins a sentence. *Corrected* the other way: the three equalities and the constant are gone; the cases keep the reason's location and rule, the absent secrets, and the absent input dump.
6. **P3 — the JSDoc of `validateEntryForm` listed the rule one step behind the code.** *Corrected.*
7. **P3 — the comment 「与后端 _validate_http_base_url 对齐」 did not name the one exception.** *Corrected:* the exception is written there.

Verified after the corrections, on the tree that carries this record: the nine files 494 passed; the assertion baseline refreshed again — 257 files, 「asserts=12170」, 「raises=923」, three equalities fewer; `lint`, `typecheck`, `comment-gates` (0 violations), the prose pin (71), the root `gates`, the frontend's lint and its 43 tests of the models pages exit 0. The matrix's rows 8 and 9, the rows whose cases changed, are run again on this commit and entered in the next record.

**Rows 8 and 9 again, on `028bf00`** (`matrix-baseline2.log`: 「baseline: rc=0 failed=0 passed=494 unmapped=[]」; `matrix-run4.log`): 3 and 1 red, 「rows=2 rows_mismatched=0」 — the three cases keep their grip without the equalities. The sentence that closed this record first said no other row reads a case that changed; the second round found it wrong — rows 1 and 5 list U11 and U13 — so all twelve rows were run again after that round's changes (below).

**Review round 2 — FAIL (tree `02ac402`; P2 ×3, P3 ×3; 17 minutes; 20 tool calls, the last `git status --porcelain`, empty).** Its report is kept verbatim in `.omo/handoff/t59/oracle-round-2.md`. It confirmed the corrections of findings 1, 3, 4 and 6 of the first round, the real startup path and the upgrade note against the logs, and §6's numbers against the logs. Six findings, all in the corrections of the first round:

1. **P2 — §2.6 and §6 counted the form's agreements with the server as thirty of thirty-one.** They are twenty-eight: of the twelve forms §2.6 called ordinary URLs, `https:///v1` and `https:x//alice:s3cret@example.com/v1` have no authority to python's `urlparse` — the management plane refuses them with the scheme message — and a host to the WHATWG parser, which passes them. A difference between the two parsers, older than this slice. *Corrected* in §2.6 and above.
2. **P2 — the record said no other matrix row reads a case that changed;** rows 1 and 5 list U11 and U13. *Corrected*: all twelve rows were run again after this round's changes.
3. **P2 — §4.1 said U12 pins the location in `message` as well as in the reason;** the case had lost that with the equality. *Corrected* in the case: its loop now looks for `providers.0.max_results` in both.
4. **P3 — U13 did not look for the rule in the reason,** weaker than the U11 it repeats. *Corrected* in the case.
5. **P3 — the JSDoc of `isValidHttpBaseUrl` named one exception under an unqualified 「aligned」.** *Corrected:* the exception is scoped to the rule of this slice, and the older difference of the two parsers is written beside it.
6. **P3 — §4.1's sentence that no case pins a message** stood against U7 and U8, which assert an exact `msg` per parameter. *Corrected* in §4.1: the equality of the two inherited cases is named for what it is.

Verified after this round's corrections, on the tree that carries this record: the nine files 494 passed; the assertion baseline refreshed again — 257 files, 「asserts=12172」, 「raises=923」; `lint`, `typecheck`, `comment-gates` (0 violations), the prose pin (71), the root `gates`, the frontend's lint and its 43 tests of the models pages exit 0. All twelve rows of the matrix were then run on this commit and are entered in the record that follows.
