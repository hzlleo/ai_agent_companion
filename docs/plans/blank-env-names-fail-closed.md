# Task book — A blank environment-variable name refuses to start: one rule, a clean error, and a template that does not ship the fault (T46)

## Summary (12 lines)

1. Scope: ledger T46 (P0) — a fresh install cannot import the configuration module. Seven fields hold the *name* of an environment variable that carries a secret (`SERVER_ADMIN_TOKEN_ENV`, `TELEGRAM_BOT_TOKEN_ENV`, `QQ_ACCESS_TOKEN_ENV`, `QQ_WEBHOOK_TOKEN_ENV`, `WECOM_SECRET_ENV`, `TOOLS_SANDBOX_TOKEN_ENV`, `TOOLS_BROWSER_SIDECAR_TOKEN_ENV`); the template ships them blank, the models require them non-empty, and the module evaluates them at import. Branch `fix/blank-env-names-fail-closed-t46` on main `ce0597e`; slice name `blank-env-names-fail-closed`.
2. The user's decision, verbatim: 「“SERVER_ADMIN_TOKEN_ENV 留空时配置模块导入即崩” 之后修为 Fail-Closed/Fail-Fast/拒绝启动。」 and, between a rule in code and a generator that never emits blank values, 「统一加规则」. So a blank name is neither "authentication off" nor a silent default: the service refuses to start, and the rule is written once for the whole class.
3. The root cause is a conflation. Both the template generator and the wizard decide that a key is a secret when its *name* contains `password` / `secret` / `token` / `api_key`. The seven keys hold names, not secrets, and they match. The generator therefore blanks their defaults; the wizard hides them as passwords.
4. The rule is declared once, as a type: a field typed `EnvVarName` holds the name of an environment variable. Three consumers read that declaration and none of them guesses from the key's spelling any more — the validation, the generator, the wizard.
5. Enforcement: no `Settings` built through validation can exist with a blank required name; whitespace counts as blank, and so does a name made only of invisible characters. The module-level singleton is the only place a `Settings` is built in production. (`model_construct`, `model_copy(update=…)` and attribute assignment bypass the validator; no production code uses them.)
6. The clean face: importing the configuration module no longer constructs the singleton (so the wizard runs in a directory whose `.env` is broken) — the sub-configurations' defaults are still built at import and read the environment, so any other invalid value still fails there (§7) — and the first access that finds the configuration invalid raises one named `CONFIG_INVALID` — the keys and what to fill — instead of pydantic's dump.
7. The template stops shipping the fault as a consequence of the same declaration: a name field's default is not a secret, so the generator emits it (`SERVER_ADMIN_TOKEN_ENV=ADMIN_AUTH_TOKEN`). The rule still stands — an operator who blanks a name by hand is refused.
8. The wizard treats a name field as an ordinary required field: shown in plain text, re-asked when left blank, and checked once more before anything is written; a violation exits 1 with the keys named and writes nothing.
9. Request-time behaviour does not change. The document comment 「空 = 开发/测试鉴权关闭」 — untrue since the field was written — is corrected: what switches authentication off is an empty token *value* behind a name that must be given.
10. Tests: forty-six backend cases — four of them run a fresh interpreter in a controlled environment, so that the test root's hard overrides cannot hide the fault again; the template's shipped form and the wizard's own output are both fed through startup. The matrix has thirty-two rows: eleven written before the implementation, twenty-one added across the five reviews of the delivery.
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
def is_blank_env_name(value: object) -> bool     # not a str, blank after strip, starting with "#" once stripped, or not printable — the one definition, used by the walk and by the wizard
def find_blank_env_names(instance: BaseModel) -> list[tuple[str, str]]   # (env key, declared default) of every reachable required name field whose value is blank
```

- The seven fields take the type — `admin_token_env: EnvVarName = Field(default="ADMIN_AUTH_TOKEN", description=…)` — and lose `min_length=1`: the rule replaces it and is stricter (whitespace is blank, and so is a name made only of invisible characters — U+200B, U+FEFF or U+2060 pass `strip()` and resolve to an empty token, the same fail-open class; the first review found it).
- **Required** means: the field's declared default is not blank. `SeekDBSettings.password_env` is declared with the optional form, `OptionalEnvVarName` (default `None`); it is a name field, optional by that definition, and the rule leaves it alone. A new name field is covered by declaring the type — the required or the optional one; nothing else has to be registered. (At the review of the delivery that field was still undeclared: the optional branch of the walk was dead code and N4 could not fail under any mutation. Declared since — §7.)
- The walk follows pydantic model fields recursively — `Settings` → `ChannelsSettings` → `TelegramSettings` — so the rule is not a list of seven.
- `env_key_of` uses the class's `env_prefix` and the field name. None of the seven declares a validation alias; a field that does would need the generator's alias logic, and the docstring says so.

### §1.2 Enforcement at the aggregate — `Settings._require_env_names`

A `mode="after"` model validator on `Settings`: `find_blank_env_names(self)` non-empty → `ValueError` whose text names every offending key with its conventional default — 「环境变量名字段留空，拒绝启动：SERVER_ADMIN_TOKEN_ENV（可填 ADMIN_AUTH_TOKEN）、…。这里填的是密钥所在环境变量的名字；留空不是关闭。」

**Why the aggregate and not each field.** The field default of every sub-configuration is constructed while the `Settings` class body runs (§0.2). A constraint on the field itself is a crash at import of `config.models` — the very thing being removed — and it leaves the wizard dead in a broken directory. At the aggregate the rule holds wherever a `Settings` can come from (§0.2: the singleton in production, `build_isolated_settings` for the tests and the tools), and the import stays clean. The refusal's face depends on the road: `Settings()` raises pydantic's `ValidationError` — fail-closed all the same, its message naming every key with its default — and the singleton's first access turns that into the named `CONFIG_INVALID` (§1.3). The price is stated and tested (N5): a sub-configuration constructed on its own with a blank name exists until it is aggregated. No production code constructs one on its own. And two existing cases that pinned the constraint on the field move to the aggregate with it (§3.2).

### §1.3 Import does not construct the singleton; the first access refuses by name — `models.py`

- `settings = Settings()` (line 1695) goes. In its place: `if TYPE_CHECKING: settings: Settings` and a module-level `__getattr__(name)` (PEP 562) that, for `"settings"`, builds `Settings()`, stores it in the module's globals and returns it; anything else raises `AttributeError`. `from packages.harness.config.models import settings` keeps working in all fifteen importers and keeps its type for mypy.
- The build is guarded: a `ValidationError` becomes `BusinessException(code=CONFIG_INVALID, message="配置不完整或非法，拒绝启动：" + <every location and message>`, `details={"errors": [{"loc", "msg", "type"}…]})`, raised `from None`. The exception at the bottom of the trace names the keys; pydantic's input dump is gone. This is the codebase's own shape for a startup refusal (§0.2, the precedent), reached one step earlier than the lifespan.
- The reason in that message is cut at 2000 characters (the first version cut at 400; the seven keys alone take 376, so an eighth would have lost the tail — the first review found it).
- `format_validation_reason(exc, limit)` moves from `loader.py:349` to a new module `backend/src/packages/harness/config/validation_reason.py` — `models` cannot import the loader (the loader imports `models`) — and the loader imports it back, so `loader.format_validation_reason` and the docs table row that names it keep resolving; the row's text says where it lives.

### §1.4 The generator stops mistaking a name for a secret — `scripts/generate_examples_helpers.py`, `scripts/generate_examples_env.py`

`_stringify_default(value, env_var, *, is_env_name: bool = False)`: a name field's default is emitted as text whatever the key is called; both call sites (`:138` the template, `:219` the docs table) pass `is_env_name=is_env_name_field(cls, field_name)`. The template then ships `SERVER_ADMIN_TOKEN_ENV=ADMIN_AUTH_TOKEN` and its six siblings; `admin_token_env`'s description is corrected first, because the template comment and the docs table are that description.

**Why this is not the option the user declined.** The rule is the mechanism and stands on its own; a name blanked by hand is refused exactly the same with or without this change. But non-interactive setup takes its values from the template, and with the rule in place a template shipping blanks would make `pixi run setup -- --non-interactive` fail on every fresh checkout. The declared defaults are names, not secrets; emitting them is what the generator does for every other field, and it was blanking these only because of the spelling of the key.

### §1.5 The wizard treats a name as a required ordinary field — `wizard_fields.py`, `wizard.py`

- One predicate decides what the wizard treats as a secret: `wizard_fields.is_sensitive_env_key(key)` — the key's spelling matches a sensitive part *and* the key is not a declared name field (`declared_env_name_keys()`: a name is no secret whether it is required or optional). `EnvField.is_sensitive` reads it, and so does the summary's `mask_sensitive` (`wizard_generators.py`), so a name is asked in plain text and shown in plain text; the first version of this book fixed the asking and left the summary masking by spelling alone. A new `is_env_name` property says which fields are names. The prompt shows the current value in plain text and reads with `input`, not `getpass`.
- `_prompt_field`, for a name field whose answer and current value are both blank: prints 「{key} 是环境变量名字段，不能留空——填密钥所在环境变量的名字，如 {declared default}。」 and asks again, up to `_BOOL_PROMPT_MAX_ATTEMPTS` times, then returns the blank.
- `run_wizard` checks the collected values once before anything is written — in the real run before `write_config_files`, in `--dry-run` before the preview: `required_env_name_defaults()` keys whose value in `values` is blank after strip → `_print_error` naming each key with its conventional default, `sys.exit(1)`, no file touched. Non-interactive mode reaches the same check with the template's or the existing file's values.

- Blank is judged on the value the service reads, not on raw text (added after the first review). `parse_env_template` keeps everything after `=` as text, while python-dotenv — the reader behind pydantic-settings — decodes quotes and inline comments: an existing `KEY=""` or `KEY=  # note` was "not blank" for the wizard and blank for the next process, and `KEY= #todo` was written back, its leading space stripped, as a name that starts the service with authentication off. Now `wizard_parsers.read_env_file_values(path)` and `decode_env_value(raw)` use that same reader: a required name's current value is the decoded value from the existing file (or the decoded template default), a typed answer is decoded, and the pre-write check judges `decode_env_value` of the text exactly as it will be written after `=`. Two layers, each with its case: the load-time decode is the first to catch an inline comment — the wizard's own line parser strips the leading space and turns the comment into a name — and the check-time decode is the one that catches raw text reaching the check from elsewhere, an injected answer. The `#` rule and, on the template road, the template's own decode catch an inline comment too; only with those removed together does it go through (matrix rows 25 and 32). `python-dotenv` is declared as a direct dependency of the backend; it was a transitive one.
- A third rule closes the two side roads the first review's fix left open (found by the second review). A value that starts with `#` once stripped is a comment, not a name: `is_blank_env_name` says so, so the service refuses `KEY=#todo` too, and the wizard refuses a hand-edited template default (`KEY=  # fill me`, which the line parser strips into `# fill me`) and a typed `#todo`. (The third review found the test reading the unstripped value, so that a quoted comment with a leading space — `KEY=" # note"`, which decodes to `" # note"` — started the service with that for a name; the strip closes it.) A typed answer that counts as blank under the rule is normalised to blank before the generic "blank keeps the current value" applies, so a typed comment keeps the valid current name instead of refusing or of becoming a name; when a valid current name is kept in place of what the operator typed, one line carrying the input's `repr` says so — the first form dropped a typed name with an invisible character without a word. And the pre-write check judges the raw text about to be written before it decodes it: a value across two lines decodes on its first line only, and the raw text is what catches it.
- `EnvField.is_env_name` means every declared name field, required or optional; the re-ask and the refusal stay with the required ones. The optional name's current value is decoded like a required one's, so an existing `SEEKDB_PASSWORD_ENV=  # note` — blank for the service — is written back blank and not as the name `# note`. That rewrite was there before the slice (the third review found it); the property had meant "is a required name", which is why the first attempt at the fix did not reach the optional field. The template is read with the same reader too, for every name field — the fourth review found the template road still turning a hand-edited template's comment into the optional name — and the notice is not conditioned on a valid current value for an optional name, whose current value may legitimately be blank (the same review).
- Recorded, not fixed: `${VAR}` inside a name field is interpolated by python-dotenv in the wizard's own shell — never fail-open; pydantic-settings interpolates the same reference in the service's shell, so the wizard's refusal can be a false one. A name line the wizard's line pattern does not recognise (`export KEY=…`, a lower-case key) in a hand-edited template is copied as is and reported saved while the service refuses it — absurd input into a generated, byte-gated template, and fail-closed at the aggregate. An injected answer (`answers`, a test and automation input) for the optional name is written as given. An existing glued `SEEKDB_PASSWORD_ENV=# note` is carried as the name `# note`, exactly as the service read it before the run — outside the rule, which leaves the optional name alone. A name made only of U+3164 or U+2800 — printable characters that look blank — stays a valid name, the misspelled-name class. Reading the template whole has two side effects recorded here (the fifth review): an optional name whose template value is a quoted string across two lines is held whole and written back as its first line — the seven required names are refused for that shape; and a line of the template that python-dotenv cannot parse is reported on stderr at every run — the shipped template has none.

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

