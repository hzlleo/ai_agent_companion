# performance — 性能基线（纯本地微基准 + ASGI 进程内冒烟）

本页记录三条**无新依赖、可回归、失败可解释**的性能基线面：

- `scripts/bench_core.py`：核心纯函数的本地微基准（聊天门控 / 关系摘要 /
  语音句切 / VAD / 关系块渲染）；
- `scripts/api_smoke.py`：FastAPI 应用栈的进程内只读端点冒烟（health /
  模型注册表 / 人格列表 / 画布列表）；
- `scripts/bench_scale.py`：真 SeekDB + 临时 SQLite 上的规模基准（长会话
  恢复、万级记忆三模式检索、单条嵌入延迟）。

三条基线都只用于**同机复跑对照**：绝对耗时随 CPU 型号、频率、容器配额、
同机负载漂移，跨机比较没有意义。基线文件随仓库提交，但任何结论都必须以
同一台机器上重新测量的结果为准。

本页另载**前端生产构建体积基线**与体积门禁（见文末「前端构建产物体积基线
（R4-1）」）：前者是运行期延迟，后者是静态产物字节，两者同为可复跑回归面。

## 测量边界

| 面 | 覆盖 | 明确不覆盖 |
|---|---|---|
| `bench_core.py` | 纯函数 CPU 路径（无 I/O / 无等待 / 无网络 / 无数据库） | 真实 LLM 调用、磁盘、网络、进程间调度 |
| `api_smoke.py` | FastAPI 路由 → 服务层 → 临时 SQLite 的进程内调用链（httpx `ASGITransport`） | 真实端口监听、真实 MySQL/SeekDB、TLS、反向代理、真实 `.env` |

`api_smoke.py` 显式构造隔离 Settings（`_env_file=None`；数据库固定为一次性
临时 SQLite，鉴权令牌取自脚本专用变量），应用实例不依赖开发者 `.env` /
`config.yaml` 的内容；脚本结束删除临时目录并关闭引擎。

`_env_file=None` 只屏蔽 `.env` 文件来源，进程环境变量仍参与解析，因此**无关
分节**（例如本次冒烟根本不消费的流程门控）的非法环境值会让脚本显式拒跑：
导入期 Settings 校验失败时打印单行受控错误（含首个错误字段摘要）并 exit 1，
不展开 traceback。这与真实 app 启动失败同源，属设计内的受控失败——清理该
环境变量即可复跑，不代表端点本身有问题。

`bench_core.py` 的用例同样逐字段显式构造配置模型（初始化参数优先级高于进程
环境）：VAD 用例把 `RealtimeVoiceSettings` 的全部字段写死，开发者 shell 或
`.env` 中的同名变量既不改变被测输入，也不会让基准拒跑。两脚本在导入期或构造
用例模型时遇到 `ValidationError` 都折叠为单行受控错误并 exit 1——对
`bench_core` 而言该路径只在被导入模块自行构造配置时触发。

## 基线表（本次建库实测，同一台机器）

### 纯函数微基准（`bench_core.py`，单位微秒）

门禁判定：median > 基线 median × `max_ratio`（10.0）即红。p95 仅报告，
用于观察抖动。

| 用例 | 基线 median | 基线 p95 | 本次实测 median / p95 |
|---|---:|---:|---:|
| `flow_gate.evaluate_flow_gate` | 1.659 | 2.163 | 1.659 / 2.163 |
| `persona.build_relationship_summary.200_facts` | 356.228 | 383.772 | 356.228 / 383.772 |
| `persona.build_relationship_summary.empty_facts` | 2.943 | 3.360 | 2.943 / 3.360 |
| `voice.split_assistant_sentences.long_text` | 221.407 | 263.124 | 221.407 / 263.124 |
| `voice.energy_vad.feed_60_frames` | 720.510 | 751.046 | 720.510 / 751.046 |
| `chat.render_relationship_block.synthetic` | 3.482 | 3.942 | 3.482 / 3.942 |

