# 债项 T38：网关 `stream_by_role` 返回标注收紧——任务书

**状态。** Delivered on `3b704e1`——三处标注收紧、包装无条件关闭、十五个替身镜像、两条用例；矩阵六行第一跑全部一致；两轮评审各判过一次 FAIL（两条 + 两条），全部改正；三轮评审 PASS（它的一条 P3 放行前改掉）。修前实测于 `7df8deb`（`/tmp/opencode/t38-probe/probe_pre.log`），钉点由一次调研取齐（`.omo/handoff/t38/inquiry.md`，报告从第 103 行起），设计由一次架构咨询定下（`.omo/handoff/t38/design.md`，报告在其第一行起、共 80 行），本书引用的每一行在入册前由核对脚本对树核过。

**一片一句话。** 用户拍板（`docs/LEDGER.md:285`；债表行 `docs/LEDGER.md:5028`）：网关 `stream_by_role` 的返回标注收紧为 `AsyncGenerator`，去掉生产代码里的运行期 `inspect.isasyncgen`（由编译器把关）；动网关与客户端契约面及其测试替身。

## 1. 修前实测（`7df8deb`）

**1.1 三处宽化的标注。** `stream_by_role`（`backend/src/packages/harness/llm/gateway.py:341` 起）的返回标注是 `AsyncIterator[ChatStreamChunkModel]`（`:351`），而函数体只有一条路径、全是 yield（`:383-394`）——恒为异步生成器，文档串自己也这么写（`:352`）。其下游同形：`_stream_for_entry`（`:976`，yield 在 `:1026`）与 HTTP 客户端的 `stream`（`backend/src/packages/harness/llm/client.py:495` 起，标注在 `:499`，yield 在 `:542`）。两个模块都没导入 `AsyncGenerator`（`gateway.py:70`、`client.py:54`）。没有协议声明 `stream_by_role`——`ChatService` 收的是具体的 `LlmGateway`（`backend/src/packages/harness/chat/service.py:1148`）。往上的链全是宽化的 `AsyncIterator[str]`：`_stream_with_gate`（`service.py:1902` 起，标注 `:1909`）、`stream_reply`（`:1595` 起，标注 `:1601`）、实时语音会话的 `stream_turn`（`backend/src/packages/harness/voice/realtime_session.py:227`）与它的协议（`backend/src/packages/harness/voice/realtime_models.py:807` 起，`:810`）；只有 `_stream_visible_text`（`service.py:1846` 起）已经收紧为 `AsyncGenerator[str, None]`（`:1853`）——因为首段门要对它调 `aclose()`。

**1.2 生产代码里唯一的运行期形状检查。** `_stream_visible_text` 的 `finally`（`service.py:1894` 起）：注释（`:1895-1898`）解释网关的注解是宽化的、运行时对象是异步生成器，然后 `if inspect.isasyncgen(stream): await stream.aclose()`（`:1899-1900`；`import inspect` 在 `:313`）。非生成器迭代器让 `isasyncgen` 为假——不关、不报，静默跳过；裸迭代器也没有终结钩子，就被直接丢掉。仓库里再没有第二处按流的运行期形状决定关不关的地方。

**修前探针**（`/tmp/opencode/t38-probe/probe_pre.py`，从 `backend/` 以 `pixi run python` 跑；`--fixed` 即修后读法）：用 `object.__new__(ChatService)` 只挂上网关，直接驱动真实的 `_stream_visible_text`——消费者取一块就关掉包装（首段门对违规开场的早停）。四条检查全中（`RESULT PASS | reading the defect`）：标注解析为 `AsyncIterator[ChatStreamChunkModel]`、包装里有 `isasyncgen`、生成器流被早停时关闭（`closed=True`）、**非生成器迭代器被早停时不关闭（`closed=False`，已拉一块）**。