Expected: `331 passed` — the 285 that exist today (two of them changed in place) and the forty-six added.

### §3.2 Cases

Style as the repository's: `async def … -> None`, a one-line Chinese docstring, machine values only, never an implementation message as a literal — a case may assert a key's name, a declared default, an exit code, the presence or absence of one marker.

**Subprocess cases** run `sys.executable` in an empty temporary directory with an environment built for the case — a minimal base (`PATH`, `HOME`) plus what the case needs — so that neither the test root's overrides nor a developer's shell reaches them. A small local helper in the test module builds that environment and runs the interpreter.

**Why N1–N3 build the sub-configuration and do not call a bare `Settings()`:** the aggregate's field defaults are instances built while the class body runs (§0.2), so a bare `Settings()` hands the validator the sub-configurations frozen at import and never sees a key blanked afterwards. A freshly constructed sub-configuration reads the process environment through its own prefix, exactly as `build_isolated_settings` feeds the aggregate — the reading path the cases need. The singleton's own path, where the frozen defaults are the point, is N7's, in a subprocess. (The first version of this book said `monkeypatch.setenv(key, ""); Settings()`; the implementer found that it cannot see the blank.)

**`backend/src/tests/unit/test_config_env_names.py`** (new):

| Case | Arrangement and action | Expected |
|---|---|---|
| N1 `test_blank_required_env_name_refuses_settings` (parametrized over the seven keys with their declared defaults) | the key set to `""` through `monkeypatch.setenv`; the sub-configuration that reads that key is constructed freshly and passed into `Settings(...)` | `ValidationError`; the key's name and `（可填 <default>）` in `str(exc)` |
| N2 `test_every_blank_required_env_name_is_named_at_once` | two keys blank | `ValidationError`; both names in `str(exc)` |
| N3 `test_whitespace_only_env_name_is_refused` | the key set to `"  "` | `ValidationError` naming the key |
| N4 `test_optional_env_name_may_stay_blank` | `SEEKDB_PASSWORD_ENV=""`; the key is in `declared_env_name_keys()` and not in `required_env_name_defaults()`; `Settings(seekdb=SeekDBSettings())` | constructs |
| N5 `test_sub_config_alone_tolerates_a_blank_name_until_aggregated` | `ServerConfig(admin_token_env="")`, then `Settings(server=…)` with it | the first constructs; the second raises `ValidationError` naming `SERVER_ADMIN_TOKEN_ENV` |
| N6 `test_importing_the_models_module_does_not_construct_settings` | subprocess; the seven keys blank; `import packages.harness.config.models`; report whether `"settings"` is in the module's globals | exit 0; reported `False` |
| N7 `test_first_access_of_the_singleton_refuses_with_a_named_error` | subprocess; one key blank; `from packages.harness.config.models import settings` | exit code not 0; stderr names the key, `（可填 ADMIN_AUTH_TOKEN）` and the refusal; no pydantic input dump (the marker `input_value` absent) |
| N8 `test_the_shipped_template_constructs_settings` | subprocess; the environment is the template's values alone; the interpreter prints `settings.server.admin_token_env`; in the test, every required key's template value equals its declared default | exit 0; prints `ADMIN_AUTH_TOKEN`; the values equal |
| N9 `test_name_with_invisible_characters_is_refused` (parametrized: U+200B, U+FEFF, U+2060, and `ADMIN<U+200B>_AUTH_TOKEN`) | `Settings(server=ServerConfig(admin_token_env=<the name>))` | `ValidationError` naming `SERVER_ADMIN_TOKEN_ENV` — a name that merely contains an invisible character is refused too |
| N11 `test_comment_shaped_env_name_is_refused` (parametrized: `hash-todo` `#todo`, `space-comment` `# fill me`, `quoted-space-comment` ` # x` — what a quoted comment with a leading space decodes to) | `Settings(server=ServerConfig(admin_token_env=<the text>))` | `ValidationError` naming the key — a value that starts with `#` once stripped is a comment, not a name |
| N10 `test_the_singleton_is_built_once_and_cached` | in this process: `models_module.settings` read twice | the same object twice; `"settings"` in the module's globals afterwards |

