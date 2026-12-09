# 全仓硬编码上限审计——逐条裁决表（树 c7d80c5，分支 fix/stop-path-t30a）

> 只读审计产物（2026-12-08 审计，审计树 `c7d80c5`，当时在分支 `fix/stop-path-t30a` 上）。入库稿为通过文档门禁改了三处措辞（两处「另有一处需用户决定」、一处源码注释引文改为中文转述）；逐字原文与两份输入盘点留存在审计机器的本地资料里。输入：两份盘点 `backend-limits.raw.txt`（413 行）与 `other-limits.txt`（实为 182 行）。逐行按名字在当前树重新定位，行号以现树为准；值与盘点不同或行号漂移的在理由列注明。

## 0. 判定口径（对用户原则的落地解释）

用户原则（台账 §4 T11 原则，逐字）：「重发预算 和 其他类似地方都要做成基于模型 上下文长度、最大输入输出 和 对应公式派生的（如果不适合做成公式派生的，那就必须做成可配置的，当前值为默认值）。」「全仓存量的硬编码上限都清一遍」。

- **A 公式派生**：量纲是 token（或由 token 换算的字符 / 字节展开），且是模型条目能力字段（`max_context_length` / `max_input_tokens` / `max_output_tokens`）或已是配置的数据的函数。公式、来源参数、取整与下限保护见 §Q2。
- **B 可配置**：限制系统运行时行为（容量、时长、次数、尺寸、重试）且运维有调整动机，与模型能力无关。已是 env / config.yaml 配置项的记「已满足」，缺省值不动；今天写死的给出键名与归属，当前值即缺省。
- **C 结构常量**，满足其一：① 单位换算；② 外部协议 / 平台常量；③ wire 镜像（前后端、后端与沙盒、配置模型与存储模型对同一契约的两处定义，值必须相等，有漂移门或同值测试把守）；④ 纯算法形状（改它等于改算法而不是调参：递归跳数、nonce 字节数、指纹长度、判定用的置信度 / 阶段阈值、规则表参数）；⑤ 调用方自带参数的校验界（分页、请求字段长度——值由调用方每次请求给出）；⑥ 诊断文本截断；⑦ 工程门禁 / 开发工具常量（覆盖率、体积预算、基准脚本、安装向导、控制台 CLI）；⑧ 部署编排字段（compose / Dockerfile 自身即配置面）。
- 「动作」列：**整改** = 今天写死、须新增派生或配置键；**已满足** = 已是配置项或已由公式派生，缺省保持；**保持** = C；**误列** = 不是上限（默认值 / 阈值 / 刻度 / 下界），不在三类动作内；**暂缓** = 取决于死代码裁定。

**需用户确认的三处口径**（每处三案，审计建议列在前）：

1. 「调用方自带参数的校验界」（⑤）与「存储字段长度界」（③）按 C 处理——全仓 133 行（分页 `le=200`、字段 `max_length`、工具参数界；脚本计数）。甲：按 C 保持（建议：这些是 API 契约，前端 / 沙盒镜像它们，改一处要同步多处；逐个转配置是上百个键、每个六登记面）；乙：全部逐个转配置（字面符合「全仓」，成本最高，收益最低）；丙：只转「直接决定进模型上下文的长度的界」（如 `ReadTextArgsModel.max_chars`），其余保持 C。
2. 沙盒三棵树（`docker/tool-sandbox-agent`、`browser-sidecar`、`wechat-gui`）的内部数值——台账硬约束 17 要求源码完全隔离，只能走沙盒自有 env（compose 透传）。甲：只转「进模型上下文的量」与资源上限（http_fetch 正文帽、B 站响应与结果帽、截图宽 / 高 / 字节帽、标签页帽、agent 请求体帽、HTTP 头帽，共 9 个），计时类保持代码常量（建议）；乙：27 个全部转沙盒 env；丙：沙盒树整体豁免。
3. `core/background_tasks.py` 的 `TaskQueue` 与 `core/cache.py` 在生产零消费（只有测试引用；`pools/manager.py:74` 仅在 docstring 提到 `core.cache`）——台账硬约束 2.2。甲：删除并同步测试（建议：`cache.py:4` 自述「未来多实例化时再评审引入分布式缓存」，现在没有消费面）；乙：保留并把缺省转配置（新增 CoreSettings 六个键）；丙：保留现状、台账记为豁免（与「全仓」字面冲突，需用户明示）。

**拍板结果（2026-12-09，用户）**：① 方案甲——按结构常量保持；做「上限派生」时一并做方案丙（只转「直接决定进模型上下文的长度的界」）。② 先做方案甲（9 个键）；之后 Live 测试时如发现它们与其它未转成可配置的写死内部数值有关联的问题，再做方案乙（27 个全转）。③ 先只注释掉并标明原因；等产品设计上确认确实不会做多实例后再完整删除。Q2.3（embed 专用条目的 `max_output_tokens`）：用户未及答复，主 Agent 按审计建议（允许 0 并写进文档）先行推进，落台账切片 15 记录的读法。

## 1. 逐条裁决

格式沿用盘点行：`path:line | NAME | value | what it bounds | how it can be changed today`，末尾追加 `| A/B/C | formula or key | rationale | 动作`。盘点一的 `app` 组（B397–B413）与盘点二 Tree 1（O001–O023）是同一批行的重复收录，两处都给裁决并互相引用。

## 盘点一：backend/src/packages/harness（413 行）


### llm（16 行）

```
backend/src/packages/harness/llm/llm_models.py:80 | DEFAULT_TOP_LOGPROBS | 20 | default top-N candidates per returned position | code constant (env LLM_TOP_LOGPROBS overrides default) | B | 已配置：env LLM_TOP_LOGPROBS（LlmEndpointConfig.top_logprobs，models.py:412） | env 缺省的镜像常量（client/gateway 构造缺省同值，装配期由 main.py:309 注入）；缺省 20 保持。是否为端点协议上限未验证 | 已满足
backend/src/packages/harness/llm/llm_models.py:81 | DEFAULT_PROMPT_LOGPROBS | 20 | default prompt-token logprobs count | code constant (env LLM_PROMPT_LOGPROBS overrides default) | B | 已配置：env LLM_PROMPT_LOGPROBS（LlmEndpointConfig.prompt_logprobs，models.py:417） | env 缺省的镜像常量（main.py:310 注入）；缺省 20 保持 | 已满足
backend/src/packages/harness/llm/llm_models.py:287 | max_tokens (field) | None default, ge=1 | per-request max generation tokens — NOT baked to a number; prime candidate for derivation from model max-output | request param (caller/model entry) | A | request_max_tokens = 显式参数 ?? default_params.max_tokens ?? entry.max_output_tokens；装配期校验 default_params.max_tokens ≤ max_output_tokens，请求期 min(m, max_output_tokens) 夹取 | 条目级最大输出成为缺省来源（来源参数：LlmModelEntry.max_output_tokens）。现状 None = 端点默认；落地后请求体默认携带 max_tokens——唯一一处默认 wire 行为会变的派生，须在 T39 任务书写明 | 整改
backend/src/packages/harness/llm/gateway.py:116 | DAY_BUCKET_MS | 86_400_000 | daily usage-count window for budget enforcement | code constant | C | — | 单位换算（UTC 日桶毫秒） | 保持
backend/src/packages/harness/llm/gateway.py:118 | SLOW_CALL_WARN_MS | 10_000 | warn-log threshold for slow LLM calls | code constant | C | — | 观测阈值（慢调用告警线，gateway.py:958 只用于日志），不是预算 | 保持
backend/src/packages/harness/llm/client.py:114 | _BODY_SNIPPET_LIMIT | 500 | error-details response-body snippet truncation | code constant | C | — | 诊断文本截断（错误 details 的响应体片段） | 保持
backend/src/packages/harness/llm/client.py:359 | retry_attempts (ctor default) | 3 | max attempts for retryable LLM calls (408/429/5xx) | ctor default (call-site) | B | LLM_RETRY_ATTEMPTS（LlmEndpointConfig，env 前缀 LLM_）缺省 3 | 传输重试次数上限（408/429/5xx）——重发预算同类，与模型能力无关。生产实际生效点是 gateway.py:180 的同值构造缺省（main.py:305 构造网关未传） | 整改
backend/src/packages/harness/llm/client.py:360 | retry_wait_seconds (ctor default) | 0.5 | exponential backoff multiplier (derived cap = value × 8) | ctor default (call-site) | B | LLM_RETRY_WAIT_SECONDS（LlmEndpointConfig）缺省 0.5 | 指数退避基数；退避封顶 = 值×8（client.py:554 max=max(1.0, w×8)）属公式内常量 | 整改
backend/src/packages/harness/llm/client.py:361 | retry_after_max_seconds (ctor default) | 30.0 | cap on honored 429 Retry-After wait | ctor default (call-site) | B | LLM_RETRY_AFTER_MAX_SECONDS（LlmEndpointConfig）缺省 30.0 | Retry-After 等待封顶（client.py:547-554 tenacity） | 整改
backend/src/packages/harness/llm/route_policy_models.py:64 | start_hour/end_hour bounds | 0-23 | route condition time-window bounds | validation bound on config.yaml route_policies field | C | — | 物理量程校验界（小时 0-23） | 保持
backend/src/packages/harness/llm/route_policy_models.py:111 | min_intimacy_level bound | 0-3 | route condition intimacy lower edge | validation bound on config.yaml field | C | — | 枚举规模校验界（亲密等级 0-3，同 RELATIONSHIP_MAX_INTIMACY_LEVEL） | 保持
backend/src/packages/harness/llm/route_policy_models.py:113 | max_intimacy_level bound | 0-3 | route condition intimacy upper edge | validation bound on config.yaml field | C | — | 枚举规模校验界（亲密等级 0-3） | 保持
backend/src/packages/harness/llm/route_policy_models.py:185 | priority (default) | 0 | route policy evaluation ordering | config.yaml route_policies[].priority | C | — | 不是上限：路由策略排序缺省值 0 | 误列
backend/src/packages/harness/llm/intimate_models.py:52 | DEFAULT_INTIMATE_MIN_INTIMACY_LEVEL | 2 | min intimacy level triggering intimate channel | code constant (default of env LLM_INTIMATE_MIN_INTIMACY_LEVEL) | B | 已配置：env LLM_INTIMATE_MIN_INTIMACY_LEVEL | env 缺省的镜像常量；缺省 2 保持 | 已满足
backend/src/packages/harness/llm/intimate_models.py:85 | temperature (field) | None default, bound 0-2 | intimate channel sampling temperature (2.0 ceiling) | env LLM_INTIMATE_TEMPERATURE | C | — | wire 值域：OpenAI 兼容 temperature ∈ [0,2]（与 ChatRequestParams.temperature le=2.0 同源）。现行号 85（盘点记 90——90 行是 min_intimacy_level 的 le=3，行号记错，值未变） | 保持
backend/src/packages/harness/config/model_entry.py:96 | concurrency (field) | None default, ge=1 | per-model-entry concurrency cap (None = global semaphore 5) | config.yaml llm.models[].concurrency | B | 已配置：config.yaml llm.models[].concurrency（None = POOLS_LLM_SEMAPHORE_LIMIT） | 已是配置项；缺省 None 保持 | 已满足
```

### pools（1 行）

```
backend/src/packages/harness/pools/llm_pool.py:95 | reset_timeout_ms (ctor default) | 60_000 | breaker cooldown ms when constructed without settings | ctor default (wired from POOLS_CB_RESET_TIMEOUT_SECONDS) | B | 已配置：env POOLS_CB_RESET_TIMEOUT_SECONDS（llm_pool.py:271 装配注入） | 构造缺省 60_000 是配置缺省 60 秒的镜像（双源）；同函数的 fail_max=5 同理（盘点漏列，见 Q5） | 已满足
```

### config (all env fields also settable via nested `PREFIX__FIELD`; .env backed)（68 行）

```
backend/src/packages/harness/config/models.py:192 | ServerConfig.port | 8000 | API listen port | env SERVER_PORT | B | 已配置：env SERVER_PORT | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:193 | ServerConfig.workers | 1 | uvicorn worker processes | env SERVER_WORKERS | B | 已配置：env SERVER_WORKERS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:240 | DatabaseConfig.port | 2881 | SeekDB MySQL-protocol port | env DATABASE_PORT | B | 已配置：env DATABASE_PORT | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:249 | DatabaseConfig.pool_size | 10 | DB pool resident connections | env DATABASE_POOL_SIZE | B | 已配置：env DATABASE_POOL_SIZE | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:250 | DatabaseConfig.max_overflow | 20 | DB pool overflow cap | env DATABASE_MAX_OVERFLOW | B | 已配置：env DATABASE_MAX_OVERFLOW | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:251 | DatabaseConfig.pool_recycle | 3600 | connection recycle seconds | env DATABASE_POOL_RECYCLE | B | 已配置：env DATABASE_POOL_RECYCLE | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:307 | LogConfig.retention | "30 days" | log retention window | env LOG_RETENTION | B | 已配置：env LOG_RETENTION（台账硬约束 14：保留 30 天） | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:359 | PoolsConfig.thread_pool_size | 8 | shared thread pool workers | env POOLS_THREAD_POOL_SIZE | B | 已配置：env POOLS_THREAD_POOL_SIZE | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:360 | PoolsConfig.http_max_connections | 100 | shared HTTP pool max connections | env POOLS_HTTP_MAX_CONNECTIONS | B | 已配置：env POOLS_HTTP_MAX_CONNECTIONS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:361 | PoolsConfig.http_max_keepalive_connections | 20 | HTTP pool keepalive connections | env POOLS_HTTP_MAX_KEEPALIVE_CONNECTIONS | B | 已配置：env POOLS_HTTP_MAX_KEEPALIVE_CONNECTIONS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:364 | PoolsConfig.http_connect_timeout_seconds | 5.0 | HTTP connect timeout | env POOLS_HTTP_CONNECT_TIMEOUT_SECONDS | B | 已配置：env POOLS_HTTP_CONNECT_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:367 | PoolsConfig.http_timeout_seconds | 30.0 | HTTP per-request total timeout | env POOLS_HTTP_TIMEOUT_SECONDS | B | 已配置：env POOLS_HTTP_TIMEOUT_SECONDS | 已是 env 配置项；缺省 30.0 保持 | 已满足
backend/src/packages/harness/config/models.py:368 | PoolsConfig.llm_semaphore_limit | 5 | global LLM concurrency fallback (per-entry None) | env POOLS_LLM_SEMAPHORE_LIMIT | B | 已配置：env POOLS_LLM_SEMAPHORE_LIMIT | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:371 | PoolsConfig.llm_request_timeout_seconds | 120 | LLM single-request timeout | env POOLS_LLM_REQUEST_TIMEOUT_SECONDS | B | 已配置：env POOLS_LLM_REQUEST_TIMEOUT_SECONDS | 已是 env 配置项；缺省 120 保持。隐含约束：须 ≥ max_output_tokens ÷ 端点最低生成速度（长回复否则超时）——T39 落地后建议装配期告警 | 已满足
backend/src/packages/harness/config/models.py:374 | PoolsConfig.cb_fail_max | 5 | breaker consecutive-failure threshold | env POOLS_CB_FAIL_MAX | B | 已配置：env POOLS_CB_FAIL_MAX | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:375 | PoolsConfig.cb_reset_timeout_seconds | 60 | breaker cooldown seconds | env POOLS_CB_RESET_TIMEOUT_SECONDS | B | 已配置：env POOLS_CB_RESET_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:412 | LlmEndpointConfig.top_logprobs | 20 | top-N logprobs (None = omit field) | env LLM_TOP_LOGPROBS | B | 已配置：env LLM_TOP_LOGPROBS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:417 | LlmEndpointConfig.prompt_logprobs | 20 | prompt logprobs count | env LLM_PROMPT_LOGPROBS | B | 已配置：env LLM_PROMPT_LOGPROBS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:422 | LlmEndpointConfig.daily_budget_global | 0 (hard cap 10_000) | global daily LLM call-row budget | env LLM_DAILY_BUDGET_GLOBAL | B | 已配置：env LLM_DAILY_BUDGET_GLOBAL（le=DAILY_BUDGET_MAX） | 已是 env 配置项；缺省 0（不限）保持 | 已满足
backend/src/packages/harness/config/models.py:431 | LlmEndpointConfig.daily_budget_persona | 0 (hard cap 10_000) | per-persona daily LLM budget | env LLM_DAILY_BUDGET_PERSONA | B | 已配置：env LLM_DAILY_BUDGET_PERSONA（le=DAILY_BUDGET_MAX） | 已是 env 配置项；缺省 0 保持 | 已满足
backend/src/packages/harness/config/models.py:516 | SeekDBSettings.vector_dim | 1024 | memory index vector dimension (must equal embed model output — derivation candidate) | env SEEKDB_VECTOR_DIM | B | 已配置：env SEEKDB_VECTOR_DIM | 须等于 embed 模型输出维度（缺省 1024 = Qwen3-Embedding-0.6B）。不是 LLM 条目三字段的函数；T39 之后可选给 embed 条目加维度字段再派生（延伸项） | 已满足
backend/src/packages/harness/config/models.py:519 | SeekDBSettings.pool_min | 1 | retrieval pool resident connections | env SEEKDB_POOL_MIN | B | 已配置：env SEEKDB_POOL_MIN | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:520 | SeekDBSettings.pool_max | 4 | retrieval pool max connections | env SEEKDB_POOL_MAX | B | 已配置：env SEEKDB_POOL_MAX | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:521 | SeekDBSettings.analyze_row_threshold | 10_000 (validator: 0 or >=1000, models.py:589) | write-rows trigger for index ANALYZE | env SEEKDB_ANALYZE_ROW_THRESHOLD | B | 已配置：env SEEKDB_ANALYZE_ROW_THRESHOLD | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:617 | DutySettings.max_tool_steps | 8 (1-64) | duty tool-loop step cap | env DUTY_MAX_TOOL_STEPS | B | 已配置：env DUTY_MAX_TOOL_STEPS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:707 | SchedulerSettings.tick_seconds | 1.0 | scheduler tick interval (due-job resolution floor) | env SCHEDULER_TICK_SECONDS | B | 已配置：env SCHEDULER_TICK_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:746 | ToolsSandboxSettings.request_timeout_seconds | 15.0 | sandbox invoke/health timeout | env TOOLS_SANDBOX_REQUEST_TIMEOUT_SECONDS | B | 已配置：env TOOLS_SANDBOX_REQUEST_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:790 | ToolsBrowserSidecarSettings.request_timeout_seconds | 30.0 | sidecar invoke/health timeout | env TOOLS_BROWSER_SIDECAR_REQUEST_TIMEOUT_SECONDS | B | 已配置：env TOOLS_BROWSER_SIDECAR_REQUEST_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:837 | TelegramSettings.poll_timeout_seconds | 25 (1-50) | getUpdates long-poll seconds | env TELEGRAM_POLL_TIMEOUT_SECONDS | B | 已配置：env TELEGRAM_POLL_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:843 | TelegramSettings.backoff_base_seconds | 1.0 | poll failure backoff base | env TELEGRAM_BACKOFF_BASE_SECONDS | B | 已配置：env TELEGRAM_BACKOFF_BASE_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:844 | TelegramSettings.backoff_max_seconds | 60.0 | poll backoff cap | env TELEGRAM_BACKOFF_MAX_SECONDS | B | 已配置：env TELEGRAM_BACKOFF_MAX_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:937 | QqChannelSettings.request_timeout_seconds | 15.0 | NapCat HTTP action timeout | env QQ_REQUEST_TIMEOUT_SECONDS | B | 已配置：env QQ_REQUEST_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:995 | WecomChannelSettings.request_timeout_seconds | 15.0 | WeCom command reply timeout | env WECOM_REQUEST_TIMEOUT_SECONDS | B | 已配置：env WECOM_REQUEST_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:998 | WecomChannelSettings.heartbeat_interval_seconds | 30.0 | WeCom app heartbeat interval | env WECOM_HEARTBEAT_INTERVAL_SECONDS | B | 已配置：env WECOM_HEARTBEAT_INTERVAL_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1001 | WecomChannelSettings.heartbeat_timeout_seconds | 10.0 | heartbeat ack timeout (must be < interval) | env WECOM_HEARTBEAT_TIMEOUT_SECONDS | B | 已配置：env WECOM_HEARTBEAT_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1004 | WecomChannelSettings.open_timeout_seconds | 10.0 | WS handshake timeout | env WECOM_OPEN_TIMEOUT_SECONDS | B | 已配置：env WECOM_OPEN_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1005 | WecomChannelSettings.backoff_base_seconds | 1.0 | reconnect backoff base | env WECOM_BACKOFF_BASE_SECONDS | B | 已配置：env WECOM_BACKOFF_BASE_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1006 | WecomChannelSettings.backoff_max_seconds | 60.0 | reconnect backoff cap | env WECOM_BACKOFF_MAX_SECONDS | B | 已配置：env WECOM_BACKOFF_MAX_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1007 | WecomChannelSettings.backoff_jitter_ratio | 0.3 (0-1) | backoff jitter ratio | env WECOM_BACKOFF_JITTER_RATIO | B | 已配置：env WECOM_BACKOFF_JITTER_RATIO | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1010 | WecomChannelSettings.reply_window_seconds | 86400.0 | callback reply validity (official 24h) | env WECOM_REPLY_WINDOW_SECONDS | B | 已配置：env WECOM_REPLY_WINDOW_SECONDS | 平台 24 小时应答窗，已可配；缺省 86400 保持 | 已满足
backend/src/packages/harness/config/models.py:1088 | DouyinChannelSettings.poll_interval_seconds | 5.0 | scrape poll interval | env DOUYIN_POLL_INTERVAL_SECONDS | B | 已配置：env DOUYIN_POLL_INTERVAL_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1091 | DouyinChannelSettings.max_messages_per_poll | 20 (1-100) | messages per scrape poll | env DOUYIN_MAX_MESSAGES_PER_POLL | B | 已配置：env DOUYIN_MAX_MESSAGES_PER_POLL | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1094 | DouyinChannelSettings.backoff_base_seconds | 2.0 | poll backoff base | env DOUYIN_BACKOFF_BASE_SECONDS | B | 已配置：env DOUYIN_BACKOFF_BASE_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1095 | DouyinChannelSettings.backoff_max_seconds | 60.0 | poll backoff cap | env DOUYIN_BACKOFF_MAX_SECONDS | B | 已配置：env DOUYIN_BACKOFF_MAX_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1355 | TtsSettings.request_timeout_seconds | 30.0 | batch TTS synthesis timeout | env VOICE_TTS_REQUEST_TIMEOUT_SECONDS | B | 已配置：env VOICE_TTS_REQUEST_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1361 | TtsSettings.default_speed | 1.0 (0.5-2.0) | default speech speed | env VOICE_TTS_DEFAULT_SPEED | B | 已配置：env VOICE_TTS_DEFAULT_SPEED | 缺省语速（默认值），已可配 | 已满足
backend/src/packages/harness/config/models.py:1362 | TtsSettings.daily_budget_global | 0 (cap 10_000) | global daily TTS budget | env TTS_DAILY_BUDGET_GLOBAL (validation alias) | B | 已配置：env TTS_DAILY_BUDGET_GLOBAL | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1372 | TtsSettings.daily_budget_persona | 0 (cap 10_000) | per-persona daily TTS budget | env TTS_DAILY_BUDGET_PERSONA (alias) | B | 已配置：env TTS_DAILY_BUDGET_PERSONA | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1394 | TtsSettings.streaming_timeout_seconds | 10.0 | stream handshake/chunk wait | env VOICE_TTS_STREAMING_TIMEOUT_SECONDS | B | 已配置：env VOICE_TTS_STREAMING_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1397 | TtsSettings.streaming_sample_rate_hz | 24000 (8000-48000) | stream PCM16 sample rate | env VOICE_TTS_STREAMING_SAMPLE_RATE_HZ | B | 已配置：env VOICE_TTS_STREAMING_SAMPLE_RATE_HZ | TTS 服务输出采样率（本地模型服务能力），已可配 | 已满足
backend/src/packages/harness/config/models.py:1451 | AsrSettings.request_timeout_seconds | 60.0 | batch ASR upload+transcribe timeout | env VOICE_ASR_REQUEST_TIMEOUT_SECONDS | B | 已配置：env VOICE_ASR_REQUEST_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1457 | AsrSettings.max_upload_bytes | 26_214_400 (ge=1024) | ASR upload body cap (25MB) | env VOICE_ASR_MAX_UPLOAD_BYTES | B | 已配置：env VOICE_ASR_MAX_UPLOAD_BYTES | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1463 | AsrSettings.daily_budget_global | 0 (cap 10_000) | global daily ASR budget | env ASR_DAILY_BUDGET_GLOBAL (alias) | B | 已配置：env ASR_DAILY_BUDGET_GLOBAL | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1473 | AsrSettings.daily_budget_persona | 0 (cap 10_000) | per-persona daily ASR budget | env ASR_DAILY_BUDGET_PERSONA (alias) | B | 已配置：env ASR_DAILY_BUDGET_PERSONA | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1497 | AsrSettings.streaming_timeout_seconds | 5.0 | stream handshake/event wait | env VOICE_ASR_STREAMING_TIMEOUT_SECONDS | B | 已配置：env VOICE_ASR_STREAMING_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1572 | WebSearchSettings.daily_budget_per_persona | 50 | daily search calls per persona | env SEARCH_DAILY_BUDGET_PER_PERSONA | B | 已配置：env SEARCH_DAILY_BUDGET_PER_PERSONA | 已可配；缺省 50 保持。一致性缺口：只有 ge=1、没有 le=DAILY_BUDGET_MAX（models.py:1572-1575），而搜索计数器最多数到 200×50 行（search_service.py:94/97）——设大于 10000 的预算永远到不了上限 | 已满足
backend/src/packages/harness/config/models.py:1575 | WebSearchSettings.daily_budget_global | 200 | global daily search budget | env SEARCH_DAILY_BUDGET_GLOBAL | B | 已配置：env SEARCH_DAILY_BUDGET_GLOBAL | 同 B073：缺 le=DAILY_BUDGET_MAX 校验；缺省 200 保持 | 已满足
backend/src/packages/harness/config/models.py:1576 | WebSearchSettings.cooldown_seconds | 60 | provider failure degradation cooldown | env SEARCH_COOLDOWN_SECONDS | B | 已配置：env SEARCH_COOLDOWN_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/config/models.py:1973 | SearchProviderEntry.max_results | 8 (1-20) | per-search result cap | config.yaml search.providers[].max_results (admin CRUD) | B | 已配置：config.yaml search.providers[].max_results（1-20） | 已是配置项；缺省 8 保持 | 已满足
backend/src/packages/harness/config/models.py:1976 | SearchProviderEntry.timeout_seconds | 15.0 (le=120) | provider request timeout | config.yaml search.providers[].timeout_seconds | B | 已配置：config.yaml search.providers[].timeout_seconds（≤120） | 已是配置项；缺省 15.0 保持 | 已满足
backend/src/packages/harness/config/models.py:2065 | _HEADER_LITERAL_MAX_LENGTH | 32 | header literal value cap (inline-secret guard) | code constant | C | — | 密钥判定启发式阈值（字面值 >32 即视为内联密钥，models.py:2214）——算法形状 | 保持
backend/src/packages/harness/config/models.py:2080 | _SECRET_QUERY_MIN_LENGTH | 16 | query-param literal length rejection threshold | code constant | C | — | 不是上限：查询串密钥值的长度下界阈值（达到即拒绝） | 误列
backend/src/packages/harness/config/models.py:2114 | HttpToolTargetModel.timeout_ms | 5000 (1-30000) | extension HTTP tool timeout | extensions_config.json http.timeout_ms | B | 已配置：extensions_config.json http.timeout_ms（1-30000） | 已是逐工具配置项；缺省 5000 保持；30000 为 wire 校验界 | 已满足
backend/src/packages/harness/config/models.py:2117 | HttpToolTargetModel.response_max_bytes | 65536 | extension tool response body cap | extensions_config.json http.response_max_bytes | B | 已配置：extensions_config.json http.response_max_bytes | 已是逐工具配置项；缺省 65536 保持 | 已满足
backend/src/packages/harness/config/section_admin.py:92 | DEFAULT_BACKUP_KEEP | 10 | config section backups kept on write | code constant | B | CONFIG_BACKUP_KEEP（ServerConfig，env 前缀 SERVER_）缺省 10 | 配置节备份保留份数上限——运维有调整动机，与模型能力无关 | 整改
backend/src/packages/harness/config/search_registry.py:85 | SEARCH_REGISTRY_BACKUP_KEEP | 10 (inherits DEFAULT_BACKUP_KEEP) | search registry backups kept | code constant | B | 随 B082（SEARCH_REGISTRY_BACKUP_KEEP = DEFAULT_BACKUP_KEEP，单一真源别名） | 值的唯一来源是 B082；B082 转配置后自动跟随 | 已满足
backend/src/packages/harness/config/registry_admin.py:94 | REGISTRY_BACKUP_KEEP | 10 (inherits DEFAULT_BACKUP_KEEP) | model registry backups kept | code constant | B | 随 B082（REGISTRY_BACKUP_KEEP = DEFAULT_BACKUP_KEEP，单一真源别名） | 值的唯一来源是 B082 | 已满足
backend/src/packages/harness/config/wizard.py:83 | _BOOL_PROMPT_MAX_ATTEMPTS | 3 | interactive setup wizard bool-prompt retries | code constant | C | — | 一次性安装向导的交互重试次数（工具面常量，非运行时服务路径） | 保持
```