用例输入规模：关系摘要 200 条合成关系事实、固定 `now_ms`；句切 60 句中文
长文本、单句上限 80 字符；VAD 为起说 + 语音 + 静音切段的 60 帧合成 PCM
序列整体；关系块为含 5 条事件与 2 条边界约定的合成摘要。

### ASGI 进程内冒烟（`api_smoke.py`，单位毫秒）

门禁判定：p95 > 基线 p95 × `max_ratio`（10.0）即红。

| 端点 | 基线 p50 | 基线 p95 | 本次实测 p50 / p95 |
|---|---:|---:|---:|
| `GET /api/v1/health` | 0.534 | 0.651 | 0.534 / 0.651 |
| `GET /api/v1/models/entries` | 0.578 | 0.648 | 0.578 / 0.648 |
| `GET /api/v1/personas` | 3.098 | 3.587 | 3.098 / 3.587 |
| `GET /api/v1/canvas?persona_id` | 3.596 | 5.184 | 3.596 / 5.184 |

每端点预热 3 次后取样 20 次；全部响应必须为 200，否则报告与门禁都直接
失败（冒烟首先验证可用性，其次才是延迟）。

canvas 端点 p95（5.184 ms）约为 health（0.651 ms）的 8 倍，这一差异有明确
结构原因，不是未解释的抖动：canvas 端点是按 persona 过滤的产物列表查询——
每次请求先解析 persona 作用域，再在临时 SQLite 上对该人格行集做索引范围
扫描并逐行物化 DTO，首样还叠一次冷缓存页面读取（预热只覆盖连接与路由，
不覆盖该查询的首轮页面缓存）。对照 health 的零依赖存活面，这是「有数据库
查询」与「无数据库查询」的结构差异。10× 容忍覆盖此差异；**不以该端点做
绝对性能承诺**，它只用于发现数量级回归。

## 运行与更新

```bash
cd backend && pixi run bench-core                  # 报告（恒 exit 0）
cd backend && pixi run bench-core --self-check     # 注册表 / 基线键集双向一致（不跑计时）
cd backend && pixi run bench-core --gate           # 门禁（median 超基线 × 10 即红）
cd backend && pixi run bench-core --update         # 重建基线（评审后提交）

cd backend && pixi run api-smoke                   # 报告（响应非 200 即 exit 1）
cd backend && pixi run api-smoke --self-check      # 端点 / 基线键集双向一致（不建库）
cd backend && pixi run api-smoke --gate            # 门禁（p95 超基线 × 10 即红）
cd backend && pixi run api-smoke --update          # 重建基线（评审后提交）
```

根门禁链 `pixi run gates` 已包含 `bench-core --self-check`、
`bench-core --gate` 与 `api-smoke --self-check`，位于 prose-pin 之前
（prose-pin 保持链尾）。`api-smoke --gate` 需要建临时库并真实取样，对
同机负载敏感，**不入链**；在部署机或负载可控环境手动执行。

## 阈值策略与 10× 环境容忍

`max_ratio = 10.0` 是环境容忍倍率，不是性能目标。选择理由：

1. 绝对耗时对硬件与调度极敏感，同一份源码在共享 CI、容器 CPU 限流、
   省电模式下的中位数可以相差数倍；
2. 基线的作用是发现**数量级回归**（例如误引入 O(n²) 聚合、循环内 I/O、
   重复 Pydantic 校验），而不是卡住几微秒的抖动；
3. 倍数内只报告比值，倍数外才判红——门禁失败可以直接解释为「实测相对
   基线超过 10 倍」，不会因一次 GC 或邻居任务误报。

p95 在 `bench_core` 中只报告不判定；`api_smoke` 用 p95 判定（请求延迟的
尾部比中位数更能反映路由 / 序列化层的退化），但同样套用 10 倍容忍。

## 何时上调或下调基线

- **上调基线**：确认是环境变化（换机器、容器配额调整、同机长期负载）
  而非代码退化；先在同机复跑至少两次，确认新中位数稳定，再评审后
  `--update` 并提交基线文件。