**`backend/src/tests/unit/test_config_validation_reason.py`** (new): `test_format_validation_reason_names_every_location_and_cuts` — two errors, one with an empty location; the text names both and is cut at the limit.

**`backend/src/tests/unit/test_config_examples_generation.py`**: `test_template_keeps_env_name_defaults` — the seven keys have their declared default in the generated template and in the generated docs table.

**`backend/src/tests/unit/test_config_wizard.py`**:

| Case | Expected |
|---|---|
| W′1 `test_env_name_fields_are_not_sensitive` | for each of the seven keys `EnvField.is_sensitive` is False and `field_type` is `text`; for a key that is a secret (`DATABASE_PASSWORD`) it is True; for the optional name key `SEEKDB_PASSWORD_ENV` `is_sensitive` is False, `is_env_name` is True and the key is not in `required_env_name_defaults()` |
| W′2 `test_wizard_refuses_to_write_when_a_required_env_name_is_blank` | non-interactive; an existing `.env` with `TELEGRAM_BOT_TOKEN_ENV` blank → `SystemExit` code 1; the message names the key and its default — asserted as `（可填 TELEGRAM_BOT_TOKEN）`, since the bare default is contained in the key's name (the first review found the first form vacuous); no file written |
| W′3 `test_wizard_reasks_a_blank_env_name_then_aborts` | injected blank answers for one name field → asked `_BOOL_PROMPT_MAX_ATTEMPTS` times; `SystemExit` code 1; nothing written |
| W′4 `test_wizard_accepts_a_typed_env_name` | the interactive path — `builtins.input` patched to answer `MY_TELEGRAM_TOKEN` for that key's prompt and `""` for every other prompt (the first review found that the injected-answer branch never consults the name-field logic) | the written `.env` carries `TELEGRAM_BOT_TOKEN_ENV=MY_TELEGRAM_TOKEN` |
| W′4b `test_wizard_decodes_a_typed_quoted_env_name` | the typed answer is `"MY_TELEGRAM_TOKEN"`, quotes included | the written line is `TELEGRAM_BOT_TOKEN_ENV=MY_TELEGRAM_TOKEN` — the quotes do not reach the file |
| W′7 `test_wizard_refuses_quoted_and_commented_blank_names` (parametrized: `double-quoted-empty`, `single-quoted-empty`, `double-quoted-spaces`, `inline-comment`, `todo-comment`) | an existing `.env` whose `TELEGRAM_BOT_TOKEN_ENV` line is `""`, `''`, `"   "`, `  # left blank on purpose` or ` #todo`; non-interactive | `SystemExit` code 1; the message names the key and `（可填 TELEGRAM_BOT_TOKEN）`; the existing file byte-identical; no other file written |
| W′8 `test_wizard_writes_a_decoded_env_name` | an existing `TELEGRAM_BOT_TOKEN_ENV="MY_TOKEN"`; non-interactive | succeeds; the written `.env` carries `TELEGRAM_BOT_TOKEN_ENV=MY_TOKEN` |
| W′9 `test_wizard_refuses_an_injected_quoted_blank_env_name` | an injected answer of `""` — two quote characters, non-blank as text — for a required name | `SystemExit` code 1; the message names the default; nothing written — the check decodes the text it is about to write |
| W′10 `test_wizard_refuses_a_typed_comment_shaped_env_name` | the existing name is blank; the operator types `#todo` | asked three times; `SystemExit` code 1; the default named; the typed text's `repr` absent from the transcript — over a blank current value the re-ask's hints and the refusal already say enough, and the notice is not repeated; the existing file byte-identical |
| W′11 `test_wizard_refuses_a_comment_shaped_template_default` | the template's line for that key replaced by `TELEGRAM_BOT_TOKEN_ENV=  # fill me` (a hand-edited template); non-interactive | `SystemExit` code 1; the default named; nothing written |
| W′12 `test_wizard_refuses_a_multiline_env_name` | an existing `TELEGRAM_BOT_TOKEN_ENV="MY_⏎TOKEN"` — a value across two lines; non-interactive | `SystemExit` code 1; the default named; the file byte-identical — the raw text is judged before it is decoded, since a single-line decode sees only the first line |
| W′13 `test_wizard_keeps_the_current_name_when_a_comment_is_typed` | the current name is the template default; the operator types `#todo` | the written line is `TELEGRAM_BOT_TOKEN_ENV=TELEGRAM_BOT_TOKEN` — a typed comment counts as blank, and blank keeps the current value; the comment never becomes a name; the transcript carries the typed text's `repr` — the notice that the input was not used |
| W′14 `test_wizard_writes_an_optional_env_name_as_the_service_reads_it` | an existing `SEEKDB_PASSWORD_ENV=  # note` — blank for the service; non-interactive | the written `.env` has `SEEKDB_PASSWORD_ENV=` on its own line and never `SEEKDB_PASSWORD_ENV=# note` |
| W′15 `test_wizard_says_so_when_a_typed_name_is_discarded` | the operator types `ADMIN<U+200B>TOKEN` over the valid template default | the written line keeps `TELEGRAM_BOT_TOKEN_ENV=TELEGRAM_BOT_TOKEN`; the transcript carries the typed text's `repr` — the operator is told, not left with a silently dropped input |
| W′16 `test_wizard_says_so_when_a_typed_optional_name_is_discarded` | the optional name's current value is blank; the operator types `ADMIN<U+200B>PW` | the transcript carries the typed text's `repr`; the key is asked exactly once — an optional name is never re-asked; the written line is `SEEKDB_PASSWORD_ENV=` |
| W′17 `test_wizard_writes_an_optional_env_name_from_the_template_as_the_service_reads_it` | a hand-edited template whose `SEEKDB_PASSWORD_ENV=` line carries `  # fill me`; no existing `.env`; non-interactive | the written `.env` has `SEEKDB_PASSWORD_ENV=` and never `SEEKDB_PASSWORD_ENV=# fill me` — the template is read with the service's reader too |
| W′5 `test_the_wizard_output_constructs_settings` | the wizard non-interactive against copies of the real templates in a temporary directory; then a subprocess with that directory as its working directory and a minimal environment imports the singleton → exit 0 |

