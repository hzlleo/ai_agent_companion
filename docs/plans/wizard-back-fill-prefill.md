# Task book — The wizard's back-fill asks the endpoint and pre-fills the context length; a fault outside the gap entries is found before the first question (T47)

## Summary (12 lines)

1. Scope: ledger T47 (P3) — the setup wizard's back-fill of the three capability numbers of an LLM model entry. Two halves, both the user's decision of 2026-12-09. First, the back-fill only printed how to look the numbers up; the user asked for the audit's query + pre-fill. Second, a fault outside the gap entries — a complete entry that breaks a rule, an unknown role, a non-mapping member, a container rule — was found only after every question had been answered, and the typed answers were thrown away.
2. The user's decision, verbatim: 「“向导不查询模型端点来预填数字，只打印查证方法” -> 按审计推荐的查证+预填加上。」 and 「“缺口条目之外的违规” -> 也修一下」.
3. What the audit recommends, verbatim (`docs/plans/hardcoded-limits-verdicts.md`, Q2.4, scheme 甲): 「附查证方法（vLLM 启动参数 `--max-model-len`、模型卡的 context length、`GET /v1/models` 的 `max_model_len`）… 向导可在端点提供 `max_model_len` 时预填、由用户确认。」 The pre-fill therefore has exactly one sanctioned source: `max_model_len` on `GET {base_url}/models`, and it pre-fills exactly one number, `max_context_length`. The endpoint does not provide the other two; the operator still types them.
4. The query is a read of the endpoint's model list: `GET {base_url}/models` (the entry's `base_url` already carries `/v1`, as the transport client assumes for `/chat/completions`), `Authorization: Bearer <key>` when a key resolves, then the card whose `id` equals the entry's `model` and its `max_model_len`. One request per gap entry; no retry; a five-second timeout on each of its connect, read, write and pool steps — not a bound on the whole request (§5, risk 4); the base URL, the model name and the key variable are read from the entry as the registry's own entry rules produce it, not from the raw mapping; any failure — an invalid URL, a host name that cannot be encoded, a port out of range, a key that cannot be put in a header, unreachable, an error status, a malformed body, a model not listed, a missing or null field — leaves that entry without a pre-fill and never stops the wizard. The body is parsed with typed wire models.
5. The operator confirms every pre-filled value: the prompt shows it, Enter accepts it, a typed integer overrides it. Nothing is written that the operator has not confirmed.
6. A fault outside the gap entries is judged before anything is printed or asked: a copy of the section with the gap entries taken out — and with every role binding whose target is last borne, among `models`, by a taken-out entry pointed at the empty name, which no entry can have: the binding then counts as unbound for the one container rule that reads an entry's name, while its role is still judged; a binding whose target is last borne by a kept entry stays as it is and is judged now — is given to the loader's own function, and a rejection aborts at once with the loader's reason, its entry indices reported at their positions in the file — no hint, no query, no question, nothing written. `--dry-run` makes the same judgement and fails the same way.
7. Where the code goes: a new module in the `llm` package owns the request (the package already imports `pools` and `config`); the wizard's back-fill owns the pre-fill and the pre-check; the wire models of the response are a unit file beside the module, `llm/model_catalog_models.py`. Key resolution stays in one place — `config/llm_wire.py` gains the function the wizard and the gateway both call.
8. The wizard does not start a `PoolManager` for the query (it would start the SeekDB pool and the thread pool, and it needs a `Settings` — in a directory whose configuration is what the wizard is fixing). It builds the shared client with the sanctioned builder, once, for every entry, and closes it.
9. Behaviour that does not change: the loader's rules, the admin API, the console form (T48), the non-interactive mode (gaps are still a failure with a list), the abort semantics (no write, no backup), the atomic write.
10. Tests: every probe case runs on `httpx.MockTransport` — no case in the repository makes a real outbound call; every existing back-fill case that reaches a prompt injects a probe. The matrix rows are listed in §3.3.
11. Out of this slice: llama.cpp's `meta.n_ctx` and Ollama's `/api/show` (not in the audit's text — §1.7); a pre-fill for the two numbers the endpoint does not report; T39's other recorded observations; T48.
12. Commits as landed: `3727dbb` ledger first (it also records T46's merge point) → `a83cc27` this book → `87823ca` implementation → `8d1b2eb` delivery review → `6050e30` / `ea7d417` first review, book and ledger → `11a1f07` / `1efd1e4` / `3f1821e` / `c7d20f0` first fix → `aae4650` / `673b455` its record → `20f1007` second review → `30567ff` / `72d6864` second fix → `277f258` its record → `9dbfbdc` / `f84a98c` third review → `fca0863` / `2bcd95f` fourth review → the pass-round record; the LEDGER slice record last.

## §0 Background and measured data

### §0.1 What is wrong today

- The back-fill (`backend/src/packages/harness/config/wizard_limits.py`, `back_fill_model_limits`) prints one hint — `_LOOKUP_HINT`: 「查证方法：vLLM 的 --max-model-len；模型卡的 context length；GET /v1/models 的 max_model_len」 — and asks for three integers per gap entry. The module docstring locks the invariant this slice changes: 「不查询任何端点（查证提示打印，数值由人工输入）」. `docs/backend/config.md` says the same: 「向导不查询端点」.
- The pre-check before the first question covers the gap entries only (`_pre_check_unfixable_reason`: each gap entry with the placeholder triple, judged by its own validator). A fault anywhere else — a non-mapping member, a complete entry with an unknown role or a bad sum, a wrong-shaped `role_bindings` or `route_policies`, a container rule — surfaces in the final whole-section judgement, after the hint and every question; the answers are discarded and nothing is written. T39's fourth review recorded it as a P3; the user asked for it to be fixed.

### §0.2 Measured facts (main agent; tree `d70f3d6`)

- `_parse_llm_section` (`config/loader.py`) collects the `ValidationError` of every model entry and raises one `CONFIG_INVALID` with `entries[{name, index, reason}]`; a non-mapping member is rejected at once with `index` in `details`; a wrong-shaped `models` / `role_bindings` / `multimodal_fallback` / `route_policies` is rejected at once with `reason`; a `ValidationError` of `LlmConfig` (unknown role in `role_bindings`) leaves `_parse_llm_section` as a `ValidationError`. `parse_llm_config_section(data, source=…)` wraps everything except `BusinessException` into `CONFIG_INVALID` — so through the public function a caller sees `BusinessException` only.
- `LlmConfig._validate_role_bindings` says, in its docstring: 「绑定指向不存在条目名仍按未绑定处理，不在本面裁决」; `route_policies` do not refer to entries; `LlmConfig.models` has no minimum length; `MultimodalFallbackConfig` accepts a missing level. **Corrected after the first review round:** the rule has one part which reads the bound entry's name — 「输出为 0 的条目不能绑定生成角色」 — and it takes the last of duplicate names (`zero_output_by_name`). With `models: [complete "dup" (roles [embed], max_output_tokens 0), gap "dup"]` and `role_bindings: {chat: dup}` a copy without its gap entries is rejected, while the real section is accepted once the gap carries numbers (the reviewer's probe `p4a.out`, A7). **And once more, after the second review round:** the rule reads `models` only, so a binding can be judged without the gap's numbers whenever the last `models` member bearing its name is a kept entry — with `models: [gap "dup", complete "dup" (roles [embed], max_output_tokens 0)]` and `role_bindings: {chat: dup}` the real section is refused for any numbers, and a copy that unbinds the binding asks the operator in vain (`q1.out`, G2; the same when the name is a fallback level's and a kept `models` entry bears it, G7b). So the copy is sound when a binding is unbound exactly while the last bearer of its name under `models` is a removed gap entry (§1.3). The loader's rejection also carries each entry's position in the list it was given, which for the copy is not its position in the file.
- No code in the repository reads a model list: `llm/client.py` knows `POST {base_url}/chat/completions` and `POST {base_url}/embeddings` only; `grep` for `/models`, `max_model_len`, `list_models` over `backend/src` finds only the wizard's hint string and the registry admin API's own routes. This slice writes the first.
- The one sanctioned client builder is `pools/http_pool.py::build_shared_http_client(pools: PoolsConfig)` — `httpx.AsyncClient(limits=…, timeout=httpx.Timeout(pools.http_timeout_seconds, connect=pools.http_connect_timeout_seconds))`; the defaults are 30 s total and 5 s connect. `PoolManager.start()` also starts the thread pool, the LLM entry pool and the SeekDB pool, and needs a `Settings`.
- Key resolution has one point: `config/llm_wire.py::build_llm_wire_config(entry, fallback_api_key=…)` — `api_key_env` → the environment (`resolve_api_key`, `${VAR}` accepted) → the caller's fallback → `""`; an entry that declares no key (`api_key_env == ""`) never receives the fallback. The gateway passes `settings.llm.api_key`. `LlmEndpointConfig` is a `BaseSettings` with prefix `LLM_` and `env_file=".env"`, and `Settings.llm`'s default is an `LlmEndpointConfig()` built when `config.models` is imported — so the wizard, which runs in `backend/` where it has just written `.env`, builds the same class the runtime's default was built from, and the two read the same fallback unless the variable changes between that import and the query (in a real process it does not).
- `base_url` 「OpenAI 兼容端点根路径含 `/v1`」 (`model_entry.py`, field docstring); the transport client appends its path to `base_url.rstrip('/')`.
- **Measured in the first review round** (the reviewer's probes under `.omo/handoff/t47/oracle-round-1-probes/`, read back by the main agent): `LlmModelEntry` strips `name` / `base_url` / `model` (`_strip_non_empty`) and `parse_model_entry` stringifies them first, while the first implementation read the raw mapping — `base_url: " http://h/v1 "` was probed with its spaces and came back `UNREACHABLE` (`UnsupportedProtocol`), though the runtime uses `http://h/v1` (`p5_pad.py`, `p3.out`). `httpx.InvalidURL` is not an `httpx.HTTPError`: `http://[::1:8000/v1` left `probe_context_length` as an exception and became `PROBE_FAILED` one level up (`p2.out`); `base_url` is validated as non-empty only. A body that arrives one byte at a time resets the read timeout — 64 bytes at one byte per 1.2 seconds took 13.2 seconds (`p3.out`); `httpx.Timeout(5.0)` is a limit on each of connect / read / write / pool (`p2.out`). The transport client parses its response bodies with typed wire models (`client.py:767`) and builds its headers as a plain mapping (`client.py:569-574`).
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

### §1.1 The request — a new module `backend/src/packages/harness/llm/model_catalog.py` and its wire models `backend/src/packages/harness/llm/model_catalog_models.py`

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

`model_catalog_models.py` holds the wire shape of the response, and only the fields this project reads:

```python
def usable_max_model_len(value: object) -> int | None: …
#   an int → the int; anything else (None, a bool, a string, a float, a container) → None

class WireModelCard(BaseModel):          # model_config extra="ignore"
    id: str = ""                         # a card without an id is never the target
    max_model_len: int | None = None     # a mode="before" field validator: usable_max_model_len

class WireModelList(BaseModel):          # model_config extra="ignore"
    data: list[WireModelCard]            # required
```

- `probe_context_length`: an empty `base_url` or `model` → `NO_ENDPOINT`, no request. Otherwise one `GET {base_url.rstrip('/')}{_CATALOG_PATH}` with `httpx.Timeout(_CATALOG_REQUEST_TIMEOUT_SECONDS)` and, when `api_key` is not empty, `Authorization: Bearer {api_key}` — the header rule of `llm/client.py`. A status other than 200 → `HTTP_ERROR` with `f"HTTP {status}"`. An `httpx.HTTPError` (connect, read, write, pool, protocol), an `httpx.InvalidURL` (a malformed `base_url`), a `ValueError` (a host name IDNA refuses — `InvalidCodepoint`; a key that cannot be encoded in a header — `UnicodeEncodeError`) or an `ExceptionGroup` (the transport's task group wrapping a system error, as a port outside 0–65535 gives `OverflowError`) → `UNREACHABLE` with the exception's class name — for a group with one member, the member's. The entry model validates `base_url` as non-empty only, so an address it accepts can still be refused here. The body is parsed as `WireModelList`: a body that is not JSON, whose `data` is missing or not a list, or that has a card which is not a mapping or whose `id` is not a string → `MALFORMED`. The first card whose `id == target.model` (exact, case-sensitive), with `max_model_len` missing, `None`, a bool, a string, a float or below 1 → `NOT_REPORTED` — `usable_max_model_len` turns every non-integer form into `None` before pydantic's lax mode can make `"32768"` or `true` an integer. No such card → `MODEL_NOT_LISTED`. Otherwise `REPORTED` with the integer. The key never reaches `detail`, a log line or an exception message.
- **What `probe_context_length` may raise:** nothing the address, the header values or the endpoint causes — each is an outcome. What leaves the function is an exception of the probe channel itself: an injected client that is already closed, or an exception a transport raises on its own that is none of the four kinds caught at the request site (`httpx.HTTPError`, `httpx.InvalidURL`, `ValueError`, `ExceptionGroup`). The bridge turns it into `PROBE_FAILED` for that entry. A failing client construction and a failing `aclose()` after the results were read leave the bridge, and so does a cancellation; the bridge's `Raises` names the first two only, since a cancellation is not an `Exception`. The docstrings state this contract.
- **Why `ValueError` and `ExceptionGroup` at the request site:** `detail` carries the class name only — the message of a `UnicodeEncodeError` echoes the character it could not encode. A group with one member is reported under the member's name, since the transport wraps a single system error that way.
- **Why typed wire models:** the transport client parses its bodies with typed wire models (`WireChatCompletionResponse`), and the ledger's rules 5 and 18 ask for a Model Class over hand-read dictionaries. The request headers stay a plain mapping, as `LlmHttpClient._headers` builds them. One place of the outcome mapping is stricter than the first implementation: a card whose `id` is not a string made the body `MALFORMED` where raw reading skipped the card — the OpenAI schema requires a string `id`.
- `fetch_context_lengths`: the synchronous bridge the wizard calls. It builds one client — `client_factory()` when given, else `build_shared_http_client(PoolsConfig())` — runs every probe on that one client inside one event loop, and closes the client in a `finally`. When no event loop is running it uses `asyncio.run`; when one is running in the calling thread (an `async def` test, an embedding host) it runs the coroutine on a thread of its own. One target whose probe raises an unexpected exception yields `PROBE_FAILED` with the exception's class name; the other targets are still probed.
- **Why its own module and not a method of `LlmHttpClient`:** that client is the transport of chat and embeddings — retries, circuit-breaker gates, streaming. Reading a model list once, best-effort, with none of that, is a different job; and the `llm` package is the layer that already depends on `pools` and `config`.
- **Why the sanctioned builder and not a `PoolManager`:** the builder is what the rule names — one shared `httpx.AsyncClient` for the process, closed when done. A manager would start pools the wizard never uses and would need a `Settings` in a directory whose configuration is the thing being fixed.
- **Why five seconds and no retry:** the wizard is an interactive process and an operator is waiting; a pre-fill is a convenience, and an endpoint that does not connect, or stops delivering for five seconds, is reported as not answering. The gateway's 120-second request timeout is for completions.
- **Why `PoolsConfig()`**: it is the same construction the runtime uses for these numbers, so an operator who has raised the pool's limits in the environment gets the same client here.

### §1.2 Key resolution stays in one place — `config/llm_wire.py`

```python
def resolve_entry_api_key(api_key_env: str, *, fallback_api_key: str | None = None) -> str: …
```

The body of `build_llm_wire_config`'s key resolution, unchanged: an empty `api_key_env` → `""` (no fallback for a keyless entry); otherwise `resolve_api_key(api_key_env)`, then the fallback when that is empty. `build_llm_wire_config` calls it. The wizard calls it with `fallback_api_key = LlmEndpointConfig().api_key.get_secret_value() or None`, and when that construction fails, with `None`. A gap entry cannot be a `LlmModelEntry` as it stands — it lacks the numbers; the wizard validates it with the placeholder triple in place of the three capability fields (§1.4 item 10) and reads `api_key_env` from that entry. (The first implementation read the raw mapping; the first review round corrected that — P2-10.)

### §1.3 The pre-check of everything outside the gap entries — `wizard_limits.py`

```python
def _fault_outside_gaps(
    data: dict[str, object],
    gap_pairs: list[tuple[EntryLimitsGap, dict[str, object]]],
    config_path: Path,
) -> str | None: …
```

(`config_path` is the third parameter: the loader's rejection carries it as its `source`, as the no-gap branch already does. `file_positions` is local to the call: for each member the copy kept, the member's position in the file's `models` list.)

- It builds a shallow copy of `data` and of its `llm` mapping. The copy's `models` is every member that is not one of the gap entries (by identity — a non-mapping member stays), and the function keeps the position in the file of every member it kept. The copy's `multimodal_fallback` is a copy without a level that is a gap entry. The copy's `role_bindings` keeps every binding; one whose target is a name whose last bearer under `models` is a removed gap entry is pointed at the empty string, the one name no entry can have (the entry model refuses an empty name) — names compared as the loader compares them, the entry's name with surrounding whitespace removed and the target as the string it is. A binding whose target is last borne by a kept entry, or borne by nothing under `models` (a fallback level's name never enters the rule), stays as it is. When `role_bindings` is not a mapping it is shared, and the loader rejects the copy. Everything else is shared. It calls `parse_llm_config_section(copy, source=str(config_path))` and returns `_describe_rejection(exc)` for a `BusinessException` — after `details["index"]` and every `details["entries"][i]["index"]` have been moved from the copy's positions to the file's — and `None` when the copy is accepted. There is no other `except` branch: the public function wraps every exception into a `BusinessException` (the two defensive branches of the first implementation were dead code and were removed).
- **Why removing the gap entries is sound (as corrected after the first review round):** §0.2 — the container treats a binding to a name that is not there as unbound, with one exception: the zero-output rule reads the bound entry's name and takes the last of duplicate names. A binding whose target is last borne by a removed gap entry is therefore pointed at the empty name in the copy: for the zero-output rule it counts as unbound, since without the gap's numbers it cannot be judged and the judgement after the fill decides it. A binding whose target is last borne by a kept entry is judged now, exactly as the real section will judge it — the rule reads `models` only and takes the last of duplicate names, so the gap's numbers do not enter that verdict. The role of the binding stays in the copy either way, so an unknown role bound to a gap entry is still rejected before the first question. (Two corrections led here. The first review round suggested leaving such a binding out of the copy; that would have moved an unknown role bound to a gap entry from before the questions to after them — the main agent found it while verifying, and B8's seventh instance pins it, row 42. The main agent's own first fix then unbound every binding as soon as any gap entry bore its name; with `models: [gap "dup", complete "dup" (roles [embed], max_output_tokens 0)]` and `role_bindings: {chat: dup}` the operator was asked in vain, refused only after the questions — the second review round found it, and B8's eighth and ninth instances pin it, rows 43 and 44.) Policies do not refer to entries, an empty `models` is valid, a missing fallback level is valid. So a rejection names a fault the back-fill cannot fix by typing numbers.
- **Why the indices are moved:** the loader numbers the members of the list it was given. A non-mapping member has no name, so its index is its only locator, and it must be the one the operator sees in the file.
- **Why this and not a wider placeholder pre-check:** a fault in a complete entry, in a non-mapping member, in the bindings or in the policies is not about the three numbers; hiding the gap entries — and the targets of the bindings that name them — and letting the loader speak is the whole judgement, with no rule of this module deciding anything.

### §1.4 The flow of `back_fill_model_limits` after this slice

1. A missing file → `ok=True, written=False` — unchanged.
2. The file is read through `load_config_structures`; malformed YAML or a non-mapping top level → `ok=False` with the loader's reason — unchanged.
3. An `llm` section that is not a mapping → `ok=False` — unchanged.
4. The gaps are found — unchanged.
5. No gap: the whole section is judged through `parse_llm_config_section`; a rejection is `ok=False` — unchanged.
6. With gaps, **new**: `_fault_outside_gaps` runs first. A reason → `ok=False, written=False` with 「既有 config.yaml 存在能力字段之外的缺陷（回填无法修复），已中止（未提问、未写盘）：」 and, on the next line after 「原因：」, the reason — in `--dry-run` and in the non-interactive mode as well as in a real run. The entry indices in the reason are positions in the file.
7. `dry_run` → `ok=True` and the gaps listed — unchanged. Nothing is queried in a dry run: it reports what would be asked, and it makes no outbound call.
8. `non_interactive` → `ok=False` with the list — unchanged; nothing is queried.
9. Every gap entry is pre-checked as today (`_pre_check_unfixable_reason`); one unfixable entry aborts — unchanged.
10. **New:** the query. The targets are the gap entries, in discovery order. `base_url`, `model` and `api_key_env` are read from the entry as the registry's own entry rules produce it — the gap entry with the self-consistent placeholder triple in place of the three capability fields and without its default parameters (their ceiling rule concerns the output number the operator has not typed yet), validated by the same function the pre-check uses for that section (`parse_model_entry` for `models`, `LlmModelEntry.model_validate` for the fallback levels), so surrounding whitespace is removed exactly as the runtime removes it — then `CatalogTarget(base_url=…, model=…, api_key=resolve_entry_api_key(entry.api_key_env, fallback_api_key=…))`. The first implementation read the raw mapping (§0.2). The probe is the `probe` argument, or `fetch_context_lengths` when none is given. The wizard is not stopped by the probe: an exception from it, or a result of another length than the targets, becomes `PROBE_FAILED` for every entry.
11. The lookup hint is printed once — its text now says what was done: 「查证方法：已向各条目端点查询 GET /v1/models 的 max_model_len（有则预填上下文长度，回车采用）；端点未报告时请查：vLLM 的 --max-model-len；模型卡的 context length」. Then one line per gap entry, in the same order: for `REPORTED`, 「端点查证：{section} · {name}：max_model_len={n}」; otherwise 「端点查证：{section} · {name}：端点未报告 max_model_len（{reason}）」, where the reason is 「模型不在端点的列表里」 for `MODEL_NOT_LISTED`, 「响应不带该字段」 for `NOT_REPORTED`, the `detail` for `HTTP_ERROR` / `UNREACHABLE` / `PROBE_FAILED`, 「响应无法解析」 for `MALFORMED`, 「条目缺少 base_url 或 model」 for `NO_ENDPOINT`.
12. Per gap entry, key by key — unchanged, except for `max_context_length` when the entry's probe is `REPORTED`: the prompt reads 「{section} · {name} · max_context_length [端点报告 {n}：回车采用，或输入其它整数]」; an answer that is empty after `strip()` takes the pre-filled value; any other answer is an integer as today. A pre-fill that the entry's own validator would refuse together with the other two numbers is handled by the round that already exists — the entry is asked again as a whole, and the second time the prompt shows the pre-fill again.
13. The injected mode (`answers`): the value for a prompt is `answers["{name}.{key}"]` as today; an empty string for `max_context_length` takes the pre-fill when there is one, and is a non-integer when there is none; an absent key still means the entry is unfilled and the run aborts.
14. After every gap is filled: the whole section is judged on the text that will be written, then the atomic write with its backup — unchanged.

- **Why the query comes after both pre-checks:** a file with a fault outside the gaps never reaches the operator, and a gap entry no number can fix is reported without a request being made for it.
- **Why Enter is the confirmation:** the prompt names the number and its source; Enter is the answer the wizard already treats as "keep what is offered" elsewhere (a blank keeps the current value), and a typed integer is the override. 「预填值经操作员确认后写入」 is met by a deliberate key press on a prompt that shows the value.
- **Why `--dry-run` now judges the rest of the file:** the dry run promises the real run's failure semantics — before this slice its document said the other problems are left to the real run; from this slice the operator learns before the back-fill's first question — in a dry run at once, with no question at all — that the file has a fault the back-fill cannot fix. (The wizard's own questions, the several hundred it asks before it reaches the back-fill, are not what this sentence is about.)

### §1.5 The wiring — `config/wizard.py`

`run_wizard` gains `probe: ContextLengthProbe | None = None` (`ContextLengthProbe = Callable[[Sequence[CatalogTarget]], Sequence[CatalogProbe]]`, defined in `wizard_limits.py`) and passes it to the real run's call of `back_fill_model_limits`. The dry-run call does not take it. The module docstring's list of steps, `run_wizard`'s docstring and the back-fill module's docstring say what §1.4 says.

### §1.6 Documents

- `docs/backend/config.md`, the back-fill section: the dry run's sentence (「有缺项时其余问题留待真实运行」 becomes the new pre-check), 「向导不查询端点」 becomes the query and the pre-fill, the order of the two pre-checks, the prompt with the pre-fill, the injected mode's empty answer, and what happens when the endpoint does not report. After the first review round the section also states why taking the gap entries out is sound, with its two conditions (the zero-output rule reads the bound entry's name, so a binding that names a gap entry is pointed at the empty name and keeps its role; the indices in the reason are positions in the file); that the target is read from the entry as the entry rules produce it; that the header goes out when a key resolves, not when a variable is declared; what the five-second timeout bounds; and what happens to the channel's own unexpected exception or a result of another length, in place of 「绝不中断向导」.
- `docs/backend/llm.md`: a short paragraph for `model_catalog.py` and its wire models — route, header rule, the one field read, the outcome set, what the function may raise, the timeout and what it bounds, the shared client — beside the transport client section; a response example under 「wire 请求 / 响应 JSON 形态」 and a field-table entry for `WireModelList` / `WireModelCard` under 「Model Classes 字段表」.
- `README.md` (root), the 「升级注意」 paragraph that describes the back-fill: one sentence — in a real run the wizard queries each entry's endpoint and offers the reported context length, which Enter accepts (a dry run and the non-interactive mode make no query).

### §1.7 Readings put before the user

1. **Only `max_context_length` is pre-filled.** The audit's text names one source, `max_model_len`; the endpoint does not report the other two numbers, so they stay typed.
2. **Only `max_model_len` on the OpenAI route is read.** llama.cpp's `meta.n_ctx` and Ollama's `/api/show` are not in the audit's text. A local vision entry served by `llama-server` therefore gets no pre-fill; the hint still names the two other ways to look the number up.
3. **Enter accepts the pre-fill; a typed integer overrides it.**
4. **The query is best-effort.** No retry; a five-second timeout on each connect / read / write / pool step, which is not a bound on the whole request (§5, risk 4); any failure is printed and the question is asked plainly.
5. **`--dry-run` and the non-interactive mode make no outbound call.**
6. **`--dry-run` now fails on a fault outside the gap entries**, as the real run does.
7. **The wizard builds its own shared client** with the sanctioned builder, once per run, and closes it; it does not start a `PoolManager`.
8. **The fallback key is the runtime's**: `LlmEndpointConfig()` — the environment and the `.env` the wizard has just written — and a keyless entry never receives it.

## §2 Implementation checklist

### §2.1 `backend/src/packages/harness/llm/model_catalog.py` (new) — §1.1. `backend/red_manifest.toml`: one `[[probes]]` for `packages.harness.llm.model_catalog:probe_context_length` naming the P cases. After the first review round: `backend/src/packages/harness/llm/model_catalog_models.py` (new) — §1.1 — and three more `[[probes]]`, each naming only the cases the one-shot probe turns red through assertion failures: `packages.harness.llm.model_catalog_models:usable_max_model_len`, `packages.harness.llm.model_catalog:fetch_context_lengths`, `packages.harness.config.llm_wire:resolve_entry_api_key`. P18 is also listed under the `probe_context_length` probe, in the style of that entry; the `resolve_entry_api_key` probe names P17 and the two wizard cases whose subject is the resolved key (B1 and B22), not every case that passes through the function.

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
| B8 `test_back_fill_aborts_before_any_question_on_a_fault_outside_the_gap_entries` (parametrized: a non-mapping member beside the gap entry; a complete entry with an unknown role; a complete entry whose sum breaks R2; `role_bindings` not a mapping; a `route_policies` member of the wrong shape; a complete fallback entry with `max_output_tokens` 0; a binding whose role is unknown, bound to a gap entry; a duplicate name whose last bearer is a kept zero-output entry; a fallback gap level that shares the name of a kept zero-output `models` entry) | a gap entry plus the fault; a counting probe and `input_fn` | `ok=False, written=False`; the file byte-identical; no backup; the probe and `input_fn` never called; the message carries the loader's reason (the member's index for the non-mapping member, the entry's name for the others, the role for the binding, the binding pair for the zero-output rule) |
| B9 `test_back_fill_dry_run_reports_a_fault_outside_the_gap_entries` | B8's first arrangement; `dry_run=True` | `ok=False`; the same message; the file untouched |
| B10 `test_back_fill_judges_the_rest_without_the_gap_entries` | a gap entry named `main` and a valid complete entry; `role_bindings: {chat: main}` (a binding to the gap entry) | no fault is reported; the prompts happen |
| B11 `test_back_fill_sees_a_fault_in_a_complete_entry_beside_a_gap_entry` | one gap entry and one complete entry with `max_input_tokens` + `max_output_tokens` above `max_context_length` | B8's outcome, naming the complete entry |
| B12 `test_back_fill_asks_again_when_the_prefill_breaks_the_sum` | the probe reports 4096; the answers are `""`, `8192`, `1024` for the first round and `""`, `3072`, `1024` for the second | the entry is asked twice; written: 4096 / 3072 / 1024 |
| B13 `test_run_wizard_passes_its_probe_to_the_back_fill` | a preserved `config.yaml` with a gap; `run_wizard(answers=…, probe=_reports(32768))` | the probe was called; the file carries 32768 |

**Existing cases that change.** Every `test_back_fill_*` and `test_run_wizard_*` case that today reaches a prompt gains `probe=_no_report` — the default probe is the real one, and no case may make an outbound call. Their assertions do not change otherwise. The implementer reports the exact list (the count of cases given a probe) in the delivery report; the main agent checks it against the suite.

**Added or corrected after the first review round.** The clauses below had no case that could fail (§7, P2-7) or belong to the fixes of that round; each row is a case that goes red when its clause is broken (§3.3, rows 23–42).

`backend/src/tests/unit/test_llm_model_catalog.py`:

| Case | Arrangement | Expected |
|---|---|---|
| P18 `test_a_malformed_base_url_is_unreachable` | `base_url` `http://[::1:8000/v1`; the handler counts calls | `CatalogProbe(None, UNREACHABLE, "InvalidURL")`; zero calls |
| P7, instance `card-without-id` | one card `{"max_model_len": 4096}` | `None`, `MODEL_NOT_LISTED` |
| P10, instance `card-id-not-a-string` | one card `{"id": 7, "max_model_len": 4096}` | `None`, `MALFORMED` |
| P6, instance `float` | one card with `max_model_len: 32768.0` | `None`, `NOT_REPORTED` |
| the body helper | a vLLM-shaped card carries `object`, `created` and `owned_by` beside the two fields read | ignored by the wire models (every case that reads a body) |

`backend/src/tests/unit/test_config_wizard.py`:

| Case | Arrangement | Expected |
|---|---|---|
| B14 `test_back_fill_reasks_an_empty_answer_when_nothing_is_reported` | the entry misses `max_context_length` only and takes the 1 / 1 / 0 embed-only combination, so that any positive context length slipped in for the empty answer would pass the entry's rules; the probe reports nothing; the injected answer is `""` | `ok=False, written=False`; three context prompts; the file untouched |
| B15 `test_back_fill_offers_the_prefill_only_for_the_context_length` | the entry carries `max_context_length` 131072 and `max_input_tokens` 7168 — small enough that 32768 would pass as the output — and misses `max_output_tokens`; the probe reports 32768; the answer for that key is `""` | `ok=False, written=False`; three prompts for that key — the pre-fill is not taken |
| B16 `test_back_fill_accepts_a_whitespace_only_answer_as_enter` | interactive (`answers` not given; a reader returns `"   "` for the context length and integers for the rest); the probe reports 32768 | written: 32768 |
| B17 `test_back_fill_aborts_when_an_injected_answer_is_absent` | the entry misses `max_context_length` only; the probe reports 32768; `answers={}` | `ok=False, written=False`; one context prompt |
| B18 `test_back_fill_non_interactive_reports_a_fault_outside_the_gap_entries` | a non-mapping member before a gap entry; `non_interactive=True`; a counting probe | `ok=False`; the message carries `index=0`; the probe not called |
| B19 `test_back_fill_makes_no_query_for_an_unfixable_entry` (parametrized: `nameless`, `unknown-role`, `default-params-shape`) | a counting probe and a recording reader; the third entry carries `default_params: 5` — unfixable for the pre-check, valid for the endpoint entry, so that the probe is what must not run | `ok=False, written=False`; the probe and the reader never called; no output |
| B20 `test_back_fill_treats_a_probe_result_of_another_length_as_not_reported` | one gap entry; the probe returns two `REPORTED` results; the answer for `max_context_length` is `""` | `ok=False, written=False`; three context prompts |
| B21 `test_back_fill_fills_a_fallback_level_gap_entry` | `multimodal_fallback.local` is a gap entry declaring `roles: [look_at]`, beside a complete `models` list; the probe reports 32768; the answers are `""`, `7168`, `1024` | written: the fallback level carries 32768 / 7168 / 1024; the probe was given the fallback entry's endpoint |
| B22 `test_back_fill_resolves_the_probe_key_like_the_runtime` (parametrized: `declared-variable-unset`, `keyless`) | `LLM_API_KEY` set to a known value; the entry declares an unset variable / declares no variable | the target's key is that value / `""` |
| B23 `test_back_fill_reports_file_positions_in_the_outside_fault` (parametrized: `non-mapping-after-gap`, `complete-after-gaps`) | `[gap, "not-a-mapping"]` / `[gap, gap2, over]` | the message carries `index=1` / `#2 over` |
| B24 `test_back_fill_judges_duplicate_names_like_the_loader` | `models: [complete "dup" (roles [embed], max_output_tokens 0), gap "dup"]`, `role_bindings: {chat: dup}`; the probe reports nothing; the gap is filled with output 1024 | `ok=True, written=True` |
| B25 `test_back_fill_probes_the_endpoint_the_runtime_uses` | `base_url: " http://padded/v1 "`, `model: " mp "` | the target is `http://padded/v1` / `mp` |

Three existing assertions are corrected. B1 and B12 assert more than before — B1 asserts that the key handed to the probe equals the variable's value, not only that it is non-empty, and B12 that the second context prompt carries the pre-fill. B3 asserts one thing fewer: its negative assertion on a phrase of the prompt, which §6 forbids, is dropped and not replaced; B14 carries the behaviour it stood for. Two names are corrected: the instance id `after-fill-index` of `test_back_fill_message_names_the_offending_entry_and_role` becomes `outside-fault-index` (that arrangement now aborts before any question), and the two test variables named after the slice become `CATALOG_PROBE_KEY` and `BACK_FILL_ENTRY_KEY`.

**Added after the second review round.** Each row is a case that goes red when its clause is broken (§3.3, rows 45–47 for the catalog, rows 43–44 for the wizard — those two are instances of B8).

`backend/src/tests/unit/test_llm_model_catalog.py`:

| Case | Arrangement | Expected |
|---|---|---|
| P18 `test_a_malformed_base_url_is_unreachable` (parametrized: `bad-bracket`, `bad-idna-label`) | `base_url` `http://[::1:8000/v1` / `http://xn--abc/v1`; the handler counts calls | `CatalogProbe(None, UNREACHABLE, "InvalidURL")` / `CatalogProbe(None, UNREACHABLE, "InvalidCodepoint")`; zero calls |
| P19 `test_a_transport_error_group_is_unreachable` (parametrized: `one-member`, `two-members`) | the handler raises `ExceptionGroup(…, [OverflowError(…)])` / a group of two members | `UNREACHABLE` with `OverflowError` / with `ExceptionGroup` |
| P20 `test_a_key_that_cannot_be_encoded_in_a_header_is_unreachable` | a key with a character outside ASCII | `UNREACHABLE` with `UnicodeEncodeError`; the key and the character in no field of the probe |

A real port out of range reaches that group through the real transport only — `http://127.0.0.1:99999/v1`: the connect call refuses the port before any packet is sent. No case makes a connection, so the group is given to the function through the injected transport in P19, and the real address is tried by hand for the record.

`backend/src/tests/unit/test_config_wizard.py`: B8 gains two instances — `[duplicate-name-gap-first]` (`models: [gap "dup", complete "dup" (roles [embed], max_output_tokens 0)]` with `role_bindings: {chat: dup}`: refused before any question, the message carrying `('chat', 'dup')`) and `[fallback-gap-shares-the-name]` (a kept zero-output `models` entry and a fallback gap level of the same name, `role_bindings: {look_at: fb}`: refused before any question, the message carrying `('look_at', 'fb')`).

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

**Rows added after the first review round** (written before the fix, against the code paths of §1.1 / §1.3 / §1.4 as corrected; each row's "must fail" is the case of §3.2 that pins the clause):

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 23 | a binding that names a removed gap entry does not resolve in the copy | retargeting removed (`role_bindings` copied unchanged) | B24 |
| 24 | the indices in the reason are positions in the file | the move from the copy's positions removed | B23 (both instances) |
| 25 | an invalid base URL is an outcome | `httpx.InvalidURL` dropped from the `except` | P18 |
| 26 | a card whose `id` is not a string makes the body malformed | the card's `id` widened to accept any JSON value | P10 `[card-id-not-a-string]` |
| 27 | a non-integer `max_model_len` is not reported | `usable_max_model_len` returns the value as it comes (pydantic's lax mode then coerces) | P6 `[string]`, `[bool]`, `[float]` |
| 28 | the wire models ignore the fields this project does not read | `extra="forbid"` on `WireModelCard` | every case whose body carries such a field |
| 29 | the target is read from the entry as the entry rules produce it | the raw mapping read again | B25 |
| 30 | a probe result of another length is not reported for every entry | the length check removed and the zip made lenient | B20 |
| 31 | no query for an unfixable entry | the query moved before the per-entry pre-check | B19 (both instances) |
| 32 | the fallback gap levels leave the copy | the level not removed from `multimodal_fallback` | B21 |
| 33 | an empty answer without a pre-fill is a non-integer | an empty answer takes a value | B14 |
| 34 | the re-ask prompt carries the pre-fill | the prompt's pre-fill dropped after the first round | B12 |
| 35 | the pre-fill is offered for `max_context_length` only | the pre-fill offered for every missing key | B15 |
| 36 | a whitespace-only answer accepts the pre-fill | only an exactly empty answer accepts | B16 |
| 37 | an absent injected answer aborts | an absent answer treated as an empty string | B17 |
| 38 | the non-interactive mode makes the same outside judgement | the judgement skipped in that mode | B18 |
| 39 | the declared variable's fallback key reaches the target | the fallback never used | B22 `[declared-variable-unset]` |
| 40 | a keyless entry gets no fallback key at the wizard | the fallback applied for a keyless entry | B22 `[keyless]` |
| 41 | a binding to a gap entry is not an outside fault | a binding to a gap entry treated as a fault | B10 |
| 42 | the role of a binding that names a gap entry is still judged | such a binding left out of the copy | B8 `[binding-unknown-role-to-gap]` |

**Rows added after the second review round** (written before the second fix, against §1.1 and §1.3 as corrected then):

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 43 | a binding is unbound only while the last bearer of its name under `models` is a removed gap entry | unbound as soon as any gap entry bears the name (the first fix's rule) | B8 `[duplicate-name-gap-first]`, `[fallback-gap-shares-the-name]` |
| 44 | the last bearer of a name decides, not its first | the first bearer decides | B24, B8 `[duplicate-name-gap-first]` |
| 45 | an address or a header value the stack refuses is an outcome | `ValueError` dropped from the `except` | P18 `[bad-idna-label]`, P20 |
| 46 | a transport's exception group is an outcome | `ExceptionGroup` dropped from the `except` | P19 (both instances) |
| 47 | a group with one member is reported under the member's name | the member's name replaced by the group's | P19 `[one-member]` |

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

**Observed again after the first review round** (main agent; the sandbox executor on the committed tree `c7d20f0`, which carries the fixes — 276 cases on the unmutated tree across the same five files; all 42 rows consistent with "must fail ∪ explained").

| Row | Failed / passed | Red, as specified — and what else went red with it |
|---|---|---|
| 1 | 2 / 274 | P2; P7 `[card-without-id]` with it — the empty id is a substring of every model name, and the exact match is what keeps a card without an id from being the target |
| 2 | 3 / 273 | P5 ×2; P15 (as before) |
| 3 | 1 / 275 | P4 |
| 4 | 1 / 275 | P3 |
| 5 | 8 / 268 | P6 ×7; P16 |
| 6 | 5 / 271 | P8 ×4; P16 |
| 7 | 4 / 272 | P9 ×2; P16; P18 — `InvalidURL` escapes the function when it is dropped from the `except` |
| 8 | 1 / 275 | P11 |
| 9 | 2 / 274 | P13; P14 (as before) |
| 10 | 4 / 272 | P14; P13, P15, P16 (as before) |
| 11 | 2 / 274 | P15; P16 |
| 12 | 2 / 274 | P17 `[keyless-no-fallback]`; B22 `[keyless]` with it — the same function, seen from the wizard |
| 13 | 7 / 269 | B1, B12; B4, B6, B13, B16, B21 — every case whose answer for the context length is the empty string or whitespace |
| 14 | 1 / 275 | B2 |
| 15 | 8 / 268 | B4; B1, B10, B13, B21, B22 ×2, B25 — the cases that look at what the probe was given |
| 16 | 15 / 261 | B5 ×2; B1, B4, B6, B7, B10, B13, B19 ×3, B21, B22 ×2, B25 — an extra early call reaches every case that counts the probe's calls or inspects its targets |
| 17 | 1 / 275 | B7 |
| 18 | 12 / 264 | B8 ×7, B9, B11; B18 and B23 ×2 with them — the same judgement in its other arrangements |
| 19 | 36 / 240 | B10, B1, B2, B3, B4, B6, B7, B12, B13; B5 `[dry-run]`, B8 `[policy-member-shape]` and `[binding-unknown-role-to-gap]`; B14, B15, B16, B17, B20, B21, B22 ×2, B24, B25; and the fourteen existing cases — every case with a gap entry is refused when the section is judged unmodified, because the gap entry's own missing numbers are in it. That is the clause: a back-fill that judges the whole file can never ask a question |
| 20 | 1 / 275 | B9 |
| 21 | 1 / 275 | B12 |
| 22 | 1 / 275 | B13 |
| 23 | 1 / 275 | B24 |
| 24 | 2 / 274 | B23 ×2 — `index=0` for the member at position 1, `#0 over` for the entry at position 2 |
| 25 | 1 / 275 | P18 |
| 26 | 1 / 275 | P10 `[card-id-not-a-string]` |
| 27 | 3 / 273 | P6 `[string]`, `[bool]`, `[float]` |
| 28 | 20 / 256 | P1, P2, P3, P4, P5 ×2, P6 ×7, P7 ×2, P11, P13, P14, P15, P16 — every case whose body carries a field the wire models do not read |
| 29 | 1 / 275 | B25 |
| 30 | 1 / 275 | B20 |
| 31 | 12 / 264 | B19 ×3; and nine existing cases of unfixable entries — with the query moved before the pre-check, the unfixable entry reaches the construction of the probe target and raises there. The existing case whose entry is unfixable only through its default parameters stays green: that entry is valid for the target, and without an injected probe nothing records the call — which is why B19 has its third instance |
| 32 | 1 / 275 | B21 |
| 33 | 2 / 274 | B14; B15 with it — an empty answer without a pre-fill takes a value for either key |
| 34 | 1 / 275 | B12 |
| 35 | 1 / 275 | B15 |
| 36 | 1 / 275 | B16 |
| 37 | 1 / 275 | B17 |
| 38 | 1 / 275 | B18 |
| 39 | 1 / 275 | B22 `[declared-variable-unset]` |
| 40 | 1 / 275 | B22 `[keyless]` |
| 41 | 3 / 273 | B10; B24 with it (its binding names a gap entry too); B8 `[binding-unknown-role-to-gap]` — the guard's text replaces the loader's reason |
| 42 | 1 / 275 | B8 `[binding-unknown-role-to-gap]` — the operator is asked |

**What this observation corrected.** Rows 33 and 35 could not go red on the first run: B14's and B15's entries carried numbers of their own that refused the slipped-in value (1 broke the sum rule, so did 32768), and the run aborted after three rounds either way. Their arrangements now take numbers for which the slipped-in value passes, so that only the missing rule can stop the run. Row 28 could not go red until P1's body carried the unread fields. Row 31's first expectation listed an existing case that stays green, and spelled one instance id with an underscore where pytest has a hyphen; the executor reported both. Row 41's first mutation read the copy's bindings — already pointed at the empty name — and never fired; it reads the file's now. Rows 1, 7, 12, 13, 15, 16, 18 and 19 gained the new cases that share their clause. Rows 23 and 42 pin the two halves of the rule for a binding that names a gap entry as it stood after the first fix. The second review round showed that rule too broad; the block below records the tree that carries the corrected one.

**Observed again after the second review round** (main agent; the sandbox executor on the committed tree `72d6864` — 282 cases on the unmutated tree; all 47 rows consistent with "must fail ∪ explained"). Every row of the table above is red for the same cases as there, with six more cases passing on the unmutated tree, except these. Observed a second time on `9dbfbdc` and a third time on `fca0863`, which differ from `72d6864` under `backend/` in the docstrings of `llm/model_catalog.py` only: the same rows, the same cases:

| Row | Failed / passed | Red, as specified — and what else went red with it |
|---|---|---|
| 4 | 2 / 280 | P3; P20 with it — no header is built, so the key is never encoded |
| 7 | 8 / 274 | P9 ×2; P16, P18 ×2, P19 ×2, P20 — every case that expects an `unreachable` outcome |
| 18 | 14 / 268 | B8 ×9, B9, B11; B18, B23 ×2 |
| 19 | 38 / 244 | as above, plus B8's two new instances — refused for the gap's own missing numbers |
| 32 | 2 / 280 | B21; B8 `[fallback-gap-shares-the-name]` with it — with the level left in the copy, the gap's own missing numbers are judged instead of the binding |
| 41 | 5 / 277 | B10; B24; B8's three instances whose binding names a gap entry — the guard's text replaces the loader's reason |
| 43 | 2 / 280 | B8 `[duplicate-name-gap-first]`, `[fallback-gap-shares-the-name]` — the operator is asked |
| 44 | 2 / 280 | B24 (refused, although the real section would be written) and B8 `[duplicate-name-gap-first]` (asked) |
| 45 | 2 / 280 | P18 `[bad-idna-label]`, P20 — `InvalidCodepoint` and `UnicodeEncodeError` escape |
| 46 | 2 / 280 | P19 ×2 — the group escapes |
| 47 | 1 / 281 | P19 `[one-member]` — `ExceptionGroup` where `OverflowError` is expected |

**What this observation corrected.** Row 4 gained P20, row 32 and row 41 gained the new instances of B8, row 18 and row 19 count nine instances of B8; row 7 counts every case that expects an `unreachable` outcome. No case stayed green where it had to go red.

## §4 Acceptance (machine-checkable; main agent)

| What | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, all passed |
| Full unit suite | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run tests-unit` | exit 0 — the count equals the last run's plus the cases added |
| Static | `cd backend && pixi run lint && pixi run typecheck` | clean |
| Coverage | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0; every module group ≥ 80 % — `llm/model_catalog.py` among them |
| Red probes | `cd backend && pixi run red-probe --symbol <symbol>` for `packages.harness.llm.model_catalog:probe_context_length`, `packages.harness.llm.model_catalog_models:usable_max_model_len`, `packages.harness.llm.model_catalog:fetch_context_lengths`, `packages.harness.config.llm_wire:resolve_entry_api_key` | each RED through assertion failures, `errors=0` |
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
4. **The query slows the wizard.** `httpx.Timeout(5.0)` limits each of connect / read / write / pool; it is not a bound on the whole request. An endpoint that trickles its body one byte at a time resets the read timeout with every byte (13.2 seconds measured for 64 bytes, `p3.out`), and the body is read whole with no cap on its size. A real run only (B5, B19). Accepted as it stands, and recorded as a limitation: the endpoint is the operator's own, Ctrl-C interrupts the real path at once (the sync path leaves only the main thread, `p3ctrl.out`), and a stalled TLS handshake is covered (`ConnectTimeout` after 5.1 seconds, `p3b.out`).
5. **The pre-check judges a copy.** A copy that differed from the file in more than the gap entries and the target of the bindings that name them would misreport. Mitigation: the copy is shallow and built in one function; B10, B11, B24.
6. **`PoolsConfig()` reads the environment and `.env`.** Intended — the same construction the runtime uses; if it raises, the query is skipped for the run and the questions are asked plainly (`PROBE_FAILED` for every entry).

**Recorded after the first review round — not fixed in this slice:**
- **What only the judgement after the fill can see.** Three classes besides the one §7 first named (the reviewer's probes B2–B5, `p4b.out`): a fallback gap entry the operator fills with output 0 (the container's rule for fallback levels); a gap entry that already carries `max_output_tokens: 0` while a generating role is bound to it; the same for a fallback level. In each the operator is asked, the judgement on the text to be written rejects it, nothing is written. None of them is a fault outside the gap entries; the owner's ask does not cover them.
- **The in-loop thread.** `fetch_context_lengths` starts a thread of its own when the calling thread already runs an event loop. No production caller does (the wizard is synchronous); on that path Ctrl-C interrupts the join and the process then waits for the probe (5.7 seconds measured, `p3ctrl.out`). The shared thread pool is `None` outside the application's lifespan, and `run_blocking_ops` serves the other direction. Residual.
- **Userinfo in `base_url`.** A `base_url` with `user:password@` makes httpx send basic auth in place of the bearer header; the transport client behaves the same way. With logging at INFO, httpx's own request line carries the URL's userinfo and never the key (`p3.out`).
- **A pre-fill that breaks the sum against numbers the entry already carries** is offered again on every round, and Enter can never succeed; the operator has to type a number (`p1.out`, `prefill-breaks-fixed-io`).
- **B14 and B15 under a slip-in of 0 or −1** (second review round, P3-1). The rows slip in positive numbers (33: 1; 35: 32768) and are red for their reason. A slip-in of 0 or −1 would leave both green for a second reason: the entry's own rules refuse the number and the run aborts after three prompts with the file untouched. Their docstrings scope the claim to positive integers. What tells the two aborts apart is a phrase of the message, which §6 forbids asserting.

## §6 Discipline (verbatim constraints for implementers)

- **No git command of any kind.** The main agent commits.
- **Whitelist (edit only these)**: `backend/src/packages/harness/llm/model_catalog.py` (new), `config/llm_wire.py`, `config/wizard_limits.py`, `config/wizard.py`, `backend/red_manifest.toml`, `backend/src/tests/unit/test_llm_model_catalog.py` (new), `backend/src/tests/unit/test_config_wizard.py`, `docs/backend/config.md`, `docs/backend/llm.md`, `README.md` (the 「升级注意」 paragraph only), this book's §3.4 and §7. After the first review round the whitelist also holds `backend/src/packages/harness/llm/model_catalog_models.py` (new); in that round `config/llm_wire.py` and `config/wizard.py` need no change.
- **Out of scope**: `llm/client.py`, `llm/gateway.py`, `pools/*`, `config/loader.py`, `config/model_entry.py`, `config/models.py`, the admin API, the frontend, `docs/LEDGER.md`, `scripts/`.
- **Out of scope of the request**: no proxy, retry, pool-size or timeout configuration; no setting for the timeout; no route other than `/models`.
- No sleep, no `noqa`, no `type: ignore`, no skip or xfail; no real network — every case uses `httpx.MockTransport`; no fixed port; `async def … -> None` cases with bounded waits only; Chinese Google-style docstrings; no rule or slice identifiers in a source comment or docstring; assertions on machine values (numbers, headers, paths, outcomes, written values) and never on the wording of a prompt or a line.
- The wizard's print / input exemption is the one `wizard.py` already has; nothing else in the back-fill module changes its sync nature.
- Every existing assertion stays; the only change to an existing case is the injected probe (and, where the new pre-check makes an old arrangement abort earlier, the arrangement is corrected so that the case still exercises what its docstring says — and the delivery report names it). In the fix round B1, B3 and B12 have one assertion corrected each, as §3.2 lists: B1 and B12 assert more than before; B3's negative assertion on a phrase of the prompt is dropped and not replaced — §6 forbids it — and B14 carries the behaviour it stood for.

## §7 Review record

**Delivery review — tree `87823ca`, 2026-12-10 19:20 (main agent; before the first review round).**

*The implementation* was written by one implementer against this book and verified by the main agent: `llm/model_catalog.py` (new), `config/llm_wire.py`, `config/wizard_limits.py`, `config/wizard.py`, `backend/red_manifest.toml`, `tests/unit/test_llm_model_catalog.py` (new — 17 functions, 31 instances), `tests/unit/test_config_wizard.py` (13 new functions, 19 instances), `docs/backend/config.md`, `docs/backend/llm.md`, `README.md`. The whitelist held.

*Four places where the book and the code disagreed, the book corrected:* `_fault_outside_gaps` takes the config path as a third parameter (the loader's rejection carries it as its source); through the public `parse_llm_config_section` every rejection is a `BusinessException`, so the `ValidationError` branch of §1.3 can only be defensive (§0.2 had described the private function); the file holds 95 test functions and 112 collected instances on the base tree (108 and 131 once this slice's cases are collected); P15's handler tells its targets apart by the request path, since the request carries no model name.

*Two existing cases whose arrangements changed, both checked against the code:* `test_back_fill_rejects_a_file_still_invalid_after_the_fill` used a complete entry with a broken sum beside the gap entry — a fault the new pre-check now finds before any question — so it no longer reached the judgement it is named for. Its gap entry now declares `roles: [embed]`, is filled with `max_output_tokens: 0`, and `role_bindings: {chat: gap}` then trips the container's zero-output rule in the judgement after the fill: the one class of fault the pre-check cannot see, because a binding to the removed entry counts as unbound. `test_back_fill_message_names_the_offending_entry_and_role[after-fill-index]` put a valid complete entry before the offending one so that the index it asserts is the same in the judged copy. Eleven existing cases that reach a prompt inject a probe that reports nothing (the list is in the delivery report); no assertion was removed or weakened.

*What the main agent changed after the delivery:* the abort message of the new pre-check carries its reason on a line of its own after 「原因：」, as every other abort message in the module does; P11 builds its client with a thirty-second timeout (§3.4); the matrix rows and their collateral were registered in the sandbox executor.

*The implementer's own disclosure:* its first tool call ran read-only `git status`, `git log` and `git branch` to confirm the starting state — against the letter of "no git command of any kind". Nothing was staged, committed or mutated, and no git ran after that. It is recorded here because the constraint is meant to be exact.

*Verification on `87823ca`:* §3.1's command 224 passed, and 162 passed again with every proxy pointed at a closed local port (httpx honours the environment's proxies, so a real call would have failed at once); `ruff` and `mypy` clean (235 files); the red probe for the new symbol RED through 28 assertion failures, `errors=0`; the full unit suite 4201 passed (the last run's 4151 plus the 50 new instances); the coverage gate 4203 passed with every module group ≥ 80 %; the root `gates` chain exit 0 with the prose-pin ratchet unchanged at 71; the generators idempotent; the document gates and `conftest-env` pass; the assertion baseline refreshed; all 22 matrix rows observed consistent (§3.4).

*Two slips of the main agent's own, both caught by a check and cost only time:* the executor's code table was re-typed with the file extension in its keys, so the first two matrix runs reported every row unmapped while the mutations were in fact red (a probe replayed the mapping on one log and showed it); and a one-line `sed` on the build script broke the script's quoting, so the corrected table was not assembled until the syntax error was read. The rule both repeat: read the file back after a batch of edits.

**First review round — tree `8d1b2eb`, 2026-12-10 21:03 (oracle; the report is kept verbatim in `.omo/handoff/t47/oracle-round-1.md`, its probes in `oracle-round-1-probes/`).**

*Verdict:* FAIL — P0 0 / P1 0 / P2 10 / P3 11. What held: the flow of §1.4 items 1–14 was reproduced step by step in all three modes (no output, no probe and no prompt before an outside fault; nothing written and no backup; Enter and a whitespace-only answer accept, a typed integer overrides, the re-ask offers again); no key surface was found (the fake endpoint received the bearer key, the terminal never showed it); matrix rows 8 and 19 and eight sampled rows were re-observed as §3.4 records; `build_llm_wire_config`, old against new, was equal on 33 shapes with three fallbacks each; the key resolution, wizard against runtime, was the same on 60 shapes; the assertion baseline had grown by additions only.

*The main agent checked every factual claim against the code and the reviewer's probe outputs before acting: the ten P2 and the in-class P3 all hold.*

*What was wrong, and what this round does about it:*
- **P2-1 — the outside judgement could manufacture a fault.** `models: [complete "dup" (roles [embed], max_output_tokens 0), gap "dup"]` with `role_bindings: {chat: dup}`: the copy is rejected, the real section is accepted once the gap carries numbers, because the zero-output rule takes the last of duplicate names (`models.py:1932-1943`; `p4a.out`, A7). Fix (§0.2, §1.3): a binding whose target names a removed gap entry is pointed at the empty name in the copy — for the zero-output rule it counts as unbound, while its role is still judged. (The reviewer's suggested measure was to leave such a binding out of the copy. That would have moved an unknown role bound to a gap entry from before the questions to after them: the loader rejects an unknown role whatever the binding points at. The main agent found this while verifying the delivered fix, and corrected both the code and this book; B8's seventh instance pins it, row 42.) The absolute sentence 「摘除缺口条目本身不制造缺陷」 gives way to the precise claim in the docstring, the comment, `config.md` and this book. Case B24, row 23.
- **P2-2 — the indices in the abort message pointed into the copy.** `[gap, "not-a-mapping"]` was reported as `index=0`, position 1 in the file; `[gap, ok, over]` as `#1`, position 2 (`p4b.out`, C1 and C6). Fix (§1.3): the positions kept are mapped back to the file before the reason is rendered. Case B23, row 24.
- **P2-3 — `probe_context_length` did raise.** `httpx.InvalidURL` is not an `httpx.HTTPError`; `http://[::1:8000/v1` left the function and became `PROBE_FAILED` one level up (`p2.out`), and the docstring said the function never raises. Fix (§1.1): an invalid URL is `UNREACHABLE` inside the function; the docstrings and `llm.md` state the true contract. Case P18, row 25.
- **P2-4 — a conditional sentence had lost its condition** (`config.md`: the header goes out when a key resolves, not when a variable is declared). Wording fixed.
- **P2-5 — the ledger said three numbers; the code pre-fills one.** The ledger's T47 rows were written when the slice was opened, before the audit's text was read against the endpoint: `max_model_len` is the one sanctioned source, so `max_context_length` is the one pre-filled number (Summary line 3, reading 1). The three ledger places are corrected; the reading goes before the user when the slice closes.
- **P2-6 — "five seconds per entry at worst" was not a bound.** `httpx.Timeout(5.0)` limits each of connect / read / write / pool; a body arriving one byte at a time resets the read timeout (13.2 seconds measured); the body is read whole with no cap. Judged a limitation to record, not a root fix (§5, risk 4): the endpoint is the operator's own, Ctrl-C interrupts the real path at once, a stalled TLS handshake is covered. The three sentences are corrected (Summary line 4, reading 4, risk 4).
- **P2-7 — eleven behaviour clauses had no case that could fail.** Each of these mutations left all 255 cases green: the fallback gap levels not removed from the copy; the query moved before the per-entry pre-check; the length-mismatch branch; an empty answer without a pre-fill taking a value; the re-ask prompt without the pre-fill; the pre-fill offered for every missing key; a whitespace-only answer no longer accepted; an absent injected answer treated as empty; the non-interactive mode skipping the outside judgement; the fallback key never used at the wizard; a keyless entry given the fallback key at the wizard. No case filled a fallback gap entry at all. One case per clause (B14–B22), one more assertion in B12, rows 30–40.
- **P2-8 — B3 asserted on the wording of a prompt** (`"端点报告" not in …`), against §6; the prose-pin gate does not see a negative assertion. B3 asserts machine values, and B14 carries the behaviour the negative assertion stood for.
- **P2-9 — the response was parsed as bare dictionaries**, against the ledger's rules 5 and 18 and the transport client's typed wire models. Fix (§1.1): `WireModelCard` / `WireModelList` in the unit file `llm/model_catalog_models.py`, the outcome mapping kept — a non-integer `max_model_len` on the target card is `NOT_REPORTED`, not a malformed body. One place is stricter than the first implementation: a card whose `id` is not a string makes the body `MALFORMED`, where raw reading skipped it. Instances added to P6, P7 and P10; rows 26–28.
- **P2-10 — the probe target was not the entry the runtime uses.** The entry model strips `base_url` and `model`; the back-fill read the raw mapping, so `base_url: " http://h/v1 "` was probed with its spaces and came back `UNREACHABLE`. Fix (§1.4 item 10): the target is read from the entry as the registry's own entry rules produce it. Case B25, row 29.

*The P3s, by the closing rule below.* Fixed: P3-1 — the two defensive `except` branches of `_fault_outside_gaps` were dead (`parse_llm_config_section` wraps every exception); deleted — of the reviewer's three options (delete, keep with a stated reason, tighten the loader's contract) deletion is the one that leaves no dead code in a module this slice wrote. P3-4 — a row for B10's own clause (row 41) and for the fallback gap levels (row 32); manifest probes for `fetch_context_lengths`, `resolve_entry_api_key` and the new wire-model function. P3-5 — 「与网关同一构造」 made precise (§0.2, the docstring of `_runtime_fallback_api_key`). P3-6 — `README.md` says "in a real run". P3-7 — §1.4's "why `--dry-run`…" speaks of the back-fill's first question. P3-8 — the instance id `after-fill-index` renamed (that arrangement now aborts before any question); the test-function count corrected above. P3-9 — the two test variables named after the slice renamed. P3-10 — B1 asserts the key's value. Recorded, not fixed (§5): P3-2 — the in-loop thread has no production caller; P3-3 — more classes of fault are seen only by the judgement after the fill than the delivery record above named; P3-11 — userinfo in `base_url` replaces the bearer header with basic auth, the same for the transport client.

*Pre-existing, not introduced by this slice* (the reviewer's list; the main agent reproduces each and registers them as debt items when the slice closes): `base_url: null` / `model: null` become the string `"None"` and are accepted by the loader and written by the wizard (`model_entry.py` stringifies); an aliased gap entry is asked twice; `.env` and `extensions_config.json` are written before the back-fill's abort; `api_key_env: null`, a number, a boolean or a list is treated as a declared variable and receives the fallback key, the same at runtime; the docstring of `pools/http_pool.py` says the gateway builds a client per entry while the gateway takes the pool manager's client.

*Closing rule for this slice (as for T46):* a behaviour change goes back to a narrow review; a discretionary P3 is fixed when it falls inside the class this slice closes — the query / pre-fill contract, or the soundness of the outside judgement — and recorded otherwise.

**The fix round — delivered on `11a1f07`, verified by the main agent on `c7d20f0` (2026-12-10 22:10).**

*Delivery:* one implementer wrote `llm/model_catalog_models.py` (new), the changes to `llm/model_catalog.py` and `config/wizard_limits.py`, P18, the new instances of P6 / P7 / P10 and the cases B14–B25, the three corrected assertions, the two renames, the three manifest probes and the three documents. The whitelist held and no git ran. It reported two departures from the letter of its prompt: the book's tables give 19 new instances, not the 18 its prompt's ball park said (B19, B22 and B23 have two each), and it listed P18 under the existing `probe_context_length` probe. Both stand.

*What the main agent changed while verifying the delivery:*
- **A binding that names a gap entry keeps its role.** The delivered code — and this book, which the main agent had written to the reviewer's suggestion — left such a binding out of the copy. The loader refuses an unknown role whatever the binding points at (`models.py:1929-1931`); with the binding gone, an unknown role bound to a gap entry would have been found only after the questions, where the first implementation found it before them. The copy now points the binding at the empty name — no entry can have it — and keeps its role. B8 has a seventh instance; rows 23 and 42 pin the two halves. This book, the docstrings, the comment at the call site (which the delivery had left unchanged) and `config.md` state the corrected rule.
- B19 has a third instance. An entry unfixable only through its `default_params` is valid for the probe target, so under the mutation of row 31 the probe is what runs; the other two instances fail earlier, when the target construction raises.
- B14 and B15 take entries for which a slipped-in number would pass (§3.4); P1's card carries the unread fields like every other body; B23 asserts `#2 over` as one marker; B21's fallback entry declares `roles: [look_at]`.
- The `resolve_entry_api_key` probe names P17, B1 and B22 — not the eighteen wizard cases the delivery had listed, which pass through the function without asserting on it.
- Two docstrings were rewritten: one claimed more than the sources hold (「部分网关携带字符串」), one said less than the code does (why `_endpoint_entry` drops `default_params`, and how the loader compares a binding's target).

*Verification on `c7d20f0`:* the targeted command 245 passed (224 before the round, plus 21 instances), and again with every proxy pointed at a closed local port; `ruff` and `mypy` clean (236 files); the four red probes RED with `errors=0` — 32, 19, 4 and 6 failures — and the red-probe gate passing (53 probes over 49 files); the full unit suite 4222 passed; the coverage gate 4224 passed with every module group ≥ 80 %; the root `gates` chain exit 0, the prose-pin ratchet unchanged at 71 and the assertion baseline at 11569 asserts and 856 raises; the document gates pass; all 42 matrix rows observed consistent (§3.4).

**Second review round — tree `673b455`, 2026-12-10 23:03 (oracle; the report is kept verbatim in `.omo/handoff/t47/oracle-round-2.md`, its probes in `oracle-round-2-probes/`).**

*Verdict:* FAIL — P0 0 / P1 0 / P2 2 / P3 3. What the round confirmed: of the first round's ten P2, eight are closed (P2-2, P2-4, P2-5, P2-6, P2-7, P2-8, P2-9 and P2-10) and two are closed as reported but not as a contract (P2-1 and P2-3 — the two findings below); every P3 disposition stands as recorded; the index translation gives the file's positions in every shape tried and touches nothing shared; the before-validator runs ahead of pydantic's lax coercion (pydantic 2.14.3); the outcome mapping of the wire models is as §1.1 says; of 1410 entry shapes over both sections none passes the pre-check and raises in `_endpoint_entry`, and the drop of `default_params` is necessary (`{max_tokens: 100}` passes the pre-check and is invalid under the placeholder triple when kept); wizard and runtime read the same key and endpoint on every shape that reaches the query; every new case fails for its stated reason under the reviewer's own mutations; the sampled matrix rows are as §3.4 records (`rows=42 rows_mismatched=0`); by hand on the real surface the pre-fill is offered and written, the plain question works, `[gap, "not-a-mapping"]` reports `index=1` in a real run and in `--dry-run`, B24's file is written, and the key is on no terminal output.

*The dispositions below are the reviewer's.* The owner asked that the work pause once this report was in; the main agent verified the five findings the next day (below) and then corrected the design in §0.2, §1.1 and §1.3 before any code was touched.

- **P2-1 — the corrected rule for a binding that names a gap entry is too broad: one duplicate order is asked in vain** (`behaviour`, `in-class`; `wizard_limits.py:420-426`, `:445-448`). `models: [gap "dup", complete "dup" (roles [embed], max_output_tokens 0)]` with `role_bindings: {chat: dup}`: the copy is accepted, the operator answers three questions, and the judgement after the fill refuses for any numbers; `--dry-run` reports ok. The rule reads `models` only and takes the last of duplicate names (`models.py:1934-1943`), so a binding can be judged without the gap's numbers whenever a kept entry is the last bearer of its name. The same when a fallback gap level shares the name of a kept zero-output `models` entry, since fallback levels never enter that rule's map. On `8d1b2eb` this order was refused before the first question. The main agent had seen this arrangement while verifying the fix and filed it under what only the judgement after the fill can see — wrongly: the fault is a complete entry's, and it does not depend on a number typed. *Proposed fix, tried by the reviewer on a scratch copy (refused before any question; the other eighteen arrangements unchanged; 183 passed):* a binding is retargeted only when the last `models` member bearing its stripped name is a removed gap entry, and fallback levels never enter that map. With it an eighth instance of B8 (the reversed order), a row for it, and the sentences that say a binding whose entry was taken out 「既无法裁决」 (`wizard_limits.py:401-406`, `:442-444`, `config.md:468-472`, this book's Summary line 6 and §1.3) made true.
- **P2-2 — the stated raising contract is still not exact** (`record`, `in-class`; `model_catalog.py:6-8`, `:112-114`, `:134-135`, `llm.md:339-343`, this book's §1.1). Two addresses the entry model accepts leave `probe_context_length` as exceptions: a port outside 0–65535 (`http://127.0.0.1:99999/v1`, an exception group wrapping `OverflowError`) and a malformed `xn--` label (`http://xn--abc/v1`, `InvalidCodepoint`). The bridge degrades them and the wizard continues. Two sentences also name "a value that cannot be encoded in a header" as leaving the function, while a key with a newline or a NUL is an outcome (`LocalProtocolError`); and `CatalogProbe`'s docstring still says 「任何失败形态都是一种结果，而非异常」. *Proposed fix:* to take `ValueError` (the idna error is one) and the exception group at the request site and to add both addresses to P18 — or to keep the classification and write the sentences as the code behaves.
- **P3-1 — B14 and B15 stay green when the slipped-in number is 0 or −1** (`record`, `in-class`). The rows slip in positive numbers, so they are red for their reason; under 0 or −1 the entry's own rules refuse the number and the run aborts after three prompts with the file untouched, so every assertion holds for a second reason. Their docstrings scope the claim to positive integers, so no sentence is untrue. *To decide:* assert the abort's machine marker, or record it.
- **P3-2 — `llm.md` gives the new wire models no JSON shape and no field table** (`record`, `out-of-class`): one response example and a two-row field table.
- **P3-3 — four loose sentences** (`record`): the flow sentence of `wizard_limits.py` says 「逐条目、五秒」 without the per-step qualifier; the docstring of `_endpoint_entry` names stripping and the non-empty check for `api_key_env`, neither of which applies to it; the docstring of the bridge gives client construction as its only raise source while a failing `aclose()` raises too; and this book says no assertion was removed where B3 lost its phrase assertion and gained none.

*Recorded in §5, not findings:* the in-loop thread, the classes only the judgement after the fill sees, userinfo in `base_url`, a pre-fill that breaks the sum. *Pre-existing, not introduced by this slice*, to be reproduced and registered when the slice closes: `base_url` or `model` null or a number on a `models` entry becomes `"None"` / `"5"` and is written, while the same shapes on a fallback level are refused as unfixable; the loader compares a stripped entry name with an unstripped binding target, so a padded target never binds (to be looked at together with the rule of P2-1); `.env` and `extensions_config.json` are written before the back-fill's abort.

**The main agent's verification of the second round (2026-12-11 19:40).** All five findings hold. P2-1, reproduced on `20f1007` with the wizard's own function: with `models: [gap "dup", complete "dup" (roles [embed], max_output_tokens 0)]` and `role_bindings: {chat: dup}` a real run asks three questions and then refuses — 「补齐后 config.yaml 仍未通过加载器校验 … 输出为 0 的条目不能绑定生成角色: [('chat', 'dup')]」 — with nothing written, and `--dry-run` reports ok; the same for a fallback gap level that shares the name of a kept zero-output `models` entry; the same complete entry beside a gap of another name is refused before any question. P2-2: `http://xn--abc/v1` leaves `probe_context_length` as `InvalidCodepoint` on an injected transport and on the real one; `http://127.0.0.1:99999/v1` leaves it as `ExceptionGroup(…, [OverflowError('connect(): port must be 0-65535.')])` on the real transport; a key with a character outside ASCII leaves it as `UnicodeEncodeError`, whose message echoes the character; the bridge degrades all three to `PROBE_FAILED`. P3-1, P3-2 and P3-3 are as reported.

**The second fix — written by the main agent on `72d6864`, verified there (2026-12-11 20:40).** No implementer this time: five sentences, two conditions and three small cases, each exactly specified.

- **P2-1.** `_fault_outside_gaps` now maps each name to whether its last bearer under `models` is a removed gap entry, and points a binding at the empty name only when that is so; fallback levels never enter the map. B8 has two more instances — `[duplicate-name-gap-first]` and `[fallback-gap-shares-the-name]`, both refused before any question with the loader's reason — and rows 43 (the first fix's rule, unbound as soon as any gap entry bears the name) and 44 (the first bearer decides) go red on them. The sentences that said a binding whose entry was taken out 「既无法裁决」 were rewritten in the docstring, the comment at the call site, the flow sentences, `config.md`, the Summary and §1.3.
- **P2-2.** The request site takes `ValueError` (IDNA's `InvalidCodepoint`, a key's `UnicodeEncodeError`) and `ExceptionGroup` (the transport's task group around a system error, as a port outside 0–65535) as `UNREACHABLE`; `_failure_class` reports a group with one member under the member's name. `detail` carries the class name only — the message of a `UnicodeEncodeError` echoes the character it could not encode. P18 has a second instance (`[bad-idna-label]`), P19 gives the group through the injected transport (no case makes a connection), P20 covers the key; rows 45, 46 and 47. `CatalogOutcome`'s docstring, the module docstring, the `Returns` and `Raises` of both functions and `llm.md` state the contract as it now behaves: what leaves the function is an exception of the probe channel itself — an injected client that is already closed, or an exception a transport raises on its own.
- **P3-1** is recorded in §5: the two cases cannot tell a slip-in of 0 or −1 from the missing rule except through a phrase of the message. **P3-2** is done — a response example under 「wire 请求 / 响应 JSON 形态」 and two entries under 「Model Classes 字段表」. **P3-3** is done — the four sentences, and the two places in this book that said no assertion was removed.

*Verification on `72d6864`:* the targeted command 251 passed (245 before the round, plus 6 instances), and again with every proxy pointed at a closed local port; `ruff` and `mypy` clean (236 files); the four red probes RED with `errors=0` — 33, 19, 4 and 6; the red-probe gate passing; the full unit suite 4228 passed; the coverage gate 4230 passed with every module group ≥ 80 %; the root `gates` chain exit 0, the prose-pin ratchet at 71 and the assertion baseline at 11573 asserts and 856 raises; the document gates pass; all 47 matrix rows observed consistent (§3.4). One run of the full suite was made with the closed proxy still set for the whole command and failed nine cases that talk to loopback servers of their own — the environment of that run, not the tree; the clean run that followed is the one recorded.

**Third review round — tree `277f258`, 2026-12-11 20:19 (oracle; the report is kept verbatim in `.omo/handoff/t47/oracle-round-3.md`, its probes in `oracle-round-3-probes/`).**

*Verdict:* PASS — P0 0 / P1 0 / P2 0 / P3 2. All five findings of the second round are closed. The reviewer tried the rule for a binding once more with 45 arrangements — the 22 of the second round and 23 new ones (YAML aliases, padded names against bindings written with and without the padding, a kept entry that bears a name last after a gap of another name, non-mapping members, `models` not a list, a fallback gap level sharing a kept zero-output entry's name under `embed` and under `look_at`, a role declared only by a policy, a name that is null or a number): none asks the operator in vain and none refuses wrongly. The raising contract was checked with about fifty address shapes and every key shape, on the injected transport and on the real one; `detail` never carries more than a class name. Every new case fails for its stated reason under the reviewer's own mutations, and the group P19 injects is the one the real transport raises for `http://127.0.0.1:99999/v1`. The sampled numbers are the main agent's; 15 matrix rows sampled, all as §3.4. By hand on the real surface: the reversed order is refused before any question in a real run and in `--dry-run`; B24's order is written; `[gap, "not-a-mapping"]` reports `index=1`; a gap entry at `http://xn--abc/v1` is asked plainly, with a line naming `InvalidCodepoint`; the key is on no terminal output.

*The two P3s — both fixed, in the commit that carries this record.* P3-1 (`record`, `in-class`): the docstrings and `llm.md` said that an exception a transport raises on its own leaves `probe_context_length`, while one of the four caught kinds, raised by a transport, is an outcome — they were made to exclude those four kinds; and this book said the docstrings state that a cancellation leaves the bridge, while the bridge's `Raises` names the `Exception` kinds only — the sentence now says so. P3-2 (`record`, `out-of-class`): rows 43–47 sat under the heading of the first review round's table; they have their own. (The first wording of that exclusion referred to 「四类」 without naming them; the fourth review round found it, and the names are written out now.)

A PASS counts when the tree does not change after it. These are wording only, and the tree that carries them goes back for a fourth round before the slice closes.

**Fourth review round — tree `f84a98c`, 2026-12-11 20:37 (oracle; the report is kept verbatim in `.omo/handoff/t47/oracle-round-4.md`).**

*Verdict:* FAIL — P0 0 / P1 0 / P2 1 / P3 1, both introduced by the wording of the third round's fixes. The reviewer confirmed that the diff since `277f258` is three files of wording and record, that `model_catalog.py` is unchanged with the docstrings stripped, that everything of the third round stands on `f84a98c` (251 passed, the four red probes, lint, mypy, the gates), and that rows 43–47 are as §3.4 records. Round 3's P3-2 is closed.

- **P2-1** (`record`, `in-class`): the exclusion written into the module docstring, the `Raises` of `probe_context_length` and `llm.md` said 「四类」 without naming the four classes — and in `llm.md` the four exception names printed just before it are different ones, those mapped to `unreachable`, so the sentence pointed at the wrong four. The four caught classes are now written out in all three places.
- **P3-1** (`record`, `in-class`): three slips in this book's new sentences — the diff claim about `9dbfbdc` is true under `backend/` only; the sentence about the bridge's `Raises` paired `aclose()` with a cancellation without naming the client construction; and the record quoted a wording that only one of the three files had. All three are corrected.

**Fifth review round — tree `2bcd95f`, 2026-12-11 20:55 (oracle; the report is kept verbatim in `.omo/handoff/t47/oracle-round-5.md`).**

*Verdict:* PASS — P0 0 / P1 0 / P2 0 / P3 0; the reviewer's next-round scope: none. Both findings of the fourth round are closed. The reviewer confirmed that the diff since the third round's tree is three files of wording and record, that `model_catalog.py` is the same code with the docstrings stripped across `277f258`, `72d6864`, `9dbfbdc`, `fca0863` and `2bcd95f`, that every sentence of the raising contract is true and complete — the four caught classes named at each place that excludes them, the bridge's two `Exception` kinds under its `Raises` and a cancellation outside it — and that the record of the fourth round and the third observation of the matrix are accurate (rows 7, 45, 46 and 47 sampled as §3.4).

Five rounds in all: FAIL (P2 10 / P3 11) → FAIL (P2 2 / P3 3) → PASS (P3 2) → FAIL (P2 1 / P3 1) → PASS (P3 0). Every finding is closed or recorded in §5.
