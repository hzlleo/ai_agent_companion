# 债项 T12：注释门对测试面豁免——任务书

**状态。** 已写出，未实现。修前实测于 `d2cfcb7`（`/tmp/opencode/t12-probe/probe_pre.log`、`facts.log`），清单由一次调研与主 Agent 的探针取齐（`.omo/handoff/t12/inquiry.md`、`/tmp/opencode/t12-probe/missing_350.md`），设计由一次架构咨询定下（`.omo/handoff/t12/design.md`，报告在其第一行起、共 109 行），本书引用的每一行在入册前由核对脚本对树核过。

**一片一句话。** 用户拍板乙（`docs/LEDGER.md:259`、债表行 `docs/LEDGER.md:4942`）：中文注释门不再对测试面整树豁免——测试文件里的容器类也要中文 docstring，逐处手写、禁脚本批量改写；独立切片。今天：门禁在扫描前把每个测试文件整个丢掉（`scripts/check_chinese_comments.py:286`、`:290`），全树 350 个 `Test*` 容器类没有文档串（`probe_pre.log`：`Test* classes missing=350`）。

## 1. 修前实测（`d2cfcb7`）

**1.1 门禁是什么。** `scripts/check_chinese_comments.py` 的模块文档串第一行写着它扫「非测试源码」（`:2`），扫描范围一行写着 `backend/src`「排除 src/tests/」（`:7`），豁免条款一行（`:15`、`:16`）。它扫七棵树（`_TREE_ROOTS` `:61` 起：backend `:62`、tool-sandbox `:63`、browser-sidecar `:67`、wechat-gui `:71`、scripts `:72`、frontend `:73`）；只有前端按前端后缀扫（`_TREE_SUFFIXES` `:83`、`_FRONTEND_SUFFIXES` `:88`），其余按 Python 源码。测试文件的识别在 `_is_test_file`（`:95`）：名字是 `conftest.py`、以 `test_` 开头或以 `_test.py` 结尾（`:96`），或前端的四种测试后缀（`:98`），或路径的任一目录段是 `tests` / `testing` / `test`（`:100`）；标记元组在 `_TEST_MARKERS`（`:91`）与 `_TEST_FILE_NAMES`（`:92`），其上方一条注释写着整树豁免（`:90`）。过滤发生在 `_iter_tree_files`（`:281`）的两处产出点（`:286`、`:290`）——豁免的文件从不进任何检查。类的规则只有两条，在 `_check_class`（`:423`）：名字以下划线开头的类跳过（`:424`），其余必须有 docstring（`:429`）且含至少一个汉字（`:431`；`_has_cjk` `:103`）——没有长度、首行或段落要求；它随后递归进方法（`:432-434`，走 `_check_function` `:361`）。`_check_module`（`:437`）对生产文件查模块 docstring（`:449-453`）、顶层函数与类（`:454-458`）和编号残留规则（`:459`，`_check_metadata_codes` `:249`）；嵌套类在任何模式下都看不见（循环只走顶层）。入口 `main`（`:462`）按树迭代（`:485-487`），汇总行打印 `files / modules / classes / functions / violations / hints / skips` 七个字段（`:492-494`），有违规返回 1（`:504`）。违例行的格式在 `add_violation`（`:308`：相对路径、行号、种类、名字、说明；相对化用 `_REPO_ROOT` `:307`）。接线：`backend/pixi.toml:162` 的 `comment-gates` 任务不带参数；根 `pixi.toml:71` 把它排在 `gates` 链的第一位。门禁没有基线文件，也没有任何自测——仓库里没有 `test_check_chinese*`；唯一提到它的脚本是 `scripts/noqa_freeze_check.py:38` 与 `:138`（登记它自带的四处 `# noqa`）。

