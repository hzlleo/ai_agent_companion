# 测试策略

## 铁律

1. **全量原生异步**：所有测试 `async def test_*`（`pytest asyncio_mode=auto` 零样板）；同步测试零容忍——`scripts/count_sync_tests.py --enforce` 棘轮把关（基线 0）。
2. **不依赖真实配置，也不用默认配置**：根 `src/conftest.py` 硬覆盖环境变量 + CWD scratch 隔离；每个测试经显式 fixture 工厂构造配置（`isolated_settings` 模式，随 config 模块交付）。
3. **多测试依赖资源共享**：SQLite StaticPool 会话级引擎共享 + 自动清表；HTTP MockTransport 共享；任何测试不得私建池。
4. **覆盖率按模块 ≥80%**：`scripts/check_coverage_per_module.py --enforce`（harness 子包包级 + app 层分组，聚合口径为语句数求和而非百分比均值）；归类文件总数下限与磁盘-报告完整性另由同一脚本把关（见下文 coverage-gates 机制）。
5. **禁止为过测试改实现**；测试与实现冲突时先论证哪边是 bug。
6. **实现类子 Agent 只跑自己改动涉及的测试**；全量测试（`pixi run tests-all`）只能由主 Agent 执行。
7. 所有测试命令经 pixi：`cd backend && pixi run tests-unit / tests-integration / tests-all`。

## 门禁清单（CI 全跑）

| 门禁 | 命令 | 语义 |
|---|---|---|
| 中文注释门 | `pixi run comment-gates` | 公开模块/类/函数 docstring 必须存在且含中文（Google 风格段落缺失仅 hint）；测试文件只查顶层公开类 |
| 同步测试棘轮 | `pixi run sync-test-ratchet` | 同步 `def test_` 只降不升，基线 0 = 零容忍 |
| noqa 冻结 | `pixi run noqa-freeze` | `# noqa` / `# type: ignore` 只减不增，基线 0 = 零容忍 |
| 沙盒 DTO 漂移门 | `pixi run sandbox-drift` | 沙盒 wire 契约 16 项文本镜像比对（backend `sandbox_models.py` ↔ `docker/tool-sandbox-agent` 树定义块——8 模型块 + 8 常量行，任一侧漂移即红） |
| DTO schema fixture 门 | 后端 `test_dto_schema_fixture.py` + 前端 `dtoContract.test.ts` | 49 组共享 wire 契约双侧比对（fixture 经 `pixi run export-dto-schemas` 再生，后端改动未重导出 / 前端类型漂移均即红） |
| 覆盖率门 | `pixi run coverage-gates` | 按模块 ≥80% enforce + 归类文件总数 ≥200（数据完整性下限）+ 磁盘-报告完整性（`--source-root`：`src/app` 与 `src/packages` 下每个 Python 源文件都必须出现在报告中） |
| 哈希根闭集门 | `pixi run hash-roots` | git 已跟踪的常规文件与切片证据哈希的文件集合必须相等（漏登记 / 本地产物混入均即红；子模组指针不算文件）；该校验同时是全量 pytest 里的一个用例——哈希根下出现任何未被跳过规则剔除的未跟踪文件，`tests-all` / `coverage-gates` 即红 |
| SeekDB 真引擎套件 | CI 专用步骤 `pixi run pytest src/tests/integration_seekdb -v --asyncio-mode=auto`（本地 `pixi run tests-seekdb`） | 16 用例：迁移链 round-trip + 并发不变式 + 混合检索往返 + 写路径统计刷新可观测——真引擎强制（缺 env 即 `pytest.fail`，不跳过） |

## coverage-gates 的 xdist 机制（并行覆盖率采集）

`coverage-gates` 以 pytest-xdist 并行跑全量测试，但覆盖率采集**完全绕开 pytest-cov**（任务全程不传 `--cov`）——pytest-cov 的 xdist 集成与本仓 conftest 的 per-process scratch 目录冲突（按 CWD 判定 controller/worker 同机、非同机时改写 master topdir、落盘与合并按 topdir 错位），并行时覆盖率数据近乎全丢而逐模块门禁仍 PASS。

现行机制（四段式任务，见 `backend/pixi.toml` 的 `coverage-gates` 注释）：

