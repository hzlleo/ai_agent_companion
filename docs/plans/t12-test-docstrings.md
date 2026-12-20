# 债项 T12：注释门对测试面豁免——任务书

**状态。** Delivered on `8479fff`——五个 docstring 提交（350 处 / 79 个文件，逐处手写）之后门禁从豁免改成路由，九条守卫用例；矩阵十七行第二、三跑全部一致（首跑十四行，三行差在预填的必红列）；三轮评审各判过一次 FAIL（五条 + 两条 + 两条），全部改正；四轮评审 PASS，零条发现。修前实测于 `d2cfcb7`（`/tmp/opencode/t12-probe/probe_pre.log`、`facts.log`），清单由一次调研与主 Agent 的探针取齐（`.omo/handoff/t12/inquiry.md`、`/tmp/opencode/t12-probe/missing_350.md`），设计由一次架构咨询定下（`.omo/handoff/t12/design.md`，报告在其第一行起、共 109 行），本书引用的每一行在入册前由核对脚本对树核过。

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

**2.4 门禁的守卫用例（新文件 `backend/src/tests/unit/test_check_chinese_comments.py`，九条——设计的八条加一条交付时补的，八条经 `main` 驱动、C7 直接调用谓词）。** 加加载照 §1.3 的先例（登进 `sys.modules` 再执行）。驱动用 `main(["--tree", "guard"])`，一个助手用 `monkeypatch` 同时把 `_REPO_ROOT` 指到 `tmp_path`、把 `_TREE_ROOTS` 换成 `{"guard": ["src"]}`（违例行要相对化——`scripts/check_chinese_comments.py:307`；临时树若挂在真仓库根下，第一条违例就抛 `ValueError`）；违例解析成（路径、行、种类、名字），汇总行解析成键值。八条：

- C1 测试文件里无 docstring 的类变红：模块与方法也无 docstring，`class TestFoo:` 无——exit 1、恰一条元组指向该类所在行；不钉中文说明文字。
- C2 测试文件里只有英文 docstring 的类变红：`"""Tests foo."""` → exit 1、同一条元组。
- C3 测试文件里带中文 docstring 的类是绿的且被计数：exit 0、零条元组、解析出的 `test_files == 1`；不钉字段顺序或别的字段。
- C4 测试文件只查顶层公开类：无模块 docstring；公开 `helper()` 无；`class TestFoo:` 带中文 docstring、一个无 docstring 的方法、一个无 docstring 的嵌套类；`class _Helper:` 无 docstring、带一个无 docstring 的公开方法——exit 0、零条元组、`hints == 0`。
- C5 生产文件的规则不变：`src/app/x.py`——无模块 docstring；`class Foo:` 无；`class Baz:` 只有英文；`def bar()` 无；`class _Skip:` 无（其公开方法无）——元组集合恰为 {模块、类 Foo、类 Baz、函数 bar}，`test_files == 0`；助手先断言 `_is_test_file(tmp_path / "src" / "app" / "x.py")` 为假（前提）。
- C6 测试文件里名字不带 Test 的公开类也要 docstring：`class FakeClock:` 无、`class TestFoo:` 有 → 恰一条元组指向 `FakeClock`。这条钉 §2.2。
- C7 `_is_test_file` 的真值表（直接调用）：真——`a/tests/b/helper.py`、`a/testing/x.py`、`a/test/x.py`、`a/b/conftest.py`、`a/b/test_x.py`、`a/b/x_test.py`；假——`a/app/x.py`、`a/app/tests_helper.py`、`a/b/conftest_extra.py`。函数不变，这张表防止路由集合缩回 `tests/` 目录。
- C8 前端的测试文件不在检查面内：`_TREE_ROOTS = {"frontend": ["src"]}`（真实后缀）、`src/x.test.ts` 里是 TypeScript 语法——exit 0、零条元组、`test_files == 0`。

