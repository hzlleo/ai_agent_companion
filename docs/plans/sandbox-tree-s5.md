# 审计 S5：沙盒树 9 键转沙盒自有环境变量——任务书

**状态。** Delivered on `affd336`；矩阵量于 `7516ead`，三棵树四十行全部一致；两轮评审各判过一次 FAIL，八条发现（一条在文档里、七条在本书里）已全部改正；三轮评审 PASS。修前实测于 `a08b4de`（`/tmp/opencode/s5-probe/probe_pre.log`——按树用该树自己的解释器跑）；钉点由一次调研取齐（`/tmp/opencode/s5-probe/pins.md`），本书的每一处行号引用在入册前由核对脚本对树核过。

**一片一句话。** 裁决表把三棵源码隔离的沙盒树里的九个量判为甲案：转成各树自己的环境变量（compose 透传），计时类保持代码常量。今天九个都是模块常量；三棵树都没有设置类、各有一个读自有环境变量的先例。本片把九个常量换成带缺省与正整数校验的环境变量读取函数，按每棵树自己的先例落形；compose 以 `${VAR:-缺省}` 透传；每一处写着这些数字的源码串、文档与后端的镜像描述点名键与缺省。

## 1. 修前实测（`a08b4de`）

**1.1 口径。** 裁决 `docs/plans/hardcoded-limits-verdicts.md:17`：「沙盒三棵树……的内部数值——台账硬约束 17 要求源码完全隔离，只能走沙盒自有 env（compose 透传）。甲：只转「进模型上下文的量」与资源上限（http_fetch 正文帽、B 站响应与结果帽、截图宽 / 高 / 字节帽、标签页帽、agent 请求体帽、HTTP 头帽，共 9 个），计时类保持代码常量」。九行裁决：`:753`（正文帽）、`:758`（响应帽）、`:759`（结果帽）、`:777`（标签页帽）、`:780`（截图宽）、`:781`（截图高）、`:782`（截图字节）、`:802`（agent 请求体）、`:809`（HTTP 头）；`:955` 记着截图帽与看图上限的关系。

**1.2 工具沙盒树（三个）。** `http_fetch.py:74-75`——`#: 响应正文截断上限（字节）。` 与 `_MAX_BODY_BYTES: int = 8192`；读者在抓取里 `:389-392`（`response.read(_MAX_BODY_BYTES + 1)`、比较、切片）；写着数字的串：模块文档串 `:19`（「8192」）、函数文档串 `:356`（「8KB」）、工具描述 `:460`（「8KB」）。该模块已有的环境变量先例：`_allowlist_from_env` 在 `:421`，文档串 `:422` 写明「每次调用现读」，读法 `:427`。`bili_tools.py:185-186`——`_MAX_RESPONSE_BYTES: int = 512 * 1024`，读者 `:623`（`response.read(_MAX_RESPONSE_BYTES)`），没有任何源码串或文档写着这个数；`:188-189`——`_MAX_RESULT_BYTES: int = 16384`，读者 `:835`（裁剪循环的比较），写着数字的串 `:51`、`:821`、`:1110`（都是「16KB」）；该模块的先例：cookie `:596`、允许清单 `:1276-1284`。树内读整数并校验的先例是端口的解析：`tool-sandbox-agent/server.py:104`（`resolve_bind_address`），`:112` 读、`:114` 抛 `RuntimeError`（「必须是整数端口号」）；token 的启动期拒绝在 `:132`。测试种子 `tool-sandbox-agent/src/tests/conftest.py:18`。

**1.3 浏览器 sidecar（四个）。** `browser.py:180-181`——`_MAX_TABS: int = 4`；读者：弹出页上限 `:623`（直接用模块常量）、会话构造器的缺省 `:738`（`max_tabs: int = _MAX_TABS,`——**导入期求值**）、文档串 `:746`（「默认 4」）、赋值 `:751`、开页检查 `:791-792`（消息带生效值）；构造点 `:929`（不传 `max_tabs`）。`browser.py:189-190`——`_MAX_SCREENSHOT_WIDTH: int = 1920`；`:192-193`——`_MAX_SCREENSHOT_HEIGHT: int = 4096`；`:195-196`——`_MAX_SCREENSHOT_BYTES: int = 6 * 1024 * 1024`；读者 `:1062-1063`（两个 `min`）、`:1067`（比较）、`:1069`（消息带生效值）；模块文档串 `:32` 写着三个数。该树的先例最成形：环境变量名常量 `:157`、`:160`，缺省 `:170`，导航超时的读取函数 `_nav_timeout_ms_from_env` 在 `:1205`，读法 `:1215`，非数值抛 `RuntimeError` `:1219`（「必须是秒数」），越界 `:1221`（「超出范围」）；调用点的注入形 `:1009`（`nav_timeout_ms if nav_timeout_ms is not None else _nav_timeout_ms_from_env()`）。常量不在 `__all__`（`:79`）。