**1.2 今天的缺口（门禁自己的口径）。** 主 Agent 的探针 `/tmp/opencode/t12-probe/probe_pre.py` 复用门禁的 `_check_class` 所用的两个谓词（`ast.get_docstring` 与 `_has_cjk`），对每棵树里 `_is_test_file` 为真的 Python 文件逐类量：**350 个顶层公开类缺合规的 docstring，分布在 79 个文件**（`probe_pre.log`：`Test* classes missing=350 | public classes missing=350 | files=79`）——后端 279 处 / 69 个文件、工具沙盒 35 处 / 5 个、浏览器 sidecar 36 处 / 5 个（`[inventory:backend]`、`[inventory:tool-sandbox]`、`[inventory:browser-sidecar]` 三行）；微信 GUI 沙盒与 scripts 树为零。缺的全是 `Test*` 类、全是缺 docstring（门禁给这种情形的违例说明是「缺少 docstring」，`scripts/check_chinese_comments.py:429`；公开辅助类零缺口——两个总数相同）；后端的 `Test*` 类共 299 个（`facts.log`：`of which Test*=299`），其中 20 个已经带了 docstring。四个测试目录之外名字像测试的 Python 文件只有一个（`backend/src/conftest.py`，`facts.log`），它没有缺口。调研的清单（`.omo/handoff/t12/inquiry.md`，全文 `/tmp/opencode/t12-probe/inventory.md`）另量到：嵌套类 47 个、没有 `Test*`；`Test*` 类里有 10 个公开方法缺 docstring；三棵沙盒树没有自己的门——同一个脚本扫它们；前端没有任何注释 lint。

**修前探针**（`probe_pre.log`）：往 `backend/src/tests/unit/` 放一个临时测试文件（无 docstring 的 `Test*` 类、带中文 docstring 的 `Test*` 类、无 docstring 的辅助类、无 docstring 的模块与函数各一），走门禁的真实入口 `main(["--tree", "backend"])`——门禁 exit 0、零条违例点名它：**无 docstring 的 `Test*` 类被整个文件豁免放过**。同一时刻门禁全树 exit 0，汇总行 `files=415 modules=304 classes=791 functions=1339 violations=0 hints=25 skips=150`。前端的 `frontend/src` 下有 89 个测试命名的 TypeScript 文件（`facts.log` 第一行）。

**1.3 先例。** 门禁脚本的测试住在 `backend/src/tests/unit/test_*_gate.py`，加载方式以 `test_assertion_freeze_gate.py` 为准：模块 docstring 写明经 importlib 从仓库 `scripts/` 直接加载、不依赖 `chdir` 与子进程（`:3`），`REPO_ROOT` 取到第五层父目录（`:18`），加载时先把模块登进 `sys.modules` 再执行（`:34`、`:35`——带字符串注解的 dataclass 需要它），用例全异步（`:42`、`:52`）。既有的合规类 docstring 是一句话的行为陈述，例如 `test_tg_client.py:583`；方法级的 docstring 已经逐条写着每个用例钉住的行为，例如 `test_core_logging.py:58`、`:74`、`:92`。

**1.4 陈述这条豁免的说法。** 门禁的模块 docstring三处（`scripts/check_chinese_comments.py:2`、`:7`、`:15-16`）与那条注释（`:90`）；两份文档的门禁行——`docs/README.md:37` 与 `docs/test-strategy/README.md:17`——今天为真但没有范围从句；台账的缓解行（`docs/LEDGER.md:5012`）与债表行（`:4942`）；拍板行（`:259`）带着当时的估计「约 264 处」。

## 2. 设计（架构咨询定下；每条附理由）

**2.1 范围：三棵 Python 树全量。** 理由：七棵树是同一次遍历（`scripts/check_chinese_comments.py:281`），只做后端就得按树再开一条豁免——它的唯一作用是让缺陷在两棵没有自己的门的沙盒树里活着；拍板写的是全量、没有限定树。

**2.2 规则的形：测试文件的每个顶层公开类。** 拍板的原话是连 `Test*` 容器类也要——它点名的是被查出缺的东西，不是一份排他的名单；两种形今天要求的都是同一批 350 个类，而「公开类」直接复用生产的谓词（`scripts/check_chinese_comments.py:424` 起的那段），不需要按名字前缀开特例，也堵掉最便宜的躲法（给类改名）。**四项对测试文件仍不查**，写进门禁的 docstring：模块 docstring；函数与方法（那 10 个公开方法照旧合法）；嵌套类（任何模式下都看不见）；编号残留规则（它的检查面是 299 个测试文件的全部注释——没量过）。