不在单元套件里跑真实树上的 `main([])`：门禁本来就在 `gates` 里扫真实树，单元用例只会重复它、把套件耦合到 299 个文件上、每次多花几秒；真实树的证明放在门禁那一提交的证据里（全树 exit 0 且 `violations=0 hints=25 skips=150`、`modules=304 functions=1339` 不变，加探针的 `--fixed` 读法）。在 `d2cfcb7` 上 C1、C2、C6 为红，C3 只在计数器上为红（文件被丢掉所以 exit 0）；C4、C5、C7、C8 前后都绿。

**第九条是主 Agent 读交付代码时补的。** 去掉二次读取的修补让 `_parse_module` 的两个调用方先解包再判空——遇到语法错误的文件，门禁不再记一条违例继续扫，而是对 `None` 解包时崩掉（主 Agent 在一棵临时树上复现了 `TypeError`；原来的八条没有一条走到解析失败这条路径）。根修之后补上：C9 `test_unparsable_file_is_reported_and_the_scan_goes_on`——生产文件 `src/app/broken.py` 与测试文件 `src/tests/unit/test_broken.py` 各含一处语法错误、`src/app/ok.py` 的公开函数无 docstring；exit 1，元组恰为三个（`broken.py` 的 module 元组、行号是语法错误的行；`ok.py` 的 function 元组；`test_broken.py` 的 module 元组），汇总 `files == 3`、`test_files == 0`。根修之前这条用例以 `TypeError` 红、之后绿——它自己能失败的证明。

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

**4.1 用例。** 门禁的守卫九条（§2.4 的 C1–C9），全异步；八条在临时树上经 `main` 驱动，C7 直接调用谓词；不钉中文说明文字、不钉汇总行的字段顺序。手写的 docstring 不配新用例——它们由 §2.5 的机械核验与评审抽样证明。

**4.2 矩阵（实测值；`run2`，基线 9）。** 十七行——设计的十五行加两行（主 Agent 读交付代码时补的空返回与解析失败报告，§2.4 末）；行定义 `.omo/handoff/t12/rows_t12.py`，锚点是门禁提交的原文，十七个锚点各命中一次：

| # | 变异 | 必红（实测） |
|---|---|---|
| 1 | 测试文件的检查去掉（`main` 不调 `_check_test_module`） | C1、C2、C3、C6、C9（五红） |
| 2 | 路由条件恒真（测试文件进了 `_check_module`） | C1、C3、C4 |
| 3 | 路由条件恒假（生产文件进了测试检查面） | C5、C9 |
| 4 | 共享的谓词在两种模式下都收窄到 `Test*` | C5、C6 |
| 5 | `_is_test_file` 收窄到只有 `tests/` 目录 | C7 |
| 6 | 测试文件去掉中文谓词（只查存在） | C2 |
| 7 | 两种模式都去掉中文谓词 | C2、C5 |
| 8 | 测试模式把 docstring 谓词取反（有文档串的也被点名） | C3、C4、C6 |
| 9 | 测试文件留着方法递归 | C1、C4 |
| 10 | 测试文件套用模块 docstring 规则 | C1、C4 |
| 11 | 测试模式访问嵌套类 | C4 |
| 12 | 测试模式把私有类算进来 | C4 |
| 13 | 前端测试文件被路由到 Python 检查 | C8 |
| 14 | `test_files` 不递增、对生产文件递增 | C3、C5、C9 |
| 15 | 文件根那一处留着过滤 | 不钉——两个文件根是写死的 `server.py`（`scripts/check_chinese_comments.py:67`、`:71`），接受（零红） |
| 16 | 两处判空去掉（交付途中出过的缺陷） | C9 |
| 17 | 解析失败不再报告 | C9 |

首跑（`run1`）十四行一致、三行差——差在主 Agent 预填的必红列（第 3、8、14 行），不在用例：第 3 行多红 C9（生产文件被送进测试面后 C9 期望的函数违例没了）；第 8 行 C1 没红（取反之后 `TestFoo` 照样被点名、行号相同，C1 分不出）；第 14 行多红 C9（生产文件也让 `test_files` 加一）。按实测改过这三行之后第二跑十七行全部一致，每一行都报告真实树未被碰。