### chat（35 行）

```
backend/src/packages/harness/chat/chat_models.py:92 | max_history_turns | 64 (ge=2) | sliding-window history turns in prompt | config field (chat session config) | B | CHAT_MAX_HISTORY_TURNS（新增 ChatSettings，env 前缀 CHAT_）缺省 64 | 历史窗口条数上限。生产路径恒取模型缺省（service.py:1212/1265、swipe.py:189；1260 行回放窗口直接读 model_fields 缺省）——运维不可配。兼作派生窗口的条数上限：有效窗口 = min(64, 按上下文预算装得下的最新回合)（见 Q2 A-4） | 整改
backend/src/packages/harness/chat/chat_models.py:93 | max_turn_chars | 2000 | per-turn truncation guard | config field (chat session config) | B | CHAT_MAX_TURN_CHARS（ChatSettings）缺省 2000 | 单回合字符截断保护，自述目的是「防单条巨幅输入拖爆上下文」（chat_models.py:108-109）——与上下文预算同向，但字符数无法由模型能力直接派生，转配置 | 整改
backend/src/packages/harness/chat/service.py:452 | CHAT_TOOL_STEP_CAP | 5 | chat tool-loop max steps | code constant | B | CHAT_TOOL_STEP_CAP（ChatSettings）缺省 5 | chat 工具循环步数上限（service.py:1920）。现行号 452（盘点 448，PR #59/#61 后移） | 整改
backend/src/packages/harness/chat/service.py:457 | STREAM_GATE_MAX_CHARS | 120 | reply chars above which streaming path is used | code constant | B | COMPLIANCE_STREAM_GATE_MAX_CHARS（ComplianceGuardSettings，env 前缀 COMPLIANCE_）缺省 120 | 流式首段门的字符帽（service.py:1821）。注释称「门自身的属性而非运营配置」（service.py:454-456）——与用户原则冲突，按原则转配置。约束：≤ 合规规则 max_chars 300（B114），保证门缓冲文本落在规则可见范围。现行号 457（盘点 453） | 整改
backend/src/packages/harness/chat/prompts.py:201 | DIRECTIVES_MAX_ENTRIES | 20 | directives injected into system prompt | code constant | B | CHAT_DIRECTIVES_MAX_ENTRIES（ChatSettings）缺省 20 | 长期指令注入块条数帽（prompts.py:564）；与存储侧现行指令上限 20（B195）同值——两处须同步 | 整改
backend/src/packages/harness/chat/prompts.py:204 | DIRECTIVES_MAX_CHARS | 2000 | directives block char cap | code constant | B | CHAT_DIRECTIVES_MAX_CHARS（ChatSettings）缺省 2000 | 长期指令注入块字符帽（prompts.py:569） | 整改
backend/src/packages/harness/chat/world_book.py:87 | RECURSION_HOP_CAP | 2 | world-book recursion hops | code constant | C | — | 算法形状：递归扩展固定两跳（跳 1 + 跳 2，world_book.py:17-23 文档化锁定） | 保持
backend/src/packages/harness/chat/flow_models.py:36 | FLOW_ARRIVAL_HISTORY_LIMIT | 32 | arrival timestamps kept for burst windows | code constant | B | FLOW_ARRIVAL_HISTORY_LIMIT（FlowGateSettings，env 前缀 FLOW_）缺省 32 | 连发判定保留的入站时刻条数上限（flow_gate.py:190） | 整改
backend/src/packages/harness/chat/flow_models.py:39 | FLOW_BUFFERED_TEXT_LIMIT | 32 | buffered pending-reply texts kept | code constant | B | FLOW_BUFFERED_TEXT_LIMIT（FlowGateSettings）缺省 32 | 延迟缓冲保留的待回复文本条数上限（flow_gate.py:192）；约束：≥ FLOW_MERGE_MAX_MESSAGES 的上限 20 | 整改
backend/src/packages/harness/chat/flow_models.py:69 | FlowGateSettings.burst_window_ms | 4000 | burst detection window | env FLOW_BURST_WINDOW_MS | B | 已配置：env FLOW_BURST_WINDOW_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/flow_models.py:71 | FlowGateSettings.burst_count | 3 (2-20) | burst merge trigger count | env FLOW_BURST_COUNT | B | 已配置：env FLOW_BURST_COUNT | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/flow_models.py:73 | FlowGateSettings.merge_quiet_ms | 2500 | quiet wait before merged reply | env FLOW_MERGE_QUIET_MS | B | 已配置：env FLOW_MERGE_QUIET_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/flow_models.py:76 | FlowGateSettings.merge_max_messages | 5 (1-20) | messages per merged reply | env FLOW_MERGE_MAX_MESSAGES | B | 已配置：env FLOW_MERGE_MAX_MESSAGES | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/flow_models.py:79 | FlowGateSettings.min_reply_gap_ms | 1200 | min gap between replies | env FLOW_MIN_REPLY_GAP_MS | B | 已配置：env FLOW_MIN_REPLY_GAP_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/flow_models.py:82 | FlowGateSettings.backlog_defer_threshold | 6 | unread backlog → deferred reply | env FLOW_BACKLOG_DEFER_THRESHOLD | B | 已配置：env FLOW_BACKLOG_DEFER_THRESHOLD | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/flow_models.py:85 | FlowGateSettings.backlog_defer_step_ms | 8000 | 每超阈值一条积压追加的延迟 | env FLOW_BACKLOG_DEFER_STEP_MS | B | 已配置：env FLOW_BACKLOG_DEFER_STEP_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/flow_models.py:88 | FlowGateSettings.backlog_defer_max_ms | 90000 | backlog defer cap | env FLOW_BACKLOG_DEFER_MAX_MS | B | 已配置：env FLOW_BACKLOG_DEFER_MAX_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/flow_models.py:91 | FlowGateSettings.pending_grace_ms | 60000 | scheduled-task loss grace window | env FLOW_PENDING_GRACE_MS | B | 已配置：env FLOW_PENDING_GRACE_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/persona_rotation_models.py:31 | GROUP_PERSONA_MAX_RESPONDER_CAP | 4 | hard cap on responders per group message | code constant (clamps env GROUP_PERSONA_MAX_RESPONDERS) | C | — | 校验界镜像：env GROUP_PERSONA_MAX_RESPONDERS 的 le=4（persona_rotation_models.py 同值） | 保持
backend/src/packages/harness/chat/persona_rotation_models.py:48 | GroupPersonaSettings.max_responders | 1 (1-4) | configured responders per group message | env GROUP_PERSONA_MAX_RESPONDERS | B | 已配置：env GROUP_PERSONA_MAX_RESPONDERS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/persona_rotation_models.py:54 | GroupPersonaSettings.cooldown_ms | 60000 | same-persona answer cooldown | env GROUP_PERSONA_COOLDOWN_MS | B | 已配置：env GROUP_PERSONA_COOLDOWN_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/compliance_guard.py:50 | DEFAULT_COMPLIANCE_THRESHOLD | 2.0 | retry-trigger weighted score | code constant (default of env COMPLIANCE_THRESHOLD) | B | 已配置：env COMPLIANCE_THRESHOLD | env 缺省的镜像常量；缺省 2.0 保持 | 已满足
backend/src/packages/harness/chat/compliance_guard.py:58 | COMPLIANCE_RETRY_BASELINE_TEMPERATURE | 0.8 | retry temperature baseline | code constant | B | COMPLIANCE_RETRY_BASELINE_TEMPERATURE（ComplianceGuardSettings）缺省 0.8 | 合规重试的温度基线（compliance_guard.py:58）；请求未带温度时才生效——运营旋钮，与模型能力无关 | 整改
backend/src/packages/harness/chat/compliance_guard.py:62 | COMPLIANCE_TEMPERATURE_CEILING | 2.0 | retry temperature clamp | code constant | C | — | wire 值域：temperature 上限 2.0（与 ChatRequestParams.temperature le=2.0 同源，compliance_guard.py:60-62 自述「绝不超出 wire 值域」） | 保持
backend/src/packages/harness/chat/compliance_guard.py:71 | _LEADING_TAG_STRIP_LIMIT | 2 | leading protocol tags stripped before detection | code constant | C | — | 枚举规模：输出协议标签恰两种（<心声>/<情绪>），各出现一次（compliance_guard.py:70-71） | 保持
backend/src/packages/harness/chat/compliance_models.py:141 | ComplianceGuardSettings.threshold | 2.0 | retry-trigger weighted score | env COMPLIANCE_THRESHOLD | B | 已配置：env COMPLIANCE_THRESHOLD | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/compliance_models.py:142 | ComplianceGuardSettings.temperature_bump | 0.2 (0-1) | retry temperature increment | env COMPLIANCE_TEMPERATURE_BUMP | B | 已配置：env COMPLIANCE_TEMPERATURE_BUMP | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/compliance_models.py:145 | ComplianceGuardSettings.max_retries | 1 (0-1) | retries on compliance hit | env COMPLIANCE_MAX_RETRIES | B | 已配置：env COMPLIANCE_MAX_RETRIES | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/compliance_models.py:192 | ComplianceRuleModel max_chars | 300 (×5 rules, lines 192-216) | rule only applies to texts <=300 chars | code constant (rule table) | C | — | 检测规则表参数：软化类规则只对 ≤300 字文本生效（compliance_models.py:192-216，五条）——规则定义的一部分，改它等于改规则 | 保持
backend/src/packages/harness/chat/injection_guard.py:55 | NONCE_HEX_BYTES | 6 | structural-wrap nonce size | code constant | C | — | 算法形状：nonce 6 字节 = 12 位十六进制，与前端/提示模板的定界格式绑定 | 保持
backend/src/packages/harness/chat/injection_guard.py:59 | NONCE_MAX_ATTEMPTS | 8 | unique-nonce generation attempts | code constant | C | — | 算法形状：nonce 碰撞重试上限（injection_guard.py:57-59：连续碰撞即坏输入，抛装配错误） | 保持
backend/src/packages/harness/chat/injection_guard.py:62 | DEFAULT_INJECTION_THRESHOLD | 2.0 | hint-trigger weighted score | code constant (default of env INJECTION_THRESHOLD) | B | 已配置：env INJECTION_THRESHOLD | env 缺省的镜像常量；缺省 2.0 保持 | 已满足
backend/src/packages/harness/chat/injection_models.py:165 | InjectionGuardSettings.threshold | 2.0 | hint-trigger weighted score | env INJECTION_THRESHOLD | B | 已配置：env INJECTION_THRESHOLD | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/chat/cli.py:105 | _PLAYBACK_TIMEOUT_SECONDS | 600.0 | CLI TTS playback wait cap | code constant | C | — | 开发工具常量：控制台 CLI 的播放器子进程超时（cli.py:105/168），非服务运行时路径 | 保持
backend/src/packages/harness/chat/cli.py:435 | limit=10 (inline) | 10 | CLI recent-history page size | call-site | C | — | CLI /history 的显示条数（cli.py:435），调用面固定的展示参数 | 保持
```

### memory（33 行）

```
backend/src/packages/harness/memory/service.py:111 | _STRENGTH_SCAN_LIMIT | 2000 | max rows scanned for memory-strength recalc | code constant | B | MEMORY_STRENGTH_SCAN_LIMIT（新增 MemorySettings，env 前缀 MEMORY_）缺省 2000 | 强度排序的单次扫描行数上限（memory/service.py:930）——内存保护，运维有调整动机 | 整改
backend/src/packages/harness/memory/seekdb_store.py:81 | _ANALYZE_QUERY_TIMEOUT_US | 60_000_000 | ANALYZE statement timeout (60s) | code constant | B | SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS（SeekDBSettings，env 前缀 SEEKDB_）缺省 60 | 统计刷新语句超时（seekdb_store.py:78-81；注释称「安全阀而非运维旋钮」——按原则转配置，低优先）。现行号 81（盘点 78，PR #64 后移） | 整改
backend/src/packages/harness/memory/models.py:236 | CONTENT_HASH_LENGTH | 16 | content-hash digest length | code constant (structural) | C | — | 指纹长度（content_hash 短指纹 hex 位数），算法形状 | 保持
backend/src/packages/harness/memory/lifecycle.py:63 | MS_PER_DAY | 86_400_000 | day→ms conversion | code constant (unit) | C | — | 单位换算（日→毫秒） | 保持
backend/src/packages/harness/memory/lifecycle.py:95 | ArchivePolicy.min_age_days | 7.0 | min age before archive | config field (archive policy) | C | — | 不是上限：归档最小年龄阈值。盘点记 ArchivePolicy / lifecycle.py:87，实为 LifecycleConfig.min_age_days（lifecycle.py:95）；生产恒取缺省（memory/service.py:197/277 LifecycleConfig()），docstring 自述「无 env 键」 | 误列
backend/src/packages/harness/memory/dreaming.py:227 | MS_PER_DAY / MS_PER_HOUR (227/229) | 86_400_000 / 3_600_000 | time conversions | code constant (unit) | C | — | 单位换算（日/时→毫秒） | 保持
backend/src/packages/harness/memory/dreaming.py:245 | FACTS_PROPOSAL_CAP | 10 | fact proposals per dream run | code constant | B | DREAM_FACTS_PROPOSAL_CAP（新增 DreamSettings，env 前缀 DREAM_）缺省 10 | 单次梦境的事实提案条数上限（dreaming.py:245/1220） | 整改
backend/src/packages/harness/memory/dreaming_models.py:76 | DREAM_EVENT_TEXT_MAX_CHARS | 500 | dream event text truncation | code constant | B | DREAM_EVENT_TEXT_MAX_CHARS（DreamSettings）缺省 500 | 单条事件进入梦境 prompt 的字符上限（dreaming_models.py:74-76）；兼作 Q2 A-6 的来源参数 | 整改
backend/src/packages/harness/memory/dreaming_models.py:78 | DREAM_DIARY_MAX_EPISODES | 200 | diary episodes cap | code constant | B | DREAM_DIARY_MAX_EPISODES（DreamSettings）缺省 200 | 日记阶段当日事件条数上限 | 整改
backend/src/packages/harness/memory/dreaming_models.py:80 | DREAM_DIARY_MAX_CHARS | 60_000 | diary char cap | code constant | B | DREAM_DIARY_MAX_CHARS（DreamSettings）缺省 60000 | 日记阶段事件正文总字符帽。一致性：若 dream 条目 max_output_tokens 可产出的字符量小于它，这顶帽子形同虚设 | 整改
backend/src/packages/harness/memory/dreaming_models.py:82 | DREAM_MERGE_TOPIC_LIMIT | 50 | merge-topic candidates cap | code constant | B | DREAM_MERGE_TOPIC_LIMIT（DreamSettings）缺省 50 | 合并 prompt 的既有主题条数上限 | 整改
backend/src/packages/harness/memory/dreaming_models.py:86 | DREAM_REENTRY_WINDOW_MS | 3_600_000 | dream chain re-entry window (1h) | code constant | B | DREAM_REENTRY_WINDOW_MS（DreamSettings）缺省 3600000 | 梦境重入快路径窗（dreaming_models.py:83-86）；低优先 | 整改
backend/src/packages/harness/memory/dreaming_models.py:157 | DreamConfig.window_hours | 24 (1-720) | candidate window width | config field (dream config) | B | DREAM_WINDOW_HOURS（DreamSettings）缺省 24 | 候选窗口宽度上限（小时）。DreamJobConfig 构造级缺省：定时任务恒取缺省（dreaming.py:769），只有手工触发 API 可按请求覆写（dreaming_models.py:437）——运维不可配，盘点标 config field 不准确 | 整改
backend/src/packages/harness/memory/dreaming_models.py:158 | DreamConfig.recency_half_life_days | 30.0 | time-decay half-life | config field | C | — | 不是上限：时间衰减半衰期（调参）。DreamJobConfig 构造级缺省：定时任务恒取缺省（dreaming.py:769），只有手工触发 API 可按请求覆写（dreaming_models.py:437）——运维不可配，盘点标 config field 不准确 | 误列
backend/src/packages/harness/memory/dreaming_models.py:159 | DreamConfig.min_score | 1.0 | dream promotion score threshold | config field | C | — | 不是上限：晋级分数阈值。DreamJobConfig 构造级缺省：定时任务恒取缺省（dreaming.py:769），只有手工触发 API 可按请求覆写（dreaming_models.py:437）——运维不可配，盘点标 config field 不准确 | 误列
backend/src/packages/harness/memory/dreaming_models.py:160 | DreamConfig.max_candidates | 50 (1-500) | candidate events per run | config field | B | DREAM_MAX_CANDIDATES（DreamSettings）缺省 50 | 单次候选事件上限；兼作 Q2 A-6 的配置上限。DreamJobConfig 构造级缺省：定时任务恒取缺省（dreaming.py:769），只有手工触发 API 可按请求覆写（dreaming_models.py:437）——运维不可配，盘点标 config field 不准确 | 整改
backend/src/packages/harness/memory/dreaming_models.py:161 | DreamConfig.topic_relevance_limit | 3 (1-50) | topic relevance retrieval top-N | config field | B | DREAM_TOPIC_RELEVANCE_LIMIT（DreamSettings）缺省 3 | 主题相关度检索 top-N。DreamJobConfig 构造级缺省：定时任务恒取缺省（dreaming.py:769），只有手工触发 API 可按请求覆写（dreaming_models.py:437）——运维不可配，盘点标 config field 不准确 | 整改
backend/src/packages/harness/memory/dreaming_models.py:162 | DreamConfig.boost | 0.5 (0-10) | topic relevance boost factor | config field | C | — | 不是上限：主题相关度加成系数。DreamJobConfig 构造级缺省：定时任务恒取缺省（dreaming.py:769），只有手工触发 API 可按请求覆写（dreaming_models.py:437）——运维不可配，盘点标 config field 不准确 | 误列
backend/src/packages/harness/memory/dreaming_models.py:164 | DreamConfig.diary_importance | 5 (1-10) | diary event importance | config field | C | — | 不是上限：日记事件重要度的默认值。DreamJobConfig 构造级缺省：定时任务恒取缺省（dreaming.py:769），只有手工触发 API 可按请求覆写（dreaming_models.py:437）——运维不可配，盘点标 config field 不准确 | 误列
backend/src/packages/harness/memory/dreaming_models.py:166 | orphan_running_threshold_ms | 3_600_000 | stale running-row collapse threshold (1h) | config field | C | — | 不是上限：孤儿 running 行的收敛时间阈值（字段实名 stale_running_threshold_ms，dreaming_models.py:165）。DreamJobConfig 构造级缺省：定时任务恒取缺省（dreaming.py:769），只有手工触发 API 可按请求覆写（dreaming_models.py:437）——运维不可配，盘点标 config field 不准确 | 误列
backend/src/packages/harness/memory/dreaming_models.py:170 | promoted_lookback_ms | 2_592_000_000 | promoted-skip lookback window (30d) | config field | C | — | 不是上限：已晋升跳过的回溯窗宽度。DreamJobConfig 构造级缺省：定时任务恒取缺省（dreaming.py:769），只有手工触发 API 可按请求覆写（dreaming_models.py:437）——运维不可配，盘点标 config field 不准确 | 误列
backend/src/packages/harness/memory/dreaming_models.py:175 | max_episodes | 2000 (1-100_000) | per-run window event cap | config field | B | DREAM_MAX_EPISODES（DreamSettings）缺省 2000 | 单次运行窗口事件上限。DreamJobConfig 构造级缺省：定时任务恒取缺省（dreaming.py:769），只有手工触发 API 可按请求覆写（dreaming_models.py:437）——运维不可配，盘点标 config field 不准确 | 整改
backend/src/packages/harness/memory/dreaming_models.py:419 | limit (page) | 20 (1-200) | dream diary page size | config field/API DTO | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/packages/harness/memory/retrieval_models.py:131 | MemorySearchQuery.limit | 10 (1-50) | memory search top-K | config field/API DTO | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约（检索返回条数，前端 SearchTab 同界 1-50） | 保持
backend/src/packages/harness/memory/retrieval_models.py:197 | second retrieval query limit | 10 (1-50) | retrieval top-K (second surface) | config field/API DTO | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/packages/harness/memory/retrieval_models.py:228 | SeekDbRetrievalConfig.port | 2881 | SeekDB retrieval port | config field | C | — | wire 镜像：SeekDbRetrievalConfig 由 build_memory_store 从 SeekDBSettings 映射而来（retrieval_models.py:205），真源是 B038-B041 | 保持
backend/src/packages/harness/memory/retrieval_models.py:233 | vector_dim | 1024 | retrieval vector dimension | config field | C | — | wire 镜像：SeekDbRetrievalConfig 由 build_memory_store 从 SeekDBSettings 映射而来（retrieval_models.py:205），真源是 B038-B041 | 保持
backend/src/packages/harness/memory/retrieval_models.py:235 | pool_min / pool_max (235/236) | 1 / 4 | retrieval pool bounds | config field | C | — | wire 镜像：SeekDbRetrievalConfig 由 build_memory_store 从 SeekDBSettings 映射而来（retrieval_models.py:205），真源是 B038-B041 | 保持
backend/src/packages/harness/memory/retrieval_models.py:238 | analyze_row_threshold | 10_000 (0 or >=1000) | retrieval-side ANALYZE trigger | config field | C | — | wire 镜像：SeekDbRetrievalConfig 由 build_memory_store 从 SeekDBSettings 映射而来（retrieval_models.py:205），真源是 B038-B041 | 保持
backend/src/packages/harness/memory/dtos.py:111 | importance | 5 (1-10) | episode/curated importance (111/313) | API DTO field | C | — | 不是上限：重要度默认值 5（1-10 为 wire 量程） | 误列
backend/src/packages/harness/memory/dtos.py:202 | limit (page) | 20 (1-200) | memory list page size (202/402/414) | API DTO field | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/packages/harness/memory/dtos.py:535 | count (variants) | 4 (1-8) | memory-variant generation count | API DTO field | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约（变体条数 1-8；swipe.py:149 同缺省 4，swipe.py:177 同界） | 保持
backend/src/packages/harness/memory/dtos.py:216 | ids list max_length | 100 | batch episode-delete list cap | validation bound (API DTO) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约（批量删除列表长度 1-100） | 保持
```

### persona（54 行）