**2.3 门禁的代码形：路由，不再豁免。** 本节与 §2.4 的裸行号都指 `scripts/check_chinese_comments.py`。`_iter_tree_files` 去掉两处过滤（`:286`、`:290`），`main`（`:485-487`）对每个文件路由：不是测试文件 → `_check_module`；测试文件且是 `.py` → 新的 `_check_test_module`；测试文件且不是 `.py` → 什么都不做。**第三支不可省**：`_is_test_file` 也匹配前端的四种测试后缀（`:98`），`frontend/src` 下那 89 个 TypeScript 文件若被送去 `ast.parse`，门禁会以 89 条语法错误变红。`_check_test_module` 约十五行：`files` 与新增的 `test_files` 各加一，读与解析经一个小的 `_parse_module`（与 `_check_module` `:442-447` 共用、不复制），然后对顶层每个 `ClassDef` 调 `_check_class(..., methods=False)`——给 `_check_class` 加一个关键字参数 `methods: bool = True`，只守护方法递归那个循环（`:432-434`）；公开谓词（`:424`）、计数（`:426`）与两条规则（`:429`、`:431`）在两种模式下是同一段代码。不调 `_check_metadata_codes`。汇总行在 `skips=` 之后追加一个字段 `test_files=<n>`（没有东西解析这一行——`scripts/` 里 `violations=` 只出现在门禁自己的打印 `:494`）；只有生产代码才会计数的四个字段 `modules / functions / hints / skips` 前后必须读数相同——一条免费的回归神谕；`classes` 应当恰好增加 586、`files` 恰好增加 299（`facts.log` 的 `[all]` 行：299 个测试文件、586 个顶层公开类）。不改名：`_is_test_file` 仍然回答它的名字问的问题，没有别的脚本导入这三个名字；变得不真的是散文（§2.7）。

**2.4 门禁的守卫用例（新文件 `backend/src/tests/unit/test_check_chinese_comments.py`，八条，全部经 `main` 驱动）。** 加加载照 §1.3 的先例（登进 `sys.modules` 再执行）。驱动用 `main(["--tree", "guard"])`，一个助手用 `monkeypatch` 同时把 `_REPO_ROOT` 指到 `tmp_path`、把 `_TREE_ROOTS` 换成 `{"guard": ["src"]}`（违例行要相对化 `:307`——临时树若挂在真仓库根下，第一条违例就抛 `ValueError`）；违例解析成（路径、行、种类、名字），汇总行解析成键值。八条：

- C1 测试文件里无 docstring 的类变红：模块与方法也无 docstring，`class TestFoo:` 无——exit 1、恰一条元组指向该类所在行；不钉中文说明文字。
- C2 测试文件里只有英文 docstring 的类变红：`"""Tests foo."""` → exit 1、同一条元组。
- C3 测试文件里带中文 docstring 的类是绿的且被计数：exit 0、零条元组、解析出的 `test_files == 1`；不钉字段顺序或别的字段。
- C4 测试文件只查顶层公开类：无模块 docstring；公开 `helper()` 无；`class TestFoo:` 带中文 docstring、一个无 docstring 的方法、一个无 docstring 的嵌套类；`class _Helper:` 无 docstring、带一个无 docstring 的公开方法——exit 0、零条元组、`hints == 0`。
- C5 生产文件的规则不变：`src/app/x.py`——无模块 docstring；`class Foo:` 无；`class Baz:` 只有英文；`def bar()` 无；`class _Skip:` 无（其公开方法无）——元组集合恰为 {模块、类 Foo、类 Baz、函数 bar}，`test_files == 0`；助手先断言 `_is_test_file(tmp_path / "src" / "app" / "x.py")` 为假（前提）。
- C6 测试文件里名字不带 Test 的公开类也要 docstring：`class FakeClock:` 无、`class TestFoo:` 有 → 恰一条元组指向 `FakeClock`。这条钉 §2.2。
- C7 `_is_test_file` 的真值表（直接调用）：真——`a/tests/b/helper.py`、`a/testing/x.py`、`a/test/x.py`、`a/b/conftest.py`、`a/b/test_x.py`、`a/b/x_test.py`；假——`a/app/x.py`、`a/app/tests_helper.py`、`a/b/conftest_extra.py`。函数不变，这张表防止路由集合缩回 `tests/` 目录。
- C8 前端的测试文件不在检查面内：`_TREE_ROOTS = {"frontend": ["src"]}`（真实后缀）、`src/x.test.ts` 里是 TypeScript 语法——exit 0、零条元组、`test_files == 0`。

