# config — 配置域

`backend/src/packages/harness/config/` 承载全工程配置：env 面 Settings（server / database / log / pools / llm / voice / voiceprint / sticker / search / rhythm / flow / group_persona 等分节）、config.yaml 结构化面（模型注册表 / 角色绑定 / 多模态回退链 / 搜索 provider 注册表）、extensions_config.json 工具清单、运行时加载器（含热重载地基）、配置节管理基座（原子持久化 / 热重建 / 回滚共享机械）、模型解析器、wire 构建器与交互式配置向导。

## 模块一览

| 模块 | 职责 | 关键导出 |
|---|---|---|
| `models.py` | 配置树 Model Classes（env 面五分节 + Settings 聚合器 + LlmConfig / MultimodalFallbackConfig / SearchConfig / ExtensionsConfig） | `Settings` / `settings` / `LlmConfig` / `SearchConfig` |
| `settings.py` | 全局单例访问面 + 隔离构造助手 | `settings` / `build_isolated_settings` |
| `loader.py` | config.yaml + extensions_config.json 运行时加载（分层加载 + 重载回调） | `load_all_config` / `register_reload_callback` |
| `section_admin.py` | 配置节管理基座（写锁串行化 / 原子持久化 + 备份轮换 / 热重建 + 失败回滚——节无关共享机械） | `ConfigSectionAdmin` |
| `registry_admin.py` | LLM 注册表管理服务（基座的 llm 段子类：条目 CRUD + 角色绑定守卫 + 脱敏读取） | `RegistryAdminService` |
| `registry_admin_dtos.py` | 注册表管理传输契约（创建 / 更新 / 脱敏 / 状态 / 角色绑定行 DTO） | `ModelEntryCreateDTO` / `RegistryStateDTO` |
| `search_registry.py` | 搜索 provider 注册表管理服务（基座的 search 段子类：provider CRUD + 唯一 provider 守卫 + 脱敏 + 运行时真源三件套） | `SearchRegistryAdminService` / `runtime_search_config` / `load_search_config` |
| `model_entry.py` | 模型注册表条目 + 角色枚举 + 密钥解析 | `LlmModelEntry` / `ModelRole` / `parse_model_entry` / `resolve_api_key` |
| `model_resolver.py` | 角色 → 条目解析器（热重建安全） | `ModelResolver` / `get_model_resolver` |
| `llm_wire.py` | 条目 → 网关 wire 配置（密钥解析收口） | `build_llm_wire_config` |
| `multimodal_fallback_loader.py` | look_at 非多模态时的回退链裁决 | `resolve_multimodal_chain` |
| `wizard.py`（facade）+ `wizard_ui/_fields/_parsers/_generators/_dtos/_limits` | 交互式配置向导七件套（`wizard_limits` 承载模型条目能力字段回填） | `run_wizard` / `main` / `back_fill_model_limits` |

依赖方向：config → core（合法）；core 不 import config（依赖边界，`LogConfig.to_core_config()` 完成映射接线）。

## 分层加载链（顺序）

```
代码默认值（Field default）
    ↓ 覆盖
.env 文件（pydantic-settings：各分节 env_prefix 读取）
    ↓ 覆盖
进程环境变量（pydantic-settings 语义：env 优先于 .env 文件）
    ↓ 互补（不重叠）
config.yaml / extensions_config.json（结构化面：llm 模型注册表 /
角色绑定 / 多模态回退链 / 工具清单——经 loader 运行时加载）
```

env 面与 yaml 面职责分离：基础设施参数（连接 / 端点 / 池）走 env；多端点结构化配置（模型注册表）走 config.yaml。文件缺失为合法状态（首次部署 / 测试 scratch CWD——保持默认值）；文件存在但解析失败为 `CONFIG_INVALID` fail loud。YAML 语法错误按其位置与解析器的问题上报，绝不携带出错行的内容，也绝不携带解析器从文件中读出的名字；解析器抛出的其余异常一律只以其类名上报——消息、`details.reason` 与启动 traceback 三处一致，且解析器抛出的任何异常都不保留为 cause。

## env 面分节（.env.example 由 `pixi run gen-examples` 自动生成）

<!-- generated:env-sections -->
<!-- 本块由 `cd backend && pixi run docs-truth` 从 `_ENV_SECTIONS` 生成；改动配置类后重新同步，勿手改本块。 -->