```
backend/src/packages/harness/persona/skills_models.py:59 | SKILL_NAME_MAX_LENGTH | 120 | skill name length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（前端 SkillsPanel 同值 120） | 保持
backend/src/packages/harness/persona/skills_models.py:62 | SKILL_SLUG_MAX_LENGTH | 80 | skill slug length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（slug 落库形态，由 name 派生后截断） | 保持
backend/src/packages/harness/persona/skills_models.py:65 | SKILL_DESCRIPTION_MAX_LENGTH | 500 | skill description length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（前端同值 500） | 保持
backend/src/packages/harness/persona/skills_models.py:68 | SKILL_TRIGGER_MIN_LENGTH | 1 | trigger minimum length | code constant | C | — | 不是上限：触发短语最小长度 1（非空契约） | 误列
backend/src/packages/harness/persona/skills_models.py:71 | SKILL_TRIGGER_MAX_LENGTH | 40 | trigger maximum length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（前端同值 40） | 保持
backend/src/packages/harness/persona/skills_models.py:74 | SKILL_TRIGGERS_MAX | 8 | triggers per skill | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（前端同值 8） | 保持
backend/src/packages/harness/persona/skills_models.py:77 | SKILL_CONTENT_MAX_LENGTH | 8000 | skill content length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（前端同值 8000）。存储界；注入另受 compose 帽 2000（B166）约束 | 保持
backend/src/packages/harness/persona/skills_models.py:80 | SKILL_MINED_CONTENT_MAX_LENGTH | 4000 | mined skill content length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（梦境提取面的提案边界，由 dream 提示词约定） | 保持
backend/src/packages/harness/persona/skills_models.py:83 | SKILL_MIN_CONFIDENCE | 0.4 | mining acceptance threshold | code constant | C | — | 不是上限：提案置信度下限阈值 | 误列
backend/src/packages/harness/persona/skills_models.py:86 | SKILL_MANUAL_DEFAULT_CONFIDENCE | 0.6 | manual skill default confidence | code constant | C | — | 不是上限：手工技能的默认置信度 | 误列
backend/src/packages/harness/persona/skills_models.py:89 | SKILL_PROPOSAL_CAP | 5 | skill proposals per dream run | code constant | B | DREAM_SKILL_PROPOSAL_CAP（DreamSettings）缺省 5 | 单次梦境的技能提案条数上限（skills_models.py:88-89） | 整改
backend/src/packages/harness/persona/skills_models.py:92 | SKILL_COMPOSE_MAX_SKILLS | 2 | skills composed per prompt block | code constant | B | CHAT_SKILLS_MAX_ENTRIES（ChatSettings）缺省 2 | 技能注入块条数帽（skills.py:658） | 整改
backend/src/packages/harness/persona/skills_models.py:95 | SKILL_COMPOSE_MAX_CHARS | 2000 | skills block char cap | code constant | B | CHAT_SKILLS_MAX_CHARS（ChatSettings）缺省 2000 | 技能注入块字符帽（prompts.py:718-760）；单条技能正文可存 8000，注入帽只有 2000 | 整改
backend/src/packages/harness/persona/skills_models.py:215 | limit (page) | 20 (1-200) | skills list page size | API DTO field | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/packages/harness/persona/skills.py:93 | SKILL_MATCH_SCAN_LIMIT | 500 | max skills scanned per message match | code constant | B | PERSONA_SKILL_MATCH_SCAN_LIMIT（新增 PersonaSettings，env 前缀 PERSONA_）缺省 500 | compose 匹配的候选扫描上限（skills.py:647）——内存保护 | 整改
backend/src/packages/harness/persona/skills.py:96 | _DESCRIPTION_KEYWORD_LIMIT | 12 | keywords extracted per description | code constant | C | — | 算法形状：描述关键词提取规则（最多 12 个） | 保持
backend/src/packages/harness/persona/skills.py:99 | _DESCRIPTION_KEYWORD_MIN_LENGTH | 2 | keyword min length | code constant | C | — | 算法形状：关键词长度下界 2 | 保持
backend/src/packages/harness/persona/skills.py:100 | _DESCRIPTION_KEYWORD_MAX_LENGTH | 40 | keyword max length | code constant | C | — | 算法形状：关键词长度上界 40 | 保持
backend/src/packages/harness/persona/facts_models.py:57 | FACT_CONTENT_MAX_LENGTH | 1000 | fact statement length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（前端 FactsPanel 同值 1000） | 保持
backend/src/packages/harness/persona/facts_models.py:60 | FACT_EVIDENCE_QUOTE_MAX_LENGTH | 200 | evidence quote length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（证据摘录字段长度） | 保持
backend/src/packages/harness/persona/facts_models.py:63 | FACT_COMPOSE_MAX_FACTS | 12 | facts per prompt block | code constant | B | CHAT_FACTS_MAX_ENTRIES（ChatSettings）缺省 12 | 事实注入块条数帽（facts.py:504） | 整改
backend/src/packages/harness/persona/facts_models.py:66 | FACT_COMPOSE_MAX_CHARS | 1500 | facts block char cap | code constant | B | CHAT_FACTS_MAX_CHARS（ChatSettings）缺省 1500 | 事实注入块字符帽（facts.py:505）；单条事实可存 1000——满长事实只装得下 1.5 条 | 整改
backend/src/packages/harness/persona/facts_models.py:69 | FACT_MIN_CONFIDENCE | 0.3 | extraction acceptance threshold | code constant | C | — | 不是上限：提案置信度下限阈值 | 误列
backend/src/packages/harness/persona/facts_models.py:165 | confidence (field default) | 0.8 (0-1) | manual fact default confidence | API DTO field | C | — | 不是上限：手工事实的默认置信度 0.8 | 误列
backend/src/packages/harness/persona/facts_models.py:206 | limit (page) | 20 (1-200) | facts list page size | API DTO field | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/packages/harness/persona/core_memory_models.py:59 | CORE_MEMORY_CONTENT_MAX_LENGTH | 2000 | core memory entry length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（前端 CoreMemoryPanel 同值 2000） | 保持
backend/src/packages/harness/persona/core_memory_models.py:62 | CORE_MEMORY_COMPOSE_MAX_CHARS | 2400 | core memory block char cap | code constant | B | CHAT_CORE_MEMORY_MAX_CHARS（ChatSettings）缺省 2400 | 核心记忆注入块字符帽（prompts.py:601-646）。一致性：四块各可存 2000（共 8000），注入帽 2400 只够 1.2 个满块——首块写满时后三块几乎进不了 prompt | 整改
backend/src/packages/harness/persona/core_memory_models.py:65 | CORE_MEMORY_REVISIONS_PAGE_LIMIT | 20 | revision history page size | code constant | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约（修订列表缺省条数；前端 CORE_MEMORY_REVISIONS_LIMIT 与路由 Query 缺省同值） | 保持
backend/src/packages/harness/persona/relationship_models.py:83 | RELATIONSHIP_STAGE_FAMILIAR_MIN_SCORE | 2.0 | familiar stage score threshold | code constant | C | — | 不是上限：「熟悉」阶段得分阈值 | 误列
backend/src/packages/harness/persona/relationship_models.py:86 | RELATIONSHIP_STAGE_CLOSE_MIN_SCORE | 10.0 | close stage score threshold | code constant | C | — | 不是上限：「亲近」阶段得分阈值 | 误列
backend/src/packages/harness/persona/relationship_models.py:89 | RELATIONSHIP_STAGE_INTIMATE_MIN_SCORE | 24.0 | intimate stage score threshold | code constant | C | — | 不是上限：「亲密」阶段得分阈值 | 误列
backend/src/packages/harness/persona/relationship_models.py:92 | RELATIONSHIP_MAX_INTIMACY_LEVEL | 3 | intimacy level scale max | code constant | C | — | 枚举规模：亲密等级 0-3 的上界 | 保持
backend/src/packages/harness/persona/relationship_models.py:95 | RELATIONSHIP_RECENT_EVENT_LIMIT | 5 | recent events in summary | code constant | B | CHAT_RELATIONSHIP_RECENT_EVENT_LIMIT（ChatSettings）缺省 5 | 关系摘要携带的最近事件条数上限（relationship_models.py:219-221；构造级缺省，生产经 service.py:966 取默认） | 整改
backend/src/packages/harness/persona/relationship_models.py:99 | RELATIONSHIP_EVENT_SCAN_LIMIT | 200 | max events scanned for summary | code constant | B | PERSONA_RELATIONSHIP_EVENT_SCAN_LIMIT（PersonaSettings）缺省 200 | 关系派生的事实扫描条数上限（relationship_models.py:222-224） | 整改
backend/src/packages/harness/persona/relationship_models.py:102 | RELATIONSHIP_EVENT_SUMMARY_MAX_CHARS | 80 | per-event summary truncation | code constant | B | CHAT_RELATIONSHIP_EVENT_MAX_CHARS（ChatSettings）缺省 80 | 单条事件摘要字符帽（relationship_models.py:225-227） | 整改
backend/src/packages/harness/persona/relationship_models.py:105 | RELATIONSHIP_BOUNDARY_LIMIT | 3 | boundaries listed in prompt | code constant | B | CHAT_RELATIONSHIP_BOUNDARY_LIMIT（ChatSettings）缺省 3 | 边界约定条数上限（relationship_models.py:228-230） | 整改
backend/src/packages/harness/persona/relationship_models.py:108 | RELATIONSHIP_IMPORTANCE_SCALE | 10.0 | importance normalization scale | code constant | C | — | 不是上限：置信度→重要度的映射系数 | 误列
backend/src/packages/harness/persona/relationship_models.py:111 | RELATIONSHIP_BLOCK_MAX_CHARS | 1200 | relationship prompt block cap | code constant | B | CHAT_RELATIONSHIP_BLOCK_MAX_CHARS（ChatSettings）缺省 1200 | 关系进展块字符帽（prompts.py:649-715） | 整改
backend/src/packages/harness/persona/relationship_models.py:290 | summary (field bound) | 500 | fact summary length bound | validation bound | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（事件摘要字段长度，截断后） | 保持
backend/src/packages/harness/persona/relationship.py:53 | _MILLISECONDS_PER_DAY | 86_400_000 | day→ms conversion | code constant (unit) | C | — | 单位换算（日→毫秒） | 保持
backend/src/packages/harness/persona/directives.py:57 | DIRECTIVES_QUERY_LIMIT | 200 | max directives fetched | code constant | B | PERSONA_DIRECTIVES_QUERY_LIMIT（PersonaSettings）缺省 200 | 现行指令查询上限（directives.py:229/249）；约束：≥ PERSONA_MAX_ACTIVE_DIRECTIVES | 整改
backend/src/packages/harness/persona/directives.py:61 | MAX_ACTIVE_DIRECTIVES | 20 | active directives cap | code constant | B | PERSONA_MAX_ACTIVE_DIRECTIVES（PersonaSettings）缺省 20 | 现行指令总数上限（directives.py:59-61）；与注入条数帽 20（B090）同值——两处须同步 | 整改
backend/src/packages/harness/persona/directives.py:64 | _TOPIC_FINGERPRINT_LENGTH | 12 | topic fingerprint hex length | code constant (structural) | C | — | 指纹长度（sha256 前 12 位十六进制，同文去重键） | 保持
backend/src/packages/harness/persona/directives.py:139 | len(normalized) > 255 (inline) | 255 | directive body truncate on write | code inline | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（主题键连同 directive: 前缀 ≤255，与 DTO 的 255 同界；注意：显式传入的 255 字符主题加前缀后会被服务层拒绝，DTO 界实际只到 245） | 保持
backend/src/packages/harness/persona/directives_models.py:33 | DIRECTIVE_CONTENT_MAX_LENGTH | 500 | directive content length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（前端 DirectivesPanel 同值 500） | 保持
backend/src/packages/harness/persona/directives_models.py:52 | topic max_length | 255 | directive topic key length | validation bound | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定） | 保持
backend/src/packages/harness/persona/trait_library.py:94 | _MES_EXAMPLE_MAX_LINES | 24 | example dialogue lines kept per trait | code constant | C | — | 生成卡片的内容形状（示例台词条数）；mes_example 不进 compose（prompts.py:475-497） | 保持
backend/src/packages/harness/persona/trait_library.py:188 | sample_lines max_length | 8 | trait sample lines cap | validation bound | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）。不一致：官方库校验要求 3-5 条（trait_library.py:722），DTO 界却是 8 | 保持
backend/src/packages/harness/persona/trait_library.py:286 | behavior directives max_length | 6 (daily/flirty/intimate/conflict, 286-289) | behavior directives per state | validation bound | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定） | 保持
backend/src/packages/harness/persona/trait_library.py:365 | trait_ids max_length | 16 (1-16) | components per preset | validation bound | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定） | 保持
backend/src/packages/harness/persona/trait_library.py:252 | len(line) > 120 (inline) | 120 | example line truncate | code inline | C | — | 生成卡片的内容形状（示例台词单行长度） | 保持
backend/src/packages/harness/persona/trait_library.py:308 | len(entry) > 200 (inline) | 200 | behavior directive truncate | code inline | C | — | 生成卡片的内容形状（行为指令单条长度） | 保持
backend/src/packages/harness/persona/service.py:879 | range(2, 101) (inline) | 100 max attempts | rename name-collision suffix scan | code inline | C | — | 算法形状：改名候选后缀枚举 -2..-100，用尽即 fail loud（persona/service.py:879-884） | 保持
backend/src/packages/harness/persona/dtos.py:270 | limit (page) | 20 (1-200) | persona list page size | API DTO field | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
```

### emotion（7 行）

```
backend/src/packages/harness/emotion/emotion_models.py:49 | DEFAULT_NEUTRAL_BASELINE | 0.5 | neutral mood baseline | code constant (default of env EMOTION_NEUTRAL_BASELINE) | B | 已配置：env EMOTION_NEUTRAL_BASELINE | env 缺省的镜像常量 | 已满足
backend/src/packages/harness/emotion/emotion_models.py:51 | DEFAULT_DECAY_HALF_LIFE_MS | 21_600_000 (6h) | emotion decay half-life | code constant (default of env EMOTION_DECAY_HALF_LIFE_MS) | B | 已配置：env EMOTION_DECAY_HALF_LIFE_MS | env 缺省的镜像常量（写作 6×60×60×1000 = 21600000，值同盘点） | 已满足
backend/src/packages/harness/emotion/emotion_models.py:53 | DEFAULT_SUMMARY_THRESHOLD | 0.15 | perceivable-deviation summary threshold | code constant (default of env EMOTION_SUMMARY_THRESHOLD) | B | 已配置：env EMOTION_SUMMARY_THRESHOLD | env 缺省的镜像常量 | 已满足
backend/src/packages/harness/emotion/emotion_models.py:237 | EmotionSettings.decay_half_life_ms | 21_600_000 | decay half-life override | env EMOTION_DECAY_HALF_LIFE_MS | B | 已配置：env EMOTION_DECAY_HALF_LIFE_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/emotion/emotion_models.py:240 | EmotionSettings.neutral_baseline | 0.5 (0-1) | neutral baseline override | env EMOTION_NEUTRAL_BASELINE | B | 已配置：env EMOTION_NEUTRAL_BASELINE | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/emotion/emotion_models.py:243 | EmotionSettings.summary_threshold | 0.15 (0-1) | summary threshold override | env EMOTION_SUMMARY_THRESHOLD | B | 已配置：env EMOTION_SUMMARY_THRESHOLD | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/emotion/core.py:42 | _MISSING_DIMENSION_VALUE | 0.5 | fill value for missing mood dimensions | code constant (structural) | C | — | 不是上限：缺失维度的中性填充值（与基线同值 0.5） | 误列
```

### intent（7 行）

```
backend/src/packages/harness/intent/service.py:51 | INTENT_SHORTCUT_DELAY_MIN_MS | 800 | shortcut reply delay lower bound | code constant | B | INTENT_SHORTCUT_DELAY_MIN_MS（IntentSettings，env 前缀 INTENT_）缺省 800 | 快径拟真延迟下限；IntentSettings 今天只有 enabled（intent_models.py:95） | 整改
backend/src/packages/harness/intent/service.py:54 | INTENT_SHORTCUT_DELAY_MAX_MS | 1500 | shortcut reply delay upper bound | code constant | B | INTENT_SHORTCUT_DELAY_MAX_MS（IntentSettings）缺省 1500 | 快径拟真延迟上限；约束：≥ 下限 | 整改
backend/src/packages/harness/intent/matcher.py:56 | CONFIDENCE_EXACT | 0.95 | exact-pattern match confidence | code constant | C | — | 算法形状：精确命中的置信度刻度 | 保持
backend/src/packages/harness/intent/matcher.py:58 | CONFIDENCE_FUZZY | 0.65 | fuzzy-pattern match confidence | code constant | C | — | 算法形状：模糊命中的置信度刻度 | 保持
backend/src/packages/harness/intent/matcher.py:61 | CONFIDENCE_DIRECTIVE | 0.9 | directive match confidence | code constant | C | — | 算法形状：指令命中的置信度刻度 | 保持
backend/src/packages/harness/intent/matcher.py:81 | _DIRECTIVE_MIN_BODY_LENGTH | 2 | minimum directive body length | code constant | C | — | 不是上限：指令正文最小长度（下界） | 误列
backend/src/packages/harness/intent/matcher.py:235 | sleeping-hours band (inline) | 23:00-05:00 | night quiet-hours detection | code inline | C | — | 无人格节律配置时的兜底时段规则（matcher.py:235）；主路径走 RhythmSettings 的就寝/唤醒时刻 | 保持
```

### rhythm（8 行）

```
backend/src/packages/harness/rhythm/core.py:49 | TYPING_DURATION_CAP_MS | 8000 | typing-simulation duration cap | code constant | B | RHYTHM_TYPING_DURATION_CAP_MS（RhythmSettings，env 前缀 RHYTHM_）缺省 8000 | 打字模拟耗时封顶（rhythm/core.py:48-49）；RhythmSettings 已有打字速度与基础耗时，封顶却写死 | 整改
backend/src/packages/harness/rhythm/rhythm_models.py:97 | RhythmSettings.bedtime / wake_time | 23:30 / 08:00 | sleep window bounds | env RHYTHM_BEDTIME / RHYTHM_WAKE_TIME | B | 已配置：env RHYTHM_BEDTIME / RHYTHM_WAKE_TIME | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/rhythm/rhythm_models.py:104 | RhythmSettings.reply_delay_min_ms | 1500 | reply delay sampling lower bound | env RHYTHM_REPLY_DELAY_MIN_MS | B | 已配置：env RHYTHM_REPLY_DELAY_MIN_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/rhythm/rhythm_models.py:107 | RhythmSettings.reply_delay_max_ms | 45000 | reply delay sampling upper bound | env RHYTHM_REPLY_DELAY_MAX_MS | B | 已配置：env RHYTHM_REPLY_DELAY_MAX_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/rhythm/rhythm_models.py:109 | RhythmSettings.typing_speed_ms_per_char | 45 | typing simulation speed | env RHYTHM_TYPING_SPEED_MS_PER_CHAR | B | 已配置：env RHYTHM_TYPING_SPEED_MS_PER_CHAR | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/rhythm/rhythm_models.py:110 | RhythmSettings.typing_base_ms | 800 | typing base latency | env RHYTHM_TYPING_BASE_MS | B | 已配置：env RHYTHM_TYPING_BASE_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/rhythm/rhythm_models.py:112 | RhythmSettings.burst_probability | 0.12 (0-1) | fast-reply probability | env RHYTHM_BURST_PROBABILITY | B | 已配置：env RHYTHM_BURST_PROBABILITY | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/rhythm/rhythm_models.py:172 | delay temperature scale bound | 0.5-2.0 (None=1.0) | persona delay temperature scaling | config field (persona rhythm override) | C | — | 人格级延迟温度缩放的 wire 量程（0.5-2.0，None = 1.0） | 保持
```

### channels / Common（4 行）

```
backend/src/packages/harness/channels/channel_models.py:73 | ATTACHMENT_BASE64_SIZE_GUIDE_BYTES | 10*1024*1024 | attachment size guide for base64 encoding | code constant | C | — | 文档化指引、非硬校验（channel_models.py:70-73 自述「平台各有硬上限且由平台侧强制」） | 保持
backend/src/packages/harness/channels/outbound_guard.py:46 | OUTBOUND_ATTACHMENT_MAX_BYTES | 8*1024*1024 | outbound attachment payload cap | code constant | B | CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES（新增 ChannelCommonSettings（env 前缀 CHANNEL_，挂到 ChannelsSettings））缺省 8388608 | 出站附件字节上限（outbound_guard.py:222 实际校验） | 整改
backend/src/packages/harness/channels/inbound_timestamp.py:33 | EPOCH_SECONDS_MIN | 1_000_000_000 | valid inbound seconds-epoch floor | code constant (validity bound) | C | — | 时间戳量纲判定基准（秒级下界 = 2001-09-09） | 保持
backend/src/packages/harness/channels/inbound_timestamp.py:36 | EPOCH_MILLIS_MIN | 1_000_000_000_000 | valid inbound millis-epoch floor | code constant (validity bound) | C | — | 时间戳量纲判定基准（毫秒级下界） | 保持
```

### channels / telegram（6 行）

```
backend/src/packages/harness/channels/telegram/tg_client.py:105 | TG_MESSAGE_MAX_CHARS | 4096 | outgoing message length (platform limit) | code constant | C | — | 平台常量（Telegram Bot API 单消息 4096 字符） | 保持
backend/src/packages/harness/channels/telegram/tg_client.py:109 | _POLL_TIMEOUT_MARGIN_SECONDS | 5.0 | transport margin over poll timeout | code constant | C | — | 长轮询请求超时的传输裕量（请求超时 = TELEGRAM_POLL_TIMEOUT_SECONDS + 裕量，tg_client.py:260）——随配置走的配套常量 | 保持
backend/src/packages/harness/channels/telegram/tg_client.py:112 | _RETRY_AFTER_MIN_SECONDS | 1.0 | 429 Retry-After honored minimum | code constant | B | TELEGRAM_RETRY_AFTER_MIN_SECONDS（TelegramSettings，env 前缀 TELEGRAM_）缺省 1.0 | 429 重试延迟夹取下界（tg_client.py:111-112）；T11 重发预算的同类参数 | 整改
backend/src/packages/harness/channels/telegram/tg_client.py:115 | _RETRY_AFTER_MAX_SECONDS | 30.0 | 429 Retry-After honored cap | code constant | B | TELEGRAM_RETRY_AFTER_MAX_SECONDS（TelegramSettings）缺省 30.0 | 429 重试延迟夹取上界（tg_client.py:114-115） | 整改
backend/src/packages/harness/channels/telegram/tg_client.py:118 | _BODY_SNIPPET_LIMIT | 300 | error-details body snippet truncation | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
backend/src/packages/harness/channels/telegram/tg_runner.py:108 | _SEEN_UPDATE_CAP | 1024 | seen-update dedup ring size | code constant | B | CHANNEL_DEDUP_WINDOW_SIZE（新增 ChannelCommonSettings（env 前缀 CHANNEL_，挂到 ChannelsSettings））缺省 1024 | 去重环容量（tg_runner.py:530）。盘点里八行七处同值 1024（Telegram / QQ runner 与 webhook / 企微 / 抖音 / 短信两处 / WhatsApp）共用一个键 | 整改
```

### channels / qq（6 行）

```
backend/src/packages/harness/channels/qq/qq_runner.py:53 | QQ_DEDUP_WINDOW_SIZE | 1024 | inbound dedup ring size | code constant | B | CHANNEL_DEDUP_WINDOW_SIZE（ChannelCommonSettings）缺省 1024 | 去重环容量 | 整改
backend/src/packages/harness/channels/qq/qq_runner.py:56 | QQ_INBOUND_QUEUE_SIZE | 64 | bounded inbound queue | code constant | B | CHANNEL_INBOUND_QUEUE_SIZE（新增 ChannelCommonSettings（env 前缀 CHANNEL_，挂到 ChannelsSettings））缺省 64 | 有界入站队列容量（满队即丢）；四处同值共用一个键 | 整改
backend/src/packages/harness/channels/qq/qq_runner.py:58 | QQ_INBOUND_WORKER_COUNT | 2 | inbound worker tasks | code constant | B | CHANNEL_INBOUND_WORKER_COUNT（新增 ChannelCommonSettings（env 前缀 CHANNEL_，挂到 ChannelsSettings））缺省 2 | 入站 worker 数；四处同值共用一个键 | 整改
backend/src/packages/harness/channels/qq/qq_runner.py:60 | QQ_STATS_INTERVAL_MS | 60_000 | queue-stats log interval | code constant | B | CHANNEL_STATS_INTERVAL_MS（新增 ChannelCommonSettings（env 前缀 CHANNEL_，挂到 ChannelsSettings））缺省 60000 | 队列观测日志间隔上限；四处同值共用一个键 | 整改
backend/src/packages/harness/channels/qq/qq_webhook.py:72 | _SEEN_MESSAGE_CAP | 1024 | webhook seen-message dedup cap | code constant | B | CHANNEL_DEDUP_WINDOW_SIZE（ChannelCommonSettings）缺省 1024 | 去重环容量（qq_webhook.py:72） | 整改
backend/src/packages/harness/channels/qq/qq_client.py:74 | _BODY_SNIPPET_LIMIT | 300 | error-details body snippet truncation | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
```

### channels / wecom（10 行）

```
backend/src/packages/harness/channels/wecom/wecom_runner.py:112 | WECOM_DEDUP_WINDOW_SIZE | 1024 | inbound dedup ring size | code constant | B | CHANNEL_DEDUP_WINDOW_SIZE（ChannelCommonSettings）缺省 1024 | 去重环容量（wecom_runner.py:112） | 整改
backend/src/packages/harness/channels/wecom/wecom_runner.py:115 | WECOM_INBOUND_QUEUE_SIZE | 64 | bounded inbound queue | code constant | B | CHANNEL_INBOUND_QUEUE_SIZE（ChannelCommonSettings）缺省 64 | 有界入站队列容量（wecom_runner.py:115） | 整改
backend/src/packages/harness/channels/wecom/wecom_runner.py:117 | WECOM_INBOUND_WORKER_COUNT | 2 | inbound worker tasks | code constant | B | CHANNEL_INBOUND_WORKER_COUNT（ChannelCommonSettings）缺省 2 | 入站 worker 数（wecom_runner.py:117） | 整改
backend/src/packages/harness/channels/wecom/wecom_runner.py:119 | WECOM_STATS_INTERVAL_MS | 60_000 | queue-stats log interval | code constant | B | CHANNEL_STATS_INTERVAL_MS（ChannelCommonSettings）缺省 60000 | 队列观测日志间隔（wecom_runner.py:119） | 整改
backend/src/packages/harness/channels/wecom/wecom_runner.py:123 | _MAX_REDIRECTS | 3 | media-download redirect cap | code constant | B | CHANNEL_MEDIA_MAX_REDIRECTS（ChannelCommonSettings）缺省 3 | 附件下载重定向跳数上限（wecom_runner.py:634；SSRF 防护）；低优先 | 整改
backend/src/packages/harness/channels/wecom/wecom_models.py:204 | WECOM_UPLOAD_CHUNK_SIZE_BYTES | 512*1024 | media upload chunk size | code constant | C | — | 平台常量（企微临时素材单片 ≤512KB） | 保持
backend/src/packages/harness/channels/wecom/wecom_models.py:206 | WECOM_UPLOAD_MAX_CHUNKS | 100 | max chunks per upload | code constant | C | — | 平台常量（企微分片 ≤100） | 保持
backend/src/packages/harness/channels/wecom/wecom_models.py:208 | WECOM_UPLOAD_MIN_SIZE_BYTES | 5 | chunked-upload min size | code constant | C | — | 平台常量（企微 total_size 下限 5 字节） | 保持
backend/src/packages/harness/channels/wecom/wecom_models.py:210 | WECOM_MARKDOWN_MAX_BYTES | 20480 | markdown message byte cap | code constant | C | — | 平台常量（企微 markdown ≤20480 字节） | 保持
backend/src/packages/harness/channels/wecom/wecom_models.py:229 | _UPLOAD_SIZE_LIMIT_BY_KIND | image 10MB / voice 2MB / video 10MB / file 20MB | per-kind upload size caps | code constant (dict) | C | — | 平台常量（企微各素材类型大小上限表） | 保持
```