不在单元套件里跑真实树上的 `main([])`：门禁本来就在 `gates` 里扫真实树，单元用例只会重复它、把套件耦合到 299 个文件上、每次多花几秒；真实树的证明放在门禁那一提交的证据里（全树 exit 0 且 `violations=0 hints=25 skips=150`、`modules=304 functions=1339` 不变，加探针的 `--fixed` 读法）。在 `d2cfcb7` 上 C1、C2、C6 为红，C3 只在计数器上为红（文件被丢掉所以 exit 0）；C4、C5、C7、C8 前后都绿。

**2.5 350 处怎么手写、怎么核。** 五个实现者并行，文件清单互不相交：`/tmp/opencode/t12-probe/split_t12.py` 用探针自己的逐文件读数（在 `d2cfcb7` 上重跑，不取调研手写的清单）、把 79 个路径按字节序排好、后端 69 个文件切成四段连续区间（每段的类数尽可能接近 70）、沙盒 10 个文件是第五段——同一条排序清单上的连续切分不可能重叠；清单在 §3。每个实现者读每个类的用例，写一行中文 docstring，范本是 `test_tg_client.py:583`（主语、用例钉住什么、边界，一行）；不写脚本、不做别的改动、不提交；报告逐类列出它读过的用例名。**实现者的简报必须禁止**：任何生成器（`sed`、`perl -pi`、`awk`、`re`、走 AST 的脚本、模板工具、全工程查找替换、对文件跑格式化器的修复模式）；整文件重写——每个类一处定点编辑，docstring 是类体的第一条语句；两条 docstring 只差类名、文件名或数字；从类名就能推出的 docstring（某类的测试、某类的单元测试、某类的用例集这类）；机械拼接或转述方法 docstring；点到类自己三个以上的标识符；Google 段落与第二行；台账编号与坐标（`T\d+`、`S\d`、`R\d`、`G\d+`、`D\d+`、`P\d+`、`chunk \d`、切片、拍板、台账、LEDGER、日期）；碰任何已经有 docstring 的东西（那 20 个合规类、假件、方法、模块）、那 10 个公开方法、导入、空行、顺序、`__all__`、行尾、编码；清单之外的任何文件；任何改变索引或历史的 git 命令；顺手修既有的失败；安装任何东西；没读就写。

主 Agent 的核验（`/tmp/opencode/t12-probe/verify_docstrings.py`，全部机械、全部只读，自检过——`selftest-*.log`）：(α) 探针的清单归零；(β) 每个改动文件对基线提交——AST 去掉类 docstring 后两棵树等价（模块 docstring、代码、导入、空行的改动都算差）、`git diff --numstat` 读作该文件的类数处插入 / 0 处删除（全部 350 / 0）、按名字与基准清单 `missing_350.md` 逐一对上（新增恰为那 350 个、改动 0、删除 0——保护那 20 个合规类）；(γ) 归一化后唯一——去掉类名、文件名主干、类自己的标识符、数字与非汉字之后，归一形互不相同、至少剩十个汉字、回声的类内标识符至多两个、同一段里开头四个字相同的不得超过四分之一（原样的唯一性不够：同一句话抄 350 遍也唯一）；(δ) 不带台账编号；(ε) 评审抽样——每个实现者从它清单的**末尾**抽（疲劳落在末尾），加机械检查点名的每一条；评审者对着类的方法 docstring 读。每条新增 docstring 还必须是单行字符串常量且是类体的第一条语句。每个 docstring 提交之后主 Agent 自己跑一次根 `gates`（断言基线的摘要是 AST 摘要，docstring 不会让它红——但实现者只跑自己文件的测试与 lint）。沙盒那一路不需要 docker（各树的 `tests-unit` 是封闭的，另有 `lint` 与 `typecheck` 任务）；简报写明：不安装任何东西，环境缺失就在报告里写明未跑。手写本身不可证；可证的是这一整套的并：零删除、恰 350 条单行类 docstring、归一化后唯一、无编号、一次分层抽读——机械过程能担保的到此为止。

