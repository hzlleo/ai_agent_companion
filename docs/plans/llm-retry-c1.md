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

*P — the existing pins, untouched*: every client case keeps its assertion; the three factories of the client files fill the three now-required values with the former defaults, and every retry-triggering case still passes its own wait of zero.

**4.3 Matrix.** Each row names the cases that must turn red; taken in a sandbox copy by the executor of the earlier slices. The table is the measured one (§6): the plan gave rows 2 and 3 the section and bare cases alone and row 5 the defaults case alone — the override case and the registration case turn red there too, as §6 tells; and rows 7 and 8 were added with the first review, which found one bound of the three measured.

| # | mutation | must turn red |
|---|---|---|
| 1 | the builder passes a literal for the attempts | W1, W3 |
| 2 | the builder passes a literal for the wait | W1, W2, W3 |
| 3 | the builder passes a literal for the ceiling | W1, W2, W3 |
| 4 | the builder ignores an override | W2 |
| 5 | a default is changed on the class | D1, D2 |
| 6 | the attempts' bound is moved on the class | D1 |
| 7 | the ceiling's bound is moved (`gt=0` to `ge=0`) | D1 |
| 8 | the wait's bound is moved (`ge=0` to `gt=0`) | D1 |

**4.4 Gates.** From `backend/`: `pixi run lint`, `typecheck`, `comment-gates`, `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`, then the touched test files. From the root: `pixi run gates`. The whole suite with coverage, the matrix and the baselines are the main agent's.

## 5. Not in this slice

- **The usage budget ceiling, the config backup count and the SeekDB statistics timeout** — S4-c2 and S4-c3.
- **A per-endpoint retry policy.** The section is global; the registry and the wire contract do not change.
- **The derived backoff cap.** A formula stays a formula.

## 6. Record of the work and the review rounds

**Status.** Delivered on `435d7f5`; the matrix measured — six rows at the delivery, eight since the first review; the first round's three findings and the second round's three corrected — the second of them in the rows file — and recorded in this book; the third round passed on `c759fcb`, its two findings corrected in this book. Measured before the fix on `f97dd5f` (`/tmp/opencode/s4c-probe/probe_pre_c1.log`).

**The delivery.** The implementer (category deep; dispatched at 19:46, its report exported at 19:56) left the tree uncommitted — fourteen files, 275 insertions and 23 deletions by the main agent's `git diff --stat` — with a report that declares no assertion changed. Its report is kept as exported from the last message of its session in `.omo/handoff/s4c1/impl-report.md` (`wc -l` 65; a reasoning block of seven lines stands above the report, which begins at its line 9; the seventieth message holds the first version, sent again at the seventy-fourth after a todo-update message followed it). The export holds no acknowledgement of a refused call: nothing was blocked and nothing was worked around. The implementer ran the main agent's probe, which had been dry-run on the pre-fix tree first and ran through its last section there without stopping at an absence.

**The intake**, on the working tree before the commit. The probe (`/tmp/opencode/s4c-probe/probe_post.log`): three fields with the defaults and bounds of §2.1; five refusals — 0 and −1 on the attempts, −1 on the wait, 0 and −1 on the ceiling; the wait's 0 accepted; the keys read from the environment with distinctive values; the gateway's three parameters defaulting to `None`; the client's three required; the builder reading each value from the section when no override stands; three overrides in `conftest.py`, three keys in the template, three in `config.md`; the seven construction sites unchanged; none of the six old defaults left. The source diffs read against §2: the three fields with their `Attributes:` entries, the gateway's two docstrings and its builder, the client's signature and docstring, the `LLM_` block, the two places of `llm.md`. The tests: no assertion changed; one banner comment in the file's existing style (eight banner comments before it — sixteen rule lines by `grep -c '^# ----'`, eighteen after); no sleep; no slice identifier or case code. The three wiring cases carry three sets of distinctive values (7 / 0.25 / 4.5, an override of 2, 6 / 0.75 / 12.0), patch the global settings through `monkeypatch`, and stop their pool managers in `finally`. The client factories of three test files fill the three required values with the former defaults through `kwargs.setdefault`; two more files pass them explicitly.

**One correction by the main agent before the commit.** The fourth wiring case was a synchronous `def test_` — the repository's ratchet allows sync tests only to decrease, and the root gates refused (backend 1 against a baseline of 0). It is `async def` now, as every case in its file; no assertion changed. The gate's own log of that first run was overwritten by the second — whose line reads backend 0 —; the figure of one stands on the exit-code file's annotation, which the main agent wrote as the run ended.