### channels / douyin（4 行）

```
backend/src/packages/harness/channels/douyin/douyin_runner.py:76 | DOUYIN_DEDUP_WINDOW_SIZE | 1024 | inbound dedup ring size | code constant | B | CHANNEL_DEDUP_WINDOW_SIZE（ChannelCommonSettings）缺省 1024 | 去重环容量（douyin_runner.py:76） | 整改
backend/src/packages/harness/channels/douyin/douyin_client.py:47 | DOUYIN_MAX_CHARS | 262144 | outgoing message length | code constant | B | DOUYIN_EVALUATE_MAX_CHARS（DouyinChannelSettings，env 前缀 DOUYIN_）缺省 262144 | 单次页面求值的字符上限（douyin_client.py:46-47） | 整改
backend/src/packages/harness/channels/douyin/douyin_client.py:50 | DOUYIN_EVALUATE_TIMEOUT_MS | 15000 | page JS evaluate timeout | code constant | B | DOUYIN_EVALUATE_TIMEOUT_MS（DouyinChannelSettings）缺省 15000 | 单次页面求值超时（douyin_client.py:49-50）；与浏览器 evaluate 的缺省 15000 同值 | 整改
backend/src/packages/harness/channels/douyin/douyin_models.py:183 | max_messages (field) | 20 (1-100) | messages per normalization batch | config field / ctor default | B | 已配置：env DOUYIN_MAX_MESSAGES_PER_POLL | 构造缺省 20 是配置缺省的镜像（douyin_runner.py:155 透传） | 已满足
```

### channels / wechat_gui（8 行）

```
backend/src/packages/harness/channels/wechat_gui/wechat_gui_models.py:67 | WECHAT_GUI_MIN_CONFIDENCE | 0.5 | reader output acceptance threshold | code constant | C | — | 不是上限：读屏结果置信度阈值 | 误列
backend/src/packages/harness/channels/wechat_gui/wechat_gui_models.py:383 | WechatGuiSettings.poll_interval_seconds | 5.0 | GUI poll interval | env WECHAT_GUI_POLL_INTERVAL_SECONDS | B | 已配置：env WECHAT_GUI_POLL_INTERVAL_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/channels/wechat_gui/wechat_gui_models.py:384 | WechatGuiSettings.request_timeout_seconds | 15.0 | sandbox agent request timeout | env WECHAT_GUI_REQUEST_TIMEOUT_SECONDS | B | 已配置：env WECHAT_GUI_REQUEST_TIMEOUT_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/channels/wechat_gui/wechat_gui_models.py:385 | WechatGuiSettings.backoff_base_seconds | 2.0 | poll backoff base | env WECHAT_GUI_BACKOFF_BASE_SECONDS | B | 已配置：env WECHAT_GUI_BACKOFF_BASE_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/channels/wechat_gui/wechat_gui_models.py:386 | WechatGuiSettings.backoff_max_seconds | 60.0 | poll backoff cap | env WECHAT_GUI_BACKOFF_MAX_SECONDS | B | 已配置：env WECHAT_GUI_BACKOFF_MAX_SECONDS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/channels/wechat_gui/wechat_gui_models.py:387 | WechatGuiSettings.max_messages_per_poll | 20 (1-100) | messages per poll parse | env WECHAT_GUI_MAX_MESSAGES_PER_POLL | B | 已配置：env WECHAT_GUI_MAX_MESSAGES_PER_POLL | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/channels/wechat_gui/wechat_gui_reader.py:57 | WECHAT_GUI_READER_MAX_MESSAGES | 20 | reader message parse cap | code constant | B | 已配置：env WECHAT_GUI_MAX_MESSAGES_PER_POLL | 构造缺省的镜像（wechat_gui_reader.py:56 自述「与 settings.max_messages_per_poll 的缺省同值」） | 已满足
backend/src/packages/harness/channels/wechat_gui/wechat_gui_runner.py:72 | _TITLE_MISMATCH_DISABLE_AFTER | 3 | consecutive mismatches before contact disable | code constant | B | WECHAT_GUI_TITLE_MISMATCH_DISABLE_AFTER（WechatGuiSettings）缺省 3 | 连续标题不一致多少轮后停采（wechat_gui_runner.py:381）；注释称「不引入新 env 键」——按原则转配置，低优先 | 整改
```

### channels / sms_forwarder（7 行）

```
backend/src/packages/harness/channels/sms_forwarder/sms_runner.py:52 | SMS_FORWARDER_DEDUP_WINDOW_SIZE | 1024 | inbound dedup ring size | code constant | B | CHANNEL_DEDUP_WINDOW_SIZE（ChannelCommonSettings）缺省 1024 | 去重环容量（sms_runner.py:52） | 整改
backend/src/packages/harness/channels/sms_forwarder/sms_runner.py:55 | SMS_FORWARDER_INBOUND_QUEUE_SIZE | 64 | bounded inbound queue | code constant | B | CHANNEL_INBOUND_QUEUE_SIZE（ChannelCommonSettings）缺省 64 | 有界入站队列容量（sms_runner.py:55） | 整改
backend/src/packages/harness/channels/sms_forwarder/sms_runner.py:57 | SMS_FORWARDER_INBOUND_WORKER_COUNT | 2 | inbound worker tasks | code constant | B | CHANNEL_INBOUND_WORKER_COUNT（ChannelCommonSettings）缺省 2 | 入站 worker 数（sms_runner.py:57） | 整改
backend/src/packages/harness/channels/sms_forwarder/sms_runner.py:59 | SMS_FORWARDER_STATS_INTERVAL_MS | 60_000 | queue-stats log interval | code constant | B | CHANNEL_STATS_INTERVAL_MS（ChannelCommonSettings）缺省 60000 | 队列观测日志间隔（sms_runner.py:59） | 整改
backend/src/packages/harness/channels/sms_forwarder/sms_models.py:65 | SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS | 120_000 | content-dedup window | code constant | B | SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS（SmsForwarderChannelSettings，env 前缀 SMS_FORWARDER_）缺省 120000 | 无 msgid 时的内容去重窗（sms_models.py:63-65） | 整改
backend/src/packages/harness/channels/sms_forwarder/sms_models.py:68 | SMS_FORWARDER_DEDUP_WINDOW_SIZE | 1024 | dedup ring size (model mirror) | code constant | B | CHANNEL_DEDUP_WINDOW_SIZE（ChannelCommonSettings）缺省 1024 | 去重环容量的模型侧镜像（sms_models.py:68）——随 B268 | 整改
backend/src/packages/harness/channels/sms_forwarder/sms_adapter.py:29 | SMS_FORWARDER_OUTBOUND_DROPPED_LOG_LIMIT | 20 | dropped-outbound log flood guard | code constant | C | — | 日志采样上限（前 20 条逐条 debug，其后静默，sms_adapter.py:28-29）——诊断面 | 保持
```

### channels / whatsapp（7 行）

```
backend/src/packages/harness/channels/whatsapp/whatsapp_runner.py:54 | WHATSAPP_INBOUND_QUEUE_SIZE | 64 | bounded inbound queue | code constant | B | CHANNEL_INBOUND_QUEUE_SIZE（ChannelCommonSettings）缺省 64 | 有界入站队列容量（whatsapp_runner.py:54） | 整改
backend/src/packages/harness/channels/whatsapp/whatsapp_runner.py:56 | WHATSAPP_INBOUND_WORKER_COUNT | 2 | inbound worker tasks | code constant | B | CHANNEL_INBOUND_WORKER_COUNT（ChannelCommonSettings）缺省 2 | 入站 worker 数（whatsapp_runner.py:56） | 整改
backend/src/packages/harness/channels/whatsapp/whatsapp_runner.py:58 | WHATSAPP_STATS_INTERVAL_MS | 60_000 | queue-stats log interval | code constant | B | CHANNEL_STATS_INTERVAL_MS（ChannelCommonSettings）缺省 60000 | 队列观测日志间隔（whatsapp_runner.py:58） | 整改
backend/src/packages/harness/channels/whatsapp/whatsapp_models.py:81 | WHATSAPP_DEDUP_WINDOW_SIZE | 1024 | dedup ring size | code constant | B | CHANNEL_DEDUP_WINDOW_SIZE（ChannelCommonSettings）缺省 1024 | 去重环容量（whatsapp_models.py:81） | 整改
backend/src/packages/harness/channels/whatsapp/whatsapp_models.py:85 | WHATSAPP_SERVICE_WINDOW_MS | 24*60*60*1000 | customer service window (24h) | code constant | C | — | 平台常量（WhatsApp 24 小时客户服务窗） | 保持
backend/src/packages/harness/channels/whatsapp/whatsapp_client.py:49 | WHATSAPP_API_TIMEOUT_SECONDS | 15.0 | Graph API request timeout | code constant | B | WHATSAPP_REQUEST_TIMEOUT_SECONDS（WhatsAppChannelSettings，env 前缀 WHATSAPP_）缺省 15.0 | Graph API 请求超时（whatsapp_client.py:48-49 自述「代码常量」）；QQ / 企微分节已有同名键 | 整改
backend/src/packages/harness/channels/whatsapp/whatsapp_client.py:52 | _BODY_SNIPPET_LIMIT | 300 | error-details body snippet truncation | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
```

### duty（2 行）

```
backend/src/packages/harness/duty/duty_service.py:93 | _DUTY_EPISODE_IMPORTANCE | 5 | importance of duty-report episode rows | code constant | C | — | 不是上限：值班报告事件的默认重要度 | 误列
backend/src/packages/harness/duty/duty_models.py:80 | max_tool_steps (domain default) | 8 (1-64) | duty tool-loop step cap (mirror of DutySettings) | env DUTY_MAX_TOOL_STEPS | B | 已配置：env DUTY_MAX_TOOL_STEPS | 领域模型缺省 8 是 DutySettings 缺省的镜像（装配面注入） | 已满足
```

### reminders（7 行）

```
backend/src/packages/harness/reminders/service.py:63 | DELIVERY_FAILURE_LIMIT | 3 | failures before reminder marked failed | code constant | B | REMINDER_DELIVERY_FAILURE_LIMIT（新增 ReminderSettings，env 前缀 REMINDER_）缺省 3 | 投递连续失败上限（reminders/service.py:350）——投递重试预算，重发预算同类 | 整改
backend/src/packages/harness/reminders/service.py:66 | SCAN_BATCH_LIMIT | 100 | due-reminder scan batch size | code constant | B | REMINDER_SCAN_BATCH_LIMIT（ReminderSettings）缺省 100 | 单轮扫描批量上限（防一次扫描拉爆内存 / 通道限流） | 整改
backend/src/packages/harness/reminders/service.py:69 | REMINDER_TITLE_MAX_LENGTH | 200 | reminder title length | code constant | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（与 ORM 列宽一致，前端 ReminderCreateDialog 同值 200） | 保持
backend/src/packages/harness/reminders/service.py:72 | _LAST_ERROR_MAX_LENGTH | 512 | last-error column truncation | code constant | C | — | ORM 列宽镜像的落库截断（last_error 列）——诊断文本 | 保持
backend/src/packages/harness/reminders/job.py:53 | REMINDER_SCAN_INTERVAL_SECONDS | 60.0 | due-scan loop interval | code constant | B | REMINDER_SCAN_INTERVAL_SECONDS（ReminderSettings）缺省 60.0 | 到期扫描作业间隔（reminders/job.py:52-53 自述「非 env 键」）；约束：提醒精度随它变 | 整改
backend/src/packages/harness/reminders/models.py:147 | limit (page) | 20 (1-200) | reminder list page size | API DTO field | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/packages/harness/reminders/models.py:170 | ids list max_length | 100 (1-100) | batch-cancel list cap | validation bound (API DTO) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约（批量取消列表 1-100） | 保持
```

### search（11 行）

```
backend/src/packages/harness/search/search_service.py:90 | DAY_BUCKET_MS | 86_400_000 | daily budget count window | code constant | C | — | 单位换算（UTC 日桶毫秒） | 保持
backend/src/packages/harness/search/search_service.py:94 | _COUNT_PAGE_LIMIT | 200 | budget count page rows | code constant | C | — | 预算计数分页大小；与 usage/budget_limits.py:26 同值但各写一份（usage/budget_limits.py:1-12 自述两处计数器「都引用本模块」——实际 search_service 自带副本），应改为引用单一真源 | 保持
backend/src/packages/harness/search/search_service.py:97 | _COUNT_PAGE_CAP | 50 | budget count max pages | code constant | A | BUDGET_COUNT_PAGE_CAP = ceil(USAGE_DAILY_BUDGET_MAX / BUDGET_COUNT_PAGE_LIMIT)（现值 ceil(10000/200)=50） | 翻页上限由「预算上限 ÷ 每页行数」派生——现状 50 是 200×50=10000 的反推。整改点：删除 search_service 的副本，改引用 usage.budget_limits 单一真源 | 整改
backend/src/packages/harness/search/search_models.py:51 | _SNIPPET_MAX_CHARS | 500 | result snippet truncation | code constant | B | SEARCH_SNIPPET_MAX_CHARS（WebSearchSettings，env 前缀 SEARCH_）缺省 500 | 单条搜索结果摘要截断（search_models.py:50-51）；结果进工具反馈面与模型上下文，另受 Q2 A-5 工具结果预算约束 | 整改
backend/src/packages/harness/search/search_models.py:65 | query max_length | 256 | search query length | validation bound | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定） | 保持
backend/src/packages/harness/search/tool.py:65 | query max_length (tool) | 256 | web_search tool query length | validation bound (tool schema) | C | — | wire 契约校验界（存储/请求字段长度，前端表单或 ORM 列宽的镜像，值由契约定）（工具 schema） | 保持
backend/src/packages/harness/search/zhipu_client.py:77 | ZHIPU_QUERY_MAX_CHARS | 70 | zhipu provider query truncation | code constant | C | — | 平台常量（智谱 search_query schema maxLength 70，zhipu_client.py:76-77） | 保持
backend/src/packages/harness/search/zhipu_client.py:80 | _BODY_SNIPPET_LIMIT | 300 | error-details body snippet truncation | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
backend/src/packages/harness/search/zhipu_client.py:127 | max_results (ctor default) | 8 | zhipu result count fallback | ctor default (provider entry overrides) | B | 已配置：config.yaml search.providers[].max_results | 构造缺省 8 是配置缺省的镜像 | 已满足
backend/src/packages/harness/search/bocha_client.py:76 | _BODY_SNIPPET_LIMIT | 300 | error-details body snippet truncation | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
backend/src/packages/harness/search/bocha_client.py:119 | max_results (ctor default) | 8 | bocha result count fallback | ctor default (provider entry overrides) | B | 已配置：config.yaml search.providers[].max_results | 构造缺省 8 是配置缺省的镜像 | 已满足
```

### tools（9 行）

```
backend/src/packages/harness/tools/tool_models.py:193 | query max_length (search_memory tool) | 512 | memory search tool query length | validation bound (tool schema) | C | — | 工具参数校验界（模型每次调用自带参数；wire 契约） | 保持
backend/src/packages/harness/tools/tool_models.py:194 | limit (search_memory tool) | 5 (1-20) | memory search tool top-K | validation bound (tool schema) | C | — | 工具参数缺省与上限（模型每次调用自带 limit，1-20）；进上下文的条数另受 Q2 A-5 约束 | 保持
backend/src/packages/harness/tools/sandbox_models.py:217 | HttpFetchArgsModel.timeout_seconds | 10 (1-30) | sandbox http_fetch timeout | validation bound (tool arg) | C | — | wire 镜像：沙盒 http_fetch.py:103 的后端侧同界（1-30，默认 10） | 保持
backend/src/packages/harness/tools/browser_models.py:430 | ReadTextArgsModel.max_chars | 8000 (1-100000) | page text read truncation | validation bound (tool arg) | C | — | wire 镜像：沙盒 browser.py:270 的后端侧同界（默认 8000，1-100000）。上限 100000 字符远超任何合理的单次工具结果——由 Q2 A-5 的工具结果预算夹取 | 保持
backend/src/packages/harness/tools/browser_models.py:509 | script max_length (evaluate) | 20000 | page JS expression length | validation bound (tool arg) | C | — | wire 镜像：沙盒 browser.py:348 的后端侧同界 | 保持
backend/src/packages/harness/tools/browser_models.py:511 | EvaluateArgsModel.max_chars | 262144 (1024-1048576) | evaluate result JSON char cap | validation bound (tool arg) | C | — | wire 镜像：沙盒 browser.py:351 的后端侧同界（默认 262144，1024-1048576）。缺省值已超过多数模型的输入预算——由 Q2 A-5 夹取 | 保持
backend/src/packages/harness/tools/browser_models.py:517 | EvaluateArgsModel.timeout_ms | 15000 (100-120000) | page JS evaluate timeout | validation bound (tool arg) | C | — | wire 镜像：沙盒 browser.py:357 的后端侧同界 | 保持
backend/src/packages/harness/tools/extension_tools.py:180 | _ERROR_SNIPPET_MAX_BYTES | 256 | extension tool error snippet bytes | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
backend/src/packages/harness/tools/extension_tools.py:181 | _ERROR_SNIPPET_MAX_CHARS | 200 | extension tool error snippet chars | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
```

### voice（56 行）

```
backend/src/packages/harness/voice/voice_models.py:48 | TTS_TEXT_MAX_CHARS | 500 | TTS input text truncation | code constant | B | VOICE_TTS_TEXT_MAX_CHARS（TtsSettings，env 前缀 VOICE_TTS_）缺省 500 | TTS 单次合成文本上限。实为请求校验界（voice_models.py:65/84 max_length，超长拒绝而非截断——盘点记「截断」不准）；CLI 把整条回复送合成（chat/cli.py:218），超过 500 字的回复在 CLI 语音面恒失败。是否为 TTS 服务端硬限未验证 | 整改
backend/src/packages/harness/voice/voice_models.py:142 | instruct_text max_length | 2000 | instruct2 synthesis instruction length | validation bound | C | — | wire 契约校验界（前端 personaFormModel 的 instruct_text ≤2000 同值） | 保持
backend/src/packages/harness/voice/voice_models.py:145 | speed bound | 0.5-2.0 (default 1.0) | synthesis speed range | validation bound (env VOICE_TTS_DEFAULT_SPEED default) | C | — | wire/协议值域（语速 0.5-2.0，与 TtsSettings.default_speed 的量程同源） | 保持
backend/src/packages/harness/voice/tts_client.py:57 | _BODY_SNIPPET_LIMIT | 300 | error-details body snippet truncation | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
backend/src/packages/harness/voice/tts_client.py:77 | request_timeout_seconds (ctor default) | 30.0 | batch TTS timeout fallback | ctor default (wired VOICE_TTS_REQUEST_TIMEOUT_SECONDS) | B | 已配置：env VOICE_TTS_REQUEST_TIMEOUT_SECONDS | 构造缺省是 env 配置缺省的镜像（装配期由配置注入）——双源，建议改必填 | 已满足
backend/src/packages/harness/voice/tts_stream_client.py:88 | _DEFAULT_HEARTBEAT_SECONDS | 5.0 | stream heartbeat interval | code constant | C | — | 不是上限：流式协议保活间隔（节奏常量） | 误列
backend/src/packages/harness/voice/tts_stream_client.py:90 | _ERROR_TEXT_LIMIT | 300 | error text truncation | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
backend/src/packages/harness/voice/asr_client.py:58 | _BODY_SNIPPET_LIMIT | 300 | error-details body snippet truncation | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
backend/src/packages/harness/voice/asr_client.py:78 | request_timeout_seconds (ctor default) | 60.0 | batch ASR timeout fallback | ctor default (wired VOICE_ASR_REQUEST_TIMEOUT_SECONDS) | B | 已配置：env VOICE_ASR_REQUEST_TIMEOUT_SECONDS | 构造缺省是 env 配置缺省的镜像（装配期由配置注入）——双源，建议改必填 | 已满足
backend/src/packages/harness/voice/asr_stream_client.py:114 | _DEFAULT_HEARTBEAT_SECONDS | 5.0 | stream heartbeat interval | code constant | C | — | 不是上限：流式协议保活间隔（节奏常量） | 误列
backend/src/packages/harness/voice/asr_stream_client.py:116 | _DEFAULT_SEND_QUEUE_MAX | 32 | stream send queue cap | code constant | B | VOICE_ASR_STREAM_SEND_QUEUE_MAX（AsrSettings，env 前缀 VOICE_ASR_）缺省 32 | 喂帧发送队列上限（asr_stream_client.py:115-116，溢出丢最旧）；实时语音的同类队列已可配（REALTIME_VOICE_TTS_QUEUE_MAX）而这里写死 | 整改
backend/src/packages/harness/voice/asr_stream_client.py:118 | _ERROR_TEXT_LIMIT | 300 | error text truncation | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
backend/src/packages/harness/voice/voiceprint_embedding.py:45 | _BODY_SNIPPET_LIMIT | 300 | error-details body snippet truncation | code constant | C | — | 诊断文本截断（错误 details / 日志摘要的片段长度），不参与业务预算 | 保持
backend/src/packages/harness/voice/voiceprint_embedding.py:94 | request_timeout_seconds (ctor default) | 30.0 | embedding request timeout fallback | ctor default (wired VOICEPRINT_REQUEST_TIMEOUT_SECONDS) | B | 已配置：env VOICEPRINT_REQUEST_TIMEOUT_SECONDS | 构造缺省是 env 配置缺省的镜像（装配期由配置注入）——双源，建议改必填 | 已满足
backend/src/packages/harness/voice/stream_transport.py:47 | _MAX_FRAME_BYTES | None (bound disabled) | WS frame size cap (currently off) | code constant | C | — | 界未启用（None = 不限；stream_transport.py:46-47 说明 TTS 分片可能远大于 WebSocket 缺省 1 MiB） | 误列
backend/src/packages/harness/voice/stream_transport.py:49 | _DEFAULT_CLOSE_TIMEOUT_SECONDS | 1.0 | WS close handshake timeout | code constant | B | VOICE_ASR_STREAM_CLOSE_TIMEOUT_SECONDS（AsrSettings，env 前缀 VOICE_ASR_）缺省 1.0 | 流式连接关闭握手预算（stream_transport.py:48-49）；停机路径同类，低优先。传输类由 TTS / ASR 流客户端共用，装配时两处同值注入 | 整改
backend/src/packages/harness/voice/realtime_models.py:86 | _MIN_AUDIO_BYTES | 2 | minimum audio payload accepted | code constant (structural) | C | — | 单位换算（16 位单声道一帧 = 2 字节） | 保持
backend/src/packages/harness/voice/realtime_models.py:93 | REALTIME_AUDIO_CHUNK_MAX_BYTES | 64*1024 | inbound audio chunk cap | code constant | C | — | wire 协议上界：上行音频单块字节帽（realtime_models.py:88-93 自述取舍；前端 100ms 帧仅 3.2 KiB）。它是 B329 的来源参数 | 保持
backend/src/packages/harness/voice/realtime_models.py:98 | REALTIME_AUDIO_CHUNK_MAX_BASE64_CHARS | derived (4*((65536+2)//3)) | chunk base64 wire cap | code constant (derived) | A | 4 × ceil(REALTIME_AUDIO_CHUNK_MAX_BYTES / 3)（= 4×((65536+2)//3)） | 已由公式派生（base64 展开的精确上界），来源参数是 B328；取整向上 | 保持
backend/src/packages/harness/voice/realtime_models.py:575 | RealtimeVoiceSettings.sample_rate_hz | 16000 (8000-48000) | uplink PCM sample rate | env REALTIME_VOICE_SAMPLE_RATE_HZ | B | 已配置：env REALTIME_VOICE_SAMPLE_RATE_HZ | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:577 | RealtimeVoiceSettings.channels | 1 (1-2) | uplink channel count | env REALTIME_VOICE_CHANNELS | B | 已配置：env REALTIME_VOICE_CHANNELS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:579 | vad_speech_rms_threshold | 0.06 (0-1) | speech-start energy threshold | env REALTIME_VOICE_VAD_SPEECH_RMS_THRESHOLD | B | 已配置：env REALTIME_VOICE_VAD_SPEECH_RMS_THRESHOLD | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:582 | vad_silence_rms_threshold | 0.03 (0-1) | silence energy threshold (hysteresis) | env REALTIME_VOICE_VAD_SILENCE_RMS_THRESHOLD | B | 已配置：env REALTIME_VOICE_VAD_SILENCE_RMS_THRESHOLD | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:585 | vad_start_consecutive_frames | 3 (1-100) | speech-start debounce frames | env REALTIME_VOICE_VAD_START_CONSECUTIVE_FRAMES | B | 已配置：env REALTIME_VOICE_VAD_START_CONSECUTIVE_FRAMES | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:588 | vad_min_speech_ms | 300 (50-60000) | min valid speech (shorter dropped) | env REALTIME_VOICE_VAD_MIN_SPEECH_MS | B | 已配置：env REALTIME_VOICE_VAD_MIN_SPEECH_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:591 | vad_silence_end_ms | 700 (100-60000) | silence window for segmentation | env REALTIME_VOICE_VAD_SILENCE_END_MS | B | 已配置：env REALTIME_VOICE_VAD_SILENCE_END_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:594 | vad_max_segment_ms | 15000 (500-600000) | max segment before forced cut | env REALTIME_VOICE_VAD_MAX_SEGMENT_MS | B | 已配置：env REALTIME_VOICE_VAD_MAX_SEGMENT_MS | 已是 env 配置项；缺省 15000 保持。隐含约束：须 ≤ ASR 服务单段可接受音频时长（未验证） | 已满足
backend/src/packages/harness/voice/realtime_models.py:597 | partial_transcript_interval_ms | 800 (0-60000) | partial transcript throttle | env REALTIME_VOICE_PARTIAL_TRANSCRIPT_INTERVAL_MS | B | 已配置：env REALTIME_VOICE_PARTIAL_TRANSCRIPT_INTERVAL_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:600 | partial_min_speech_ms | 600 (100-600000) | min speech before partial | env REALTIME_VOICE_PARTIAL_MIN_SPEECH_MS | B | 已配置：env REALTIME_VOICE_PARTIAL_MIN_SPEECH_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:603 | segment_reorder_timeout_ms | 2000 (0-30000) | generation reorder wait | env REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS | B | 已配置：env REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:609 | sentence_max_chars | 80 (10-500) | assistant sentence hard-cut length | env REALTIME_VOICE_SENTENCE_MAX_CHARS | B | 已配置：env REALTIME_VOICE_SENTENCE_MAX_CHARS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:612 | tts_chunk_bytes | 16384 (1024-1048576) | downlink TTS chunk size | env REALTIME_VOICE_TTS_CHUNK_BYTES | B | 已配置：env REALTIME_VOICE_TTS_CHUNK_BYTES | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:615 | tts_queue_max | 32 (1-4096) | per-sentence TTS queue cap | env REALTIME_VOICE_TTS_QUEUE_MAX | B | 已配置：env REALTIME_VOICE_TTS_QUEUE_MAX | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:618 | audio_queue_max_chunks | 64 (1-4096) | audio queue cap | env REALTIME_VOICE_AUDIO_QUEUE_MAX_CHUNKS | B | 已配置：env REALTIME_VOICE_AUDIO_QUEUE_MAX_CHUNKS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:621 | audio_batch_max_chunks | 8 (1-256) | per-batch dequeue cap | env REALTIME_VOICE_AUDIO_BATCH_MAX_CHUNKS | B | 已配置：env REALTIME_VOICE_AUDIO_BATCH_MAX_CHUNKS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:624 | max_session_ms | 600000 (1000-86400000) | session max duration | env REALTIME_VOICE_MAX_SESSION_MS | B | 已配置：env REALTIME_VOICE_MAX_SESSION_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:627 | idle_timeout_ms | 60000 (1000-86400000) | idle disconnect timeout | env REALTIME_VOICE_IDLE_TIMEOUT_MS | B | 已配置：env REALTIME_VOICE_IDLE_TIMEOUT_MS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/voice/realtime_models.py:630 | heartbeat_interval_ms | 15000 (1000-600000) | advised heartbeat interval | env REALTIME_VOICE_HEARTBEAT_INTERVAL_MS | B | 已配置：env REALTIME_VOICE_HEARTBEAT_INTERVAL_MS | 已是 env 配置项；缺省 15000 保持。现行号 630（盘点 631，PR #59 后移一行） | 已满足
backend/src/packages/harness/voice/realtime_models.py:638 | max_sessions | 2 (ge=1) | concurrent realtime sessions per process | env REALTIME_VOICE_MAX_SESSIONS | B | 已配置：env REALTIME_VOICE_MAX_SESSIONS | 已是 env 配置项；缺省 2 保持。现行号 638（盘点 639） | 已满足
backend/src/packages/harness/voice/realtime_session.py:149 | _DEFAULT_WATCHDOG_TICK_SECONDS | 0.25 | session watchdog tick | code constant | C | — | 看门狗轮询粒度（realtime_session.py:147-149 自述只影响超时判定粒度，不进 env 面）——节奏常量 | 保持
backend/src/packages/harness/voice/realtime_session.py:160 | _STREAM_CONNECT_BUFFER_FRAMES | 50 | stream connect buffering frames | code constant | B | REALTIME_VOICE_STREAM_CONNECT_BUFFER_FRAMES（RealtimeVoiceSettings）缺省 50 | 握手窗口内的音频帧缓冲上限（realtime_session.py:158-160，5 秒 @100ms 帧）；低优先 | 整改
backend/src/packages/harness/voice/voiceprint_models.py:70 | VOICEPRINT_MAX_UPLOAD_BYTES | 10485760 | sample upload byte cap (10MB) | code constant (default of env VOICEPRINT_MAX_UPLOAD_BYTES) | B | 已配置：env VOICEPRINT_MAX_UPLOAD_BYTES | env 缺省的镜像常量 | 已满足
backend/src/packages/harness/voice/voiceprint_models.py:74 | VOICEPRINT_AUDIO_BASE64_MAX_LENGTH | derived from 10MB | upload base64 wire cap | code constant (derived) | A | 4 × ceil(max_upload_bytes / 3)，n 取 VoiceprintSettings.max_upload_bytes | 公式已存在，但 n 取的是代码缺省常量（voiceprint_models.py:74，导入期求值）：env 把字节帽调大后 DTO 仍按 10MB 的 base64 长度拒绝（:253）——应改按生效配置推导 | 整改
backend/src/packages/harness/voice/voiceprint_models.py:159 | VoiceprintSettings.request_timeout_seconds | 30.0 | embedding request timeout | env VOICEPRINT_REQUEST_TIMEOUT_SECONDS | B | 已配置：env VOICEPRINT_REQUEST_TIMEOUT_SECONDS | 已是 env 配置项 | 已满足
backend/src/packages/harness/voice/voiceprint_models.py:162 | similarity_threshold | 0.75 (0-1) | verify pass cosine threshold | env VOICEPRINT_SIMILARITY_THRESHOLD | B | 已配置：env VOICEPRINT_SIMILARITY_THRESHOLD | 阈值（非上限），已可配 | 已满足
backend/src/packages/harness/voice/voiceprint_models.py:164 | min_samples | 3 | samples per registration | env VOICEPRINT_MIN_SAMPLES | C | — | 不是上限：下界阈值（已可配 env VOICEPRINT_MIN_SAMPLES） | 误列
backend/src/packages/harness/voice/voiceprint_models.py:165 | max_samples | 20 | per-sender sample archive cap | env VOICEPRINT_MAX_SAMPLES | B | 已配置：env VOICEPRINT_MAX_SAMPLES | 已是 env 配置项 | 已满足
backend/src/packages/harness/voice/voiceprint_models.py:167 | min_sample_duration_ms | 1500 | registration sample min duration | env VOICEPRINT_MIN_SAMPLE_DURATION_MS | C | — | 不是上限：下界阈值（已可配 env VOICEPRINT_MIN_SAMPLE_DURATION_MS） | 误列
backend/src/packages/harness/voice/voiceprint_models.py:170 | min_verify_duration_ms | 1000 | verify audio min duration | env VOICEPRINT_MIN_VERIFY_DURATION_MS | C | — | 不是上限：下界阈值（已可配 env VOICEPRINT_MIN_VERIFY_DURATION_MS） | 误列
backend/src/packages/harness/voice/voiceprint_models.py:173 | min_sample_rate_hz | 8000 | sample min sample-rate | env VOICEPRINT_MIN_SAMPLE_RATE_HZ | C | — | 不是上限：下界阈值（已可配 env VOICEPRINT_MIN_SAMPLE_RATE_HZ） | 误列
backend/src/packages/harness/voice/voiceprint_models.py:176 | max_upload_bytes | 10MB (ge=1024) | single sample upload cap | env VOICEPRINT_MAX_UPLOAD_BYTES | B | 已配置：env VOICEPRINT_MAX_UPLOAD_BYTES | 已是 env 配置项；缺省 10485760 保持 | 已满足
backend/src/packages/harness/voice/voiceprint_models.py:181 | max_batch_samples | 20 | samples per registration request | env VOICEPRINT_MAX_BATCH_SAMPLES | B | 已配置：env VOICEPRINT_MAX_BATCH_SAMPLES | 已是 env 配置项 | 已满足
backend/src/packages/harness/voice/voiceprint_models.py:184 | retention_days | 365 | sample/vector retention | env VOICEPRINT_RETENTION_DAYS | B | 已配置：env VOICEPRINT_RETENTION_DAYS | 已是 env 配置项（PIPL 保留期） | 已满足
backend/src/packages/harness/voice/voiceprint_models.py:190 | daily_budget_global | 0 (cap 10_000) | global daily embedding budget | env VOICEPRINT_DAILY_BUDGET_GLOBAL | B | 已配置：env VOICEPRINT_DAILY_BUDGET_GLOBAL | 已是 env 配置项；缺省 0 保持 | 已满足
backend/src/packages/harness/voice/voiceprint_models.py:199 | daily_budget_persona | 0 (cap 10_000) | per-persona daily embedding budget | env VOICEPRINT_DAILY_BUDGET_PERSONA | B | 已配置：env VOICEPRINT_DAILY_BUDGET_PERSONA | 已是 env 配置项；缺省 0 保持 | 已满足
backend/src/packages/harness/voice/voice_budget.py:54 | DAY_BUCKET_MS | 86_400_000 | daily budget bucket window | code constant (unit) | C | — | 单位换算（UTC 日桶毫秒） | 保持
```