Existing cases that change, each stated in the report: those pinning `_stringify_default`'s two-argument form; any wizard case that relied on a name field being hidden; and the two cases that pin the old field-level constraint — `test_tools_sandbox_settings.py::TestValidation::test_token_env_must_be_non_empty` and `test_tools_browser_sidecar_settings.py::TestValidation::test_token_env_must_be_non_empty`, which assert that `ToolsSandboxSettings(token_env="")` and `ToolsBrowserSidecarSettings(token_env="")` raise. They move to the aggregate: `Settings(tools_sandbox=ToolsSandboxSettings(token_env=""))`, and the sidecar's counterpart, raise `ValidationError` naming `TOOLS_SANDBOX_TOKEN_ENV` and `TOOLS_BROWSER_SIDECAR_TOKEN_ENV`, while the sub-configuration alone constructs. The first version of this book did not list them; the review of the interrupted first delivery did (§7). The count of the command's expectation does not move: they change, they are not added. No wizard case pinned `_stringify_default`'s two-argument form or relied on a name field being hidden — the delivery found none, so the two tools cases were the only existing cases that changed.

**`backend/src/tests/unit/test_config_wizard.py` gains one case at the review of the delivery** (added by the main agent with the third site of the conflation, §1.5): W′6 `test_mask_sensitive_keeps_env_name_fields_in_clear` — `mask_sensitive` leaves a name field's value in clear and still masks a secret.