**1.3 测试替身与用例。** 十八个测试文件定义了 `stream_by_role` 替身（主 Agent 用 AST 量的）：十一个标注 `AsyncIterator[ChatStreamChunkModel]`——`test_chat_cli.py:68`、`test_chat_cli_voice.py:60`、`test_chat_compliance.py:112`、`test_chat_emotion.py:74`、`test_chat_intimate_channel.py:128`、`test_chat_persistence.py:99`、`test_chat_relationship.py:175`、`test_chat_service.py:201`、`test_chat_stream_gate.py:99`、`test_intent_shortcut_wiring.py:125`、`test_prompt_injection_red_team.py:214`；四个标注 `AsyncIterator[Any]`——`test_chat_core_memory.py:89`、`test_chat_directives.py:62`、`test_chat_facts.py:59`、`test_chat_skills.py:64`；三个标注 `Any`——`test_app_realtime_voice.py:122`、`test_memory_episode_sink.py:72`、`test_realtime_session.py:838`（路径前缀都是 `backend/src/tests/unit/`）。全是 `async def … yield` 的异步生成器函数，没有一个用自定义 `__aiter__` 类实现流。门测试文件 `backend/src/tests/unit/test_chat_stream_gate.py` 的 `GateScriptedGateway`（`:64` 起）记录每次调用的拉取数、关闭标记与调用 / 关闭事件的先后；违规开场关流重试的用例（`:353` 起）以事件顺序断言关闭先于重试开流（`:399`），它的文档串（`:360-362`）警告说关闭标记只证明最终关闭——门的即时关停若缺席，终结钩子会在后续的 await 期间补关。**没有任何用例喂过非生成器迭代器。**

**1.4 类型检查的设置。** mypy 严格模式、Python 3.12（`backend/pyproject.toml:152-153`），只扫生产面——`src/tests/` 整个排除（`:171-175`）；类型检查任务也只跑 `mypy src/`（`backend/pixi.toml:123`）。严格模式禁裸泛型，所以 `AsyncGenerator` 必须带两个类型参数。ruff 选了 `F`（`backend/pyproject.toml:73`）、不排除测试——没用的导入会红。

**1.5 陈述这些的文档。** 包装里那句注释（`service.py:1895-1898`）；台账的观察记录（`docs/LEDGER.md:3815`）、拍板行（`:285`）与债表行（`:5028`）；T8 任务书的审计记录（`docs/plans/t8-t34-stream-guard.md:139`、`:493-494`、`:527`）；`docs/backend/chat.md` 的关停一句（`:418`）与门用例的索引行（`:943`）；`docs/backend/llm.md` 的条目（`:74`）；门测试文件模块文档串里的用例清单（`test_chat_stream_gate.py:8-16`）。

## 2. 设计（架构咨询定下；每条附理由）

**2.1 标注的形与范围。** 三处收紧为 `AsyncGenerator[ChatStreamChunkModel, None]`——`gateway.py:351`、`:976`、`client.py:499`。第二个类型参数是 send 类型：三处都没有 `(yield x)` 也没有 `return <值>`，`None` 就是它们本来就推断出的形。严格模式含 `disallow_any_generics`，裸的 `AsyncGenerator` 会被拒。同一棵树上的先例：`service.py:1853` 的 `AsyncGenerator[str, None]`（同为 `from __future__ import annotations` 下 yield 体，`service.py:311`）。链上四处 `AsyncIterator[str]` **留着**：它们真而宽，没有人对它们调 `aclose` / `asend` / `athrow`；T8 的准则（`docs/plans/t8-t34-stream-guard.md:493-494`）是只在对生成器专有成员被调用的地方收窄——包装收窄是因为 `service.py:2000` 对它调 `aclose()`。拍板记的范围是网关与客户端的面及其替身；语音协议是另一份契约。两处非公开 / 传输的面收窄有一个具体的理由：包装的文档串承诺的回收链（`service.py:1856-1862`——异步生成器的终结钩子）只对生成器存在，而这两处都是被裸 `async for` 消费的（`gateway.py:385`、`:1023`），没有别的东西为它担保。

**2.2 包装的 `finally`。** 无条件 `await stream.aclose()`，什么都不留。生产路径上行为不变——`isasyncgen` 在那里恒为真；对已读完或已失败的生成器 `aclose()` 是空操作。类型不对的替身会让 `finally` 抛 `AttributeError`：响亮，且只有编译器在生产路径上拒绝的违约者才走得到；`hasattr` 或 `isinstance` 守卫只是换了衣服的那道检查。注释（`service.py:1895-1896`）只换第一句——网关的注解即 `AsyncGenerator`（由类型检查把关，不做运行期形态判断）；终结钩子那两句（`:1897-1898`）原样；包装的文档串（`:1856-1862`）不改——它说的是包装自己的返回类型。