### multimodal（12 行）

```
backend/src/packages/harness/multimodal/mm_models.py:60 | LOOK_AT_IMAGE_MAX_BYTES | 10*1024*1024 | look_at image upload cap | code constant | B | LOOK_AT_IMAGE_MAX_BYTES（新增 LookAtSettings，env 前缀 LOOK_AT_）缺省 10485760 | look_at 图像上限（mm_models.py:59-60；视觉端点输入能力）。约束：≥ 浏览器 sidecar 截图帽 6 MiB（browser.py:196） | 整改
backend/src/packages/harness/multimodal/mm_models.py:63 | LOOK_AT_QUESTION_MAX_CHARS | 200 | look_at question length | code constant | B | LOOK_AT_QUESTION_MAX_CHARS（LookAtSettings）缺省 200 | 聚焦问题上限（mm_models.py:62-63） | 整改
backend/src/packages/harness/multimodal/sticker_models.py:56 | STICKER_MAX_UPLOAD_BYTES | 5242880 | sticker file cap (5MB) | code constant (default of env STICKER_MAX_UPLOAD_BYTES) | B | 已配置：env STICKER_MAX_UPLOAD_BYTES | env 缺省的镜像常量 | 已满足
backend/src/packages/harness/multimodal/sticker_models.py:60 | STICKER_IMAGE_BASE64_MAX_LENGTH | derived from 5MB | sticker base64 wire cap | code constant (derived) | A | 4 × ceil(max_upload_bytes / 3)，n 取 StickerSettings.max_upload_bytes | 公式已存在，但 n 取代码缺省常量（sticker_models.py:60，导入期求值）：env 调大字节帽后 DTO 仍按 5MB 的 base64 长度拒绝（:148）——应改按生效配置推导 | 整改
backend/src/packages/harness/multimodal/sticker_models.py:112 | StickerSettings.max_upload_bytes | 5MB (ge=1024) | sticker file cap | env STICKER_MAX_UPLOAD_BYTES | B | 已配置：env STICKER_MAX_UPLOAD_BYTES | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/multimodal/sticker_models.py:114 | StickerSettings.max_tags | 8 | tags per sticker | env STICKER_MAX_TAGS | B | 已配置：env STICKER_MAX_TAGS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/multimodal/sticker_models.py:115 | StickerSettings.tag_max_length | 24 | tag length | env STICKER_TAG_MAX_LENGTH | B | 已配置：env STICKER_TAG_MAX_LENGTH | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/multimodal/sticker_models.py:116 | StickerSettings.description_max_length | 500 | description length | env STICKER_DESCRIPTION_MAX_LENGTH | B | 已配置：env STICKER_DESCRIPTION_MAX_LENGTH | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/multimodal/sticker_models.py:118 | StickerSettings.source_note_max_length | 512 | source/license note length | env STICKER_SOURCE_NOTE_MAX_LENGTH | B | 已配置：env STICKER_SOURCE_NOTE_MAX_LENGTH | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/multimodal/sticker_models.py:120 | StickerSettings.max_batch_items | 20 | batch upload items cap | env STICKER_MAX_BATCH_ITEMS | B | 已配置：env STICKER_MAX_BATCH_ITEMS | 已是 env 配置项；缺省值保持 | 已满足
backend/src/packages/harness/multimodal/sticker_models.py:219 | limit (list) | 100 (1-200) | sticker list page size | API DTO field | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/packages/harness/multimodal/sticker_service.py:875 | message[:500] (inline) | 500 | annotation-error column truncation | code inline | C | — | 落库截断（annotation_error 列，sticker_service.py:875）——诊断文本 | 保持
```

### canvas（3 行）

```
backend/src/packages/harness/canvas/canvas_models.py:39 | CANVAS_MAX_TITLE_CHARS | 120 | canvas title length | code constant | C | — | wire 契约校验界（标题 120 字符；导出文件名原料） | 保持
backend/src/packages/harness/canvas/canvas_models.py:42 | CANVAS_MAX_CONTENT_CHARS | 262144 | canvas content length | code constant | C | — | wire 契约校验界（前端 CanvasPage.CONTENT_MAX_CHARS 同值 262144） | 保持
backend/src/packages/harness/canvas/canvas_models.py:233 | limit (list) | 100 (1-200) | canvas list page size | API query param | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
```

### usage（4 行）

```
backend/src/packages/harness/usage/budget_limits.py:26 | BUDGET_COUNT_PAGE_LIMIT | 200 | usage count page rows | code constant | C | — | 预算计数的查询分页大小（内部算法参数）；它是 A 类翻页上限的除数 | 保持
backend/src/packages/harness/usage/budget_limits.py:28 | BUDGET_COUNT_PAGE_CAP | 50 | usage count max pages | code constant | A | ceil(USAGE_DAILY_BUDGET_MAX / BUDGET_COUNT_PAGE_LIMIT)（现值 50） | 翻页上限由「预算上限 ÷ 每页行数」派生。现状方向相反（上限 = 200×50 的乘积），建议反转：上限成配置（B384），页帽派生 | 整改
backend/src/packages/harness/usage/budget_limits.py:30 | DAILY_BUDGET_MAX | 10000 (derived 200×50) | hard ceiling for all daily_budget_* fields | code constant (derived — formula candidate) | B | USAGE_DAILY_BUDGET_MAX（新增 UsageSettings，env 前缀 USAGE_）缺省 10000 | 所有 daily_budget_* 的硬顶。已由公式派生（200×50），但两个来源常量都是写死的——用户原则下「上限」才是运维想调的量，转配置并让页帽随它派生；同时给 SEARCH 预算补 le 校验（B073/B074） | 整改
backend/src/packages/harness/usage/dtos.py:156 | limit (page) | 20 (1-200) | usage list page size | API DTO field | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
```

### core（11 行）

```
backend/src/packages/harness/core/background_tasks.py:56 | _DEFAULT_SHUTDOWN_TIMEOUT | 30.0 | default background shutdown drain | code constant | B | 随 B399 的 SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS 落地后，shutdown(timeout) 改必填 | BackgroundTaskManager.shutdown 的缺省 30 秒与装配实际传入的 10 秒（main.py:393）是两个数——注释自述「运行时应由 app 层从 config 读取」，而 app 层用的是写死常量 | 整改
backend/src/packages/harness/core/background_tasks.py:285 | maxsize (ctor default) | 1000 | task registry queue size | ctor default | B | 若保留 TaskQueue：CORE_TASK_QUEUE_MAX_SIZE（新增 CoreSettings）缺省 1000 | 生产零消费面：全仓只有测试引用（TaskQueue 见 core/background_tasks.py:260-494；cache 见 core/cache.py）——死代码，三案见 Q5；若保留则入新增 CoreSettings | 暂缓
backend/src/packages/harness/core/background_tasks.py:286 | max_results (ctor default) | 10000 | retained task results cap | ctor default | B | 若保留 TaskQueue：CORE_TASK_QUEUE_MAX_RESULTS 缺省 10000 | 生产零消费面：全仓只有测试引用（TaskQueue 见 core/background_tasks.py:260-494；cache 见 core/cache.py）——死代码，三案见 Q5；若保留则入新增 CoreSettings | 暂缓
backend/src/packages/harness/core/background_tasks.py:390 | list_tasks limit (ctor default) | 100 | task listing page size | ctor default | B | 若保留 TaskQueue：CORE_TASK_LIST_LIMIT 缺省 100 | 生产零消费面：全仓只有测试引用（TaskQueue 见 core/background_tasks.py:260-494；cache 见 core/cache.py）——死代码，三案见 Q5；若保留则入新增 CoreSettings | 暂缓
backend/src/packages/harness/core/background_tasks.py:465 | stop timeout (ctor default) | 30.0 | manager stop drain timeout | ctor default | B | 若保留 TaskQueue：CORE_TASK_QUEUE_STOP_TIMEOUT_SECONDS 缺省 30.0 | 生产零消费面：全仓只有测试引用（TaskQueue 见 core/background_tasks.py:260-494；cache 见 core/cache.py）——死代码，三案见 Q5；若保留则入新增 CoreSettings | 暂缓
backend/src/packages/harness/core/cache.py:95 | MemoryTTLCache max_entries (ctor default) | 10_000 | cache entry capacity | ctor default | B | 若保留 cache：CORE_CACHE_MAX_ENTRIES 缺省 10000 | 生产零消费面：全仓只有测试引用（TaskQueue 见 core/background_tasks.py:260-494；cache 见 core/cache.py）——死代码，三案见 Q5；若保留则入新增 CoreSettings | 暂缓
backend/src/packages/harness/core/cache.py:145 | set ttl_seconds (ctor default) | 3600.0 | default cache TTL | ctor default | B | 若保留 cache：CORE_CACHE_TTL_SECONDS 缺省 3600.0 | 生产零消费面：全仓只有测试引用（TaskQueue 见 core/background_tasks.py:260-494；cache 见 core/cache.py）——死代码，三案见 Q5；若保留则入新增 CoreSettings | 暂缓
backend/src/packages/harness/core/cache.py:274 | async_ttl_cache ttl (decorator default) | 3600.0 | cached-call TTL | ctor/decorator default | B | 若保留 cache：CORE_CACHE_TTL_SECONDS（装饰器缺省同值）缺省 3600.0 | 生产零消费面：全仓只有测试引用（TaskQueue 见 core/background_tasks.py:260-494；cache 见 core/cache.py）——死代码，三案见 Q5；若保留则入新增 CoreSettings | 暂缓
backend/src/packages/harness/core/thread_pool.py:55 | init_shared_thread_pool max_workers (default) | 8 | shared thread pool size fallback | ctor default (wired POOLS_THREAD_POOL_SIZE) | B | 已配置：env POOLS_THREAD_POOL_SIZE | 构造缺省是 env 配置缺省的镜像（装配期由配置注入）——双源，建议改必填（pools/manager.py:121 注入） | 已满足
backend/src/packages/harness/core/logging.py:89 | _MIN_SENSITIVE_VALUE_LEN | 8 | min value length for log redaction | code constant | C | — | 不是上限：日志脱敏的长度下界（避免误伤短值） | 误列
backend/src/packages/harness/core/dtos.py:135 | PageDTO.page_size | 20 (ge=1) | generic page size default | API DTO field | C | — | 响应 DTO 的缺省页大小（每页条数） | 保持
```

### app（17 行）

```
backend/src/app/main.py:260 | _CHANNELS_STOP_TIMEOUT_SECONDS | 5.0 | channels shutdown drain | code constant | B | SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS（ServerConfig，env 前缀 SERVER_）缺省 5.0 | 通道 runner 停机等待上限（main.py:1309）；七个 runner 串行等待（main.py:1279-1291），最坏 7×5 秒。约束：> worker 收尾上限 3 秒 + 关连接握手余量（T30-A） | 整改
backend/src/app/main.py:262 | _SCHEDULER_STOP_TIMEOUT_SECONDS | 10.0 | scheduler shutdown drain | code constant | B | SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS（ServerConfig）缺省 10.0 | 调度器停机等待上限（main.py:1611）；约束：≥ SCHEDULER_TICK_SECONDS + SCHEDULER_DRAIN_TIMEOUT_SECONDS（见 Q5 M01：调度器排水缺省 5 秒未进配置） | 整改
backend/src/app/main.py:265 | _BACKGROUND_DRAIN_TIMEOUT_SECONDS | 10.0 | background tasks shutdown drain | code constant | B | SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS（ServerConfig）缺省 10.0 | 全局后台任务 drain 宽限（main.py:393） | 整改
backend/src/app/api/inbound_body.py:50 | QQ_MAX_BODY_BYTES | 8*1024*1024 | QQ webhook body cap | code constant | B | QQ_MAX_BODY_BYTES（QqChannelSettings，env 前缀 QQ_）缺省 8388608 | QQ webhook 请求体上限（inbound_body.py:49-50） | 整改
backend/src/app/api/inbound_body.py:53 | SMS_FORWARDER_MAX_BODY_BYTES | 64*1024 | sms-forwarder webhook body cap | code constant | B | SMS_FORWARDER_MAX_BODY_BYTES（SmsForwarderChannelSettings）缺省 65536 | SmsForwarder webhook 请求体上限（inbound_body.py:52-53） | 整改
backend/src/app/api/inbound_body.py:56 | WHATSAPP_MAX_BODY_BYTES | 64*1024 | WhatsApp webhook body cap | code constant | B | WHATSAPP_MAX_BODY_BYTES（WhatsAppChannelSettings）缺省 65536 | WhatsApp webhook 请求体上限（inbound_body.py:55-56） | 整改
backend/src/app/api/search.py:61 | _SUMMARY_PAGE_LIMIT | 200 | search budget summary page rows | code constant | C | — | usage-summary 分页大小；与 B292/B382 同值的第三份副本，应引用 usage.budget_limits 单一真源 | 保持
backend/src/app/api/search.py:64 | _SUMMARY_PAGE_CAP | 50 | search budget summary max pages | code constant | A | 同 B293：ceil(USAGE_DAILY_BUDGET_MAX / BUDGET_COUNT_PAGE_LIMIT) | app 层的翻页上限副本（search.py:63-64），随 B293 改为引用单一真源 | 整改
backend/src/app/api/personas.py:118 | PERSONA_IMPORT_MAX_UPLOAD_BYTES | 2*1024*1024 | persona card import upload cap | code constant | B | PERSONA_IMPORT_MAX_UPLOAD_BYTES（新增 PersonaSettings，env 前缀 PERSONA_）缺省 2097152 | 人格导入请求体上限（personas.py:116-118，注释自述「不引入新 settings 键」——按原则转配置） | 整改
backend/src/app/api/canvas.py:55 | Query(limit) | 100 (1-200) | canvas list endpoint page size | API query param | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/facts.py:55 | Query(limit) | 20 (1-200) | facts list endpoint page size | API query param | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/memories.py:255 | Query(limit) | 20 (1-200) | memories endpoints page size (also 412/661/971) | API query param | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/personas.py:377 | Query(limit) | 20 (1-200) | personas list endpoint page size | API query param | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/reminders.py:114 | Query(limit) | 20 (1-200) | reminders list endpoint page size | API query param | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/skills.py:53 | Query(limit) | 20 (1-200) | skills list endpoint page size | API query param | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/stickers.py:64 | Query(limit) | 100 (1-200) | stickers list endpoint page size | API query param | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/usage.py:113 | Query(limit) | 20 (1-200) | usage endpoints page size | API query param | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
```

## 盘点二：harness 之外（182 行；盘点自报 183——Tree 3 标题记 18 实为 16，Tree 6 标题记 21 实为 22）


### TREE 1: backend/src/app (23 rows) / api/（20 行）

```
backend/src/app/api/inbound_body.py:50 | QQ_MAX_BODY_BYTES | 8*1024*1024 (8 MiB) | QQ webhook 请求体字节上限（容纳 base64 内联媒体段） | inline literal (Final constant) | B | QQ_MAX_BODY_BYTES（QqChannelSettings）缺省 8388608 | 同 B400（盘点一的 app 组与盘点二 Tree 1 重复收录） | 整改
backend/src/app/api/inbound_body.py:53 | SMS_FORWARDER_MAX_BODY_BYTES | 64*1024 (64 KiB) | SmsForwarder webhook 请求体上限（短文本载荷） | inline literal (Final constant) | B | SMS_FORWARDER_MAX_BODY_BYTES（SmsForwarderChannelSettings）缺省 65536 | 同 B401 | 整改
backend/src/app/api/inbound_body.py:56 | WHATSAPP_MAX_BODY_BYTES | 64*1024 (64 KiB) | WhatsApp webhook 请求体上限（消息文本/状态回执） | inline literal (Final constant) | B | WHATSAPP_MAX_BODY_BYTES（WhatsAppChannelSettings）缺省 65536 | 同 B402 | 整改
backend/src/app/api/personas.py:118 | PERSONA_IMPORT_MAX_UPLOAD_BYTES | 2*1024*1024 (2 MiB) | 人格导入请求体上限（JSON + multipart 面，卡片小体量） | inline literal (module constant) | B | PERSONA_IMPORT_MAX_UPLOAD_BYTES（新增 PersonaSettings）缺省 2097152 | 同 B405 | 整改
backend/src/app/api/personas.py:377 | limit=Query(20, ge=1, le=200) | 20 / cap 200 | 人格列表页大小缺省与上限 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/memories.py:255 | limit=Query(20, ge=1, le=200) | 20 / cap 200 | 情景事件列表页大小 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/memories.py:412 | limit=Query(20, ge=1, le=200) | 20 / cap 200 | 策展记忆列表页大小 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/memories.py:661 | limit=Query(20, ge=1, le=200) | 20 / cap 200 | 会话列表页大小 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/memories.py:971 | limit=Query(20, ge=1, le=200) | 20 / cap 200 | 梦境运行日志页大小 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/facts.py:55 | limit=Query(20, ge=1, le=200) | 20 / cap 200 | 人物事实列表页大小 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/skills.py:53 | limit=Query(20, ge=1, le=200) | 20 / cap 200 | 技能列表页大小 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/reminders.py:114 | limit=Query(20, ge=1, le=200) | 20 / cap 200 | 提醒列表页大小 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/usage.py:113 | limit=Query(20, ge=1, le=200) | 20 / cap 200 | 用量记录页大小 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/core_memory.py:103 | limit=Query(CORE_MEMORY_REVISIONS_PAGE_LIMIT, ge=1, le=100) | 20 / cap 100 | 核心记忆修订历史条数上限 | inline literal (constant imported from harness config layer) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约（缺省取 CORE_MEMORY_REVISIONS_PAGE_LIMIT=20，上限 100） | 保持
backend/src/app/api/canvas.py:55 | limit=Query(100, ge=1, le=200) | 100 / cap 200 | 画布产物列表条数上限 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/stickers.py:64 | limit=Query(100, ge=1, le=200) | 100 / cap 200 | 表情包列表条数上限 | inline literal (FastAPI Query) | C | — | 分页/请求参数缺省与上限：调用方每次请求自带，服务端界属 API 契约 | 保持
backend/src/app/api/stickers.py:60 | tag=Query(max_length=24) | 24 | 表情包标签过滤参数长度上限 | inline literal (FastAPI Query) | C | — | wire 契约校验界。小缺口：过滤参数写死 24，而 STICKER_TAG_MAX_LENGTH 是 env——env 调大后存的标签无法用作过滤条件 | 保持
backend/src/app/api/search.py:61 | _SUMMARY_PAGE_LIMIT | 200 | 搜索预算汇总单人格扫描页大小 | inline literal (module constant) | C | — | usage-summary 分页大小；与 B292/B382 同值的副本，应引用 usage.budget_limits 单一真源 | 保持
backend/src/app/api/search.py:64 | _SUMMARY_PAGE_CAP | 50 | 预算汇总分页扫描轮数上限（200×50 行预算） | inline literal (module constant) | A | 同 B293：ceil(USAGE_DAILY_BUDGET_MAX / BUDGET_COUNT_PAGE_LIMIT) | app 层翻页上限副本（同 B404），随 B293 改为引用单一真源 | 整改
backend/src/app/api/voice.py:138 | max_upload_bytes (settings.voice.asr.max_upload_bytes) | config 值（docstring 提及 10MB 同性质） | ASR 音频上传请求体上限 | env VOICE_ASR_MAX_UPLOAD_BYTES (config field) | B | 已配置：env VOICE_ASR_MAX_UPLOAD_BYTES | 已是 env 配置项；app/api/voice.py:138 运行期读生效值 | 已满足
```