### §3.3 Mutation matrix (rows 1–11 written before the implementation, rows 12–13 added at the review of the delivery, rows 14–21 after the first review, rows 22–25 after the second, rows 26–28 after the third, rows 29–32 after the fourth; observed by the main agent with a local executor, then reverted)

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | a blank required name refuses the settings | the aggregate validator neutralised (never raises) | N1 ×7, N2, N3, N5, N7, S1, S2, N9 ×4, N11 ×3 |
| 2 | whitespace is blank | the strip removed from the shared predicate `is_blank_env_name` | N3 |
| 3 | an optional name may stay blank | the walk treating every name field as required | N4, and the two subprocess cases N8 and W′5, which build the singleton from a file whose optional name is blank |
| 4 | the template carries the declared names | the template call site no longer passing `is_env_name` | the trio case `test_generated_trio_matches_committed_files` (it regenerates and compares bytes; the other template case reads the committed file) |
| 5 | so does the docs table | the table call site no longer passing `is_env_name` | the table assertion of `test_template_keeps_env_name_defaults` |
| 6 | the wizard refuses to write a blank name | the pre-write check removed | W′2, W′3, W′7 ×5, W′9, W′10, W′11, W′12 |
| 7 | it re-asks first | the re-ask loop removed | W′3, W′10 |
| 8 | a name is not a hidden secret | the shared predicate `is_sensitive_env_key` back to the key's spelling alone | W′1, W′3, W′4, W′4b, W′13 (a name asked as a secret is asked another way), W′6, W′10, W′15, W′16 |
| 9 | import does not construct the singleton | `settings = Settings()` restored at module level | N6, N7 (the import then refuses with pydantic's dump) |
| 10 | the refusal is one named error | the guard removed (the `ValidationError` raised raw) | N7 |
| 11 | the loader's reasons name every location and carry no URL | the loader given a private copy that returns pydantic's text | `test_loader_reason_names_every_failing_location` (existing) — this is all the cases pin; a private copy that differs only in separator is not observable, and the clause is worded to what is |
| 12 | the summary shows a name in clear | `mask_sensitive` judging by the key's spelling alone, bypassing the shared predicate | W′6 |
| 13 | an optional name is no secret either | the shared predicate back to the required names only | W′1, W′16 (the optional name asked as a secret) |
| 14 | blank is judged on the decoded value | `decode_env_value` returning its input unchanged | W′9 (raw text reaching the check), W′4b (a typed quoted answer) |
| 15 | the check decodes the text it is about to write | the `decode_env_value` call removed from the check | W′9 |
| 16 | the aggregate's refusal names each key's default | the default dropped from the validator's message | N1 ×7, N7 |
| 17 | so does the wizard's | the default dropped from the wizard's refusal | W′2, W′7 ×5, W′9, W′10, W′11, W′12 |
| 18 | the singleton is built once | the line that stores it in the module globals removed | N10 |
| 19 | a name containing an invisible character is blank | the `isprintable` half of the predicate removed | N9 ×4, W′12 (the multi-line value is caught by that half on its raw text), W′15, W′16 |
| 20 | a typed answer is decoded | the decode of the typed answer removed | W′4b |
| 21 | the existing file is decoded where it is read | `read_env_file_values` replaced by the raw line parse | W′8, W′14 — the comment instances of W′7 are saved twice, by this decode and by the `#` rule, and go red only when both are removed (row 25) |
| 22 | a value that starts with `#` is a comment, not a name | the `#` clause removed from `is_blank_env_name` | N11 ×3, W′10, W′13 — a hand-edited template's comment (W′11) is now also caught by the template's own decode, and goes red only under row 32 |
| 23 | the raw text is judged before it is decoded | the raw-text half of the pre-write check removed | W′12 |
| 24 | a typed comment counts as blank | the normalisation of a rule-blank typed answer removed | W′13, W′15, W′16 (the wizard refuses, or writes the name, instead of keeping the current one) |
| 25 | rows 21 and 22 together | the load-time decode and the `#` clause both removed | W′8, W′14, W′7 `[inline-comment]`, `[todo-comment]`, W′10, W′13, N11 ×3 |
| 26 | a comment is recognised after its leading space too | the `strip()` removed from the `#` test | N11 `[quoted-space-comment]` only |
| 27 | the operator is told when a typed name is discarded | the notice removed | W′13, W′15, W′16 |
| 28 | the optional name is a name field | `is_env_name` back to the required names only | W′1, W′14, W′16, W′17 |
| 29 | the optional name is told too when its current value is blank | the notice conditioned on a valid current value again | W′16 |
| 30 | an optional name is never re-asked | `is_required` forced to True | W′16 (asked three times, and no notice) |
| 31 | the template is read with the service's reader | the template's decoded values replaced by an empty mapping | W′17 |
| 32 | rows 22 and 31 together | the `#` clause removed and the template not decoded | N11 ×3, W′10, W′11, W′13, W′17 |

### §3.4 Observed (main agent; 361 cases on the unmutated tree across the sixteen files the executor runs — the fifteen of §3.1 and the loader's file; every row restored byte-identical; failures and setup errors both compared)

| Row | Failed / passed | Red, as specified |
|---|---|---|
| 1 | 20 / 341 | N1 ×7, N2, N3, N5, N7, S1, S2, N9 ×4, N11 ×3 |
| 2 | 1 / 360 | N3 |
| 3 | 3 / 358 | N4, N8 and W′5 — the two subprocess cases build the singleton from a file whose optional name is blank |
| 4 | 1 / 360 | T1 |
| 5 | 1 / 360 | G1 |
| 6 | 11 / 350 | W′2, W′3, W′7 ×5, W′9, W′10, W′11, W′12 |
| 7 | 2 / 359 | W′3, W′10 |
| 8 | 9 / 352 | W′1, W′3, W′4, W′4b, W′6, W′10, W′13, W′15, W′16 |
| 9 | 2 / 359 | N6, N7 |
| 10 | 1 / 360 | N7 |
| 11 | 4 / 357 | L7, and the model-entry slice's wizard case `test_back_fill_aborts_at_once_on_a_gap_entry_with_a_non_limit_fault` (three instances) — the loader's private copy puts pydantic's URL back into a reason |
| 12 | 1 / 360 | W′6 |
| 13 | 2 / 359 | W′1, W′16 |
| 14 | 2 / 359 | W′9, W′4b |
| 15 | 1 / 360 | W′9 |
| 16 | 8 / 353 | N1 ×7, N7 |
| 17 | 10 / 351 | W′2, W′7 ×5, W′9, W′10, W′11, W′12 |
| 18 | 1 / 360 | N10 |
| 19 | 7 / 354 | N9 ×4, W′12, W′15, W′16 |
| 20 | 1 / 360 | W′4b |
| 21 | 2 / 359 | W′8, W′14 — W′7's comment instances stay green: the `#` rule catches them |
| 22 | 5 / 356 | N11 ×3, W′10, W′13 |
| 23 | 1 / 360 | W′12 |
| 24 | 3 / 358 | W′13, W′15, W′16 |
| 25 | 9 / 352 | W′8, W′14, W′7 `[inline-comment]`, `[todo-comment]`, W′10, W′13, N11 ×3 |
| 26 | 1 / 360 | N11 `[quoted-space-comment]` |
| 27 | 3 / 358 | W′13, W′15, W′16 |
| 28 | 4 / 357 | W′1, W′14, W′16, W′17 |
| 29 | 1 / 360 | W′16 |
| 30 | 1 / 360 | W′16 |
| 31 | 1 / 360 | W′17 |
| 32 | 7 / 354 | N11 ×3, W′10, W′11, W′13, W′17 |

What the observation corrected. Row 3 was unobservable on the first completed delivery: the optional name field was not declared, so no mutation of the "required" test could change anything — the matrix found the dead branch before the review did. Row 4's first expectation named a template case that reads the committed file and cannot see the generator; the trio case is the one that regenerates. Rows 8 and 9 gained collateral that is the clause itself — a name asked as a secret, a refusal that is pydantic's dump again. And after the first review the matrix again corrected its own author: rows 14 and 15 were first written to go red through W′7, but the wizard decodes an existing file where it reads it, so by the check the value is already blank — the check's own decode guards raw text that reaches it from elsewhere, and only a new case (W′9, an injected answer) could see it; row 21 on `58d9c85`, before the `#` rule, showed the division of labour between the two layers — without the load-time decode the two comment instances passed, the three quoted ones were still caught by the check — which is the fail-open the reviewer found, pinned where it lives; on the final tree that is row 25, both protections removed at once. After the third review the matrix corrected its author twice more: row 13's mutation named an import that the fix had just removed, so thirty-seven cases went red on a `NameError` and not on the rule — a mutation has to be written in names the file still has; and `EnvField.is_env_name` was found meaning "is a required name" at the moment the optional field was being wired to it — a property named for a set has to mean the set.

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 331 passed |
| Full unit suite | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run tests-unit` | exit 0 — the count equals the last run's plus forty-six |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | clean |
| Repo gates | from the repository root: `TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run gates` (after the assertion baseline refresh) | exit 0 |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0 |
| Red probes | `cd backend && pixi run red-probe --symbol packages.harness.config.env_names:find_blank_env_names`; `… --symbol packages.harness.config.validation_reason:format_validation_reason` | RED through assertion failures |
| Generated files | `pixi run gen-examples`, `pixi run python ../scripts/generate_examples_env.py --sync-docs` idempotent on the final tree | no diff |
| Mutations | §3.3 | every row red for the stated reason |
| The fault, gone, by hand | the probe `/tmp/opencode/t46/probe_blank_names.py` on the final tree | the shipped form imports; blanking any one of the seven refuses with the key named |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice blank-env-names-fail-closed` | 8/8 PASS on the final tree |

Acceptance narrative for the LEDGER: "A blank environment-variable name refuses to start. One rule, declared as a type on the seven name fields, is enforced wherever a Settings is built through validation and names every offending key with its conventional default; whitespace, a name containing an invisible character and a value that starts with # once stripped all count as blank. Importing the configuration module no longer constructs the aggregate or the singleton — the sub-configurations' defaults are still built at import — and the first access that finds the configuration invalid raises one named CONFIG_INVALID. The template and the wizard carry the declared names instead of blanking them as if they were secrets; the wizard judges a name on the value the service reads (python-dotenv decodes quotes and inline comments) and refuses to write a blank one in every mode, having written nothing. The comments that called a blank name 'authentication off' are corrected."

---

## §5 Risks and mitigations

1. **The singleton is built later than before.** For the fifteen importers nothing changes in practice — they read `settings` at import and that is when it is built; only importers that never read it (the wizard, the generators, tools) stop paying for it. The net is the full unit suite, run by the implementer once and by the gates after.
2. **A sub-configuration built alone with a blank name is tolerated** (§1.2). No production path builds one alone; the case N5 states the boundary and the review sees it.
3. **The template changes** for seven keys: a developer who copied the old template keeps a working file only because their names were already filled — a blank name never started. The wizard's check and the refusal's message tell an operator with an old broken file what to fill.
4. **The wizard's hidden-input behaviour changes** for seven keys: they are names, and the summary shows them. No secret is shown. (The summary's masking was the third site of the conflation; the first version of this book had left it out of the whitelist, and its claim here was untrue until the review of the delivery fixed it.)
5. **Two new source files** need red probes, coverage and tracking before the suite runs.
6. **A direct dependency.** The wizard now imports python-dotenv, the reader behind pydantic-settings; it is declared in `backend/pyproject.toml` and the lock gains the one requirement line. It was already a transitive dependency of two packages in the lock.
7. **Subprocess cases are slower than the rest** (about a second each) and depend on the interpreter's environment being built for them; the helper keeps that in one place.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git command, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new backend case is `async def … -> None`; no sleep; every wait bounded; a subprocess case waits on the process, with a timeout.
- **1.5 / 15.x**: Google-style Chinese docstrings on the backend; no metadata in comments (no date, no slice or ledger identifier, no review reference); read the whole docstring or comment block before editing it.
- Do **not** run `assertion_freeze.py`, `coverage-gates`, `verify-slice`, `gates`, `docs-truth`, `doc-counts`, `conftest-env`, `red-probe-gate` — the main agent does that.
- Create exactly two files: `backend/src/packages/harness/config/env_names.py` and `backend/src/packages/harness/config/validation_reason.py`; the two new test files are named in §3.2.
- **Whitelist (edit only these)**: `backend/src/packages/harness/config/models.py`, `config/env_names.py` (new), `config/validation_reason.py` (new), `config/loader.py` (the import of `format_validation_reason` and `__all__` only), `config/wizard.py`, `config/wizard_fields.py`, `config/wizard_generators.py` (`mask_sensitive` and its import only — added at the review of the delivery), `config/wizard_parsers.py` (the two decoding functions), `backend/pyproject.toml` and `backend/pixi.lock` (the one dependency line), `app/main.py` and `app/api/channels_qq.py` (one docstring each — all four after the first review), `backend/src/packages/harness/channels/qq/qq_client.py` (one docstring — after the second review), `backend/src/conftest.py` (the comment only — the seven overrides stay), `backend/red_manifest.toml`, `scripts/generate_examples_helpers.py`, `scripts/generate_examples_env.py`, the generated `backend/.env.example`, the test files `test_config_env_names.py` (new), `test_config_validation_reason.py` (new), `test_config_wizard.py`, `test_config_examples_generation.py`, and — only where a case must change because of this slice — the other ten files of §3.1; `docs/backend/config.md`, `docs/backend/README.md`, `docs/backend/channels.md`.
- **Out of scope**: every other field default of `Settings` (do not turn them into `default_factory`), `config/settings.py`, `config/auth_policy.py`, `app/` (two docstrings excepted), the frontend, `docs/LEDGER.md`, `scripts/.assertion_baseline.json`.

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