**2.6 提交的顺序。** 任务书 → 五个 docstring 提交（顺序随意；每一个在旧门禁下都是绿的——旧门禁从不看测试文件）→ 门禁那一提交 → 记录。沙盒的 docstring 在 docstring 提交里先行、不进门禁那一提交：两种顺序都绿，先行让门禁提交只剩逻辑 + 守卫 + 文档行，它的矩阵跑起来可读，也让沙盒的 docstring 走同一套核验。门禁那一提交带两样：断言基线对新守卫文件的并入（基线外的新测试文件在评审并入之前是红的——`test_assertion_freeze_gate.py:42` 钉着这条语义）与两份文档的门禁行（§2.7）——它们在那一提交才改变真值。不提交红的守卫：`d2cfcb7` 上哪几条为红记在 §2.4，分支因此可二分——门禁提交之前在旧门禁下绿、之后在新门禁下绿。

**2.7 要改准的说法。** `scripts/check_chinese_comments.py:2` 的「非测试源码」→ 全部 Python 源码（测试文件只查顶层公开类）；`:7` 的「排除 src/tests/」→ 含 `src/tests/`（走精简检查面）；`:15-16` 的豁免条款 → 测试文件（路径含 `tests/` / `testing/` / `test/` 目录，或 `test_*.py` / `*_test.py` / `conftest.py`）只查顶层公开类的 docstring（存在 + 中文）；模块 docstring、函数 / 方法、嵌套类与编号残留规则不查；前端测试文件不在检查面内——顺带让这句话与 `_is_test_file` 真正匹配的东西一致；`:20-21` 的存在性规则末尾加一句——测试文件只要求公开类；`:90` 的注释 → 测试文件识别——路由到测试文件检查面（只查顶层公开类），不再整树豁免。`docs/README.md:37` 与 `docs/test-strategy/README.md:17` 的门禁行各加范围从句。台账：债表行（`docs/LEDGER.md:4942`）在决策列追加落地日期与实测的 350 处 / 79 文件（原估约 264）、状态列在合并时改；缓解行（`:5012`）随本片了结；拍板行（`:259`）原样保留——它是 2026-12-05 那张表的一行，记的是当时的估计。

**2.8 记下、不折进本片的风险。** `_is_test_file`（`scripts/check_chinese_comments.py:100`）看的是绝对路径的每一段：仓库若检出在名为 `test` / `tests` / `testing` 的目录下，每个文件都会被当成测试文件——今天这让门禁悄悄变空，收窄后它把生产代码送去宽松的那条检查；`test_files=` 字段让它在汇总行里可见，C5 的助手断言前提；修它（只匹配 `_REPO_ROOT` 之下的段）是一行的行为改动，属于另一片。Ruff 的 E501 可能把一个汉字算两列（未核）——实现者收紧措辞、绝不折行。`scripts/noqa_freeze_check.py:38` 钉着门禁的四处 `# noqa`：这次改动不许需要第五处。七十个类一路写下来质量会衰减——杠杆是末尾偏置的抽样与归一化唯一性，不是更多的人。

## 3. 白名单

**门禁与其守卫**：`scripts/check_chinese_comments.py`、`backend/src/tests/unit/test_check_chinese_comments.py`（新）、`scripts/.assertion_baseline.json`（评审后并入新文件）。

**文档**：`docs/README.md`、`docs/test-strategy/README.md`、`docs/LEDGER.md`、本书。

**手写 docstring 的 79 个文件**（`/tmp/opencode/t12-probe/lists.md`；括号内是该文件的类数）——第一路 23 个文件 / 69 处：