**2.3 替身。** 凡点名旧形的替身都改：十一个 `AsyncIterator[ChatStreamChunkModel]` → `AsyncGenerator[ChatStreamChunkModel, None]`（从 `collections.abc` 导入）；四个 `AsyncIterator[Any]` → `AsyncGenerator[Any, None]`（只换形，元素类型仍是 `Any`）。三个 `Any` 的不动。测试不在 mypy 的范围里，标注只是文档——而今天它记的是 T38 退掉的契约，被照抄就会把旧契约再教一遍。四个文件里 `AsyncIterator` 没有别的用处、要离开导入行：`test_chat_cli.py:13`、`test_chat_compliance.py:22`、`test_prompt_injection_red_team.py:27`、`test_chat_cli_voice.py:15`。

**2.4 用例（两条，都进既有的 `test_chat_stream_gate.py`）。**
- （a）非生成器迭代器经真实包装被关闭：一个自定义 `__aiter__` / `__anext__` / `aclose` 的迭代器替身（顶层类、中文文档串），经 `_make_service`（`test_chat_stream_gate.py:248` 起）得到的服务直接驱动 `_stream_visible_text`——不走 `stream_reply`（其上的链是裸 `async for`，关 `stream_reply` 要晚一轮事件循环才经终结钩子到达网关流，断言会被时序绑住）。取一块、`aclose` 包装，断言替身的关闭标记为真、拉取数为 1（设计原稿还列了第三条断言——`("closed", 0)` 是最后一个事件；交付时没做：裸迭代器替身没有事件表，事件顺序的证明留在既有的重试用例——一轮评审第 1 条，§6）。确定性的：裸迭代器没有终结钩子，只有 `finally` 能置那个标记。修前树上红。
- （b）三个面的签名：一条参数化用例、三个 id，`typing.get_type_hints(fn)["return"] == AsyncGenerator[ChatStreamChunkModel, None]`——两个模块都有 `from __future__ import annotations`（`gateway.py:68`、`client.py:50`），`inspect.signature(...).return_annotation` 今天是字符串，比字符串是要拒绝的形。这不是文案钉（`scripts/prose_pin_check.py:4-15` 的定义：断言子树里长度 ≥ 8 的字符串字面量出现在实现源码里）——解析后的类型对象没有字符串字面量。它是声明钉：对 `stream_by_role` 在 mypy 跑得到的地方多余（标注一宽、`service.py:1900` 的 `aclose()` 就过不了类型检查），对 `_stream_for_entry` 与 `client.stream` 是唯一的守卫——它们的消费者是裸 `async for`，宽化的类型静默通过。
- 不加一条扫描生产代码里有没有 `inspect.isasyncgen` 的用例：（a）已经从行为上杀掉重新引入——包括文本扫描漏掉的变体（`isinstance`、`hasattr`）；一处符号的禁令是对源码文本的钉。既有用例一条不改期望。门测试文件今天是基线里的 117 条断言（`scripts/.assertion_baseline.json`）——加在既有文件里只涨计数，新文件在评审并入之前是红的。

**2.5 提交的形。** 一个原子提交：标注、包装、替身、两条用例、两份清单（门测试文件模块文档串的用例清单 `test_chat_stream_gate.py:8-16` 与 `docs/backend/chat.md:943` 的索引行）——标注、包装与替身是同一个不变量，拆开会让某个中间提交里注释不真、或无条件的 `aclose()` 没有静态保证。台账照惯例在收尾时记。T8 任务书的审计记录与台账的观察记录（`docs/LEDGER.md:3815`）原样保留——它们是已合并切片的记录、也是 T38 的来历；债表行带着状态。`docs/backend/chat.md:418` 与 `docs/backend/llm.md:74` 现在仍为真、类型上也真了，不动。

**2.6 矩阵的行（量过之后填实测值）。**