**1.4 微信 GUI 沙盒（两个）。** `docker/wechat-gui/src/wechat_gui_poc/wire_models.py:620-621`——`MAX_AGENT_REQUEST_BYTES = 1_048_576`，**在 `__all__` 里**（`:28`，条目 `:44`）；同文件 `:117` 的 `MAX_CONTROL_REQUEST_BYTES` 与本片无关（裁决判保持），改文案时别碰。读者在 `agent.py`：导入 `:78`，比较 `:815-816`（注释 `:811` 写着「1 MiB」）；`agent.py:114-115`——`_MAX_HTTP_HEADER_BYTES: Final[int] = 65_536`，读者 `:836-837`（纯解析函数）、`:927-928`（有界读取）、`:1064`（服务启动时的流上限）。**这棵树的文档六处写着解析是纯函数**：`agent.py:28`（「HTTP 解析为纯函数」）、`:711`（「HTTP/1.1 解析（纯函数）与响应编码」）、`:820-821`（函数与它的文档串）、`wechat-gui/README.md:60`、`:467`、`test_agent.py:372`。该树的先例：token 在启动期解析——环境变量名 `agent.py:112`，`resolve_agent_token` `:685`，可注入的映射 `:699`，启动期调用 `:1098`；没有任何数值环境变量；端口走命令行参数（`docker/wechat-gui/entrypoint.sh:43`）。链路（都在 `agent.py`）：`_parse_head` `:765` ← `parse_http_request` `:820` 与 `_read_request` `:904`（`:920` 的 `LimitOverrunError`）← `_handle_connection` `:1002`（调用 `:1019`）← `start_server` `:1038`（闭包调用 `:1058`）。

**1.5 今天钉着边界的测试。** 工具沙盒：`test_http_fetch.py:234`（超限截断，`:243` 断言 8192）、`:246`（恰好 8192 不截断，`:254`）；`test_bili_tools.py:572`（假响应的 `read` 忽略上限——**响应帽没有任何测试**）、`:1042`（结果帽，`:1072` 断言 `<= 16384`）。sidecar：`test_browser.py:467`（第 5 个弹出页即关）、`:477`（上限内不关）、`:565`（开页上限，`:567` 四页、`:569` 匹配「上限」）、`:864`（文档串「1920x4096」）、`:870-871`、`:873`（裁剪结果）、`:877`（`6 * 1024 * 1024 + 1`）、`:882`（消息「截图体积超上限」）；导航超时的环境变量用例是样板：`:1023`（缺省与覆写）、`:1032`（非法值，`:1036` 的「abc」）；种子 `browser-sidecar/src/tests/conftest.py:19`。微信 GUI：`test_agent.py:401`（导入常量 `+ 1`）、`:404`（413）、`:413`（70_000 字节的头——绝对字面量）、`:416`、`:484`（`:493` 导入常量、`:495` 断言 413）。

**1.6 compose、CI 与各树的门禁。** `docker/docker-compose.yml:98` 起是工具沙盒的环境块：`:100`（token，`${VAR:?}`）、`:102`（允许清单，`${VAR:-}`）；`:130` 起是 sidecar 的：`:132`、`:135`、`:136-137`（**导航超时——`${BROWSER_SIDECAR_NAV_TIMEOUT_SECONDS:-20}`，九个键要照的透传形**）、`:139`。微信 GUI 在 `docker/docker-compose.wechat-gui.yml:48` 起：`:52-53`。三个 Dockerfile 只有 `PYTHONUNBUFFERED`：`tool-sandbox-agent/Dockerfile:34`、`browser-sidecar/Dockerfile:46`、`wechat-gui/Dockerfile:64`。CI 三个 job 跑同一组命令：`.github/workflows/ci.yml:165`（工具沙盒；`:180` 测试、`:183` lint、`:186` 类型、`:191` 构建镜像）、`:201`（sidecar）、`:231`（微信 GUI）；没有任何工作流给三棵树设运行期环境变量。各树的任务同名：`tool-sandbox-agent/pixi.toml:73`（`tests-unit`）、`:82`（`lint`）、`:86`（`typecheck`）；`browser-sidecar/pixi.toml:76`、`:85`、`:89`；`wechat-gui/pixi.toml:77`、`:83`、`:87`；pytest 都是 `asyncio_mode = "auto"`：`tool-sandbox-agent/pyproject.toml:98`、`browser-sidecar/pyproject.toml:99`、`wechat-gui/pyproject.toml:69`；三棵树的测试全部是 `async def`。

**1.7 写着数字的文档。** 工具沙盒：`tool-sandbox-agent/README.md:92`（「8192」）、`:109`（「16KB」）；`docs/backend/tools-sandbox.md:25`、`:57`、`:76`、`:123-124`、`:206`。sidecar：`browser-sidecar/README.md:107`（「1920x4096」「6MiB」）、`:110`（「上限 4」）；`docs/backend/tools-browser.md:57`、`:60`、`:94`（「资源护栏」一句——已经点名了导航超时的键，是九个键要照的写法）。微信 GUI：`wechat-gui/README.md:69`（「413（请求体超过 1 MiB）」）；`docs/backend/channels.md:1300`、`:1418` 只写状态码、不写数字，不改。`docs/backend/config.md:66` 写明「容器侧 BROWSER_SIDECAR_* 键见 compose」——后端的配置面不收这九个键。