## 5. 不在本片

测试文件里的方法与函数的 docstring（那 10 个公开方法）；嵌套类；前端的注释 lint；编号残留规则对测试面；`_is_test_file` 按绝对路径逐段判定的修法（§2.8）；那 20 个已合规的类的措辞——一轮评审点名了其中一条（`TestPerChatSerialization`），已按评审给的文本改写（§6），其余十九条不动。

## 6. 状态

**状态。** Delivered on `8479fff`，矩阵十七行第二、三跑全部一致（首跑十四行，三行差在预填的必红列）；三轮评审各判过一次 FAIL（五条 + 两条 + 两条），全部改正；四轮评审 PASS，零条发现。

**手写的 350 处（五路并行）。** 任务书 `cba2e78` 入册之后五个实现者按 §3 的清单并行手写，各自只动自己的文件、不提交。五份报告 `.omo/handoff/t12/run1-report.md` 到 `run5-report.md`（结论都在首行；`wc -l` 依次 165、209、191、207、216；导出依次 213 条（末条 `message-212`）、48 条（`message-47`）、35 条（`message-34`）、118 条（`message-117`）、39 条（`message-38`）；零被拒）逐类列出各自读过的用例名与每个文件的 pytest / ruff 读数。五路合在一起（主 Agent 自己量的）：`git diff --numstat` 79 个文件 / 350 行插入 / 0 行删除，清单之外零文件；核验器对全部 79 个文件（`verify-all.log`）：79 个干净（去类 docstring 后语法树与 `cba2e78` 等价、每个文件 `numstat` 等于它的类数 / 0）、新增的恰是基准上的 350 个（改动 0、删除 0）、归一化后重复 0、开头四字共享 0；**点名一处**——`backend/src/tests/unit/test_wecom_client.py` 的 `TestUploadMedia` 的 docstring 含「切片」二字：读过后是企微素材分片上传的术语（它的用例讲的就是切片），不是台账坐标，核验器的编号正则对这个词太钝——记下、不改。探针的清单归零。提交之前主 Agent 跑的全量：后端 `4682` 条、浏览器 sidecar `137` 条、工具沙盒 `135` 条，三棵树的 lint 与 typecheck 全 0（`/tmp/opencode/t12-probe/gatesC/`）。五个提交各按清单入库——`c566fd2`（23 文件 / 69）、`20eae52`（17 / 72）、`1a71368`（13 / 67）、`e9e87e2`（16 / 71）、`2ddb74d`（10 / 71）——每个之后根门禁都是 0（`gatesD/rc.log` 五行）。抽样读了每路清单末尾的 docstring（run 2 那次的命令把版本区间写错、没读成——留给评审抽样）。

**门禁的改动（独立检出里的一路，加两次修补）。** 五路在主树上写的时候，门禁那一路在一个独立检出 `/tmp/opencode/t12-gate`（`cba2e78`）里做——主树上未提交的门禁改动会让逐提交的根门禁变红。它的报告 `.omo/handoff/t12/gate-report.md`（58 行、结论在首行；导出 81 条、报告在末条 `message-80`）：修改前 `files=415 modules=304 classes=791 functions=1339 violations=0 hints=25 skips=150`；修改后在那棵没有 docstring 的树上 `files=714 modules=304 classes=1377 functions=1339 violations=350 hints=25 skips=150 test_files=299`——四个只有生产代码才计数的字段前后相同、`classes` 恰增 586、`files` 恰增 299，与 §2.3 的预测一致；八条守卫用例（`backend/src/tests/unit/test_check_chinese_comments.py:92`、`:110`、`:126`、`:143`、`:176`、`:214`、`:230`、`:243`）；十五行变异自检——四行比设计的预期多红了用例（以实测为准，§4.2）；两份文档的门禁行加了范围从句（`docs/README.md:37`、`docs/test-strategy/README.md:17`）。它报告了一处代价：`_parse_module` 只返回语法树，`_check_module` 为规则 4 把每个生产文件又读了一次——主 Agent 续接要它改，续接报 Task not found，新派一份自洽的简报（`gate2-report.md`，55 行、结论在第 19 行；导出 10 条、报告在末条 `message-9`）：`_parse_module` 返回语法树与源码（`scripts/check_chinese_comments.py:443`），`read_text` 只剩两处。