| # | 变异 | 必红（预填） |
|---|---|---|
| 1 | `stream_by_role` 的标注宽化回去（`gateway.py:351`） | （b）的 `LlmGateway.stream_by_role`；typecheck 在 `service.py:1900` 处也红 |
| 2 | `_stream_for_entry` 的标注宽化回去（`gateway.py:976`） | （b）的 `LlmGateway._stream_for_entry`——只有它（`gateway.py:385` 是裸 `async for`，typecheck 不响） |
| 3 | `client.stream` 的标注宽化回去（`client.py:499`） | （b）的 `LlmHttpClient.stream`——只有它（`gateway.py:1023` 是裸 `async for`） |
| 4 | 包装里重新引入 `isasyncgen` | （a）——只有它（生成器路径不变，既有门用例全绿） |
| 5 | `finally` 里的 `aclose()` 删掉 | 违规开场关流重试的用例（`test_chat_stream_gate.py:399` 的事件顺序断言）与（a） |
| 6 | 某个替身的标注宽化回去 | 没有任何东西会红——测试不在 mypy 里、替身的标注不改行为；（b）钉的是真实的面，不假装钉替身 |

**2.7 风险。** lint 而不是 mypy 抓漏网的导入：两条生产导入行（`gateway.py:70`、`client.py:54`）、`import inspect`（`service.py:313`）与四条测试导入行必须在同一个提交里改，否则 `lint` 红。断言基线会报门测试文件的摘要变了——评审后 `--update` 是有评审的一步。类型不对的替身的 `AttributeError` 可能经事件循环的异步生成器错误钩子在 GC 时冒出来而不是在调用方——两种都响，是设计使然。若以后要把链上层也收窄：`realtime_models.py:810` 与 `realtime_session.py:227` 一起改，否则 mypy 拒绝适配器对协议的符合；`AsyncGenerator` 在 yield 类型上协变，`[str, None]` 是唯一选择。mypy 的接受与（b）的相等是从类型规则与树上的先例推出来的，咨询没有跑。

## 3. 白名单

**源码**：`backend/src/packages/harness/llm/gateway.py`（标注两处、导入一行）、`backend/src/packages/harness/llm/client.py`（标注一处、导入一行）、`backend/src/packages/harness/chat/service.py`（删 `import inspect`、包装的 `finally` 与注释第一句）。

**测试**：§1.3 的十五个替身文件（十一个 + 四个；三个 `Any` 的不动）、`backend/src/tests/unit/test_chat_stream_gate.py`（两条用例、模块文档串的用例清单）。

**文档**：`docs/backend/chat.md`（`:943` 的索引行）、`docs/LEDGER.md`（收尾时）、本书。

## 4. 用例与矩阵

**4.1 用例。** §2.4 的两条（（b）三个 id）；既有用例一条不改期望。全部 `async def`、零真实等待、不钉文案、不钉 `AttributeError`。

**4.2 矩阵（实测值；`run1`，树 `3b704e1`，基线 19）。** 六行，行定义 `.omo/handoff/t38/rows_t38.py`，锚点是交付代码的原文，六个锚点各命中一次；执行器只跑门测试文件，参数化的（b）按实例比对：

| # | 变异 | 必红（实测） |
|---|---|---|
| 1 | `stream_by_role` 的标注宽化回去 | （b）的 `LlmGateway.stream_by_role` 实例（一红；typecheck 在包装的 `aclose()` 处也红——矩阵不跑 typecheck，实现者的自检跑过） |
| 2 | `_stream_for_entry` 的标注宽化回去 | （b）的 `LlmGateway._stream_for_entry` 实例（一红——只有它） |
| 3 | `client.stream` 的标注宽化回去 | （b）的 `LlmHttpClient.stream` 实例（一红——只有它） |
| 4 | 包装里重新引入运行期检查 | （a）（一红——只有它；生成器路径不变，既有门用例全绿） |
| 5 | `finally` 里的 `aclose()` 删掉 | 违规开场关流重试的用例与（a）（两红） |
| 6 | 门测试文件里替身的标注宽化回去 | 不钉——零红：测试不在 mypy 里、替身的标注不改行为；（b）钉的是真实的面，不假装钉替身 |

第一跑六行全部一致，每一行都报告真实树未被碰。

## 5. 不在本片

链上层的四处 `AsyncIterator[str]`（`_stream_with_gate`、`stream_reply`、`stream_turn` 与其协议）；语音协议 `RealtimeChatFace`；T8 任务书与台账观察记录的改写；三个 `Any` 替身；`LlmHttpClient.stream` 的替身（仓库里没有）。

## 6. 状态

**状态。** Delivered on `3b704e1`，矩阵六行第一跑全部一致；两轮评审各判过一次 FAIL（两条 + 两条），全部改正；三轮评审 PASS（它的一条 P3 放行前改掉）。

