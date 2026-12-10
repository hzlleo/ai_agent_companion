# Task book — The wizard's back-fill asks the endpoint and pre-fills the context length; a fault outside the gap entries is found before the first question (T47)

## Summary (12 lines)

1. Scope: ledger T47 (P3) — the setup wizard's back-fill of the three capability numbers of an LLM model entry. Two halves, both the user's decision of 2026-12-09. First, the back-fill only printed how to look the numbers up; the user asked for the audit's query + pre-fill. Second, a fault outside the gap entries — a complete entry that breaks a rule, an unknown role, a non-mapping member, a container rule — was found only after every question had been answered, and the typed answers were thrown away.
2. The user's decision, verbatim: 「“向导不查询模型端点来预填数字，只打印查证方法” -> 按审计推荐的查证+预填加上。」 and 「“缺口条目之外的违规” -> 也修一下」.
3. What the audit recommends, verbatim (`docs/plans/hardcoded-limits-verdicts.md`, Q2.4, scheme 甲): 「附查证方法（vLLM 启动参数 `--max-model-len`、模型卡的 context length、`GET /v1/models` 的 `max_model_len`）… 向导可在端点提供 `max_model_len` 时预填、由用户确认。」 The pre-fill therefore has exactly one sanctioned source: `max_model_len` on `GET {base_url}/models`, and it pre-fills exactly one number, `max_context_length`. The endpoint does not provide the other two; the operator still types them.
4. The query is a read of the endpoint's model list: `GET {base_url}/models` (the entry's `base_url` already carries `/v1`, as the transport client assumes for `/chat/completions`), `Authorization: Bearer <key>` when a key resolves, then the card whose `id` equals the entry's `model` and its `max_model_len`. One request per gap entry; five seconds each; no retry; any failure — unreachable, an error status, a malformed body, a model not listed, a missing or null field — leaves that entry without a pre-fill and never stops the wizard.
5. The operator confirms every pre-filled value: the prompt shows it, Enter accepts it, a typed integer overrides it. Nothing is written that the operator has not confirmed.
6. A fault outside the gap entries is judged before anything is printed or asked: a copy of the section with the gap entries taken out is given to the loader's own function, and a rejection aborts at once with the loader's reason — no hint, no query, no question, nothing written. `--dry-run` makes the same judgement and fails the same way.
7. Where the code goes: a new module in the `llm` package owns the request (the package already imports `pools` and `config`); the wizard's back-fill owns the pre-fill and the pre-check. Key resolution stays in one place — `config/llm_wire.py` gains the function the wizard and the gateway both call.
8. The wizard does not start a `PoolManager` for the query (it would start the SeekDB pool and the thread pool, and it needs a `Settings` — in a directory whose configuration is what the wizard is fixing). It builds the shared client with the sanctioned builder, once, for every entry, and closes it.
9. Behaviour that does not change: the loader's rules, the admin API, the console form (T48), the non-interactive mode (gaps are still a failure with a list), the abort semantics (no write, no backup), the atomic write.
10. Tests: every probe case runs on `httpx.MockTransport` — no case in the repository makes a real outbound call; every existing back-fill case that reaches a prompt injects a probe. The matrix rows are listed in §3.3.
11. Out of this slice: llama.cpp's `meta.n_ctx` and Ollama's `/api/show` (not in the audit's text — §1.7); a pre-fill for the two numbers the endpoint does not report; T39's other recorded observations; T48.
12. Commits as landed: ledger first (`3727dbb`, which also records T46's merge point), then this book, the implementation, the review records; the LEDGER slice record last.

## §0 Background and measured data

### §0.1 What is wrong today

- The back-fill (`backend/src/packages/harness/config/wizard_limits.py`, `back_fill_model_limits`) prints one hint — `_LOOKUP_HINT`: 「查证方法：vLLM 的 --max-model-len；模型卡的 context length；GET /v1/models 的 max_model_len」 — and asks for three integers per gap entry. The module docstring locks the invariant this slice changes: 「不查询任何端点（查证提示打印，数值由人工输入）」. `docs/backend/config.md` says the same: 「向导不查询端点」.
- The pre-check before the first question covers the gap entries only (`_pre_check_unfixable_reason`: each gap entry with the placeholder triple, judged by its own validator). A fault anywhere else — a non-mapping member, a complete entry with an unknown role or a bad sum, a wrong-shaped `role_bindings` or `route_policies`, a container rule — surfaces in the final whole-section judgement, after the hint and every question; the answers are discarded and nothing is written. T39's fourth review recorded it as a P3; the user asked for it to be fixed.

### §0.2 Measured facts (main agent; tree `d70f3d6`)

- `_parse_llm_section` (`config/loader.py`) collects the `ValidationError` of every model entry and raises one `CONFIG_INVALID` with `entries[{name, index, reason}]`; a non-mapping member is rejected at once with `index` in `details`; a wrong-shaped `models` / `role_bindings` / `multimodal_fallback` / `route_policies` is rejected at once with `reason`; a `ValidationError` of `LlmConfig` (unknown role in `role_bindings`) leaves `_parse_llm_section` as a `ValidationError`. `parse_llm_config_section(data, source=…)` wraps everything except `BusinessException` into `CONFIG_INVALID` — so through the public function a caller sees `BusinessException` only.
- `LlmConfig._validate_role_bindings` says, in its docstring: 「绑定指向不存在条目名仍按未绑定处理，不在本面裁决」; `route_policies` do not refer to entries; `LlmConfig.models` has no minimum length; `MultimodalFallbackConfig` accepts a missing level. So a copy of the section without its gap entries is rejected only for a fault that is really outside them — taking an entry out creates no fault of its own.
- No code in the repository reads a model list: `llm/client.py` knows `POST {base_url}/chat/completions` and `POST {base_url}/embeddings` only; `grep` for `/models`, `max_model_len`, `list_models` over `backend/src` finds only the wizard's hint string and the registry admin API's own routes. This slice writes the first.
- The one sanctioned client builder is `pools/http_pool.py::build_shared_http_client(pools: PoolsConfig)` — `httpx.AsyncClient(limits=…, timeout=httpx.Timeout(pools.http_timeout_seconds, connect=pools.http_connect_timeout_seconds))`; the defaults are 30 s total and 5 s connect. `PoolManager.start()` also starts the thread pool, the LLM entry pool and the SeekDB pool, and needs a `Settings`.
- Key resolution has one point: `config/llm_wire.py::build_llm_wire_config(entry, fallback_api_key=…)` — `api_key_env` → the environment (`resolve_api_key`, `${VAR}` accepted) → the caller's fallback → `""`; an entry that declares no key (`api_key_env == ""`) never receives the fallback. The gateway passes `settings.llm.api_key`. `LlmEndpointConfig` is a `BaseSettings` with prefix `LLM_` and `env_file=".env"`, and `Settings.llm` is `LlmEndpointConfig()` — so the wizard, which runs in `backend/` where it has just written `.env`, reads the same fallback from the same construction the runtime uses.
- `base_url` 「OpenAI 兼容端点根路径含 `/v1`」 (`model_entry.py`, field docstring); the transport client appends its path to `base_url.rstrip('/')`.
- The wizard is synchronous; the only `asyncio.run` in the runtime is the console CLI's entry (`chat/cli.py`). Every test in the repository is `async def` — a synchronous function that calls `asyncio.run` from inside a running loop raises `RuntimeError`.
- The `config` package already imports the `llm` package (`loader.py`, `models.py`, `model_entry.py`, `model_resolver.py`); it imports neither `pools` nor `httpx`. The `llm` package imports `pools` (`gateway.py`) and `httpx` (`client.py`).
- Existing back-fill cases: `backend/src/tests/unit/test_config_wizard.py` (95 test functions in the file, 112 collected instances), the block from 「能力字段回填」 on — twenty-one `test_back_fill_*` cases and four `test_run_wizard_*` wiring cases (`test_run_wizard_back_fills_the_preserved_config`, `test_run_wizard_exits_when_the_back_fill_fails`, `test_run_wizard_dry_run_lists_gaps_and_writes_nothing`, `test_run_wizard_dry_run_exits_on_a_file_the_loader_rejects`). `test_back_fill_refuses_the_whole_file_before_any_question` is the per-entry pre-check's own case — two gap entries, the second with an unknown role — and stays true under this slice's order: the section judged without its gap entries is accepted, then the per-entry pre-check aborts with no output.
- vLLM (sources in §0.4): `GET /v1/models` returns `{"object": "list", "data": [ModelCard…]}`; `ModelCard.id` is the served name and `ModelCard.max_model_len` is 「Model context length (prompt and output)」 — present and populated for base models since v0.5.0 (June 2024); LoRA adapter cards carry `null`; the route is behind `--api-key` like every `/v1` route. OpenAI's own `Model` schema and Ollama's OpenAI-compatible route carry no context length; llama.cpp adds a non-OpenAI `meta.n_ctx` to its single card.

### §0.3 Out of this slice

- A pre-fill of `max_input_tokens` / `max_output_tokens`: no source in the audit's text, none on the endpoint.
- llama.cpp's `data[0].meta.n_ctx` and Ollama's `POST /api/show`: not named by the audit (§1.7, reading 2).
- A `list_models` method on `LlmHttpClient` (the transport client of chat and embeddings): the model list is a different job and gets its own module.
- Starting a `PoolManager` in the wizard; any pool, timeout or proxy configuration.
- The loader's rules; the admin API; the console's edit mode (T48); T39's other recorded observations.

### §0.4 Sources for the endpoint's shape (librarian; commits of December 2026)

- vLLM `vllm/entrypoints/openai/models/serving.py`, `show_available_models` — one card per served name with `max_model_len=self.model_config.max_model_len`; `vllm/entrypoints/serve/engine/protocol.py`, `ModelCard.max_model_len: int | None = None`; field added by PR #4643 (merged 2024-06-02), present in v0.5.0.
- `vllm/config/model.py`: 「Model context length (prompt and output).」
- `vllm/entrypoints/serve/middleware/authenticate.py`: every path under `/v1`, `/v2`, `/inference`, `/cohere` is guarded when an API key is set.
- openai-openapi `Model`: `id`, `created`, `object`, `owned_by` — no context length.
- llama.cpp `tools/server/server-context.cpp`, `get_res_model_info`: `{"id", "object", "created", "owned_by", "meta": {"n_ctx", "n_ctx_train", …}}`; Ollama `POST /api/show` → `model_info["<arch>.context_length"]`.

## §1 Design decisions

### §1.1 The request — a new module `backend/src/packages/harness/llm/model_catalog.py`

```python
_CATALOG_PATH: Final[str] = "/models"
_CATALOG_REQUEST_TIMEOUT_SECONDS: Final[float] = 5.0

class CatalogOutcome(StrEnum):
    REPORTED = "reported"; MODEL_NOT_LISTED = "model_not_listed"; NOT_REPORTED = "not_reported"
    HTTP_ERROR = "http_error"; UNREACHABLE = "unreachable"; MALFORMED = "malformed"
    NO_ENDPOINT = "no_endpoint"; PROBE_FAILED = "probe_failed"

@dataclass(frozen=True)
class CatalogTarget:
    base_url: str
    model: str
    api_key: str = field(default="", repr=False)

@dataclass(frozen=True)
class CatalogProbe:
    context_length: int | None      # None unless the outcome is REPORTED
    outcome: CatalogOutcome
    detail: str = ""                # "HTTP 401", "ConnectError", "ReadTimeout" — never a key, never a response body

async def probe_context_length(target: CatalogTarget, http_client: httpx.AsyncClient) -> CatalogProbe: …

def fetch_context_lengths(
    targets: Sequence[CatalogTarget],
    *,
    client_factory: Callable[[], httpx.AsyncClient] | None = None,
) -> list[CatalogProbe]: …
```

- `probe_context_length`: an empty `base_url` or `model` → `NO_ENDPOINT`, no request. Otherwise one `GET {base_url.rstrip('/')}{_CATALOG_PATH}` with `httpx.Timeout(_CATALOG_REQUEST_TIMEOUT_SECONDS)` and, when `api_key` is not empty, `Authorization: Bearer {api_key}` — the header rule of `llm/client.py`. A status other than 200 → `HTTP_ERROR` with `f"HTTP {status}"`. An `httpx.HTTPError` (connect, read, write, pool, protocol) → `UNREACHABLE` with the exception's class name. A body that is not JSON, or whose `data` is not a list, or whose cards are not mappings → `MALFORMED`. No card with `id == target.model` (exact, case-sensitive) → `MODEL_NOT_LISTED`. A card whose `max_model_len` is missing, `None`, a bool, a string or below 1 → `NOT_REPORTED`. Otherwise `REPORTED` with the integer. The key never reaches `detail`, a log line or an exception message.
- `fetch_context_lengths`: the synchronous bridge the wizard calls. It builds one client — `client_factory()` when given, else `build_shared_http_client(PoolsConfig())` — runs every probe on that one client inside one event loop, and closes the client in a `finally`. When no event loop is running it uses `asyncio.run`; when one is running in the calling thread (an `async def` test, an embedding host) it runs the coroutine on a thread of its own. One target whose probe raises an unexpected exception yields `PROBE_FAILED` with the exception's class name; the other targets are still probed.
- **Why its own module and not a method of `LlmHttpClient`:** that client is the transport of chat and embeddings — retries, circuit-breaker gates, streaming. Reading a model list once, best-effort, with none of that, is a different job; and the `llm` package is the layer that already depends on `pools` and `config`.
- **Why the sanctioned builder and not a `PoolManager`:** the builder is what the rule names — one shared `httpx.AsyncClient` for the process, closed when done. A manager would start pools the wizard never uses and would need a `Settings` in a directory whose configuration is the thing being fixed.
- **Why five seconds and no retry:** the wizard is an interactive process and an operator is waiting; a pre-fill is a convenience, and an endpoint that does not answer in five seconds is reported as not answering. The gateway's 120-second request timeout is for completions.
- **Why `PoolsConfig()`**: it is the same construction the runtime uses for these numbers, so an operator who has raised the pool's limits in the environment gets the same client here.

### §1.2 Key resolution stays in one place — `config/llm_wire.py`

```python
def resolve_entry_api_key(api_key_env: str, *, fallback_api_key: str | None = None) -> str: …
```

The body of `build_llm_wire_config`'s key resolution, unchanged: an empty `api_key_env` → `""` (no fallback for a keyless entry); otherwise `resolve_api_key(api_key_env)`, then the fallback when that is empty. `build_llm_wire_config` calls it. The wizard calls it with `fallback_api_key = LlmEndpointConfig().api_key.get_secret_value() or None`, and when that construction fails, with `None`. A gap entry cannot be a `LlmModelEntry` — it lacks the numbers — so the wizard reads `api_key_env` from the raw mapping (`str(raw_entry.get("api_key_env", ""))`), as `parse_model_entry` would.

### §1.3 The pre-check of everything outside the gap entries — `wizard_limits.py`

```python
def _fault_outside_gaps(
    data: dict[str, object],
    gap_pairs: list[tuple[EntryLimitsGap, dict[str, object]]],
    config_path: Path,
) -> str | None: …
```

(`config_path` is the third parameter: the loader's rejection carries it as its `source`, as the no-gap branch already does.)

- It builds a shallow copy of `data` and of its `llm` mapping; the copy's `models` is every member that is not one of the gap entries (by identity — a non-mapping member stays); the copy's `multimodal_fallback` is a copy without a level that is a gap entry; everything else is shared. It calls `parse_llm_config_section(copy, source=str(config_path))` and returns `_describe_rejection(exc)` for a `BusinessException`, `format_validation_reason(exc, 300)` for a `ValidationError`, `f"{type(exc).__name__}: {exc}"` for anything else; `None` when the copy is accepted.
- **Why removing the gap entries is sound:** §0.2 — the container treats a binding to a name that is not there as unbound, policies do not refer to entries, an empty `models` is valid, a missing fallback level is valid. So a rejection names a fault the back-fill cannot fix by typing numbers.
- **Why this and not a wider placeholder pre-check:** a fault in a complete entry, in a non-mapping member, in the bindings or in the policies is not about the three numbers; hiding the gap entries and letting the loader speak is the whole judgement, with no rule of this module.

### §1.4 The flow of `back_fill_model_limits` after this slice

1. A missing file → `ok=True, written=False` — unchanged.
2. The file is read through `load_config_structures`; malformed YAML or a non-mapping top level → `ok=False` with the loader's reason — unchanged.
3. An `llm` section that is not a mapping → `ok=False` — unchanged.
4. The gaps are found — unchanged.
5. No gap: the whole section is judged through `parse_llm_config_section`; a rejection is `ok=False` — unchanged.
6. With gaps, **new**: `_fault_outside_gaps` runs first. A reason → `ok=False, written=False` with 「既有 config.yaml 存在能力字段之外的缺陷（回填无法修复），已中止（未提问、未写盘）：」 and, on the next line after 「原因：」, the reason — in `--dry-run` and in the non-interactive mode as well as in a real run.
7. `dry_run` → `ok=True` and the gaps listed — unchanged. Nothing is queried in a dry run: it reports what would be asked, and it makes no outbound call.
8. `non_interactive` → `ok=False` with the list — unchanged; nothing is queried.
9. Every gap entry is pre-checked as today (`_pre_check_unfixable_reason`); one unfixable entry aborts — unchanged.
10. **New:** the query. The targets are the gap entries — `CatalogTarget(base_url=str(raw_entry.get("base_url", "")), model=str(raw_entry.get("model", "")), api_key=resolve_entry_api_key(...))` — in discovery order; the probe is the `probe` argument, or `fetch_context_lengths` when none is given. The wizard is not stopped by the probe: an exception from it, or a result of another length than the targets, becomes `PROBE_FAILED` for every entry.
11. The lookup hint is printed once — its text now says what was done: 「查证方法：已向各条目端点查询 GET /v1/models 的 max_model_len（有则预填上下文长度，回车采用）；端点未报告时请查：vLLM 的 --max-model-len；模型卡的 context length」. Then one line per gap entry, in the same order: for `REPORTED`, 「端点查证：{section} · {name}：max_model_len={n}」; otherwise 「端点查证：{section} · {name}：端点未报告 max_model_len（{reason}）」, where the reason is 「模型不在端点的列表里」 for `MODEL_NOT_LISTED`, 「响应不带该字段」 for `NOT_REPORTED`, the `detail` for `HTTP_ERROR` / `UNREACHABLE` / `PROBE_FAILED`, 「响应无法解析」 for `MALFORMED`, 「条目缺少 base_url 或 model」 for `NO_ENDPOINT`.
12. Per gap entry, key by key — unchanged, except for `max_context_length` when the entry's probe is `REPORTED`: the prompt reads 「{section} · {name} · max_context_length [端点报告 {n}：回车采用，或输入其它整数]」; an answer that is empty after `strip()` takes the pre-filled value; any other answer is an integer as today. A pre-fill that the entry's own validator would refuse together with the other two numbers is handled by the round that already exists — the entry is asked again as a whole, and the second time the prompt shows the pre-fill again.
13. The injected mode (`answers`): the value for a prompt is `answers["{name}.{key}"]` as today; an empty string for `max_context_length` takes the pre-fill when there is one, and is a non-integer when there is none; an absent key still means the entry is unfilled and the run aborts.
14. After every gap is filled: the whole section is judged on the text that will be written, then the atomic write with its backup — unchanged.

- **Why the query comes after both pre-checks:** a file with a fault outside the gaps never reaches the operator, and a gap entry no number can fix is reported without a request being made for it.
- **Why Enter is the confirmation:** the prompt names the number and its source; Enter is the answer the wizard already treats as "keep what is offered" elsewhere (a blank keeps the current value), and a typed integer is the override. 「预填值经操作员确认后写入」 is met by a deliberate key press on a prompt that shows the value.
- **Why `--dry-run` now judges the rest of the file:** the dry run promises the real run's failure semantics — today its document says the other problems are left to the real run; from this slice the operator learns before the first question, in either mode, that the file has a fault the back-fill cannot fix.

### §1.5 The wiring — `config/wizard.py`

`run_wizard` gains `probe: ContextLengthProbe | None = None` (`ContextLengthProbe = Callable[[Sequence[CatalogTarget]], Sequence[CatalogProbe]]`, defined in `wizard_limits.py`) and passes it to the real run's call of `back_fill_model_limits`. The dry-run call does not take it. The module docstring's list of steps, `run_wizard`'s docstring and the back-fill module's docstring say what §1.4 says.

### §1.6 Documents

- `docs/backend/config.md`, the back-fill section: the dry run's sentence (「有缺项时其余问题留待真实运行」 becomes the new pre-check), 「向导不查询端点」 becomes the query and the pre-fill, the order of the two pre-checks, the prompt with the pre-fill, the injected mode's empty answer, and what happens when the endpoint does not report.
- `docs/backend/llm.md`: a short paragraph for `model_catalog.py` — route, header rule, the one field read, the outcome set, the timeout, the shared client — beside the transport client section.
- `README.md` (root), the 「升级注意」 paragraph that describes the back-fill: one sentence — the wizard queries each entry's endpoint and offers the reported context length, which Enter accepts.

### §1.7 Readings put before the user

1. **Only `max_context_length` is pre-filled.** The audit's text names one source, `max_model_len`; the endpoint does not report the other two numbers, so they stay typed.
2. **Only `max_model_len` on the OpenAI route is read.** llama.cpp's `meta.n_ctx` and Ollama's `/api/show` are not in the audit's text. A local vision entry served by `llama-server` therefore gets no pre-fill; the hint still names the two other ways to look the number up.
3. **Enter accepts the pre-fill; a typed integer overrides it.**
4. **The query is best-effort.** Five seconds per entry, no retry; any failure is printed and the question is asked plainly.
5. **`--dry-run` and the non-interactive mode make no outbound call.**
6. **`--dry-run` now fails on a fault outside the gap entries**, as the real run does.
7. **The wizard builds its own shared client** with the sanctioned builder, once per run, and closes it; it does not start a `PoolManager`.
8. **The fallback key is the runtime's**: `LlmEndpointConfig()` — the environment and the `.env` the wizard has just written — and a keyless entry never receives it.

## §2 Implementation checklist

### §2.1 `backend/src/packages/harness/llm/model_catalog.py` (new) — §1.1. `backend/red_manifest.toml`: one `[[probes]]` for `packages.harness.llm.model_catalog:probe_context_length` naming the P cases.

### §2.2 `backend/src/packages/harness/config/llm_wire.py` — §1.2.

### §2.3 `backend/src/packages/harness/config/wizard_limits.py` — §1.3, §1.4; `__all__` gains `ContextLengthProbe`.

### §2.4 `backend/src/packages/harness/config/wizard.py` — §1.5.

### §2.5 Documents — §1.6.

### §2.6 Tests — §3. Every existing back-fill case that reaches a prompt injects a probe (§3.2, the list).

## §3 Tests

### §3.1 Targeted commands (the implementer runs these, `cd backend`)

```bash
pixi run pytest src/tests/unit/test_llm_model_catalog.py src/tests/unit/test_config_wizard.py src/tests/unit/test_config_loader.py src/tests/unit/test_config_model_entry.py -q --asyncio-mode=auto -p no:cacheprovider
pixi run lint && pixi run typecheck
TMPDIR=/dev/shm/aac-tmp pixi run tests-unit
```

Expected: the four files all passed; the count is the previous count of `test_config_wizard.py` plus the cases of §3.2; `ruff` and `mypy` clean; the full unit suite is the last run's plus the cases added.

### §3.2 Cases

**`backend/src/tests/unit/test_llm_model_catalog.py` (new)** — every case builds the client with `httpx.AsyncClient(transport=httpx.MockTransport(handler))` and closes it; a vLLM-shaped body is built by one helper.

| Case | Arrangement | Expected |
|---|---|---|
| P1 `test_reports_max_model_len_for_the_configured_model` | one card, `id` = the target's model, `max_model_len` 32768 | `CatalogProbe(32768, REPORTED, "")` |
| P2 `test_matches_the_model_id_exactly` | cards `a` (4096) and `a-b` (8192); the target's model `a-b` | 8192 |
| P3 `test_sends_the_bearer_token_when_a_key_is_resolved` | a target with a key; the handler records the headers | `Authorization` is `Bearer <the key>` |
| P4 `test_sends_no_authorization_header_without_a_key` | an empty key | no `Authorization` header |
| P5 `test_requests_the_models_route_under_the_base_url` | `base_url` `http://127.0.0.1:8000/v1/` (trailing slash) and `http://127.0.0.1:8000/v1` | the path is `/v1/models` for both; the method is GET |
| P6 `test_treats_a_missing_or_unusable_field_as_not_reported` (parametrized: absent, `null`, `"32768"`, `0`, `-1`, `true`) | one card with the field as given | `context_length` `None`, `NOT_REPORTED` |
| P7 `test_treats_a_model_absent_from_the_list_as_not_listed` | one card with another `id` | `None`, `MODEL_NOT_LISTED` |
| P8 `test_an_error_status_is_not_a_prefill` (parametrized: 401, 404, 429, 500) | the handler answers with the status | `None`, `HTTP_ERROR`, `detail` `HTTP <status>` |
| P9 `test_an_unreachable_endpoint_is_not_a_prefill` | the handler raises `httpx.ConnectError` / `httpx.ReadTimeout` (parametrized) | `None`, `UNREACHABLE`, the exception's class name |
| P10 `test_a_malformed_body_is_not_a_prefill` (parametrized: not JSON; `data` is a mapping; a card is a string) | the handler answers 200 with the body | `None`, `MALFORMED` |
| P11 `test_the_request_carries_the_short_timeout` | the client is built with a 30-second timeout, so that the request's own five seconds are told apart from the client's default (httpx's default is five seconds too — with a default client this case could not fail); the handler reads `request.extensions["timeout"]` | a non-empty mapping whose every value is 5.0 |
| P12 `test_an_entry_without_an_endpoint_makes_no_request` | an empty `base_url`, then an empty `model`; the handler counts calls | `NO_ENDPOINT`; zero calls |
| P13 `test_one_client_serves_every_target_and_is_closed` | three targets; a `client_factory` that returns one MockTransport client | three requests on that client; `is_closed` afterwards |
| P14 `test_the_bridge_runs_inside_a_running_loop` | the case is `async def` (the suite's mode) and calls `fetch_context_lengths` | the three results come back |
| P15 `test_a_raising_probe_does_not_stop_the_others` | the handler raises `RuntimeError` for the first target (told by its `base_url`'s path — the request carries no model name) and answers the second | `[PROBE_FAILED, REPORTED]` in order |
| P16 `test_no_key_material_in_the_outcome` | a key `sk-test-secret-123`; outcomes for every branch | the key is in no `detail`, and `repr(CatalogTarget)` does not contain it |
| P17 `test_a_keyless_entry_gets_no_fallback_key` | `resolve_entry_api_key("", fallback_api_key="fb")`, `resolve_entry_api_key("K")` with the variable unset, and with it set (parametrized, `monkeypatch`) | `""`, `"fb"`, the variable's value |

**`backend/src/tests/unit/test_config_wizard.py`** — the back-fill block. One module-level probe that reports nothing (`_no_report`) and one that reports a given number (`_reports(32768)`), both recording the targets they were given.

| Case | Arrangement | Expected |
|---|---|---|
| B1 `test_back_fill_offers_the_reported_context_length_and_enter_accepts_it` | one gap entry whose probe reports 32768; the injected answers are `""` for `max_context_length`, `24576` and `8192` for the others | written: 32768 / 24576 / 8192; the probe was given one target with the entry's `base_url`, `model` and key |
| B2 `test_back_fill_keeps_a_typed_value_over_the_prefill` | the probe reports 32768; the answer for `max_context_length` is `65536` | written: 65536 |
| B3 `test_back_fill_asks_plainly_when_the_endpoint_does_not_report` | the probe returns `NOT_REPORTED`; the answer is `4096` | written: 4096; the prompt is the bare `models · {name} · max_context_length` — no number offered |
| B4 `test_back_fill_probes_once_per_gap_entry_before_the_first_prompt` | two gap entries; the probe and `input_fn` append to one event list | the probe's event precedes every prompt event; one probe call naming two targets, in discovery order |
| B5 `test_back_fill_makes_no_query_in_a_dry_run_or_in_the_non_interactive_mode` (parametrized) | gaps; a counting probe; `dry_run=True`, then `non_interactive=True` | the probe is not called |
| B6 `test_back_fill_prints_one_probe_line_per_gap_entry_without_the_key` | the key `sk-test-secret-123`; the probe reports 32768 for one entry and `HTTP_ERROR` (`HTTP 401`) for the other | the transcript carries `32768` and `401`, and not the key |
| B7 `test_back_fill_is_not_stopped_by_a_raising_probe` | the probe raises `RuntimeError`; the answers are three integers | `ok=True, written=True` with those integers; a `PROBE_FAILED` line |
| B8 `test_back_fill_aborts_before_any_question_on_a_fault_outside_the_gap_entries` (parametrized: a non-mapping member beside the gap entry; a complete entry with an unknown role; a complete entry whose sum breaks R2; `role_bindings` not a mapping; a `route_policies` member of the wrong shape; a complete fallback entry with `max_output_tokens` 0) | a gap entry plus the fault; a counting probe and `input_fn` | `ok=False, written=False`; the file byte-identical; no backup; the probe and `input_fn` never called; the message carries the loader's reason (the member's index for the non-mapping member, the entry's name for the others) |
| B9 `test_back_fill_dry_run_reports_a_fault_outside_the_gap_entries` | B8's first arrangement; `dry_run=True` | `ok=False`; the same message; the file untouched |
| B10 `test_back_fill_judges_the_rest_without_the_gap_entries` | a gap entry named `main` and a valid complete entry; `role_bindings: {chat: main}` (a binding to the gap entry) | no fault is reported; the prompts happen |
| B11 `test_back_fill_sees_a_fault_in_a_complete_entry_beside_a_gap_entry` | one gap entry and one complete entry with `max_input_tokens` + `max_output_tokens` above `max_context_length` | B8's outcome, naming the complete entry |
| B12 `test_back_fill_asks_again_when_the_prefill_breaks_the_sum` | the probe reports 4096; the answers are `""`, `8192`, `1024` for the first round and `""`, `3072`, `1024` for the second | the entry is asked twice; written: 4096 / 3072 / 1024 |
| B13 `test_run_wizard_passes_its_probe_to_the_back_fill` | a preserved `config.yaml` with a gap; `run_wizard(answers=…, probe=_reports(32768))` | the probe was called; the file carries 32768 |

**Existing cases that change.** Every `test_back_fill_*` and `test_run_wizard_*` case that today reaches a prompt gains `probe=_no_report` — the default probe is the real one, and no case may make an outbound call. Their assertions do not change otherwise. The implementer reports the exact list (the count of cases given a probe) in the delivery report; the main agent checks it against the suite.

### §3.3 Mutation matrix (written before the implementation against the code paths; observed by the main agent with the sandbox executor — the committed tree exported, the mutation applied in the export, the working tree never touched; then the export reset)

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | the model id is matched exactly | the card chosen by `target.model in card["id"]` | P2 |
| 2 | the route is `{base_url}/models` | the path built as `{base_url}/v1/models` | P5 |
| 3 | the key is sent only when one resolves | the header sent for an empty key | P4 |
| 4 | the key is sent when one resolves | the header never sent | P3 |
| 5 | an unusable `max_model_len` is not a pre-fill | `int(card["max_model_len"])` with the value taken as it comes | P6 (the `null`, string, `0`, `-1` and `true` instances) |
| 6 | an error status is not a pre-fill | the status not checked, the body parsed | P8 |
| 7 | an unreachable endpoint is not a pre-fill | the `httpx.HTTPError` handler removed | P9 |
| 8 | the request carries the short timeout | the `timeout` argument removed from the request | P11 |
| 9 | one client serves every target and is closed | the client not closed | P13 |
| 10 | the bridge runs inside a running loop | the thread path removed (plain `asyncio.run`) | P14 |
| 11 | a raising probe does not stop the others | the per-target guard removed | P15 |
| 12 | a keyless entry gets no fallback key | the fallback applied for an empty `api_key_env` | P17 |
| 13 | Enter accepts the pre-fill | an empty answer treated as a non-integer again | B1 |
| 14 | a typed integer overrides the pre-fill | the pre-fill preferred over the answer | B2 |
| 15 | the probe runs once, before the first prompt | the probe called inside the key loop | B4 |
| 16 | no query in a dry run or in the non-interactive mode | the probe called before the mode checks | B5 |
| 17 | the wizard is not stopped by a raising probe | the probe call unguarded | B7 |
| 18 | a fault outside the gaps aborts before any question | `_fault_outside_gaps` not called | B8 (all instances), B9, B11 |
| 19 | the gap entries are taken out for the judgement | the judgement on the unmodified section | B10 (and B8's instances are still red — for the wrong reason: the gap entry's own missing numbers) |
| 20 | the dry run makes the same judgement | the call placed after the `dry_run` return | B9 |
| 21 | the pre-fill is offered again on a re-ask | the pre-fill dropped after the first round | B12 |
| 22 | the wiring passes the probe | `run_wizard` calling the back-fill without `probe` | B13 |

The "must fail" column is as it was written before the implementation. What else each mutation turns red is in §3.4.

### §3.4 Observed (main agent; the sandbox executor on the committed tree `87823ca` — 255 cases on the unmutated tree across five files: the four of §3.1 and `test_llm_gateway.py`, which exercises `build_llm_wire_config`; the tree exported, the mutation applied in the export, the working tree never touched)

| Row | Failed / passed | Red, as specified — and what else went red with it |
|---|---|---|
| 1 | 1 / 254 | P2 |
| 2 | 3 / 252 | P5 ×2; P15 with it (its handler tells the targets apart by path, and the doubled `/v1` moved both) |
| 3 | 1 / 254 | P4 |
| 4 | 1 / 254 | P3 |
| 5 | 7 / 248 | P6 ×6; P16 with it (P16 walks every branch, this one included) |
| 6 | 5 / 250 | P8 ×4; P16 |
| 7 | 3 / 252 | P9 ×2; P16 |
| 8 | 1 / 254 | P11 |
| 9 | 2 / 253 | P13; P14 (the bridge, unclosed too) |
| 10 | 4 / 251 | P14; P13, P15, P16 — every case that calls the bridge |
| 11 | 2 / 253 | P15; P16 |
| 12 | 1 / 254 | P17 `[keyless-no-fallback]` |
| 13 | 5 / 250 | B1, B12; B4, B6, B13 — every case whose injected answer for the context length is the empty string |
| 14 | 1 / 254 | B2 |
| 15 | 4 / 251 | B4; B1, B10, B13 — the cases that look at what the probe was given |
| 16 | 8 / 247 | B5 ×2; B1, B4, B6, B7, B10, B13 — an extra early call reaches every case that counts calls or inspects targets |
| 17 | 1 / 254 | B7 |
| 18 | 8 / 247 | B8 ×6, B9, B11 |
| 19 | 25 / 230 | B10, B1, B2, B3, B4, B6, B7, B12, B13; and with them B5 `[dry-run]`, B8 `[policy-member-shape]`, and fourteen existing cases — every case with a gap entry is refused when the section is judged unmodified, because the gap entry's own missing numbers are in it. That is the clause: a back-fill that judges the whole file can never ask a question |
| 20 | 1 / 254 | B9 |
| 21 | 1 / 254 | B12 |
| 22 | 1 / 254 | B13 |

**What the observation corrected.** Row 8 could not go red on the first run: the case built the client with httpx's default timeout, which is five seconds — the same number the request carries — so removing the request's timeout changed nothing the case could see. P11 now builds the client with a thirty-second timeout, and the row is red for its stated reason. The lesson is the one T39 recorded for the backup's `os.replace`: a value that equals the default around it cannot show that it is set. Rows 2, 5–7, 9–11, 13, 15, 16 and 19 gained the collateral listed above — each checked against its mutation before it was registered: a case that walks every branch, a case whose injected answer is the empty string, a case that counts the probe's calls or inspects its targets, or a case with a gap entry under row 19.

## §4 Acceptance (machine-checkable; main agent)

| What | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, all passed |
| Full unit suite | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run tests-unit` | exit 0 — the count equals the last run's plus the cases added |
| Static | `cd backend && pixi run lint && pixi run typecheck` | clean |
| Coverage | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0; every module group ≥ 80 % — `llm/model_catalog.py` among them |
| Red probe | `cd backend && pixi run red-probe --symbol packages.harness.llm.model_catalog:probe_context_length` | RED through assertion failures, `errors=0` |
| No real outbound call | every case of §3.2 injects its transport or its probe; and the targeted command run with `HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9` — `httpx` honours the environment's proxies by default, so any real call would fail at once | the same result as without the variables |
| Mutations | §3.3 | every row red for the stated reason |
| Documents | `cd backend && pixi run docs-truth && pixi run doc-counts`; `python3 scripts/todo_freeze_check.py --enforce` at the root | clean |
| Root gates | `pixi run gates` | exit 0 |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice wizard-back-fill-prefill` | 8/8 PASS on the final tree |
| By hand | in a scratch directory: the wizard against a fake endpoint that reports `max_model_len` — the prompt shows it, Enter writes it; the endpoint down — the question is asked plainly; a `config.yaml` with a fault outside a gap entry — the reason is printed and no question is asked, in a real run and in `--dry-run` | as stated |

## §5 Risks and mitigations

1. **A real outbound call from a test.** The default probe is the real one. Mitigation: every case injects; the delivery report lists the cases given a probe; the review checks the list against the suite; the targeted command is run a second time with the environment's proxies pointed at a closed local port (§4).
2. **The key leaks.** It is resolved in the wizard and handed to the probe. Mitigation: `repr=False` on the target's field; `detail` carries class names and status codes only; P16.
3. **`asyncio.run` inside a running loop.** Every test is `async def`. Mitigation: the bridge's thread path; P14.
4. **The query slows the wizard.** Five seconds per gap entry at worst, and only in a real interactive run; B5.
5. **The pre-check judges a copy.** A copy that differs from the file in more than the gap entries would misreport. Mitigation: the copy is shallow and built in one function; B10, B11.
6. **`PoolsConfig()` reads the environment and `.env`.** Intended — the same construction the runtime uses; if it raises, the query is skipped for the run and the questions are asked plainly (`PROBE_FAILED` for every entry).

## §6 Discipline (verbatim constraints for implementers)

- **No git command of any kind.** The main agent commits.
- **Whitelist (edit only these)**: `backend/src/packages/harness/llm/model_catalog.py` (new), `config/llm_wire.py`, `config/wizard_limits.py`, `config/wizard.py`, `backend/red_manifest.toml`, `backend/src/tests/unit/test_llm_model_catalog.py` (new), `backend/src/tests/unit/test_config_wizard.py`, `docs/backend/config.md`, `docs/backend/llm.md`, `README.md` (the 「升级注意」 paragraph only), this book's §3.4 and §7.
- **Out of scope**: `llm/client.py`, `llm/gateway.py`, `pools/*`, `config/loader.py`, `config/model_entry.py`, `config/models.py`, the admin API, the frontend, `docs/LEDGER.md`, `scripts/`.
- **Out of scope of the request**: no proxy, retry, pool-size or timeout configuration; no setting for the timeout; no route other than `/models`.
- No sleep, no `noqa`, no `type: ignore`, no skip or xfail; no real network — every case uses `httpx.MockTransport`; no fixed port; `async def … -> None` cases with bounded waits only; Chinese Google-style docstrings; no rule or slice identifiers in a source comment or docstring; assertions on machine values (numbers, headers, paths, outcomes, written values) and never on the wording of a prompt or a line.
- The wizard's print / input exemption is the one `wizard.py` already has; nothing else in the back-fill module changes its sync nature.
- Every existing assertion stays; the only change to an existing case is the injected probe (and, where the new pre-check makes an old arrangement abort earlier, the arrangement is corrected so that the case still exercises what its docstring says — and the delivery report names it).

## §7 Review record

**Delivery review — tree `87823ca`, 2026-12-10 19:20 (main agent; before the first review round).**

*The implementation* was written by one implementer against this book and verified by the main agent: `llm/model_catalog.py` (new), `config/llm_wire.py`, `config/wizard_limits.py`, `config/wizard.py`, `backend/red_manifest.toml`, `tests/unit/test_llm_model_catalog.py` (new — 17 functions, 31 instances), `tests/unit/test_config_wizard.py` (13 new functions, 19 instances), `docs/backend/config.md`, `docs/backend/llm.md`, `README.md`. The whitelist held.

*Four places where the book and the code disagreed, the book corrected:* `_fault_outside_gaps` takes the config path as a third parameter (the loader's rejection carries it as its source); through the public `parse_llm_config_section` every rejection is a `BusinessException`, so the `ValidationError` branch of §1.3 can only be defensive (§0.2 had described the private function); the file holds 95 test functions but 112 collected instances; P15's handler tells its targets apart by the request path, since the request carries no model name.

*Two existing cases whose arrangements changed, both checked against the code:* `test_back_fill_rejects_a_file_still_invalid_after_the_fill` used a complete entry with a broken sum beside the gap entry — a fault the new pre-check now finds before any question — so it no longer reached the judgement it is named for. Its gap entry now declares `roles: [embed]`, is filled with `max_output_tokens: 0`, and `role_bindings: {chat: gap}` then trips the container's zero-output rule in the judgement after the fill: the one class of fault the pre-check cannot see, because a binding to the removed entry counts as unbound. `test_back_fill_message_names_the_offending_entry_and_role[after-fill-index]` put a valid complete entry before the offending one so that the index it asserts is the same in the judged copy. Eleven existing cases that reach a prompt inject a probe that reports nothing (the list is in the delivery report); no assertion was removed or weakened.

*What the main agent changed after the delivery:* the abort message of the new pre-check carries its reason on a line of its own after 「原因：」, as every other abort message in the module does; P11 builds its client with a thirty-second timeout (§3.4); the matrix rows and their collateral were registered in the sandbox executor.

*The implementer's own disclosure:* its first tool call ran read-only `git status`, `git log` and `git branch` to confirm the starting state — against the letter of "no git command of any kind". Nothing was staged, committed or mutated, and no git ran after that. It is recorded here because the constraint is meant to be exact.

*Verification on `87823ca`:* §3.1's command 224 passed, and 162 passed again with every proxy pointed at a closed local port (httpx honours the environment's proxies, so a real call would have failed at once); `ruff` and `mypy` clean (235 files); the red probe for the new symbol RED through 28 assertion failures, `errors=0`; the full unit suite 4201 passed (the last run's 4151 plus the 50 new instances); the coverage gate 4203 passed with every module group ≥ 80 %; the root `gates` chain exit 0 with the prose-pin ratchet unchanged at 71; the generators idempotent; the document gates and `conftest-env` pass; the assertion baseline refreshed; all 22 matrix rows observed consistent (§3.4).

*Two slips of the main agent's own, both caught by a check and cost only time:* the executor's code table was re-typed with the file extension in its keys, so the first two matrix runs reported every row unmapped while the mutations were in fact red (a probe replayed the mapping on one log and showed it); and a one-line `sed` on the build script broke the script's quoting, so the corrected table was not assembled until the syntax error was read. The rule both repeat: read the file back after a batch of edits.

**Next:** the first review round.
