"""Pytest 根 conftest — 环境准备（所有测试目录共享）。

将环境变量设置与 ``sys.path`` 修正放在此根级 conftest，确保
``src/tests/``、``src/tests/integration/`` 以及
``src/packages/harness/**/tests/`` 下的测试在导入任何 ``app`` 或
``packages`` 模块前完成环境准备。

pytest 的 conftest 层级机制：根 conftest 先于子目录 conftest 加载，
因此此文件设置的环境变量在任何业务模块导入时已生效。

关键设计：
    - **测试配置完全独立**：Settings 全量 env 面逐键在此硬覆盖为测试
      专用安全值（硬覆盖而非
      setdefault，开发者 shell 导出的同名变量不得泄入测试），测试不
      依赖 ``.env`` / ``config.yaml`` 文件，可在任意 CWD 下运行。
    - **CWD 隔离（防真实配置泄漏）**：pydantic-settings 按相对路径
      ``.env`` 读取环境文件、config loader 按 CWD 发现 ``config.yaml``。
      本 conftest 在导入任何业务模块之前把 CWD 切换到一次性 scratch
      目录，使配置加载永远找不到真实配置文件（backend/.env、
      backend/config.yaml 均不在视野内）。coverage 数据文件在进程启动
      目录生成，不受 chdir 影响（coverage.py 在构造期固化绝对路径）；
      pytest 缓存按 rootdir 定位，同样不受影响。需要真实文件的测试用
      ``monkeypatch.chdir(tmp_path)`` 自行准备（会话结束时恢复到
      scratch 目录，无害）。
    - ``sys.path`` 确保 ``src/`` 在搜索路径上（与 pyproject.toml 的
      ``pythonpath=["src"]`` 一致，此处为防御性双重保障）；仓库根
      ``scripts/``（配置模板生成器）亦加入——byte-stable 测试按顶层
      模块名导入，与 ``pixi run gen-examples`` 执行口径一致。

用法约束：全部测试 ``async def test_``（asyncio_mode=auto；同步测试
棘轮零容忍，见根 scripts/count_sync_tests.py）。
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# 测试配置独立化：Settings 全量 env 面逐键硬覆盖为测试专用安全值。
# 必须在导入任何业务模块之前完成（pydantic-settings 在模块导入时读取
# 环境变量构造各子配置的缺省实例——环境变量优先级高于 .env 文件；聚合器
# 单例虽已改为首次访问时构造，读到的仍是这些导入期定型的子配置）。
# 全部使用硬赋值（os.environ[...] = ...）而非 setdefault：
# 开发者 shell 中残留的同名真实配置（如 DATABASE_TYPE=mysql）不得泄漏进测试。
# ---------------------------------------------------------------------------

# --- 服务（SERVER_ 前缀 → ServerConfig） ---
os.environ["SERVER_HOST"] = "127.0.0.1"
os.environ["SERVER_PORT"] = "8000"
os.environ["SERVER_WORKERS"] = "1"
os.environ["SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS"] = "3.0"
os.environ["SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS"] = "5.0"
os.environ["SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS"] = "10.0"
os.environ["SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS"] = "10.0"
# 配置节备份轮换保留份数（测试固定默认值——模块级构造的管理面持久化时
# 读取该键，开发者 shell 导出的同名真实配置不得泄入测试）
os.environ["SERVER_CONFIG_BACKUP_KEEP"] = "10"
# 七个环境变量名字段的键（SERVER_ADMIN_TOKEN_ENV / TELEGRAM_BOT_TOKEN_ENV /
# QQ_ACCESS_TOKEN_ENV / QQ_WEBHOOK_TOKEN_ENV / WECOM_SECRET_ENV /
# TOOLS_SANDBOX_TOKEN_ENV / TOOLS_BROWSER_SIDECAR_TOKEN_ENV，分节注释见各自
# 区块）逐键硬覆盖为非空名字——聚合器 Settings 的嵌套字段缺省实例在模块
# 导入期即固化，名字留空（含纯空白）会让本进程内的每一次 Settings 构造被
# 拒绝，整个 suite 无法分辨其他缺陷；必须看到留空名字的用例因此分两路：聚合
# 拒绝（把新构造的子配置装进 Settings）在进程内经 monkeypatch 留空；导入不
# 构造单例 / 首次访问拒绝 / 出厂模板可构造在子进程里以自建最小环境运行，
# 不继承本进程环境。开发者 shell 导出的同名变量同样不得泄入：SERVER_ADMIN_TOKEN_ENV
# 指向的变量名漂移会让鉴权矩阵读取的变量随之漂移。
os.environ["SERVER_ADMIN_TOKEN_ENV"] = "ADMIN_AUTH_TOKEN"
# 管理面 owner token（admin_token_env 默认指向的变量）——硬置空 = 测试
# 默认鉴权关闭（既有路由测试全量不受影响，S3 硬覆盖——开发者 shell
# 导出的真实 ADMIN_AUTH_TOKEN 不得泄入测试；鉴权矩阵测试按需
# monkeypatch 本变量）
os.environ["ADMIN_AUTH_TOKEN"] = ""

# --- 数据库（DATABASE_ 前缀 → DatabaseConfig；SeekDB 权威 / 测试 sqlite） ---
os.environ["DATABASE_TYPE"] = "sqlite"
os.environ["DATABASE_HOST"] = "localhost"
os.environ["DATABASE_PORT"] = "2881"
os.environ["DATABASE_NAME"] = "test_db"
os.environ["DATABASE_USER"] = "test_user"
os.environ["DATABASE_PASSWORD"] = "test_pass"
os.environ["DATABASE_POOL_SIZE"] = "5"
os.environ["DATABASE_MAX_OVERFLOW"] = "10"
os.environ["DATABASE_POOL_RECYCLE"] = "3600"
os.environ["DATABASE_POOL_PRE_PING"] = "true"

# --- 日志（LOG_ 前缀 → LogConfig；相对路径落在下方 scratch CWD 内，
#     永不触碰真实 logs/） ---
os.environ["LOG_LEVEL"] = "INFO"
os.environ["LOG_FILE"] = "logs/test-app.log"
os.environ["LOG_JSON_FILE"] = "logs/test-app.json.log"
os.environ["LOG_ROTATION"] = "1 day"
os.environ["LOG_RETENTION"] = "30 days"
os.environ["LOG_MODULE_LEVELS"] = ""
# 自定义文本格式模板（空串 = core 默认统一模板——测试不覆写格式）
os.environ["LOG_TEXT_FORMAT"] = ""
os.environ["LOG_COLORIZE_CONSOLE"] = "false"
# 异常 diagnose 开关（LogConfig.diagnose_exceptions env 面）——测试默认
# 关闭（与生产默认一致：traceback 不展示帧局部变量）
os.environ["LOG_DIAGNOSE_EXCEPTIONS"] = "false"

# --- 共享池（POOLS_ 前缀 → PoolsConfig） ---
os.environ["POOLS_THREAD_POOL_SIZE"] = "10"
os.environ["POOLS_HTTP_MAX_CONNECTIONS"] = "100"
os.environ["POOLS_HTTP_MAX_KEEPALIVE_CONNECTIONS"] = "20"
os.environ["POOLS_HTTP_CONNECT_TIMEOUT_SECONDS"] = "5.0"
os.environ["POOLS_HTTP_TIMEOUT_SECONDS"] = "30.0"
os.environ["POOLS_LLM_SEMAPHORE_LIMIT"] = "5"
os.environ["POOLS_LLM_REQUEST_TIMEOUT_SECONDS"] = "120"
os.environ["POOLS_CB_FAIL_MAX"] = "5"
os.environ["POOLS_CB_RESET_TIMEOUT_SECONDS"] = "60"

# --- LLM 默认端点（LLM_ 前缀 → LlmEndpointConfig；测试值不可触达真实端点） ---
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
os.environ["LLM_API_KEY"] = "test-only-llm-api-key"
os.environ["LLM_MODEL"] = "test-model"
# logprobs 传输旋钮（默认 20/20；空串 = 省略对应字段——测试固定默认值，
# 开发者 shell 导出的同名值不得泄入测试）
os.environ["LLM_TOP_LOGPROBS"] = "20"
os.environ["LLM_PROMPT_LOGPROBS"] = "20"
# 传输重试三值（网关构建传输 client 时消费——测试固定默认值，开发者
# shell 导出的同名值不得泄入测试）
os.environ["LLM_RETRY_ATTEMPTS"] = "3"
os.environ["LLM_RETRY_WAIT_SECONDS"] = "0.5"
os.environ["LLM_RETRY_AFTER_MAX_SECONDS"] = "30.0"
os.environ["LLM_DAILY_BUDGET_GLOBAL"] = "0"
os.environ["LLM_DAILY_BUDGET_PERSONA"] = "0"
# 兜底条目三个能力字段（LLM_MAX_*）——空串 = 未配置（兜底条目在测试下
# 关闭：注册表角色无条目的既有语义不变；需要端点配置的用例经 monkeypatch
# 注入自己的值）
os.environ["LLM_MAX_CONTEXT_LENGTH"] = ""
os.environ["LLM_MAX_INPUT_TOKENS"] = ""
os.environ["LLM_MAX_OUTPUT_TOKENS"] = ""

# --- 亲密回复独立通道（LLM_INTIMATE_ 前缀 → IntimateChannelConfig；默认关闭
#     → 测试零行为变更；S3 硬覆盖模式——裸构造 IntimateChannelConfig() 与
#     gateway 缺省通道在开发者 shell / 本地 .env 导出同名键时仍取测试值。
#     必填三项给测试专用值（api_key 不可触达真实端点）；温度给数值型测试值
#     （该字段可空，但空串 env 对 float 解析非法——裸构造缺省温度由本值
#     提供，需要「未注入温度」语义的用例显式传 temperature=None） ---
os.environ["LLM_INTIMATE_ENABLED"] = "false"
os.environ["LLM_INTIMATE_BASE_URL"] = "http://127.0.0.1:9/v1"
os.environ["LLM_INTIMATE_API_KEY"] = "test-only-llm-intimate-api-key"
os.environ["LLM_INTIMATE_MODEL"] = "test-intimate-model"
os.environ["LLM_INTIMATE_TEMPERATURE"] = "0.8"
os.environ["LLM_INTIMATE_MIN_INTIMACY_LEVEL"] = "2"
# 三个能力字段（LLM_INTIMATE_MAX_*）——与注册表条目同规则（I + O ≤ C），
# 测试值满足规则；缺失即通道按半配置处理（必填项之一）
os.environ["LLM_INTIMATE_MAX_CONTEXT_LENGTH"] = "131072"
os.environ["LLM_INTIMATE_MAX_INPUT_TOKENS"] = "122880"
os.environ["LLM_INTIMATE_MAX_OUTPUT_TOKENS"] = "8192"

# --- SeekDB 检索存储（SEEKDB_ 前缀 → SeekDBSettings；默认关闭 → 测试恒走
#     SQLite 回退存储，零真实连接；S3 硬覆盖模式——开发者 shell 导出的
#     同名真实配置不得泄入测试） ---
os.environ["SEEKDB_ENABLED"] = "false"
os.environ["SEEKDB_HOST"] = "localhost"
os.environ["SEEKDB_PORT"] = "2881"
os.environ["SEEKDB_USER"] = "test_user"
os.environ["SEEKDB_PASSWORD_ENV"] = "SEEKDB_TEST_PASSWORD"
os.environ["SEEKDB_DATABASE"] = "test_seekdb"
os.environ["SEEKDB_VECTOR_DIM"] = "1024"
os.environ["SEEKDB_POOL_MIN"] = "1"
os.environ["SEEKDB_POOL_MAX"] = "2"
os.environ["SEEKDB_ANALYZE_ROW_THRESHOLD"] = "10000"
os.environ["SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS"] = "60.0"
# 密码本值（password_env 指向的变量 + 默认变量名——测试专用值，
# 不可触达真实实例；单测经假池消费，永不真实连接）
os.environ["SEEKDB_PASSWORD"] = "test-only-seekdb-password"
# SEEKDB_TEST_PASSWORD 例外（S4 真引擎套件）：该变量名同时是 SeekDB 真引擎
# 强制套件（src/tests/integration_seekdb/）的显式测试服务 env 面（runner
# 注入：CI service container env / 本地 pixi tests-seekdb 任务 env）。runner
# 已显式提供 SEEKDB_TEST_URL（套件门控变量）时保留注入值（空密码 = 本地
# 容器 root 空密码形态，合法）；未提供时维持下方硬覆盖哨兵值。套件本身
# 只读 SEEKDB_TEST_*（显式配置-only，见其 conftest docstring）——本例外
# 不影响单测：单测恒 SEEKDB_ENABLED=false 零真实连接，且消费该变量的
# 单测均经 monkeypatch 注入自己的值。
if "SEEKDB_TEST_URL" not in os.environ:
    os.environ["SEEKDB_TEST_PASSWORD"] = "test-only-seekdb-password"

# --- 通道公共容量（CHANNEL_ 前缀 → ChannelCommonSettings；默认值硬覆盖——
#     测试构造的 runner / 去重窗 / 附件帽与开发者 shell 导出的同名真实配置
#     无关；单测构造面显式传值，默认值面由本块锁定） ---
os.environ["CHANNEL_DEDUP_WINDOW_SIZE"] = "1024"
os.environ["CHANNEL_INBOUND_QUEUE_SIZE"] = "64"
os.environ["CHANNEL_INBOUND_WORKER_COUNT"] = "2"
os.environ["CHANNEL_STATS_INTERVAL_MS"] = "60000"
os.environ["CHANNEL_MEDIA_MAX_REDIRECTS"] = "3"
os.environ["CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES"] = "8388608"

# --- Telegram 通道（TELEGRAM_ 前缀 → TelegramSettings；默认关闭 → 测试零
#     真实连接；S3 硬覆盖模式——开发者 shell 导出的同名真实配置不得泄入
#     测试。bot token 经 TELEGRAM_TEST_BOT_TOKEN 间接——测试专用值，
#     不可触达真实 bot；单测经 MockTransport / fake 消费，永不真实连接） ---
os.environ["TELEGRAM_ENABLED"] = "false"
os.environ["TELEGRAM_BOT_TOKEN_ENV"] = "TELEGRAM_TEST_BOT_TOKEN"
os.environ["TELEGRAM_API_BASE"] = "https://api.telegram.org"
os.environ["TELEGRAM_POLL_TIMEOUT_SECONDS"] = "25"
os.environ["TELEGRAM_OWNER_CHAT_ID"] = ""
os.environ["TELEGRAM_BACKOFF_BASE_SECONDS"] = "1.0"
os.environ["TELEGRAM_BACKOFF_MAX_SECONDS"] = "60.0"
os.environ["TELEGRAM_RETRY_AFTER_MIN_SECONDS"] = "1.0"
os.environ["TELEGRAM_RETRY_AFTER_MAX_SECONDS"] = "30.0"
os.environ["TELEGRAM_RETRY_ATTEMPTS"] = "2"
os.environ["TELEGRAM_RETRY_BUDGET_SECONDS"] = "30.0"
os.environ["TELEGRAM_STATE_DIR"] = "data/channels"
# token 本值（bot_token_env 指向的变量 + 默认变量名——测试专用值）
os.environ["TELEGRAM_TEST_BOT_TOKEN"] = "test-only-telegram-bot-token"
os.environ["TELEGRAM_BOT_TOKEN"] = "test-only-telegram-bot-token"

# --- QQ 通道（QQ_ 前缀 → QqChannelSettings；默认关闭 → 测试零真实连接；
#     S3 硬覆盖模式——开发者 shell 导出的同名真实配置不得泄入测试。双
#     token 间接：出站 access token 经 QQ_TEST_ACCESS_TOKEN（NapCat HTTP
#     API 鉴权）；入站 webhook token 经 QQ_TEST_WEBHOOK_TOKEN（上报校验
#     ——默认非空 = 测试默认开启入站鉴权，鉴权矩阵按需 monkeypatch）；
#     单测经 MockTransport / fake 消费，永不真实连接） ---
os.environ["QQ_ENABLED"] = "false"
os.environ["QQ_HTTP_API_BASE_URL"] = "http://127.0.0.1:3000"
os.environ["QQ_ACCESS_TOKEN_ENV"] = "QQ_TEST_ACCESS_TOKEN"
os.environ["QQ_WEBHOOK_TOKEN_ENV"] = "QQ_TEST_WEBHOOK_TOKEN"
os.environ["QQ_REQUEST_TIMEOUT_SECONDS"] = "15"
os.environ["QQ_MAX_BODY_BYTES"] = "8388608"
# 双 token 本值（指向的变量 + 默认变量名——测试专用值，不可触达真实 NapCat）
os.environ["QQ_TEST_ACCESS_TOKEN"] = "test-only-qq-access-token"
os.environ["QQ_ACCESS_TOKEN"] = "test-only-qq-access-token"
os.environ["QQ_TEST_WEBHOOK_TOKEN"] = "test-only-qq-webhook-token"
os.environ["QQ_WEBHOOK_TOKEN"] = "test-only-qq-webhook-token"

# --- 企业微信智能机器人长连接（WECOM_ 前缀 → WecomChannelSettings；默认关闭
#     → 测试零 WebSocket 连接 / 零后台任务；S3 硬覆盖模式——开发者 shell 导出的
#     同名真实配置不得泄入测试。Secret 经 WECOM_TEST_SECRET 间接（长连接专用
#     密钥，与回调 Token 不同源）——测试专用值，不可触达真实机器人；单测经
#     fake 连接消费，永不真实连接） ---
os.environ["WECOM_ENABLED"] = "false"
os.environ["WECOM_BOT_ID"] = ""
os.environ["WECOM_SECRET_ENV"] = "WECOM_TEST_SECRET"
os.environ["WECOM_WS_ENDPOINT"] = "wss://openws.work.weixin.qq.com"
os.environ["WECOM_REQUEST_TIMEOUT_SECONDS"] = "15"
os.environ["WECOM_HEARTBEAT_INTERVAL_SECONDS"] = "30"
os.environ["WECOM_HEARTBEAT_TIMEOUT_SECONDS"] = "10"
os.environ["WECOM_OPEN_TIMEOUT_SECONDS"] = "10"
os.environ["WECOM_BACKOFF_BASE_SECONDS"] = "1.0"
os.environ["WECOM_BACKOFF_MAX_SECONDS"] = "60.0"
os.environ["WECOM_BACKOFF_JITTER_RATIO"] = "0.3"
os.environ["WECOM_REPLY_WINDOW_SECONDS"] = "86400"
# 密钥本值（secret_env 指向的变量 + 默认变量名——测试专用值）
os.environ["WECOM_TEST_SECRET"] = "test-only-wecom-secret"
os.environ["WECOM_SECRET"] = "test-only-wecom-secret"

# --- 抖音 web 通道（DOUYIN_ 前缀 → DouyinChannelSettings；默认关闭 → 测试零
#     轮询任务 / 零页面操作；S3 硬覆盖模式——开发者 shell 导出的同名真实配置
#     不得泄入测试。登录态是浏览器 sidecar 的 profile cookie，本分节没有独立
#     密钥键） ---
os.environ["DOUYIN_ENABLED"] = "false"
os.environ["DOUYIN_CHAT_URL"] = ""
os.environ["DOUYIN_CONVERSATION_ID"] = ""
os.environ["DOUYIN_POLL_INTERVAL_SECONDS"] = "5"
os.environ["DOUYIN_MAX_MESSAGES_PER_POLL"] = "20"
os.environ["DOUYIN_EVALUATE_MAX_CHARS"] = "262144"
os.environ["DOUYIN_EVALUATE_TIMEOUT_MS"] = "15000"
os.environ["DOUYIN_BACKOFF_BASE_SECONDS"] = "2.0"
os.environ["DOUYIN_BACKOFF_MAX_SECONDS"] = "60.0"

# --- GUI 微信实验轨（WECHAT_GUI_ 前缀 → WechatGuiSettings；默认关闭 → 测试
#     零沙盒请求 / 零后台任务；S3 硬覆盖模式——开发者 shell 导出的同名真实
#     配置不得泄入测试。token 直接配置（SecretStr）——测试专用值；联系人
#     数组为空 = 无轮询目标；单测经 fake 客户端 / fake 视觉网关消费，永不
#     触达真实沙盒） ---
os.environ["WECHAT_GUI_ENABLED"] = "false"
os.environ["WECHAT_GUI_SANDBOX_URL"] = "http://127.0.0.1:8090"
os.environ["WECHAT_GUI_TOKEN"] = ""
os.environ["WECHAT_GUI_POLL_INTERVAL_SECONDS"] = "5"
os.environ["WECHAT_GUI_REQUEST_TIMEOUT_SECONDS"] = "15"
os.environ["WECHAT_GUI_BACKOFF_BASE_SECONDS"] = "2.0"
os.environ["WECHAT_GUI_BACKOFF_MAX_SECONDS"] = "60.0"
os.environ["WECHAT_GUI_MAX_MESSAGES_PER_POLL"] = "20"
os.environ["WECHAT_GUI_CONTACTS_JSON"] = "[]"
os.environ["WECHAT_GUI_VLM_ENTRY"] = ""
os.environ["WECHAT_GUI_TITLE_MISMATCH_ACTION"] = "skip"
os.environ["WECHAT_GUI_TITLE_MISMATCH_DISABLE_AFTER"] = "3"

# --- SmsForwarder 短信 / 通知转发通道（SMS_FORWARDER_ 前缀 →
#     SmsForwarderChannelSettings；默认关闭 → 测试零真实手机端 / 零后台任务；
#     S3 硬覆盖模式——开发者 shell 导出的同名真实配置不得泄入测试。token
#     直接配置（SecretStr）——非空 = 测试默认开启入站鉴权，鉴权矩阵按需
#     覆写；属主清单默认空 = 全部发送者按 peer 落档） ---
os.environ["SMS_FORWARDER_ENABLED"] = "false"
os.environ["SMS_FORWARDER_TOKEN"] = "test-only-sms-forwarder-token"
os.environ["SMS_FORWARDER_NOTIFICATIONS_ENABLED"] = "false"
os.environ["SMS_FORWARDER_OWNER_NUMBERS"] = ""
os.environ["SMS_FORWARDER_MAX_BODY_BYTES"] = "65536"
os.environ["SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS"] = "120000"

# --- WhatsApp Cloud API 通道（WHATSAPP_ 前缀 → WhatsAppChannelSettings；
#     默认关闭 → 测试零真实 Meta 连接 / 零后台任务；S3 硬覆盖模式——开发者
#     shell 导出的同名真实配置不得泄入测试。三份 SecretStr 凭据 + 企业号码
#     ID 全部给测试专用值（生产 fail-closed 矩阵按需覆写）；单测经
#     MockTransport / fake 消费，永不真实连接） ---
os.environ["WHATSAPP_ENABLED"] = "false"
os.environ["WHATSAPP_VERIFY_TOKEN"] = "test-only-whatsapp-verify-token"
os.environ["WHATSAPP_APP_SECRET"] = "test-only-whatsapp-app-secret"
os.environ["WHATSAPP_ACCESS_TOKEN"] = "test-only-whatsapp-access-token"
os.environ["WHATSAPP_PHONE_NUMBER_ID"] = "test-only-whatsapp-phone-number-id"
os.environ["WHATSAPP_API_VERSION"] = "v21.0"
os.environ["WHATSAPP_API_BASE"] = "https://graph.facebook.com"
os.environ["WHATSAPP_OWNER_NUMBERS"] = ""
os.environ["WHATSAPP_MAX_BODY_BYTES"] = "65536"
os.environ["WHATSAPP_REQUEST_TIMEOUT_SECONDS"] = "15"

# --- 值班轮（DUTY_ 前缀 → DutySettings；默认关闭 → 测试零调度副作用；
#     S3 硬覆盖模式——开发者 shell 导出的同名真实配置不得泄入测试） ---
os.environ["DUTY_ENABLED"] = "false"
os.environ["DUTY_DAILY_AT"] = "22:00"
os.environ["DUTY_MAX_TOOL_STEPS"] = "8"
os.environ["DUTY_REPORT_TO_OWNER"] = "true"
os.environ["DUTY_CHARTER_TEXT"] = ""

# --- 梦境调度（DREAM_SCHEDULE_ 前缀 → DreamScheduleSettings；默认关闭
#     → 测试零调度副作用；S3 硬覆盖模式） ---
os.environ["DREAM_SCHEDULE_ENABLED"] = "false"
os.environ["DREAM_SCHEDULE_DAILY_AT"] = "03:00"

# --- 中央调度器（SCHEDULER_ 前缀 → SchedulerSettings；S3 硬覆盖模式） ---
os.environ["SCHEDULER_TICK_SECONDS"] = "1.0"
os.environ["SCHEDULER_DRAIN_TIMEOUT_SECONDS"] = "5.0"

# --- 提醒投递（REMINDER_ 前缀 → ReminderSettings；S3 硬覆盖模式——
#     开发者 shell 导出的同名真实配置不得泄入测试。三值与生产默认同值，
#     提醒装配测试显式注入隔离 Settings，不依赖本全局值） ---
os.environ["REMINDER_DELIVERY_FAILURE_LIMIT"] = "3"
os.environ["REMINDER_SCAN_BATCH_LIMIT"] = "100"
os.environ["REMINDER_SCAN_INTERVAL_SECONDS"] = "60.0"

# --- 工具沙盒（TOOLS_SANDBOX_ 前缀 → ToolsSandboxSettings；默认关闭 →
#     测试零沙盒探测 / 零真实连接；S3 硬覆盖模式——开发者 shell 导出的
#     同名真实配置不得泄入测试。token 经 SANDBOX_TEST_TOKEN 间接——测试
#     专用值，不可触达真实沙盒；单测经 MockTransport / fake 消费，永不
#     真实连接） ---
os.environ["TOOLS_SANDBOX_ENABLED"] = "false"
os.environ["TOOLS_SANDBOX_BASE_URL"] = "http://127.0.0.1:8765"
os.environ["TOOLS_SANDBOX_TOKEN_ENV"] = "SANDBOX_TEST_TOKEN"
os.environ["TOOLS_SANDBOX_REQUEST_TIMEOUT_SECONDS"] = "15"
# token 本值（token_env 指向的变量 + 默认变量名——测试专用值）
os.environ["SANDBOX_TEST_TOKEN"] = "test-only-sandbox-token"
os.environ["SANDBOX_TOKEN"] = "test-only-sandbox-token"

# --- 浏览器 sidecar（TOOLS_BROWSER_SIDECAR_ 前缀 → ToolsBrowserSidecarSettings；
#     默认关闭 → 测试零 sidecar 探测 / 零真实连接；S3 硬覆盖模式——开发者
#     shell 导出的同名真实配置不得泄入测试。token 经
#     BROWSER_SIDECAR_TEST_TOKEN 间接——测试专用值，不可触达真实 sidecar；
#     单测经 MockTransport / fake 消费，永不真实连接） ---
os.environ["TOOLS_BROWSER_SIDECAR_ENABLED"] = "false"
os.environ["TOOLS_BROWSER_SIDECAR_BASE_URL"] = "http://127.0.0.1:8766"
os.environ["TOOLS_BROWSER_SIDECAR_TOKEN_ENV"] = "BROWSER_SIDECAR_TEST_TOKEN"
os.environ["TOOLS_BROWSER_SIDECAR_REQUEST_TIMEOUT_SECONDS"] = "30"
# token 本值（token_env 指向的变量 + 默认变量名——测试专用值）
os.environ["BROWSER_SIDECAR_TEST_TOKEN"] = "test-only-browser-sidecar-token"
os.environ["BROWSER_SIDECAR_TOKEN"] = "test-only-browser-sidecar-token"

# --- 语音域（VOICE_TTS_ / VOICE_ASR_ 前缀 → TtsSettings / AsrSettings；
#     默认关闭 → 测试零真实连接（voice 服务为部署机外部本地进程）；
#     S3 硬覆盖模式——开发者 shell 导出的同名真实配置不得泄入测试；
#     单测经 MockTransport / fake 消费，永不触达真实模型服务） ---
os.environ["VOICE_TTS_ENABLED"] = "false"
os.environ["VOICE_TTS_BASE_URL"] = "http://127.0.0.1:9880"
os.environ["VOICE_TTS_MODEL_ENTRY"] = "cosyvoice3"
os.environ["VOICE_TTS_REQUEST_TIMEOUT_SECONDS"] = "30"
os.environ["VOICE_TTS_DEFAULT_SPEAKER"] = "中文女"
os.environ["VOICE_TTS_DEFAULT_SPEED"] = "1.0"
os.environ["VOICE_TTS_TEXT_MAX_CHARS"] = "500"
os.environ["TTS_DAILY_BUDGET_GLOBAL"] = "0"
os.environ["TTS_DAILY_BUDGET_PERSONA"] = "0"
os.environ["VOICE_ASR_ENABLED"] = "false"
os.environ["VOICE_ASR_BASE_URL"] = "http://127.0.0.1:8082"
os.environ["VOICE_ASR_MODEL_ENTRY"] = "qwen3-asr-0.6b"
os.environ["VOICE_ASR_REQUEST_TIMEOUT_SECONDS"] = "60"
os.environ["VOICE_ASR_LANGUAGE"] = ""
os.environ["ASR_DAILY_BUDGET_GLOBAL"] = "0"
os.environ["ASR_DAILY_BUDGET_PERSONA"] = "0"
# 上传上限（与生产默认同值——字节精确边界测试经 app.state.settings
# 注入小上限隔离驱动，不依赖本全局值）
os.environ["VOICE_ASR_MAX_UPLOAD_BYTES"] = "26214400"
# 流式通道（双轨默认关闭——测试零真实 WebSocket 连接；流式用例经注入
# fake 传输 / fake 客户端驱动，不依赖这些全局值，但硬覆盖防开发者 shell
# 导出的真实端点 / 开关泄入裸构造）
os.environ["VOICE_ASR_STREAMING_ENABLED"] = "false"
os.environ["VOICE_ASR_STREAMING_BASE_URL"] = "ws://127.0.0.1:8082/v1/realtime"
os.environ["VOICE_ASR_STREAMING_MODEL"] = "qwen3-asr-flash-realtime"
os.environ["VOICE_ASR_STREAMING_TIMEOUT_SECONDS"] = "5.0"
os.environ["VOICE_ASR_STREAM_SEND_QUEUE_MAX"] = "32"
os.environ["VOICE_ASR_STREAM_CLOSE_TIMEOUT_SECONDS"] = "1.0"
os.environ["VOICE_TTS_STREAMING_ENABLED"] = "false"
os.environ["VOICE_TTS_STREAMING_BASE_URL"] = "ws://127.0.0.1:9880/realtime"
os.environ["VOICE_TTS_STREAMING_MODEL"] = "cosyvoice3"
os.environ["VOICE_TTS_STREAMING_TIMEOUT_SECONDS"] = "10.0"
os.environ["VOICE_TTS_STREAMING_SAMPLE_RATE_HZ"] = "24000"

# --- 实时语音全双工会话（REALTIME_VOICE_ 前缀 → RealtimeVoiceSettings；
#     默认关闭 → WS 端点拒绝连接、零音频资源；S3 硬覆盖模式——开发者
#     shell 导出的同名真实配置不得泄入测试。ASR / TTS 沿用 VOICE_* 分节
#     开关（会话单测经注入 fake 服务消费，永不触达真实模型服务） ---
os.environ["REALTIME_VOICE_ENABLED"] = "false"
os.environ["REALTIME_VOICE_SAMPLE_RATE_HZ"] = "16000"
os.environ["REALTIME_VOICE_CHANNELS"] = "1"
os.environ["REALTIME_VOICE_VAD_SPEECH_RMS_THRESHOLD"] = "0.06"
os.environ["REALTIME_VOICE_VAD_SILENCE_RMS_THRESHOLD"] = "0.03"
os.environ["REALTIME_VOICE_VAD_START_CONSECUTIVE_FRAMES"] = "3"
os.environ["REALTIME_VOICE_VAD_MIN_SPEECH_MS"] = "300"
os.environ["REALTIME_VOICE_VAD_SILENCE_END_MS"] = "700"
os.environ["REALTIME_VOICE_VAD_MAX_SEGMENT_MS"] = "15000"
os.environ["REALTIME_VOICE_PARTIAL_TRANSCRIPT_INTERVAL_MS"] = "800"
os.environ["REALTIME_VOICE_PARTIAL_MIN_SPEECH_MS"] = "600"
os.environ["REALTIME_VOICE_SENTENCE_MAX_CHARS"] = "80"
os.environ["REALTIME_VOICE_TTS_CHUNK_BYTES"] = "16384"
os.environ["REALTIME_VOICE_TTS_QUEUE_MAX"] = "32"
os.environ["REALTIME_VOICE_AUDIO_QUEUE_MAX_CHUNKS"] = "64"
os.environ["REALTIME_VOICE_AUDIO_BATCH_MAX_CHUNKS"] = "8"
os.environ["REALTIME_VOICE_MAX_SESSION_MS"] = "600000"
os.environ["REALTIME_VOICE_IDLE_TIMEOUT_MS"] = "60000"
os.environ["REALTIME_VOICE_HEARTBEAT_INTERVAL_MS"] = "15000"
os.environ["REALTIME_VOICE_BARGE_IN_ENABLED"] = "true"
os.environ["REALTIME_VOICE_AEC_ENABLED"] = "true"
os.environ["REALTIME_VOICE_MAX_SESSIONS"] = "2"
os.environ["REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS"] = "2000"
os.environ["REALTIME_VOICE_STREAM_CONNECT_BUFFER_FRAMES"] = "50"

# --- 看图（LOOK_AT_ 前缀 → LookAtSettings；请求校验运行时重建设置类
#     读生效值——开发者 shell 导出的同名真实配置不得泄入测试；两值与
#     生产默认同值，越界拒绝测试经 monkeypatch 显式覆盖注入小上限，
#     不依赖本全局值） ---
os.environ["LOOK_AT_IMAGE_MAX_BYTES"] = "10485760"
os.environ["LOOK_AT_QUESTION_MAX_CHARS"] = "200"

# --- 联网搜索（SEARCH_ 前缀 → WebSearchSettings；默认关闭 → 测试零真实
#     连接（搜索 provider 为外部 API）；S3 硬覆盖模式——开发者 shell
#     导出的同名真实配置不得泄入测试。api_key_env 间接键（示例条目默认
#     指向的 SEARCH_BOCHA_API_KEY / SEARCH_ZHIPU_API_KEY）同节硬覆盖为
#     测试专用值——单测经 MockTransport 消费，永不触达真实端点；示例
#     模板（.env.example）侧该类含 api_key 字样键按敏感键守卫留空） ---
os.environ["SEARCH_ENABLED"] = "false"
os.environ["SEARCH_TOOL_ENABLED"] = "false"
os.environ["SEARCH_DAILY_BUDGET_PER_PERSONA"] = "50"
os.environ["SEARCH_DAILY_BUDGET_GLOBAL"] = "200"
os.environ["SEARCH_COOLDOWN_SECONDS"] = "60"
# api_key_env 间接键本值（测试专用值，不可触达真实搜索账号）
os.environ["SEARCH_BOCHA_API_KEY"] = "test-only-bocha-api-key"
os.environ["SEARCH_ZHIPU_API_KEY"] = "test-only-zhipu-api-key"

# --- 拟人节律层（RHYTHM_ 前缀 → RhythmSettings；默认关闭 → 测试零节律
#     副作用；S3 硬覆盖模式——开发者 shell 导出的同名真实配置不得泄入
#     测试。naive 本地墙钟约定（scheduler daily_at 同先例）；作息值与
#     生产默认同值——核心函数测试自注时刻，不依赖本全局值） ---
os.environ["RHYTHM_ENABLED"] = "false"
os.environ["RHYTHM_BEDTIME"] = "23:30"
os.environ["RHYTHM_WAKE_TIME"] = "08:00"
os.environ["RHYTHM_TIMEZONE_NOTE"] = "naive-local"
os.environ["RHYTHM_REPLY_DELAY_MIN_MS"] = "1500"
os.environ["RHYTHM_REPLY_DELAY_MAX_MS"] = "45000"
os.environ["RHYTHM_TYPING_SPEED_MS_PER_CHAR"] = "45"
os.environ["RHYTHM_TYPING_BASE_MS"] = "800"
os.environ["RHYTHM_TYPING_DURATION_CAP_MS"] = "8000"
os.environ["RHYTHM_BURST_PROBABILITY"] = "0.12"

# --- 心流门控（FLOW_ 前缀 → FlowGateSettings；默认关闭 → 测试零延迟排程
#     副作用；S3 硬覆盖模式——开发者 shell / 本地 .env 导出的同名真实配置
#     不得泄入测试。判定矩阵用例全部显式注入时刻与状态，不依赖本全局值） ---
os.environ["FLOW_ENABLED"] = "false"
os.environ["FLOW_BURST_WINDOW_MS"] = "4000"
os.environ["FLOW_BURST_COUNT"] = "3"
os.environ["FLOW_MERGE_QUIET_MS"] = "2500"
os.environ["FLOW_MERGE_MAX_MESSAGES"] = "5"
os.environ["FLOW_MIN_REPLY_GAP_MS"] = "1200"
os.environ["FLOW_BACKLOG_DEFER_THRESHOLD"] = "6"
os.environ["FLOW_BACKLOG_DEFER_STEP_MS"] = "8000"
os.environ["FLOW_BACKLOG_DEFER_MAX_MS"] = "90000"
os.environ["FLOW_PENDING_GRACE_MS"] = "60000"
os.environ["FLOW_ARRIVAL_HISTORY_LIMIT"] = "32"
os.environ["FLOW_BUFFERED_TEXT_LIMIT"] = "32"

# --- 群聊多人格（GROUP_PERSONA_ 前缀 → GroupPersonaSettings；默认关闭 →
#     测试零轮转副作用；S3 硬覆盖模式——本地 .env 同名键不得泄入测试） ---
os.environ["GROUP_PERSONA_ENABLED"] = "false"
os.environ["GROUP_PERSONA_MAX_RESPONDERS"] = "1"
os.environ["GROUP_PERSONA_COOLDOWN_MS"] = "60000"

# --- 声纹档案（VOICEPRINT_ 前缀 → VoiceprintSettings；默认关闭 + 提供方
#     空串 → 测试零真实向量服务连接；S3 硬覆盖模式——裸构造
#     VoiceprintSettings() 与 app 级 Settings 在开发者本地 .env 存在同名键
#     时仍取测试值。上传上限与生产默认同值（字节边界用例经构造注入隔离） ---
os.environ["VOICEPRINT_ENABLED"] = "false"
os.environ["VOICEPRINT_EMBEDDING_BASE_URL"] = ""
os.environ["VOICEPRINT_EMBEDDING_PATH"] = "/embedding"
os.environ["VOICEPRINT_EMBEDDING_MODEL"] = "voiceprint-embedding"
os.environ["VOICEPRINT_REQUEST_TIMEOUT_SECONDS"] = "30.0"
os.environ["VOICEPRINT_SIMILARITY_THRESHOLD"] = "0.75"
os.environ["VOICEPRINT_MIN_SAMPLES"] = "3"
os.environ["VOICEPRINT_MAX_SAMPLES"] = "20"
os.environ["VOICEPRINT_MIN_SAMPLE_DURATION_MS"] = "1500"
os.environ["VOICEPRINT_MIN_VERIFY_DURATION_MS"] = "1000"
os.environ["VOICEPRINT_MIN_SAMPLE_RATE_HZ"] = "8000"
os.environ["VOICEPRINT_MAX_UPLOAD_BYTES"] = "10485760"
os.environ["VOICEPRINT_MAX_BATCH_SAMPLES"] = "20"
os.environ["VOICEPRINT_RETENTION_DAYS"] = "365"
os.environ["VOICEPRINT_STORAGE_DIR"] = "data/voiceprints"
os.environ["VOICEPRINT_DAILY_BUDGET_GLOBAL"] = "0"
os.environ["VOICEPRINT_DAILY_BUDGET_PERSONA"] = "0"

# --- 表情包库（STICKER_ 前缀 → StickerSettings；默认关闭 → 测试零文件落盘
#     / 零通道桥副作用；S3 硬覆盖模式——裸构造 StickerSettings() 与 app 级
#     Settings 在开发者本地 .env 存在同名键时仍取测试值。通道回表情开关保持
#     生产默认（仅 STICKER_ENABLED=true 时生效） ---
os.environ["STICKER_ENABLED"] = "false"
os.environ["STICKER_STORAGE_DIR"] = "data/stickers"
os.environ["STICKER_MAX_UPLOAD_BYTES"] = "5242880"
os.environ["STICKER_MAX_TAGS"] = "8"
os.environ["STICKER_TAG_MAX_LENGTH"] = "24"
os.environ["STICKER_DESCRIPTION_MAX_LENGTH"] = "500"
os.environ["STICKER_SOURCE_NOTE_MAX_LENGTH"] = "512"
os.environ["STICKER_MAX_BATCH_ITEMS"] = "20"
os.environ["STICKER_CHANNEL_REPLY_ENABLED"] = "true"

# --- 意图快径（INTENT_ 前缀 → IntentSettings；默认开启（纯本地零成本——
#     与 search 等外部成本面开关相反）；S3 硬覆盖模式。快径仅在通道路径
#     注入（CLI / duty 不注入）——既有测试面构造 ChatService 时不带快径
#     面，行为零变化；快径链路测试自注入 fake rng / sleep 面） ---
os.environ["INTENT_ENABLED"] = "true"
os.environ["INTENT_SHORTCUT_DELAY_MIN_MS"] = "800"
os.environ["INTENT_SHORTCUT_DELAY_MAX_MS"] = "1500"

# --- 轻情绪引擎（EMOTION_ 前缀 → EmotionSettings；默认开启（纯本地零成本
#     ——情绪状态由协议解析驱动）；S3 硬覆盖模式——裸构造 EmotionSettings()
#     与 app 级 Settings 在开发者 shell / 本地 .env 导出同名键时仍取测试值。
#     数值与生产默认同值——核心算法测试显式注入状态与时刻，不依赖本全局值） ---
os.environ["EMOTION_ENABLED"] = "true"
os.environ["EMOTION_DECAY_HALF_LIFE_MS"] = "21600000"
os.environ["EMOTION_NEUTRAL_BASELINE"] = "0.5"
os.environ["EMOTION_SUMMARY_THRESHOLD"] = "0.15"

# --- 提示词注入防御（INJECTION_ 前缀 → InjectionGuardSettings；默认开启
#     （纯本地文本处理——结构隔离与检测零外部依赖）；S3 硬覆盖模式——裸构造
#     InjectionGuardSettings() 与 ChatService / SwipeService 的缺省防御面在
#     开发者 shell / 本地 .env 导出同名键时仍取测试值。阈值与风格保持生产
#     缺省——检测矩阵与红队用例显式注入自己的配置，不依赖本全局值） ---
os.environ["INJECTION_ENABLED"] = "true"
os.environ["INJECTION_COUNTER_STYLE"] = "sassy"
os.environ["INJECTION_THRESHOLD"] = "2.0"
os.environ["INJECTION_ANTI_INJECTION_HINT"] = "true"

# --- 人格输出合规守卫（COMPLIANCE_ 前缀 → ComplianceGuardSettings；默认开启
#     （检测为纯本地文本处理，命中代价是一次强化重试）；S3 硬覆盖模式——裸
#     构造 ComplianceGuardSettings() 与 ChatService 的缺省守卫面在开发者
#     shell / 本地 .env 导出同名键时仍取测试值。阈值 / 增量 / 重试次数保持
#     生产缺省——守卫用例显式注入自己的配置，不依赖本全局值） ---
os.environ["COMPLIANCE_ENABLED"] = "true"
os.environ["COMPLIANCE_THRESHOLD"] = "2.0"
os.environ["COMPLIANCE_TEMPERATURE_BUMP"] = "0.2"
os.environ["COMPLIANCE_MAX_RETRIES"] = "1"

# --- 对话组装注入块帽（COMPOSE_BLOCK_ 前缀 → ComposeBlockSettings；缺省等于
#     内置值（行为零变更）；硬覆盖模式——裸构造 ComposeBlockSettings() 与
#     ChatService / SwipeService / 配置容器的缺省帽面在开发者 shell / 本地 .env
#     导出同名键时仍取测试值。五个帽保持生产缺省——组装用例显式注入自己的
#     配置对象，不依赖本全局值） ---
os.environ["COMPOSE_BLOCK_DIRECTIVES_MAX_CHARS"] = "2000"
os.environ["COMPOSE_BLOCK_FACTS_MAX_CHARS"] = "1500"
os.environ["COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS"] = "8192"
os.environ["COMPOSE_BLOCK_RELATIONSHIP_MAX_CHARS"] = "1200"
os.environ["COMPOSE_BLOCK_SKILLS_MAX_CHARS"] = "2000"

# --- 用量预算（USAGE_ 前缀 → UsageSettings；上限键保持生产默认 10,000
#     ——各分面预算键在本文件分别锁 0 与搜索缺省 50/200，上限低于它们
#     会让聚合期校验拒绝全部 Settings 构造；硬覆盖模式——开发者 shell
#     导出的同名真实配置不得泄入测试） ---
os.environ["USAGE_DAILY_BUDGET_MAX"] = "10000"

# --- 运行环境标识（Settings.env → ENV） ---
os.environ["ENV"] = "test"

# 确保 src/ 在 sys.path 上（与 pyproject.toml 的 pythonpath=["src"] 一致）
_src_path = str(Path(__file__).resolve().parent)
if _src_path not in sys.path:
    sys.path.insert(0, _src_path)

# 仓库根 scripts/（配置模板生成器）亦入搜索路径——byte-stable 测试按顶层
# 模块名导入 generate_examples*，与 pixi gen-examples 执行口径一致。
_scripts_path = Path(_src_path).parent.parent / "scripts"
if _scripts_path.is_dir() and str(_scripts_path) not in sys.path:
    sys.path.insert(0, str(_scripts_path))

# ---------------------------------------------------------------------------
# CWD 隔离：切换到一次性 scratch 目录（在任何业务模块导入之前执行）
# 见模块 docstring「CWD 隔离」一节。进程退出时经 atexit 清理 scratch 目录
# （ignore_errors 幂等安全：多工作者重复清理不冲突），避免 /tmp 下
# ai-companion-test-cwd-* 目录跨多次测试运行累积。
# ---------------------------------------------------------------------------
_TEST_CWD = tempfile.mkdtemp(prefix="ai-companion-test-cwd-")
os.chdir(_TEST_CWD)
atexit.register(shutil.rmtree, _TEST_CWD, ignore_errors=True)


def _reject_xdist_relative_args(config: pytest.Config) -> None:
    """拒绝 xdist 并行下的相对路径收集参数（静默 0 收集改为显式报错）。

    背景机制：本 conftest 在导入期把 CWD 切到一次性 scratch 目录（见模块
    docstring「CWD 隔离」）。xdist 下控制进程不做收集；worker 以控制
    进程切换 CWD 后的 scratch 为起始目录重新解析同一组相对参数——
    必然不存在，静默 0 项（退出码 5）。xdist 的 worker 进程
    ``numprocesses`` 恒为 None，本守卫天然只在控制进程触发。

    触发条件（三者同时满足）：

        - ``-n/--numprocesses`` 为真（xdist 并行；``-n 0`` 与未加 ``-n``
          的串行运行放行，相对路径在单进程下本就正常）；
        - 未给出 ``--pyargs``（模块名形态的位置参数没有路径语义，不按
          路径解析）；
        - 位置参数列表为空（裸 ``pytest -n N``——控制进程的默认收集面
          同样按切换后 CWD 解析，不可靠），或任一位置参数在 ``::`` 之前
          的路径部分不是绝对路径。

    Args:
        config: pytest 会话配置（由 ``pytest_configure`` 委托传入）。

    Raises:
        pytest.UsageError: 命中触发条件——pytest 打印本守卫的指引文案并以
            退出码 4 终止（错误发生在任何收集之前，无静默损耗）。
    """
    if not getattr(config.option, "numprocesses", None):
        return
    if getattr(config.option, "pyargs", False):
        return
    positionals = list(getattr(config.option, "file_or_dir", None) or [])
    has_relative = not positionals or any(
        not Path(arg.split("::", 1)[0]).is_absolute() for arg in positionals
    )
    if not has_relative:
        return
    raise pytest.UsageError(
        "xdist 并行下的相对路径收集参数会因 CWD 隔离在收集期失效（收集 0 项）:"
        "请把测试路径写成绝对路径，或使用 pixi run tests-all。"
    )


def pytest_configure(config: pytest.Config) -> None:
    """pytest 配置钩子——在任何收集开始前委托相对路径守卫显式失败。

    Args:
        config: pytest 会话配置。
    """
    _reject_xdist_relative_args(config)
