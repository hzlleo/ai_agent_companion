# R4-8 规模与压测（方案乙：基准面 + 瓶颈根修）——任务书

> 用户拍板（2026-11-30）：走方案乙。R4 最后一片；完成后暂停，Live 阶段（A）推迟。
> 真源：本文件 + `docs/LEDGER.md` §2 硬约束全文 + §4「R4 方向拍板」。

## 0. 范围与非范围

**范围内**：
- 新增 `scripts/bench_scale.py`：真 SeekDB 容器 + 真 SQLite 上的规模基准，合成数据、固定种子、输出 JSON + Markdown 表；接 `pixi run bench-scale`（根 pixi）。
- 长会话面：合成 1k / 10k 回合会话，量 `resume_session` 延迟与峰值内存；修 `get_session` 全量读的根因。
- 万级记忆面：向 SeekDB 灌 1k / 10k / 100k 条合成记忆，量 `search()` 三模式（keyword / dense / hybrid）的 p50 / p95；SQLite 回退同规模对照。
- 真实 embedder（Ollama bge-m3）单独量一次单条嵌入延迟（模型到位后；未到位则记「待补」不阻塞）。
- 瓶颈修复：**只修基准面暴露的瓶颈**，每个修复独立提交、独立守卫。
- 文档：`docs/backend/performance.md` 增「规模基准」节；`docs/LEDGER.md` §5 记录。

**非范围**（禁止碰）：
- 不改 LLM 调用链、不改提示词、不改前端。
- 不做容量规划文档（方案丙的内容——Live 阶段产出）。
- 不引入新第三方依赖（基准只用既有 `httpx` / `sqlalchemy` / `pydantic`）。
- 不改 `max_history_turns` 默认值（64）；不改 `MemorySearchQueryDTO.limit` 上限（50）。

## 1. 硬约束（全文引用，逐条适用）

LEDGER §2 硬约束 1-16 全文适用，特别强调：
- **16. 证据文件不入仓**：`docs/evidence/` 是本地产物。本切片的基准输出同样**不入仓**——`bench_scale.py` 默认写到 `docs/evidence/scale/`（被 `.gitignore` 覆盖）；只有**基线文件** `scripts/.scale_baseline.json` 入仓（与 `.bench_baseline.json` 同形态：median / p95 上限 + `max_ratio`）。
- **§20 修正必须根修**：发现的瓶颈不得用「调大超时」「加缓存掩盖」处理。
- **1.4 全量原生异步测试**；**1.5 禁盲目对提示词做长度合规换行**；**15.x 注释 Google Style 中文禁元数据**。
- **2.3**：基准暴露的、不在本任务书清单内的性能问题，**报告给主 Agent，不自行修复**。

## 2. 已确认的瓶颈（必修，各带守卫）

### B1 `get_session` 全量读 → `resume_session` O(N) 加载
- **位置**：`backend/src/packages/harness/memory/service.py:1294-1307`（`select(ChatMessageRow).where(...).order_by(seq.asc())` 无 limit）；`backend/src/packages/harness/chat/service.py:1234`（`detail.messages[-max_history_turns:]`）。
- **现象**：10k 回合会话 = 加载 20k 行（含 `content` + `meta` JSON）→ 逐行 `_message_dto`（每行 `ChatMessageMetaModel.model_validate`）→ 丢弃除最后 128 条外的全部。`max_history_turns` 默认 64。
- **根修**：`ChatSessionService.get_session` 增可选参数 `tail_limit: int | None = None`（None = 既有全量语义，**零变更**——API 端点 `GET /sessions/{id}` 与其余 19 个调用方不受影响）；非 None 时 SQL 层 `ORDER BY seq DESC LIMIT n` 子查询再 `ORDER BY seq ASC`，`message_count` 仍取会话行的计数列（不靠 `len(messages)`）。`resume_session` 传 `tail_limit=state.max_history_turns`，`detail.messages[-N:]` 退化为恒等切片（保留以守语义）。
- **守卫**（`test_chat_persistence.py`）：(a) 既有 `test_resume_truncates_to_history_window` 零改动通过；(b) 新增「tail_limit 不改变回放结果」——同一会话全量 resume 与 tail resume 的 `state.turns` 逐条相等；(c) 新增「tail_limit 下 SQL 带 LIMIT」——用 SQLAlchemy 事件或 `echo` 捕获语句，断言含 `LIMIT`；(d) `include_variants=True` 与 `tail_limit` 组合：变体只嵌套尾部窗口内的父回合。
- **变异**：去掉 `tail_limit` 传递（`resume_session` 改回全量）→ (c) 红。

### B2 `resume_session` 日志里的 `persisted=` 计数
- **位置**：`chat/service.py:1243` `len(detail.messages)`——tail 后只反映窗口长度，日志语义失真。
- **根修**：改记 `detail.message_count`（会话行计数列，权威）。守卫：断言日志字段来自 `message_count`。