**设计咨询。** 一次写出：`.omo/handoff/t38/design.md`（`wc -l` 80，结论在首行，自报 12 次；重数 24 个工具部件、6 条带工具的消息、共 7 条——`/tmp/opencode/t38-probe/recount-design.log`；导出 7 条消息，报告在末条 `message-6`）。它没跑 mypy——标注的接受与（b）的相等是从类型规则与树上的先例推出来的，由实现的门禁坐实。

**实现（一个原子提交 `3b704e1`）。** 20 文件 +127 / −47，含基线；不含基线 19 文件 +124 / −44（三个源文件、十五个替身文件、门测试文件兼替身与用例、`docs/backend/chat.md`）。实现者的报告 `.omo/handoff/t38/impl1-report.md`（`wc -l` 67，结论在首行；导出 60 条消息，报告在末条 `message-59`；零被拒）：先写用例、在未改的树上取修前红——（a）的 `assert gateway.closed is True` 读到假，（b）的三个 id 全红（标注是 `AsyncIterator`）；然后改代码；五处变异自检与 §4.2 的实测逐行一致（第 1 处顺带跑了 typecheck：包装的 `aclose()` 处红——`AsyncIterator` 没有 `aclose`）；门禁全 0（门测试文件 19 条——15 条既有 + （a）+ （b）的三个 id；十四个替身文件 289 条；typecheck 241 文件；lint；注释门 0；文案钉 71；docs-truth；doc-counts）。主 Agent 整读了 diff：三处标注与两条导入行（`gateway.py:351`、`:976`、`client.py:499`）；`import inspect` 删掉；包装的 `finally` 换了注释的第一句、关掉运行期检查、裸的 `await stream.aclose()`（`service.py:1894-1898`）；十五个替身（四个 `AsyncIterator[Any]` → `AsyncGenerator[Any, None]`）；新的裸迭代器替身带中文文档串（`test_chat_stream_gate.py:714`）；用例（a）（`:754`）经 `_make_service` 直接驱动包装、取一块、`aclose`、无 sleep；用例（b）（`:784`）参数化三个面（`:776`）、`get_type_hints` 解析后比对类型对象；两份清单都补了（门测试文件的模块文档串、`docs/backend/chat.md:943` 的索引行）。探针修后读法四条全 ok（`/tmp/opencode/t38-probe/gatesC/probe_fixed.log`）：标注解析为 `AsyncGenerator[ChatStreamChunkModel, None]`、包装里没有 `isasyncgen`、两种流被早停时都关闭。断言基线在主 Agent 读过 diff 之后、首轮评审之前并入（262 文件 13149 / 1029；门测试文件 117 → 120 条断言、总数 13146 → 13149——恰是两条用例的三条断言，首轮评审逐数核过这次并入）；覆盖门 4701 条；根门禁 0。

**矩阵。** §4.2：六行，第一跑全部一致，每一行都报告真实树未被碰。

**已核。**（`/tmp/opencode/t38-probe/`：`probe_pre.log`、`recount-design.log`、`refs_check.py`、`doubles.txt`、`baseline-entry.txt`、`gatesB/`、`gatesC/`、`run1/`、`impl1/`、`design/`、`inquiry/`；行定义与装配器在 `.omo/handoff/t38/`。）

