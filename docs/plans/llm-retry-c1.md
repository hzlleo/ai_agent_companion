# The LLM call path's three retry numbers become configuration (audit S4-c1)

## 0. Summary

Three numbers govern how an LLM call retries — the attempt cap (3, first call included), the exponential-backoff base (0.5 s) and the ceiling on an honoured 429 `Retry-After` (30 s). They stand as constructor defaults in two classes: `LlmGateway.__init__` (`gateway.py:198-200`) and `LlmHttpClient.__init__` (`client.py:359-361`). Seven places construct the gateway in source and none passes a retry argument, so the production-effective values are the gateway's defaults (the audit's note M03, `verdicts.md:1022`). The audit's S4 names them (`verdicts.md:973`; the rows at `:38-40`). This slice — the first of three under S4-c — moves them into `LlmEndpointConfig`, the settings face the gateway already reads when it builds a client, and takes the gateway's defaults away. Behaviour does not change on the defaults.

## 1. Measured before the fix (main agent's probe and the exploration; tree `f97dd5f`)

`probe_pre_c1.py` (`/tmp/opencode/s4c-probe/probe_pre_c1.log`); the pin sites by the exploration (`/tmp/opencode/s4c-probe/pins.md`, part A).

**1.1 The owner today.** `LlmEndpointConfig` (`config/models.py:458`, `env_prefix="LLM_"` at `:638`; aggregated as `Settings.llm` at `:1994`) carries no retry field. It is a global face — the default-endpoint fallback — not per registry entry: the registry's type is `LlmConfig` and the per-call wire contract `LlmClientConfigModel` (`config/llm_wire.py:18-37`) has no retry field. The gateway reads this section when it builds a client: `settings.llm.api_key` (`gateway.py:931`), the budgets (`:1068-1070`); the settings it resolves at `:920` — its own when constructed with one, else `global_settings`.

**1.2 The defaults and their readers.** `LlmGateway.__init__` (class `gateway.py:181`): the three defaults at `:198-200`, stored at `:242-244`, passed to the client in `_build_client` (`:900`) at `:938-940`; its docstring describes them at `:219-221`. `LlmHttpClient.__init__` (class `client.py:342`): the same three defaults at `:359-361`, stored at `:383-385` — the attempts clamped by `max(1, …)` — and read by `_retrying` (`:547-559`: `stop_after_attempt` at `:550`, the backoff `multiplier` at `:553` and its derived cap `max(1.0, value × 8)` at `:554`) and by the cap on a honoured `Retry-After` (`:716-718`). The helper that prefers `Retry-After` and falls back to the backoff is `_WaitRetryAfterFallback` (`client.py:178-203`); `parse_retry_after_seconds` at `:150-175`. Neither class exports the numbers; there is no module constant.

**1.3 The construction sites.** Seven in source, none passing a retry argument: `app/main.py:298-304` (with settings, the usage recorder and counter, and the logprob flags — the production-effective point), `app/api/memories.py:163` and `app/api/look_at.py:107` (bare), `chat/cli.py:344-349` (with settings), `multimodal/sticker_service.py:157`, `multimodal/look_at.py:134` and `channels/wechat_gui/wechat_gui_reader.py:122` (bare). A bare gateway resolves `global_settings` at build time (`gateway.py:920`), so a value read there from the section reaches all seven; a value passed at the construction sites would not.

**1.4 The registration surfaces.** The test environment's `LLM_` block in `backend/src/conftest.py:117-132` (for instance `:125`); the generator's `_ENV_SECTIONS` carries the class (`scripts/generate_examples_env.py:74`) and the wizard's step table its prefix (`config/wizard_generators.py:62`) — after the `LLM_INTIMATE_` row at `:61`, an order the comment at `:59-60` requires. No `LLM_RETRY_*` key stands anywhere.

**1.5 The tests.** Every test passes its retry values explicitly and none pins the defaults 3 / 0.5 / 30.0: `test_llm_client.py` — the `make_client` helper and `:230`, `:248`, `:266` (attempts 2 → exactly two calls), `:284`, `:301`, `:318` (a ceiling of 0.25 caps a `Retry-After` of 0), `:332`; `test_llm_gateway.py` — the `_gateway` helper at `:150-170` whose comment says the gateway layer does not retry by default, `:455` (attempts 1), `:471-491` (attempts 3); and constructions without retry arguments or with attempts 1 in `test_llm_intimate_channel.py:252-253`, `:784-785`, `:831-832`, `test_llm_tool_calling.py:254`, `:364-365`, `test_llm_route_policy.py:287-288`, `test_llm_embeddings.py:88`, `:287-288`, `:341-342`, `:365-366`, `:426-427`.

**1.6 The documents.** `docs/backend/llm.md:96-98` — the assembly block quoting the three defaults with their comments; `:359` — 「429 尊重 `Retry-After` 头（秒数或 HTTP-date；封顶 `retry_after_max_seconds`），缺失回落指数退避」; the error table `:364-367` and `:378` describe the mechanism without a number. `docs/backend/config.md:50` — the generated `LLM_` row, no retry key today. No document states the derived cap 「× 8」.

**1.7 Zero, today.** Attempts 0: the client clamps to 1 (one attempt, no retry); the gateway stores the raw value. Wait 0: no wait between retries; the derived cap floors to 1.0. Ceiling 0: every honoured `Retry-After` collapses to 0 — the 429 cooldown is silently gone.

## 2. Design

**2.1 Three fields on `LlmEndpointConfig`.**