**主 Agent 读交付代码时抓到的缺陷。** 上面那次修补让两个调用方先解包再判空——遇到语法错误的文件，门禁不再记一条违例继续扫，而是对 `None` 解包时崩掉；主 Agent 在一棵临时树上复现了 `TypeError`。原八条用例没有一条走到解析失败这条路径。派人根修（`gate3-report.md`，58 行、结论在第 5 行；导出 19 条、报告在末条 `message-18`）：两个调用方先绑定、空则返回、再解包；补第九条用例 `test_unparsable_file_is_reported_and_the_scan_goes_on`（`backend/src/tests/unit/test_check_chinese_comments.py:260`），根修之前以 `TypeError` 红、之后绿。§2.4 末记了这条的来由，§4.2 的第 16、17 行钉着它。

**搬进主树与门禁提交。** 三个改动文件走补丁、新文件拷贝，四个文件与独立检出里的逐字节相同，独立检出撤掉。主树上：门禁 `files=715 modules=304 classes=1377 functions=1339 violations=0 hints=25 skips=150 test_files=300`（比 §2.3 的预测多一个文件——守卫用例自己）；探针的修后读法 PASS（真实入口点名了探针文件的两条：无 docstring 的 `Test*` 类与无 docstring 的辅助类）；九条 + 兄弟文件两条 11 条绿；ruff、lint、typecheck 241、noqa 冻结、文档两道门、文案钉 71 全 0；断言基线报基线外新文件 1 份——按 §2.6 点名的评审后并入，`--update` 之后 262 文件 13114 / 1029。提交 `8479fff`（5 文件 +339 / −22；不含基线 4 文件 +332 / −20），根门禁 0。门禁提交里改准的说法：模块 docstring 的四处（`scripts/check_chinese_comments.py:2`、`:7`、`:15-18`、`:23`）、`:92` 的注释、两份文档的门禁行；门禁的形是 §2.3 定的——`_iter_tree_files`（`:283`）的两处产出点不再过滤（`:288`、`:292`）、`_ScanStats` 的 `test_files`（`:301`）、`_check_class` 的 `methods` 参数（`:426-428`；守护的循环 `:437`）、`_check_test_module`（`:455`；计数 `:461`；调用 `:464`）、`_check_module`（`:467`）、`main` 的路由三支（`:514`、`:516`、`:517`）、汇总行的新字段（`:525`）。

**矩阵。** 行定义 `.omo/handoff/t12/rows_t12.py` 十七行（§4.2；第 16、17 行是主 Agent 补的），装配器 `.omo/handoff/t12/build_t12.py` 从 T11 的拼来、沙盒 `/tmp/opencode/t12-matrix`；十七个锚点各命中一次。首跑（`run1`，树 `8479fff`，基线 9）十四行一致、三行差——差在主 Agent 预填的必红列（第 3、8、14 行），不在用例（§4.2 末）。第二跑（`run2`）**十七行全部一致**：第 1 行五红，第 2、8、14 行各三红，第 3、4、7、9、10 行各两红，第 5、6、11、12、13、16、17 行各一红，第 15 行零红（接受）；每一行都报告真实树未被碰。

**已核。**（`/tmp/opencode/t12-probe/`：`probe_pre.log`、`facts.log`、`split.log`、`missing_350.md`、`verify-all.log`、`selftest-*.log`、`gatesC/`、`gatesD/rc.log`、`gatesE/`、`run1/`、`run2/`、`recount-design.log`、`reports-identical.log`；行定义与装配器在 `.omo/handoff/t12/`。）