| 分节 | env 前缀 | 字段（默认值） |
|---|---|---|
| SERVER — Web 服务配置 | `SERVER_` | `SERVER_HOST`(127.0.0.1) · `SERVER_PORT`(8000) · `SERVER_WORKERS`(1) · `SERVER_ADMIN_TOKEN_ENV`(ADMIN_AUTH_TOKEN) · `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`(3.0) · `SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS`(5.0) · `SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS`(10.0) · `SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS`(10.0) · `SERVER_CONFIG_BACKUP_KEEP`(10) |
| DATABASE — 数据库连接配置（SeekDB 权威存储（MySQL 协议，aiomysql 驱动） / SQLite 测试） | `DATABASE_` | `DATABASE_TYPE`(mysql) · `DATABASE_HOST`(127.0.0.1) · `DATABASE_PORT`(2881) · `DATABASE_NAME`(ai_agent_companion) · `DATABASE_USER`(root) · `DATABASE_PASSWORD`(空) · `DATABASE_POOL_SIZE`(10) · `DATABASE_MAX_OVERFLOW`(20) · `DATABASE_POOL_RECYCLE`(3600) · `DATABASE_POOL_PRE_PING`(true) |
| LOG — 日志配置（三 sink：console + 文本 + JSON） | `LOG_` | `LOG_LEVEL`(INFO) · `LOG_FILE`(logs/app.log) · `LOG_JSON_FILE`(logs/app.json.log) · `LOG_ROTATION`(1 day) · `LOG_RETENTION`(30 days) · `LOG_MODULE_LEVELS`(空) · `LOG_TEXT_FORMAT`(空) · `LOG_COLORIZE_CONSOLE`(true) · `LOG_DIAGNOSE_EXCEPTIONS`(false) |
| POOLS — 共享池配置（线程池 / HTTP 池 / LLM 信号量 / 熔断） | `POOLS_` | `POOLS_THREAD_POOL_SIZE`(8) · `POOLS_HTTP_MAX_CONNECTIONS`(100) · `POOLS_HTTP_MAX_KEEPALIVE_CONNECTIONS`(20) · `POOLS_HTTP_CONNECT_TIMEOUT_SECONDS`(5.0) · `POOLS_HTTP_TIMEOUT_SECONDS`(30.0) · `POOLS_LLM_SEMAPHORE_LIMIT`(5) · `POOLS_LLM_REQUEST_TIMEOUT_SECONDS`(120) · `POOLS_CB_FAIL_MAX`(5) · `POOLS_CB_RESET_TIMEOUT_SECONDS`(60) |
| LLM — 默认端点 env 面（模型注册表经 config.yaml 配置） | `LLM_` | `LLM_BASE_URL`(空) · `LLM_API_KEY`(空) · `LLM_MODEL`(空) · `LLM_MAX_CONTEXT_LENGTH`(空) · `LLM_MAX_INPUT_TOKENS`(空) · `LLM_MAX_OUTPUT_TOKENS`(空) · `LLM_TOP_LOGPROBS`(20) · `LLM_PROMPT_LOGPROBS`(20) · `LLM_DAILY_BUDGET_GLOBAL`(0) · `LLM_DAILY_BUDGET_PERSONA`(0) · `LLM_RETRY_ATTEMPTS`(3) · `LLM_RETRY_WAIT_SECONDS`(0.5) · `LLM_RETRY_AFTER_MAX_SECONDS`(30.0) |
| LLM.INTIMATE — 亲密回复独立通道（默认关闭；base_url / api_key / model 与三个能力字段 max_context_length / max_input_tokens / max_output_tokens 六项齐全且开关开启才生效） | `LLM_INTIMATE_` | `LLM_INTIMATE_ENABLED`(false) · `LLM_INTIMATE_BASE_URL`(空) · `LLM_INTIMATE_API_KEY`(空) · `LLM_INTIMATE_MODEL`(空) · `LLM_INTIMATE_TEMPERATURE`(空) · `LLM_INTIMATE_MIN_INTIMACY_LEVEL`(2) · `LLM_INTIMATE_MAX_CONTEXT_LENGTH`(空) · `LLM_INTIMATE_MAX_INPUT_TOKENS`(空) · `LLM_INTIMATE_MAX_OUTPUT_TOKENS`(空) |
| SEEKDB — 检索池配置（单栈：留空字段继承权威库；enabled=False 走 SQLite 回退） | `SEEKDB_` | `SEEKDB_ENABLED`(false) · `SEEKDB_HOST`(空) · `SEEKDB_PORT`(空) · `SEEKDB_USER`(空) · `SEEKDB_PASSWORD_ENV`(空) · `SEEKDB_DATABASE`(ai_agent_companion_search) · `SEEKDB_VECTOR_DIM`(1024) · `SEEKDB_POOL_MIN`(1) · `SEEKDB_POOL_MAX`(4) · `SEEKDB_ANALYZE_ROW_THRESHOLD`(10000) · `SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS`(60.0) |
| CHANNELS.COMMON — 通道公共容量配置（各通道按自身机制共用：去重窗 / 入站队列 / worker / 观测间隔 / 重定向跳数 / 附件字节帽） | `CHANNEL_` | `CHANNEL_DEDUP_WINDOW_SIZE`(1024) · `CHANNEL_INBOUND_QUEUE_SIZE`(64) · `CHANNEL_INBOUND_WORKER_COUNT`(2) · `CHANNEL_STATS_INTERVAL_MS`(60000) · `CHANNEL_MEDIA_MAX_REDIRECTS`(3) · `CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES`(8388608) |
| CHANNELS.TELEGRAM — Telegram 通道配置（机器人令牌经 TELEGRAM_BOT_TOKEN 间接） | `TELEGRAM_` | `TELEGRAM_ENABLED`(false) · `TELEGRAM_BOT_TOKEN_ENV`(TELEGRAM_BOT_TOKEN) · `TELEGRAM_API_BASE`(https://api.telegram.org) · `TELEGRAM_POLL_TIMEOUT_SECONDS`(25) · `TELEGRAM_OWNER_CHAT_ID`(空) · `TELEGRAM_BACKOFF_BASE_SECONDS`(1.0) · `TELEGRAM_BACKOFF_MAX_SECONDS`(60.0) · `TELEGRAM_RETRY_AFTER_MIN_SECONDS`(1.0) · `TELEGRAM_RETRY_AFTER_MAX_SECONDS`(30.0) · `TELEGRAM_RETRY_ATTEMPTS`(2) · `TELEGRAM_RETRY_BUDGET_SECONDS`(30.0) · `TELEGRAM_STATE_DIR`(data/channels) |
| CHANNELS.QQ — QQ 通道配置（NapCat OneBot v11；令牌经 QQ_ACCESS_TOKEN / QQ_WEBHOOK_TOKEN 间接） | `QQ_` | `QQ_ENABLED`(false) · `QQ_HTTP_API_BASE_URL`(http://127.0.0.1:3000) · `QQ_ACCESS_TOKEN_ENV`(QQ_ACCESS_TOKEN) · `QQ_WEBHOOK_TOKEN_ENV`(QQ_WEBHOOK_TOKEN) · `QQ_REQUEST_TIMEOUT_SECONDS`(15.0) · `QQ_MAX_BODY_BYTES`(8388608) |
| CHANNELS.WECOM — 企业微信智能机器人长连接配置（默认关闭；订阅凭据 = BotID + Secret，密钥经 WECOM_SECRET 间接） | `WECOM_` | `WECOM_ENABLED`(false) · `WECOM_BOT_ID`(空) · `WECOM_SECRET_ENV`(WECOM_SECRET) · `WECOM_WS_ENDPOINT`(wss://openws.work.weixin.qq.com) · `WECOM_REQUEST_TIMEOUT_SECONDS`(15.0) · `WECOM_HEARTBEAT_INTERVAL_SECONDS`(30.0) · `WECOM_HEARTBEAT_TIMEOUT_SECONDS`(10.0) · `WECOM_OPEN_TIMEOUT_SECONDS`(10.0) · `WECOM_BACKOFF_BASE_SECONDS`(1.0) · `WECOM_BACKOFF_MAX_SECONDS`(60.0) · `WECOM_BACKOFF_JITTER_RATIO`(0.3) · `WECOM_REPLY_WINDOW_SECONDS`(86400.0) |
| CHANNELS.DOUYIN — 抖音 web 通道配置（默认关闭；复用浏览器 sidecar 的已登录页面，登录态是 profile cookie，无独立密钥键） | `DOUYIN_` | `DOUYIN_ENABLED`(false) · `DOUYIN_CHAT_URL`(空) · `DOUYIN_CONVERSATION_ID`(空) · `DOUYIN_POLL_INTERVAL_SECONDS`(5.0) · `DOUYIN_MAX_MESSAGES_PER_POLL`(20) · `DOUYIN_EVALUATE_MAX_CHARS`(262144) · `DOUYIN_EVALUATE_TIMEOUT_MS`(15000) · `DOUYIN_BACKOFF_BASE_SECONDS`(2.0) · `DOUYIN_BACKOFF_MAX_SECONDS`(60.0) |
| CHANNELS.WECHAT_GUI — GUI 微信实验轨配置（默认关闭；沙盒截图 + 键鼠注入；Bearer token 经 WECHAT_GUI_TOKEN 直接配置，联系人经 JSON 数组配置） | `WECHAT_GUI_` | `WECHAT_GUI_ENABLED`(false) · `WECHAT_GUI_SANDBOX_URL`(http://127.0.0.1:8090) · `WECHAT_GUI_TOKEN`(空) · `WECHAT_GUI_POLL_INTERVAL_SECONDS`(5.0) · `WECHAT_GUI_REQUEST_TIMEOUT_SECONDS`(15.0) · `WECHAT_GUI_BACKOFF_BASE_SECONDS`(2.0) · `WECHAT_GUI_BACKOFF_MAX_SECONDS`(60.0) · `WECHAT_GUI_MAX_MESSAGES_PER_POLL`(20) · `WECHAT_GUI_CONTACTS_JSON`([]) · `WECHAT_GUI_VLM_ENTRY`(空) · `WECHAT_GUI_TITLE_MISMATCH_ACTION`(skip) · `WECHAT_GUI_TITLE_MISMATCH_DISABLE_AFTER`(3) |
| CHANNELS.SMS_FORWARDER — SmsForwarder 短信 / 通知转发通道配置（默认关闭；仅入站；令牌经 SMS_FORWARDER_TOKEN 直接配置） | `SMS_FORWARDER_` | `SMS_FORWARDER_ENABLED`(false) · `SMS_FORWARDER_TOKEN`(空) · `SMS_FORWARDER_NOTIFICATIONS_ENABLED`(false) · `SMS_FORWARDER_OWNER_NUMBERS`(空) · `SMS_FORWARDER_MAX_BODY_BYTES`(65536) · `SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS`(120000) |
| CHANNELS.WHATSAPP — WhatsApp Cloud API 通道配置（默认关闭；webhook 入站 + 文本出站；hub token / 应用密钥 / 访问令牌经 WHATSAPP_* 直接配置） | `WHATSAPP_` | `WHATSAPP_ENABLED`(false) · `WHATSAPP_VERIFY_TOKEN`(空) · `WHATSAPP_APP_SECRET`(空) · `WHATSAPP_ACCESS_TOKEN`(空) · `WHATSAPP_PHONE_NUMBER_ID`(空) · `WHATSAPP_API_VERSION`(v21.0) · `WHATSAPP_API_BASE`(https://graph.facebook.com) · `WHATSAPP_OWNER_NUMBERS`(空) · `WHATSAPP_MAX_BODY_BYTES`(65536) · `WHATSAPP_REQUEST_TIMEOUT_SECONDS`(15.0) |
| DUTY — 值班轮配置（charter 工具循环 + 报告属主投递） | `DUTY_` | `DUTY_ENABLED`(false) · `DUTY_DAILY_AT`(22:00) · `DUTY_MAX_TOOL_STEPS`(8) · `DUTY_REPORT_TO_OWNER`(true) · `DUTY_CHARTER_TEXT`(空) |
| DREAM_SCHEDULE — 夜间梦境定时触发配置 | `DREAM_SCHEDULE_` | `DREAM_SCHEDULE_ENABLED`(false) · `DREAM_SCHEDULE_DAILY_AT`(03:00) |
| SCHEDULER — 中央调度器配置（自研异步循环） | `SCHEDULER_` | `SCHEDULER_TICK_SECONDS`(1.0) · `SCHEDULER_DRAIN_TIMEOUT_SECONDS`(5.0) |
| REMINDER — 提醒投递配置（失败上限 / 扫描批量 / 扫描间隔） | `REMINDER_` | `REMINDER_DELIVERY_FAILURE_LIMIT`(3) · `REMINDER_SCAN_BATCH_LIMIT`(100) · `REMINDER_SCAN_INTERVAL_SECONDS`(60.0) |
| TOOLS_SANDBOX — 工具沙盒配置（可选运行时；令牌经 SANDBOX_TOKEN 间接） | `TOOLS_SANDBOX_` | `TOOLS_SANDBOX_ENABLED`(false) · `TOOLS_SANDBOX_BASE_URL`(http://127.0.0.1:8765) · `TOOLS_SANDBOX_TOKEN_ENV`(SANDBOX_TOKEN) · `TOOLS_SANDBOX_REQUEST_TIMEOUT_SECONDS`(15.0) |
| TOOLS_BROWSER_SIDECAR — 浏览器 sidecar 配置（可选运行时；令牌经 BROWSER_SIDECAR_TOKEN 间接；容器侧 BROWSER_SIDECAR_* 键见 compose） | `TOOLS_BROWSER_SIDECAR_` | `TOOLS_BROWSER_SIDECAR_ENABLED`(false) · `TOOLS_BROWSER_SIDECAR_BASE_URL`(http://127.0.0.1:8766) · `TOOLS_BROWSER_SIDECAR_TOKEN_ENV`(BROWSER_SIDECAR_TOKEN) · `TOOLS_BROWSER_SIDECAR_REQUEST_TIMEOUT_SECONDS`(30.0) |
| VOICE.TTS — 语音合成配置（CosyVoice3 服务端点） | `VOICE_TTS_` | `VOICE_TTS_ENABLED`(false) · `VOICE_TTS_BASE_URL`(http://127.0.0.1:9880) · `VOICE_TTS_MODEL_ENTRY`(cosyvoice3) · `VOICE_TTS_REQUEST_TIMEOUT_SECONDS`(30.0) · `VOICE_TTS_DEFAULT_SPEAKER`(中文女) · `VOICE_TTS_DEFAULT_SPEED`(1.0) · `VOICE_TTS_TEXT_MAX_CHARS`(500) · `TTS_DAILY_BUDGET_GLOBAL`(0) · `TTS_DAILY_BUDGET_PERSONA`(0) · `VOICE_TTS_STREAMING_ENABLED`(false) · `VOICE_TTS_STREAMING_BASE_URL`(ws://127.0.0.1:9880/realtime) · `VOICE_TTS_STREAMING_MODEL`(cosyvoice3) · `VOICE_TTS_STREAMING_TIMEOUT_SECONDS`(10.0) · `VOICE_TTS_STREAMING_SAMPLE_RATE_HZ`(24000) |
| VOICE.ASR — 语音识别配置（Qwen3-ASR 服务端点） | `VOICE_ASR_` | `VOICE_ASR_ENABLED`(false) · `VOICE_ASR_BASE_URL`(http://127.0.0.1:8082) · `VOICE_ASR_MODEL_ENTRY`(qwen3-asr-0.6b) · `VOICE_ASR_REQUEST_TIMEOUT_SECONDS`(60.0) · `VOICE_ASR_LANGUAGE`(空) · `VOICE_ASR_MAX_UPLOAD_BYTES`(26214400) · `ASR_DAILY_BUDGET_GLOBAL`(0) · `ASR_DAILY_BUDGET_PERSONA`(0) · `VOICE_ASR_STREAMING_ENABLED`(false) · `VOICE_ASR_STREAMING_BASE_URL`(ws://127.0.0.1:8082/v1/realtime) · `VOICE_ASR_STREAMING_MODEL`(qwen3-asr-flash-realtime) · `VOICE_ASR_STREAMING_TIMEOUT_SECONDS`(5.0) · `VOICE_ASR_STREAM_SEND_QUEUE_MAX`(32) · `VOICE_ASR_STREAM_CLOSE_TIMEOUT_SECONDS`(1.0) |
| REALTIME_VOICE — 实时语音全双工会话配置（默认关闭；VAD 双阈值 / 静音窗 / 句切上限 / 音频队列与时长上限 / 打断开关） | `REALTIME_VOICE_` | `REALTIME_VOICE_ENABLED`(false) · `REALTIME_VOICE_SAMPLE_RATE_HZ`(16000) · `REALTIME_VOICE_CHANNELS`(1) · `REALTIME_VOICE_VAD_SPEECH_RMS_THRESHOLD`(0.06) · `REALTIME_VOICE_VAD_SILENCE_RMS_THRESHOLD`(0.03) · `REALTIME_VOICE_VAD_START_CONSECUTIVE_FRAMES`(3) · `REALTIME_VOICE_VAD_MIN_SPEECH_MS`(300) · `REALTIME_VOICE_VAD_SILENCE_END_MS`(700) · `REALTIME_VOICE_VAD_MAX_SEGMENT_MS`(15000) · `REALTIME_VOICE_PARTIAL_TRANSCRIPT_INTERVAL_MS`(800) · `REALTIME_VOICE_PARTIAL_MIN_SPEECH_MS`(600) · `REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS`(2000) · `REALTIME_VOICE_SENTENCE_MAX_CHARS`(80) · `REALTIME_VOICE_TTS_CHUNK_BYTES`(16384) · `REALTIME_VOICE_TTS_QUEUE_MAX`(32) · `REALTIME_VOICE_AUDIO_QUEUE_MAX_CHUNKS`(64) · `REALTIME_VOICE_AUDIO_BATCH_MAX_CHUNKS`(8) · `REALTIME_VOICE_MAX_SESSION_MS`(600000) · `REALTIME_VOICE_IDLE_TIMEOUT_MS`(60000) · `REALTIME_VOICE_HEARTBEAT_INTERVAL_MS`(15000) · `REALTIME_VOICE_BARGE_IN_ENABLED`(true) · `REALTIME_VOICE_AEC_ENABLED`(true) · `REALTIME_VOICE_MAX_SESSIONS`(2) · `REALTIME_VOICE_STREAM_CONNECT_BUFFER_FRAMES`(50) |
| VOICEPRINT — 声纹档案配置（默认关闭；说话人向量服务端点 + 阈值 / 样本门槛 / 保存期） | `VOICEPRINT_` | `VOICEPRINT_ENABLED`(false) · `VOICEPRINT_EMBEDDING_BASE_URL`(空) · `VOICEPRINT_EMBEDDING_PATH`(/embedding) · `VOICEPRINT_EMBEDDING_MODEL`(voiceprint-embedding) · `VOICEPRINT_REQUEST_TIMEOUT_SECONDS`(30.0) · `VOICEPRINT_SIMILARITY_THRESHOLD`(0.75) · `VOICEPRINT_MIN_SAMPLES`(3) · `VOICEPRINT_MAX_SAMPLES`(20) · `VOICEPRINT_MIN_SAMPLE_DURATION_MS`(1500) · `VOICEPRINT_MIN_VERIFY_DURATION_MS`(1000) · `VOICEPRINT_MIN_SAMPLE_RATE_HZ`(8000) · `VOICEPRINT_MAX_UPLOAD_BYTES`(10485760) · `VOICEPRINT_MAX_BATCH_SAMPLES`(20) · `VOICEPRINT_RETENTION_DAYS`(365) · `VOICEPRINT_STORAGE_DIR`(data/voiceprints) · `VOICEPRINT_DAILY_BUDGET_GLOBAL`(0) · `VOICEPRINT_DAILY_BUDGET_PERSONA`(0) |
| STICKER — 表情包库配置（默认关闭；哈希去重 / VLM 标注 / 通道表情收发） | `STICKER_` | `STICKER_ENABLED`(false) · `STICKER_STORAGE_DIR`(data/stickers) · `STICKER_MAX_UPLOAD_BYTES`(5242880) · `STICKER_MAX_TAGS`(8) · `STICKER_TAG_MAX_LENGTH`(24) · `STICKER_DESCRIPTION_MAX_LENGTH`(500) · `STICKER_SOURCE_NOTE_MAX_LENGTH`(512) · `STICKER_MAX_BATCH_ITEMS`(20) · `STICKER_CHANNEL_REPLY_ENABLED`(true) |
| LOOK_AT — 看图配置（look_at 请求面图像 / 聚焦问题边界——请求校验运行时读生效值） | `LOOK_AT_` | `LOOK_AT_IMAGE_MAX_BYTES`(10485760) · `LOOK_AT_QUESTION_MAX_CHARS`(200) |
| SEARCH.WEB — 联网搜索运营配置（默认关闭；密钥经 SEARCH_BOCHA_API_KEY / SEARCH_ZHIPU_API_KEY 间接——条目表在 config.yaml search 节管理） | `SEARCH_` | `SEARCH_ENABLED`(false) · `SEARCH_TOOL_ENABLED`(false) · `SEARCH_DAILY_BUDGET_PER_PERSONA`(50) · `SEARCH_DAILY_BUDGET_GLOBAL`(200) · `SEARCH_COOLDOWN_SECONDS`(60) |
| USAGE — 用量预算配置（各分面每日预算的统一上限——LLM / TTS / ASR / 声纹 / 搜索的 daily_budget_* 预算不得高于本键，超出启动即拒绝） | `USAGE_` | `USAGE_DAILY_BUDGET_MAX`(10000) |
| RHYTHM — 拟人节律层配置（默认关闭；HH:MM 为 naive 本地时间——调度器同口径） | `RHYTHM_` | `RHYTHM_ENABLED`(false) · `RHYTHM_BEDTIME`(23:30) · `RHYTHM_WAKE_TIME`(08:00) · `RHYTHM_TIMEZONE_NOTE`(naive-local) · `RHYTHM_REPLY_DELAY_MIN_MS`(1500) · `RHYTHM_REPLY_DELAY_MAX_MS`(45000) · `RHYTHM_TYPING_SPEED_MS_PER_CHAR`(45) · `RHYTHM_TYPING_BASE_MS`(800) · `RHYTHM_TYPING_DURATION_CAP_MS`(8000) · `RHYTHM_BURST_PROBABILITY`(0.12) |
| FLOW — 心流门控配置（默认关闭；延迟 / 合并批次经中央调度器一次性作业排程） | `FLOW_` | `FLOW_ENABLED`(false) · `FLOW_BURST_WINDOW_MS`(4000) · `FLOW_BURST_COUNT`(3) · `FLOW_MERGE_QUIET_MS`(2500) · `FLOW_MERGE_MAX_MESSAGES`(5) · `FLOW_MIN_REPLY_GAP_MS`(1200) · `FLOW_BACKLOG_DEFER_THRESHOLD`(6) · `FLOW_BACKLOG_DEFER_STEP_MS`(8000) · `FLOW_BACKLOG_DEFER_MAX_MS`(90000) · `FLOW_PENDING_GRACE_MS`(60000) · `FLOW_ARRIVAL_HISTORY_LIMIT`(32) · `FLOW_BUFFERED_TEXT_LIMIT`(32) |
| GROUP_PERSONA — 群聊多人格应答配置（默认关闭；单人格应答保持既有语义） | `GROUP_PERSONA_` | `GROUP_PERSONA_ENABLED`(false) · `GROUP_PERSONA_MAX_RESPONDERS`(1) · `GROUP_PERSONA_COOLDOWN_MS`(60000) |
| INTENT — 意图快径配置（默认开启——纯本地零成本罐头意图，绕过主 LLM） | `INTENT_` | `INTENT_ENABLED`(true) · `INTENT_SHORTCUT_DELAY_MIN_MS`(800) · `INTENT_SHORTCUT_DELAY_MAX_MS`(1500) |
| EMOTION — 轻情绪引擎配置（默认开启——协议解析宽容降级；驱动 M 层情绪状态） | `EMOTION_` | `EMOTION_ENABLED`(true) · `EMOTION_DECAY_HALF_LIFE_MS`(21600000) · `EMOTION_NEUTRAL_BASELINE`(0.5) · `EMOTION_SUMMARY_THRESHOLD`(0.15) |
| INJECTION — 提示词注入防御配置（默认开启——保守阈值；反击风格可选） | `INJECTION_` | `INJECTION_ENABLED`(true) · `INJECTION_COUNTER_STYLE`(sassy) · `INJECTION_THRESHOLD`(2.0) · `INJECTION_ANTI_INJECTION_HINT`(true) |
| COMPLIANCE — 人格输出合规守卫配置（默认开启——一次强化重试） | `COMPLIANCE_` | `COMPLIANCE_ENABLED`(true) · `COMPLIANCE_THRESHOLD`(2.0) · `COMPLIANCE_TEMPERATURE_BUMP`(0.2) · `COMPLIANCE_MAX_RETRIES`(1) |
| COMPOSE_BLOCK — 对话组装注入块字符帽（缺省等于内置值） | `COMPOSE_BLOCK_` | `COMPOSE_BLOCK_DIRECTIVES_MAX_CHARS`(2000) · `COMPOSE_BLOCK_FACTS_MAX_CHARS`(1500) · `COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS`(8192) · `COMPOSE_BLOCK_RELATIONSHIP_MAX_CHARS`(1200) · `COMPOSE_BLOCK_SKILLS_MAX_CHARS`(2000) |
| Settings（环境标识） | （无前缀） | `ENV`(local) |
<!-- /generated:env-sections -->

分节与 `.env.example` 逐分节对齐（生成器 `scripts/generate_examples_env.py` 的 `_ENV_SECTIONS` 登记表为序——键面以 `.env.example` 为真源且每个键带字段说明注释；本表为分节索引，字段级语义见 example 注释与各域文档；敏感字段在 example 中恒留空）。

**单栈 SeekDB（锁定）**：`DATABASE_*` 即 SeekDB 权威库连接（默认 `127.0.0.1:2881` / root / 空密码 / `ai_agent_companion`）；`SEEKDB_*` 的 host / port / user / password 留空即继承权威库，显式设置时必须与权威库 host / port 一致（启动期 `BusinessException(CONFIG_INVALID)` fail loud——拆分实例需另立决策）；检索库名与权威库同实例、不同库名。不变式按 host / port 字面比较，`DATABASE_TYPE=sqlite` 时同样执行（dev 同口径，无方言豁免；仅在 `seekdb.enabled=true` 时校验）。各分节语义详见所属域文档（channels / duty / tools-sandbox / voice / realtime-voice / multimodal）；声纹与表情包分节见 [voice.md](voice.md#声纹档案pipl-合规面) 与 [multimodal.md](multimodal.md#表情包库与-vlm-标注sticker_-env-面默认关闭)。

- `LLM_DAILY_BUDGET_GLOBAL` / `LLM_DAILY_BUDGET_PERSONA` 的有效上限为 **`USAGE_DAILY_BUDGET_MAX`**（缺省 10,000；聚合器构造期拒绝高于上限的预算——计数容量按上限键派生，超出则预算永远无法触发）；0 = 不限。该闸只计 LLM 用途行（chat / duty / dream / look_at / embed / tool）。

- 语音与声纹分面预算同受 `USAGE_DAILY_BUDGET_MAX` 上限约束（缺省 10,000）、互不占用：`TTS_DAILY_BUDGET_GLOBAL` / `TTS_DAILY_BUDGET_PERSONA`（`TtsSettings`）、`ASR_DAILY_BUDGET_GLOBAL` / `ASR_DAILY_BUDGET_PERSONA`（`AsrSettings`）、`VOICEPRINT_DAILY_BUDGET_GLOBAL` / `VOICEPRINT_DAILY_BUDGET_PERSONA`（`VoiceprintSettings`）；0 = 不限，计数按 purpose 过滤，单位 / 软竞态 / 错误码见 [usage.md](usage.md#分面日预算asr--tts--voiceprint)。

- 语音流式通道（R4-3，默认关闭）：`VOICE_ASR_STREAMING_ENABLED` / `VOICE_TTS_STREAMING_ENABLED` 为双轨总闸，配套 `*_STREAMING_BASE_URL` / `*_STREAMING_MODEL` / `*_STREAMING_TIMEOUT_SECONDS`（TTS 另有 `VOICE_TTS_STREAMING_SAMPLE_RATE_HZ`）；凭据沿用语部分节（不重复鉴权键）。启用前在部署机跑一次 `cd backend && pixi run python ../scripts/probe_voice_streaming.py`（PASS / SKIP / FAIL 逐子项；FAIL 即该子项降级、不影响批量主链，见 [voice.md](voice.md#部署探测脚本流式通道一次性连通性验证不入门禁)）。`REALTIME_VOICE_AEC_ENABLED` 仅控制 `ready.aec` 公告（前端采集始终全开 AEC，见 [realtime-voice.md](realtime-voice.md)）。

- `ENV` 取值面为 `RuntimeEnv` 枚举（`local` / `dev` / `test` / `prod`）。`ENV=prod` 触发生产鉴权 fail-closed 启动策略（管理面 owner token 与启用中的 QQ 入站 token 必须非空，见 [README.md](README.md#认证管理面-owner-token-鉴权) 与 `packages/harness/config/auth_policy.py`）；其余环境保持「空 token = 鉴权关闭」的开发形态。

- `DatabaseConfig.async_sqlalchemy_url`：`mysql` → `mysql+aiomysql://user:pwd@host:port/db?charset=utf8mb4`（用户名/密码 URL 编码）；`sqlite` → `sqlite+aiosqlite:///{name}`（`name=":memory:"` 内存库）。
- `LogConfig.to_core_config()`：字段一一映射为 `core.LoggingConfig`（`file→log_file` / `json_file→log_json_file`；`text_format` 空串 → `None`，走 core 默认统一模板）；app lifespan 经 `setup_logging_from_settings(settings)` 接线 `core.setup_logging`。
- 嵌套覆盖：`Settings` 开启 `env_nested_delimiter="__"`（如 `DATABASE__POOL_SIZE`），与各分节自身 `env_prefix` 并行生效。
- 测试隔离：`build_isolated_settings(database=..., pools=..., seekdb=...)` 显式值构造（子配置实例 pass-through，不重读 env）。

- 短信 / 通知转发（SmsForwarder，默认关闭）：`SMS_FORWARDER_ENABLED` / `SMS_FORWARDER_TOKEN` / `SMS_FORWARDER_NOTIFICATIONS_ENABLED` / `SMS_FORWARDER_OWNER_NUMBERS`；仅入站（出站恒丢弃），token 直接配置（SecretStr），`ENV=prod` 且通道启用时强制非空；载荷 / 去重 / 队列语义见 [channels.md](channels.md) SmsForwarder 一节。

### 环境变量名字段（间接引用）

七个分节字段持有的是**密钥所在环境变量的名字**而非密钥本值：`SERVER_ADMIN_TOKEN_ENV` / `TELEGRAM_BOT_TOKEN_ENV` / `QQ_ACCESS_TOKEN_ENV` / `QQ_WEBHOOK_TOKEN_ENV` / `WECOM_SECRET_ENV` / `TOOLS_SANDBOX_TOKEN_ENV` / `TOOLS_BROWSER_SIDECAR_TOKEN_ENV`。规则以类型声明一次（`env_names.py` 的 `EnvVarName` 注解——校验、生成器、向导三个消费面读同一声明）：名字留空（含纯空白；含不可见字符的名字——零宽空格 U+200B / BOM U+FEFF / 词连接符 U+2060 等格式字符不可见，带它们的名字在消费点解析为空 token；去首尾空白后以 `#` 开头的值——那是在写注释，不是在写名字）不是「鉴权关闭」而是配置不完整。

强制点在聚合器 `Settings`：生产上唯一的构造路径是模块级单例 `settings`（`build_isolated_settings` 是测试与工具的隔离构造工厂，没有生产调用方，规则同样覆盖）。子配置单独构造时容忍留空（生产路径不单独构造子配置），聚合进 `Settings` 即拒绝——`Settings()` 抛 pydantic `ValidationError`，校验消息逐键点名并附声明默认值（如 `SERVER_ADMIN_TOKEN_ENV（可填 ADMIN_AUTH_TOKEN）`）。导入 `config.models` 不构造聚合器与单例——各子配置的缺省实例仍在导入期构造并读取环境，所以其它配置错误仍会在导入期以 pydantic 的原始回溯暴露；名字字段留空这一类不再让导入本身失败，配置不完整的目录里向导与工具仍可导入本模块。模块级 `settings` 在首次访问时经模块级 `__getattr__` 构建并缓存；首次访问把上述校验失败收敛为一条 `BusinessException(CONFIG_INVALID)` 拒绝启动（消息含违规键名，不携带 pydantic 的输入值转储）。

`.env.example` 模板与配置向导都承载这七个键的声明默认值（名字不是密钥，生成器不因键名含 token / secret 字样而留空，向导按普通必填文本询问——见下方配置向导一节）；`SEEKDB_PASSWORD_ENV` 是唯一的可选名字字段（留空 = 继承权威库 `DATABASE_PASSWORD`），不在拒绝面内。

### 多 worker 语义（`SERVER_WORKERS` > 1）

`SERVER_WORKERS` 是 uvicorn 进程数。**进程内限值随进程数放大**：`POOLS_LLM_SEMAPHORE_LIMIT`
（每进程）、`REALTIME_VOICE_MAX_SESSIONS`（每进程）、企微 / QQ 入站队列与 worker 各进程
独立——实际全局上限 = 单进程限值 × N。**进程内状态不跨进程共享**：通道 message_id 去重
窗（QQ / 企微 / 抖音，各自进程内 FIFO）、心流门控状态、per-chat 会话锁、实时语音并发
计数、LLM / ASR / TTS / voiceprint 日预算计数（DB 查询口径，跨 worker 近似一致——软竞态，见
[llm.md](llm.md#日预算闸与慢调用观测) 与 [usage.md](usage.md#分面日预算asr--tts--voiceprint)）都按进程隔离；NapCat / 企微重投若被负载均衡
打到不同进程，去重窗各自独立（窗口内的重投可能被另一进程重消费）。
需要严格单实例语义时保持 `SERVER_WORKERS=1`（默认）；横向扩展前先评估上述放大与隔离面。

### 停机等待（SERVER_SHUTDOWN_*）

`SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`（默认 3.0，最小 0——0 = 停机不等待）是
企微 / QQ / WhatsApp 三个通道 runner 停机时等待在途入站消息收尾的上限秒数；装配期跨值校验要求它
必须**小于**通道停机等待 `SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS`（默认 5.0，最小 0——0 = 不等待；
七个通道 runner 停机时串行逐个 bounded 等待，超时 cancel 兜底；为 0 时不校验），达到等待上限即启动失败
（`CONFIG_INVALID`——否则 app 会在 runner 停机收尾途中强制取消任务）。
`SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS`（默认 10.0，最小 0）承担中央调度器停机的 bounded
等待（覆盖 tick 收尾 + 在途作业排水全程）；聚合期（`Settings` 构造）跨值校验要求它**不小于**
`SCHEDULER_TICK_SECONDS + SCHEDULER_DRAIN_TIMEOUT_SECONDS` 之和，短于之和即拒绝构造（拒绝消息
点名三个键——等待 / tick / 排水——等待短于 tick + 排水会让调度任务在收尾 / 排水途中被强制取消；只差
浮点误差的相等通过）；缺省 10.0 不小于
1.0 + 5.0，默认部署不被拒绝。`SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS`（默认 10.0，
最小 0——0 = 停机不等待）承担全局后台任务 drain 的宽限秒数（fire-and-forget 在途任务先于池
关闭排空，超时 cancel 兜底）。

### SeekDBSettings（检索层 env 面）

SeekDB（v1.4.0，MySQL 线协议 2881 端口）承载记忆检索索引（见 memory.md「检索层」）。要点：

- `ENABLED=false`（默认）——全工程走 SQLite 回退存储（keyword 模式），零配置开发可用、测试 hermetic；
- `PASSWORD_ENV` 密码环境变量**间接**（与 llm 条目 `api_key_env` 同模式——密码永不落 yaml / 配置树；实际密码从该变量读取，未设置时空串 + 告警）；
- `VECTOR_DIM` 插值进索引表 DDL 的 `VECTOR(dim)`——须与 embed 角色模型输出一致（默认 1024 = Qwen3-Embedding-0.6B）；
- `POOL_MAX >= POOL_MIN` 模型校验强制。

`SEEKDB_*` 全部键位见 `.env.example` 的 SEEKDB 分节（env 模板由 `scripts/generate_examples_env.py` 自 Pydantic 模型自动生成——模板与模型不会漂移）。

## config.yaml — llm 段（模型注册表）

```yaml
llm:
  models:
    - name: "main-chat"                    # 条目唯一标识（角色绑定引用）
      provider: "openai_compatible"        # provider 类型
      base_url: "https://api.example.com/v1"
      api_key_env: "MAIN_CHAT_API_KEY"     # 密钥环境变量名（空 = 本地免鉴权）
      model: "glm-5.3"                     # 模型名（provider model 参数）
      max_context_length: 131072           # 上下文总长（token；必填）
      max_input_tokens: 122880             # 最大输入 token 数（必填）
      max_output_tokens: 8192              # 最大输出 token 数（必填；0 仅限 embed 专用条目）
      roles: ["chat", "duty"]              # 条目承接的角色集
      concurrency: 4                       # per-entry 并发上限（空 = 全局默认）
      multimodal: false                    # 多模态输入支持标志
  role_bindings:                           # 显式角色绑定（优先于 roles 声明）
    chat: "main-chat"
  route_policies:                          # 条件路由策略（默认空列表）
    - name: "night-chat"
      source_role: "chat"
      target_role: "chat_night"
      priority: 100
      condition:
        time_window:
          start_hour: 22
          end_hour: 6
          timezone: "Asia/Shanghai"
      fallback_to_source: true
  multimodal_fallback:                     # look_at 非多模态时的回退链
    local:                                 # 第一级：本地视觉端点（低延迟）
      name: "local-vision"
      base_url: "http://127.0.0.1:8001/v1"
      api_key_env: ""
      model: "qwen2.5-vl-7b"
      max_context_length: 8192
      max_input_tokens: 7168
      max_output_tokens: 1024
      multimodal: true
    remote:                                # 第二级：远程多模态端点（兜底）
      name: "remote-vision"
      base_url: "https://api.example.com/v1"
      api_key_env: "REMOTE_VISION_API_KEY"
      model: "glm-4.6v"
      max_context_length: 65536
      max_input_tokens: 61440
      max_output_tokens: 4096
      multimodal: true
```

### LlmModelEntry 字段表

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `name` | `str (min_length=1)` | — | 条目唯一标识；重名条目后者覆盖前者（告警） |
| `provider` | `str` | `openai_compatible` | provider 类型（多 provider OpenAI 兼容注册表） |
| `base_url` | `str (min_length=1)` | — | API 基础 URL（含 `/v1`）；携带 userinfo（用户名 / 密码）即拒绝（条目模型在加载期裁决——凭据请经 `api_key_env` 指向的环境变量提供，拒绝信息不回显提交值） |
| `api_key_env` | `str` | `""` | 密钥环境变量名（空 = 本地免鉴权；密钥永不落 yaml） |
| `model` | `str (min_length=1)` | — | 模型名（provider model 参数） |
| `max_context_length` | `int (ge=1)` | **必填** | 上下文总长（token——提示 + 补全的上限；C） |
| `max_input_tokens` | `int (ge=1)` | **必填** | 最大输入 token 数（提示侧上限；I） |
| `max_output_tokens` | `int (ge=0)` | **必填** | 最大输出 token 数（生成侧上限；O；`O = 0` 仅限 roles 非空且全为 embed 的条目） |
| `roles` | `list[ModelRole]` | `[]` | 承接角色集；值域 chat / duty / dream / look_at / embed |
| `concurrency` | `int \| None (ge=1)` | `None` | per-entry 并发上限（None = `POOLS_LLM_SEMAPHORE_LIMIT` 回落） |
| `multimodal` | `bool` | `false` | 多模态输入支持（look_at 回退判据） |
| `default_params` | `ChatRequestParams \| None` | `None` | 条目级缺省采样参数（只补齐调用方未设置的字段——内置通道默认温度挂载面） |

条目一致性规则（模型校验器强制——config.yaml / 回退链 / 管理 API / 亲密通道四条构建路径同规则）：
`max_input_tokens + max_output_tokens ≤ max_context_length`；
`default_params.max_tokens` 设置时 `≤ max_output_tokens`。缺任一能力字段的
config.yaml 加载即 `CONFIG_INVALID`，错误一次性列出全部违规条目（name / index /
reason——`details` 形态见下方「加载器 API」一节）；示例三件套的 illustrative 数值满足全部规则。

条目字段按 config.yaml 原值直接交由模型校验（加载前无字符串化），`models` 与
`multimodal_fallback` 两级同口径。五个字符串字段（`name` / `provider` /
`base_url` / `api_key_env` / `model`）拒绝一切非字符串形态（null、数字、布尔、
列表）——错误定位在字段处（`string_type`）；`concurrency` 按模型的整数读取
（整数、整数形态的浮点与数字字符串收敛为 int，带小数部分的数与非数字文本
被拒）；`multimodal` 按模型的布尔读取（布尔、0 与 1、以及 true / false 的
常见写法——`yes` / `no`、`on` / `off`、`t` / `f`、`y` / `n`、`"1"` / `"0"`，
不分大小写——被接受；null、其余字符串、其余数字、列表被拒）。本意作为
文本的数字（如模型名 `1.5`）须加引号书写。

### 角色解析链（顺序）

```
resolve(role)
    ↓ ① 显式角色绑定（llm.role_bindings[role] → 按条目名查表；
    │     绑定目标由容器去除首尾空白（binding_target），与条目名
    │     同形比较；绑定指向不存在条目名 → 告警并视为未绑定）
    ↓ ② 条目自身 roles 声明（注册表顺序，首个声明该角色的条目胜出；
    │     同角色重复声明 → 告警并保持先注册者）
    ↓ 未命中 → BusinessException(MODEL_NOT_FOUND, details 含角色名
              与已绑定角色清单)
```

显式绑定的能力约束：`max_output_tokens = 0` 的条目不得经 `role_bindings`
绑定到 `embed` 以外的角色（条件路由策略声明的源 / 目标角色同样受此约束）
——违反在加载期即 `CONFIG_INVALID`；同名条目按最后一个裁决（与解析器的
后注册者覆盖一致）。绑定目标与条目名同形比较：条目名由条目模型去除首尾
空白，绑定目标由容器 `LlmConfig` 的字段校验器经 `binding_target` 去除——
凡以任何途径构建容器（config.yaml / 管理 API / 条件路由）同规则生效；
非字符串的绑定目标（null / 数字 / 列表）不做字符串化，由字段校验以
`string_type` 拒绝；解析器索引与注册表管理面的删除守卫消费同一形态。

**承接 chat 的条目须承载得了对话组装（R4）**：chat 提示到达条目有两条
路径，各按条目自己的 `max_input_tokens` 受检——声明 `chat` 角色的条目
逐条受检（解析器把角色给首个声明者，声明即可能承接）；`role_bindings`
绑到 `chat` 或 chat 源条件路由策略目标角色的名字，按名字表的最后一个
条目受检（与解析器的后注册者覆盖一致）。受检条目的 `max_input_tokens`
必须严格高于对话组装地板（`llm/limits.py` 的 `chat_compose_floor()`——
五个封顶注入块 + 四个固定模板的估算总和，与 chat 组装的真值对账由测试
持有）。同名条目逐条裁决，一方的 roles 从不与另一方的数字混算。违反在
加载期即 `CONFIG_INVALID`（`ValueError` 点名条目、其 `max_input_tokens`
与地板值）；经创建 / 更新端点触达时为 422 `VALIDATION_ERROR`。亲密通道
条目（`LLM_INTIMATE_*` 构建路径，不在 `LlmConfig` 容器内）由
`build_intimate_entry` 以同一地板拒绝为 `CONFIG_INVALID`（「亲密通道
能力字段非法」）。配置向导的能力字段回填经加载器同一裁决：承接 chat
的缺口条目其占位复判过不了地板时，回填在首问前拒绝（消息点名条目、
地板值与被拒原因，一个文件都不写）。

热重建语义：`ModelResolver.rebuild` 原子替换内部索引（条目表 + 角色→条目索引 + 条件路由策略 + 内置通道条目）；在途已解析条目引用不受影响（不可变 Pydantic 模型）。loader 每次加载 config.yaml 后经 `rebuild_model_resolver` 重建全局索引与路由状态。`route_policies` 与内置亲密策略随解析器热重建生效，网关不持装配期快照；config.yaml 的加载点只有进程启动与注册表写（落盘后重读）两处，无文件 watcher 与 reload 端点。**手改 `route_policies` 后须重启生效**：策略增删改没有管理 API，而注册表写以内存中的 `llm` 段整体回写（含 `route_policies` 与 `role_bindings`）再重读，尚未加载的手改内容会在重读前被覆盖、只留于 `config.yaml.bak-<epoch-ms>`——手改后、重启前不要做注册表写。内置通道启停走 `.env` 文件形态时下次加载即生效，走进程环境变量形态时仍需重启。关闭 / 半配置时热重建即清空（半配置 warning 每进程一次）。

### 条件路由策略（route_policies）

`llm.route_policies` 与 `role_bindings` 同级，声明「原角色在条件命中时改由
目标角色条目承接」。求值算法、字段表、时段/时区语义与回落规则见
[llm.md 条件路由策略](llm.md#条件路由策略)；本节只记录配置面约束：

- 目标 / 源角色若不是注册表五角色，须经 `role_bindings` 绑定到具体条目
  （条目 `roles` 声明仅接受 `ModelRole` 五值）；loader 重建解析器后会把这
  些绑定登记为路由别名，绑定指向不存在条目名时按未绑定处理（目标未绑定
  由策略 `fallback_to_source` 决定回落或 `MODEL_NOT_FOUND`）；
- `route_policies` 默认空列表——零行为变更；非法时区 / 区间倒置 / 目标角色
  等于源角色在加载期即 `CONFIG_INVALID`；
- `max_output_tokens = 0` 的条目（embed 专用豁免形态）被策略源 / 目标角色
  的 `role_bindings` 绑定指名时，加载期同样 `CONFIG_INVALID`（与注册表
  五角色的显式绑定同一条容器规则）；
- 注册表管理 API 的 `llm` 段读改写保留 `route_policies`（与 `models` /
  `role_bindings` / `multimodal_fallback` 同序序列化）。

### 多模态回退链（顺序）

```
look_at 角色绑定的条目 multimodal=true？
    ├─ 是 → [该条目]（零回退直连）
    └─ 否 → 链 = [multimodal_fallback.local, multimodal_fallback.remote]
             中已配置的级（本地优先——低延迟 / 零外发成本；远程兜底）
              ├─ 链非空 → 按序返回（调用方逐级尝试）
              └─ 链为空 → BusinessException(CONFIG_INVALID，含修复指引：
                         配置 local/remote 级或将 look_at 绑定到
                         multimodal 条目)
```

回退链的 `local` / `remote` 条目必须能够生成（`max_output_tokens` 不得为
0——零输出是只承接 embed 角色条目的豁免形态，不能成为 `look_at` 的回退
目标）；违反在加载期即 `CONFIG_INVALID`。

## 配置节管理基座（section_admin.py — ConfigSectionAdmin）

config.yaml 结构化配置节**写路径的共享抽象基建**：从 LLM 注册表管理面抽取的节无关机械，全部配置节管理面（现有消费者：`llm` 段注册表（registry_admin）、`search` 段搜索 provider 注册表（search_registry））复用同一实现，不再各自复制。

### 基座提供的机械

| 机械 | 语义 |
|---|---|
| 写串行化 | `asyncio.Lock` 串行化全部突变——单事件循环内「校验→持久化→重建」为原子窗口，杜绝并发写相互覆盖丢失条目 |
| 原子持久化 | 写前整文件备份 `.bak-<epoch-ms>` → 临时文件写入 + flush + fsync → `os.replace` 原子换名 → 备份轮换（保留最新 `SERVER_CONFIG_BACKUP_KEEP` 份——构造期 `backup_keep` 覆盖优先）；任一步失败清理临时文件，原文件不变（崩溃窗口内 config.yaml 恒为完整旧版或完整新版） |
| 重建 + 回滚编排 | 持久化成功后经重建钩子重读磁盘（证明落盘可加载并整体换血运行时）；重建失败 → 经设置钩子把写前快照恢复到运行时（仅回滚内存——磁盘保留新内容与 `.bak` 写前备份供人工恢复） |
| 阻塞 I/O 下沉 | 文件读写 / 备份 / 换名全部经 `run_blocking_ops`（core 共享线程池） |

### 缝契约（子类实现；`SectionConfigT` 绑定 BaseModel——零裸 dict 公共面）

| 缝 | 语义 | LLM 子类实现（RegistryAdminService） |
|---|---|---|
| `_section_key` | 持有的 config.yaml 顶层键 | `"llm"` |
| `_current_section` | 读内存运行时当前节（get——快照 / 读改写基底） | `loader.runtime_llm_config` |
| `_apply_section_to_runtime` | 节整体应用到运行时（set——回滚恢复路径） | `loader.apply_llm_config_to_runtime` |
| `_render_section` | 节 Model Class → yaml 段 dict（无损回读序列化） | `_llm_section`（registry_admin） |
| `_validate_section` | 节级校验钩子（持久化前最后闸门，零 I/O 副作用） | 空体（域决策：条目级校验在突变方法锁窗口内先行；重名 / 悬挂绑定在解析器层告警容错） |
| `_rebuild_from_disk` | 热重建钩子（重读磁盘整体换血运行时） | `loader.load_config_yaml(path=...)` |
| `_resolve_yaml_path` | 默认持久化目标解析 | `loader.get_loaded_config_yaml_path()` |
| `_backup_suffix`（可覆写默认） | 备份文件名后缀（默认 `.bak`；覆写须保持「字典序 == epoch-ms 时间序」轮换契约） | 默认 `.bak` |

### 接入形态（两种——按突变语义选择）

- **简单节（整体替换语义）**：直接调 `await admin.mutate_section(new_section, yaml_path=None)`——锁内「校验→快照→持久化→热重建」；调用方给出最终节内容。
- **读改写节（条目 CRUD）**：子类自持突变方法（参照 `RegistryAdminService.create_entry`）：`async with self._write_lock` 窗口内「读当前节 → 操作特定校验（唯一 409 / 存在 404 / 守卫 409）→ 构造新节」后调用继承的 `_persist_and_rebuild` 尾段——**构造发生在锁内**，杜绝并发读改写丢失条目。

### 链路顺序（写路径单一真相）

```
校验（节级钩子 _validate_section；条目级校验在子类突变方法锁窗口内先行）
    ↓ 快照当前节（model_copy(deep=True)——回滚源）
    ↓ 原子持久化（写前备份 .bak-<epoch-ms> → 临时文件 + fsync
    │             → os.replace 原子换名 → 备份轮换保留 SERVER_CONFIG_BACKUP_KEEP 份）
    ↓ 热重建（_rebuild_from_disk 重读磁盘——证明落盘内容可加载，
    │         并整体换血运行时）
    ↓ 重建失败 → _apply_section_to_runtime(写前快照) 回滚内存
                + BusinessException(CONFIG_INVALID 422)
                （磁盘保留新内容与 .bak 写前备份——下次成功写自愈覆盖）
```

### 未来配置节接入

新配置节管理面 = 定义节 Model Class（列表节 + 绑定式语义）→ 子类化 `ConfigSectionAdmin[节类型]` 实现七个缝 → 条目 CRUD 突变方法走读改写形态（锁内校验 + 构造）。机械（锁 / 备份 / 轮换 / 重建编排 / 回滚）零复制——与 LLM 注册表行为同源。

### 搜索 provider 注册表子类（search_registry.py — 已接入）

基座的第二个消费者，缝实现：

| 缝 | 搜索子类实现（SearchRegistryAdminService） |
|---|---|
| `_section_key` | `"search"` |
| `_current_section` | 本模块 `runtime_search_config`（运行时真源——loader 语义镜像，**消费方经模块属性访问**，加载 / CRUD 换血后自动生效） |
| `_apply_section_to_runtime` | `apply_search_config_to_runtime`（回滚路径） |
| `_render_section` | `_search_section`（providers + web_search 全量——子块按当前生效值落盘） |
| `_validate_section` | 条目名唯一（节级兜底——跨操作不变式） |
| `_rebuild_from_disk` | `_rebuild_runtime_from_yaml`（重读磁盘 search 段整体换血） |
| `_resolve_yaml_path` | 搜索域加载路径（`load_search_config` 记录）回落 loader 路径——同一 config.yaml |

条目级守卫（锁窗口内先行）：唯一名 409 / 存在性 404 / **唯一 provider 守卫**
（`web_search.enabled=true` 时删除最后一个条目 → 409 + 两步指引——保住
「启用即至少一个条目」的启动校验不变式；能力关闭时允许清空）。脱敏读取：
条目只回 `api_key_env` 变量名 + failover 链位次（`chain_position`）。

### WebSearchSettings（搜索运营 env 面——单类双源）

`WebSearchSettings`（env_prefix=`SEARCH_`）承载联网搜索运营开关 / 预算 / 冷却，
**同时是 config.yaml `search.web_search` 子块的类型**（分层合并遵循本文件顶部
优先级链——yaml 子块键覆盖 env，未提供的键回落 env / 代码默认；provider CRUD
持久化时把当前生效值整体落盘——yaml 最高层，写入即固化）。要点：

- `ENABLED=false`（默认）——零配置开发可用、测试 hermetic；`ENABLED=true` 且
  `search` 段无 provider 条目时启动期 fail fast；
- `TOOL_ENABLED` 与 `ENABLED` 为**两级开关**——`web_search` 工具仅在两者同真
  时注册（能力总闸 + 工具面曝光闸）；
- 密钥间接键（`SEARCH_BOCHA_API_KEY` / `SEARCH_ZHIPU_API_KEY`——provider 条目
  `api_key_env` 默认指向的变量）不在 Settings env 面内（yaml 注册表间接引用），
  按敏感键守卫在 `.env.example` 留空。

全部字段语义 / 预算口径 / failover 链详见 [search.md](search.md)。

## config.yaml — search 段（搜索 provider 注册表）

```yaml
search:
  providers:            # 列表序 = failover 尝试序（前者为主、后者兜底）
    - name: "bocha-main"
      kind: "bocha"     # bocha | zhipu
      api_key_env: "SEARCH_BOCHA_API_KEY"   # 密钥本值永不落 yaml
      max_results: 8
      timeout_seconds: 15
    - name: "zhipu-fallback"
      kind: "zhipu"
      model: "search_std"                    # zhipu 引擎码（缺省 search_std）
      api_key_env: "SEARCH_ZHIPU_API_KEY"
  web_search:           # 运营子块（WebSearchSettings——yaml 键优先于 SEARCH_* env）
    enabled: true
    tool_enabled: true
    daily_budget_per_persona: 50
    daily_budget_global: 200
    cooldown_seconds: 60
```

`search` 段由 `search_registry.load_search_config` 自行解析（loader 只解析
`llm` 段，`search` 属其白名单内的已知顶层段——不会触发「未知顶层键」告警；
键值原样保留，供搜索域加载器与注册表管理面消费）；条目字段表 / wire 契约 /
管理面详见 [search.md](search.md)。

## llm_wire — 网关下发契约（llm 网关消费）

`build_llm_wire_config(entry, fallback_api_key=None)` 构建 `LlmClientConfigModel`（provider / base_url / api_key / model / concurrency / multimodal）。密钥解析收口于此：条目 `api_key_env` → 环境变量明文；声明了变量但未设置且给兜底 → 兜底明文；免鉴权条目（`api_key_env=""`）恒空串（不注入兜底）。`api_key` 字段 repr 隐藏（不落日志）。

## extensions_config.json — 外部工具扩展

```json
{
    "enabled": false,
    "allow_override_builtin": false,
    "tools": [
        {
            "name": "query_local_calendar",
            "description": "查询本地日历服务在指定日期的日程事件。",
            "parameters": {
                "type": "object",
                "properties": {"date": {"type": "string"}},
                "required": ["date"],
                "additionalProperties": false
            },
            "kind": "http",
            "http": {
                "url": "http://127.0.0.1:8091/calendar/query",
                "method": "POST",
                "headers": {"X-Auth-Token": "{env:CALENDAR_API_TOKEN}"},
                "timeout_ms": 5000,
                "response_max_bytes": 65536,
                "result_path": "events"
            }
        }
    ]
}
```

`enabled` 为总开关（默认关闭）；`allow_override_builtin` 控制扩展工具能否
覆盖已注册工具（默认拒绝）。`ExtensionTool.parameters` 为 `JsonSchema` Model
Class（`extra="allow"` 容纳全部 JSON Schema 键；`additionalProperties` 键经
alias 映射）；`http` 为 `HttpToolTargetModel`（协议白名单 / 超时上限 /
响应帽 / `{env:}` 密钥间接 / 禁重定向）。字段表、占位与密钥规则、信任边界
与错误语义见 [tools.md](tools.md)。

## 加载器 API（loader.py）

| API | 语义 |
|---|---|
| `load_config_yaml(path=None, config_dir=None)` | 解析 llm 段 → 更新 `runtime_llm_config` + 重建解析器索引 + 记录回退链 |
| `load_config_structures(config_path)` | 纯函数：读取 config.yaml + 顶层结构检查（零全局状态——向导回填等非运行时消费方复用） |
| `parse_config_text(text, source=...)` | 纯函数：config.yaml 文本 → 顶层 mapping（`load_config_structures` 的解析半程——YAML 解析与顶层结构检查；向导裁决将要写盘的文本时复用，同一异常形态） |
| `parse_llm_config_section(data, source=...)` | 纯函数：解析顶层 mapping 的 `llm` 段为 `LlmConfig`（零全局状态——与 `load_config_yaml` 同解析规则同异常形态） |
| `format_validation_reason(exc, limit)` | 纯函数：把 pydantic `ValidationError` 收敛为「定位: 原因」分号清单（有界截断——loader 的 `details.reason` 与向导拒绝文案同源）。物理定义在 `validation_reason.py`（`config.models` 不能反向导入 loader——loader 导入 models），此处经 loader 导入转出 |
| `load_extensions_config(path=None, config_dir=None)` | 解析 tools → 更新 `extensions_config` |
| `load_all_config(config_dir=None)` | 一次性加载两文件 + 通知全部重载回调（app lifespan 最先调用，先于 `pool_manager.start()`） |
| `register_reload_callback(cb)` | 注册重载后回调（轻量状态重置；单回调失败 best-effort 不阻断） |
| `reset_config_runtime_state()` | 复位全部运行时状态（测试隔离） |
| `setup_logging_from_settings(settings)` | Settings.log → `core.setup_logging` 接线 |

模型条目 / 回退链校验失败时 `CONFIG_INVALID` 的 `details` 形态（一次性列全，
不分轮）：

```
details = {
    "source": "<config.yaml 路径>",                 # 既有
    "entries": [                                    # llm.models 有违规条目时
        {"name": "<条目名或 null>", "index": <位置>, "reason": "<逐位置清单>"}
    ],
    "multimodal_fallback": {"reason": "<逐位置清单>"},  # 回退链条目违规时
}
```

`reason` 为 pydantic 失败位置的「定位: 原因」分号清单（缺失字段与规则违反
逐一点名，模型级规则记为 `条目`，不携带 pydantic 文档 URL；回退链的定位
形如 `local.max_context_length`）。`entries` 与 `multimodal_fallback` 两键
仅在对应面存在违规时出现，两面同时违规时并入同一个 `CONFIG_INVALID`。

## 配置向导（wizard 七件套）

```
pixi run setup                       # 交互式配置（DB / 日志 / 池 / LLM 端点逐项询问）
pixi run setup -- --dry-run          # 预览不写入
pixi run setup -- --non-interactive  # 使用模板默认值（CI/自动化）
```

主流程：读取 `.env.example` 解析字段 → 已有 `.env` 现值作默认 → 按步骤收集输入（敏感字段 getpass 隐藏 / 布尔 Y·n / 数字校验）→ 摘要（敏感打码）→ 确认后生成写入计划（`plan_config_files`——两个管理面文件的覆写确认在此裁决）并裁决将要留在盘上的 `config.yaml`（拒绝即退出 1、一个文件都不写）→ 按计划写入 `.env`（值替换）+ `config.yaml` / `extensions_config.json`（模板复制）→ **能力字段回填**（见下）。字段中文标签从 Settings 各分节 `Field(description=...)` 内省（`wizard_ui._FIELD_LABELS`）——与配置模型零漂移。测试经 `answers` 注入式应答驱动（全量注入面，零真实交互）。

环境变量名字段（七个必填 `*_ENV` 与可选的 `SEEKDB_PASSWORD_ENV`，见「环境变量名字段（间接引用）」一节）不按敏感字段隐藏——名字不是密钥：明文提示并显示当前值、经普通输入读取；必填名字在应答与当前值同时留空时提示补填并重询（上限三次），可选的 `SEEKDB_PASSWORD_ENV` 既不重询也不受写入前检查。名字是否留空以**服务读取到的值为准**判断——既有 `.env` 的现值与写入文本都经 python-dotenv（pydantic-settings 底层同一解析器）解码引号与行内注释后再判定：`TELEGRAM_BOT_TOKEN_ENV=""`（含 `=''` / `="   "`）与 `KEY=  # note` 这类行在原文里非空、解码后为空，按留空拒绝，不写任何文件；交互输入的应答同样先解码再落盘（带引号输入写入裸名字）；按规则算留空的输入（纯空白 / 含不可见字符 / 以 `#` 开头）与留空同义——现值有效即保留现值，并提示一句该输入未被采用；跨行的值按写入原文判定，直接拒绝。名字字段的模板值同样经这个读取器解码后才作为缺省值（既有 `.env` 与手改的模板都一样）——可选的 `SEEKDB_PASSWORD_ENV` 带行内注释时不会被写成一个名字；它现值为空白时，被弃用的输入同样有提示。写任何文件之前对收集值整体检查一次（真实运行在写入前、`--dry-run` 在预览前，同一检查点）——必填名字键仍有留空即逐键点名（附声明默认值）并退出 1，不写任何文件（键缺席不算留空——模板未承载的键在构造期回落声明默认值，聚合校验兜底）。

### 能力字段回填（wizard_limits.py）

回填的中止理由集中在只读裁决 `judge_back_fill`（另两个入口：文本形态的
`judge_back_fill_text` 与盘上文件的 `judge_back_fill_file`——读不了 / 解析不了
一律拒绝）——三种模式共用同一个裁决函数，依次检查、任一不过即拒绝：`llm`
段须为 mapping；`llm.models` 列表与 `multimodal_fallback.local` / `.remote`
两级逐一扫描能力字段（`max_context_length` / `max_input_tokens` /
`max_output_tokens`）缺项——同一个条目对象（YAML 别名）只计一次；读取与整段
校验经 loader 的公共纯函数入口（`load_config_structures` / `parse_config_text` /
`parse_llm_config_section`）；有缺项时先做**缺口条目之外**的缺陷裁决：把缺口
条目从段中摘除、并把「目标所指名字在 `models` 里的最后一个承载者是被摘除
的缺口条目」的角色绑定改指空名后的拷贝交加载器裁决。
这样做之所以可靠，条件有二：其一，容器的零输出规则按绑定读取条目名、
只读 `models`、并对重名取最后一个——名字最后由被摘除条目承载的绑定离开
缺口的数值无从裁决，改指空名（条目模型拒绝空名，空名必然不指向任何
保留条目，绑定按未绑定处理，补齐后的整段校验自会裁决它）；名字最后由
保留条目承载的绑定现在就能裁决、且与补齐后的裁决同值，原样保留（回退链
两级的名字不进这条规则）；字符串的条目名与绑定目标都按容器的同一形态
（去除首尾空白）比较，非字符串的绑定目标原样留给容器拒绝；绑定的角色名
一律留在拷贝里，未知角色照旧在首问之前被拒绝；其二，拒绝原因里的条目
下标经文件位置映射改写——加载器按它拿到的列表编号，拷贝内下标不是文件
位置。其余面：路由策略不引用条目、空 models 与缺级回退链均合法。拷贝被
拒即存在问询无法修复的缺陷，立即拒绝（未提问、未写盘）。其后再对**全部**
缺口条目统一做不可修复预检（一次过——任一条目不可修复即拒绝，端点
查询、查证提示与问询均不发生）：缺项以占位三元组（C = 2 / I = 1 / O = 1）
填满后按条目自身规则校验——无名条目、角色面被拒、校验失败落在问询够不着
的位置（三个能力字段之外的 name / roles / base_url / default_params 等，
或并不缺项的能力字段——回填只问缺项）都在首问前拒绝。最后，每个缺口
条目都按补齐后的形态原位复判一次：回填只问缺项、改不了已有数值——缺
的最大输出依次以 0 与最小可生成值（条目缺省 `max_tokens`，未设置时 1）
为候选拷贝、缺的最大输入取 1（承接 chat 的条目取组装地板 + 1）、缺的最
大上下文取足够大的占位数与补齐后输入 + 输出之和中的较大者（求和规则恒
有解），首个被加载器接受的候选拷贝即放行进入问询；全部候选被拒的条目
在首问前拒绝——已判明没有任何应答数值补得上它，拒绝原因取最后一个候
选的：输出缺项时候选依次为 0 与最小可生成值，最后一个候选能生成，它被
拒或是求和规则（输入 + 输出超过上下文），或是组装地板规则（承接 chat
的条目在册的最大输入不高于地板——回填改不了在册的数值）；输出已有时
候选唯一，原因就是它被拒的那条规则。
无缺项时整段经加载器校验——加载器拒绝的形态同样拒绝。
裁决的拒绝消息不点出来源：裁决对象既可能是盘上既有文件，也可能是将要
写盘的文本，来源由加载器拒绝里的路径或文本入口的标签给出。裁决通过即
返回缺口清单——问询可以开始；裁决不打印、不查端点、不写任何文件。

三种模式共用上述裁决。`--dry-run` 只报告缺项与裁决结果（不查端点、不问询、
不写任何文件）；dry-run 与非交互模式因此同样被「任何数值都无法修复」的
缺口条目（无名 / 角色面被拒 / 已有数值自身违规等）拦下——不再先返回缺口
清单。真实运行在写任何文件之前先裁决「将要留在盘上的 `config.yaml`」：
三件套先做成写入计划（`plan_config_files`——两个管理面文件的覆写确认都在
计划步问，所以一次注定被拒的运行也可能先问到 `extensions_config.json` 的
覆写），计划放行覆写时裁决对象是计划渲染的文本（`judge_back_fill_text`）、
覆写被拒时是盘上既有文件（`judge_back_fill_file`——既有内容与计划渲染一致
时按计划文本裁决，两者同文）；拒绝即以错误面退出 1——**一个文件都不写**；
裁决通过才按计划写盘（`apply_config_files`——`.env` 无条件写入，两个
管理面文件按放行标记写入），随后回填对盘上文件重申同一裁决再进入问询。
既有管理面文件读不了（无权限 / 非 UTF-8——无法与模板比对）时按「内容
相异」走覆写确认，不抛异常：覆写被拒即由 `judge_back_fill_file` 以解析
失败拒绝，与 dry-run 对同一文件的结果一致。
随后向全部缺口条目
的端点各发一次 `GET {base_url}/models`（`base_url` 与 `model` 读取自条目
规则校验后的条目对象——首尾空白被条目模型去除，与运行时读取同形；五秒
超时分别限 connect / read / write / pool 各步，**不是**整个请求的总上限；
无重试；条目**解析出密钥**时携带 `Authorization: Bearer`——解析即声明的
变量已设置或运行时兜底生效，仅声明变量而未解析到密钥时同样不携带；免鉴权
条目不读兜底），取 `id` 与条目 `model` 精确相等的模型卡上的
`max_model_len`——地址形态非法 / 端点不可达 / 错误状态 / 响应无法解析 /
模型不在列表 / 字段缺失或形态不可用都只表现为「端点未报告」；探测通道
自身的意外异常或结果数量不符同样按全部未报告降级，问询照常进行。查证
提示打印一次（说明已查询、
端点未报告时的两项人工查证途径）后，逐条目打印一行查证结果（报告数值或
未报告原因；密钥明文不出现在任何输出）。`max_context_length` 在端点报告时
以报告值预填——提示形如「`段 · 条目名 · max_context_length [端点报告 N：
回车采用，或输入其它整数]`」，空应答（回车）采用预填值、键入整数覆盖；
其余字段与端点未报告时的 `max_context_length` 照旧询问整数（非整数就地对
同一字段重询，上限内未得到整数即中止并点名该字段）。注入式应答（测试）中
`max_context_length` 的空串在端点报告时取预填值、端点未报告时按非整数
处理。补齐的条目再按注册表同一条目规则（`parse_model_entry` /
`LlmModelEntry.model_validate`）校验——预检与原位复判已拦下问询够不着的
失败，此处失败只剩本次键入的数值问题，整条目重询（预填值在重询轮再次
提供），连续三轮不过即中止。全部补齐后整段再经加载器校验——补齐后的
文件仍是加载器拒绝的形态时不写盘、以失败退出 1。

中止语义：裁决路径的拒绝（缺口之外缺陷 / 不可修复条目 / 已有数值自身
违规或排除了任何应答——没有任何候选拷贝能被接受 / 将要写盘的模板文本
或既有文件被加载器拒绝 / 既有文件读不了或解析不了）发生在写盘之前——
**三个文件一个都不写**；非交互模式遇到问询能修的
缺项时，另两个文件已写、`config.yaml` 保留，然后以缺项清单退出 1；问询
开始后的中止路径（非整数上限 / 条目校验上限 / 注入应答缺席 / EOF / 整段
校验不过）**不写 `config.yaml`、不建备份**——但 `.env` 与
`extensions_config.json` 已在回填前的写入步骤重写完毕（覆写确认契约见上）。
全部通过后：先写同目录临时文件（write + flush + fsync），再把原文件整份
复制为 `config.yaml.bak`（覆盖旧备份——保留原注释；临时写失败时旧备份
原样保留；备份复制同样经自身临时文件 + `os.replace` 原子换名——复制中断
不截断旧备份），最后 `os.replace` 原子换名写回 `yaml.safe_dump` 产物
（**文件内注释会丢失**，备份保留；写成功 / 失败均不留临时文件）；任一步
`OSError` 以失败报告返回——原文件字节不变、不留临时文件。
回填失败时向导以错误面报告并退出 1（盘面配置 loader 不认，不以
「配置已保存」收尾）。`--non-interactive` 模式发现缺项直接失败并列出条目
清单（无终端可问询）；注入式应答（测试）按 `"{条目名}.{字段名}"` 键取值，
缺席键视为该条目未填满并中止。

亲密通道（`LLM_INTIMATE_*`，默认关闭）的三个能力上限不走 config.yaml——
来自同前缀的三个 env 键 `LLM_INTIMATE_MAX_CONTEXT_LENGTH` /
`LLM_INTIMATE_MAX_INPUT_TOKENS` / `LLM_INTIMATE_MAX_OUTPUT_TOKENS`
（缺任一键按既有半配置路径处理：通道视为未启用 + 每进程一次 warning）。

## 示例三件套生成

```
cd backend && pixi run gen-examples
```

从 Pydantic 配置类内省生成 `backend/.env.example` / `config.example.yaml` / `extensions_config.example.json`（幂等 byte-stable——由 `test_config_examples_generation.py` 逐字节校验锁定）。示例数据单一真源：`LlmConfig.default_models()` / `ExtensionsConfig.default_tools()`，`search` 段 provider 示例由 `SearchProviderEntry` / `WebSearchSettings` 的 kind 缺省与代码默认物化。修改配置类后重新生成再提交。

## 测试与门禁

- 测试位置：`src/tests/unit/test_config_*.py`（settings / loader / section_admin / model_entry / model_resolver / llm_wire / multimodal_fallback / wizard / examples_generation，9 份）；LLM 注册表管理面的端到端契约在 `src/tests/unit/test_models_api.py`（见 [llm.md](llm.md) 注册表管理一节）；
- `test_config_section_admin.py` 锁基座缝契约（玩具节替身）：持久化 round-trip（未知顶层键保留 + 备份字节一致）/ 校验钩子零 I/O 副作用 / 原子写失败不留临时文件 / 重建失败内存回滚 / 备份轮换上限 / 写锁读改写串行化 / 不可解析既有文件拒绝覆写；
- 全部 `async def test_`；零真实配置（loader 测试经 `tmp_path` config_dir 注入；Settings 经 `build_isolated_settings` 显式值构造；向导经注入式应答）；
- 覆盖率（`pixi run coverage-gates` 实测）：harness/config 组 **96.4%**（section_admin 基座 + registry_admin 子类计入本组）；
- 运行：`cd backend && pixi run tests-unit` / `pixi run gen-examples` / `pixi run setup --help`。