**Round 1 — tree `a6ccc79`, 2026-12-10 09:58 — `VERDICT: FAIL`, `Counts: P0=0 P1=0 P2=3 P3=9`.** Report verbatim: `.omo/handoff/t46/oracle-round-1.md`. The reviewer confirmed the decision on the real process path — every one of the seven keys, blank or whitespace, refuses through `import app.main` and through `python -m uvicorn app.main:app` with one `CONFIG_INVALID` naming the key and its default — and found the walk complete (31 classes), the lazy singleton harmless to its fifteen importers and `alembic/env.py`, the generator's change confined to seven fields, authentication weakened nowhere.

- **P2 — the wizard judged "blank" on raw text.** python-dotenv, the reader behind pydantic-settings, decodes quotes and inline comments: an existing `KEY=""` or `KEY=  # note` was not blank for the wizard and blank for the next process; `KEY= #todo` was written back, leading space stripped, as a name that starts the service with the admin token resolved to `''`. The fail-open this slice exists to close, inside the gate that was meant to close it.
- **P2 — a vacuous assertion.** W′2 asserted that the refusal names the default, but the key's name contains the default.
- **P2 — three sentences said the import reads or builds no configuration.** The sub-configurations' defaults are still built at import.
- **P3 (nine)**: the README conflated the two faces of the refusal; the test root's comment said the wrong cases run in subprocesses; matrix row 11 claimed more than its cases pin; four behaviours without a case (the default in a refusal, the singleton's cache, the interactive accept path, invisible-only names); two more places calling a blank name "authentication off"; the 400-character cut; no lock around the singleton's build; the book's summary stronger than the code.