### TREE 1: backend/src/app (23 rows) / main.py（3 行）

```
backend/src/app/main.py:260 | _CHANNELS_STOP_TIMEOUT_SECONDS | 5.0 | 通道 runner 优雅停机等待秒数（在途长轮询一个窗口） | inline literal (module constant) | B | SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS（ServerConfig）缺省 5.0 | 同 B397 | 整改
backend/src/app/main.py:262 | _SCHEDULER_STOP_TIMEOUT_SECONDS | 10.0 | 调度器优雅停机等待秒数（tick 收尾 + 作业排水） | inline literal (module constant) | B | SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS（ServerConfig）缺省 10.0 | 同 B398 | 整改
backend/src/app/main.py:265 | _BACKGROUND_DRAIN_TIMEOUT_SECONDS | 10.0 | 全局后台任务 drain 宽限期秒数（fire-and-forget 在途任务） | inline literal (module constant) | B | SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS（ServerConfig）缺省 10.0 | 同 B399 | 整改
```

### TREE 2: frontend/src + frontend/scripts (56 rows) / api/（2 行）

```
frontend/src/api/client.ts:29 | timeout (axios create) | 15000 | 全部 API 请求超时毫秒 | inline literal | C | — | 前端 UI 常量（axios 请求超时）；前端没有配置面，硬约束 6 的三件套也不覆盖前端——归入「口径确认点」 | 保持
frontend/src/api/coreMemory.ts:55 | limit = 20 (default param) | 20 | 核心记忆修订列表缺省条数 | inline literal (function default) | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源） | 保持
```

### TREE 2: frontend/src + frontend/scripts (56 rows) / components/（2 行）

```
frontend/src/components/PersonaPicker.tsx:36 | usePersonasList({ limit: 100 }) | 100 | 人格选择器一次拉取人格数上限 | inline literal | C | — | 前端请求参数（选择器一次拉 100 条，≤ 后端上限 200） | 保持
frontend/src/components/ui/Toast.tsx:45 | setTimeout(..., 4000) | 4000 | Toast 自动消失毫秒 | inline literal | C | — | 不是上限：Toast 自动消失时长（UI 节奏） | 误列
```

### TREE 2: frontend/src + frontend/scripts (56 rows) / hooks/（5 行）

```
frontend/src/hooks/useCanvasApi.ts:28 | limit: 100 | 100 | 画布列表查询条数 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（API 缺省 100） | 保持
frontend/src/hooks/useStickersApi.ts:36 | limit: 100 | 100 | 表情包列表查询条数 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（API 缺省 100） | 保持
frontend/src/hooks/useCoreMemoryApi.ts:23 | CORE_MEMORY_REVISIONS_LIMIT | 20 | 核心记忆修订面板条数 | export const | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源） | 保持
frontend/src/hooks/useFactsApi.ts:25 | FACTS_PANEL_LIMIT | 200 | 事实面板一次拉取上限（后端 cap 200 对齐） | export const | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（后端 facts 列表上限 200） | 保持
frontend/src/hooks/useSkillsApi.ts:27 | SKILLS_PANEL_LIMIT | 200 | 技能面板一次拉取上限 | export const | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（后端 skills 列表上限 200） | 保持
```

### TREE 2: frontend/src + frontend/scripts (56 rows) / lib/（5 行）

```
frontend/src/lib/realtimeAudio.ts:19 | TARGET_SAMPLE_RATE | 16000 | 实时语音上行 PCM 采样率 Hz | export const | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（后端 REALTIME_VOICE_SAMPLE_RATE_HZ 缺省 16000）。隐患：后端采样率可经 env 改到 8000-48000，前端采集固定 16000——改 env 即失配 | 保持
frontend/src/lib/realtimeAudio.ts:22 | FRAME_DURATION_MS | 100 | 上行音频帧时长毫秒（16kHz×100ms 成帧） | export const | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（上行帧时长；后端握手缓冲按「5 秒 @100ms 帧」取 50 帧，realtime_session.py:158-160） | 保持
frontend/src/lib/realtimeAudio.ts:123 | chunkSize = 0x8000 | 32768 | PCM16→base64 分块编码块大小 | inline literal | C | — | base64 分块编码的块大小（算法形状） | 保持
frontend/src/lib/realtimeAudio.ts:367 | CAPTURE_WORKLET_BLOCK_SAMPLES | 1024 | AudioWorklet 定长块采样数 | export const | C | — | AudioWorklet 定长块采样数（算法形状） | 保持
frontend/src/lib/realtimeVoiceClient.ts:494 | createScriptProcessor(4096, 1, 1) | 4096 | ScriptProcessor 回退采集缓冲采样数 | inline literal | C | — | ScriptProcessor 回退采集缓冲（已弃用 API 的固定缓冲档位，算法形状） | 保持
```

### TREE 2: frontend/src + frontend/scripts (56 rows) / pages/canvas（1 行）

```
frontend/src/pages/canvas/CanvasPage.tsx:46 | CONTENT_MAX_CHARS | 262144 | 画布产物正文字符上限（textarea maxLength） | const (module level) | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（后端 CANVAS_MAX_CONTENT_CHARS 同值） | 保持
```

### TREE 2: frontend/src + frontend/scripts (56 rows) / pages/memories（16 行）

```
frontend/src/pages/memories/CuratedTab.tsx:75 | limit: 20 | 20 | 策展列表页大小 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（API 缺省页大小 20） | 保持
frontend/src/pages/memories/EpisodesTab.tsx:78 | limit: 20 | 20 | 情景列表页大小 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（API 缺省页大小 20） | 保持
frontend/src/pages/memories/RemindersTab.tsx:83 | limit: 20 | 20 | 提醒列表页大小 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（API 缺省页大小 20） | 保持
frontend/src/pages/memories/SessionsTab.tsx:39 | useSessionsList(personaId, 20) | 20 | 会话列表页大小 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（API 缺省页大小 20） | 保持
frontend/src/pages/memories/SearchTab.tsx:84 | limitText default '10' | 10 | 记忆检索返回条数表单缺省 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（后端检索缺省 10） | 保持
frontend/src/pages/memories/SearchTab.tsx:105 | limit 1-50 校验 | 50 | 检索返回条数上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（后端检索上限 50） | 保持
frontend/src/pages/memories/DreamTab.tsx:91 | 候选窗口 1-720 小时校验 | 720 (24*30) | 梦境候选窗口宽度表单上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（DreamJobConfig.window_hours 上限 24×30） | 保持
frontend/src/pages/memories/DreamTab.tsx:103 | 候选事件上限 1-500 校验 | 500 | max_candidates 表单上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（DreamJobConfig.max_candidates 上限 500） | 保持
frontend/src/pages/memories/DreamTab.tsx:276 | max={100000} | 100000 | 窗口事件上限表单上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（DreamJobConfig.max_episodes 上限 100000） | 保持
frontend/src/pages/memories/EpisodeInjectDialog.tsx:147 | max={10} (importance 1-10) | 10 | 情景注入重要度表单上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（重要度上限 10） | 保持
frontend/src/pages/memories/CuratedUpsertDialog.tsx:76 | topic 1-255 校验 | 255 | 策展主题键长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（主题键 255） | 保持
frontend/src/pages/memories/CuratedUpsertDialog.tsx:83 | importance 1-10 校验 | 10 | 策展重要度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（重要度上限 10） | 保持
frontend/src/pages/memories/ReminderCreateDialog.tsx:50 | content 1-200 校验 | 200 | 提醒正文长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（REMINDER_TITLE_MAX_LENGTH 200） | 保持
frontend/src/pages/memories/memoryDisplay.ts:113 | truncateText maxLength = 48 | 48 | 列表内文本截断显示长度缺省 | inline literal (function default) | C | — | 列表内文本截断显示长度（UI 展示参数） | 保持
frontend/src/pages/memories/episodeFormModel.ts:166 | source 1-128 校验 | 128 | 情景事件来源长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（情景来源长度 128；后端对应界未逐行核对） | 保持
frontend/src/pages/memories/episodeFormModel.ts:170 | importance 1-10 校验 | 10 | 情景重要度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（重要度上限 10） | 保持
```

### TREE 2: frontend/src + frontend/scripts (56 rows) / pages/models（3 行）

```
frontend/src/pages/models/modelsFormModel.ts:114 | name 1-128 校验 | 128 | 模型条目名长度上限 | inline literal | C | — | 前端表单校验界；后端 LlmModelEntry.name 只有 min_length=1（model_entry.py:90），没有对应上限——是否应对齐未定 | 保持
frontend/src/pages/models/modelsFormModel.ts:125 | model 1-256 校验 | 256 | 模型 ID 长度上限 | inline literal | C | — | 前端表单校验界；后端 LlmModelEntry.model 只有 min_length=1（model_entry.py:94） | 保持
frontend/src/pages/models/modelsFormModel.ts:128 | api_key_env ≤128 校验 | 128 | API key 环境变量名长度上限 | inline literal | C | — | 前端表单校验界；后端 api_key_env 无长度上限（model_entry.py:93） | 保持
```

### TREE 2: frontend/src + frontend/scripts (56 rows) / pages/personas（19 行）

```
frontend/src/pages/personas/CoreMemoryPanel.tsx:51 | CORE_MEMORY_CONTENT_MAX_LENGTH | 2000 | 核心记忆块正文字符上限 | const (module level) | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（CORE_MEMORY_CONTENT_MAX_LENGTH 2000） | 保持
frontend/src/pages/personas/DirectivesPanel.tsx:26 | DIRECTIVE_CONTENT_MAX_LENGTH | 500 | 长期指令正文字符上限 | const (module level) | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（DIRECTIVE_CONTENT_MAX_LENGTH 500） | 保持
frontend/src/pages/personas/FactsPanel.tsx:60 | FACT_CONTENT_MAX_LENGTH | 1000 | 事实正文字符上限 | const (module level) | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（FACT_CONTENT_MAX_LENGTH 1000） | 保持
frontend/src/pages/personas/SkillsPanel.tsx:42 | SKILL_NAME_MAX_LENGTH | 120 | 技能名称字符上限 | const (module level) | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（SKILL_NAME_MAX_LENGTH 120） | 保持
frontend/src/pages/personas/SkillsPanel.tsx:43 | SKILL_DESCRIPTION_MAX_LENGTH | 500 | 技能触发描述字符上限 | const (module level) | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（SKILL_DESCRIPTION_MAX_LENGTH 500） | 保持
frontend/src/pages/personas/SkillsPanel.tsx:44 | SKILL_CONTENT_MAX_LENGTH | 8000 | 技能步骤正文字符上限 | const (module level) | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（SKILL_CONTENT_MAX_LENGTH 8000） | 保持
frontend/src/pages/personas/SkillsPanel.tsx:47 | SKILL_TRIGGERS_MAX | 8 | 触发短语条数上限 | const (module level) | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（SKILL_TRIGGERS_MAX 8） | 保持
frontend/src/pages/personas/SkillsPanel.tsx:48 | SKILL_TRIGGER_MAX_LENGTH | 40 | 单条触发短语字符上限 | const (module level) | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（SKILL_TRIGGER_MAX_LENGTH 40） | 保持
frontend/src/pages/personas/PersonaListPage.tsx:77 | limit: 20 | 20 | 人格列表页大小 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（API 缺省页大小 20） | 保持
frontend/src/pages/personas/personaFormModel.ts:372 | name 1-128 校验 | 128 | 人格注册名长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（CharaCardModel.name max_length=128，chara_card.py:253） | 保持
frontend/src/pages/personas/personaFormModel.ts:375 | display_name ≤128 校验 | 128 | 展示名长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（display_name 128；后端对应界未逐行核对） | 保持
frontend/src/pages/personas/personaFormModel.ts:378 | card.name 1-128 校验 | 128 | 卡片名长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（CharaCardModel.name max_length=128） | 保持
frontend/src/pages/personas/personaFormModel.ts:322 | 数值 0-9999 校验 | 9999 | 卡片数值字段（世界书条目数值位）上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（世界书 insertion_order 0-9999，chara_card.py:114-119） | 保持
frontend/src/pages/personas/personaFormModel.ts:416 | include_group ≤64 校验 | 64 | 世界书条目 include_group 长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（include_group max_length=64，chara_card.py:136-139） | 保持
frontend/src/pages/personas/personaFormModel.ts:429 | voiceSpeaker ≤128 校验 | 128 | 语音 speaker 名长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（voice_models.py:139 speaker max_length=128） | 保持
frontend/src/pages/personas/personaFormModel.ts:432 | instruct_text ≤2000 校验 | 2000 | 语音 instruct 文本长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（voice_models.py:142 instruct_text max_length=2000） | 保持
frontend/src/pages/personas/CopyPersonaDialog.tsx:54 | new_name 1-128 校验 | 128 | 复制人格新名长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（人格注册名 128） | 保持
frontend/src/pages/personas/PersonaImportConflictDialog.tsx:53 | desired_name 1-128 校验 | 128 | 导入冲突改名长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（人格注册名 128） | 保持
frontend/src/pages/personas/PersonaPresetGallery.tsx:123 | base name 1-128 校验 | 128 | 预设生成基础名长度上限 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（人格注册名 128） | 保持
```

### TREE 2: frontend/src + frontend/scripts (56 rows) / pages/usage（1 行）

```
frontend/src/pages/usage/UsagePage.tsx:92 | limit: 20 | 20 | 用量记录页大小 | inline literal | C | — | 前端镜像：与后端同一契约的校验界/缺省值同值（后端为真源）（API 缺省页大小 20） | 保持
```

### TREE 2: frontend/src + frontend/scripts (56 rows) / frontend/scripts（2 行）

```
frontend/scripts/check_bundle_budget.mjs:16 | INITIAL_JS_BUDGET_BYTES | 1_000_000 | 初始加载 JS 总量上限（构建体积门禁） | const (gate script, 唯一常量源) | C | — | 工程门禁阈值（初始 JS 总量上限）。现行号 16（盘点 14） | 保持
frontend/scripts/check_bundle_budget.mjs:17 | MIN_DYNAMIC_CHUNKS | 3 | 动态 chunk 最少个数（路由拆分证明） | const (gate script) | C | — | 工程门禁阈值（动态 chunk 最少数）。现行号 17（盘点 15） | 保持
```

### TREE 3: docker compose + Dockerfiles (18 rows) / docker/docker-compose.yml（10 行）

```
docker/docker-compose.yml:107 | mem_limit (tool-sandbox-agent) | 256m | 工具沙盒内存限额（工具风暴隔离） | compose field | B | compose：tool-sandbox-agent.mem_limit | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
docker/docker-compose.yml:108 | cpus (tool-sandbox-agent) | 0.5 | 工具沙盒 CPU 限额 | compose field | B | compose：tool-sandbox-agent.cpus | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
docker/docker-compose.yml:137 | BROWSER_SIDECAR_NAV_TIMEOUT_SECONDS (default) | 20 (合法 1-120) | 浏览器导航超时秒数缺省 | env ${VAR:-20} in compose | B | 已配置：env BROWSER_SIDECAR_NAV_TIMEOUT_SECONDS（compose 默认 20） | 已是 env 配置项 | 已满足
docker/docker-compose.yml:148 | shm_size (browser-sidecar) | 1g | chromium /dev/shm 大小（默认 64MB 不足） | compose field | B | compose：browser-sidecar.shm_size | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
docker/docker-compose.yml:150 | mem_limit (browser-sidecar) | 2g | 浏览器 sidecar 内存限额（chromium 多进程保守下限） | compose field | B | compose：browser-sidecar.mem_limit | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
docker/docker-compose.yml:151 | cpus (browser-sidecar) | 1.0 | 浏览器 sidecar CPU 限额 | compose field | B | compose：browser-sidecar.cpus | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
docker/docker-compose.yml:171 | -c 8192 -ngl 99 (llama-server-vision) | 8192 / 99 | 视觉模型上下文 token 数 / GPU 层数 | compose command literal | B | compose：llama-server-vision `-c 8192`（本地视觉模型服务的上下文长度）；`-ngl 99` 为 C | `-c` 是本地视觉模型的上下文总长——T39 落地后 look_at 条目的 max_context_length 必须与它相等（一致性约束）；`-ngl 99` = 全部层上 GPU，部署常量 | 已满足
docker/docker-compose.yml:175 | mem_limit (llama-server-vision) | 8g | 视觉模型容器内存限额 | compose field | B | compose：llama-server-vision.mem_limit | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
docker/docker-compose.yml:190 | -c 8192 -ngl 99 (llama-server-embed) | 8192 / 99 | 嵌入模型上下文 token 数 / GPU 层数 | compose command literal | B | compose：llama-server-embed `-c 8192`（本地嵌入服务的上下文长度）；`-ngl 99` 为 C | 同 O086：embed 条目的 max_context_length 应与它相等 | 已满足
docker/docker-compose.yml:194 | mem_limit (llama-server-embed) | 2g | 嵌入模型容器内存限额 | compose field | B | compose：llama-server-embed.mem_limit | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
```

### TREE 3: docker compose + Dockerfiles (18 rows) / docker/docker-compose.wechat-gui.yml（3 行）

```
docker/docker-compose.wechat-gui.yml:83 | shm_size (wechat-gui) | 256m | Xorg + VNC 共享内存上限 | compose field | B | compose：wechat-gui.shm_size | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
docker/docker-compose.wechat-gui.yml:84 | mem_limit (wechat-gui) | 1g | GUI 微信容器内存限额 | compose field | B | compose：wechat-gui.mem_limit | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
docker/docker-compose.wechat-gui.yml:85 | cpus (wechat-gui) | 1.0 | GUI 微信容器 CPU 限额 | compose field | B | compose：wechat-gui.cpus | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
```

### TREE 3: docker compose + Dockerfiles (18 rows) / Dockerfiles（3 行）

```
docker/tool-sandbox-agent/Dockerfile:45 | HEALTHCHECK | interval=30s timeout=3s start-period=10s retries=3 | 沙盒存活探测节奏与重试 | Dockerfile literal | B | Dockerfile HEALTHCHECK（可经 compose healthcheck 覆写） | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
docker/browser-sidecar/Dockerfile:58 | HEALTHCHECK | interval=30s timeout=3s start-period=20s retries=3 | sidecar 存活探测节奏与重试 | Dockerfile literal | B | Dockerfile HEALTHCHECK（可经 compose healthcheck 覆写） | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
docker/wechat-gui/Dockerfile:79 | HEALTHCHECK | interval=30s timeout=5s start-period=20s retries=3 (探针内子超时 3s) | GUI 微信栈存活探测节奏与重试 | Dockerfile literal | B | Dockerfile HEALTHCHECK（可经 compose healthcheck 覆写） | compose/Dockerfile 字段本身即部署配置面（改文件即生效）；不建议升格为后端 env 键——六登记面的成本大于收益 | 已满足
```

### TREE 4: docker/tool-sandbox-agent (17 rows) / src/tool_sandbox（17 行）

```
docker/tool-sandbox-agent/src/tool_sandbox/http_fetch.py:75 | _MAX_BODY_BYTES | 8192 (8 KB) | http_fetch 响应正文截断字节上限 | inline literal (module constant) | B | TOOL_SANDBOX_HTTP_FETCH_MAX_BODY_BYTES（沙盒树自有 env（compose 透传；沙盒与后端源码隔离，不得读后端 Settings——台账硬约束 17））缺省 8192 | http_fetch 响应正文截断——直接决定进模型上下文的网页正文量；另受 Q2 A-5 的工具结果预算夹取 | 整改
docker/tool-sandbox-agent/src/tool_sandbox/http_fetch.py:102 | url Field(max_length=2048) | 2048 | http_fetch 目标 URL 长度上限 | pydantic Field literal | C | — | wire 镜像：后端 tools/sandbox_models.py:216 的沙盒侧同界 | 保持
docker/tool-sandbox-agent/src/tool_sandbox/http_fetch.py:103 | timeout_seconds Field(default=10, ge=1, le=30) | 10 / 1-30 | http_fetch 请求超时缺省与范围 | pydantic Field literal | C | — | wire 镜像：后端 tools/sandbox_models.py:217-219 的沙盒侧同界 | 保持
docker/tool-sandbox-agent/src/tool_sandbox/wire_models.py:48 | tool Field(max_length=64) | 64 | /invoke 工具名长度上限 | pydantic Field literal | C | — | wire 契约校验界（/invoke 工具名长度） | 保持
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:183 | _REQUEST_TIMEOUT_SECONDS | 10 | B 站 API 与字幕 CDN 单次请求硬超时秒 | inline literal (module constant) | B | TOOL_SANDBOX_BILI_REQUEST_TIMEOUT_SECONDS（沙盒树自有 env（compose 透传；沙盒与后端源码隔离，不得读后端 Settings——台账硬约束 17））缺省 10 | B 站 API 单次请求超时（bili_tools.py:183） | 整改
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:186 | _MAX_RESPONSE_BYTES | 512*1024 (512 KiB) | 原始响应体积上限（API JSON / 字幕共用） | inline literal (module constant) | B | TOOL_SANDBOX_BILI_MAX_RESPONSE_BYTES（沙盒 env）缺省 524288 | 原始响应体积上限（bili_tools.py:186） | 整改
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:189 | _MAX_RESULT_BYTES | 16384 (约16KB) | 工具结果 JSON 序列化上限（超限尾部裁剪） | inline literal (module constant) | B | TOOL_SANDBOX_BILI_MAX_RESULT_BYTES（沙盒 env）缺省 16384 | 工具结果 JSON 上限（bili_tools.py:189/835）——结果进模型上下文；另受 Q2 A-5 夹取 | 整改
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:192 | _MIN_INTERVAL_SECONDS | 1.0 | 进程内出站最小请求间隔（限速闸） | inline literal (module constant) | B | TOOL_SANDBOX_BILI_MIN_INTERVAL_SECONDS（沙盒 env）缺省 1.0 | 进程内出站最小间隔（限速闸，bili_tools.py:192） | 整改
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:195 | _COOLDOWN_BASE_SECONDS | 600.0 | HTTP 412 硬冷却基线秒 | inline literal (module constant) | B | TOOL_SANDBOX_BILI_COOLDOWN_BASE_SECONDS（沙盒 env）缺省 600.0 | HTTP 412 冷却基线（bili_tools.py:195） | 整改
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:198 | _COOLDOWN_MAX_SECONDS | 1800.0 | 412 冷却 x2 递增封顶秒 | inline literal (module constant) | B | TOOL_SANDBOX_BILI_COOLDOWN_MAX_SECONDS（沙盒 env）缺省 1800.0 | 冷却递增封顶（bili_tools.py:198）；约束：≥ 基线 | 整改
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:201 | _NAV_KEY_TTL_SECONDS | 1800.0 | WBI nav 键缓存 TTL 秒 | inline literal (module constant) | B | TOOL_SANDBOX_BILI_NAV_KEY_TTL_SECONDS（沙盒 env）缺省 1800.0 | WBI nav 键缓存 TTL（bili_tools.py:201）；低优先 | 整改
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:204 | _MAX_COMMENT_MESSAGE_CHARS | 1000 | 单条评论正文截断字符上限 | inline literal (module constant) | B | TOOL_SANDBOX_BILI_MAX_COMMENT_CHARS（沙盒 env）缺省 1000 | 单条评论正文截断（bili_tools.py:204）；若是 B 站评论的平台长度限则应为 C——未验证 | 整改
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:245 | keyword Field(max_length=64) | 1-64 | 搜索关键词长度上限 | pydantic Field literal | C | — | wire 镜像：后端 tools/sandbox_models.py:395 的沙盒侧同界 | 保持
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:246 | page Field(ge=1, le=5) | 1-5 | 搜索页码范围 | pydantic Field literal | C | — | wire 镜像（搜索页码 1-5） | 保持
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:247 | page_size Literal[10,20,30] default 20 | 10/20/30 | 搜索每页条数封闭值域 | pydantic Field literal | C | — | wire 镜像（每页条数封闭值域 10/20/30） | 保持
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:284 | page Field(ge=1, le=50) (comments) | 1-50 | 评论页码范围 | pydantic Field literal | C | — | wire 镜像（评论页码 1-50） | 保持
docker/tool-sandbox-agent/src/tool_sandbox/bili_tools.py:285 | page_size Field(ge=10, le=20) default 20 | 10-20 | 评论每页条数范围（接口 ps 上限 20） | pydantic Field literal | C | — | wire 镜像（评论每页 10-20，接口 ps 上限 20） | 保持
```

### TREE 5: docker/browser-sidecar (17 rows) / src/browser_sidecar/browser.py（17 行）