| field | env key | default | bound |
|---|---|---|---|
| `retry_attempts` | `LLM_RETRY_ATTEMPTS` | 3 | `ge=1` — 0 has no meaning the client does not already clamp away; 1 is one attempt, no retry |
| `retry_wait_seconds` | `LLM_RETRY_WAIT_SECONDS` | 0.5 | `ge=0` — 0 = no wait between retries (the derived cap floors to 1.0) |
| `retry_after_max_seconds` | `LLM_RETRY_AFTER_MAX_SECONDS` | 30.0 | `gt=0` — 0 would nullify the 429 cooldown |

The derived backoff cap — the base times eight, floored at 1.0 (`client.py:554`) — stays a formula.

**2.2 The gateway takes them from the section; the defaults go.** `LlmGateway.__init__`'s three parameters become optional overrides (`None` = take the value from the resolved settings' `llm` section); `_build_client` resolves each the way it reads the budgets — the override if given, else the section — and passes the resolved values at `:938-940`; the stored attributes at `:242-244` hold the overrides. `LlmHttpClient.__init__`'s three defaults are deleted: the gateway always passes them, and a direct construction names its values. The two constructors' docstrings name the keys. The seven construction sites do not change.

**2.3 The registration.** Three overrides with the default values in the `LLM_` block of `backend/src/conftest.py`; the template and the generated rows regenerate. No new section and no new wizard row: the class and the prefix are registered, and the order of the two LLM rows stays.

**2.4 The documents.** `llm.md:96-98` — the assembly block shows the section's keys beside the defaults; `:359` — the ceiling named by its key with its default.

**2.5 What does not change.** The retry mechanism (`_retrying`, `_WaitRetryAfterFallback`, the cap on `Retry-After`). The derived cap. The intimate channel's own settings. The registry and the wire contract. The frontend. The compose files.

## 3. Whitelist

**Source.** `backend/src/packages/harness/config/models.py`; `backend/src/packages/harness/llm/gateway.py`; `backend/src/packages/harness/llm/client.py`; `backend/src/conftest.py`.

**Generated, never hand-edited.** `backend/.env.example`; the generated table of `docs/backend/config.md`.

**Documents.** `docs/backend/llm.md`.

**Tests.** `test_config_settings.py`; `test_llm_gateway.py`; `test_llm_client.py`; and test files that construct `LlmHttpClient` without a retry argument.

**Not allowed.** `client.py`'s retry mechanism beyond its constructor and docstrings. `config/llm_wire.py`. The registry. The intimate channel. `docs/backend/llm.md`'s error tables. The frontend. Any baseline. Git.

## 4. Cases, matrix, gates

**4.1 The expected values, by hand.** **The implementer checks each against the tree before pinning it and reports every discrepancy with the rule that decides it.**

- The three defaults as §2.1 lists them; each reads its env key.
- 0 refused on the attempts and on the ceiling; 0 accepted on the wait; −1 refused on all three.
- A gateway built with a section of attempts 7, wait 0.25 and ceiling 4.5 and no overrides builds its client with those three values; the same gateway given an override of attempts 2 builds with 2 and the section's other two.
- A bare gateway builds with whatever `global_settings` carries.

**4.2 Cases.** Each asserts structure and machine values; no test name or docstring carries a slice identifier or a case code; a number that appears verbatim in the implementation is not asserted as a literal inside an `assert` unless it is the default the case exists for.

*D — the settings, in `test_config_settings.py`*

| id | case | what it pins |
|---|---|---|
| D1 | `test_llm_retry_defaults_and_env` | the three defaults with the overrides removed; each reads its env key; the bounds of §4.1 |
| D2 | `test_the_llm_retry_keys_are_registered_and_claimed` | the template and the generated row carry the three keys with their defaults |

*W — the wiring, in `test_llm_gateway.py`*

| id | case | what it pins |
|---|---|---|
| W1 | `test_the_gateway_takes_its_retry_values_from_the_section` | a gateway built with a `Settings` whose `llm` section carries 7 / 0.25 / 4.5 and no overrides builds its client with them |
| W2 | `test_a_gateway_override_wins_over_the_section` | an override of attempts 2 against a section of 7 builds with 2 and the section's wait and ceiling |
| W3 | `test_a_bare_gateway_follows_the_global_settings` | `LlmGateway()` with `global_settings` carrying 6 / 0.75 / 12.0 builds its client with them — the path of the five bare sites |
| W4 | `test_the_client_requires_its_retry_values` | `LlmHttpClient`'s three parameters have no default |

*P — the existing pins, untouched*: every client case passes its values explicitly and keeps its assertion; the gateway helper's default of attempts 1 stays an explicit override.

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices. The table is the plan; the measured one is §6's.

| # | mutation | must turn red |
|---|---|---|
| 1 | the builder passes a literal for the attempts | W1, W3 |
| 2 | the builder passes a literal for the wait | W1, W3 |
| 3 | the builder passes a literal for the ceiling | W1, W3 |
| 4 | the builder ignores an override | W2 |
| 5 | a default is changed on the class | D1 |
| 6 | a bound is moved on the class | D1 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The usage budget ceiling, the config backup count and the SeekDB statistics timeout** — S4-c2 and S4-c3.
- **A per-endpoint retry policy.** The section is global; the registry and the wire contract do not change.
- **The derived backoff cap.** A formula stays a formula.

## 6. Record of the work and the review rounds

**Status.** The book is written; nothing is implemented. Measured before the fix on `f97dd5f` (`/tmp/opencode/s4c-probe/probe_pre_c1.log`).