**1.8 后端的镜像描述（不改数值的归属，只改说法）。** 后端拿着沙盒工具的描述给模型看，里面写着沙盒的数：`backend/src/packages/harness/tools/sandbox_models.py:250`（「8KB」）、`backend/src/packages/harness/tools/sandbox.py:11`（「8KB」）、`backend/src/packages/harness/tools/browser_models.py:616`（「上限 4」）。后端读不到沙盒的环境变量（隔离），描述里的数只能是缺省；按硬规则 15，说法要点名键。漂移门 `scripts/check_sandbox_dtos_drift.py:117`（类块）、`:148`（常量行）、`:361`（微信 GUI 的七个常量名）比对的是 DTO 类块与路径常量——九个常量与工具描述都不在比对面内。

**1.9 上一片的记录。** `docs/plans/voice-lookat-e.md:27` 写着「the browser sidecar's screenshot cap of 6 MiB」并指着 `browser.py:196`——那是已关账片的记录，行上仍是缺省，不改。

**1.10 裸数陈述——完整清单**（调研取齐、主 Agent 对树核过）。源码：`http_fetch.py:19`、`:75`、`:356`、`:460`；`bili_tools.py:51`、`:186`、`:188-189`、`:821`、`:1110`；`browser.py:32`、`:181`、`:190`、`:193`、`:196`、`:746`；`docker/wechat-gui/src/wechat_gui_poc/wire_models.py:621`；`agent.py:115`、`:811`。文档：`tool-sandbox-agent/README.md:92`、`:109`；`docs/backend/tools-sandbox.md:25`、`:57`、`:76`、`:123`、`:124`、`:206`；`browser-sidecar/README.md:107`、`:110`；`docs/backend/tools-browser.md:57`、`:60`、`:94`；`wechat-gui/README.md:69`。后端镜像：`backend/src/packages/harness/tools/sandbox_models.py:250`、`backend/src/packages/harness/tools/sandbox.py:11`、`backend/src/packages/harness/tools/browser_models.py:616`。不在清单里、也不改：裁决表与上一片的记录（历史）；`MAX_CONTROL_REQUEST_BYTES`（`docker/wechat-gui/src/wechat_gui_poc/wire_models.py:117`）；计时类十八个常量；三个 Dockerfile、入口脚本、CI、各树的 pixi 与 pyproject。

## 2. 设计

**2.1 九个键。**

| 键 | 树 / 模块 | 缺省 | 校验 |
|---|---|---|---|
| `TOOL_SANDBOX_HTTP_FETCH_MAX_BODY_BYTES` | 工具沙盒 `http_fetch.py` | 8192 | 正整数 |
| `TOOL_SANDBOX_BILI_MAX_RESPONSE_BYTES` | 工具沙盒 `bili_tools.py` | 512 × 1024 | 正整数 |
| `TOOL_SANDBOX_BILI_MAX_RESULT_BYTES` | 工具沙盒 `bili_tools.py` | 16384 | 正整数 |
| `BROWSER_SIDECAR_MAX_TABS` | sidecar `browser.py` | 4 | 正整数 |
| `BROWSER_SIDECAR_MAX_SCREENSHOT_WIDTH` | sidecar `browser.py` | 1920 | 正整数 |
| `BROWSER_SIDECAR_MAX_SCREENSHOT_HEIGHT` | sidecar `browser.py` | 4096 | 正整数 |
| `BROWSER_SIDECAR_MAX_SCREENSHOT_BYTES` | sidecar `browser.py` | 6 × 1024 × 1024 | 正整数 |
| `WECHAT_GUI_MAX_AGENT_REQUEST_BYTES` | 微信 GUI `agent.py` | 1_048_576 | 正整数 |
| `WECHAT_GUI_MAX_HTTP_HEADER_BYTES` | 微信 GUI `agent.py` | 65_536 | 正整数 |

缺省等于今天的常量——行为不变。0 被拒：0 字节让每一次抓取都截成空、0 个标签页让任何页面都开不了、0 像素让截图的裁剪为空。**跨树的约束不写成界**：sidecar 的截图字节帽不得高于后端的看图上限 `LOOK_AT_IMAGE_MAX_BYTES`（裁决 `docs/plans/hardcoded-limits-verdicts.md:955`；现 6 MiB < 10 MiB）——两棵树源码隔离，代码里校验不了，写进环境变量名的注释、compose 的注释与 `docs/backend/tools-browser.md` 的「资源护栏」句。