- `backend/src/tests/integration/test_core_wiring.py`（1）
- `backend/src/tests/unit/test_admin_auth.py`（2）
- `backend/src/tests/unit/test_app_browser_sidecar_lifespan.py`（1）
- `backend/src/tests/unit/test_app_channels_lifespan.py`（5）
- `backend/src/tests/unit/test_app_douyin_channels_lifespan.py`（2）
- `backend/src/tests/unit/test_app_duty_lifespan.py`（3）
- `backend/src/tests/unit/test_app_qq_channels_lifespan.py`（4）
- `backend/src/tests/unit/test_app_sandbox_lifespan.py`（1）
- `backend/src/tests/unit/test_app_search_lifespan.py`（3）
- `backend/src/tests/unit/test_app_sms_forwarder_lifespan.py`（2）
- `backend/src/tests/unit/test_app_wechat_gui_channels_lifespan.py`（3）
- `backend/src/tests/unit/test_app_wecom_channels_lifespan.py`（2）
- `backend/src/tests/unit/test_app_whatsapp_lifespan.py`（2）
- `backend/src/tests/unit/test_channel_router.py`（4）
- `backend/src/tests/unit/test_channels_models.py`（2）
- `backend/src/tests/unit/test_channels_qq_api.py`（5）
- `backend/src/tests/unit/test_channels_sms_forwarder_api.py`（6）
- `backend/src/tests/unit/test_channels_whatsapp_api.py`（5）
- `backend/src/tests/unit/test_chat_tool_loop.py`（5）
- `backend/src/tests/unit/test_core_background_tasks.py`（3）
- `backend/src/tests/unit/test_core_context.py`（3）
- `backend/src/tests/unit/test_core_dtos.py`（3）
- `backend/src/tests/unit/test_core_enums.py`（2）

第二路 17 个文件 / 72 处：

- `backend/src/tests/unit/test_core_errors.py`（7）
- `backend/src/tests/unit/test_core_i18n.py`（3）
- `backend/src/tests/unit/test_core_logging.py`（10）
- `backend/src/tests/unit/test_core_thread_pool.py`（5）
- `backend/src/tests/unit/test_core_time_utils.py`（4）
- `backend/src/tests/unit/test_duty_settings.py`（4）
- `backend/src/tests/unit/test_inbound_workers.py`（2）
- `backend/src/tests/unit/test_intent_matcher.py`（4）
- `backend/src/tests/unit/test_intent_service.py`（3）
- `backend/src/tests/unit/test_intent_shortcut_wiring.py`（3）
- `backend/src/tests/unit/test_look_at_api.py`（1）
- `backend/src/tests/unit/test_look_at_service.py`（3）
- `backend/src/tests/unit/test_persona_voice_profile.py`（1）
- `backend/src/tests/unit/test_qq_adapter.py`（5）
- `backend/src/tests/unit/test_qq_client.py`（6）
- `backend/src/tests/unit/test_qq_runner.py`（4）
- `backend/src/tests/unit/test_qq_webhook.py`（7）

第三路 13 个文件 / 67 处：

- `backend/src/tests/unit/test_rhythm_core.py`（4）
- `backend/src/tests/unit/test_rhythm_service.py`（3）
- `backend/src/tests/unit/test_rhythm_settings.py`（4）
- `backend/src/tests/unit/test_search_api.py`（7）
- `backend/src/tests/unit/test_search_clients.py`（2）
- `backend/src/tests/unit/test_search_registry_admin.py`（4）
- `backend/src/tests/unit/test_search_service.py`（5）
- `backend/src/tests/unit/test_search_settings.py`（3）
- `backend/src/tests/unit/test_search_tool.py`（2）
- `backend/src/tests/unit/test_sms_forwarder_runner.py`（6）
- `backend/src/tests/unit/test_tg_client.py`（7）
- `backend/src/tests/unit/test_tg_resend.py`（10）
- `backend/src/tests/unit/test_tg_runner.py`（10）

第四路 16 个文件 / 71 处：