- **下调基线**：只在确认性能优化真实生效、且同机复跑稳定后执行；下调
  会收紧门禁，必须与优化同批评审。
- **禁止**为了让门禁变绿而静默上调；基线与允许清单一样，只允许在评审后
  调整，不允许绕过。
- 新增用例：先在 `bench_core.py` / `api_smoke.py` 注册表登记，再
  `--update`；`--self-check` 会双向校验键集，遗漏任一侧都会红。

## 与 pools.md 的关系

`docs/backend/pools.md` 记录的是**长生命周期资源池**（线程池 / 共享 HTTP /
LLM 信号量与熔断 / SeekDB 连接池）的装配与限值；本页记录的是这些池**之外**
的纯函数 CPU 路径与进程内路由延迟。两者互补：

- 池配置变化（限值、超时、多 worker 放大）不会改变 `bench_core` 的纯函数
  测量，但会反映在 `api_smoke` 的端到端进程内延迟与真实部署延迟上；
- 池相关的真实网络 / 数据库耗时不在本页范围内（`api_smoke` 用临时 SQLite
  替代真实存储，`bench_core` 完全不触 I/O）；
- 语音实时链路的 VAD / 句切与共享线程池、LLM 并发共享同一进程 CPU，池
  限值调整后建议同时复跑 `bench_core --gate` 与 `api-smoke --gate`。

## 分面预算查询成本（R4-2）

ASR / TTS / voiceprint 的日预算闸在每次出站前执行一次 usage 查询
（`purpose` + 人格 + UTC 日桶；单页 200 行，超出才翻页，页帽从
`USAGE_DAILY_BUDGET_MAX` 派生——有效上限即该键，缺省 10,000 行）。正常量级下为单条索引查询，成本与当日该分面调用数弱相关；
两档均 0 时零查询。实时语音逐句 TTS / 逐段 ASR 会按调用次数触发查询——
预算开启后实时链路多一次 DB 往返，关闭（0）时与既有形态完全一致。该成本
不进入 `bench_core`（纯函数面），需在部署负载下观测时看 `api_smoke` 或
服务端慢日志。

## 规模基准（R4-8）

`scripts/bench_scale.py` 是**真引擎**规模基准：长会话恢复（`resume_session`）
与万级记忆检索（keyword / dense / hybrid）在真实 SeekDB 与临时 SQLite 上取样。
它与 `bench_core` 的口径差异是测量边界的一部分，必须先读：

| 面 | 覆盖 | 明确不覆盖 |
|---|---|---|
| `bench_scale.py` | 真 SeekDB 容器（权威库 MySQL 线协议 + 检索索引表）与临时 SQLite 上的会话读取、三模式检索、单条嵌入 | LLM 生成链路、提示词、前端、容量规划、真实召回质量 |
| 合成向量 | 固定种子高斯噪声归一化（维度取自 `SeekDBStoreConfig.vector_dim`），让向量索引与 IO 路径真实执行 | 语义相关性——**分数与排序不反映召回质量** |
| 合成会话 / 记忆 | 固定词表按种子生成，按规模点批量灌入；灌库耗时不计入样本 | 真实用户文本分布、真实长度分布 |

### 测量边界

- 绝对耗时**跨机无意义**：同一份源码在共享 CI、容器 CPU 限流、笔记本省电
  模式下的中位数可相差数倍；结论只以同机复跑为准。
- 门禁容忍倍率 `max_ratio = 3.0`（比 `bench_core` 的 10.0 严——数据库路径
  噪声小于纯函数但仍存在），只判定数量级回归，不是性能承诺。
- SeekDB 面**不静默跳过**：容器不可达时 exit 2 并打印 `docker start
  seekdb-smoke` 与首次创建命令；SQLite 面使用进程内临时库，不需要容器。
- `--self-check` 只校验注册表与基线键集，**不连库、不跑计时**；默认报告 /
  `--gate` / `--update` 需要真 SeekDB。