## 3. 基准面设计（`scripts/bench_scale.py`）

**结构**沿用 `bench_core.py`：`@dataclass(frozen=True) ScaleCase` / `ScaleMeasurement`；`_CASES` 注册表；模式 `--gate` / `--update` / `--self-check` 互斥；基线 `scripts/.scale_baseline.json`。

**与 `bench_core.py` 的差异**（必须在模块 docstring 写明）：
- `bench_core` 是纯函数微基准（不碰数据库）；`bench_scale` **需要真引擎**——前置 `docker start seekdb-smoke`，缺 SeekDB 时 **pytest.fail 不 skip**（与 `tests-seekdb` 同口径）。SQLite 面用 `tmp_path` 临时库，不需容器。
- 绝对耗时跨机无意义；`max_ratio` 默认 **3.0**（比 `bench_core` 的 10.0 严——数据库路径噪声小于纯函数但仍有）。

**用例清单**（每个用例：预热 1 次 + 取样 5 次，记 median / p95 / 峰值 RSS）：

| 名称 | 规模点 | 测量 |
|---|---|---|
| `resume_session.sqlite` | 1k / 10k 回合 | `resume_session` 墙钟；`tracemalloc` 峰值 |
| `resume_session.seekdb` | 1k / 10k 回合 | 同上（真 SeekDB） |
| `memory_search.keyword.seekdb` | 1k / 10k / 100k 条 | `search(mode=keyword, limit=10)` 墙钟 |
| `memory_search.dense.seekdb` | 同上 | `search(mode=dense)`（mock 向量，固定种子） |
| `memory_search.hybrid.seekdb` | 同上 | `search(mode=hybrid)` |
| `memory_search.keyword.sqlite` | 1k / 10k | 回退存储对照（100k 若单次 >30s 跳过并记「超时」） |
| `embedder.bge-m3.single` | 单条 | 真实 Ollama 嵌入延迟；模型未就绪记 `null` 不红 |

**合成数据**：
- 会话：`role` 交替 user/assistant，`content` 从固定词表按种子生成 40-80 字，`meta` 含 1 个固定键（让 `_message_dto` 的 `model_validate` 真跑）。
- 记忆：`MemoryIndexEntryDTO` 按 `episode_to_index_entry` 的形态构造；向量 `dim` 取 `SeekDBStore` 配置的 `vector_dim`（读 `config`，不硬编码），用 `random.Random(seed).gauss` 归一化——**不是**真实语义向量，只测索引 / IO 开销；文档须写明「不反映召回质量」。
- 灌库：`upsert` 分批（每批 500），灌库耗时不计入用例。
- 清理：每个规模点开始前 `DELETE WHERE persona_id = <bench persona>`；脚本结束删 bench persona。

**输出**：`docs/evidence/scale/<timestamp>.json` + 同名 `.md`（表：用例 × 规模 × median / p95 / RSS）；`--gate` 时打印实测 / 基线比值。

## 4. 验收标准

1. `cd backend && pixi run pytest src/tests/unit/test_chat_persistence.py src/tests/unit/test_memory_service.py --asyncio-mode=auto` 全绿；B1 的四条守卫通过；变异矩阵见 §2。
2. `pixi run bench-scale` 在 SeekDB 容器就绪时 exit 0，输出 JSON + Markdown；缺容器时 exit 非 0 且信息指向 `docker start seekdb-smoke`。
3. `pixi run bench-scale -- --self-check` exit 0（注册表与基线键集双向一致）。
4. 根 `pixi run gates` PASS；prose-pin 75；断言棘轮按 `assertion_freeze.py --update` 后 `--enforce`。
5. 主 Agent 跑 `verify-slice --with-seekdb --with-frontend` 出证据（本地，不入仓）。
6. `docs/backend/performance.md` 增节；`docs/LEDGER.md` §5 记录（命令 / 退出码 / 变异 / 发现但未修的问题）；LEDGER 不写「复审通过」。

## 5. 实施纪律（子 Agent 必读）

- **禁任何 git 命令**（含 status / diff / log）；禁子代理；只跑 §4.1 的测试文件 + 改动文件的 `mypy` / `ruff check` + `bench-scale --self-check`；全量门禁由主 Agent 跑。
- **删除或替换既有测试必须在报告中逐条列明**。
- 所有新增 pytest 断言用机器值（数值 / 字段 / 捕获的 SQL 文本），**禁钉措辞**（prose-pin 棘轮基线 75）。
- 禁 `as any` / `type: ignore` / `noqa` / 裸 dict 传 DTO / lazy import。
- 发现 §2 之外的瓶颈 → 报告，不修（硬约束 2.3）。

## 6. 报告格式

逐条：修改位置（文件:行）/ 新增用例清单 / 既有测试改动清单 / 变异矩阵 / 基准结果表（贴 Markdown）/ 发现但未修的问题 / 命令 + 退出码 / 偏离任务书之处（逐条列明理由）。