```
docker/browser-sidecar/src/browser_sidecar/browser.py:170 | _DEFAULT_NAV_TIMEOUT_SECONDS | 20.0 | 导航超时缺省秒 | inline literal (module constant; env BROWSER_SIDECAR_NAV_TIMEOUT_SECONDS 覆写) | B | 已配置：env BROWSER_SIDECAR_NAV_TIMEOUT_SECONDS | 构造缺省 20 是配置缺省的镜像 | 已满足
docker/browser-sidecar/src/browser_sidecar/browser.py:173 | _NAV_TIMEOUT_MIN_SECONDS / :174 _NAV_TIMEOUT_MAX_SECONDS | 1.0 / 120.0 | 导航超时合法范围秒 | inline literal (module constant) | C | — | 校验界（导航超时合法范围 1-120 秒） | 保持
docker/browser-sidecar/src/browser_sidecar/browser.py:181 | _MAX_TABS | 4 | 标签页上限（工具开页 + 弹出页共同受限） | inline literal (module constant) | B | BROWSER_SIDECAR_MAX_TABS（沙盒树自有 env（compose 透传；沙盒与后端源码隔离，不得读后端 Settings——台账硬约束 17））缺省 4 | 标签页上限（browser.py:181/623） | 整改
docker/browser-sidecar/src/browser_sidecar/browser.py:184 | _IDLE_CLOSE_SECONDS | 600.0 (10 分钟) | 标签页空闲关闭阈值秒 | inline literal (module constant) | B | BROWSER_SIDECAR_IDLE_CLOSE_SECONDS（沙盒 env）缺省 600.0 | 标签页空闲关闭阈值（browser.py:184） | 整改
docker/browser-sidecar/src/browser_sidecar/browser.py:187 | _SWEEP_INTERVAL_SECONDS | 60.0 | 空闲收割巡检间隔秒 | inline literal (module constant) | C | — | 不是上限：空闲收割巡检间隔（节奏常量） | 误列
docker/browser-sidecar/src/browser_sidecar/browser.py:190 | _MAX_SCREENSHOT_WIDTH | 1920 | 截图宽度上限（clip 裁剪） | inline literal (module constant) | B | BROWSER_SIDECAR_MAX_SCREENSHOT_WIDTH（沙盒 env）缺省 1920 | 截图宽度上限（browser.py:190）——决定送 look_at 的图像尺寸；低优先 | 整改
docker/browser-sidecar/src/browser_sidecar/browser.py:193 | _MAX_SCREENSHOT_HEIGHT | 4096 | 截图高度上限（整页滚动封顶） | inline literal (module constant) | B | BROWSER_SIDECAR_MAX_SCREENSHOT_HEIGHT（沙盒 env）缺省 4096 | 截图高度上限（browser.py:193）；低优先 | 整改
docker/browser-sidecar/src/browser_sidecar/browser.py:196 | _MAX_SCREENSHOT_BYTES | 6*1024*1024 (6 MiB) | 截图 PNG 体积上限（超限受控失败） | inline literal (module constant) | B | BROWSER_SIDECAR_MAX_SCREENSHOT_BYTES（沙盒 env）缺省 6291456 | 截图 PNG 体积上限（browser.py:196/1067）；约束：≤ LOOK_AT_IMAGE_MAX_BYTES 10 MiB（现 6 < 10） | 整改
docker/browser-sidecar/src/browser_sidecar/browser.py:199 | _ACTION_TIMEOUT_MS | 10_000 | click/fill 选择器等待超时毫秒 | inline literal (module constant) | B | BROWSER_SIDECAR_ACTION_TIMEOUT_MS（沙盒 env）缺省 10000 | click/fill 选择器等待超时（browser.py:199）；低优先 | 整改
docker/browser-sidecar/src/browser_sidecar/browser.py:202 | _DEFAULT_VIEWPORT | (1280, 720) | context 缺省视口尺寸 | inline literal (module constant) | C | — | 缺省视口尺寸（默认值，非上限） | 误列
docker/browser-sidecar/src/browser_sidecar/browser.py:238 | url Field(max_length=2048) | 2048 | navigate 目标 URL 长度上限 | pydantic Field literal | C | — | wire 镜像：后端 tools/browser_models.py 对应字段的沙盒侧同界（browser.py:238；漂移门 sandbox-drift 把守） | 保持
docker/browser-sidecar/src/browser_sidecar/browser.py:270 | max_chars Field(default=8000, ge=1, le=100000) | 8000 / 1-100000 | read_text 正文读取字符上限 | pydantic Field literal | C | — | wire 镜像：后端 tools/browser_models.py 对应字段的沙盒侧同界（browser.py:270；漂移门 sandbox-drift 把守） | 保持
docker/browser-sidecar/src/browser_sidecar/browser.py:297 | selector Field(max_length=512) | 512 | click/fill CSS 选择器长度上限 | pydantic Field literal | C | — | wire 镜像：后端 tools/browser_models.py 对应字段的沙盒侧同界（browser.py:297；漂移门 sandbox-drift 把守） | 保持
docker/browser-sidecar/src/browser_sidecar/browser.py:311 | value Field(max_length=8192) | 8192 | fill 填充值长度上限（空串=清空） | pydantic Field literal | C | — | wire 镜像：后端 tools/browser_models.py 对应字段的沙盒侧同界（browser.py:311；漂移门 sandbox-drift 把守） | 保持
docker/browser-sidecar/src/browser_sidecar/browser.py:348 | script Field(max_length=20000) | 20000 | evaluate JS 表达式长度上限 | pydantic Field literal | C | — | wire 镜像：后端 tools/browser_models.py 对应字段的沙盒侧同界（browser.py:348；漂移门 sandbox-drift 把守） | 保持
docker/browser-sidecar/src/browser_sidecar/browser.py:351 | max_chars Field(default=262144, ge=1024, le=1048576) | 262144 / 1024-1048576 | evaluate 结果 JSON 序列化字符上限 | pydantic Field literal | C | — | wire 镜像：后端 tools/browser_models.py 对应字段的沙盒侧同界（browser.py:351；漂移门 sandbox-drift 把守） | 保持
docker/browser-sidecar/src/browser_sidecar/browser.py:357 | timeout_ms Field(default=15000, ge=100, le=120000) | 15000 / 100-120000 | evaluate 求值超时毫秒 | pydantic Field literal | C | — | wire 镜像：后端 tools/browser_models.py 对应字段的沙盒侧同界（browser.py:357；漂移门 sandbox-drift 把守） | 保持
```

### TREE 6: docker/wechat-gui (21 rows) / src/wechat_gui_poc/wire_models.py（7 行）

```
docker/wechat-gui/src/wechat_gui_poc/wire_models.py:110 | DEFAULT_OPERATION_TIMEOUT | 30.0 | 门禁/外部命令单次超时秒 | module constant | B | WECHAT_GUI_OPERATION_TIMEOUT_SECONDS（沙盒树自有 env（compose 透传；沙盒与后端源码隔离，不得读后端 Settings——台账硬约束 17））缺省 30.0 | 门禁/外部命令单次超时（wire_models.py:110）；实验轨内部超时/容量；按原则转沙盒自有 env，低优先 | 整改
docker/wechat-gui/src/wechat_gui_poc/wire_models.py:112 | DEFAULT_EVENT_TIMEOUT | 10.0 | 事件回环整体超时秒 | module constant | B | WECHAT_GUI_EVENT_TIMEOUT_SECONDS（沙盒 env）缺省 10.0 | 事件回环整体超时（wire_models.py:112）；实验轨内部超时/容量；按原则转沙盒自有 env，低优先 | 整改
docker/wechat-gui/src/wechat_gui_poc/wire_models.py:114 | DEFAULT_READY_TIMEOUT | 10.0 | 服务就绪探测超时秒 | module constant | B | WECHAT_GUI_READY_TIMEOUT_SECONDS（沙盒 env）缺省 10.0 | 服务就绪探测超时（wire_models.py:114）；实验轨内部超时/容量；按原则转沙盒自有 env，低优先 | 整改
docker/wechat-gui/src/wechat_gui_poc/wire_models.py:117 | MAX_CONTROL_REQUEST_BYTES | 8192 | 控制面 Unix socket 单请求读取上限字节 | module constant | C | — | 内部 Unix socket 协议常量（请求读取上限，两端同树定义） | 保持
docker/wechat-gui/src/wechat_gui_poc/wire_models.py:100 | DEFAULT_WIDTH / :102 DEFAULT_HEIGHT | 1280 / 800 | 虚拟屏幕尺寸（与 Xorg 配置一致） | module constant | C | — | 虚拟屏幕尺寸（与 Xorg 配置一致的部署常量） | 保持
docker/wechat-gui/src/wechat_gui_poc/wire_models.py:621 | MAX_AGENT_REQUEST_BYTES | 1_048_576 (1 MiB) | agent HTTP 请求体上限（超限 413） | module constant | B | WECHAT_GUI_MAX_AGENT_REQUEST_BYTES（沙盒 env）缺省 1048576 | agent HTTP 请求体上限（wire_models.py:621，超限 413） | 整改
docker/wechat-gui/src/wechat_gui_poc/wire_models.py:623 | TITLE_REGION_HEIGHT | 140 | 标题栏截图区域高度像素（标题校验面） | module constant | C | — | 几何常量（标题栏截图区域高度） | 保持
```

### TREE 6: docker/wechat-gui (21 rows) / agent.py（6 行）

```
docker/wechat-gui/src/wechat_gui_poc/agent.py:115 | _MAX_HTTP_HEADER_BYTES | 65_536 | HTTP 请求头读取上限字节（超限 413） | inline literal (Final) | B | WECHAT_GUI_MAX_HTTP_HEADER_BYTES（沙盒 env）缺省 65536 | HTTP 请求头读取上限（agent.py:115/836）；实验轨内部超时/容量；按原则转沙盒自有 env，低优先 | 整改
docker/wechat-gui/src/wechat_gui_poc/agent.py:117 | _HTTP_READ_TIMEOUT_SECONDS | 10.0 | HTTP 请求头读取超时秒 | inline literal (Final) | B | WECHAT_GUI_HTTP_READ_TIMEOUT_SECONDS（沙盒 env）缺省 10.0 | HTTP 请求头读取超时（agent.py:117）；实验轨内部超时/容量；按原则转沙盒自有 env，低优先 | 整改
docker/wechat-gui/src/wechat_gui_poc/agent.py:286 | timeout: float = 10.0 (截图子进程) | 10.0 | ImageMagick 截图命令超时秒 | dataclass field default | B | WECHAT_GUI_SCREENSHOT_TIMEOUT_SECONDS（沙盒 env）缺省 10.0 | 截图子进程超时（agent.py:286）；实验轨内部超时/容量；按原则转沙盒自有 env，低优先 | 整改
docker/wechat-gui/src/wechat_gui_poc/agent.py:333 | timeout: float = 10.0 (xclip 子进程) | 10.0 | 剪贴板命令超时秒 | dataclass field default | B | WECHAT_GUI_XCLIP_TIMEOUT_SECONDS（沙盒 env）缺省 10.0 | 剪贴板命令超时（agent.py:333）；实验轨内部超时/容量；按原则转沙盒自有 env，低优先 | 整改
docker/wechat-gui/src/wechat_gui_poc/agent.py:511 | open_chat_timeout_seconds | 5.0 | open_chat 标题区变化等待截止秒 | dataclass field default | B | WECHAT_GUI_OPEN_CHAT_TIMEOUT_SECONDS（沙盒 env）缺省 5.0 | open_chat 标题区变化等待上限（agent.py:511）；实验轨内部超时/容量；按原则转沙盒自有 env，低优先 | 整改
docker/wechat-gui/src/wechat_gui_poc/agent.py:512 | settle_seconds | 0.05 | 注入后界面稳定等待秒 | dataclass field default | C | — | 不是上限：注入后界面稳定等待（节奏常量） | 误列
```

### TREE 6: docker/wechat-gui (21 rows) / uinputd.py / uinput_devices.py / poc_gate.py / xorg.py（7 行）

```
docker/wechat-gui/src/wechat_gui_poc/uinputd.py:466 | timeout (UinputControlClient) | 5.0 | 控制面单次请求超时秒（连接 + readline） | dataclass field default | B | WECHAT_GUI_CONTROL_REQUEST_TIMEOUT_SECONDS（沙盒 env）缺省 5.0 | 控制面单次请求超时（uinputd.py:466）；实验轨内部超时/容量；按原则转沙盒自有 env，低优先 | 整改
docker/wechat-gui/src/wechat_gui_poc/uinputd.py:635 | --discovery-timeout default | 5.0 | sysfs 事件节点发现截止秒 | argparse default | B | WECHAT_GUI_DISCOVERY_TIMEOUT_SECONDS（沙盒 env）缺省 5.0 | 设备发现截止（uinputd.py:635 / uinput_devices.py:465）；实验轨内部超时/容量；按原则转沙盒自有 env，低优先 | 整改
docker/wechat-gui/src/wechat_gui_poc/uinput_devices.py:162 | _DISCOVERY_POLL_SECONDS | 0.02 | 设备发现轮询间隔秒 | inline literal (module constant) | C | — | 设备发现轮询间隔（节奏常量） | 误列
docker/wechat-gui/src/wechat_gui_poc/uinput_devices.py:465 | discovery_timeout_seconds default | 5.0 | 设备发现截止秒 | function default | B | WECHAT_GUI_DISCOVERY_TIMEOUT_SECONDS（沙盒 env）缺省 5.0 | 同 O144（函数缺省） | 整改
docker/wechat-gui/src/wechat_gui_poc/poc_gate.py:65 | _READY_POLL_SECONDS | 0.05 | 服务就绪轮询间隔秒 | inline literal (module constant) | C | — | 就绪轮询间隔（节奏常量） | 误列
docker/wechat-gui/src/wechat_gui_poc/poc_gate.py:66 | _EVENT_READ_SLICE_SECONDS | 0.25 | xev 事件采集分片读取秒 | inline literal (module constant) | C | — | 事件采集分片读取时长（节奏常量） | 误列
docker/wechat-gui/src/wechat_gui_poc/xorg.py:21 | _DUMMY_VIDEO_RAM | 262144 (KB) | dummy 显卡 VideoRam 配置 | inline literal (module constant) | C | — | 部署常量（dummy 显卡 VideoRam 配置，随 Xorg 配置走） | 保持
```

### TREE 6: docker/wechat-gui (21 rows) / entrypoint.sh（2 行）

```
docker/wechat-gui/entrypoint.sh:46 | HOST_FLOAT_TIMEOUT | 60 | 宿主设备浮动安全态等待秒（env 可覆写） | env ${WECHAT_GUI_HOST_FLOAT_TIMEOUT:-60} | B | 已配置：env WECHAT_GUI_HOST_FLOAT_TIMEOUT（entrypoint.sh 默认 60） | 已是 env 配置项 | 已满足
docker/wechat-gui/entrypoint.sh:258 | wait_for_file $((HOST_FLOAT_TIMEOUT * 20)) | 1200 | host-float.done 标记文件等待截止秒 | inline literal (derived ×20) | C | — | 由 O150 同源变量乘 20 得到的等待截止（换算，非独立上限） | 保持
```

### TREE 7: scripts/ (23 rows)（23 行）

```
scripts/check_coverage_per_module.py:347 | --threshold default | 80.0 | 按模块覆盖率门禁百分比下限 | argparse default | C | — | 工程门禁阈值：覆盖率 80% 是用户硬约束（台账 1.8），不是运行时配置 | 保持
backend/pixi.toml:159 | --min-files 200 | 200 | 归类文件数完整性下限（coverage 数据残缺兜底） | pixi task argument | C | — | 工程门禁参数（归类文件数下限） | 保持
scripts/bench_core.py:68 | MAX_RATIO | 10.0 | 微基准 median 超基线容忍倍率（--gate） | inline literal (module constant) | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_core.py:71 | _WARMUP_BATCHES | 3 | 基准预热批次数 | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_core.py:74 | _SAMPLES | 15 | 每用例采样次数 | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_core.py:77 | _TARGET_BATCH_NS | 1_000_000 | 单批目标耗时纳秒（批量自校准） | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_core.py:80 | _MAX_LOOPS | 10_000 | 单批循环次数封顶（自校准上限） | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_scale.py:107 | MAX_RATIO | 3.0 | 规模基准 median 超基线容忍倍率 | inline literal (module constant) | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_scale.py:110 | _WARMUP | 1 | 规模基准预热次数 | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_scale.py:113 | _SAMPLES | 5 | 规模基准每用例采样次数 | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_scale.py:128 | _DELETE_CHUNK_ROWS | 1000 | 规模清理按 id 分块删除块大小 | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_scale.py:131 | _SQLITE_TIMEOUT_SECONDS | 30.0 | SQLite 连接超时秒 | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_scale.py:144 | _MEMORY_COUNTS | {1k:1000, 10k:10000, 50k:50000, 100k:100000} | 规模基准数据集规模档位 | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/bench_scale.py:751 | httpx.AsyncClient(timeout=30.0) | 30.0 | 基准 embed/llm HTTP 客户端超时秒 | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/api_smoke.py:75 | MAX_RATIO | 10.0 | API 冒烟 p95 超基线容忍倍率（--gate） | inline literal (module constant) | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/api_smoke.py:78 | _WARMUP | 3 | 每端点预热请求数 | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/api_smoke.py:81 | _SAMPLES | 20 | 每端点取样请求数 | inline literal | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/probe_voice_streaming.py:48 | _PROBE_SAMPLE_RATE_HZ | 16000 | 流式语音探针合成音采样率 | inline literal (Final) | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/probe_voice_streaming.py:49 | _PROBE_FRAME_MS | 100 | 探针帧时长毫秒 | inline literal (Final) | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/probe_voice_streaming.py:50 | _PROBE_TONE_HZ | 440.0 | 探针测试音频率 Hz | inline literal (Final) | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/probe_voice_streaming.py:235 | --timeout default | 10.0 | 探针整体超时秒 | argparse default | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/prose_pin_check.py:62 | _MIN_LITERAL_CHARS | 8 | prose-pin 数字/字面量提取最短字符数 | inline literal (module constant) | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
scripts/.surface_allowlist.json:3 | max_entries | 42 | HTTP wire 模型导出豁免清单规模棘轮上限 | baseline JSON (--update 重建) | C | — | 工程门禁/基准脚本常量（开发工具面，非运行时配置） | 保持
```

### TREE 8: pixi.toml task-level limits (8 rows)（8 行）

```
backend/pixi.toml:107 | tests-all --maxprocesses=8 | 8 | pytest-xdist 并行 worker 数封顶（-n auto 取 CPU 数） | pixi task argument | C | — | 工程门禁参数（xdist 并行封顶，机器形态相关） | 保持
backend/pixi.toml:159 | coverage-gates --enforce --profile backend --min-files 200 (阈值 80) + --maxprocesses=8 | 80 / 200 / 8 | 后端按模块覆盖率门禁阈值 + 文件数下限 + 并行 worker 封顶 | pixi task arguments | C | — | 工程门禁参数（覆盖率阈值 80 = 硬约束 1.8；文件数下限；并行封顶） | 保持
frontend/pixi.toml:47 | coverage (npm run test:coverage) | ≥80% perFile | 前端逐文件覆盖率门禁（阈值源 vitest.config.ts） | pixi task → vitest config | C | — | 工程门禁阈值（覆盖率 ≥80% = 硬约束 1.8） | 保持
frontend/pixi.toml:39 | bundle-check | ≤1MB / ≥3 chunks（常量在 frontend/scripts/check_bundle_budget.mjs） | 前端构建体积门禁 | pixi task → mjs 常量 | C | — | 工程门禁阈值（体积预算，常量在 check_bundle_budget.mjs:16-17） | 保持
docker/tool-sandbox-agent/pixi.toml:73 | tests-unit --cov-fail-under=80 | 80 | 沙盒树单元测试覆盖率下限 | pixi task argument | C | — | 工程门禁阈值（覆盖率 ≥80% = 硬约束 1.8） | 保持
docker/tool-sandbox-agent/pixi.toml:80 | coverage-gates --enforce --profile tool-sandbox | 80 | 沙盒树按模块覆盖率门禁阈值 | pixi task argument | C | — | 工程门禁阈值（覆盖率 ≥80% = 硬约束 1.8） | 保持
docker/browser-sidecar/pixi.toml:81 | coverage-gates (阈值 80, browser-sidecar 剖面) | 80 | sidecar 树按模块覆盖率门禁阈值 | pixi task argument | C | — | 工程门禁阈值（覆盖率 ≥80% = 硬约束 1.8） | 保持
docker/wechat-gui/pixi.toml:77 | tests-unit --cov-fail-under=80 | 80 | GUI 微信树单元测试覆盖率下限 | pixi task argument | C | — | 工程门禁阈值（覆盖率 ≥80% = 硬约束 1.8） | 保持
```

## Q2. 派生模块的设计

### Q2.1 公式放在哪里

- 纯函数模块 `backend/src/packages/harness/llm/limits.py`：输入模型条目（`LlmModelEntry`）、角色、本次请求参数，输出一个 Model Class（如 `ContextBudgetModel`：`request_max_tokens` / `input_budget_tokens` / `context_budget_tokens` / 各派生上限）。零 I/O、零全局状态，可被 chat / duty / memory(dream) 三个调用域共用。
- token 估算函数的归属：现有一个估算器 `estimate_text_tokens`（`chat/world_book.py:114-131`：CJK 1 token/字，其余 ceil(字符数/4)）。它今天在 chat 域，而 llm 域不能反向依赖 chat（chat → llm 是现有方向，`chat/service.py:368` 从 world_book 导入它）。建议把它**移到** `core/`（例如 `core/text_tokens.py`，纯标准库），`world_book.py` 与 `llm/limits.py` 都从 core 导入；不要留 re-export（台账硬约束 15.1 禁止 shim/re-export），`world_book.py:83` 的 `__all__` 同步删项、调用点改导入。
- 已有的两处「已派生」要并进同一模块口径：base64 长度帽 `4×ceil(n/3)`（`voice/realtime_models.py:98`、`voiceprint_models.py:74`、`sticker_models.py:60`）与预算翻页上限（`usage/budget_limits.py:26-30`）。

### Q2.2 在请求链的哪一点解析

记号：`C = max_context_length`，`I = max_input_tokens`，`O = max_output_tokens`，`m = 本次请求的 max_tokens`，`T(x) = estimate_text_tokens(x)`。

| 编号 | 派生量 | 公式 | 来源参数 | 取整 / 下限保护 |
|---|---|---|---|---|
| A-1 | 请求 `max_tokens` | `m = params.max_tokens ?? default_params.max_tokens ?? O`，再 `m = min(m, O)` | `O`、`default_params.max_tokens` | 整数 token，≥1 |
| A-2 | 输入预算 | `input_budget = min(I, C − m)` | `I`、`C`、`m` | 校验 R2/R3 保证恒 > 0 |
| A-3 | 上下文预算（历史 + 工具结果） | `context_budget = input_budget − fixed − reserve`；`fixed = T(system_prompt) + T(工具 schema JSON) + T(历史后指令) + 8 × 消息条数`；`reserve = ceil(0.05 × input_budget)` | A-2 与本次组装的实测文本 | 向下取整；**下限** `max(context_budget, T(当前回合))`——至少保得住当前这一条，触发即记 warning「上下文预算不足」 |
| A-4 | 有效历史窗口 | 从最新回合向前累加 `T(turn)`，累加值 ≤ `context_budget` 为止；条数再取 `min(·, CHAT_MAX_HISTORY_TURNS)` | A-3、B086 | 至少 1 条；回放路径（`service.py:1260-1272`）用同一有效窗口 |
| A-5 | 工具循环上下文守卫 | 每步重发前若 `T(loop_messages) > input_budget − m`：先截 `tool_tail` 最旧的工具结果到 `floor(0.1 × context_budget)` token 对应字符数，仍超则丢最旧整条 | A-2、A-3 | 不回溯截断已落库的历史回合 |
| A-6 | 梦境候选上限 | `effective = min(DREAM_MAX_CANDIDATES, floor((I_dream − fixed_dream) / T("字" × DREAM_EVENT_TEXT_MAX_CHARS)))`；`DREAM_DIARY_MAX_EPISODES`、`DREAM_MERGE_TOPIC_LIMIT` 各取同类式 | dream 条目的 `I`、B128、B136 | 下限 1 |
| A-7 | base64 长度帽（已有） | `4 × ceil(bytes / 3)` | 字节帽 | 向上取整；B353 / B370 的 `bytes` 须改取**生效配置值** |
| A-8 | 预算翻页上限（已有，建议反转） | `ceil(USAGE_DAILY_BUDGET_MAX / BUDGET_COUNT_PAGE_LIMIT)` | B384（配置）、B382 | 向上取整 |

解析点：**按角色解析到条目之后、compose 之前**。理由是 compose（`chat/service.py:734` `compose_for_generation` → `:620` `compose_messages`）发生在网关调用之前，而真正承接请求的条目要经过条件路由（`route_policies`：时段 / 亲密等级命中时改由目标条目承接）才确定——所以不能在 compose 里自己挑条目。做法：网关暴露一个纯查询 `resolve_limits(role, persona_id, intimacy_level, …)`，走与 `chat_by_role` 相同的策略解析但不发请求，返回 `ContextBudgetModel`；chat 服务拿到后再 compose，并把它传进 `compose_messages`。网关侧在发送前仍按 A-1 设定 `max_tokens` 并做一次 `T(prompt) + m ≤ C` 的终检（超限 fail loud，不静默截断——截断只在 compose 做）。dream 与 duty 各自在组装 prompt 前用同一查询。

### Q2.3 条目字段的校验规则（装配期 fail loud → `CONFIG_INVALID`）

- R1 三个字段必填、整数、≥1：`max_context_length`、`max_input_tokens`、`max_output_tokens`。
- R2 `max_input_tokens + max_output_tokens ≤ max_context_length`（OpenAI 兼容端点的约束是「提示 + 补全 ≤ 上下文」）。
- R3 `default_params.max_tokens` 设了就必须 `≤ max_output_tokens`（能力上限 vs 单次请求取值；缺省回落到 `max_output_tokens`）。
- R4 派生一致性（随 A 类落地）：chat 条目的 `I` 必须 > 五个注入块字符帽按 `T` 估成的 token 之和（CJK 最坏 1 token/字，现缺省合计 9100）+ 固定模板估计，否则 `CONFIG_INVALID`「注入块预算之和超过最大输入」。
- 另有一处需用户决定：只承接 `embed` 角色的条目没有「输出 token」（输出是向量）——`max_output_tokens` 对它是 0 还是仍要求 ≥1，需用户定（建议允许 0 并写进文档）。

### Q2.4 存量 config.yaml 的迁移（三案）

