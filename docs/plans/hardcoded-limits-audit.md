# 全仓硬编码上限审计——结论（2026-12-08）

Oracle 只读审计（2026-12-08；审计树 `c7d80c5`）；逐条裁决表见 [hardcoded-limits-verdicts.md](hardcoded-limits-verdicts.md)。
完整裁决表：`hardcoded-limits-verdicts.md`（1048 行；595 行全覆盖，评审者做了「每一行原样出现、顺序一致、类别与动作合法」的精确校验）。

## 1. 结论

A 8 行、B 298 行（其中 167 行已是配置项）、C 289 行（含 38 行「不是上限」的误列）；**必须整改 131 行**，另 7 行取决于死代码裁定。整改共需 **107 个新键**：后端 74、沙盒自有 env 27、暂缓 6。两份盘点实际 413 + 182 行（后者自报 183），17 行在两份里重复收录；逐行重定位后**值全部未变**，只有行号漂移（如 `CHAT_TOOL_STEP_CAP` 448→452、`STREAM_GATE_MAX_CHARS` 453→457）。

## 2. A 类清单（上限名 → 公式 → 来源参数）

记 C = `max_context_length`、I = `max_input_tokens`、O = `max_output_tokens`、T = 现有估算器 `estimate_text_tokens`（`chat/world_book.py:114-131`）。

- 请求 `max_tokens`（B003）→ `m = params.max_tokens ?? default_params.max_tokens ?? O`，再 `min(m, O)` → 来源 O。
- 输入预算 → `min(I, C − m)` → 来源 I、C、m。
- 上下文预算 → `输入预算 − 固定段 − ceil(5% × 输入预算)`；固定段 = T(system 提示) + T(工具 schema) + T(历史后指令) + 8 × 消息条数；下限 `max(·, T(当前回合))`。
- 有效历史窗口 → 从最新回合累加 T，不超上下文预算，再受 `CHAT_MAX_HISTORY_TURNS`（64）封顶。
- 工具循环守卫 → 每步重发前超预算即先截最旧工具结果。
- 梦境候选上限 → `min(50, floor((I_dream − 固定段) / T(500 字)))`，下限 1。
- 已有的派生：base64 长度帽 `4×ceil(bytes/3)`（B329 保持；B353/B370 须改取**生效配置值**——现在 env 调大字节帽后 DTO 仍按旧长度拒绝）；预算翻页上限 `ceil(预算上限 / 200)`（B293/B383/B404）。

## 3. 派生模块与一致性问题

- 位置：纯函数模块 `llm/limits.py`；估算器从 chat 域**移到** `core/`（llm 不能反向依赖 chat，且禁止 re-export）。
- 解析点：按角色解析到条目之后、compose 之前——条件路由之后才知道实际承接的条目，所以由网关暴露纯查询 `resolve_limits(role, …)`，compose 拿预算再裁剪；网关发送前做终检。
- 校验：三字段必填 ≥1；`I + O ≤ C`；`default_params.max_tokens ≤ O`，缺省回落到 O。
- 迁移建议甲案：装配期 fail-loud + 向导一次性补录；乙自动向端点查询回填；丙回落保守缺省（静默降级，不推荐）。
- 「各块预算之和 vs 最大输入」：**今天无法核对**——仓库里没有最大输入这个数，`estimated_system_tokens`（`service.py:712`）只是观测字段。五个有帽块之和 9100 字符，历史最坏 64×2000 = 128000 字符，另有三处**无帽**直接进 system 提示：卡片正文字段（`chara_card.py:253-260`）、世界书 constant 条目与缺省不限的 `token_budget`（`:207-208`）、工具 schema。
- 实质缺陷：核心记忆块帽 2400 只够 1.2 个满块（四块各可存 2000）；搜索日预算没有 `le=DAILY_BUDGET_MAX`（`models.py:1572-1575`），计数器最多数到 10000；CLI 把整条回复送 TTS 而合成上限 500 是拒绝界（`cli.py:218`、`voice_models.py:65`）；`DreamJobConfig` / `LifecycleConfig` 被盘点标成 config field，实际生产恒取缺省（`dreaming.py:769`）；前端采样率写死 16000 而后端可配。

## 4. 字符 ↔ token

沿用仓库约定：CJK 1 token/字，其余 4 字符/token。经验值（未在本部署实测）：中文约 0.7–1.0 token/字，英文约 4 字符/token。派生量**一律以 token 为准**，有文本就逐段估算，不用混合比例；预算算术按 CJK 1 token/字取最坏值。聊天模板开销不计入，靠 5% 预留兜。

## 5. 分片与 T30-A

S0 = T39 字段与迁移 → S1 派生模块 → S2 注入块帽转配置 → S3 停机路径 → S4 通道与重试 → S5 沙盒树 → S6 清理 → S7 = T11。**只有 S1 改默认行为，共两处**：请求体默认带 `max_tokens`；溢出时从端点 400 变为按预算裁剪。其余都是搬常量、缺省等于现值。