**What was done with each.** The main agent reproduced the first P2 with a probe (`/tmp/opencode/t46/probe_dotenv_blank.py`: `""`, `''`, `"   "` and an inline comment all decode to blank while the wizard's raw text is non-blank) and fixed the wording findings itself (`d8cff46`): the three sentences, the README row, the comment in the test root, two docstrings in `models.py` and one each in `app/main.py` and `app/api/channels_qq.py`, the clause of row 11, the summary's fifth line. The rest was implemented by a third agent and verified by the main agent: the wizard decodes with the service's own reader in two layers (§1.5) and `python-dotenv` is declared; `is_blank_env_name` is the one definition of blank and invisible-only names are refused; the refusal is cut at 2000; ten cases were added and three strengthened in place (§3.2); the matrix gained rows 14–21 (§3.3, §3.4).

**Recorded, not fixed (P3).** The singleton's build has no lock: two threads racing for the first access each build one (the reviewer saw it in 300 of 300 trials at a 20 µs switch interval and in none at the default), and `importlib.reload` leaves the old instance bound to the old classes. No production path does either; all importers read the singleton at import, on the main thread.

**Lessons of the round.** A gate is only as good as the reader it judges with: the wizard and the service had two definitions of "what a value is", and the gate sat on the wrong one — when a tool must agree with a service about a file, both read it with the same code or they do not agree. And an assertion about a message must name something the message would not contain by accident.

**Round 2 — tree `58d9c85`, 2026-12-10 12:22 — `VERDICT: FAIL`, `Counts: P0=0 P1=1 P2=1 P3=7`.** Report verbatim: `.omo/handoff/t46/oracle-round-2.md`. The reviewer confirmed every fix of round 1 on the real surface: the five quoted and commented shapes are refused in non-interactive, interactive and `--dry-run` mode with the directory byte-identical; a quoted name, a plain name and a fresh checkout save and are written decoded; `decode_env_value`, `read_env_file_values` and pydantic-settings' own reader agree on 42 of 44 inputs; non-name fields are unchanged in parse, display and write; W′2 can fail; the three import sentences are true.

- **P1 — CI's pixi rejects the lock file.** The local pixi (0.86.0) normalised a virtual-package marker when it re-locked, `__unix=0=0` to `__unix=0`. CI pins 0.82.0, which calls that lock "not up-to-date" and fails `pixi install --locked` at its setup step. The main agent had seen the two-line diff and dismissed the second line as harmless.
- **P2 — the acceptance narrative above still said the import constructs nothing** — the phrase corrected in the code and the documents in round 1, surviving in the text the LEDGER would have carried.
- **P3 (seven)**: one docstring site of round 1's finding left open; the wizard's refusal named only 「留空」 for an invisible-character name, and four docstrings said 「仅含」 where the code refuses a name that merely contains one; two side roads on which a comment still became a name (a hand-edited template default, a typed `#todo`); `${VAR}` in a name field interpolated in the wizard's own shell; a value across two lines checked on its first line only; the counts off by one (the main agent added W′9 after taking the implementer's count and did not recount); a stale facade docstring.