**Where the delivered code stands**, on `435d7f5`: `config/models.py` — the `Attributes:` entries at `:490-500`, the three fields at `:543`, `:548`, `:556`; `llm/gateway.py` — the three parameters at `:198-200`, stored at `:248-250`, the builder at `:906` (its override check at `:945`, its three reads of the section at `:946`, `:951`, `:956`, the pass at `:962-964`); `llm/client.py:359-361`. The registration: `conftest.py:127-129`; the template's three keys at `:167`, `:170`, `:173`; `docs/backend/config.md:50`; `docs/backend/llm.md:96-98` and `:359`.

**The cases.** Six: `test_config_settings.py:318` (D1), `:346` (D2); `test_llm_gateway.py:566` (W1), `:588` (W2), `:611` (W3), `:641` (W4), with the helper `_built_client` at `:175`.

**Verified.** On the tree as delivered (`/tmp/opencode/s4c-probe/gatesC/`, nineteen exit codes in `gatesC/rc.log`, eighteen of them 0): `lint`, `typecheck` (239 files), `comment-gates` (0 violations), `conftest-env`, `docs-truth`, `doc-counts`, `surface-check`; the seven changed test files and three neighbours — 224 passed; the whole suite with coverage — 4591 passed, 24 groups (main: 4585); the todo freeze; the prose pins (71); the root `gates` exit 1 — the sync-test ratchet, as told above. After the correction: `lint`, `typecheck`, `comment-gates`; the directed run — 224 passed; the whole suite — 4591 passed, 24 groups; the assertion baseline refreshed to 260 files, asserts 12728 and raises 962 (main: 12711 and 960); the root `gates` exit 0. The commit `435d7f5` holds 15 files, 282 insertions and 30 deletions, the baseline among them; without it 14 files, 275 and 23 — the implementer's counts.

**The matrix**, on `435d7f5` (`.omo/handoff/s4c1/rows_s4c1.py`, six rows; the sandbox `/tmp/opencode/s4c1`; the anchors each occurring once — `anchor-check.log`, six of six). A first run (`matrix-run1.log`) came out with three rows inconsistent: rows 2 and 3 — a literal for the wait or for the ceiling — turned the override case red as well, for it asserts that an override of the attempts alone leaves the other two to the section: the same fact's other pin, listed since; row 5 — a default changed on the class — turned the registration case red: this slice's D2 renders the section's table from the class itself beside the static template, so a changed default reaches it — a stronger case than the earlier slices', the lesson of S4-a and S4-b answered; listed since. The second run (`matrix-run2.log`) had one row left: the registration case red but unmapped, its code missing from the rows file; added. The third run (`matrix-run3.log`, after a baseline of 70 passed in `matrix-baseline.log`): six rows consistent — row 1 two red (W1, W3); rows 2 and 3 three each (W1, W2, W3); row 4 one (W2); row 5 two (D1, D2); row 6 one (D1). The real tree untouched by every row.