**评审一轮——FAIL（树 `b57e220`；P2 ×2、P3 ×3、零 P1；自报 16 次调用；32 个工具部件、8 条带工具的消息、共 9 条（`/tmp/opencode/t12-probe/recount-r1.log`）；结论不在末条的第一行——第 2 行到第 152 行是推理块，`VERDICT: FAIL` 在第 153 行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t12/oracle-round-1.md`（`wc -l` 250），与导出逐字节相同。它自己重跑了核验器（79 行 ok、基准 350 全对上、恰一行 FAIL——下面第 2 条的那一处），整读了门禁的 diff 与九条用例（九条用例在 `backend/src/tests/unit/test_check_chinese_comments.py:92` 到 `:260`，八条经 `_run_gate` 驱动、同时打桩两个名字；`grep -c "def test_"` 数出 11——两处是字符串字面量），在真实树上跑了门禁（汇总行与 §6 相同）、探针的修后读法与 11 条用例，逐行核了矩阵的必红列与两跑的日志、§6 的每一个数（五份实现者报告的行数与导出、三份门禁报告的结构、七个提交的统计、各门禁日志）。它分层抽读了约六十条文档串（它自己的合计是六十多个类）——除下面第 2 到 4 条点名的三条外全部判实，且核验器对「切片」二字的放行也成立（那条用例自己的文档串写着按 512KB 切片）。五条发现，每条对载体核实后处理：

1. **P2——书里两处把九条用例说成全部经 `main` 驱动**（§2.4 的开头与 §4.1），而 C7 是直接调谓词、不建临时树——§2.4 自己的 C7 那条就写着直接调用；`8479fff` 的提交信息也多数了一条（不改写历史，在此记下）。*已改准*：两处都写成八条经 `main`、C7 直调谓词。
2. **P2——企微上传用例的文档串后半句不真**：「应答缺字段就地拒绝不发网络」——应答只能在初始化或完成的命令发出去之后才缺字段，不发网络的只有两个体积越界的用例。*已改准*：按评审给的文本（`backend/src/tests/unit/test_wecom_client.py:555`）。
3. **P3——`TestPerChatSerialization` 的文档串只点了主题与理由，没点用例钉住什么**（`backend/src/tests/unit/test_channel_router.py:302`；这是既有的一条——§5 本来不动那二十条，评审点名之后按它给的文本改了这一条）。*已改准*。
4. **P3——`TestSendAdapterFace` 的文档串换了个说法复述它唯一那条用例的文档串**（`backend/src/tests/unit/test_tg_runner.py:784`）——简报禁止的转述方法 docstring。*已改准*：点名映射出的客户端调用与归一后的结果。
5. **P3——守卫文件的模块文档串同一处说过头**（`backend/src/tests/unit/test_check_chinese_comments.py:4`）。*已改准*。

修正是四个文件各一行（三个测试文件的文档串与守卫文件的模块文档串，+4 / −4）；核验器加了一张评审后改写的允许清单，对 79 个文件重跑（`verify-all-2.log`）：79 行 ok、基准 350 全对上、改写 1 处（另两处的类在基线上本无文档串，算新增）、归一化重复 0、开头四字共享 0、编号误报 0；四个文件 99 条用例、ruff、门禁汇总行不变（`gatesG/`）。修正入册之后矩阵重跑（`run3`，树 `253f09d`，基线 9）：十七行全部一致，红数分布与第二跑相同。

**评审二轮——FAIL（树 `199238f`；P2 ×1、P3 ×1、零 P1；自报 12 次调用；22 个工具部件、5 条带工具的消息、共 6 条（`/tmp/opencode/t12-probe/recount-r2.log`）；结论不在末条的第一行——第 2 行到第 251 行是推理块（第 101 行还有一份草稿），`VERDICT: FAIL` 在第 252 行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t12/oracle-round-2.md`（`wc -l` 306），与导出逐字节相同。它逐条核了五条修正（都判按要求改了——第 2、3、4 条它对着用例体逐条核过）、核验器与它的允许清单（恰三对，只在改写既有文档串那一步起作用）、一轮记录逐数、两段状态、§5（那 19 条确实没动）、矩阵第三跑的逐行红数与 99 条用例、核对脚本（100 处引用、136 处对齐）。两条发现，落在记录的同一句上：