**2.2 每棵树照自己的先例落形。** 三棵树都不引入设置类（没有先例、也不加依赖）。工具沙盒与 sidecar **调用期现读**（它们的允许清单与导航超时就是这样）：每个模块一个私有的小读取函数 `_<量>_from_env() -> int`——读 `os.environ.get(_<量>_ENV, str(_DEFAULT_<量>))`，`int()` 失败或小于 1 抛 `RuntimeError(f"{env} 必须是正整数（字节 / 像素 / 个）")`（照 `_nav_timeout_ms_from_env` 的形：缺省、校验、点名环境变量的中文报错）；环境变量名与缺省各一个模块常量（`_MAX_BODY_BYTES_ENV`、`_DEFAULT_MAX_BODY_BYTES`，等等）。读者改读函数：抓取里三处读一次（一个局部量），`default_bili_fetch` 的读、`_cap_result` 的循环前读一次，`_execute_screenshot` 的三处。**会话构造器的导入期缺省改掉**：`BrowserSession.__init__` 的 `max_tabs: int | None = None`，`None` 在构造期读环境变量（与 `:1009` 的注入形同构），`_on_popup` 改读 `self._max_tabs`。**微信 GUI 在服务启动期解析一次、以必填参数进纯函数**（这棵树的 token 就是启动期解析；六处「纯函数」的说法必须保持为真）：`resolve_max_agent_request_bytes(*, environ: Mapping[str, str] | None = None) -> int` 与 `resolve_max_http_header_bytes(…)`——照 `resolve_agent_token` 的可注入映射形，校验与报错同上；`start_server` 多两个可选覆盖参数（`None` = 启动期解析），解析结果进 `asyncio.start_server` 的 `limit`，并以必填的关键字参数穿过 `_handle_connection` → `_read_request` → `_parse_head`，`parse_http_request` 同样收两个必填参数、保持纯函数。`MAX_AGENT_REQUEST_BYTES` 从 `__all__`、定义与导入里删除；`_MAX_HTTP_HEADER_BYTES` 删除。

**2.3 compose 透传。** 照 `docker/docker-compose.yml:136-137` 的形：每个键一行 `${KEY:-缺省}`，上面一行中文注释写它限什么与缺省；工具沙盒三行加在 `:102` 之后，sidecar 四行加在 `:139` 之后，微信 GUI 两行加在 `docker/docker-compose.wechat-gui.yml:53` 之后。截图字节帽的注释写明它不得高于后端的看图上限。

**2.4 登记面与文档。** 这九个键**不进**后端的六登记面（它们不是后端的键；`docs/backend/config.md:66` 已把容器侧的键指给 compose）。它们的登记面是：compose（带缺省）、该树的 README；工具沙盒与 sidecar 的七个键另在后端讲该工具的文档里（微信 GUI 的两个键在后端文档里只有状态码——`docs/backend/channels.md:1300`、`:1418`）。§1.10 的每一处改为写着缺省与键名的说法——源码串、文档、后端的三个镜像描述（例如「正文按字节截断 8KB」一句改为点名沙盒侧的键与缺省）。工具描述进模型上下文：点名要短。

**2.5 考虑过、不采用。** 给三棵树各建一个 pydantic 设置类——三棵树都没有先例，sidecar 与微信 GUI 树未必带着 `pydantic-settings`，为一个整数读九次引入依赖不值。在导入期读环境变量——改环境变量要重启才生效不说，构造器缺省那一处正是今天的坑。让后端 `Settings` 持有这九个键再透传——违反硬约束 17。把两个微信 GUI 的上限做成 `wire_models` 的常量行——漂移门会把它纳入比对（`:148`、`:361`），而它不是 wire 契约。

**2.6 不变量。** 缺省下行为逐字节不变（既有的字面量测试原样通过）；DTO 类块一个字符不动（漂移门）；`MAX_CONTROL_REQUEST_BYTES` 与计时类不动；三个 Dockerfile、入口脚本、CI 不动；不新增依赖、不新增模块、不新增测试文件。

## 3. 白名单与门禁

**源码**：`http_fetch.py`、`bili_tools.py`、`browser.py`、`agent.py`、`docker/wechat-gui/src/wechat_gui_poc/wire_models.py`。**部署面**：`docker/docker-compose.yml`、`docker/docker-compose.wechat-gui.yml`。**后端的镜像描述**：`backend/src/packages/harness/tools/sandbox_models.py`、`backend/src/packages/harness/tools/sandbox.py`、`backend/src/packages/harness/tools/browser_models.py`。**文档**：`tool-sandbox-agent/README.md`、`browser-sidecar/README.md`、`wechat-gui/README.md`、`docs/backend/tools-sandbox.md`、`docs/backend/tools-browser.md`。**测试**：`test_http_fetch.py`、`test_bili_tools.py`、`test_browser.py`、`test_agent.py`。其余一律不碰。

**门禁**（每棵树自己的，从该树目录跑）：`pixi run tests-unit`、`pixi run lint`、`pixi run typecheck`、`pixi run coverage-gates`（逐模块覆盖率门——新的读取函数必须被新用例覆盖到）。后端（镜像描述改了）：`pixi run lint`、`pixi run typecheck`、`pixi run comment-gates`、`pixi run docs-truth`、`pixi run doc-counts`、`pixi run coverage-gates`；根 `pixi run gates`（含漂移门）。

## 4. 用例与矩阵

**4.1 用例**（每棵树的惯例：全部 `async def`，环境变量经 `monkeypatch.setenv` / `delenv`；微信 GUI 经可注入的映射）。

