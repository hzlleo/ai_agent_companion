# T60 — a mis-typed line of config.yaml must not reach the report

Slice 22. Ledger item T60 (P3), found during the research of slice 21. Branch `fix/yaml-error-line-echo-t60`, off `main` `f227073`; the tree this book was measured on is `f68abd9`. No decision of the user is needed: the fix follows the rule slice 21 set — a refusal states where and what went wrong, never the value.

In this book 「 / 」 inside a quote stands for a line break and 「…」 for an elision.

## 0. Summary

1. **The defect.** When `config.yaml` has a YAML syntax error, the refusal quotes pyyaml's own text, and that text includes the line around the error. Three places build such a refusal, and each keeps the parser error as its cause — so the line reaches the terminal a second time, in the traceback a server prints when the startup fails.
2. **Measured.** Seven ways to mis-type a line that carries a key; on each of the three paths six of them put the key into the message, the reason and the traceback. With the real startup (`create_app()` through uvicorn's own `LifespanOn`) the key is on the terminal, and the wizard's back-fill report repeats the line.
3. **The fix.** One function renders a YAML parser error from the error's own fields — the parser's phrases and the place of each mark — and never the text. One rule decides what a refusal keeps as its cause: a validation error and a YAML parser error bring nothing; every other exception keeps its text and stays as the cause. The three places use the two.
4. **Left as it is, stated.** A token the parser reads as a *name* — an anchor, a tag, an alias — is still named by the parser's phrase; that takes `&`, `!!` or `*` typed before the key. Recorded in §5.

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

**The real startup** (`startup/probe_startup_yaml.py`, `probe_startup_pre.log`; the complete outputs `out-before/startup-1.txt`, `startup-2.txt`, `startup-3.txt`): the real `create_app()` driven by uvicorn's `Config` and `LifespanOn` in the default `auto` mode, from a scratch working directory. For the first two shapes the startup output carries the key — in the cause, 「yaml.scanner.ScannerError: while scanning a quoted scalar /   in "<unicode string>", line 5, column 16: /           api_key: "sk-live-SECRET1234567890 / …」 — and again in the refusal's own line of the traceback; and the wizard's back-fill report carries it: 「既有 config.yaml 无法解析：配置解析失败（…/config.yaml）: while scanning a quoted scalar /   in "<unicode string>", line 5, column 16: /           api_key: "sk-live-SECRET1234567890 / …」. For bad indentation neither does.

**What the fix must produce** (`probe_oracle.py`, `oracle.log`): pyyaml's own text with the two lines after each location line removed — found without any code of ours:

| Shape | The text |
|---|---|
| an unterminated quote | 「while scanning a quoted scalar /   in "<unicode string>", line 5, column 16: / found unexpected end of stream /   in "<unicode string>", line 6, column 1:」 |
| a mapping value on a scalar | 「mapping values are not allowed here /   in "<unicode string>", line 5, column 40:」 |
| bad indentation | 「mapping values are not allowed here /   in "<unicode string>", line 6, column 14:」 |
| a tab before the value | 「while scanning for the next token / found character '\t' that cannot start any token /   in "<unicode string>", line 5, column 15:」 |
| a flow sequence left open | 「while parsing a flow sequence /   in "<unicode string>", line 5, column 14: / expected ',' or ']', but got '<stream end>' /   in "<unicode string>", line 6, column 1:」 |
| a duplicate anchor | 「found duplicate anchor 'a'; first occurrence /   in "<unicode string>", line 5, column 16: / second occurrence /   in "<unicode string>", line 6, column 14:」 |
| an unknown tag | 「could not determine a constructor for the tag 'tag:yaml.org,2002:nope' /   in "<unicode string>", line 5, column 16:」 |

In these texts the key appears in none of the seven; in pyyaml's own text, in six.

**A sentence that is no longer true.** `config/wizard_limits.py:365` says the wrapper's message 「携带原始异常全文」; since slice 21 the message ends with the formatted reason (`loader.py:181-184`).

**What exists already.** `test_config_loader.py:190-195` asserts the code only; `test_config_wizard.py:2293-2305` asserts not ok, not written and the bytes unchanged. No test pins the text or the cause of a YAML error.

## 2. Design

**`config/validation_reason.py`** — the module that already says how a pydantic error is reported — gains three public pure functions:

- `format_yaml_error(exc: MarkedYAMLError) -> str`: the lines pyyaml's `__str__` writes, built from the error's fields — the context; the place of the context mark, when pyyaml would write it (when there is no problem, or no problem mark, or the two marks differ in name, line or column); the problem; the place of the problem mark; the note. A mark's place is written as pyyaml writes it, from `name`, `line` and `column`; `get_snippet()` is never called, so the buffer is never read.
- `rejection_reason(exc: Exception) -> str`: the text a refusal puts in its message and its reason — `format_validation_reason(exc, 2000)` for a pydantic `ValidationError` (the bound the wrapper has), `format_yaml_error(exc)` for a `MarkedYAMLError`, `str(exc)` for anything else.
- `rejection_cause(exc: Exception) -> Exception | None`: what the refusal is raised from — `None` for a `ValidationError` or a `MarkedYAMLError` (their own text repeats what they were reading), the exception itself for anything else.

The module docstring and `__all__` name them. Three red-probe entries are added to `backend/red_manifest.toml`, one per symbol.

**The three places** each raise with `rejection_reason(exc)` and `from rejection_cause(exc)`; their message prefixes and `details` keys stay. The wrapper's docstring is rewritten — it now says that a YAML syntax error carries the line and keeps its cause.

**Not changed:** the behaviour of the wrapper at its seven call sites that never see a YAML parser error; slice 21's cases H1 and L1–L4; the wizard's rendering; a `ReaderError` and a plain `YAMLError` (their text carries no line; they keep it, and their cause); every message prefix.

**Documented.** `docs/backend/config.md:37` gains one sentence: a YAML syntax error is reported by its place and the parser's problem, never by the line — the message, the reason and the traceback agree, and the parser error is not kept as a cause. And the sentence of `wizard_limits.py:365` says what is true: the wrapper's message ends with the same reason text.

**A limit, stated.** The parser's phrases are passed through as they are. When a token of the file is read as a name, the phrase names it — measured (`probe_phrases.py`, `probe_phrases.log`): a key typed as an anchor gives 「found duplicate anchor 'sk-live-SECRET1234567890'; first occurrence」, as a tag 「could not determine a constructor for the tag 'tag:yaml.org,2002:sk-live-SECRET1234567890'」, as an undefined alias 「found undefined alias 'sk-live-SECRET1234567890'」. A phrase also names one character (the tab). These are names by the parser's grammar, as the header name of slice 21 was; they are not the line. Out of this slice (§5).

## 3. Whitelist

- `backend/src/packages/harness/config/validation_reason.py`
- `backend/src/packages/harness/config/loader.py` — `_raise_config_invalid` and its import of the rule
- `backend/src/packages/harness/config/search_registry.py` — `load_search_config` (`:149-156`)
- `backend/src/packages/harness/config/section_admin.py` — `_read_raw_yaml_blocking` (`:118-125`)
- `backend/src/packages/harness/config/wizard_limits.py` — the docstring of `_describe_rejection` (`:365`) only
- `backend/red_manifest.toml`
- `backend/src/tests/unit/test_config_validation_reason.py`, `test_config_loader.py`, `test_search_registry_admin.py`, `test_config_section_admin.py`, `test_config_wizard.py`
- `docs/backend/config.md`

Nothing under `packages/harness/chat/` changes; no file under `frontend/` changes.

## 4. Cases, matrix, gates

**Cases** (new; the names are for the matrix):

| Case | Through | Expected |
|---|---|---|
| Y0 | `format_yaml_error` on the seven shapes | the text of §1's table, line for line |
| Y1 | `rejection_reason` and `rejection_cause` on a `ValidationError`, a `ScannerError`, a plain `YAMLError`, a `ValueError` and an `OSError` | the rule of §2, each row |
| Y2 | `load_config_yaml(config_dir=tmp_path)`, an unterminated quote on the line of the key | `message` ends with the text of §1; `details["reason"]` is that text; neither carries the key nor `api_key`; `__cause__ is None`; `traceback.format_exception(exc)` carries neither the key nor `api_key` |
| Y3 | `parse_config_text`, a mapping value on a scalar | the same, with the one-mark text of §1 |
| Y4 | `_read_raw_yaml_blocking` on the file | `message` names the path only; `details["path"]`; `details["reason"]` is the text of §1; no key; `__cause__ is None`; the traceback carries no key |
| Y5 | `load_search_config(config_dir=…)` on the file | `message` is 「config.yaml 解析失败（搜索段加载）: 」 followed by the text of §1; `details["source"]`, `details["reason"]`; no key; `__cause__ is None`; the traceback carries no key |
| Y6 | `back_fill_model_limits` on the file | not ok, not written, the bytes unchanged (as today); the message carries `line 5, column 16` and neither the key nor `api_key` |

Slice 21's H1 and L1–L4 stay as they are and stay green.

**Matrix** — each mutation must turn the named cases red, for the reason named:

| Row | Mutation | Must go red | Why |
|---|---|---|---|
| 1 | `rejection_reason` reports a marked error with `str(exc)` | Y1, Y2, Y3, Y4, Y5, Y6 (Y0 stays green) | the line is back in the text |
| 2 | `rejection_cause` keeps a marked error | Y1, Y2, Y3, Y4, Y5 | the cause and its traceback are back |
| 3 | `format_yaml_error` writes no place | Y0, Y2, Y3, Y4, Y5, Y6 | the location is gone |
| 4 | `format_yaml_error` skips the context mark | Y0 (the shapes with a context mark), Y2, Y6 | the first place is gone; Y3 has one mark and stays green |
| 5 | `load_search_config` raises with `str(exc)` and `from exc` again | Y5 | — |
| 6 | `_read_raw_yaml_blocking` raises with `str(exc)` and `from exc` again | Y4 | — |
| 7 | `rejection_cause` returns `None` for every exception | slice 21's L2, `test_load_extensions_config_non_mapping_keeps_the_plain_text` | a regression guard |

**Gates**: the five files' tests; the full suite; `lint`; `typecheck`; `comment-gates`; `red-probe-gate`; `docs-truth`; `doc-counts`; `coverage-gates`; the root `gates`; the prose pin (71); the assertion baseline re-counted.

## 5. Not in this slice

- **A name the parser reads** (§2): an anchor, a tag or an alias typed where the key should be. Recorded as an observation.
- **Other YAML readers**, which do not read the operator's `config.yaml`: `persona/trait_library.py:668-671` puts pyyaml's text into a `ValueError` for the official preset library; `config/wizard_parsers.py:155-156` lets a `YAMLError` of the template escape uncaught. Recorded.
- **T59**, a URL with credentials: waits for the user's decision.

## 6. Record of the work and the review rounds

**First delivery.** Pending.

**Next:** the first review round, on the tree that carries the change and this book.
