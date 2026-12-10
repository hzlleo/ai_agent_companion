# Task book — A blank environment-variable name refuses to start: one rule, a clean error, and a template that does not ship the fault (T46)

## Summary (12 lines)

1. Scope: ledger T46 (P0) — a fresh install cannot import the configuration module. Seven fields hold the *name* of an environment variable that carries a secret (`SERVER_ADMIN_TOKEN_ENV`, `TELEGRAM_BOT_TOKEN_ENV`, `QQ_ACCESS_TOKEN_ENV`, `QQ_WEBHOOK_TOKEN_ENV`, `WECOM_SECRET_ENV`, `TOOLS_SANDBOX_TOKEN_ENV`, `TOOLS_BROWSER_SIDECAR_TOKEN_ENV`); the template ships them blank, the models require them non-empty, and the module evaluates them at import. Branch `fix/blank-env-names-fail-closed-t46` on main `ce0597e`; slice name `blank-env-names-fail-closed`.
2. The user's decision, verbatim: 「“SERVER_ADMIN_TOKEN_ENV 留空时配置模块导入即崩” 之后修为 Fail-Closed/Fail-Fast/拒绝启动。」 and, between a rule in code and a generator that never emits blank values, 「统一加规则」. So a blank name is neither "authentication off" nor a silent default: the service refuses to start, and the rule is written once for the whole class.
3. The root cause is a conflation. Both the template generator and the wizard decide that a key is a secret when its *name* contains `password` / `secret` / `token` / `api_key`. The seven keys hold names, not secrets, and they match. The generator therefore blanks their defaults; the wizard hides them as passwords.
4. The rule is declared once, as a type: a field typed `EnvVarName` holds the name of an environment variable. Three consumers read that declaration and none of them guesses from the key's spelling any more — the validation, the generator, the wizard.
5. Enforcement: no `Settings` instance can exist with a blank required name; whitespace counts as blank. Every production path goes through `Settings` — the module-level singleton and the isolated builder.
6. The clean face: importing the configuration module no longer constructs the singleton (so the wizard runs in a directory whose `.env` is broken), and the first access that finds the configuration invalid raises one named `CONFIG_INVALID` — the keys and what to fill — instead of pydantic's dump.
7. The template stops shipping the fault as a consequence of the same declaration: a name field's default is not a secret, so the generator emits it (`SERVER_ADMIN_TOKEN_ENV=ADMIN_AUTH_TOKEN`). The rule still stands — an operator who blanks a name by hand is refused.
8. The wizard treats a name field as an ordinary required field: shown in plain text, re-asked when left blank, and checked once more before anything is written; a violation exits 1 with the keys named and writes nothing.
9. Request-time behaviour does not change. The document comment 「空 = 开发/测试鉴权关闭」 — untrue since the field was written — is corrected: what switches authentication off is an empty token *value* behind a name that must be given.
10. Tests: twenty-two backend cases — three of them run a fresh interpreter in a controlled environment, so that the test root's hard overrides cannot hide the fault again; the template's shipped form and the wizard's own output are both fed through startup. The matrix has thirteen rows: eleven written before the implementation, two added at the review of the delivery.
11. Out of this slice: any other invalid value still crashes the import (the aggregator's field defaults are built at import — an observation, §7); the three follow-ups the user added on 2026-12-09 (the wizard's pre-fill and the faults outside the gap entries, the console's edit mode); the derived-limits work.
12. Commits as landed: ledger first (`d6b960f`), then this book, the implementation, the review records; the LEDGER slice record last.

---

## §0 Background and measured data

### §0.1 Why this is a P0

The T39 review found it and dated it: present on `main` since `f18092e`, identical before this branch. The main agent reproduced it with a probe (`/tmp/opencode/t46/probe_blank_names.py`): with the template's shipped values as the environment of an empty working directory, `import packages.harness.config.models` exits 1 (`string_too_short`); of the forty keys the template ships blank, exactly the seven name keys crash the import when blank, and the thirty-three others do not. The suite is blind to it: `backend/src/conftest.py:61, 167, 186–187, 202, 292, 305` hard-override the seven keys with names.

### §0.2 Measured facts (main agent; tree `ce0597e`)

**The seven fields.** All in `backend/src/packages/harness/config/models.py`, all `str` with a non-empty default and `min_length=1`:

| Class | Field | Declared default | Env key | Line |
|---|---|---|---|---|
| `ServerConfig` | `admin_token_env` | `ADMIN_AUTH_TOKEN` | `SERVER_ADMIN_TOKEN_ENV` | 204–208 |
| `TelegramSettings` | `bot_token_env` | `TELEGRAM_BOT_TOKEN` | `TELEGRAM_BOT_TOKEN_ENV` | 842–844 |
| `QqChannelSettings` | `access_token_env` | `QQ_ACCESS_TOKEN` | `QQ_ACCESS_TOKEN_ENV` | 940–942 |
| `QqChannelSettings` | `webhook_token_env` | `QQ_WEBHOOK_TOKEN` | `QQ_WEBHOOK_TOKEN_ENV` | 943–947 |
| `WecomChannelSettings` | `secret_env` | `WECOM_SECRET` | `WECOM_SECRET_ENV` | 998–1000 |
| `ToolsSandboxSettings` | `token_env` | `SANDBOX_TOKEN` | `TOOLS_SANDBOX_TOKEN_ENV` | 754–756 |
| `ToolsBrowserSidecarSettings` | `token_env` | `BROWSER_SIDECAR_TOKEN` | `TOOLS_BROWSER_SIDECAR_TOKEN_ENV` | 798–800 |

The one optional name field: `SeekDBSettings.password_env` (`str | None`, default `None`, line 520 — 「留空 = 继承权威库 DATABASE_PASSWORD」). Blank is legal there. (`LlmModelEntry.api_key_env`, line 2041, is a `config.yaml` field where blank means a local endpoint without authentication — not an environment setting, and not in this rule.)

**The untrue description.** `admin_token_env`'s description (`models.py:207`) says 「空 = 开发/测试鉴权关闭；生产 ENV=prod 强制非空」. It reaches three places as text: the template comment (`backend/.env.example:25`), the generated docs table, the wizard's label. What actually switches authentication off is an empty token *value* behind the name: `auth_policy.resolve_admin_token` (`auth_policy.py:33–46`) is `os.environ.get(settings.server.admin_token_env, "").strip()`, and the existing tests say so (`test_admin_auth.py:121`, `test_auth_policy.py:87`, `test_channels_qq_api.py:178` — 「token 环境变量为空：鉴权关闭」). No test asserts that a blank *name* switches anything off.

**A fail-open edge the rule closes.** `min_length=1` admits a whitespace-only name; `resolve_admin_token` then asks `os.environ` for `"  "`, gets `""`, and authentication is off without a word — outside `ENV=prod`, where `ensure_auth_policy` forces the token. The same shape serves the QQ webhook and the sandbox tokens.

**Construction happens at import, twice over.** `Settings` (`models.py:1599–1693`) declares every sub-configuration as a field default evaluated when the class body runs — `server: ServerConfig = ServerConfig()` and twenty more, `ChannelsSettings` itself holding `TelegramSettings()` and its siblings the same way — and line 1695 is `settings = Settings()`. Any invalid value in the process environment or in a `.env` beside the working directory is a pydantic `ValidationError` raised while `packages.harness.config.models` is being imported: before the application, before the lifespan, as a traceback. Fifteen non-test modules import the singleton at import (`app/main.py:164`, `app/middleware/admin_auth.py:38`, `packages/harness/database/engine.py:39`, `packages/harness/llm/gateway.py:66`, six `app/api/*`, `chat/cli.py:71`, three voice / sticker services); twelve test files do. The wizard's own modules never touch the singleton, but `wizard_limits` imports the loader, which imports the module — so in a directory whose `.env` is broken the wizard dies at import too: the tool that could repair the file cannot start.

**Where a `Settings` comes from.** In production one place: the module-level singleton. `build_isolated_settings` (`config/settings.py:39–116`), which passes sub-configurations into `Settings(...)`, has no production caller — it is the isolation factory of the tests and the tools (found at the review of the delivery, §7; the first version of this book called it a production path). No other non-test code constructs any of the six classes on its own.

**The conflation.** `scripts/generate_examples_helpers.py:16` — `_SENSITIVE_PARTS = ("password", "secret", "token", "api_key")`; `_is_sensitive_key` matches those parts anywhere in the key; `_stringify_default(value, env_var)` (38–61) returns `""` for a sensitive key whatever the default is. `scripts/generate_examples_env.py:138` and `:219` call it for the template and for the docs table. `wizard_fields.py` carries the same function and the same list (75–86), and `EnvField.is_sensitive` / `field_type` (49–61) send every such key down the hidden-input path (`wizard.py` `_prompt_field`, 96–162: `getpass` for the sensitive, current value kept on an empty answer, no required-field path for text).

**The wizard's write.** `wizard_generators.write_config_files` (231–): `.env` is the template with `values` substituted, 「既有值作为默认值回流，无条件写入」; non-interactive mode uses the template's or the existing file's values as they are. Nothing validates the result. And the summary masks a value by the same spelling rule a third time: `mask_sensitive` (`wizard_generators.py:177`) replaces every non-empty value whose key contains a sensitive part with `***` — the seven names included. (Found at the review of the delivery; the first version of this book listed two sites of the conflation, not three.)

**The fail-closed precedent.** `config/auth_policy.py::ensure_auth_policy` (159–) runs at startup and raises `BusinessException(CONFIG_INVALID)` with a message that names the missing value. It runs after a `Settings` exists, so it cannot serve a field that is wrong at construction.

**Tests that exist.** Baseline of the thirteen files this slice touches — `cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_config_settings.py src/tests/unit/test_config_wizard.py src/tests/unit/test_config_examples_generation.py src/tests/unit/test_admin_auth.py src/tests/unit/test_auth_policy.py src/tests/unit/test_channels_settings.py src/tests/unit/test_channels_qq_api.py src/tests/unit/test_tools_sandbox_settings.py src/tests/unit/test_tools_browser_sidecar_settings.py src/tests/unit/test_qq_settings.py src/tests/unit/test_tg_client.py src/tests/unit/test_wecom_settings.py src/tests/unit/test_wecom_client.py -q --asyncio-mode=auto` → **285 passed** (22, 90, 8, 22, 7, 8, 20, 9, 9, 7, 42, 9, 32 in the command's order). The tests that name these fields construct the sub-configuration with an explicit name; they do not go near a blank. `test_config_wizard.py` pins `_is_sensitive_key` and `_stringify_default` as they are.

**Gates that watch this area.** `conftest-env` (`scripts/conftest_env_check.py`): every key in the generator's registry must be hard-overridden in conftest — this slice adds no key. `docs-truth`: the generated env table must match the models. `hash-roots`: a new source file must be tracked before the suite runs. `comment-gates`: no rule or slice identifiers in a source comment.

### §0.3 Out of this slice

Every other invalid value still crashes the import with pydantic's dump (the aggregator's field defaults are built at import; §7 records it). The wizard's pre-fill and the check of the rest of the file before the first question (T47). The console's edit mode (T48). The derived-limits work.

---

## §1 Design decisions

### §1.1 The rule is a type — a new module `backend/src/packages/harness/config/env_names.py`

```python
class _EnvVarName:        # a marker pydantic does not interpret
    ...

EnvVarName = Annotated[str, _EnvVarName()]
OptionalEnvVarName = Annotated[str | None, _EnvVarName()]   # the optional form — the marker sits on the outside, because pydantic drops it from `EnvVarName | None`

def is_env_name_field(model_cls: type[BaseModel], field_name: str) -> bool
def env_key_of(model_cls: type[BaseModel], field_name: str) -> str      # env_prefix + the field name in upper case
def iter_env_name_fields(model_cls: type[BaseModel]) -> Iterator[tuple[str, FieldInfo]]
def required_env_name_defaults() -> dict[str, str]     # env key -> declared default, for every name field reachable from Settings whose declared default is not blank
def declared_env_name_keys() -> frozenset[str]     # env keys of every declared name field reachable from Settings, required or optional
def find_blank_env_names(instance: BaseModel) -> list[tuple[str, str]]   # (env key, declared default) of every reachable required name field whose value is blank after strip
```

- The seven fields take the type — `admin_token_env: EnvVarName = Field(default="ADMIN_AUTH_TOKEN", description=…)` — and lose `min_length=1`: the rule replaces it and is stricter (whitespace is blank).
- **Required** means: the field's declared default is not blank. `SeekDBSettings.password_env` is declared with the optional form, `OptionalEnvVarName` (default `None`); it is a name field, optional by that definition, and the rule leaves it alone. A new name field is covered by declaring the type — the required or the optional one; nothing else has to be registered. (At the review of the delivery that field was still undeclared: the optional branch of the walk was dead code and N4 could not fail under any mutation. Declared since — §7.)
- The walk follows pydantic model fields recursively — `Settings` → `ChannelsSettings` → `TelegramSettings` — so the rule is not a list of seven.
- `env_key_of` uses the class's `env_prefix` and the field name. None of the seven declares a validation alias; a field that does would need the generator's alias logic, and the docstring says so.

### §1.2 Enforcement at the aggregate — `Settings._require_env_names`

A `mode="after"` model validator on `Settings`: `find_blank_env_names(self)` non-empty → `ValueError` whose text names every offending key with its conventional default — 「环境变量名字段留空，拒绝启动：SERVER_ADMIN_TOKEN_ENV（可填 ADMIN_AUTH_TOKEN）、…。这里填的是密钥所在环境变量的名字；留空不是关闭。」

**Why the aggregate and not each field.** The field default of every sub-configuration is constructed while the `Settings` class body runs (§0.2). A constraint on the field itself is a crash at import of `config.models` — the very thing being removed — and it leaves the wizard dead in a broken directory. At the aggregate the rule holds wherever a `Settings` can come from (§0.2: the singleton in production, `build_isolated_settings` for the tests and the tools), and the import stays clean. The refusal's face depends on the road: `Settings()` raises pydantic's `ValidationError` — fail-closed all the same, its message naming every key with its default — and the singleton's first access turns that into the named `CONFIG_INVALID` (§1.3). The price is stated and tested (N5): a sub-configuration constructed on its own with a blank name exists until it is aggregated. No production code constructs one on its own. And two existing cases that pinned the constraint on the field move to the aggregate with it (§3.2).

### §1.3 Import does not construct; the first access refuses by name — `models.py`

- `settings = Settings()` (line 1695) goes. In its place: `if TYPE_CHECKING: settings: Settings` and a module-level `__getattr__(name)` (PEP 562) that, for `"settings"`, builds `Settings()`, stores it in the module's globals and returns it; anything else raises `AttributeError`. `from packages.harness.config.models import settings` keeps working in all fifteen importers and keeps its type for mypy.
- The build is guarded: a `ValidationError` becomes `BusinessException(code=CONFIG_INVALID, message="配置不完整或非法，拒绝启动：" + <every location and message>`, `details={"errors": [{"loc", "msg", "type"}…]})`, raised `from None`. The exception at the bottom of the trace names the keys; pydantic's input dump is gone. This is the codebase's own shape for a startup refusal (§0.2, the precedent), reached one step earlier than the lifespan.
- `format_validation_reason(exc, limit)` moves from `loader.py:349` to a new module `backend/src/packages/harness/config/validation_reason.py` — `models` cannot import the loader (the loader imports `models`) — and the loader imports it back, so `loader.format_validation_reason` and the docs table row that names it keep resolving; the row's text says where it lives.

### §1.4 The generator stops mistaking a name for a secret — `scripts/generate_examples_helpers.py`, `scripts/generate_examples_env.py`

`_stringify_default(value, env_var, *, is_env_name: bool = False)`: a name field's default is emitted as text whatever the key is called; both call sites (`:138` the template, `:219` the docs table) pass `is_env_name=is_env_name_field(cls, field_name)`. The template then ships `SERVER_ADMIN_TOKEN_ENV=ADMIN_AUTH_TOKEN` and its six siblings; `admin_token_env`'s description is corrected first, because the template comment and the docs table are that description.

**Why this is not the option the user declined.** The rule is the mechanism and stands on its own; a name blanked by hand is refused exactly the same with or without this change. But non-interactive setup takes its values from the template, and with the rule in place a template shipping blanks would make `pixi run setup -- --non-interactive` fail on every fresh checkout. The declared defaults are names, not secrets; emitting them is what the generator does for every other field, and it was blanking these only because of the spelling of the key.

### §1.5 The wizard treats a name as a required ordinary field — `wizard_fields.py`, `wizard.py`

- One predicate decides what the wizard treats as a secret: `wizard_fields.is_sensitive_env_key(key)` — the key's spelling matches a sensitive part *and* the key is not a declared name field (`declared_env_name_keys()`: a name is no secret whether it is required or optional). `EnvField.is_sensitive` reads it, and so does the summary's `mask_sensitive` (`wizard_generators.py`), so a name is asked in plain text and shown in plain text; the first version of this book fixed the asking and left the summary masking by spelling alone. A new `is_env_name` property says which fields are names. The prompt shows the current value in plain text and reads with `input`, not `getpass`.
- `_prompt_field`, for a name field whose answer and current value are both blank: prints 「{key} 是环境变量名字段，不能留空——填密钥所在环境变量的名字，如 {declared default}。」 and asks again, up to `_BOOL_PROMPT_MAX_ATTEMPTS` times, then returns the blank.
- `run_wizard` checks the collected values once before anything is written — in the real run before `write_config_files`, in `--dry-run` before the preview: `required_env_name_defaults()` keys whose value in `values` is blank after strip → `_print_error` naming each key with its conventional default, `sys.exit(1)`, no file touched. Non-interactive mode reaches the same check with the template's or the existing file's values.

**Why the check reads the values and not a constructed `Settings`:** in the wizard's own process the developer's environment overrides whatever a constructed settings object would read from the written file; the values about to be written are exactly what the next process will see in that file. A subprocess case (W′5) closes the loop by starting a configuration from the written file.

### §1.6 Documents

1. `docs/backend/config.md`: a short section 「环境变量名字段（间接引用）」 — the rule, where it is enforced, what a refusal looks like, that the template and the wizard carry the declared names; the wizard section gains the required-name behaviour; the loader API table's row for `format_validation_reason` names its home; the generated env table shows the names (regeneration).
2. `docs/backend/README.md` (认证): the `admin_token_env` row says a blank *name* refuses to start and is not "authentication off".
3. `docs/backend/channels.md:589–590`: 「为空 = 开发/测试鉴权关闭」 is said of the token's *value*; the name must be given.
4. `backend/src/conftest.py`: the comment above the seven overrides (59–61) says why they must stay — without them the suite cannot see this class of fault — and the cases that must see it run in subprocesses.

### §1.7 Readings put before the user

1. **Where the rule is enforced.** One declaration, enforced at the `Settings` aggregate, not on each field — because the field defaults are built at import and a field-level rule would put the crash back. A sub-configuration built alone with a blank name is tolerated until aggregated; no production path builds one alone.
2. **The template now carries the seven declared names.** Not the generator-instead-of-rule option: the rule stands; an operator who blanks a name by hand is refused. Without it, non-interactive setup could not succeed on a fresh checkout once blank means refusal.
3. **The singleton is built at first access, not at import**, and a refusal is one named `CONFIG_INVALID` — the wizard can run in a directory whose `.env` is broken and repair it.
4. **The wizard shows these fields in plain text** and re-asks a blank; it exits 1 without writing when a required name is still blank.
5. **Whitespace counts as blank** — today a whitespace-only name passes `min_length=1` and, outside `ENV=prod`, silently switches authentication off.
6. **Left as it is**: any other invalid value (a port that is not a number) still crashes the import with pydantic's dump, because the aggregator's field defaults are built at import (§7).

---

## §2 Implementation checklist

### §2.1 `backend/src/packages/harness/config/env_names.py` (new)

§1.1. Google-style Chinese docstrings; no rule or slice identifiers in comments.

### §2.2 `backend/src/packages/harness/config/validation_reason.py` (new)

`format_validation_reason` moved verbatim from `loader.py:349–368`; `loader.py` imports it and keeps it in `__all__`.

### §2.3 `backend/src/packages/harness/config/models.py`

§1.1 (the seven fields; `admin_token_env`'s description), §1.2, §1.3.

### §2.4 `scripts/generate_examples_helpers.py`, `scripts/generate_examples_env.py` — §1.4; then `cd backend && pixi run gen-examples` and `pixi run python ../scripts/generate_examples_env.py --sync-docs`.

### §2.5 `backend/src/packages/harness/config/wizard_fields.py`, `config/wizard.py`, `config/wizard_generators.py` (`mask_sensitive` and its import only) — §1.5; the modules' docstrings.

### §2.6 Documents — §1.6; `backend/src/conftest.py`'s comment; `backend/red_manifest.toml`: one `[[probes]]` for `packages.harness.config.env_names:find_blank_env_names` and one for `packages.harness.config.validation_reason:format_validation_reason`, naming the cases that call them.

### §2.7 Tests — §3.

---

## §3 Tests

### §3.1 Targeted commands (the implementer runs these, `cd backend && pixi run lint`, `pixi run typecheck`, `pixi run gen-examples`, `pixi run python ../scripts/generate_examples_env.py --sync-docs`, and — once, at the end, because the singleton's construction time moves for every importer — `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run tests-unit`; nothing else)

```bash
cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest \
  src/tests/unit/test_config_env_names.py src/tests/unit/test_config_validation_reason.py \
  src/tests/unit/test_config_settings.py src/tests/unit/test_config_wizard.py \
  src/tests/unit/test_config_examples_generation.py src/tests/unit/test_admin_auth.py \
  src/tests/unit/test_auth_policy.py src/tests/unit/test_channels_settings.py \
  src/tests/unit/test_channels_qq_api.py src/tests/unit/test_tools_sandbox_settings.py \
  src/tests/unit/test_tools_browser_sidecar_settings.py src/tests/unit/test_qq_settings.py \
  src/tests/unit/test_tg_client.py src/tests/unit/test_wecom_settings.py \
  src/tests/unit/test_wecom_client.py -q --asyncio-mode=auto
```

Expected: `307 passed` — the 285 that exist today (two of them changed in place) and the twenty-two added.

### §3.2 Cases

Style as the repository's: `async def … -> None`, a one-line Chinese docstring, machine values only, never an implementation message as a literal — a case may assert a key's name, a declared default, an exit code, the presence or absence of one marker.

**Subprocess cases** run `sys.executable` in an empty temporary directory with an environment built for the case — a minimal base (`PATH`, `HOME`) plus what the case needs — so that neither the test root's overrides nor a developer's shell reaches them. A small local helper in the test module builds that environment and runs the interpreter.

**Why N1–N3 build the sub-configuration and do not call a bare `Settings()`:** the aggregate's field defaults are instances built while the class body runs (§0.2), so a bare `Settings()` hands the validator the sub-configurations frozen at import and never sees a key blanked afterwards. A freshly constructed sub-configuration reads the process environment through its own prefix, exactly as `build_isolated_settings` feeds the aggregate — the reading path the cases need. The singleton's own path, where the frozen defaults are the point, is N7's, in a subprocess. (The first version of this book said `monkeypatch.setenv(key, ""); Settings()`; the implementer found that it cannot see the blank.)

**`backend/src/tests/unit/test_config_env_names.py`** (new):

| Case | Arrangement and action | Expected |
|---|---|---|
| N1 `test_blank_required_env_name_refuses_settings` (parametrized over the seven keys) | the key set to `""` through `monkeypatch.setenv`; the sub-configuration that reads that key is constructed freshly and passed into `Settings(...)` | `ValidationError`; the key's name in `str(exc)` |
| N2 `test_every_blank_required_env_name_is_named_at_once` | two keys blank | `ValidationError`; both names in `str(exc)` |
| N3 `test_whitespace_only_env_name_is_refused` | the key set to `"  "` | `ValidationError` naming the key |
| N4 `test_optional_env_name_may_stay_blank` | `SEEKDB_PASSWORD_ENV=""`; the key is in `declared_env_name_keys()` and not in `required_env_name_defaults()`; `Settings(seekdb=SeekDBSettings())` | constructs |
| N5 `test_sub_config_alone_tolerates_a_blank_name_until_aggregated` | `ServerConfig(admin_token_env="")`, then `Settings(server=…)` with it | the first constructs; the second raises `ValidationError` naming `SERVER_ADMIN_TOKEN_ENV` |
| N6 `test_importing_the_models_module_does_not_construct_settings` | subprocess; the seven keys blank; `import packages.harness.config.models`; report whether `"settings"` is in the module's globals | exit 0; reported `False` |
| N7 `test_first_access_of_the_singleton_refuses_with_a_named_error` | subprocess; one key blank; `from packages.harness.config.models import settings` | exit code not 0; stderr names the key and the refusal; no pydantic input dump (the marker `input_value` absent) |
| N8 `test_the_shipped_template_constructs_settings` | subprocess; the environment is the template's values alone; the interpreter prints `settings.server.admin_token_env`; in the test, every required key's template value equals its declared default | exit 0; prints `ADMIN_AUTH_TOKEN`; the values equal |

**`backend/src/tests/unit/test_config_validation_reason.py`** (new): `test_format_validation_reason_names_every_location_and_cuts` — two errors, one with an empty location; the text names both and is cut at the limit.

**`backend/src/tests/unit/test_config_examples_generation.py`**: `test_template_keeps_env_name_defaults` — the seven keys have their declared default in the generated template and in the generated docs table.

**`backend/src/tests/unit/test_config_wizard.py`**:

| Case | Expected |
|---|---|
| W′1 `test_env_name_fields_are_not_sensitive` | for each of the seven keys `EnvField.is_sensitive` is False and `field_type` is `text`; for a key that is a secret (`DATABASE_PASSWORD`) it is True; for the optional name key `SEEKDB_PASSWORD_ENV` `is_sensitive` is False and `is_env_name` is False |
| W′2 `test_wizard_refuses_to_write_when_a_required_env_name_is_blank` | non-interactive; an existing `.env` with `TELEGRAM_BOT_TOKEN_ENV` blank → `SystemExit` code 1; the message names the key and its default; no file written |
| W′3 `test_wizard_reasks_a_blank_env_name_then_aborts` | injected blank answers for one name field → asked `_BOOL_PROMPT_MAX_ATTEMPTS` times; `SystemExit` code 1; nothing written |
| W′4 `test_wizard_accepts_a_typed_env_name` | an injected non-blank name → written to `.env` |
| W′5 `test_the_wizard_output_constructs_settings` | the wizard non-interactive against copies of the real templates in a temporary directory; then a subprocess with that directory as its working directory and a minimal environment imports the singleton → exit 0 |

Existing cases that change, each stated in the report: those pinning `_stringify_default`'s two-argument form; any wizard case that relied on a name field being hidden; and the two cases that pin the old field-level constraint — `test_tools_sandbox_settings.py::TestValidation::test_token_env_must_be_non_empty` and `test_tools_browser_sidecar_settings.py::TestValidation::test_token_env_must_be_non_empty`, which assert that `ToolsSandboxSettings(token_env="")` and `ToolsBrowserSidecarSettings(token_env="")` raise. They move to the aggregate: `Settings(tools_sandbox=ToolsSandboxSettings(token_env=""))`, and the sidecar's counterpart, raise `ValidationError` naming `TOOLS_SANDBOX_TOKEN_ENV` and `TOOLS_BROWSER_SIDECAR_TOKEN_ENV`, while the sub-configuration alone constructs. The first version of this book did not list them; the review of the interrupted first delivery did (§7). The count of the command's expectation does not move: they change, they are not added. No wizard case pinned `_stringify_default`'s two-argument form or relied on a name field being hidden — the delivery found none, so the two tools cases were the only existing cases that changed.

**`backend/src/tests/unit/test_config_wizard.py` gains one case at the review of the delivery** (added by the main agent with the third site of the conflation, §1.5): W′6 `test_mask_sensitive_keeps_env_name_fields_in_clear` — `mask_sensitive` leaves a name field's value in clear and still masks a secret.

### §3.3 Mutation matrix (rows 1–11 written before the implementation, rows 12–13 added at the review of the delivery; observed by the main agent with a local executor, then reverted)

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | a blank required name refuses the settings | the aggregate validator neutralised (never raises) | N1 ×7, N2, N3, N5, N7 |
| 2 | whitespace is blank | the strip removed from the blank test | N3 |
| 3 | an optional name may stay blank | the walk treating every name field as required | N4 — and every in-process construction of `Settings` whose `SEEKDB_PASSWORD_ENV` is unset, each section checked for the rule's message |
| 4 | the template carries the declared names | the template call site no longer passing `is_env_name` | the trio case `test_generated_trio_matches_committed_files` (it regenerates and compares bytes; the other template case reads the committed file) |
| 5 | so does the docs table | the table call site no longer passing `is_env_name` | the table assertion of `test_template_keeps_env_name_defaults` |
| 6 | the wizard refuses to write a blank name | the pre-write check removed | W′2, W′3 |
| 7 | it re-asks first | the re-ask loop removed | W′3 |
| 8 | a name is not a hidden secret | the shared predicate `is_sensitive_env_key` back to the key's spelling alone | W′1, W′3 (a name asked as a secret is asked another way), W′6 |
| 9 | import does not construct the singleton | `settings = Settings()` restored at module level | N6, N7 (the import then refuses with pydantic's dump) |
| 10 | the refusal is one named error | the guard removed (the `ValidationError` raised raw) | N7 |
| 11 | the loader's reason text is the shared one | the loader given a private copy that differs | `test_loader_reason_names_every_failing_location` (existing) |
| 12 | the summary shows a name in clear | `mask_sensitive` judging by the key's spelling alone, bypassing the shared predicate | W′6 |
| 13 | an optional name is no secret either | the shared predicate back to the required names only | W′1 |

### §3.4 Observed (main agent; 337 cases on the unmutated tree across the sixteen files the executor runs; every row restored byte-identical; failures and setup errors both compared)

| Row | Failed / passed | Red, as specified |
|---|---|---|
| 1 | 13 / 324 | N1 ×7, N2, N3, N5, N7, S1, S2 |
| 2 | 1 / 336 | N3 |
| 3 | 3 / 334 | N4, and two in-process constructions whose `SEEKDB_PASSWORD_ENV` is unset — each section carrying the rule's message |
| 4 | 1 / 336 | T1 |
| 5 | 1 / 336 | G1 |
| 6 | 2 / 335 | W′2, W′3 |
| 7 | 1 / 336 | W′3 |
| 8 | 3 / 334 | W′1, W′3, W′6 |
| 9 | 2 / 335 | N6, N7 |
| 10 | 1 / 336 | N7 |
| 11 | 4 / 333 | L7, and W′3 of the model-entry slice's wizard file (`test_back_fill_aborts_at_once_on_a_gap_entry_with_a_non_limit_fault`, three instances) — the loader's private copy puts pydantic's URL back into a reason |
| 12 | 1 / 336 | W′6 |
| 13 | 1 / 336 | W′1 |

What the observation corrected. Row 3 was unobservable on the first completed delivery: the optional name field was not declared, so no mutation of the "required" test could change anything — the matrix found the dead branch before the review did. Row 4's first expectation named a template case that reads the committed file and cannot see the generator; the trio case is the one that regenerates. Rows 8 and 9 gained collateral that is the clause itself — a name asked as a secret, a refusal that is pydantic's dump again.

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 307 passed |
| Full unit suite | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run tests-unit` | exit 0 — the count equals the last run's plus twenty-two |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | clean |
| Repo gates | from the repository root: `TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run gates` (after the assertion baseline refresh) | exit 0 |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0 |
| Red probes | `cd backend && pixi run red-probe --symbol packages.harness.config.env_names:find_blank_env_names`; `… --symbol packages.harness.config.validation_reason:format_validation_reason` | RED through assertion failures |
| Generated files | `pixi run gen-examples`, `pixi run python ../scripts/generate_examples_env.py --sync-docs` idempotent on the final tree | no diff |
| Mutations | §3.3 | every row red for the stated reason |
| The fault, gone, by hand | the probe `/tmp/opencode/t46/probe_blank_names.py` on the final tree | the shipped form imports; blanking any one of the seven refuses with the key named |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice blank-env-names-fail-closed` | 8/8 PASS on the final tree |

Acceptance narrative for the LEDGER: "A blank environment-variable name refuses to start. One rule, declared as a type on the seven name fields, is enforced wherever a Settings can come from and names every offending key with its conventional default; importing the configuration module no longer constructs anything, and the first access that finds the configuration invalid raises one named CONFIG_INVALID. The template and the wizard carry the declared names instead of blanking them as if they were secrets, and the wizard refuses to write a blank name. The comment that called a blank name 'authentication off' is corrected."

---

## §5 Risks and mitigations

1. **The singleton is built later than before.** For the fifteen importers nothing changes in practice — they read `settings` at import and that is when it is built; only importers that never read it (the wizard, the generators, tools) stop paying for it. The net is the full unit suite, run by the implementer once and by the gates after.
2. **A sub-configuration built alone with a blank name is tolerated** (§1.2). No production path builds one alone; the case N5 states the boundary and the review sees it.
3. **The template changes** for seven keys: a developer who copied the old template keeps a working file only because their names were already filled — a blank name never started. The wizard's check and the refusal's message tell an operator with an old broken file what to fill.
4. **The wizard's hidden-input behaviour changes** for seven keys: they are names, and the summary shows them. No secret is shown. (The summary's masking was the third site of the conflation; the first version of this book had left it out of the whitelist, and its claim here was untrue until the review of the delivery fixed it.)
5. **Two new source files** need red probes, coverage and tracking before the suite runs.
6. **Subprocess cases are slower than the rest** (about a second each) and depend on the interpreter's environment being built for them; the helper keeps that in one place.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git command, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new backend case is `async def … -> None`; no sleep; every wait bounded; a subprocess case waits on the process, with a timeout.
- **1.5 / 15.x**: Google-style Chinese docstrings on the backend; no metadata in comments (no date, no slice or ledger identifier, no review reference); read the whole docstring or comment block before editing it.
- Do **not** run `assertion_freeze.py`, `coverage-gates`, `verify-slice`, `gates`, `docs-truth`, `doc-counts`, `conftest-env`, `red-probe-gate` — the main agent does that.
- Create exactly two files: `backend/src/packages/harness/config/env_names.py` and `backend/src/packages/harness/config/validation_reason.py`; the two new test files are named in §3.2.
- **Whitelist (edit only these)**: `backend/src/packages/harness/config/models.py`, `config/env_names.py` (new), `config/validation_reason.py` (new), `config/loader.py` (the import of `format_validation_reason` and `__all__` only), `config/wizard.py`, `config/wizard_fields.py`, `config/wizard_generators.py` (`mask_sensitive` and its import only — added at the review of the delivery), `backend/src/conftest.py` (the comment only — the seven overrides stay), `backend/red_manifest.toml`, `scripts/generate_examples_helpers.py`, `scripts/generate_examples_env.py`, the generated `backend/.env.example`, the test files `test_config_env_names.py` (new), `test_config_validation_reason.py` (new), `test_config_wizard.py`, `test_config_examples_generation.py`, and — only where a case must change because of this slice — the other ten files of §3.1; `docs/backend/config.md`, `docs/backend/README.md`, `docs/backend/channels.md`.
- **Out of scope**: every other field default of `Settings` (do not turn them into `default_factory`), `config/settings.py`, `config/auth_policy.py`, `app/`, the frontend, `docs/LEDGER.md`, `scripts/.assertion_baseline.json`.

---

## §7 Review record

### Main-agent review before Oracle

**The interrupted first delivery (2026-12-09).** The first implementer stopped at 17:33, before the tests, when the account's quota ran out; it left no report. The main agent read what it left in the working tree before anyone continued it, with read-only commands:

- In place and true to §1: the seven fields with `EnvVarName` and without `min_length=1`; `Settings._require_env_names`; the lazy singleton (`settings = Settings()` gone, the `TYPE_CHECKING` declaration and the module `__getattr__` present, the guard raising `CONFIG_INVALID` with the formatted reason and a structured `details.errors`); the loader importing `format_validation_reason` from the new module; `env_names.py` (the marker, the walk, required meaning a non-blank declared default, blank meaning blank after strip); the wizard's pre-write check in both the real and the dry-run path, the re-ask loop, the plain-text classification; the generator's two call sites; the regenerated template with the seven names; the generated docs table.
- Measured on that half-delivered tree: importing the module succeeds and leaves `settings` out of the module's globals; mypy clean on 234 files; the thirteen files of §3.1 give 283 passed and **2 failed** — the two cases that pinned the field-level constraint, red by design and missing from §3.2 of the first version of this book (added since); `ruff` reports two errors, an unused loop variable in `env_names.py` and an unused import in `models.py`.
- Not started: every new case, the two test files that needed adapting, the manifest, the comment in the test root, three documents and the hand-written part of the fourth, the full-suite run.

**The completed delivery (2026-12-10).** A second implementer finished the slice from the half-delivered tree and reported three places where this book and its prompt were wrong; the main agent verified each before acting.

- *The arrangement of N1–N3 could not work as written.* A bare `Settings()` does not re-read the environment for its nested defaults — they are frozen at import (§0.2 says so; the book's own arrangement ignored it). The cases construct the sub-configuration that reads the key and pass it into the aggregate: the reading path `build_isolated_settings` uses. The book's arrangement is corrected (§3.2) and the lesson is below.
- *`build_isolated_settings` is not a production path.* It has no production caller; the singleton is the only place a `Settings` is built in production. The book called it one twice (§0.2, §1.2), and so did the validator's docstring and the new section of `config.md`. All four now say what it is, and say which refusal a caller sees: `Settings()` raises pydantic's `ValidationError`, and the singleton's first access turns it into the named `CONFIG_INVALID`.
- *The wizard's summary still masked the seven names.* `mask_sensitive` in `wizard_generators.py` judged by the key's spelling — the third site of the conflation, outside the book's whitelist, while §5.4 claimed the summary would show the names. Fixed by the main agent: one predicate, `wizard_fields.is_sensitive_env_key`, now decides both the asking and the masking; a twenty-second case (W′6) pins it and the matrix gained row 12.
- *The optional branch of the rule was dead code — found by the matrix, not by the reading.* Book §1.1 defined "required" as a non-blank declared default so that `SEEKDB_PASSWORD_ENV` could be an optional name field, but nothing declared that field: `iter_env_name_fields` never yielded it, the `continue` for an optional default was unreachable, and N4 passed under every mutation — row 3 of the first matrix run went green where it had to go red. Fixed by the main agent: `OptionalEnvVarName` (the marker has to sit on the outside — pydantic drops it from `EnvVarName | None`, measured), `password_env` declared with it, `declared_env_name_keys()` so the wizard's predicate treats every declared name — required or optional — as no secret; N4 and W′1 gained the assertions that pin it, and the matrix gained row 13.

Also found by the implementer and confirmed: the prompt's environment for N7 contradicted itself (seven blanks cannot be "exactly one fault") — the book's one-blank arrangement stood; no existing wizard case needed to change; the full suite's two failures were the hash-roots gate waiting for the four new files to be tracked.

Measured by the main agent on the delivery after those fixes: the targeted command 307 passed; `ruff` and mypy clean (234 files); the full unit suite 4126 passed once the new files were tracked; both red probes RED through assertion failures (13 and 2); the generators idempotent; the doc gates, `docs-truth` and `conftest-env` pass; and the fault gone by hand — with the template's shipped values as the environment of an empty directory the singleton builds, each of the seven keys blanked refuses with exit 1 and a last line naming the key and its default, and the import alone succeeds with all seven blank.

**Lessons of the delivery.** An arrangement in a task book has to be run against the construction path the code has: "set the variable, construct the aggregate" is not a test of a rule when the aggregate's defaults were frozen at import. When a book lists the sites of a conflation, grep the spelling rule once more before closing the list — the third site was one `grep` away. And a factory's name ("build isolated settings") is not evidence that production calls it; count the callers.

**Observation to carry, not fixed here.** Any other invalid value in the environment still crashes the import of `packages.harness.config.models`: the aggregator's field defaults (`server: ServerConfig = ServerConfig()` and its siblings) are constructed while the class body runs. Turning them into `default_factory` would make the import independent of the environment for every field, and would change when each `Settings()` reads the environment — a wider change than this slice's class of fault.

### Oracle reviews

Recorded when they happen.