- 长会话用例测量的是**窗口读取**：`resume_session` 只从库里取最近
  `max_history_turns` 条（SQL 层 `ORDER BY seq DESC LIMIT n` 子查询再升序），
  库内历史仍为 append-only 完整记录，`message_count` 取会话行计数列。1k /
  10k 回合的数据规模指会话总行数，不是读取量。
- 记忆用例在灌库后等待存储自身触发的统计刷新任务排空（`drain_statistics`，
  不计时）：生产写路径在累计变更行达到阈值时自动执行统计刷新（ANALYZE 与向量
  索引刷新），基准不再手工刷新。50k 记忆点是统计退化的回归守卫——移除写路径刷新后，该点 dense 会
  超出基线倍率而门禁变红。
 - 每轮开始整体重建检索索引表（`DROP TABLE IF EXISTS ff_memory_index`，目标
  是本地容器 `test` 库）：跨轮大批量删除会在全文索引（keyword / hybrid 路径）
  留下墓碑：代价随被删比例走——10 万行删去一半后 keyword / hybrid 是新鲜
  5 万行的 1.5 倍 / 1.4 倍（108.4 / 133.7 毫秒对 71.3 / 93.5），放置 9–34
  分钟后 2.0 倍（139–149 / 193–198 毫秒，与新鲜 10 万行的 141.0 / 185.2
  持平），空闲表上在第 34–39 分钟之间引擎自行回收；删去 90 % 时是对照的
  4.2 倍 / 3.3 倍（60.8 / 78.3 对 14.3 / 23.5 毫秒），该档回收时间未量；
  `OPTIMIZE TABLE` 在本镜像是空操作；dense 不受墓碑影响。重建前有数据归属
  守卫——先按合成行签名 fail-closed：bench 行的 `content` 统一以 `记忆片段：`
  为前缀，任何不带该前缀的索引行都视为真实数据并拒绝；再做人格归属复核（索引
  表含非 bench 现存人格的行同样拒绝），两道任一命中即 exit 2。签名判据不依赖
  `ff_personas` 与索引表是否同库，孤儿 bench 行仍可识别，真实行在任何拓扑下都
  拒绝，避免基准指向真实库时丢掉真实索引。
- 100k 删半后的 keyword / hybrid 是墓碑代价的回归守卫：灌满前先做一次守卫下的
  重建（bench 规模点之间的清空是 `DELETE`、会累积墓碑），再按 1000 行分块删掉
  低半段——只钉刚删完的状态（同一轮里与新鲜 50k 比，中位数超过 2.0 倍即红；
  缺成员记「比值未判定」、同样红），不钉放置后的 2.0× 平台与引擎回收；对照
  灌完即量、同轮读数在 75–120 毫秒之间摆（债表 T66），这道门只是绊线——对
  删半后用例的有效阈值约在 150–240 毫秒，不是对 1.5 倍的钉子；分块与逐行
  单删同数，见 T2 任务书（`docs/plans/t2-seekdb-delete-tombstones.md`）。
- 证据文件写入 `docs/evidence/scale/<UTC 时间戳>.json` 与同名 `.md`，是本地
  产物、不入仓；只有基线 `scripts/.scale_baseline.json` 随仓库提交。

### 基线表（2026-12-21 在安静的容器上整体重冻结，同一台机器；embedder 一行沿用旧值）

门禁判定：median > 基线 median × `max_ratio`（3.0）即红；p95 与峰值内存仅
报告。峰值内存为采样期 `tracemalloc` 追踪值，不是进程 RSS。