1. coverage 7.17.2 wheel 自带 `a1_coverage.pth`——解释器进程一见到 `COVERAGE_PROCESS_START` 环境变量即在启动期自动开始采集（`coverage.process_startup()`）；
2. 任务把该变量与 `COVERAGE_SOURCE_ROOT`（采集配置里 source 目录的绝对路径前缀）以**行内赋值只设给 pytest 一段**：控制进程与每个 worker 各自落盘一份带进程后缀的数据文件（`backend/.coveragerc-xdist` 的 `parallel = true`），数据文件经 `COVERAGE_FILE` 固定绝对路径写入 `backend/.coverage-data/`（进程启动期固化绝对路径，conftest 的 CWD 隔离切换与 scratch 生命周期均不影响写入；任务起点 `rm -rf` 清理陈留）；
3. `coverage combine` 合并全部后缀文件 → `coverage json -o coverage.json`（隐式合并并清空后缀文件）；
4. `check_coverage_per_module.py --enforce --profile backend --min-files 200`：逐组 ≥80% 之外再卡**归类文件总数下限**（基线 227 个文件）——采集面残缺时（worker 数据丢失、source 目录解析失败）逐组百分比仍可能全绿，该下限是不依赖分组构成的兜底。
5. 同一命令的 `--source-root`（`src/app` 与 `src/packages` 各一个，与采集配置的 `source` 目录一一对应）卡**磁盘-报告完整性**：目录下每个 Python 源文件都必须出现在 `coverage.json` 里，缺出的文件被点名并退出 1。

**采集范围为何用目录形态**：`backend/.coveragerc-xdist` 的 `source` 是 `app` 与 `packages` 两个目录（经 `${COVERAGE_SOURCE_ROOT}` 取到绝对路径），而不是包名。`app` / `packages` 是 PEP 420 命名空间包，包名形态下 coverage 不发现「从未被执行的文件」——从未被测试导入的模块不进报告，对逐组门禁不可见。目录形态把这些文件按 0% 计入所在分组（`[report] include_namespace_packages = true` 让发现时的目录遍历进入无 `__init__.py` 的子目录；该项只在 `report` 段被识别）。逐组门禁仍不足以暴露它们——从未导入的模块落在已有分组里时只拉低该组百分比、未必跌破 80%——所以另有第 5 条的磁盘-报告完整性检查；它不依赖 coverage 自身的发现逻辑。

环境卫生约束：`COVERAGE_PROCESS_START` / `COVERAGE_FILE` 只允许以任务行内赋值形态存在于 `pixi.toml`——pth 对**所有**见到该变量的解释器进程生效（含红探针子进程等按继承环境启动的进程），导出到 shell / activation env 会让无关进程误启动采集。`COVERAGE_SOURCE_ROOT` 是采集配置的输入，与前者一样只以任务行内赋值形态存在。

## xdist 下的相对路径约束（conftest 守卫）

xdist 并行（`-n` 非 0）时禁止相对路径收集参数：本仓 `src/conftest.py` 在收集前把 CWD 切到一次性 scratch 目录（防真实配置泄漏），xdist 下控制进程不做收集，worker 以切换后的 scratch 为起始目录重新解析同一组相对参数——必然不存在，静默收集 0 项。conftest 的 `pytest_configure` 守卫会把这种调用变成显式 `pytest.UsageError`（退出码 4，报错文案指向绝对路径与 `pixi run tests-all`）；裸调用 `pytest -n N`（不带路径）同样被拒。串行（不加 `-n` 或 `-n 0`）不受影响；`--pyargs` 模块名形态不按路径解析、不触发。测试路径一律写绝对路径（`$PIXI_PROJECT_ROOT/...`），或直接用 `pixi run tests-all`。

## SeekDB 真引擎强制套件（src/tests/integration_seekdb/）