**Review round 1 — FAIL (tree `defc890`; P2 ×1, P3 ×2, no P1; by its own count 22 calls — the whole of its budget; 68 tool parts in 23 tool-bearing messages by the export (`/tmp/opencode/s4c-probe/recount-r1.log`); the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4c1/oracle-round-1.md` (`wc -l` 222): the verdict stands at line 98 — a reasoning block of ninety-six lines precedes it, with the report composed inside it — and a second copy of the report begins at line 157; the first line was not kept to. The report itself is `:157-223` (the last line is unterminated, so `wc -l` prints 222), and the file is byte-identical with the export (`reports-identical.log`). It held the scope (17 files, four commits), the three fields with their descriptions, the gateway and the client line by line, the registration, `llm.md` with its own sweep of the documents and of the source docstrings, the six cases read whole with the factories' `setdefault` followed into every retry-triggering case, the matrix's six rows with the causes of its first two runs, every number of §6 it re-read but one count, and the ledger's entry; and it ran the two matrix files (70 passed) and the checker. Three findings, each checked against the tree and the logs before it was acted on and each true:

1. **P2 — the record said 「sixteen banners before it」;** a banner comment in that file is three lines — rule, title, rule — and sixteen is the count of rule lines: eight banner comments stood before. *Corrected* above, in 「The intake」.
2. **P3 — 「backend 1 against a baseline of 0」 rested on the exit-code file's annotation alone:** the first run's `gates.log` was overwritten by the second, whose own line reads backend 0. *Corrected* above: the record says so.
3. **P3 — the matrix moved one bound of the three:** the ceiling's `gt=0` and the wait's `ge=0` had no row. *Corrected:* two rows added and measured — the fourth run (`matrix-run4.log`, after a baseline of 70 passed, the anchors eight of eight in `anchor-check.log`; its check and its baseline overwrote the third run's two files, so the six-of-six count and the third run's baseline above stand on this book's text and the first round's report (`oracle-round-1.md:136`); no log carries them now): eight rows consistent, the two new rows one red each (D1), the other six as before.

It named as not checked: §0's audit references; §1.5's pre-fix test line numbers one by one; the first version of §4.3 (the book's history not diffed); the sandbox, the implementer's category and three gate directories; `gatesC/comment.log` beyond its tail; whether the generator reproduces the template and the table byte for byte (carried by the registration case and the `docs-truth` gate); the pre-fix `conftest.py` lines, the file kept off every command line. No code, no test and no gate changed with these corrections: the tree of `435d7f5` stands as delivered.

**Review round 2 — FAIL (tree `0bd2ede`; P2 ×1, P3 ×2, no P1; by its own count 21 calls; 35 tool parts in 7 tool-bearing messages by the export (`/tmp/opencode/s4c-probe/recount-r2.log`); the verdict on the first line of its last message; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4c1/oracle-round-2.md` (`wc -l` 55), byte-identical with it (`reports-identical.log`). It held the three corrections of the first round — the first on its temporal reading, the second against the exit-code file and the gate's surviving log, the third row by row —, the round-1 record clause by clause but one range, the Status line, the scope, and it ran the two matrix files (70 passed) and the checker. Three findings, each checked before it was acted on and each true:

1. **P2 — the round-1 record gave the report's range as `:157-222`:** the file's last line carries no newline, so `wc -l` prints 222 while its numbering runs to 223 — the report's `git status` line; the end of the range was `wc -l`'s count taken as a line number. *Corrected* above.
2. **P3 — the rows file's module docstring still mapped the file as six rows** (rows 5 and 6 on the class) after rows 7 and 8 were added. *Corrected* in the rows file: rows 5 to 8.
3. **P3 — the matrix paragraph's third-run figures, 「six of six」 and 「a baseline of 70 passed」, named two logs the fourth run's check and baseline had overwritten.** *Corrected* above, in the round-1 record's third item, where the fourth run is told.

It named as not checked: the round-1 reasoning block beyond its edges and whether the draft inside its fence is a full copy of the report; who wrote the exit-code file's annotation and when, and `gatesC/comment.log` beyond two of its lines; the sandbox, the executor and its builder, and the first three runs' logs (held by the first round); whether `.omo/` is ignored or merely untracked; the ledger's entry. No code, no test and no gate changed with these corrections.

**Review round 3 — PASS (tree `c759fcb`; P3 ×2, no P1 and no P2; by its own count 12 calls; 24 tool parts in 6 tool-bearing messages by the export (`/tmp/opencode/s4c-probe/recount-r3.log`); the verdict on the first line of its last message; the last `git status --porcelain`, empty).** Its report is kept as exported from the session's last message in `.omo/handoff/s4c1/oracle-round-3.md` (`wc -l` 52), byte-identical with it (`reports-identical.log`). It held the three corrections of the second round — the range against the file's numbered lines, the rows file's docstring against its eight rows, the four logs' times —, the round-2 record clause by clause, the Status line in substance, the scope, and it ran the two matrix files (70 passed) and the checker; of the claims the tree does not support it named two wordings, the two below. Two findings, each checked before it was acted on and each true:

1. **P3 — 「stand on this book's text alone」 named one text where two stand:** the first round's report carries the same two figures (`oracle-round-1.md:136`, `:208`). *Corrected* above, in the round-1 record's third item.
2. **P3 — the Status line said the second round's three findings were corrected in this book; the second of them was corrected in the rows file,** which `.gitignore:66` keeps out of the tree. *Corrected* in the Status line.

It named as not checked: what the two earlier rounds held; whether the third run itself wrote an anchor check and a baseline (the overwrite is held by the present files' times and by the matrix paragraph, not by a surviving log); the rows file beyond its docstring and its eight row lines; the round-2 export's other messages, `recount-r2.log` at its last line only and `recount-r1.log` not re-read; `gatesC/comment.log` and `gatesC/gates.log` beyond three lines of the exit-code file, and the round-1 report, read at three places and by grep, not whole; the main agent's own account of checking each finding before acting; the ledger's entry. No code, no test and no gate changed with these corrections.

**Passing round.** The third dispatch, on `c759fcb`; the code it covers is at `435d7f5`. After the passing round the tree changed by this record alone; from here it changes only — once the pull request is open — by the slice's record in the ledger.