| 用例 | 基线 median ms | 基线 p95 ms | 峰值 MiB |
|---|---:|---:|---:|
| `resume_session.sqlite.1k` | 11.597 | 12.279 | 0.239 |
| `resume_session.seekdb.1k` | 16.425 | 16.977 | 0.417 |
| `memory_search.keyword.seekdb.1k` | 2.491 | 2.589 | 0.255 |
| `memory_search.dense.seekdb.1k` | 4.293 | 4.432 | 0.317 |
| `memory_search.hybrid.seekdb.1k` | 8.443 | 10.302 | 0.639 |
| `memory_search.keyword.sqlite.1k` | 13.578 | 14.599 | 0.493 |
| `resume_session.sqlite.10k` | 12.663 | 13.049 | 0.234 |
| `resume_session.seekdb.10k` | 15.172 | 17.062 | 0.415 |
| `memory_search.keyword.seekdb.10k` | 44.394 | 49.917 | 0.255 |
| `memory_search.dense.seekdb.10k` | 17.351 | 18.952 | 0.317 |
| `memory_search.hybrid.seekdb.10k` | 27.219 | 27.434 | 0.639 |
| `memory_search.keyword.sqlite.10k` | 126.370 | 128.799 | 6.272 |
| `memory_search.keyword.seekdb.50k` | 76.400 | 204.770 | 0.255 |
| `memory_search.dense.seekdb.50k` | 3.932 | 4.235 | 0.317 |
| `memory_search.hybrid.seekdb.50k` | 99.444 | 100.744 | 0.639 |
| `memory_search.keyword.seekdb.100k` | 166.286 | 166.931 | 0.255 |
| `memory_search.dense.seekdb.100k` | 4.935 | 5.042 | 0.317 |
| `memory_search.hybrid.seekdb.100k` | 207.389 | 211.454 | 0.639 |
| `memory_search.keyword.seekdb.100k-after-half-delete` | 102.345 | 140.972 | 0.255 |
| `memory_search.hybrid.seekdb.100k-after-half-delete` | 115.932 | 117.354 | 0.639 |
| `memory_search.keyword.sqlite.100k` | 1374.905 | 1389.641 | 65.657 |
| `embedder.bge-m3.single` | 54.229 | 61.692 | 0.266 |

规模点：会话 1k / 10k 回合（每回合 user + assistant 两行）；记忆 1k / 10k /
50k / 100k 条。SQLite 回退仅支持 keyword；100k 单次超过 30 秒记「超时」并
跳过该用例，不判红。真实嵌入器用例在 Ollama `bge-m3` 未就绪时记 `null`
（「待补」），同样不判红。每个用例预热 1 次、取样 5 次；灌库与索引统计刷新
不计入样本。

### 运行与更新

```bash
docker start seekdb-smoke        # 前置：本地 root 空密码容器（同 tests-seekdb）

cd backend && pixi run bench-scale                 # 报告 + 写证据（恒 exit 0）
cd backend && pixi run bench-scale --self-check    # 注册表 / 基线键集双向一致（不连库）
cd backend && pixi run bench-scale --gate          # 门禁（median 超基线 × 3 即红；另设墓碑比值门）
cd backend && pixi run bench-scale --update        # 重建基线（评审后提交）
```

根任务 `pixi run bench-scale` 委托 backend 环境；参数透传写法为
`pixi run bench-scale -- --self-check`。`--self-check` 可入无容器门禁链；
`--gate` 需要真 SeekDB。

### 怎么读

- 只比较**同机、同容器配额、相近负载**下的复跑；比值在 3 倍内视为噪声带，
  超过 3 倍再看是否结构性退化（例如会话读取退回全量、检索失去索引计划）。
- 会话用例的耗时主要随读取窗口而非历史总量变化；若 10k 回合相对 1k 出现
  接近线性的增长，应检查是否退回了全量读取。
- 记忆用例的 keyword / hybrid 随条目数增长是预期；dense 走 HNSW 索引，正常
  应显著低于 keyword 全表匹配。dense 突然与 keyword 同量级，通常意味着索引
  统计缺失、优化器回退了全表扫描。

### 明确不覆盖

- **召回质量**：合成向量是噪声，dense / hybrid 的分数与排序没有语义；本页
  只测索引与 IO 开销。