**T30-A 口径**：「连接保留到 worker 收尾完成（上限 3 秒）」是 **B**——与模型能力无关；键 `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`（`ServerConfig`），缺省 3.0，企微 / QQ / WhatsApp 共用（台账写「同一上限」）。同路径其余数值全是 B：通道停机等待 5 秒、调度器 10 秒、后台 drain 10 秒（均在 `app/main.py:260-265`）→ `ServerConfig` 三个键；`BackgroundTaskManager.shutdown` 缺省 30 秒与实际传入的 10 秒是双源；调度器排水 5 秒（`scheduler.py:197`，盘点漏列）→ `SCHEDULER_DRAIN_TIMEOUT_SECONDS`；入站队列 64 / worker 2 / 去重环 1024 → `ChannelCommonSettings`。任务书要点：本片只加那一个新键和一条「收尾上限 < 停机等待」校验；**3 秒多半短于一次真实生成**（未实测），它救得回的是快回复，须可配置正为此。

VERDICTS.md「T30-A 要遵循的口径」一节的补充（原文要点）：
- 放 `ServerConfig` 的理由：runner 在 `_startup_channels(app, settings)` 里构造（`main.py:655-661` 读各通道分节），可经构造参数 `worker_drain_timeout_seconds` 注入，形态同 `reply_window_seconds`（`wecom_runner.py:192`）。
- 通道 runner 停机等待 5 秒：七个 runner **串行**等待（`main.py:1279-1291`），最坏 7×5 秒。约束：收尾上限 + 关连接握手余量 < 本值（3 + 余量 < 5）。本片仍是常量。
- 方案 A 第二步保留连接期间心跳照常。心跳间隔 30 秒、应答超时 10 秒都大于 3 秒的收尾窗，窗内一般不会到期——除非停机时恰有心跳在途且已等待超过 7 秒。
- 行为定性：T30-A 本身是已拍板的修复（生命周期语义变）；新键缺省等于拍板的 3 秒，不改动任何既有缺省。验收时应用真实 `ChannelRouter` 证明「快速回复能送达、慢回复在上限处被取消且计数」。

## 6. 遗漏与误列

- 误列 38 行：默认值、判定阈值、下界、节奏间隔、未启用的界（清单见 VERDICTS.md §Q5.1）。
- 遗漏：调度器排水 5 秒；`gateway.py:180-182` 才是重试缺省的生产生效点；卡片正文与世界书的无帽输入；B 站工具参数的后端侧镜像；十余处内联 `[:200]` 诊断截断；compose 未设 `stop_grace_period`（停机链最坏 10 + 5×启用通道数 + 10 秒且串行）。
- `TaskQueue` 与 `core/cache.py` 生产零消费——按台账 2.2 给了三案，建议删除。

## 7. 已核实 / 未验证

已核实：台账 §2/§4 相关拍板、`model_entry.py` 全文、compose 链与全部块渲染函数、停机链与三个 runner、配置登记面、595 行逐行重定位。未验证：主模型真实上下文长度与 tokenizer、实际 token 比例、`TTS_TEXT_MAX_CHARS` 是否服务端硬限、部署机生成速度、Docker 缺省停止宽限期、uvicorn graceful 超时。

**需用户拍板的三处口径**（均在 VERDICTS.md §0，各三案，审计建议列在前）：
1. 「调用方自带参数的校验界」与「存储字段长度界」按 C 处理——全仓 133 行（分页 `le=200`、字段 `max_length`、工具参数界）。甲：按 C 保持（建议——这些是 API 契约，前端 / 沙盒镜像它们，改一处要同步多处；逐个转配置是上百个键、每个六登记面）；乙：全部逐个转配置（字面符合「全仓」，成本最高，收益最低）；丙：只转「直接决定进模型上下文的界」（如 `ReadTextArgsModel.max_chars`），其余保持 C。
2. 沙盒三棵树的内部数值（硬约束 17 要求源码完全隔离，只能走沙盒自有 env）。甲：只转「进模型上下文的量」与资源上限，共 9 个键，计时类保持代码常量（建议）；乙：27 个全部转沙盒 env；丙：沙盒树整体豁免。
3. `core/background_tasks.py` 的 `TaskQueue` 与 `core/cache.py` 生产零消费（硬约束 2.2）。甲：删除并同步测试（建议）；乙：保留并把缺省转配置（新增 CoreSettings 六个键）；丙：保留现状、台账记为豁免（与「全仓」字面冲突，需用户明示）。

另有一处需用户决定（Q2.3）：只承接 `embed` 角色的条目没有「输出 token」——`max_output_tokens` 对它是 0 还是仍要求 ≥1，需用户定（建议允许 0 并写进文档）。

**拍板结果（2026-12-09）**：三处口径全部由用户拍板——① 133 行校验界：方案甲，做「上限派生」时一并做方案丙；② 沙盒三棵树：先做方案甲（9 个键），之后 Live 测试时如发现它们与其它未转成可配置的写死内部数值有关联的问题，再做方案乙（27 个全转）；③ `TaskQueue` 与 `core/cache.py`：先只注释掉并标明原因，等产品设计上确认确实不会做多实例后再完整删除。Q2.3（embed 专用条目的输出为 0）：用户未及答复，主 Agent 按审计建议先行推进，落台账切片 15 记录的读法。