- 工具沙盒，`test_http_fetch.py`：**T1** 读取函数——未设时 8192；设 100 时 100。**T2** 抓取——帽 100 时 150 字节的正文截成 100 并带截断标记，恰好 100 不截。**T3** 非法值（「abc」「0」「-1」）抛 `RuntimeError` 且消息点名键。`test_bili_tools.py`：**T4** 响应帽——未设时 512 × 1024；设 100 时假响应的 `read` 收到 100。**T5** 非法值。**T6** 结果帽——未设时 16384；设 300 时列表被裁到 300 字节内并带 `truncated`。**T7** 非法值。
- sidecar，`test_browser.py`：**S1** 会话——不传参、未设时上限 4；设 2 时 2；显式传 3 时压过环境变量。**S2** 帽 2 时第三页被拒、第三个弹出页被关。**S3** 非法值。**S4** 三个截图读取函数——缺省与覆写。**S5** 帽 100 × 200 时裁剪为 (100, 200) 且结果带着这两个数。**S6** 字节帽 1000 时 1001 字节的截图被拒且消息带着 1000。**S7** 非法值（三个键各一次）。
- 微信 GUI，`test_agent.py`：**G1** 两个解析函数——缺省（对着字面缺省断言）；映射覆写。**G2** 非法值抛 `RuntimeError` 且点名键。**G3** `start_server` 在环境变量头帽 200 下启动，201 字节的请求头得 413。**G4** 环境变量请求体帽 100 下 `Content-Length: 101` 得 413 且请求体不被读取；显式参数压过环境变量。**G5** 纯解析函数以关键字参数为上限——同一条请求在帽 100 / 200 下请求头与请求体各自 413，在缺省帽下可解析（矩阵补出来的，§6）。
- **改指**：`test_agent.py:401` 与 `:493` 导入的常量改为 `agent.DEFAULT_MAX_AGENT_REQUEST_BYTES + 1`；直接调用 `parse_http_request` / `_parse_head` / `_read_request` 的既有用例传入两个上限。每条改指都要在报告里申报。

**4.2 纪律。** 每条读者用例由实现者自己做变异自检（把读取函数改回字面量、把校验删掉——用例必须红，还原后绿）。测试里不写解释性注释、不写片的编号；不新建测试文件；单元测试里不写 DDL。

**4.3 矩阵**（量到的表——按树各一个执行器、各一份行定义；§6 记每一跑）。锚点是交付代码的原文。

工具沙盒（`.omo/handoff/s5/rows_tool.py`，两个测试文件）：

| # | 变异 | 必须变红 |
|---|---|---|
| 1 | 正文帽的读取函数无视环境变量 | T1、T2、T3 |
| 2 | 正文帽的校验放行非正数 | T3 |
| 3 | 抓取读回字面量 8192 | T2 |
| 4 | 响应帽的读取函数无视环境变量 | T4、T5 |
| 5 | 响应帽的校验放行非正数 | T5 |
| 6 | B 站抓取读回字面量 524288 | T4 |
| 7 | 结果帽的读取函数无视环境变量 | T6、T7 |
| 8 | 结果帽的校验放行非正数 | T7 |
| 9 | 结果裁剪读回字面量 16384 | T6 |
| 10 | 正文帽的缺省被改 | T1、`test_body_truncated_at_8kb` |
| 11 | 响应帽的缺省被改 | T4 |
| 12 | 结果帽的缺省被改 | T6 |

浏览器 sidecar（`rows_sidecar.py`，一个测试文件）：

| # | 变异 | 必须变红 |
|---|---|---|
| 1 | 标签页帽的读取函数无视环境变量 | S1、S2、S3 |
| 2 | 标签页帽的校验放行非正数 | S3 |
| 3 | `PlaywrightContext` 的构造器读回字面量 | S2 |
| 4 | `BrowserSession` 的构造器读回字面量 | S1、S2、S3 |
| 5 | 截图宽的读取函数无视环境变量 | S4、S5、S7 |
| 6 | 截图高的读取函数无视环境变量 | S4、S5、S7 |
| 7 | 截图字节的读取函数无视环境变量 | S4、S6、S7 |
| 8 | 截图宽的校验放行非正数 | S7 |
| 9 | 截图高的校验放行非正数 | S7 |
| 10 | 截图字节的校验放行非正数 | S7 |
| 11 | 宽的裁剪读回字面量 1920 | S5 |
| 12 | 高的裁剪读回字面量 4096 | S5 |
| 13 | 体积比较读回字面量 6291456 | S6 |
| 14 | 标签页帽的缺省被改 | S1、`test_popup_cap_closes_excess`、`test_open_page_cap_enforced` |
| 15 | 截图宽的缺省被改 | S4、`test_screenshot_full_page_capped` |
| 16 | 截图高的缺省被改 | S4、`test_screenshot_full_page_capped` |
| 17 | 截图字节的缺省被改 | S4、`test_screenshot_oversize_image_rejected` |

微信 GUI（`rows_gui.py`，一个测试文件）：

| # | 变异 | 必须变红 |
|---|---|---|
| 1 | 请求体帽的解析函数无视环境变量 | G1、G2、G4 |
| 2 | 请求体帽的校验放行非正数 | G2 |
| 3 | 请求头帽的解析函数无视环境变量 | G1、G2、G3 |
| 4 | 请求头帽的校验放行非正数 | G2 |
| 5 | `start_server` 给请求体帽传字面量而不解析 | G4 |
| 6 | `start_server` 给请求头帽传字面量而不解析 | G3 |
| 7 | 请求体的比较读回字面量 | G4、G5 |
| 8 | `parse_http_request` 的请求头比较读回字面量 | G5 |
| 9 | `_read_request` 的请求头比较读回字面量 | G3 |
| 10 | 请求体帽的缺省被改 | G1 |
| 11 | 请求头帽的缺省被改 | G1 |