1. **P2——一轮记录里写「它分层抽读了约五十条文档串——除下面点名的一条外全部判实」不真**：一轮报告的清单里被点名的是三条，其中两条标的是不成立。*已改准*：约六十条，除第 2 到 4 条的三条外全部判实。
2. **P3——「约五十条文档串」把样本量少报了四分之一**（报告自己的合计是六十多个类）。*已改准*（同一句）。

它列为未核：第三跑在哪棵树上（日志不记树——是主 Agent 终端里启动前打印的 HEAD `253f09d`）、「门禁汇总行不变」那句（汇总行在 `gatesG/comment.log` 里，它只读到了末尾的提示行）、守卫文件的后两条用例、其余 347 条文档串与一轮列出的未核项、一轮自报的 16 次与重数的 32 个部件哪个对着预算（书里两个数都带、不断言哪个）、`verify-all-2.log` 末四行之外与其余 `gatesG/` 日志（`lint.log`、`gates.log` 等）。

**评审三轮——FAIL（树 `4ebfaf1`；P2 ×1、P3 ×1、零 P1；自报 8 次调用；18 个工具部件、5 条带工具的消息、共 6 条（`/tmp/opencode/t12-probe/recount-r3.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t12/oracle-round-3.md`（`wc -l` 48），与导出逐字节相同。它核了改准的那一句（三处对着报告的清单成立）、二轮记录逐数、代码自 `253f09d` 未动、核对脚本（100 处引用、136 处对齐）、三跑的计数行。两条发现：

1. **P2——两段状态句写「矩阵十七行三跑全部一致」**，而首跑是十四行一致、三行差——书里 §4.2 末与 §6 的矩阵段都这么写着，日志也是 `rows_mismatched=3`。*已改准*：第二、三跑全部一致（首跑十四行，三行差在预填的必红列）。
2. **P3——二轮记录的未核清单少列一项**（`verify-all-2.log` 末四行之外与其余 `gatesG/` 日志）。*已补全*（上面）。

**评审四轮——PASS（树 `4e5f443`；零条发现——没有 P1、P2，也没有 P3；自报 6 次调用；14 个工具部件、4 条带工具的消息、共 5 条（`/tmp/opencode/t12-probe/recount-r4.log`）；结论不在末条的第一行——第 2 行到第 20 行是推理块，`VERDICT: PASS` 在第 21 行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t12/oracle-round-4.md`（`wc -l` 51），与导出逐字节相同。它核了两处修正（两段状态句对着三跑的计数行与三份报告的发现数成立；补的那一项对着二轮报告的原文成立）、三轮记录逐数、代码自 `253f09d` 未动、核对脚本（100 处引用、136 处对齐、12 个提交统计）。它列为未核：前三轮已判实的一切、首跑差在哪三行（只读了计数行）、第三跑在哪棵树上、「门禁汇总行不变」那句、其余 `gatesG/` 日志、前两轮报告结论行本身（取自核对脚本的读数）、台账的两行（合并时才关）。

**通过轮。** 第四次派出，评审树 `4e5f443`；它覆盖的代码在 `c566fd2` 到 `8479fff`（一处改写在 `253f09d`），此后的提交只动本书。四轮加起来，门禁的改动、九条守卫用例、十七行矩阵与核验器从未被判过缺陷，350 条文档串除评审抽读点名的三条外全部判实；九条发现全在记录的散文、状态句的措辞与三条文档串的用词里。