- `backend/src/tests/unit/test_tools_browser_sidecar_client.py`（5）
- `backend/src/tests/unit/test_tools_browser_sidecar_registry.py`（3）
- `backend/src/tests/unit/test_tools_browser_sidecar_settings.py`（3）
- `backend/src/tests/unit/test_tools_sandbox_bili.py`（3）
- `backend/src/tests/unit/test_tools_sandbox_client.py`（5）
- `backend/src/tests/unit/test_tools_sandbox_registry.py`（3）
- `backend/src/tests/unit/test_tools_sandbox_settings.py`（3）
- `backend/src/tests/unit/test_voice_api.py`（3）
- `backend/src/tests/unit/test_voice_budget.py`（3）
- `backend/src/tests/unit/test_voice_clients.py`（2）
- `backend/src/tests/unit/test_voice_service.py`（5）
- `backend/src/tests/unit/test_voice_settings.py`（4）
- `backend/src/tests/unit/test_wecom_client.py`（7）
- `backend/src/tests/unit/test_wecom_models.py`（7）
- `backend/src/tests/unit/test_wecom_runner.py`（9）
- `backend/src/tests/unit/test_whatsapp_runner.py`（6）

第五路（沙盒）10 个文件 / 71 处：

- `docker/browser-sidecar/src/tests/unit/test_browser.py`（14）
- `docker/browser-sidecar/src/tests/unit/test_policy.py`（8）
- `docker/browser-sidecar/src/tests/unit/test_runtime.py`（4）
- `docker/browser-sidecar/src/tests/unit/test_server.py`（7）
- `docker/browser-sidecar/src/tests/unit/test_wire_models.py`（3）
- `docker/tool-sandbox-agent/src/tests/unit/test_bili_tools.py`（15）
- `docker/tool-sandbox-agent/src/tests/unit/test_http_fetch.py`（7）
- `docker/tool-sandbox-agent/src/tests/unit/test_runtime.py`（4）
- `docker/tool-sandbox-agent/src/tests/unit/test_server.py`（6）
- `docker/tool-sandbox-agent/src/tests/unit/test_wire_models.py`（3）

五路合计 79 个文件、350 处（`split.log` 第一行：`files=79 | classes=350`）。

## 4. 用例与矩阵

**4.1 用例。** 门禁的守卫八条（§2.4 的 C1–C8），全异步、经 `main` 驱动、临时树、不钉中文说明文字、不钉汇总行的字段顺序。手写的 docstring 不配新用例——它们由 §2.5 的机械核验与评审抽样证明。

**4.2 矩阵（量过之后填实测值）。** 十五行变异，十四行有必红的用例，一行接受不钉：

| # | 变异 | 必红 |
|---|---|---|
| 1 | 测试文件的检查去掉（`scripts/check_chinese_comments.py:286` 或 `:290` 留着过滤，或 `main` 不调 `_check_test_module`） | C1、C2、C6、C3（计数器） |
| 2 | `_is_test_file` 对测试文件返回假（文件进了 `_check_module`） | C4、C1（多出模块与方法的元组）、C3（计数器） |
| 3 | `_is_test_file` 对生产文件返回真 | C5 |
| 4 | 共享的谓词在两种模式下都收窄到 `Test*` | C6、C5（Foo 与 Baz 不再被点名） |
| 5 | `_is_test_file` 收窄到只有 `tests/` 目录 | C7 |
| 6 | 测试文件去掉中文谓词（只查存在） | C2 |
| 7 | 两种模式都去掉中文谓词 | C5（Baz 不再被点名） |
| 8 | 测试模式把 docstring 谓词取反 | C1、C3 |
| 9 | 测试文件留着方法递归 | C4 |
| 10 | 测试文件套用模块 docstring 规则 | C4 |
| 11 | 测试模式访问嵌套类 | C4 |
| 12 | 测试模式把私有类算进来 | C4 |
| 13 | 前端测试文件被路由到 Python 检查 | C8 |
| 14 | `test_files` 不递增，或对生产文件递增 | C3、C5 |
| 15 | `:290` 去掉过滤、`:286` 留着（文件根） | 不钉——两个文件根是写死的 `server.py`（`:65`、`:69`），接受 |

## 5. 不在本片

测试文件里的方法与函数的 docstring（那 10 个公开方法）；嵌套类；前端的注释 lint；编号残留规则对测试面；`_is_test_file` 按绝对路径逐段判定的修法（§2.8）；那 20 个已合规的类的措辞。

## 6. 状态

已写出，未实现。实现、门禁改动、矩阵与评审的记录在交付时写在这里。