G5 是矩阵补出来的一条用例（§6）。

## 5. 不在本片

计时类的十八个常量（裁决 `docs/plans/hardcoded-limits-verdicts.md:17` 判保持）；后端的六登记面（§2.4——这九个键不是后端的键）；跨树约束的代码校验（§2.1——隔离，只能写在说明里）；三个 Dockerfile、入口脚本、CI 与各树的 pixi / pyproject（§2.6）。

## 6. 状态

**状态。** Delivered on `affd336`，补了一条用例后量矩阵于 `7516ead`——三棵树四十行全部一致；两轮评审 FAIL 的八条已改正（两处文档 `51b6019`，本书 `3ebb231`、`ae4008c` 与 `1642daa`）；三轮评审 PASS，它的一条 P3 已改。修前实测于 `a08b4de`（`/tmp/opencode/s5-probe/probe_pre.log`）；钉点由一次调研取齐（`/tmp/opencode/s5-probe/pins.md`），书里引用的每一行在入册前由核对脚本对树核过。

**交付。** 实现者（category deep；报告 06:59 导出）留下十九个文件未提交——`git diff --stat` 与提交 `affd336` 的统计同为 709 行增、85 行删——恰好是 §3 白名单的十九个、没有新文件。它的报告照原样存自其会话的末条：`.omo/handoff/s5/impl-report.md`（`wc -l` 66，`REPORT:` 在第 1 行、上面没有推理块；导出 133 条消息，报告在最后一条 `message-132`；导出里没有被拒的确认）。它申报了八处断言改动（两处常量导入改为 `agent.DEFAULT_…`、六处直接调用传入两个上限）与一处非断言修补（恢复 `test_agent.py` 里被删的 `wire_models` 导入别名——`test_dead_code_removed` 用到它）；对六条读者用例（T1、T4、T6、S1、S4、G1）各做了两种变异自检（读回缺省字面量、删校验），红→绿。**一处与书的偏差，它如实报了**：弹出页上限在 `PlaywrightContext` 的构造期解析（`browser.py:623` 的读者在那个类上，不在会话上）——§2.2 只点了会话；树为准。它没有跑 `docker compose config`（不在它被允许的命令里），只做了 YAML 解析；主 Agent 补跑：主 compose 在两个必填 token 给了占位值后 rc 0，微信 GUI 的 compose rc 0，渲染出的配置带着九个键与缺省（`gatesC/compose-main.log`、`gatesC/compose-wechat.log` 为空即无错）。

**矩阵抓到的两处缺口与修补。** 微信 GUI 这一遍的首跑（`run-gui-1`，基线 34）十一行里四行不一致：第 1、3 行多红了 G2（读取函数无视环境变量时非法值用例不抛——必红列补上）；**第 8 行（`parse_http_request` 的请求头比较读回字面量）没有任何用例变红；第 10、11 行（两个缺省被改）G1 没有红**——G1 是对着常量断言的，而纯解析函数自己那处比较只有一条 70_000 字节的绝对字面量用例经过。这是测试没钉住 §4.1 说它钉住的东西，不是必红列的事。主 Agent 续接实现者的会话失败（已清空）后新派一次（category quick；报告 `.omo/handoff/s5/fix-report.md`，`wc -l` 26，`REPORT:` 在第 1 行；导出 20 条消息，报告在 `message-19`，与存件逐字节相同）：`test_agent.py:373-374` 两条缺省断言改为对字面缺省（1_048_576、65_536），其后新增 G5（`:389`）——同一条请求在帽 100 / 200 下请求头与请求体各自 413、缺省帽下可解析；修补者自做两种变异自检（纯解析函数的比较换成字面量、`_parse_head` 的比较换成字面量）各红一次、还原后绿；它还纠正了主 Agent 提示词里的一处算术（请求头固定部分是 29 字节不是 30，乘数随之取 172）——主 Agent 的错。只动了这一个文件（提交 `7516ead`，27 行增、8 行删）。

**交付代码的落点**（`7516ead`）：`http_fetch.py`——环境变量名 `:76`、缺省 `:79`、抓取里的读 `:394`、读取函数 `:436`；`bili_tools.py`——缺省 `:190` 与 `:196`、读 `:630` 与 `:843`、读取函数 `:1300` 与 `:1319`；`browser.py`——缺省 `:187`、`:199`、`:205`、`:213`，两个构造器的解析 `:607` 与 `:774`，弹出页比较 `:645`，开页比较 `:814`，截图的三处读 `:1085-1087`，体积比较 `:1093`，四个读取函数 `:1251`、`:1270`、`:1289`、`:1308`；`agent.py`——环境变量名 `:113` 与 `:117`、缺省 `:115` 与 `:119`、两个解析函数 `:714` 与 `:740`、`start_server` 的覆盖参数 `:1129`、启动期的两处解析 `:1152` 与 `:1157`、流上限 `:1174`、请求体比较 `:874`、请求头比较 `:903` 与 `:1002`；`wire_models.py:28`（`__all__` 里已无旧名）。compose：`docker/docker-compose.yml:104`、`:106`、`:108`、`:147`、`:149`、`:151`、`:154`；`docker/docker-compose.wechat-gui.yml:55`、`:57`。文档：`tool-sandbox-agent/README.md:62-64`（环境变量表的三行）与 `:95`、`:112`；`browser-sidecar/README.md:78-81`（四行）与 `:111`、`:114`；`wechat-gui/README.md:69-70`（一轮评审后第 70 行补上了请求头键）；`docs/backend/tools-sandbox.md:25`、`:57`、`:76`、`:123`、`:124`、`:140`、`:206`（一轮评审后补上了键名）；`docs/backend/tools-browser.md:57`、`:60`、`:94`。后端镜像：`backend/src/packages/harness/tools/sandbox_models.py:250`、`backend/src/packages/harness/tools/sandbox.py:12`、`backend/src/packages/harness/tools/browser_models.py:616`。