**不跳过策略**：套件目标经 runner 显式注入的 `SEEKDB_TEST_*` env 解析（`SEEKDB_TEST_URL=host:port`、`SEEKDB_TEST_USER` 默认 `root`、`SEEKDB_TEST_PASSWORD` 默认空、`SEEKDB_TEST_DATABASE` 默认 `aac_ci_verify`）；缺失 `SEEKDB_TEST_URL` 即 `pytest.fail`（失败消息携带本地容器启动命令）——无静默跳过，替代原 env 门控默认跳过的 `test_seekdb_smoke.py`（已删除，混合检索往返契约整体迁入）。套件**不读** `src/conftest.py` 的 S3 硬覆盖 env 面——docker 化测试依赖 + 显式测试 env 是本工程认可的测试服务模式（同 MySQL service container），不属于「真实项目配置」。

**覆盖面**（五模块 16 用例；scratch 库每模块 DROP+CREATE 重建——hermetic per run，单进程顺序运行）：

- 迁移链 round-trip：alembic 0001→0008 升级 head（`SHOW TABLES` 收敛 9 表集含 `alembic_version`，版本戳 0008）→ 降级 base → 复升 head；
- 并发不变式：`uq_ff_personas_primary` 单主人格（NULL 标记多行共存 + 第二 `'primary'` 被 1062 点名拒绝）、`uq_ff_curated_active` 复合单 active（superseded NULL 多代共存）、`uq_ff_chat_messages_seq` 会话内序号唯一、跨连接 `SELECT ... FOR UPDATE` 持锁 / 等锁超时（错误 1205）/ 释放正控、表情双形态收敛（旧快照表预读 → 6235 → 调用方重试收敛 / 无旧快照 → 1062 → 共享锁定读解析胜者）——全部 raw SQL / 服务层共用插入函数经 aiomysql 直击真引擎；
- 混合检索往返：`SeekDBStore` 生产路径 `ensure_schema` → 批量 upsert → 统计刷新（含向量索引刷新——写入后立刻检索不依赖引擎异步索引的追赶）→ dense 立即回读两行（命中集 `{1, 2}`——钉住刷新这一步）→ keyword / hybrid（Form B 融合排序）检索回读 → 同键覆盖幂等 → 人格隔离 → delete 清理；
- 写路径统计刷新可观测：`warm_up` 建表后灌 1 500 行（低于阈值）时 `SHOW TABLE STATUS.Rows == 0`，再灌至 3 000 行跨过阈值并排空后台刷新后 `Rows >= 2000` ——非空表仍读回 0 才证明统计未刷新，跨阈值后才变为行数；排空的刷新成功结束时，dense 检索有结果——统计刷新序列顺带刷新向量索引，该断言有引擎契约背书；
- 单栈权威引擎：`DatabaseConfig(type=mysql, host/port=真引擎, name=专用 scratch 库)` 走 `init_database` + Alembic 升级 head + 人格创建 / 读取 / 删除 round-trip（权威存储实际跑在 SeekDB，不触碰套件库）。

**方言 bug 起源（制度化理由）**：迁移降级序在 MySQL 协议系引擎（含 SeekDB）受错误 5320（外键列须保有索引——须先删外键约束再删其索引）约束，SQLite 方言永不暴露该序错误，真引擎 round-trip 验证即为此制度化；同理行锁等待的生效旋钮是 `ob_trx_lock_timeout`（微秒）——`innodb_lock_wait_timeout` 在 SeekDB 为 mock 变量（live 实测读回恒 50、`SET SESSION` 无效）。

**本地运行**：

```bash
# 1. 启动本地 SeekDB（server 模式——MySQL 线协议 2881；root 空密码）
docker run -d --name seekdb-smoke -p 2881:2881 \
  oceanbase/seekdb:1.4.0-100000172026082615

# 2. 运行套件（测试 env 由 pixi 任务注入）
cd backend && pixi run tests-seekdb
```

**CI 接线**：backend job 挂 SeekDB service container（同镜像，2881:2881）+ job 级 `SEEKDB_TEST_*` env + 就绪等待步骤（容器初始化需 ~60-90s，探针重试连接最长 180s——service 容器无 healthcheck 语义）+ 专用步骤显式定向运行套件。`tests-all` **不含**本套件（pyproject `norecursedirs` 排除出 `src/tests/` 扫集）——分立即「CI 全跑、本地无容器快速回路保持可跑」；`coverage-gates` 的逐模块分组本就跳过 tests 路径，套件不进覆盖率门。