**What was done with each — by the main agent, no implementer.** Line 5 of the lock restored and the dependency line kept; `pixi lock --check` is up to date under 0.82.0 (the reviewer's binary) and under 0.86.0. The narrative rewritten; the comment in the test root and the docstring of `qq_client.py` corrected. `is_blank_env_name` gained its fourth form — a value that starts with `#` is a comment, not a name — which closes both side roads and makes the service refuse `KEY=#todo` as well (§1.5); a typed answer that counts as blank is normalised to blank, so a typed comment keeps the valid current name; the pre-write check judges the raw text before it decodes it, which is what catches a value across two lines; the wizard's refusal and four docstrings now say 「含」. Seven cases were added (one instance of N9, N11, W′10 to W′13); the matrix gained rows 22–25 (§3.3, §3.4); the facade docstring lists the two decoding functions; the counts are taken on the final tree. `${VAR}` is recorded, not fixed (§1.5).

**An incident with the executor, in this round.** A combined row (two mutations at once) crashed after it had written its first mutation and before it reached the restore — the restore depended on a variable the crash left unassigned — so the tree carried a mutated line for about two minutes. The next row's anchor check found it; the line was put back by hand, the two files most affected were run (129 passed), and the executor now validates every anchor before it writes anything and restores on every path. No observation in §3.4 was taken on a mutated tree: the crash happened after the rows of the earlier run had all restored, and the rows rerun afterwards were rerun on the restored tree.

**Lessons of the round.** A lock file is written by the version that will install from it — CI's pinned pixi; a re-lock on a newer one is not done until its diff has been read line by line and checked with the pinned version. A count taken from a report is stale the moment one more case is added; count on the final tree. And a rule that refuses a shape of value in one place should refuse it in every place that reads the same file, or the next reader finds the road that was left open.

**Round 3 — tree `500fce1`, 2026-12-10 13:57 — `VERDICT: PASS`, `Counts: P0=0 P1=0 P2=0 P3=6`.** Report verbatim: `.omo/handoff/t46/oracle-round-3.md`. The reviewer ran the backend CI job on a clone with pixi 0.82.0 on `PATH` for every step — setup exit 0, `install --locked` with a shared cache and again with an empty one, `tests-all` 4148 passed, coverage and root gates exit 0 — confirmed the lock is `main`'s plus one line, found the acceptance narrative true sentence by sentence, every case of the round able to fail for its stated reason, rows 21, 22 and 25 as the book says, and the tree intact after the executor incident. Six P3s were left to the main agent's discretion.

- **A quoted comment with a leading space still became a name.** `KEY=" # note"` decodes to `" # note"`; the `#` clause read the unstripped value, so the service started with that for a name and the token resolved to empty outside production — one space from the refused shape.
- **A typed name containing an invisible character was discarded without a word.** The normalisation of the second round turned every rule-blank typed answer into blank; for a comment that is the design, for a mistyped name it hid the operator's mistake.
- **The user-facing documents did not carry the fourth form**; and one sentence of §3.4 was stale for row 21.
- **One shape recorded, one fixed:** a name line the wizard's line pattern does not recognise is copied and reported saved (absurd input into a byte-gated template, fail-closed at the aggregate) — recorded; and the optional name with an inline comment, which any wizard run wrote back as a name — pre-existing, and fixed below.

**What was done with each — by the main agent.** The `#` test now reads the stripped value (N11 gained `quoted-space-comment`; row 26). When a valid current name is kept in place of a rule-blank typed answer, one line carries the input's `repr` (W′13 asserts it, W′15 is the invisible-character case; row 27). The three documents were brought to the code. The optional name's current value is decoded like a required one's — which needed `EnvField.is_env_name` to mean every declared name field, since it had meant "is a required name" — and the re-ask stays with the required ones (W′14; row 28; W′1 now asserts the optional field is a name field and not a required one). The book records the two shapes and corrects its sentence. Three cases were added; the matrix gained rows 26–28 (§3.3, §3.4).

**Why these three were fixed rather than recorded.** The reviewer called them discretionary and did not hold the merge for them. The first two are the class this slice exists to close — a comment read as a name, and an input dropped without telling the operator — one space and one character away from shapes the slice refuses. The third was there before the slice, in a field the slice declares. All three change behaviour, so they go back for a narrow review before the slice is closed.

**Lessons of the round.** A rule about the shape of a value has to be written on the shape the reader produces: the clause was written against the raw text and the reader strips nothing. A tool that overrides an operator's input owes it a line saying so. And a property named for a set has to mean the set — `is_env_name` meaning "required name" is what left the optional field on the raw-text road twice.

**Round 4 — tree `4974bb9`, 2026-12-10 15:19 — `VERDICT: PASS`, `Counts: P0=0 P1=0 P2=0 P3=7`.** Report verbatim: `.omo/handoff/t46/oracle-round-4.md`. A narrow review of the three behaviour changes of the round before. The reviewer confirmed each on the real surface — `KEY=" # note"` refused for all seven keys through the singleton and through `import app.main`; every shape the third round had verified unchanged; the notice printed exactly once in each of the eight cases where it should fire and never otherwise; the optional name asked as plain text, never re-asked, never refused, written as the service reads it; the lock and the install still right under CI's pixi — and left seven P3s to the main agent's discretion.

- **Two leftovers of the round before, on the optional name:** a hand-edited template's inline comment still became the optional name (the fix had covered the existing file, not the template road); and a typed name with an invisible character was still dropped without a word when the optional name's current value was blank (the notice asked for a valid current value).
- **Two clauses without a case:** the re-ask's `is_required` gate and the notice's "valid current value" half.
- **Wording:** the re-ask described as every name field's in two places; the notice's reason wrong for a typed quoted blank; two sentences of this record contradicting the tree; the matrix's row 3 calling two subprocess cases "in-process constructions"; the narrative's "starts with #" missing "once stripped"; U+3164 / U+2800 recorded in the drafts but not in the book.

**What was done with each — by the main agent.** The template is now read with the service's reader for every name field, so the fallback to a template value is the value the service reads (W′17; rows 31 and 32). The notice no longer asks for a valid current value on an optional name, whose current value may legitimately be blank (W′16; rows 29 and 30). The two clauses have their cases (W′10 asserts that no notice follows the re-ask over a blank current value; W′16 asserts one prompt and the notice). The wording was corrected in the document, the docstring, the notice and the book; row 3 says what its collateral is; the record says one shape recorded and one fixed; the narrative says "once stripped"; the two characters are recorded in §1.5. Two cases were added; the matrix gained rows 29–32 and four rows gained W′16 as collateral (§3.3, §3.4).

**A closing rule for this slice, set here.** Every behaviour change goes back for a narrow review, and each round's discretionary findings are fixed only when they change behaviour in the class this slice exists to close; wording, records and cases that pin an existing clause are fixed without a further round. From the next round on, a discretionary P3 that does not fall in that class is recorded, not fixed — otherwise the slice never closes.

**An incident with the executor, the second.** The network dropped while the full matrix ran; the process was killed in the combined row, after both mutations had been written and before the restore. The working tree carried two mutated lines for seven minutes. The integrity probe (`/tmp/opencode/t46/probe_matrix_anchors.py` — every anchor of every row counted on the tree, no test run) found them; the lines were put back by hand and the tree re-verified. The executor now writes an on-disk undo journal before any mutation lands — original bytes and two hashes — and refuses to run while a journal is left; `--recover` restores a file only if it is still in its mutated state, and refuses one that was changed since, so that a stale journal can never overwrite a later edit. The right design is not to mutate the real tree at all but a scratch export, as the reviewers do; that is the change to make before the next slice's executor runs.

**Lessons of the round.** A fix that covers one road has to be checked against every road that reads the same value — the existing file was fixed, the template was not. A condition written for one field ("a valid current value") has to be asked of every field the code now serves. And a tool that mutates the working tree owes a recovery that survives its own death — the restore in a `finally` is not one.

**Round 5 — tree `1dc0551`, 2026-12-10 16:54 — `VERDICT: PASS`, `Counts: P0=0 P1=0 P2=0 P3=2`, `Next round scope: none`.** Report verbatim: `.omo/handoff/t46/oracle-round-5.md`. A narrow review of the two behaviour changes of the round before. The reviewer ran the CI job on a clone with pixi 0.82.0 on `PATH` for every step — lock, install, targeted command, both suites, coverage, root gates, red probes, generators — and took a differential of 75 template scenarios and 66 existing-file scenarios between the old tree and the new: 126 identical, and every difference is a comment offered blank, the two-line shape, an `export` line's value, the new stderr line, or the summary line of a run refused on both trees. No scenario goes from refused to saved. The offered value of every name field is the service's reading of the file, for the shipped template and for a hand-edited one; the optional name is never re-asked and never refused in fifty typed runs; the notice fires exactly once where it should and never otherwise; the matrix says what the book says on 31 of 32 rows.

- **Two P3s, both outside the class the closing rule names.** One is a record — reading the template whole holds an optional name's two-line template value whole and writes back its first line, and python-dotenv's warning now covers the whole template — and one is a sentence of §1.5 that the matrix contradicted.
- **Done without a further round, as the rule provides:** both are in §1.5 now; the document and the docstring say that every name field's template value is decoded and that an optional name is told over a blank current value too.

**The slice's review is closed on this tree.** Five rounds: FAIL, FAIL, PASS, PASS, PASS; thirty-six findings in all, each closed or recorded; three of them held behaviour that would have failed a real deployment or reopened the class the slice closes — a gate built on the wrong definition of a value, a lock file the pinned installer rejects, a comment one space from the refused shape.