**用例。** 十九条：`test_http_fetch.py:402`（T1）、`:409`（T2）、`:423`（T3）；`test_bili_tools.py:765`（T4）、`:778`（T5）、`:787`（T6）、`:803`（T7）；`test_browser.py:634`（S1）、`:648`（S2）、`:665`（S3）、`:1113`（S4）、`:926`（S5）、`:941`（S6）、`:1130`（S7）；`test_agent.py:371`（G1）、`:389`（G5）、`:414`（G2）、`:425`（G3）、`:443`（G4）。`test_agent.py:373-374` 是修补改的两条缺省断言。

**改指的两处**：首份报告申报的是 `test_agent.py:401` 与 `:493` 两处常量导入；**它写的第一处新行号「:419」不对——交付提交 `affd336` 上两处在第 498 与 590 行，补了用例的提交 `7516ead` 起在 `test_agent.py:517` 与 `:609`**（报告是导出的原件，不改；以树为准）。其余六处直接调用的改指由同一份报告申报（它的第 44 行）。

**评审一轮——FAIL（树 `30e5796`；P2 ×1、P3 ×5、零 P1；自报 15 次调用；导出 17 条消息、16 条带工具、47 个工具部件（`/tmp/opencode/s5-probe/recount-r1.log`）；结论不在末条的第一行——消息第 2 行起是推理块、到第 228 行闭合，里面夹着两份草稿（第 103、178 行各有一个结论），真正的报告从第 229 行开始；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/s5/oracle-round-1.md`（`wc -l` 302），与导出逐字节相同（`reports-identical.log`）。它判实了：范围、工具沙盒与 sidecar 的七个读取函数与校验（另两个键的读取在微信 GUI 的解析函数里）、微信 GUI 的解析链（三个 `environ` 命中都在解析路径之外）、DTO 类块未动（漂移门 53 项一致）、compose 九行、§1.10 的每一处（除下面第 1 条）、三条用例整读（T2、S2、G5）、测试差异的纪律扫描、三份行定义与矩阵各跑的日志、§6 逐数；它跑了三棵树的四个测试文件（97 / 65 / 35）与核对脚本。六条发现，每条对载体核实后处理：

1. **P2——`docs/backend/tools-sandbox.md:206` 只写了缺省没写键名**：实现者的报告说这一行点名了键，书里 §2.4 与 §1.10 也跟着说每一处都点名了——不实。*已改准*：那一行现在写着「16KB 上限（env `TOOL_SANDBOX_BILI_MAX_RESULT_BYTES` 覆写，缺省 16384）」；落点清单补上了它。
2. **P3——落点清单挑着写**：README 的新增行只写了首尾、四个读取函数只列了两个、开页比较没列。*已改准*：`:62-64`、`:78-81`、四个读取函数、`browser.py:814`。
3. **P3——§1.10 指着常量上方的 `#:` 注释行**（注释里没有数字）。*已改准*：改指常量行（`bili_tools.py` 的 `:188-189` 两行都有）。
4. **P3——`WECHAT_GUI_MAX_HTTP_HEADER_BYTES` 只在 compose 里**：书的 §2.4 说登记面有该树的 README 与后端文档。*已改准两处*：`wechat-gui/README.md:70` 的 413 一句补上了请求头键与缺省；§2.4 写准——微信 GUI 的两个键在后端文档里只有状态码。
5. **P3——实现者报告里一处改指的新行号写错**（「:419」，树上在 `:498`）；书照抄了申报。*已改准*：上面 *改指的两处* 那一句写明。
6. **P3——章节号从 §4 跳到 §6。** *已改准*：补了 §5「不在本片」。

它列为未核：T2、S2、G5 之外的十五条用例逐行；compose 渲染配置里九行之外的部分；定向跑的九个文件数（108 条核了）；修前的 `git diff --stat` 与基线三个数同上一片入仓时相同这一句；`gatesA*` / `gatesB` / `gatesD` 与探针；没有重跑任何门禁。**两处文档改后门禁重跑过**（`/tmp/opencode/s5-probe/gatesE/`；退出码在主 Agent 的终端里，由 `gatesE/rc.log` 承载——六个全 0）：后端 `docs-truth`、`doc-counts`、todo、文案钉全 0；微信 GUI 树 `tests-unit` 156 条（README 不被测试读，仍然跑了）；根门禁在一轮记录入册后 0（哈希根 942 一致）。**代码与测试未动**；两处文档各改了一句。