**评审一轮——FAIL（树 `e86da64`；P2 ×1、P3 ×1、零 P1；自报 14 次调用；38 个工具部件、12 条带工具的消息、共 13 条（`/tmp/opencode/t38-probe/recount-r1.log`）；结论不在末条的第一行——第 2 行到第 95 行是推理块（里面还有一份草稿），`VERDICT: FAIL` 在第 96 行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t38/oracle-round-1.md`（`wc -l` 165），与导出逐字节相同。它自己重跑了探针的修后读法与 typecheck，整读了生产 diff、两条用例、替身的 diff（并解释了我给它的 `-A8` 计数为什么是 13 而不是 15——两个替身的标注离 def 超过八行，diff 才是 15 的载体）、矩阵的六行与日志、§6 逐数。两条发现，每条对载体核实后处理：

1. **P2——§2.4 写用例（a）断言三件事，交付的用例只断言两件**：`("closed", 0)` 是最后一个事件这条断言 nowhere——裸迭代器替身没有事件表，那是门测试文件里 `GateScriptedGateway` 的事件形。*已改准*：§2.4 改成两条断言，并写明设计原稿的第三条交付时没做、事件顺序的证明留在既有的重试用例。用例本身是对的。
2. **P3——§2.7 说基线评审后并入，实际并入随原子提交在首轮评审之前**（§6 写的是「主 Agent 读过 diff 之后」）。*已改准*：§6 写明并入在首轮评审之前、评审逐数核过——恰是两条用例的三条断言。

它顺带指出台账分支行（`docs/LEDGER.md:147`）里「修前实测、设计与任务书待开片后做」已过时——收尾时随台账改。它列为未核：十五个既有门用例与替身文件的正文；三份交接文档的正文——`design.md`（含它没跑 mypy）、`impl1-report.md`（修前红、「零被拒」、五处变异自检）与 `inquiry.md`；根门禁的分步退出码、`gatesB/` 与 `gatesD/` 的日志、矩阵沙盒；全书在 `7df8deb` 上的七十四处修前行号（分布在 §1 与 §2——只经核对脚本，没经人手编号）；`LlmHttpClient.stream` 没有替身；`gateway.py` 两处裸 `async for`；评审者没跑 pytest——19 / 289 / 4701 是日志的数；没做 AST 计数（`-A8` 的 grep 是替代，读到 13，已解释）。

**评审二轮——FAIL（树 `94b805b`；P2 ×1、P3 ×1、零 P1；自报 10 次调用；20 个工具部件、5 条带工具的消息、共 6 条（`/tmp/opencode/t38-probe/recount-r2.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t38/oracle-round-2.md`（`wc -l` 43），与导出逐字节相同。它核了两条修正（§2.4 现在精确描述交付的用例；§6 的基线一句对着 `3b704e1` 的基线 diff 逐数成立；§2.7 读作门禁的规则、不是对本片顺序的声称）、一轮记录的其余数、两段状态、核对脚本。两条发现，都在一轮记录的「它列为未核」那一句上：

1. **P2——「§1 的七十四处修前行号」不真**：七十四处是全书在修前树上的引用，分布在 §1 与 §2。*已改准*。
2. **P3——未核清单少列报告的四项**（`inquiry.md` 的正文；`gatesB/`、`gatesD/` 的日志与矩阵沙盒；评审者没跑 pytest、那些计数是日志的；没做 AST 计数）。*已补全*（上面）。

它列为未核：没跑 pytest / mypy / 门禁 / 探针 / 矩阵（按指示）——19 / 289 / 4701 / 241 是日志与首轮的数；首轮已判实的一切——范围只取自 diff 统计；修前树没打开（七十四处在 §1 与 §2 之间的拆分是它读出来的、不是脚本数的）；重试用例在 HEAD 上的 `def` 行；一轮的导出目录 `oracle1/` 没列出（导出 13 是脚本的数，逐字节相同是它的 `cmp`）；三份交接文档的正文与几份日志；台账另一行的同一句过时话（片外）。

**评审三轮——PASS（树 `6d32fc5`；P3 ×1、零 P1、零 P2；自报 6 次调用；16 个工具部件、5 条带工具的消息、共 6 条（`/tmp/opencode/t38-probe/recount-r3.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t38/oracle-round-3.md`（`wc -l` 34），与导出逐字节相同。它核了改准的那一句（报告的八项未核全部带上）、二轮记录的每个数与两条复述、两段状态、核对脚本。一条 P3：二轮记录的未核清单少列报告的一项（一轮的导出目录没列出——导出 13 是脚本的数），还压掉了两个尾巴——*已改准*（上面）。它列为未核：七十四处在 §1 与 §2 之间的拆分（取自二轮的枚举、修前树没打开）；没跑 pytest / mypy / 门禁 / 探针 / 矩阵（按指示）；前两轮已判实的一切；三份交接文档的正文与几份日志；台账的两行。

**通过轮。** 第三次派出，评审树 `6d32fc5`；它覆盖的代码在 `3b704e1`，此后的提交只动本书。三轮加起来，生产 diff、两条用例、十五个替身、探针、矩阵与类型检查从未被判过缺陷；五条发现全在任务书的记录散文上——其中三条是同一句「它列为未核」的转述毛病（限定词、漏项）。
