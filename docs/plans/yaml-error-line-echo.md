# T60 — a mis-typed line of config.yaml must not reach the report

Slice 22. Ledger item T60 (P3), found during the research of slice 21. Branch `fix/yaml-error-line-echo-t60`, off `main` `f227073`. The trees this book was measured on: `f68abd9` before the fix, `5d9c1eb` for the first delivery, `26014a5` for the second. No decision of the user is needed: the fix follows the rule slice 21 set — a refusal states where and what went wrong, never the value.

In this book 「 / 」 inside a quote stands for a line break and 「…」 for an elision.

## 0. Summary

1. **The defect.** When `config.yaml` has a YAML syntax error, the refusal quotes pyyaml's own text, and that text includes the line around the error. Three places build such a refusal, and each keeps the parser error as its cause — so the line reaches the terminal a second time, in the traceback a server prints when the startup fails.
2. **Measured.** Seven ways to mis-type a line that carries a key; on each of the three paths six of them put the key into the report — into the reason and the traceback on all three paths, into the message on two of them. With the real startup (`create_app()` through uvicorn's own `LifespanOn`) the key is on the terminal, and the wizard's back-fill report repeats the line.
3. **The fix.** One function renders a YAML parser error from the error's own fields — the parser's phrases and the place of each mark — and never the text; where a phrase names a token of the file, it is written without the name. One rule covers everything the parser raises: a `YAMLError` speaks, anything else is named by its class only, and none of it is kept as a cause. The loader's wrapper keeps the rule slice 21 gave it. The three places that parse use the two.
4. **Found while the first delivery was verified.** Two more ways by which a key on a mis-typed line reached the report: five of pyyaml's phrases embed a token it read from the file (an alias name, an anchor name, a tag, a tag handle), and with a key behind `!!bool`, `!!int` or `!!float` the parser lets out a plain `KeyError` or `ValueError` whose text is the key. Both are closed here. One character is still named where pyyaml names it (the tab of shape D).

## 1. Measured before the fix (main agent; tree `f68abd9`)

Probes and their complete outputs are under `/tmp/opencode/t60-probe/`.

**Where the line comes from** (pyyaml 6.0.3). `Mark.get_snippet` (`yaml/error.py:14-35`) returns the text around the pointer on its line, up to 75 characters; `Mark.__str__` (`:37-43`) writes 「  in "<name>", line L, column C」 and, when the mark holds a buffer, a colon, that snippet and a caret line. `MarkedYAMLError.__str__` (`:58-74`) joins the context, the context mark (when it is not at the problem mark's place), the problem, the problem mark and the note — so every location line brings the line it points at. `ReaderError` (`yaml/reader.py:33-43`) writes a codec or one character code and a position; no line.

**The three places** — each reads the operator's `config.yaml` and raises its own `CONFIG_INVALID`:

| Place | What it writes | The line reaches |
|---|---|---|
| `config/loader.py:207-209`, `parse_config_text` → `_raise_config_invalid` (`:156-185`) | `details={"source": …, "reason": str(exc)}`, `message=f"配置解析失败（{source}）: {reason}"`, `from exc` | message, reason, traceback |
| `config/search_registry.py:149-156`, `load_search_config` | `message=f"config.yaml 解析失败（搜索段加载）: {exc}"`, `details={"source": …, "reason": str(exc)}`, `from exc` | message, reason, traceback |
| `config/section_admin.py:118-125`, `_read_raw_yaml_blocking` (called at `:422`) | `message=f"既有 config.yaml 不可解析，拒绝覆写: {yaml_path}"`, `details={"path": …, "reason": str(exc)}`, `from exc` | reason, traceback |

**Seven shapes, three paths** (`probe_pre.py`, `probe_pre.log`; every refusal's complete traceback under `out-before/`). Each shape is this head and one mis-typed line:

```
llm:
  models:
    - name: main
      base_url: https://h/v1
```

| Shape | The mis-typed line (written without its indentation) | Error | The key on each path |
|---|---|---|---|
| an unterminated quote | `api_key: "sk-live-SECRET1234567890` | `ScannerError` | message, reason, traceback |
| a mapping value on a scalar | `api_key: sk-live-SECRET1234567890: [x` | `ScannerError` | message, reason, traceback |
| bad indentation | `api_key: sk-live-SECRET1234567890`, then `model: m` two spaces deeper than the entry | `ScannerError` | none — the mark is on the next line |
| a tab before the value | `api_key:`, a tab, the key | `ScannerError` | message, reason, traceback |
| a flow sequence left open | `roles: [sk-live-SECRET1234567890` | `ParserError` | message, reason, traceback |
| a duplicate anchor | `api_key: &a`, the key — then `model: &a m` | `ComposerError` | message, reason, traceback |
| an unknown tag | `api_key: !!nope`, the key | `ConstructorError` | message, reason, traceback |

On the third path the message names the path only; its reason and traceback carry the key. `load_all_config` refuses through the first place (`loader.py:316`) with the key in all three.

**The real startup** (`startup/probe_startup_yaml.py`, `probe_startup_pre.log`; the complete outputs `out-before/startup-1.txt`, `startup-2.txt`, `startup-3.txt`): the real `create_app()` driven by uvicorn's `Config` and `LifespanOn` in the default `auto` mode, from a scratch working directory. For the first two shapes the startup output carries the key — in the cause, 「yaml.scanner.ScannerError: while scanning a quoted scalar /   in "<unicode string>", line 5, column 16: /           api_key: "sk-live-SECRET1234567890 / …」 — and again in the refusal's own line of the traceback; and the wizard's back-fill report carries it: 「既有 config.yaml 无法解析：配置解析失败（…/config.yaml）: while scanning a quoted scalar /   in "<unicode string>", line 5, column 16: /           api_key: "sk-live-SECRET1234567890 / …」. For bad indentation neither does. The output counts 150 lines after its first `ERROR:` for the first shape and 131 for each of the others.

**What the fix must produce for the seven** (`probe_oracle.py`, `oracle.log`; for the last two shapes `probe_oracle_names.py`, `oracle_names.log`): pyyaml's own text with the two lines after each location line removed — found without any code of ours; for the last two shapes also without the name the phrase carries (the next table).

| Shape | The text |
|---|---|
| an unterminated quote | 「while scanning a quoted scalar /   in "<unicode string>", line 5, column 16: / found unexpected end of stream /   in "<unicode string>", line 6, column 1:」 |
| a mapping value on a scalar | 「mapping values are not allowed here /   in "<unicode string>", line 5, column 40:」 |
| bad indentation | 「mapping values are not allowed here /   in "<unicode string>", line 6, column 14:」 |
| a tab before the value | 「while scanning for the next token / found character '\t' that cannot start any token /   in "<unicode string>", line 5, column 15:」 |
| a flow sequence left open | 「while parsing a flow sequence /   in "<unicode string>", line 5, column 14: / expected ',' or ']', but got '<stream end>' /   in "<unicode string>", line 6, column 1:」 |
| a duplicate anchor | 「found duplicate anchor; first occurrence /   in "<unicode string>", line 5, column 16: / second occurrence /   in "<unicode string>", line 6, column 14:」 |
| an unknown tag | 「could not determine a constructor for the tag /   in "<unicode string>", line 5, column 16:」 |

In these texts the key appears in none of the seven; in pyyaml's own text, in six.

**Five phrases that name a token of the file** — found while the first delivery was verified. pyyaml builds five of its phrases around a token it read from the file. With the key typed as that token, the first delivery, which removes the snippet only, still put it into the message, the reason and the traceback — all five shapes, measured on `5d9c1eb` through the wrapper (`probe_names.py`, `probe_names_5d9c1eb.log`):

| The shape (the line after the head) | Where pyyaml builds the phrase | The phrase, as pyyaml writes it |
|---|---|---|
| `api_key: *`, the key — an undefined alias | `yaml/composer.py:68` | 「found undefined alias 'sk-live-SECRET1234567890'」 |
| `api_key: &`, the key, ` x` — then `model: &`, the key, ` m` — a duplicate anchor | `yaml/composer.py:75` | 「found duplicate anchor 'sk-live-SECRET1234567890'; first occurrence」 |
| `api_key: !!`, the key, ` x` — a tag no constructor knows | `yaml/constructor.py:428` | 「could not determine a constructor for the tag 'tag:yaml.org,2002:sk-live-SECRET1234567890'」 |
| two `%TAG !`, the key, `! …` lines — a duplicate tag handle | `yaml/parser.py:236` | 「duplicate tag handle '!sk-live-SECRET1234567890!'」 |
| `api_key: !`, the key, `!x` — an undefined tag handle | `yaml/parser.py:306` | 「found undefined tag handle '!sk-live-SECRET1234567890!'」 |

A sixth candidate is out of reach: 「expected the empty value, but found …」 belongs to `FullConstructor` (`yaml/constructor.py:482`), which `yaml.safe_load` never uses.

What the fix must produce for them (`probe_oracle_names.py`, `oracle_names.log`) — pyyaml's text without the snippet lines and without the quoted token:

| Shape | The text |
|---|---|
| an undefined alias | 「found undefined alias /   in "<unicode string>", line 5, column 16:」 |
| a duplicate anchor | 「found duplicate anchor; first occurrence /   in "<unicode string>", line 5, column 16: / second occurrence /   in "<unicode string>", line 6, column 14:」 |
| a tag no constructor knows | 「could not determine a constructor for the tag /   in "<unicode string>", line 5, column 16:」 |
| a duplicate tag handle | 「duplicate tag handle /   in "<unicode string>", line 2, column 1:」 |
| an undefined tag handle | 「while parsing a node / found undefined tag handle /   in "<unicode string>", line 5, column 16:」 |

**Exceptions that are not YAML errors** (`probe_tags.py`, `probe_tags.log`). The safe loader does not always fail with a `YAMLError`. With the key behind a tag it lets other exceptions out, and their text is built from the key:

| The line after the head | What escapes `yaml.safe_load` | Its text |
|---|---|---|
| `api_key: !!bool`, the key | `KeyError` | `'sk-live-secret1234567890'` |
| `api_key: !!int`, the key | `ValueError` | `invalid literal for int() with base 10: 'sk-live-SECRET1234567890'` |
| `api_key: !!float`, the key | `ValueError` | `could not convert string to float: 'sk-live-secret1234567890'` |
| `api_key: !!timestamp`, the key | `AttributeError` | `'NoneType' object has no attribute 'groupdict'` — no key |

Thirteen tags were tried (`binary`, `bool`, `int`, `float`, `timestamp`, `seq`, `map`, `set`, `omap`, `pairs`, `str`, `null` and one unknown). The other nine either are accepted (`str`, `null`) or fail with a marked `YAMLError`, which the rule above handles. So a place that parses cannot go by the exception's class: whatever `yaml.safe_load` raises is the parser's failure.

**A sentence that is no longer true.** `config/wizard_limits.py:365` says the wrapper's message 「携带原始异常全文」; since slice 21 the message ends with the formatted reason (`loader.py:181-184`).

**What exists already.** `test_config_loader.py:190-195` asserts the code only; `test_config_wizard.py:2293-2305` asserts not ok, not written and the bytes unchanged. No test pinned the text or the cause of a YAML error.

## 2. Design

**`config/validation_reason.py`** — the module that already says how a pydantic error is reported — gains four public pure functions:

- `format_yaml_error(exc: MarkedYAMLError) -> str`: the lines pyyaml's `__str__` writes, built from the error's fields — the context; the place of the context mark, when pyyaml would write it (when there is no problem, or no problem mark, or the two marks differ in name, line or column); the problem; the place of the problem mark; the note. A mark's place is written as pyyaml writes it, from `name`, `line` and `column`; `get_snippet()` is never called, so the buffer is never read. And a phrase that names a token of the file is written without it: the five phrases of §1 keep their fixed words and lose the quoted token — 「found undefined alias」, 「found duplicate anchor; first occurrence」, 「could not determine a constructor for the tag」, 「duplicate tag handle」, 「found undefined tag handle」. Every other phrase is passed through as it is. The five openers are pyyaml 6.0.3's (`yaml/composer.py:68`, `:75`, `yaml/constructor.py:428`, `yaml/parser.py:236`, `:306`); when pyyaml is upgraded, its sources are to be scanned again for a phrase that embeds a token, as §1 did — the list is closed, and no test goes red on a sixth.
- `yaml_failure_reason(exc: Exception) -> str`: the rule for anything `yaml.safe_load` raised — `format_yaml_error(exc)` for a `MarkedYAMLError`; `str(exc)` for any other `YAMLError` (a `ReaderError` writes a codec or a character code and a position; no line); for every other class 「YAML 解析器抛出 」 followed by the class's name, and never its text. A refusal made with it is always raised `from None`.
- `rejection_reason(exc: Exception) -> str`: the text the loader's wrapper puts in its message and its reason — `format_validation_reason(exc, 2000)` for a pydantic `ValidationError` (the bound the wrapper has), `str(exc)` for anything else.
- `rejection_cause(exc: Exception) -> Exception | None`: what the wrapper's refusal is raised from — `None` for a `ValidationError`, the exception itself for anything else.

The module docstring and `__all__` name them. Four red-probe entries are in `backend/red_manifest.toml`, one per symbol.

**The three places that parse.** Each wraps `yaml.safe_load` on its own, so that only what the parser raised falls under the parser's rule:

- `config/loader.py`, `parse_config_text`: a dedicated `_raise_yaml_invalid(source, exc)` raises the wrapper's message (`配置解析失败（{source}）: {reason}`) with `details={"source": …, "reason": yaml_failure_reason(exc)}`, `from None`.
- `config/search_registry.py`, `load_search_config`, and `config/section_admin.py`, `_read_raw_yaml_blocking`: they read the file first — a failure to read keeps its text and its cause, as before — then parse, and raise the site's own message with `yaml_failure_reason(exc)`, `from None`.

The message prefixes and the `details` keys of the three stay. The wrapper `_raise_config_invalid` keeps its seven other call sites — none of them parses YAML — with `rejection_reason(exc)` and `from rejection_cause(exc)`; its docstring now says that a failure of the YAML parser is reported by the parse site, by its place and problem, and brings no cause.

**Not changed:** the wrapper's behaviour at its seven call sites; slice 21's cases H1 and L1–L4; the wizard's rendering; every message prefix; what a failure to read the file reports.

**Documented.** `docs/backend/config.md:37` gains one sentence: a YAML syntax error is reported by its place and the parser's problem, never by the line and never by a name the parser read from the file; whatever else the parser raises is reported by its class's name only — the message, the reason and the traceback agree, and nothing the parser raised is kept as a cause. And the sentence of `wizard_limits.py:365` says what is true: the wrapper's message ends with the same reason text.

**What remains.** A phrase still names one character of the file where pyyaml does — the tab of shape D. A character is not a value, and it is what tells the operator what to fix.

## 3. Whitelist

- `backend/src/packages/harness/config/validation_reason.py`
- `backend/src/packages/harness/config/loader.py` — `parse_config_text`, a new private `_raise_yaml_invalid`, `_raise_config_invalid` and the import of the rule
- `backend/src/packages/harness/config/search_registry.py` — `load_search_config` (`:149-156` on `f68abd9`)
- `backend/src/packages/harness/config/section_admin.py` — `_read_raw_yaml_blocking` (`:118-125` on `f68abd9`)
- `backend/src/packages/harness/config/wizard_limits.py` — the docstring of `_describe_rejection` (`:365`) only
- `backend/red_manifest.toml`
- `backend/src/tests/unit/test_config_validation_reason.py`, `test_config_loader.py`, `test_search_registry_admin.py`, `test_config_section_admin.py`, `test_config_wizard.py`
- `docs/backend/config.md`
- `scripts/.assertion_baseline.json` — re-counted once, by the main agent

Nothing under `packages/harness/chat/` changes; no file under `frontend/` changes.

## 4. Cases, matrix, gates

**Cases** (the names are for the matrix; the key is `sk-live-SECRET1234567890`):

| Case | Through | Expected |
|---|---|---|
| Y0 | `format_yaml_error` on the seven shapes | the text of §1's first table, line for line |
| Y1 | `rejection_reason` and `rejection_cause` on a `ValidationError`, a plain `YAMLError`, a `ValueError` and an `OSError` | the rule of §2, each row |
| Y2 | `load_config_yaml(config_dir=tmp_path)`, an unterminated quote on the line of the key | `message` ends with the text of §1; `details["reason"]` is that text; neither carries the key nor `api_key`; `__cause__ is None`; `traceback.format_exception(exc)` carries neither the key nor `api_key` |
| Y3 | `parse_config_text`, a mapping value on a scalar | the same, with the one-mark text of §1 |
| Y4 | `_read_raw_yaml_blocking` on the file | `message` names the path only; `details["path"]`; `details["reason"]` is the text of §1; no key; `__cause__ is None`; the traceback carries no key |
| Y5 | `load_search_config(config_dir=…)` on the file | `message` is 「config.yaml 解析失败（搜索段加载）: 」 followed by the text of §1; `details["source"]`, `details["reason"]`; no key; `__cause__ is None`; the traceback carries no key |
| Y6 | `back_fill_model_limits` on the file | not ok, not written, the bytes unchanged (as today); the message carries `line 5, column 16` and neither the key nor `api_key` |
| Y7 | `format_yaml_error` on the five shapes of §1's second table; and `parse_config_text` with the undefined alias | the text of that table, line for line; through the wrapper neither the message, the reason nor the traceback carries the key nor `api_key`, and `__cause__ is None` |
| Y8 | `!!bool`, `!!int` and `!!float` with the key, through `parse_config_text`, `load_search_config` and `_read_raw_yaml_blocking` | the reason is 「YAML 解析器抛出 」 with the class's name (`KeyError`, `ValueError`, `ValueError`); the message, the reason and the traceback carry the key in no case, upper or lower, nor `api_key`; `__cause__ is None` |
| Y9 | a file that is not UTF-8, through `load_search_config` and `_read_raw_yaml_blocking` | the site's own message; `details["reason"]` is `str(exc.__cause__)`; `__cause__` is a `UnicodeDecodeError` — the read step keeps its text and its cause |
| Y10 | `yaml_failure_reason` on a `ScannerError`, a `ReaderError`, a plain `YAMLError` and a `KeyError` | the rule of §2, each row |

Slice 21's H1 and L1–L4 stay as they are and stay green.

**Matrix** — run on `26014a5`: thirteen mutations, each in a sandbox copy of the committed tree; each had to turn the named cases red, and nothing else, for the reason named. A case that spans several tests names the test that went red (Y7 is two tests, Y8 three, Y9 two); the last column counts the tests and the instances that went red.

| Row | Mutation | Went red | Why | Red |
|---|---|---|---|---|
| 1 | `yaml_failure_reason` reports a marked error with `str(exc)` | Y2, Y3, Y4, Y5, Y6, Y7 (through the wrapper), Y10 | the line is back in the text | 7 |
| 2 | `yaml_failure_reason` reports every exception with `str(exc)` | Y8 (three tests, nine instances), Y10 | a foreign exception's text is back | 10 |
| 3 | `format_yaml_error` writes no place | Y0 (seven), Y2, Y3, Y4, Y5, Y6, Y7 (both tests) | the location is gone | 18 |
| 4 | `format_yaml_error` skips the context mark | Y0 (its three shapes with two places), Y7 (its anchor shape), Y2, Y4, Y5, Y6 | the first place is gone; Y3 and Y7's alias shape have one place and stay green | 8 |
| 5 | a phrase is passed through with the name it carries | Y0 (`duplicate-anchor`, `unknown-tag`), Y7 (both tests) | the name is back in the text | 8 |
| 6 | the loader's parse site keeps the cause | Y2, Y3, Y7 (through the wrapper), Y8 (the loader's test) | the cause and its traceback are back | 6 |
| 7 | `load_search_config` keeps the cause at its parse step | Y5, Y8 (the search test) | the same | 4 |
| 8 | `_read_raw_yaml_blocking` keeps the cause at its parse step | Y4, Y8 (the raw reader's test) | the same | 4 |
| 9 | `load_search_config` reads and parses in one `try` again, with `str(exc)` | Y5, Y8 (the search test) | the parser's rule is gone | 4 |
| 10 | `_read_raw_yaml_blocking` reads and parses in one `try` again, with `str(exc)` | Y4, Y8 (the raw reader's test) | the same | 4 |
| 11 | at `load_search_config` a failure to read falls under the parser's rule | Y9 (the search test) | a read error is reported as the parser's | 1 |
| 12 | at `_read_raw_yaml_blocking` a failure to read falls under the parser's rule | Y9 (the raw reader's test) | the same | 1 |
| 13 | `rejection_cause` returns `None` for every exception | slice 21's L2 (`test_load_extensions_config_non_mapping_keeps_the_plain_text`), Y1, Y9 (both tests) | a regression guard | 4 |

Thirteen rows, none mismatched. Two of them say more than this book first wrote: row 4 also turns Y4, Y5 and Y7's anchor shape red, and row 13 also Y1 — the measurement corrected the book.

**Gates**: the five files' tests; the full suite; `lint`; `typecheck`; `comment-gates`; `red-probe-gate`; `docs-truth`; `doc-counts`; `coverage-gates`; the root `gates` (the sync-test ratchet among them: every new test is `async def`); the prose pin (71); the assertion baseline re-counted.

## 5. Not in this slice

- **One character.** pyyaml names one character of the file in a phrase (the tab); kept.
- **A fourth place that wraps with `str(exc)`.** `config/section_admin.py:446-465` on `f68abd9`, the refusal raised when the hot rebuild after a persist fails: it writes `str(exc)` into `details["reason"]`, keeps the cause, and logs the original exception with its traceback before it raises. A failure of the YAML parser reaches it only if the file changes on disk between the application's write and its re-read — the file it re-reads is the one the application has just rendered (`_render_file_text`, `:362-376`). Left as it is. What reaches it in practice is a pydantic error: the family of slice 20's table, where a key can arrive only through a URL with credentials (T59).
- **The loader's wrapper at its pydantic sites** keeps the text of any exception that is not a `ValidationError`. No way for a key to arrive that way was found: an AST scan of the 39 validators under `config/` (`scan_validators.py`, `scan_validators.log`) shows they raise `ValueError` only — pydantic turns each into a `ValidationError` — and the only subscripts on a plain name are string slices and two lookups keyed by `kind`, a `Literal` (`config/models.py:2157`) whose values are both in the tables.
- **Other YAML readers**, which do not read the operator's `config.yaml`: `persona/trait_library.py:668-671` puts pyyaml's text into a `ValueError` for the official preset library; `config/wizard_parsers.py:155-156` lets a `YAMLError` of the template escape uncaught. Recorded.
- **T59**, a URL with credentials: waits for the user's decision.

## 6. Record of the work and the review rounds

**First delivery** (one implementer, 13 minutes; verified and committed by the main agent as `5d9c1eb`). Delivered as this book first asked: the three functions, the three places, the wizard docstring, three red-probe entries, one sentence of documentation and cases Y0–Y6. What the main agent changed before committing: the docstring of Y1 counted four kinds of exception where five are exercised; three of the new tests were plain `def` and tripped the sync-test ratchet, which asks for `async def` — all three are `async def` now.

Verified on `5d9c1eb`: the five files 283 passed; the full suite 4351 (4338 before); coverage 24 groups, each ≥ 80%; `lint`, `typecheck`, `comment-gates`, `red-probe-gate`, `docs-truth`, `doc-counts`, the prose pin (71) and the root `gates` all exit 0; the three red probes went red on assertions (7, 2 and 2 failed, none an import error); the assertion baseline re-counted to 11875 / 891.

Measured after it: of the seven shapes on the three paths, with `load_all_config`, none of the 22 refusals carries the key in its message, its reason or its traceback, and none keeps a cause (`probe_post.log`; every refusal's complete traceback under `out-after/`). The real startup carries the key nowhere (`probe_startup_post.log`; the complete outputs `out-after/startup-1.txt`, `startup-2.txt`, `startup-3.txt`), counts 68 lines after its first `ERROR:` for the first shape and 66 for each of the others, and the wizard's report gives the place and the problem.

**Found while verifying.** The first delivery had closed the line, not the value: five phrases of the parser still named a token of the file, and with the key behind `!!bool`, `!!int` or `!!float` the parser's own `KeyError` or `ValueError` went through the rule 「any other exception keeps its text」 (§1). Both are closed in this slice rather than left as observations: the phrases are five and fixed, a place that parses can take one rule for everything the parser raises, and a measured way by which a key reaches the report is not a limit to live with. The design of §2 was extended before the first review round.

**Second delivery** (a second implementer — the first one's session could not be resumed; 8 minutes; verified and committed by the main agent as `26014a5`). Delivered as §2 asks: the five phrases without their names; `yaml_failure_reason`; the three parse sites under the parser's rule, the two that read a file reading first and parsing after; the wrapper's two functions without their YAML branch; a fourth red-probe entry; the sentence of `docs/backend/config.md`; cases Y7–Y10, and the two texts of Y0 changed. Where the brief and the book differed it followed the book and said so (the raw reader's message is its prefix and the path, not the reason). What the main agent changed before committing: three docstrings said more than the code guarantees — that every foreign exception's text is built from the value it read, that the reason never carries anything of the file (a character is still named), and that only four kinds of exception reach the wrapper (one of its call sites is a catch-all).

Verified on `26014a5`: the five files 301 passed; the full suite 4369 (4351 after the first delivery, 4338 before the slice); coverage 24 groups, each ≥ 80%; `lint`, `typecheck`, `comment-gates`, `red-probe-gate`, `docs-truth`, `doc-counts`, the prose pin (71), the sync-test ratchet (0) and the root `gates` all exit 0; the four red probes went red on assertions (`format_yaml_error` 7, `rejection_reason` 1, `rejection_cause` 1, `yaml_failure_reason` 1 through Y10 and 3 through Y8; none an import error); the assertion baseline re-counted to 11929 / 897.

Measured after it:

- The parser's own exceptions — `!!bool`, `!!int`, `!!float` on the three paths, nine refusals: each reason is the class's name and nothing more, each cause is `None`, and no message, reason or traceback carries the key, upper or lower, nor `api_key` (`probe_foreign.py`, `probe_foreign_post.log`).
- A file that is not UTF-8, on the two sites that read it: the cause is a `UnicodeDecodeError` and the reason is its text — as before the slice.
- The five shapes that name a token: none of the five refusals carries the key in its message, its reason or its traceback (`probe_names_post2.log`).
- The seven shapes on the three paths, with `load_all_config`: 22 refusals, none carrying the key, none keeping a cause (`probe_post2.log`; every refusal's complete traceback under `out-after2/`).
- The real startup: the three complete outputs under `out-after2/` (`startup-1.txt`, `startup-2.txt`, `startup-3.txt`) carry the key nowhere, count 68, 66 and 66 lines after the first `ERROR:`, and the wizard's report gives the place and the problem (`probe_startup_post2.log`).

**The matrix** (§4) was run after the row definitions were corrected: three test names in the main agent's first row definitions carried two letters more than the tests do, and a parametrised case has to be named with its count and its instances before the executor accepts its failures. With that right: thirteen rows, none mismatched, the real tree untouched.

**Review round 1 — PASS (tree `06b46a2`; P3 ×3; 5 minutes).** The reviewer checked the twelve items of its list — the scope, the four functions against §2, the three parse sites against `f68abd9`, the wrapper, the docstrings, the cases, the five files' tests (301), two measurements reproduced in memory, the matrix, the numbers of this section against the logs, the sentence of the documentation, the claims of §5, and the book once over — and found no claim the tree does not support. Its three P3:

1. **The de-naming rests on pyyaml's wording.** The five openers were checked against 6.0.3; a later pyyaml that adds a sixth phrase embedding a token would pass the name through, and no test goes red on it. *Answered in §2*: the openers are named with their lines, and an upgrade of pyyaml is to be followed by the scan §1 made.
2. **The matrix's column.** Nothing to change.
3. **A literal in three asserts.** The Y8 tests write the seam between the wrapper's prefix and the reason as a literal inside the assert, where everything around it is held in constants — a wording change of that seam would turn three files red for a reason of prose. Left as it is: after a passing round the tree changes only by this record. Noted for the ledger.

The report is kept verbatim in `.omo/handoff/t60/oracle-round-1.md`.

**Passing round.** The first, on `06b46a2`; the code it covers is at `26014a5`. After it the tree changes only by this record and — once the pull request is open — by the slice's record in the ledger.