- **容量规划**：本页不给「多少用户 / 多少 QPS 需要几核」的结论，那是部署
  阶段的事。
- LLM 调用链、提示词、前端渲染均不进入本基准。
- SQLite 回退是 keyword-only 对照面，不代表生产检索能力。

## 与其它门禁的边界

- `bench_core --self-check` / `api-smoke --self-check` / `bench-scale
  --self-check` 只校验注册表与基线键集合，不跑计时、不建库，适合每次门禁链
  执行；`bench-scale --self-check` 不依赖 SeekDB 容器；
- `--gate` 只判定数量级回归，不替代 `tests-all` / `coverage-gates` 的正确性
  门禁；
- 基线文件是纯数据（JSON），不引入新依赖、新 env 键或数据库迁移。

## 前端构建产物体积基线（R4-1）

管理台前端（`frontend/`）的生产构建体积是独立回归面：`pixi run bundle-check`
解析 `dist/.vite/manifest.json`，把入口静态闭包（初始加载 JS）与路由级动态
chunk 分开计量。构建产物由 `cd frontend && pixi run build` 生成
（`vite.config.ts` 开启 `build.manifest`）；门禁不重复构建。

### 阈值与触发条件

- 初始加载 JS 总量上限 **1,000,000 字节**（1 MB）：超过即必须继续拆分；
- 动态 chunk 下限 **3** 个：少于 3 个说明路由级拆分未生效；
- dist 缺失 / manifest 缺失或不可解析 / manifest 引用的产物文件缺失均判失败；
- 阈值常量的唯一来源是 `frontend/scripts/check_bundle_budget.mjs`
  （`INITIAL_JS_BUDGET_BYTES` / `MIN_DYNAMIC_CHUNKS`），文档不复制数值口径之外
  的判定逻辑。

门禁输出末行为固定标记
`[bundle-budget] PASS total=<初始 JS 字节> lazy=<动态 chunk 数>`；失败输出
`[bundle-budget] FAIL reason=<原因码>` 并以非 0 退出。

### 当前构建聚合基线（同机实测）

R4-1 将全部路由页改为 `React.lazy` 独立分包，共享壳（`AppShell` /
`ToastProvider` / 令牌门）保持 eager。下列基线为**聚合口径**：初始加载 JS
（`index.html` 入口静态闭包）与动态 chunk 总量分开计量，gzip 用 Node 内置
`zlib.gzipSync`（默认参数）计算，与 `frontend/scripts/check_bundle_budget.mjs`
的 `measure()` 同工具同参数。逐 chunk 的文件名与字节会随内容哈希变化，
不在文档固化——**明细以 `pixi run bundle-check` 输出为准**。

| 指标 | R4-1 前（单 chunk） | 当前（路由级拆分） |
|---|---:|---:|
| 初始加载 JS | 717,443 B（gzip 213,912 B） | 389,799 B（gzip 123,627 B） |
| 动态 chunk | 0 | 25 个 / 340,756 B（gzip 110,888 B） |
| JS 产物合计 | 717,443 B | 730,555 B（gzip 234,515 B） |
| 构建耗时（Vite 自报 `✓ built in`，暖缓存复跑） | 5.96s | 3.08s |

构建耗时口径统一为 Vite 自报 `✓ built in` 的暖缓存复跑（同一棵树上第二次
`pixi run build`），随机器负载与缓存状态波动，只做同机观察、不作门禁；首跑
冷启动数字与热跑不并列（本机冷缓存首跑约 14.8s，仅供对照）。根门禁判定仍
以 `bundle-check` 的初始 JS 上限与动态 chunk 下限为准；样式产物仍为单一文件，
路由拆分未产生独立样式 chunk。

### 运行

```bash
cd frontend && pixi run build           # 生成 dist + manifest
cd frontend && pixi run bundle-check    # 体积门禁（须先 build）
```

CI 的 `frontend` job 在 `Build` 步骤之后执行 `pixi run bundle-check`；本地全链
为 `pixi run build && pixi run bundle-check`。