- 甲 fail-loud + 一次性补录向导（建议）：加载器对缺字段的条目逐条报 `CONFIG_INVALID` 并列出条目名；`pixi run setup` 检测到缺字段时进入补录流程，逐条目询问三个数，附查证方法（vLLM 启动参数 `--max-model-len`、模型卡的 context length、`GET /v1/models` 的 `max_model_len`），写回 config.yaml 并留 `.bak`。向导可在端点提供 `max_model_len` 时预填、由用户确认。
- 乙 自动补全：启动时向端点查询并回填三个数。零手工；但非 vLLM 端点不带该字段，且「自动猜出来的能力字段」与「必须项」的本意相悖。
- 丙 宽限期回落：缺字段时用内置保守缺省并告警。静默降级，与用户原话「如果没有是违规」冲突，不推荐。

T39 的登记面（模型条目是 config.yaml 数据，不是 env 键，六登记面里只占一部分）：`LlmModelEntry`（`config/model_entry.py:69-101`）与 `parse_model_entry`（`:148-217`）、注册表 / 管理 API 的 DTO（`app/api/models.py`）、管理台表单（`frontend/src/pages/models/modelsFormModel.ts`）、配置向导（`config/wizard.py`）、示例模板（`LlmConfig.default_models()`，`config/models.py:1792`）、模块文档。

### Q2.5 现存上限之间的一致性核对（各块预算之和 vs 最大输入）

组装顺序（`chat/service.py:631-660`）与各块现状：

| 块 | 帽 | 出处 | 最坏占用的字符 |
|---|---|---|---|
| 会话章程 / 宪章 / 角色契约 / 输出协议 | 固定模板，无参数 | `chat/prompts.py:380-398, 516` | 定值（未逐字统计） |
| 世界书（before / after） | 非 constant 条目受书级 `token_budget`；**constant 条目不占预算**；`token_budget` 缺省 None = 不限 | `chara_card.py:207-208`、`world_book.py:334-357` | **无上界** |
| 人格正典 | `card.system_prompt` 或 description / personality / scenario，**均无长度帽** | `chara_card.py:253-260`、`prompts.py:475-497` | **无上界** |
| 心情状态 | 一行摘要 | `prompts.py:526` | 小 |
| 长期指令 | 2000 字符 / 20 条 | `prompts.py:201-204, 564-569` | 2000 |
| 人物事实 | 1500 字符 / 12 条 | `facts_models.py:63-66`、`facts.py:500-540` | 1500 |
| 核心记忆 | 2400 字符 | `core_memory_models.py:62`、`prompts.py:601-646` | 2400 |
| 关系进展 | 1200 字符 | `relationship_models.py:111`、`prompts.py:649-715` | 1200 |
| 相关技能 | 2000 字符 / 2 条 | `skills_models.py:92-95`、`prompts.py:718-760` | 2000 |
| 历史回合 | 64 条 × 每条 2000 字符（含注入定界包裹的额外两行） | `chat_models.py:92-93, 120-126` | **128000** |
| 历史后指令 | 卡片字段，无帽 | `chara_card.py:260`、`prompts.py:763-776` | **无上界** |
| 工具 schema 与工具结果 | schema 全量计入；单次结果缺省 8000（上限 100000）与 262144（上限 1048576）字符 | `tools/browser_models.py:430-431, 511-515` | 一步即可超过多数模型的输入预算 |

核对结论：

1. **今天无法核对**：仓库里没有「最大输入」这个数（`git log --all -S` 五个名字 0 个提交），`estimated_system_tokens`（`service.py:712`）只是观测字段（`chat_models.py:161`），没有任何代码拿它做判断。五个有帽的块之和是 9100 字符（CJK 文本按估算器即 9100 token；纯英文约 2275 token），而历史窗口最坏 128000 字符——总量可以超过任何模型的上下文，今天的行为是端点返回 400。
2. 各帽之间**没有**「之和 ≤ 输入」的约束，只有下面这些由相等值或包含关系带来的隐含约束（都是写死的成对数字，没有校验）：
   - `DIRECTIVES_MAX_ENTRIES`（`prompts.py:201`）= `MAX_ACTIVE_DIRECTIVES`（`directives.py:61`）= 20：注入条数帽等于存储上限，现行指令理论上全能注入；但单条可存 500 字符 × 20 = 10000，而块帽 2000 → 至多装得下 4 条满长指令。
   - `CORE_MEMORY_COMPOSE_MAX_CHARS` 2400 vs `CORE_MEMORY_CONTENT_MAX_LENGTH` 2000 × 4 块（`core_memory_models.py:59, 62`；块键四种 `:74-86`）：首块写满时，第二块连标题在内只剩不到 400 字符，后两块进不了 prompt。
   - `FACT_COMPOSE_MAX_CHARS` 1500 vs `FACT_CONTENT_MAX_LENGTH` 1000 × 12 条：满长事实只装得下 1.5 条。
   - `SKILL_COMPOSE_MAX_CHARS` 2000 vs `SKILL_CONTENT_MAX_LENGTH` 8000：单条技能最多注入 25%。
   - 关系块：5 条 × 80 字符 + 边界 ≤ 3 行 < 1200，块帽起决定作用（一致）。
   - `STREAM_GATE_MAX_CHARS` 120 < 合规规则 `max_chars` 300（`compliance_models.py:192-216`）：首段门的缓冲文本落在规则可见范围内。
   - 入站：`max_turn_chars` 2000 < `TG_MESSAGE_MAX_CHARS` 4096——4000 字的 Telegram 消息进会话时被截到 2000（`chat_models.py:120`）。
   - TTS：`TTS_TEXT_MAX_CHARS` 500 是拒绝界（`voice_models.py:65, 84`），而回复长度今天不设限、CLI 把整条回复送合成（`chat/cli.py:218`）→ 超过 500 字的回复在 CLI 语音面恒失败（best-effort 提示）。实时语音按句（≤80 字）合成，不受影响。
   - 日预算：`DAILY_BUDGET_MAX = 200 × 50`（`usage/budget_limits.py:26-30`）有三份同值副本（`search/search_service.py:94, 97`、`app/api/search.py:61, 64`）；`WebSearchSettings.daily_budget_*` 只有 `ge=1`（`models.py:1572-1575`），没有 `le=DAILY_BUDGET_MAX`——LLM / TTS / ASR / 声纹四处都有。
   - 停机：调度器排水 5 秒（`scheduler.py:197`，构造缺省）+ tick 1 秒 ≤ 应用层等待 10 秒（`main.py:262, 1611`）；通道停机等待 5 秒（`main.py:260, 1309`）必须大于 runner 内部收尾上限（T30-A 的 3 秒）加关连接余量。详见 Q4 的 T30-A 口径。
   - 实时语音：前端采样率固定 16000（`frontend/src/lib/realtimeAudio.ts:19`），后端 `REALTIME_VOICE_SAMPLE_RATE_HZ` 却可配到 8000-48000；握手缓冲 50 帧 = 5 秒 @100ms 帧（`realtime_session.py:158-160`），依赖前端 `FRAME_DURATION_MS = 100`。
   - 上传：声纹 / 表情包的 base64 长度帽在导入期按**代码缺省**推导（`voiceprint_models.py:74`、`sticker_models.py:60`），字节帽却是 env——env 调大后 DTO 仍按旧长度拒绝（`:253`、`:148`）；表情包描述 DTO 写死 500（`sticker_models.py:158`）而 `STICKER_DESCRIPTION_MAX_LENGTH` 是 env；标签过滤参数写死 24（`app/api/stickers.py:60`）而 `STICKER_TAG_MAX_LENGTH` 是 env。
   - 超时：`POOLS_LLM_REQUEST_TIMEOUT_SECONDS` 120 秒 vs `max_output_tokens`——长回复是否超时取决于端点生成速度，今天没有数据可校验。
   - 本地模型：compose 里视觉 / 嵌入服务的 `-c 8192`（`docker/docker-compose.yml:171, 190`）就是它们的上下文总长——T39 落地后应与 look_at / embed 条目的 `max_context_length` 相等。
   - 截图：sidecar 截图帽 6 MiB（`browser.py:196`）< look_at 图像帽 10 MiB（`mm_models.py:60`），一致。

## Q3. 字符与 token

- 仓库的既有约定（`world_book.py:114-131`，文档 `docs/backend/chat.md` 的 token 预算一节）：CJK 字符 1 token/字，其余字符 4 字符 ≈ 1 token（向上取整）。
- 分语言的经验换算（**经验值，未在本部署的 tokenizer 上实测**）：中文，面向中文优化的 tokenizer（Qwen / GLM / DeepSeek 一类）约 1 token 对 1–1.5 个汉字，即 0.7–1.0 token/字，标点另计；英文约 4 字符/token（约 0.75 词/token）；中英混排加 emoji 时按「汉字数 + emoji 数×(1–3) + 其余字符数/4」估。
- 预算算术用哪种比例：**没有文本在手时按 CJK 1 token/字做最坏估计**（对拉丁文本是高估，方向安全）；有文本在手时逐段调用现有估算器，不用一个混合比例。
- 落地单位：**派生量一律以 token 为准**（模型条目三个字段就是 token），字符只出现在既有各块帽子所在的边界——做法是「在 token 域比较」：把每块文本估成 token 再与预算比较，而不是把预算 token 除以某个比例换成字符帽。唯一需要「token → 字符」反推的地方是 A-5 截断工具结果，按 CJK 等字符数取（高估方向）。
- 已知误差来源：估算器不是 tokenizer；聊天模板的角色标记与定界（每条消息约 4–10 token）和工具调用包裹不计入——A-3 用每条消息 8 token 的定额和 5% 的预留兜住。若将来要精确计数，需给条目配 tokenizer（新依赖），本审计不建议现在做。

## Q4. 分片建议（依赖顺序）

| 片 | 范围（一句话） | 主要风险 | 默认行为 |
|---|---|---|---|
| S0 = T39 | 模型条目补三个必填字段 + 校验 R1–R3 + 注册表 / 管理台表单 / 向导 / 示例模板 + 迁移（甲案） | 存量 config.yaml 缺字段即拒启——向导补录流程必须与字段同一片落地 | 不变（只加字段） |
| S1 | `llm/limits.py` 落 A-1…A-6（估算器移到 core）+ R4 + 声纹 / 表情包 base64 帽改按生效配置推导 | **会改默认行为**（见下）；估算偏差导致过早裁剪或仍然溢出——靠预留、触发裁剪时的 warning 日志和测试兜 | 变（两处） |
| S2 | 注入块帽转配置：`ChatSettings`（14 键）、`PersonaSettings`（5 键）、`DreamSettings`（11 键）、`MemorySettings`（1 键）、合规首段门与重试基线（2 键） | 双源清除：回放路径 `service.py:1260` 读的是 `model_fields` 缺省，要改读配置；文档同步 | 不变（只搬常量） |
| S3 | 停机路径：T30-A（见下）→ `ServerConfig` 三个停机键 + `SCHEDULER_DRAIN_TIMEOUT_SECONDS` + 跨字段校验 | runner 生命周期语义；校验器不得拒绝现有部署（缺省彼此自洽） | T30-A 是已拍板的修复；其余不变 |
| S4 | 通道与重试：`ChannelCommonSettings`（6 键）、各通道体帽 / 超时 / 延迟夹取（QQ 1、短信 2、WhatsApp 2、抖音 2、Telegram 2、GUI 微信 1）、`LLM_RETRY_*`（3 键）、提醒（3 键）、意图 / 节律 / 心流（5 键）、`USAGE_DAILY_BUDGET_MAX`（1 键，并给搜索预算补 `le`）、look_at（2 键）、语音 4、SeekDB 1、配置备份 1 | 机械量大：每个键四处手改（字段、`conftest.py` 硬覆盖、`main.py` 接线、模块文档），每个新节多一行 `_ENV_SECTIONS` 登记；示例模板与 `config.md` 分节表由生成器产出 | 不变（只搬常量） |
| S5 | 沙盒树（按口径 2 的裁定，建议甲案 9 个键） | 三棵树各自独立测试面；compose 透传；wire 镜像行不动（漂移门 `sandbox-drift` 把守） | 不变 |
| S6 | 清理：预算分页常量三份副本收敛到 `usage/budget_limits` 单一真源；`_BODY_SNIPPET_LIMIT` 同类约 25 处可选去重；死代码裁定落地；文档 | 低 | 不变 |
| S7 = T11 | 延迟重发的预算键随任务书落地 | 见下 | — |

**会改变运行时默认行为的只有 S1，且只有两处**：① 请求体默认带上 `max_tokens`（今天缺省 None = 端点默认）——这是让 `max_output_tokens` 真正生效的必要代价；② 上下文溢出时从「端点 400」变成「按预算裁剪最旧回合 / 工具结果」。其余各片都是「常量搬进配置、缺省等于现值」，行为逐字节不变。

T11 的重发预算：按预算的量纲定类——按「次数 / 延迟上限」计的是 B（如 `LLM_RETRY_ATTEMPTS`、`TELEGRAM_RETRY_AFTER_MIN/MAX_SECONDS`、`REMINDER_DELIVERY_FAILURE_LIMIT` 这一族），与模型能力无关；只有当延迟重发要把多条被扣住的消息合并成一次生成、且预算按「合并输入的 token」计时，才是 A（取上下文预算的一个份额）。建议任务书把 T11 的预算定义成次数 + 时间（B）。

### T30-A 要遵循的口径（单列）

用户已拍板方案 A：「停机改为三步：停止接单 → 连接与收帧循环保留到 worker 收尾完成（上限 3 秒）→ 关连接」，并入 WhatsApp / QQ（「在途的那一条有界做完（同一上限），队列中未开始的照旧丢弃并计数」；台账 §4 与债项 T30）。

| 数值 | 现状出处 | 类别 | 键名与归属（缺省） | 说明 |
|---|---|---|---|---|
| worker 收尾等待上限 3 秒（新） | 尚无 | **B** | `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`（`ServerConfig`，env 前缀 `SERVER_`）缺省 3.0 | 不是模型能力的函数，不能派生；新行为的新上限，按原则直接以配置键落地。三个 runner（企微 / QQ / WhatsApp）共用同一个键——台账写的是「同一上限」。放 `ServerConfig` 的理由：runner 在 `_startup_channels(app, settings)` 里构造（`main.py:655-661` 读各通道分节），可经构造参数 `worker_drain_timeout_seconds` 注入，形态同 `reply_window_seconds`（`wecom_runner.py:192`） |
| 通道 runner 停机等待 5 秒 | `app/main.py:260`，用于 `:1309` | B | `SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS`（`ServerConfig`）缺省 5.0 | 七个 runner **串行**等待（`main.py:1279-1291`），最坏 7×5 秒。约束：收尾上限 + 关连接握手余量 < 本值（3 + 余量 < 5） |
| 调度器停机等待 10 秒 | `app/main.py:262`，用于 `:1611` | B | `SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS`（`ServerConfig`）缺省 10.0 | 约束：≥ tick + 排水 |
| 调度器排水 5 秒 | `scheduler.py:197`（构造缺省；`main.py:1412` 未传） | B | `SCHEDULER_DRAIN_TIMEOUT_SECONDS`（`SchedulerSettings`）缺省 5.0 | 盘点漏列（Q5 M01） |
| 全局后台任务 drain 10 秒 | `app/main.py:265`，用于 `:393` | B | `SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS`（`ServerConfig`）缺省 10.0 | — |
| `BackgroundTaskManager.shutdown` 缺省 30 秒 | `core/background_tasks.py:56`，用于 `:150` | B | 随上一行落地后 `shutdown(timeout)` 改必填 | 双源：注释说「运行时应由 app 层从 config 读取」，app 层实际传的是写死的 10 秒 |
| 入站队列 64 / worker 数 2 | `wecom_runner.py:115, 117`；`qq_runner.py:56, 58`；`whatsapp_runner.py:54, 56` | B | `CHANNEL_INBOUND_QUEUE_SIZE` / `CHANNEL_INBOUND_WORKER_COUNT`（`ChannelCommonSettings`） | 「在途」= 最多 2 条。收尾上限能否真救回在途回复取决于生成延迟（见下） |
| 去重环 1024 / 观测间隔 60 秒 / 重定向 3 跳 | `wecom_runner.py:112, 119, 123` 及同族 | B | `CHANNEL_DEDUP_WINDOW_SIZE` / `CHANNEL_STATS_INTERVAL_MS` / `CHANNEL_MEDIA_MAX_REDIRECTS` | 与收尾无耦合 |
| 企微客户端超时（15 / 30 / 10 / 10 / 1–60 秒） | `wecom_client.py:201-206`（构造缺省） | B（已满足） | 已是 env `WECOM_*` | 镜像；方案 A 第二步保留连接期间心跳照常。心跳间隔 30 秒、应答超时 10 秒都大于 3 秒的收尾窗，窗内一般不会到期——除非停机时恰有心跳在途且已等待超过 7 秒 |
| 短信转发 `_shutdown_workers` | `sms_forwarder/sms_runner.py:190-193` | 不在 T30-A 范围 | — | 台账：「短信转发只进不出，不做」 |

给任务书的三点：

1. **T30-A 的最小配置面**：只新增 `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`（缺省 3.0）一处，并在装配期加一条跨值校验「收尾上限 < 通道停机等待」（后者此片仍是常量 5 秒）。其余停机数值留到 S3 一次转配置，避免同一节两次过六登记面。
2. **3 秒这个数的含义要写进任务书**：在途回复要完成的是整次生成加发送。按部署机（RTX 3080-Laptop）上一两百 token 的回复估算，生成常在数秒量级（**未实测**）——上限 3 秒时，多数在途回复仍会在收尾等待内被取消，只是不再有误报。它必须可配置正是为此；验收时应用真实 `ChannelRouter` 证明「快速回复能送达、慢回复在上限处被取消且计数」。
3. **行为定性**：T30-A 本身是已拍板的修复（生命周期语义变）；新键缺省等于拍板的 3 秒，不改动任何既有缺省。

## Q5. 误列与遗漏

### Q5.1 盘点里不该算上限的行（38 行，裁决表标「误列」，类别记 C）

- 默认值：B013、B139、B150、B163、B177、B214、B282、O027、O122。
- 阈值 / 刻度（判定规则的组成部分）：B125、B134、B135、B138、B140、B141、B162、B176、B182–B184、B190、B260。
- 下界（最小长度 / 最短时长）：B079、B157、B220、B356、B358–B360、B395。
- 节奏常量（间隔 / 粒度，不是上限）：B316、B320、O117、O142、O145、O147、O148。
- 未启用的界：B325（`_MAX_FRAME_BYTES = None`）。
- 盘点口径的两处偏差：① 把构造级旋钮标成「config field」——`DreamJobConfig`（`dreaming.py:769` 恒取缺省）与 `LifecycleConfig`（`memory/service.py:197, 277` 恒取缺省；`lifecycle.py:69` 自述「无 env 键」）在生产里运维改不了；② `TTS_TEXT_MAX_CHARS` 记成「截断」，实为拒绝界（`voice_models.py:65, 84`）。

### Q5.2 盘点漏掉的上限（抽查 `chat/`、`llm/`、`channels/`、`voice/`、`memory/` 五个包与 `app/main.py`，另扫 core / persona / tools）

| 编号 | 位置 | 值 | 类别 | 键 / 说明 | 动作 |
|---|---|---|---|---|---|
| M01 | `scheduler.py:197` `drain_timeout_seconds` | 5.0 秒 | B | `SCHEDULER_DRAIN_TIMEOUT_SECONDS`（`SchedulerSettings`）；盘点称 scheduler.py「无数值上限」 | 整改 |
| M02 | T30-A 的 worker 收尾上限 | 3 秒 | B | `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`（`ServerConfig`） | 整改（随 T30-A） |
| M03 | `llm/gateway.py:180-182` 重试构造缺省 | 3 / 0.5 / 30.0 | B | 同 B007–B009；这里是生产实际生效点（`main.py:305` 未传） | 整改 |
| M04 | `pools/llm_pool.py:94` `fail_max` | 5 | B | `POOLS_CB_FAIL_MAX` 的镜像 | 已满足 |
| M05 | 构造缺省镜像一批：`wecom_client.py:201-206`、`qq_client.py:95`、`tg_client.py:180, 263`、`douyin_runner.py:152-155`、`wechat_gui_client.py:93`、`wechat_gui_runner.py:89-92`、`whatsapp_runner.py:70`、`tools/browser.py:119`、`tools/sandbox.py:100`、`search/bocha_client.py:97`、`search/zhipu_client.py:102` | 同各自 env 缺省 | B | env 缺省的镜像（双源） | 已满足 |
| M06 | `persona/chara_card.py:114-152` 世界书条目校验界（`insertion_order` 0-9999、`depth` 0-20、`cooldown_turns` 0-50、`include_group` ≤64）；`CharaBookModel.scan_depth / token_budget`（`:207-208`，None = 不限） | — | C（卡片数据契约） | 风险：`token_budget` 缺省不限、constant 条目不占预算（`world_book.py:337-340`）→ 世界书是无帽的 system 输入 | 保持 |
| M07 | `persona/chara_card.py:253-260` 卡片正文字段无长度帽（只有 `name` ≤128） | 无上限 | — | 不是写死的上限，而是缺上限：全部直接进 system 提示（`prompts.py:475-497, 763-776`）；由 A-3 的固定段估计兜底 | 由 A 覆盖 |
| M08 | `tools/sandbox_models.py:395-451` B 站工具参数镜像（keyword ≤64、page 1-5、`page_size` Literal、评论 page 1-50、page_size 10-20、`max_length=12` 三处） | — | C | 盘点只收了沙盒侧（O108–O112） | 保持 |
| M09 | 内联诊断截断：`compliance_guard.py:125` 与 `injection_guard.py:130`（`[:40]`）、`extension_tools.py:891, 922` 与 `extension_registry.py:107, 116`（`[:160]`），以及十余处 `[:200]` / `[:300]`（`qq_client.py:339`、`tg_client.py:655`、`wecom_client.py:571-582`、`asr_client.py:166`、`tts_client.py:123`、`tts_stream_client.py:301`、`voiceprint_embedding.py:171`、`look_at.py:172` 等） | 40 / 160 / 200 / 300 | C | 诊断摘要截断；连同具名常量（盘点收录 11 处：`_BODY_SNIPPET_LIMIT` / `_ERROR_TEXT_LIMIT`，300 共 10 处、500 共 1 处）同类约 25 处，可选去重 | 保持 |
| M10 | `voice/realtime_audio.py:34, 37`（32768、2）、`voice/stream_models.py:49-57`（关闭码）、`voice/voiceprint_audio.py:35-43`（WAV / PCM 常量）、`core/time_utils.py:107, 109`（展示阈值） | — | C | 单位 / 协议 / 展示阈值 | 保持 |
| M11 | `core/background_tasks.py:284` `TaskQueue(workers=4)` | 4 | B | 死代码（同 B387–B393） | 暂缓 |
| M12 | `config/wizard.py:340` `splitlines()[:10]` | 10 | C | 安装向导读取文件头 | 保持 |
| M13 | `sticker_models.py:158` DTO `description max_length=500`（而 `STICKER_DESCRIPTION_MAX_LENGTH` 是 env） | 500 | C + 缺口 | 镜像没跟配置走，与 B353 / B370 同类 | 保持（建议随 B370 一并改按生效值） |
| M14 | `app/api/voiceprints.py:97` 等 `sender_id max_length=128`、`intimate_models.py:78, 83`（512 / 256）、`voiceprint_models.py:296`（64）、`persona/dtos.py:283`（100）`:359`（le=3） | — | C | wire 校验界 | 保持 |
| M15 | `docker/docker-compose*.yml` 未设 `stop_grace_period`（三份全文无匹配） | Docker 缺省 | — | 停机链最坏 = 调度器 10 + 通道 5×启用数 + 后台 10（秒）且通道串行；Docker 的缺省停止宽限期（10 秒，**未在本机核实**）可能先于优雅停机完成发 SIGKILL | 建议在 compose 设 `stop_grace_period`（部署侧字段） |
| M16 | `persona/trait_library.py:722` 要求示例台词 3-5 条，而 DTO 界是 8（`trait_library.py:188`） | — | C | 同一路径两个界不一致 | 保持（文档写明即可） |

### Q5.3 已核实 / 未验证

已核实（读到的文件与行）：台账 §2 全文与 §4 的 T11 / T30 / T39 拍板；`config/model_entry.py` 全文；`chat/service.py` 的组装链（`:620-715, 734-826`）、常量（`:447-457`）、回放（`:1226-1276`）、首段门（`:1744-1830`）、工具循环（`:1908-1928`）；`chat/world_book.py` 的估算器与预算装箱（`:95-131, 332-357`）；`chat/prompts.py` 的全部块渲染函数（`:380-776`）；`chat/chat_models.py:61-127`；`persona/chara_card.py:65-261`；各块帽常量的定义与消费点；`llm/client.py`、`llm/gateway.py` 的重试与超时接线；`app/main.py` 的停机链（`:378-416, 1206-1315, 1586-1651`）与装配（`:305-311, 1412`）；三个 runner 的 `run` / `_shutdown_workers`（`wecom_runner.py:283-320`、`qq_runner.py:169-203`、`whatsapp_runner.py:196-232`）；`core/background_tasks.py` 全文；`scheduler.py:182-218`；配置登记面（`scripts/generate_examples_env.py:66`、`backend/src/conftest.py` 的硬覆盖段）；595 行逐行按名重定位（值未变；行号漂移已在表内注明）。

未验证：主模型的真实上下文长度与 tokenizer（`config.yaml` 不入库，仓库里没有）；中文 / 英文的实际 token 比例；`LLM_TOP_LOGPROBS` 的 20 是否为端点协议上限；`TTS_TEXT_MAX_CHARS` 500 是否为 TTS 服务端硬限；B 站评论 1000 字是否为平台限制；部署机的生成速度；Docker 缺省停止宽限期在本机的取值；uvicorn 的 graceful shutdown 超时配置（全文检索 `timeout-graceful-shutdown` 无匹配）；沙盒三棵树现有的 env 读取面（只确认 `BROWSER_SIDECAR_NAV_TIMEOUT_SECONDS` 与 `WECHAT_GUI_HOST_FLOAT_TIMEOUT` 两处）。


## 计数（脚本生成）

| 盘点 | A | B | C | 整改 | 已满足 | 保持 | 误列 | 暂缓 | 未裁决 |
|---|---|---|---|---|---|---|---|---|---|
| 盘点一 | 7 | 245 | 161 | 96 | 148 | 131 | 31 | 7 | 0 |
| 盘点二 | 1 | 53 | 128 | 35 | 19 | 121 | 7 | 0 | 0 |
| 合计 | 8 | 298 | 289 | 131 | 167 | 252 | 38 | 7 | 0 |