**评审二轮——FAIL（树 `ae4008c`；P2 ×1、P3 ×1、零 P1；自报 11 次调用；31 个工具部件、10 条带工具的消息、共 11 条（`/tmp/opencode/s5-probe/recount-r2.log`）；结论不在末条的第一行——第 2 行到第 175 行是一个推理块，`VERDICT: FAIL` 在第 176 行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/s5/oracle-round-2.md`（`wc -l` 230），与导出逐字节相同。它逐条读树核实了六条修正、一轮记录的每一个数、§6 的状态句；跑了核对脚本（交付态 103 个行号引用、书里 315 处引用对齐）与微信 GUI 的测试文件（35 条）。两条发现，每条对载体核实后处理：

1. **P2——一轮记录里「它判实了」那一句把工具沙盒与 sidecar 的读取函数写成了九个**：那两棵树只有七个（1 + 2 + 4），另两个是微信 GUI 的解析函数——与本书自己的落点清单矛盾。*已改准*：七个。
2. **P3——书的开头与 §6 各有一段状态，开头那段没跟着一轮评审改**，两段说的不是一回事。*已改准*：两段都写上了评审的进展。

它列为未核：核对脚本的退出码没有单独打印；§1.10 里它没打开的几行（一轮已核）；§5 引用的裁决行 `docs/plans/hardcoded-limits-verdicts.md:17`；一轮列为未核的一切仍然未核；没有跑任何门禁。**代码、测试与文档都未动**；只改了本书。

**评审三轮——PASS（树 `1642daa`；P3 ×1、零 P1、零 P2；自报 12 次调用——正落在落笔线上；26 个工具部件、7 条带工具的消息、共 8 条（`/tmp/opencode/s5-probe/recount-r3.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/s5/oracle-round-3.md`（`wc -l` 47），与导出逐字节相同。它核实了二轮的两条修正（七个读取函数对着 `grep` 数过；两段状态的算术——六加二为八、一处在文档七处在本书）、门禁那句的每个载体（并按文件时间排出：每个被点名的门禁的日志都晚于那两处文档的提交；根门禁的日志晚于一轮记录的入册）、二轮记录逐数、一轮六条修正里的三条、核对脚本（交付态 103 个行号引用；`checker rc=0`）。一条 P3：二轮记录里对一轮那条发现的转述照抄了评审者的定位「第一句」——出错的句子是一轮记录里的第三句。*已改准*（上面二轮记录的第 1 条）。它列为未核：那些门禁的退出码（日志只以通过行结尾——退出码在主 Agent 的终端里，由 `gatesE/rc.log` 与 `gatesF/rc.log` 承载）；二轮记录入册后有没有跑门禁（跑了——todo、`docs-truth`、`doc-counts`、文案钉与根门禁，五个全 0，`gatesF/rc.log`）；前两轮列为未核的一切。

**通过轮。** 第三次派出，评审树 `1642daa`；它覆盖的代码在 `affd336` 与 `7516ead`、文档修正在 `51b6019`。通过轮之后树只因本书改动；此后只在拉取请求开出来之后因台账的切片记录再变。

**已核。**（`/tmp/opencode/s5-probe/gatesC/rc.log`，二十七个退出码全 0：三棵树各四道 + 后端与根十三道 + compose 两道；修补后微信 GUI 树的四道在 `gatesC/gui2.rc`，四个全 0）工具沙盒 `tests-unit` 135 条、sidecar 137 条、微信 GUI 155 条 → 修补后 156 条；后端定向 108 条（九个文件）；后端全量带覆盖率 4653 条、24 组；基线 260 文件 12917 / 987（与上一片入仓时相同——后端测试未动）；todo、文案钉 71、根门禁（哈希根 942 一致；漂移门）。`affd336`：19 文件、709 / 85；`7516ead`：1 文件、27 / 8。

**矩阵**（`7516ead`；三份行定义、三个执行器，各自在沙盒里装该树的环境；每跑的锚点核对与基线分目录存 `run-<树>-<跑>-*`）。工具沙盒十二行：首跑（`run-tool-1`，基线 97）七行一致——第 1、4、7 行多红了非法值用例，第 10、12 行列的两条旧用例（恰好 8192 字节不截断的那条、断言结果不超过 16384 字节的那条）只钉单侧边界、缺省调大仍绿，从必红列拿掉；第二跑十二行一致；在 `7516ead` 上重跑（`run-tool-3`）十二行一致——第 1 行三红，第 4、7、10 行各两红，其余八行各一红。sidecar 十七行：首跑（`run-sidecar-1`，基线 65）十一行一致——第 1、4、5、6、7 行多红了非法值用例（第 4 行还有经会话开页的 S2），第 17 行多红了旧的「超 6 MiB 受控失败」用例；第二跑十七行一致；重跑（`run-sidecar-3`）十七行一致——第 1、4、5、6、7、14 行各三红，第 15、16、17 行各两红，其余八行各一红。微信 GUI 十一行：首跑四行不一致（上面两处缺口）；修补后第二跑（`run-gui-2`，基线 35）十一行一致——第 1、3 行各三红，第 7 行两红，其余八行各一红。每一行都报告真实树未被碰。
