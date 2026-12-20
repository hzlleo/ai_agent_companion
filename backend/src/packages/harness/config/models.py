"""配置树 Model Classes —— 全工程配置的结构化真源。

分层加载链（优先级从低到高，文档化于 docs/backend/config.md）::

    代码默认值（本模块 Field default）
        ↓
    .env 文件（pydantic-settings 各分节 env_prefix 读取）
        ↓
    进程环境变量（pydantic-settings 语义：env 优先于 .env 文件）
        ↓
    config.yaml / extensions_config.json（结构化配置：llm 模型注册表 /
    角色绑定 / 多模态回退链 / 工具清单——与 env 面不重叠，经 loader 运行时加载）

模块内容（按配置域拆分）：

    - ``ServerConfig``       —— Web 服务（env_prefix=``SERVER_``）
    - ``DatabaseConfig``     —— 数据库连接（env_prefix=``DATABASE_``；SeekDB
      权威存储（MySQL 协议，aiomysql 驱动），测试 SQLite aiosqlite）
    - ``LogConfig``          —— 日志（env_prefix=``LOG_``；映射 core.LoggingConfig）
    - ``PoolsConfig``        —— 共享池（env_prefix=``POOLS_``；线程池 / HTTP 池 /
      LLM 信号量 / 熔断阈值）
    - ``LlmEndpointConfig``  —— LLM 默认端点 env 面（env_prefix=``LLM_``）
    - ``ChannelsSettings``   —— 通道域分节（``Settings.channels``；telegram
      子模型 env_prefix=``TELEGRAM_``；qq 子模型 env_prefix=``QQ_``；
      wecom 子模型 env_prefix=``WECOM_``——企业微信智能机器人长连接；
      douyin 子模型 env_prefix=``DOUYIN_``；wechat_gui 子模型
      env_prefix=``WECHAT_GUI_``——GUI 微信实验轨（沙盒截图 + 键鼠注入）；
      sms_forwarder 子模型 env_prefix=``SMS_FORWARDER_``——手机端转发的
      短信 / 通知入站；whatsapp 子模型 env_prefix=``WHATSAPP_``——WhatsApp
      Cloud API 入站 / 文本出站）
    - ``DutySettings``       —— 值班轮分节（``Settings.duty``；env_prefix=
      ``DUTY_``——duty 域）
    - ``ReminderSettings``   —— 提醒投递分节（``Settings.reminders``；
      env_prefix=``REMINDER_``——reminders 域）
    - ``DreamScheduleSettings`` —— 梦境调度分节（``Settings.dream_schedule``；
      env_prefix=``DREAM_SCHEDULE_``——dream 域）
    - ``SchedulerSettings``  —— 中央调度器分节（``Settings.scheduler``；
      env_prefix=``SCHEDULER_``）
    - ``ToolsSandboxSettings`` —— 工具沙盒分节（``Settings.tools_sandbox``；
      env_prefix=``TOOLS_SANDBOX_``——tools 域）
    - ``ToolsBrowserSidecarSettings`` —— 浏览器 sidecar 分节
      （``Settings.tools_browser_sidecar``；env_prefix=
      ``TOOLS_BROWSER_SIDECAR_``——tools 域）
    - ``LookAtSettings``   —— 看图配置分节（``Settings.look_at``；
      env_prefix=``LOOK_AT_``——multimodal 域 look_at 请求面边界）
    - ``TtsSettings`` / ``AsrSettings`` / ``VoiceSettings`` —— 语音域分节
      （``Settings.voice``；子模型 env_prefix=``VOICE_TTS_`` /
      ``VOICE_ASR_``——voice 域）
    - ``WebSearchSettings`` —— 联网搜索运营分节（``Settings.search``；
      env_prefix=``SEARCH_``——search 域开关 / 预算 / 冷却）
    - ``UsageSettings``     —— 用量预算分节（``Settings.usage``；
      env_prefix=``USAGE_``——各分面每日预算的统一上限键）
    - ``RhythmSettings``    —— 拟人节律分节（``Settings.rhythm``；
      env_prefix=``RHYTHM_``——rhythm 域；物理定义在
      harness/rhythm/rhythm_models（config → rhythm 单向聚合）
    - ``IntentSettings``    —— 意图快径分节（``Settings.intent``；
      env_prefix=``INTENT_``——intent 域；物理定义在
      harness/intent/intent_models（config → intent 单向聚合）
    - ``Settings``           —— 聚合器（模块级 ``settings`` 单例——首次访问时
      构造并缓存；导入本模块不构造聚合器与单例，各子配置的缺省实例
      仍在导入期构造并读取环境）
    - ``LlmConfig``          —— config.yaml 的 ``llm`` 段（模型注册表 / 角色绑定 /
      条件路由策略 / 多模态回退链）
    - ``SearchProviderEntry`` / ``SearchConfig`` —— config.yaml 的
      ``search`` 段（搜索 provider 注册表 + web_search 子块）
    - ``MultimodalFallbackConfig`` —— look_at 角色非多模态时的回退链配置
    - ``JsonSchema`` / ``ExtensionTool`` / ``ExtensionsConfig`` —— extensions_config.json
      的运行时表示

依赖方向：config → core（纯常量与错误码），合法；被依赖方不反向 import config。
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import parse_qsl, quote_plus, urlparse

from pydantic import BaseModel, Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from packages.harness.channels.wechat_gui.wechat_gui_models import WechatGuiSettings
from packages.harness.chat.flow_models import FlowGateSettings
from packages.harness.chat.persona_rotation_models import GroupPersonaSettings
from packages.harness.config.env_names import (
    EnvVarName,
    OptionalEnvVarName,
    find_blank_env_names,
)
from packages.harness.config.model_entry import (
    BASE_URL_USERINFO_MESSAGE,
    LlmModelEntry,
    ModelRole,
    binding_target,
    url_has_userinfo,
)
from packages.harness.config.validation_reason import format_validation_reason
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.core.logging_models import LoggingConfig
from packages.harness.intent.intent_models import IntentSettings
from packages.harness.llm.limits import (
    ComposeBlockSettings,
    affords_chat_compose,
    chat_compose_floor,
)
from packages.harness.llm.route_policy_models import RoutePolicyModel
from packages.harness.multimodal.sticker_models import StickerSettings
from packages.harness.rhythm.rhythm_models import RhythmSettings
from packages.harness.voice.realtime_models import RealtimeVoiceSettings
from packages.harness.voice.voiceprint_models import VoiceprintSettings

__all__ = [
    "RuntimeEnv",
    "ServerConfig",
    "DatabaseConfig",
    "LogConfig",
    "PoolsConfig",
    "LlmEndpointConfig",
    "SeekDBSettings",
    "TelegramSettings",
    "QqChannelSettings",
    "SmsForwarderChannelSettings",
    "WhatsAppChannelSettings",
    "ChannelsSettings",
    "DutySettings",
    "ReminderSettings",
    "DreamScheduleSettings",
    "SchedulerSettings",
    "ToolsSandboxSettings",
    "ToolsBrowserSidecarSettings",
    "TtsSettings",
    "AsrSettings",
    "VoiceSettings",
    "RealtimeVoiceSettings",
    "VoiceprintSettings",
    "StickerSettings",
    "LookAtSettings",
    "WebSearchSettings",
    "UsageSettings",
    "Settings",
    "settings",
    "LlmConfig",
    "SearchProviderEntry",
    "SearchConfig",
    "SEARCH_PROVIDER_KINDS",
    "default_search_model_for_kind",
    "MultimodalFallbackConfig",
    "JsonSchema",
    "ExtensionTool",
    "ExtensionsConfig",
]

#: 每日时刻 "HH:MM" 合法形态（24 小时制——duty / dream_schedule 共用）。
_DAILY_AT_RE = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class RuntimeEnv(StrEnum):
    """运行环境标识值域（``ENV``——生产策略判定面）。

    ``ENV=prod`` 表示生产语义：管理面鉴权与 QQ 入站 webhook 鉴权必须
    显式配置（启动期 fail-closed，见
    :func:`packages.harness.config.auth_policy.ensure_auth_policy`）。
    ``local`` / ``dev`` / ``test`` 保持「空 token = 鉴权关闭」的开发形态。
    """

    LOCAL = "local"
    DEV = "dev"
    TEST = "test"
    PROD = "prod"


def _validate_daily_at_shape(value: str) -> str:
    """校验每日时刻形态（``HH:MM`` 24 小时制——strip 后 fullmatch）。

    Args:
        value: 每日时刻字符串。

    Returns:
        校验通过的 strip 后原值。

    Raises:
        ValueError: 形态非法（装配错误面）。
    """
    stripped = value.strip()
    if not _DAILY_AT_RE.fullmatch(stripped):
        raise ValueError(f"daily_at 须为 HH:MM 形态（24 小时制）: {value!r}")
    return stripped


class ServerConfig(BaseSettings):
    """Web 服务配置（env_prefix=``SERVER_``）。

    管理面 owner-token 鉴权（审计放行条件——新端点不得扩张无鉴权
    面）：``admin_token_env`` 经环境变量间接（与 telegram ``bot_token_env``
    / 沙盒 ``token_env`` 同模式——**token 本值永不落 yaml / 配置树**），
    本配置只持有变量名；实际 token 由 ``app/middleware/admin_auth``
    鉴权依赖按请求从该变量读取。变量非空 = 管理路由要求
    ``Authorization: Bearer <token>``；变量值为空 = 开发 / 测试形态鉴权
    关闭——关掉鉴权的是「变量值」，变量名必须给全（名字留空属配置不
    完整，聚合器构造期拒绝启动，见 ``Settings`` 的名字字段规则）。
    **``ENV=prod`` 时启动期 fail-closed**（空 token 拒绝启动，见
    :func:`packages.harness.config.auth_policy.ensure_auth_policy` 与
    docs/backend/README.md 认证一节）。

    Attributes:
        host: 服务监听地址（默认仅绑定回环——本机开发安全默认；容器部署
            由编排层显式设置 ``SERVER_HOST=0.0.0.0`` 对外暴露）。
        port: 服务监听端口。
        workers: uvicorn worker 进程数（生产模式）。
        cors_origins: CORS 允许来源列表（admin 前端跨域面）。默认含 Vite
            dev server 两形态（localhost / 127.0.0.1，端口 5173）；空列表
            = CORS 关闭（不挂 CORSMiddleware——同源部署形态）。env 覆写
            形态为 JSON 数组字符串（pydantic-settings 复杂类型 JSON 解析）：
            ``SERVER_CORS_ORIGINS='["http://localhost:5173"]'``。
        admin_token_env: 管理面 owner-token 所在环境变量的名字（填变量名而非
            密钥本值；名字留空属配置不完整，拒绝启动；变量值为空 = 鉴权关闭
            ——见类 docstring 取舍）。
        shutdown_channel_worker_drain_seconds: 企微 / QQ / WhatsApp / Telegram 通道 runner
            停机时等待在途入站消息收尾的上限秒数（须小于通道停机等待
            ``shutdown_channels_timeout_seconds``——装配期跨值校验，等待为 0 时
            不校验；0 = 不等待，直接取消）。
        shutdown_channels_timeout_seconds: 通道 runner 停机 bounded 等待秒数
            （七通道串行逐个等待；超时 cancel 兜底；0 = 不等待）。
        shutdown_scheduler_timeout_seconds: 中央调度器停机 bounded 等待秒数
            （覆盖 tick 收尾 + 在途作业排水全程——聚合期跨值校验要求不小于
            ``SCHEDULER_TICK_SECONDS + SCHEDULER_DRAIN_TIMEOUT_SECONDS``；
            超时 cancel 兜底）。
        shutdown_background_drain_timeout_seconds: 全局后台任务 drain 等待
            秒数（fire-and-forget 在途任务的宽限期——先于池关闭执行；超时
            cancel 兜底；0 = 不等待）。
        config_backup_keep: config.yaml 备份轮换保留份数（配置节管理面
            写路径共用——超出即清理最旧备份；下限 1，0 会让轮换变成保留
            全部备份的空操作）。
    """

    host: str = Field(default="127.0.0.1", description="服务监听地址")
    port: int = Field(default=8000, ge=1, le=65535, description="服务监听端口")
    workers: int = Field(default=1, ge=1, description="uvicorn worker 进程数（生产模式）")
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        description="CORS 允许来源（默认 Vite dev server；空列表 = 关闭 CORS）",
    )
    admin_token_env: EnvVarName = Field(
        default="ADMIN_AUTH_TOKEN",
        description=(
            "管理面 owner-token 所在环境变量的名字（填变量名而非密钥本值；"
            "名字留空属配置不完整，服务拒绝启动——留空名字不是「鉴权关闭」；"
            "非生产环境关闭鉴权靠的是该变量的值为空，生产 ENV=prod 强制 token 值非空）"
        ),
    )
    shutdown_channel_worker_drain_seconds: float = Field(
        default=3.0,
        ge=0.0,
        description=(
            "企微 / QQ / WhatsApp / Telegram 通道 runner 停机时等待在途入站消息收尾的上限秒数"
            "（须小于通道停机等待 SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS，默认 5 秒"
            "——等待为 0 时不校验；0 = 不等待）"
        ),
    )
    shutdown_channels_timeout_seconds: float = Field(
        default=5.0,
        ge=0.0,
        description=(
            "通道 runner 停机 bounded 等待秒数（七通道串行逐个等待；"
            "须大于通道排水上限，等待为 0 时不校验；0 = 不等待）"
        ),
    )
    shutdown_scheduler_timeout_seconds: float = Field(
        default=10.0,
        ge=0.0,
        description=(
            "中央调度器停机 bounded 等待秒数（覆盖 tick + 排水全程；"
            "聚合期校验要求不小于 tick + 排水之和）"
        ),
    )
    shutdown_background_drain_timeout_seconds: float = Field(
        default=10.0,
        ge=0.0,
        description=(
            "全局后台任务 drain 等待秒数（fire-and-forget 在途任务的宽限期"
            "——先于池关闭执行；0 = 不等待）"
        ),
    )
    config_backup_keep: int = Field(
        default=10,
        ge=1,
        description=(
            "config.yaml 备份轮换保留份数（配置节管理面写路径共用——"
            "超出即清理最旧备份；0 会让轮换保留全部备份，下限 1）"
        ),
    )

    model_config = SettingsConfigDict(
        env_prefix="SERVER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class DatabaseConfig(BaseSettings):
    """数据库连接配置（env_prefix=``DATABASE_``）。

    SeekDB 权威存储（MySQL 线协议，aiomysql 驱动）；SQLite（aiosqlite）
    用于测试与本地开发。``type`` 切换方言，``name`` 在 sqlite 方言下为
    库文件路径（``:memory:`` 表示内存库）。单栈决策：权威库与检索库同
    实例（不同库名），默认端口即 SeekDB MySQL 线协议端口 2881。

    Attributes:
        type: 数据库类型（``mysql`` / ``sqlite``）。
        host: 权威库主机地址（SeekDB 实例；sqlite 方言忽略）。
        port: 权威库端口（SeekDB MySQL 线协议；sqlite 方言忽略）。
        name: 权威库数据库名；sqlite 方言下为库文件路径（``:memory:`` 内存库）。
        user: 权威库连接用户名。
        password: 权威库密码（SecretStr 存储，repr 不泄露）。
        pool_size: 连接池常驻连接数（MySQL 协议方言）。
        max_overflow: 连接池溢出上限（MySQL 协议方言）。
        pool_recycle: 连接回收周期秒数（防服务端 wait_timeout 断连）。
        pool_pre_ping: 取出连接前是否做一次健康检查。
    """

    type: Literal["mysql", "sqlite"] = Field(
        default="mysql", description="数据库类型：mysql（生产权威库，SeekDB 实例）/ sqlite（测试）"
    )
    host: str = Field(default="127.0.0.1", description="权威库主机地址（SeekDB 实例）")
    port: int = Field(
        default=2881, ge=1, le=65535, description="权威库端口（SeekDB MySQL 线协议）"
    )
    name: str = Field(
        default="ai_agent_companion",
        description="权威库数据库名；sqlite 方言下为库文件路径（:memory: 内存库）",
    )
    user: str = Field(default="root", description="权威库连接用户名")
    password: SecretStr = Field(default=SecretStr(""), description="权威库密码")
    pool_size: int = Field(default=10, ge=1, description="连接池常驻连接数")
    max_overflow: int = Field(default=20, ge=0, description="连接池溢出上限")
    pool_recycle: int = Field(default=3600, ge=0, description="连接回收周期（秒）")
    pool_pre_ping: bool = Field(default=True, description="取出连接前健康检查")

    model_config = SettingsConfigDict(
        env_prefix="DATABASE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def async_sqlalchemy_url(self) -> str:
        """构造异步 SQLAlchemy 连接串（按 ``type`` 分派方言）。

        mysql → ``mysql+aiomysql://user:pwd@host:port/db?charset=utf8mb4``
        （用户名/密码 URL 编码，防特殊字符破坏连接串）；sqlite →
        ``sqlite+aiosqlite:///{name}``（``:memory:`` 内存库）。

        Returns:
            异步 SQLAlchemy 连接字符串。
        """
        if self.type == "sqlite":
            return f"sqlite+aiosqlite:///{self.name}"
        pwd = quote_plus(self.password.get_secret_value())
        return (
            f"mysql+aiomysql://{quote_plus(self.user)}:{pwd}"
            f"@{self.host}:{self.port}/{self.name}?charset=utf8mb4"
        )


class LogConfig(BaseSettings):
    """日志配置（env_prefix=``LOG_``）——core ``setup_logging`` 的 env 面。

    字段与 core 层 ``LoggingConfig`` 契约一一映射（``to_core_config``）；
    core 不 import config（依赖方向 config → core），app 层 lifespan 经
    ``setup_logging_from_settings`` 完成接线。

    Attributes:
        level: 全局日志级别（loguru 值域，校验统一大写）。
        file: 文本日志文件路径（相对路径按进程 CWD 解析）。
        json_file: JSON 日志文件路径（结构化单行 JSON）。
        rotation: 轮转策略（默认每日轮转）。
        retention: 保留时长（默认 30 天）。
        module_levels: 按模块覆盖级别的规格串（空串 = 无覆盖）。
        text_format: 自定义文本 sink 格式模板（loguru format 语法；
            空串 = core 默认统一模板）。
        colorize_console: console sink 是否彩色输出。
        diagnose_exceptions: console / 文本 sink 的异常 ``diagnose`` 开关
            （默认 False——traceback 不展示帧局部变量，防异常帧内的
            Bearer 令牌 / API Key 明文入日志；backtrace 不受影响）。
    """

    level: str = Field(default="INFO", description="全局日志级别")
    file: str = Field(default="logs/app.log", description="文本日志文件路径")
    json_file: str = Field(default="logs/app.json.log", description="JSON 日志文件路径")
    rotation: str = Field(default="1 day", description="轮转策略（每日轮转）")
    retention: str = Field(default="30 days", description="保留时长（30 天）")
    module_levels: str = Field(default="", description="按模块覆盖级别规格串")
    text_format: str = Field(
        default="", description="自定义文本格式模板（空串=core 默认统一模板）"
    )
    colorize_console: bool = Field(default=True, description="console sink 彩色输出")
    diagnose_exceptions: bool = Field(
        default=False,
        description="异常 diagnose（traceback 帧变量展示；默认关闭防密钥泄漏）",
    )

    model_config = SettingsConfigDict(
        env_prefix="LOG_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def to_core_config(self) -> LoggingConfig:
        """映射为 core 层 ``LoggingConfig``（setup_logging 入参契约）。

        Returns:
            与本配置字段一一映射的 :class:`LoggingConfig` 实例。
        """
        return LoggingConfig(
            level=self.level,
            log_file=self.file,
            log_json_file=self.json_file,
            rotation=self.rotation,
            retention=self.retention,
            module_levels=self.module_levels,
            text_format=self.text_format or None,
            colorize_console=self.colorize_console,
            diagnose_exceptions=self.diagnose_exceptions,
        )


class PoolsConfig(BaseSettings):
    """共享池配置（env_prefix=``POOLS_``）——pools 域的消费面。

    Attributes:
        thread_pool_size: core 共享线程池大小（同步/CPU 密集操作下沉用）。
        http_max_connections: 共享 HTTP 池最大连接数。
        http_max_keepalive_connections: 共享 HTTP 池 keepalive 连接数。
        http_connect_timeout_seconds: HTTP 连接建立超时（秒）。
        http_timeout_seconds: HTTP 单请求总超时（秒）。
        llm_semaphore_limit: LLM 全局并发信号量上限（条目未配置并发时的回落值）。
        llm_request_timeout_seconds: LLM 单请求超时秒数（LLM 网关消费）。
        cb_fail_max: 熔断失败阈值——连续失败达此次数后熔断。
        cb_reset_timeout_seconds: 熔断冷却秒数——冷却期满进入半开探测。
    """

    thread_pool_size: int = Field(default=8, ge=1, description="共享线程池大小")
    http_max_connections: int = Field(default=100, ge=1, description="HTTP 池最大连接数")
    http_max_keepalive_connections: int = Field(
        default=20, ge=1, description="HTTP 池 keepalive 连接数"
    )
    http_connect_timeout_seconds: float = Field(
        default=5.0, gt=0, description="HTTP 连接建立超时（秒）"
    )
    http_timeout_seconds: float = Field(default=30.0, gt=0, description="HTTP 单请求总超时（秒）")
    llm_semaphore_limit: int = Field(
        default=5, ge=1, description="LLM 全局并发信号量上限（条目级回落值）"
    )
    llm_request_timeout_seconds: int = Field(
        default=120, ge=1, description="LLM 单请求超时（秒；网关消费）"
    )
    cb_fail_max: int = Field(default=5, ge=1, description="熔断失败阈值（连续失败次数）")
    cb_reset_timeout_seconds: int = Field(default=60, ge=1, description="熔断冷却秒数")

    model_config = SettingsConfigDict(
        env_prefix="POOLS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class LlmEndpointConfig(BaseSettings):
    """LLM 默认端点 env 面（env_prefix=``LLM_``）。

    陪伴智能体的主对话端点为远程 OpenAI 兼容端点；此 env 面承载
    「未配置 config.yaml 模型注册表时的兜底端点」——base_url / api_key /
    model 三键寻址，三个能力字段（max_context_length / max_input_tokens /
    max_output_tokens）声明条目能力。五项全部就绪时 loader 构建兜底条目
    ``llm-default-endpoint``（声明全部五角色），追加在 config.yaml 注册表
    条目之后交给解析器——注册表自己的条目与显式绑定恒优先，兜底只承接
    未绑定角色。模型注册表（多端点 + 角色绑定）经 config.yaml ``llm`` 段
    配置（见 :class:`LlmConfig`），与本 env 面互补；``LLM_API_KEY`` 非必填
    （本地端点可免鉴权），兜底条目以它作密钥变量。

     Attributes:
        base_url: 默认端点 API 基础 URL（如 ``https://api.example.com/v1``；
            须为 http/https 且含主机名，携带 userinfo 即拒绝；空 = 未配置）。
        api_key: 默认端点 API Key（SecretStr 存储，repr 不泄露）。
        model: 默认端点模型名（传给 provider 的 model 参数）。
        max_context_length: 默认端点模型上下文总长（token；≥1；空 = 未
            配置——兜底条目按半配置处理）。
        max_input_tokens: 默认端点模型最大输入 token 数（≥1；空 = 未配置）。
        max_output_tokens: 默认端点模型最大输出 token 数（≥1；空 = 未配置）。
        top_logprobs: 每次生成位置回传的前 N 候选数（≥1；None = 省略
            该字段——旧端点兼容）。
        prompt_logprobs: 提示词 token logprobs 数（≥1；None = 省略该
            字段；流式请求恒省略——见 llm 域传输客户端约束）。
        daily_budget_global: 全局每日模型调用行数上限（0 = 不限；
            不得高于 ``USAGE_DAILY_BUDGET_MAX``——各分面每日预算的统一
            上限键，缺省 10,000，超出在聚合器构造期拒绝；计数按 usage
            记录，跨 worker 近似一致——软竞态）。
        daily_budget_persona: 单人格每日模型调用行数上限（0 = 不限；
            不得高于 ``USAGE_DAILY_BUDGET_MAX``——缺省 10,000；仅人格
            上下文调用受此档约束）。
        retry_attempts: 传输重试总次数上限（含首次调用；≥1，1 即
            不重试；env ``LLM_RETRY_ATTEMPTS``；网关构建传输 client
            时消费，注册表条目级无覆写）。
        retry_wait_seconds: 指数退避基数秒（≥0，0 = 重试之间不等待；
            env ``LLM_RETRY_WAIT_SECONDS``；可重试失败且无 Retry-After
            头时按基数逐次翻倍——退避封顶为该值的 8 倍且不低于 1.0 秒，
            属派生规则、非独立配置）。
        retry_after_max_seconds: Retry-After 等待封顶秒数（>0；env
            ``LLM_RETRY_AFTER_MAX_SECONDS``；端点 429 声明超长冷却时按
            封顶执行，无该头时回落指数退避——基数见
            ``LLM_RETRY_WAIT_SECONDS``）。
    """

    base_url: str = Field(default="", description="默认端点 API 基础 URL")
    api_key: SecretStr = Field(default=SecretStr(""), description="默认端点 API Key")
    model: str = Field(default="", description="默认端点模型名")
    max_context_length: int | None = Field(
        default=None, ge=1, description="默认端点模型上下文总长（token；留空 = 未配置）"
    )
    max_input_tokens: int | None = Field(
        default=None, ge=1, description="默认端点模型最大输入 token 数（留空 = 未配置）"
    )
    max_output_tokens: int | None = Field(
        default=None, ge=1, description="默认端点模型最大输出 token 数（留空 = 未配置）"
    )
    top_logprobs: int | None = Field(
        default=20,
        ge=1,
        description="每次生成位置回传的前 N 候选数（≥1；空值 = 省略该字段）",
    )
    prompt_logprobs: int | None = Field(
        default=20,
        ge=1,
        description="提示词 token logprobs 数（≥1；空值 = 省略该字段；流式请求恒省略）",
    )
    daily_budget_global: int = Field(
        default=0,
        ge=0,
        description=(
            "全局每日模型调用行数上限（0 = 不限；不得高于 USAGE_DAILY_BUDGET_MAX"
            "——缺省 10,000，超出启动即拒绝；按 usage 记录计数，跨 worker 近似一致）"
        ),
    )
    daily_budget_persona: int = Field(
        default=0,
        ge=0,
        description=(
            "单人格每日模型调用行数上限（0 = 不限；不得高于 USAGE_DAILY_BUDGET_MAX"
            "——缺省 10,000；仅人格上下文调用受约束）"
        ),
    )
    retry_attempts: int = Field(
        default=3,
        ge=1,
        description="传输重试总次数上限（含首次调用；≥1，1 即不重试；网关构建传输 client 时消费）",
    )
    retry_wait_seconds: float = Field(
        default=0.5,
        ge=0,
        description=(
            "指数退避基数秒（≥0，0 = 重试之间不等待；可重试失败且无 Retry-After 头时"
            "按基数逐次翻倍——退避封顶为该值的 8 倍且不低于 1.0 秒，派生规则非独立配置）"
        ),
    )
    retry_after_max_seconds: float = Field(
        default=30.0,
        gt=0,
        description=(
            "Retry-After 等待封顶秒数（>0；端点 429 声明超长冷却时按封顶执行；"
            "无该头时回落指数退避——基数见 LLM_RETRY_WAIT_SECONDS）"
        ),
    )

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        """校验默认端点 URL（http/https + 主机名，拒绝 userinfo；空 = 未配置）。

        空串 / 纯空白按「未配置」放行（归一为空串）；非空值去除首尾空白后
        携带 userinfo 即拒绝（密钥只经 ``LLM_API_KEY`` 环境变量提供），scheme
        不是 http/https 或主机名为空同样拒绝。拒绝信息只陈述规则、永不携带
        提交值（URL 可携带凭据，而该信息会到达终端与日志）。与亲密通道
        不同，本字段的规则在构造期即裁决——非法 ``LLM_BASE_URL`` 启动即拒。

        Args:
            value: 原始字段值（env 面为字符串；显式构造可为任意字符串）。

        Returns:
            去除首尾空白后的值（空白输入归一为空串 = 未配置语义）。

        Raises:
            ValueError: URL 携带 userinfo，或 scheme 非 http/https，或
                主机名为空。
        """
        stripped = value.strip()
        if not stripped:
            return stripped
        if url_has_userinfo(stripped):
            raise ValueError(BASE_URL_USERINFO_MESSAGE)
        parsed = urlparse(stripped)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("默认端点 base_url 必须是 http/https 协议且包含主机名")
        return stripped

    @field_validator("max_context_length", "max_input_tokens", "max_output_tokens", mode="before")
    @classmethod
    def _blank_limit_env_to_none(cls, value: object) -> object:
        """留空的 env 值归一为 None（``.env`` 中留空即「未配置」）。

        与亲密通道能力字段同一形态（``IntimateChannelConfig.
        _blank_numeric_env_to_none``）：三个能力字段经 ``.env`` / 进程环境
        变量注入时为字符串形态，空白字符串会因 int 解析失败在启动路径抛
        裸 ``ValidationError``——与「空 = 未配置」的契约相悖。本校验器只把
        strip 后为空的字符串归一为 None（缺省语义），其余值原样放行交由
        pydantic 类型校验（非整数仍拒绝）。

        Args:
            value: 原始输入（env 面为字符串；显式构造可为 None / 数值）。

        Returns:
            None（strip 后为空的字符串）或原值不变。
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("top_logprobs", "prompt_logprobs", mode="before")
    @classmethod
    def _blank_logprobs_to_none(cls, value: Any) -> Any:
        """空字符串 env 值归一为 None（``.env`` 中留空即省略该字段）。

        Args:
            value: 原始输入（环境变量为字符串）。

        Returns:
            None（空串 / ``none`` / ``null``）或原值（交由 pydantic 校验）。
        """
        if isinstance(value, str):
            text = value.strip()
            if not text or text.lower() in {"none", "null"}:
                return None
        return value

    @property
    def is_configured(self) -> bool:
        """默认端点必填项是否齐全（base_url / model 与三个能力字段全部就绪）。

        ``LLM_API_KEY`` 不在必填之列——本地端点可免鉴权，兜底条目以它作
        密钥环境变量名（本值可留空）。

        Returns:
            True 表示配置齐全（loader 据此构建兜底条目）。
        """
        return not self.missing_env_keys

    @property
    def missing_env_keys(self) -> tuple[str, ...]:
        """缺失的必填环境变量名（半配置排障面——warning 与文档同源）。

        Returns:
            缺失项对应的 ``LLM_*`` 变量名元组（按 base_url / model /
            max_context_length / max_input_tokens / max_output_tokens 固定
            顺序；空元组 = 配置齐全）。
        """
        missing: list[str] = []
        if not self.base_url:
            missing.append("LLM_BASE_URL")
        if not self.model:
            missing.append("LLM_MODEL")
        if self.max_context_length is None:
            missing.append("LLM_MAX_CONTEXT_LENGTH")
        if self.max_input_tokens is None:
            missing.append("LLM_MAX_INPUT_TOKENS")
        if self.max_output_tokens is None:
            missing.append("LLM_MAX_OUTPUT_TOKENS")
        return tuple(missing)

    model_config = SettingsConfigDict(
        env_prefix="LLM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class SeekDBSettings(BaseSettings):
    """SeekDB 检索池配置（env_prefix=``SEEKDB_``——记忆检索层消费）。

    SeekDB（v1.4.0，MySQL 线协议 server 模式 2881 端口）承载记忆检索
    索引表 ``ff_memory_index``（向量 + 全文 + 标量混合检索，见
    docs/backend/memory.md 检索层一节）。

    单栈决策（锁定）：权威库与检索池**同实例、不同库名**——``host`` /
    ``port`` / ``user`` / ``password_env`` 留空即继承
    :class:`DatabaseConfig`（权威库），显式设置时必须与权威库 host / port
    一致（启动期 fail loud；拆分实例需另立决策）。密码经环境变量间接
    （与 llm 条目 ``api_key_env`` 同模式——密码永不落 yaml / 配置树）；
    留空时继承权威库密码变量 ``DATABASE_PASSWORD``。

    锁定决策：``enabled=False``（默认）——全工程走 SQLite 回退存储
    （keyword 模式），零配置开发可用、测试 hermetic；``enabled=True``
    时 PoolManager 启动期创建共享 aiomysql 池（SeekDB 不可达 fail
    loud——部署顺序契约：SeekDB 先于 app 就绪）。

    Attributes:
        enabled: 是否启用 SeekDB 检索池（False = SQLite 回退）。
        host: 检索池主机覆盖（None = 继承权威库 host）。
        port: 检索池端口覆盖（None = 继承权威库端口）。
        user: 检索池用户名覆盖（None = 继承权威库 user）。
        password_env: 密码环境变量名覆盖（None = 继承
            ``DATABASE_PASSWORD``——权威库密码变量）。
        database: 检索库名（与权威库同实例、不同库名）。
        vector_dim: 向量维度（插值进索引表 DDL 的 VECTOR(dim)；须与
            embed 角色模型输出一致——默认 1024 = Qwen3-Embedding-0.6B）。
        pool_min: 连接池常驻连接数（启动期即建立）。
        pool_max: 连接池连接上限（不得小于 pool_min）。
        analyze_row_threshold: 写路径累计变更行触发索引统计刷新的阈值
            （0 = 仅启动刷新，写路径不触发；允许区间 0 或 1000 及以上）。
        analyze_query_timeout_seconds: 统计刷新抬升的会话语句超时秒数
            （与捕获值取大后生效；下限 1——0 会让抬升退化回引擎默认 10 秒，
            较大表的 ANALYZE 被中断）。
    """

    enabled: bool = Field(
        default=False, description="是否启用 SeekDB 检索池（False = SQLite 回退）"
    )
    host: str | None = Field(default=None, description="检索池主机覆盖（留空 = 继承权威库）")
    port: int | None = Field(
        default=None, ge=1, le=65535, description="检索池端口覆盖（留空 = 继承权威库）"
    )
    user: str | None = Field(default=None, description="检索池用户名覆盖（留空 = 继承权威库）")
    password_env: OptionalEnvVarName = Field(
        default=None,
        description="密码环境变量名覆盖（留空 = 继承权威库 DATABASE_PASSWORD）",
    )
    database: str = Field(
        default="ai_agent_companion_search", description="检索库名（与权威库同实例、不同库名）"
    )
    vector_dim: int = Field(
        default=1024, ge=1, le=65535, description="向量维度（须与 embed 模型输出一致）"
    )
    pool_min: int = Field(default=1, ge=1, description="连接池常驻连接数")
    pool_max: int = Field(default=4, ge=1, description="连接池连接上限")
    analyze_row_threshold: int = Field(
        default=10_000,
        ge=0,
        le=10_000_000,
        description="写路径累计变更行触发索引统计刷新的阈值（0 = 仅启动刷新）",
    )
    analyze_query_timeout_seconds: float = Field(
        default=60.0,
        ge=1,
        description=(
            "统计刷新抬升的会话语句超时秒数（与捕获值取大后生效——"
            "0 会退化回引擎默认 10 秒并中断较大表的 ANALYZE，下限 1）"
        ),
    )

    model_config = SettingsConfigDict(
        env_prefix="SEEKDB_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("host", "user", "password_env", mode="before")
    @classmethod
    def _blank_text_to_none(cls, value: object) -> object:
        """env 面空字符串 / 纯空白归一为 None（= 继承权威库）。

        Args:
            value: 原始值（``.env.example`` 留空复制为 ``.env`` 时为空串）。

        Returns:
            空 / 纯空白字符串归一为 None；其余原样返回。
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("port", mode="before")
    @classmethod
    def _blank_port_to_none(cls, value: object) -> object:
        """env 面空字符串端口归一为 None（= 继承权威库端口）。

        Args:
            value: 原始值（空串否则会触发 int 校验失败）。

        Returns:
            空 / 纯空白字符串归一为 None；其余原样返回。
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _verify_pool_bounds(self) -> SeekDBSettings:
        """校验连接池边界（pool_max 不得小于 pool_min）。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: pool_max < pool_min（装配错误面）。
        """
        if self.pool_max < self.pool_min:
            raise ValueError(f"pool_max({self.pool_max}) 不得小于 pool_min({self.pool_min})")
        return self

    @model_validator(mode="after")
    def _verify_analyze_threshold(self) -> SeekDBSettings:
        """校验统计刷新阈值下限（0 或 1000 及以上——拒绝 1..999）。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: 阈值落在 1..999（低于下限时刷新开销压过收益）。
        """
        if 0 < self.analyze_row_threshold < 1000:
            raise ValueError(
                "analyze_row_threshold 须为 0 或 >= 1000"
                f"（当前 {self.analyze_row_threshold}）"
            )
        return self


class DutySettings(BaseSettings):
    """值班轮配置（env_prefix=``DUTY_``——duty 域）。

    锁定决策：``enabled=False``（默认）——零配置开发可用、测试 hermetic；
    ``enabled=True`` 时 app lifespan 装配中央调度器并注册 duty 每日作业
    （见 docs/backend/duty.md）。

    Attributes:
        enabled: 是否启用值班轮（False = 不注册 duty 调度作业）。
        daily_at: 每日值班时刻（"HH:MM" 24 小时制——naive 本地时间；
            scheduler 无 cron 语法 / 时区数据库）。
        max_tool_steps: 单轮工具调用步数上限（超出 → 强制最终报告指令；
            1-64）。
        report_to_owner: 值班报告是否投递属主（False = 仅落记忆）。
        charter_text: 值班任务书覆写（空 / None = duty_prompts 正典模板；
            非空整体替换——env 面空字符串归一 None）。
    """

    enabled: bool = Field(default=False, description="是否启用值班轮")
    daily_at: str = Field(default="22:00", description="每日值班时刻（HH:MM）")
    max_tool_steps: int = Field(default=8, ge=1, le=64, description="单轮工具调用步数上限")
    report_to_owner: bool = Field(default=True, description="值班报告是否投递属主")
    charter_text: str | None = Field(default=None, description="值班任务书覆写（None = 正典模板）")

    model_config = SettingsConfigDict(
        env_prefix="DUTY_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("charter_text", mode="before")
    @classmethod
    def _empty_charter_text_to_none(cls, value: object) -> object:
        """env 面空字符串 / 纯空白归一为 None（未覆写语义）。

        Args:
            value: 原始值（env 注入时空字符串 = 未设置）。

        Returns:
            空 / 纯空白字符串归一为 None；其余原样返回。
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("daily_at")
    @classmethod
    def _validate_daily_at(cls, value: str) -> str:
        """校验每日时刻形态（共享规则见 :func:`_validate_daily_at_shape`）。

        Args:
            value: 每日时刻字符串。

        Returns:
            校验通过的原值。

        Raises:
            ValueError: 形态非法（装配错误面）。
        """
        return _validate_daily_at_shape(value)


class ReminderSettings(BaseSettings):
    """提醒投递配置（env_prefix=``REMINDER_``——``Settings.reminders`` 分节）。

    承载提醒域的三个节流数字：投递失败上限、单轮扫描批量上限与扫描
    作业间隔（此前为服务内代码常量，本分节使其经 env 面可调）。三个
    下界都不容 0——0 会让对应机制在语义上失效（见各字段说明）。

    Attributes:
        delivery_failure_limit: 投递连续失败上限（次——达到即转 ``failed``
            终态；0 或 1 会在首次失败就终结提醒，失去重试语义，拒绝 0）。
        scan_batch_limit: 单轮到期扫描的批量上限（条——一次扫描拉取的
            到期提醒数；服务内部 ``max(1, …)`` 地板会把 0 折成 1，故 0
            不表达「不扫描」的语义，拒绝）。
        scan_interval_seconds: 到期扫描作业的注册间隔秒（调度器
            ``register_interval`` 参数——分钟级提醒精度；调度器对
            非正间隔拒绝注册，0 会让应用启动失败，拒绝）。
    """

    delivery_failure_limit: int = Field(
        default=3,
        ge=1,
        description="投递连续失败上限（次；0 或 1 会在首次失败即终结提醒——失去重试语义）",
    )
    scan_batch_limit: int = Field(
        default=100,
        ge=1,
        description="单轮到期扫描的批量上限（条；0 会被服务内 max(1,…) 地板折成 1——不表达「不扫描」）",
    )
    scan_interval_seconds: float = Field(
        default=60.0,
        gt=0,
        description="到期扫描作业的注册间隔秒（调度器对非正间隔拒绝注册——0 使应用启动失败）",
    )

    model_config = SettingsConfigDict(
        env_prefix="REMINDER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class DreamScheduleSettings(BaseSettings):
    """梦境调度配置（env_prefix=``DREAM_SCHEDULE_``）。

    锁定决策：``enabled=False``（默认）——梦境经 admin API 手工触发；
    ``enabled=True`` 时 app lifespan 在中央调度器
    注册 dream 每日作业（DreamService.run_dream 复用——as-is）。

    Attributes:
        enabled: 是否启用梦境定时调度（False = 仅手工触发面）。
        daily_at: 每日梦境时刻（"HH:MM" 24 小时制——naive 本地时间）。
    """

    enabled: bool = Field(default=False, description="是否启用梦境定时调度")
    daily_at: str = Field(default="03:00", description="每日梦境时刻（HH:MM）")

    model_config = SettingsConfigDict(
        env_prefix="DREAM_SCHEDULE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("daily_at")
    @classmethod
    def _validate_daily_at(cls, value: str) -> str:
        """校验每日时刻形态（共享规则见 :func:`_validate_daily_at_shape`）。

        Args:
            value: 每日时刻字符串。

        Returns:
            校验通过的原值。

        Raises:
            ValueError: 形态非法（装配错误面）。
        """
        return _validate_daily_at_shape(value)


class SchedulerSettings(BaseSettings):
    """中央调度器配置（env_prefix=``SCHEDULER_``）。

    Attributes:
        tick_seconds: 调度器 tick 循环间隔秒（到期判定分辨率下限；
            > 0）。
        drain_timeout_seconds: 停机在途作业排水等待封顶秒（超时 cancel
            兜底；app 装配期构造注入 Scheduler——聚合期跨值校验要求
            ``SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS`` 不小于
            tick + 本值之和）。
    """

    tick_seconds: float = Field(default=1.0, gt=0, description="调度器 tick 循环间隔秒")
    drain_timeout_seconds: float = Field(
        default=5.0,
        ge=0.0,
        description="停机在途作业排水等待封顶秒（超时 cancel 兜底；0 = 不排水）",
    )

    model_config = SettingsConfigDict(
        env_prefix="SCHEDULER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class ToolsSandboxSettings(BaseSettings):
    """工具沙盒配置（env_prefix=``TOOLS_SANDBOX_``——tools 域沙盒运行时）。

    锁定决策：``enabled=False``（默认）——沙盒是**可选运行时**：全工程
    无沙盒照常运行（duty 工具面回落到内置工具）；``enabled=True`` 时
    app lifespan 在 duty 装配后经 ``/health`` 探测（bounded 超时）——
    探测失败 / token 未配置 → 跳过沙盒工具注册并告警
    （warn-and-continue，见 docs/backend/tools-sandbox.md）。

    鉴权 token 经环境变量间接（与 llm 条目 ``api_key_env`` / telegram
    ``bot_token_env`` 同模式——**密钥永不落 yaml / 配置树**）：本配置只
    持有变量名 ``token_env``，实际 token 由 tools 域沙盒客户端在构造期
    从该变量读取。

    Attributes:
        enabled: 是否启用工具沙盒（False = 不探测 / 不注册沙盒工具）。
        base_url: 沙盒服务基础 URL（compose 形态 127.0.0.1:8765）。
        token_env: 鉴权 token 环境变量名（实际 token 从该变量读取）。
        request_timeout_seconds: 单次请求超时秒数（invoke / 健康探测
            共用——启动期探测的 bounded 上限）。
    """

    enabled: bool = Field(default=False, description="是否启用工具沙盒")
    base_url: str = Field(
        default="http://127.0.0.1:8765", min_length=1, description="沙盒服务基础 URL"
    )
    token_env: EnvVarName = Field(
        default="SANDBOX_TOKEN", description="鉴权 token 环境变量名"
    )
    request_timeout_seconds: float = Field(
        default=15.0, gt=0, description="单次请求超时（invoke / 健康探测共用）"
    )

    model_config = SettingsConfigDict(
        env_prefix="TOOLS_SANDBOX_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class ToolsBrowserSidecarSettings(BaseSettings):
    """浏览器自动化 sidecar 配置（env_prefix=``TOOLS_BROWSER_SIDECAR_``——
    tools 域浏览器运行时）。

    锁定决策：``enabled=False``（默认）——浏览器 sidecar 是**可选运行时**
    （JS 渲染回退面）：全工程无 sidecar 照常运行（duty / chat 工具面回落
    到既有工具集）；``enabled=True`` 时 app lifespan 在搜索装配后经
    ``/health`` 探测（bounded 超时）——探测失败 / token 未配置 → 跳过
    浏览器工具注册并告警（warn-and-continue，与工具沙盒同降级语义，
    见 docs/backend/tools-browser.md）。

    鉴权 token 经环境变量间接（与沙盒 ``SANDBOX_TOKEN`` / llm 条目
    ``api_key_env`` 同模式——**密钥永不落 yaml / 配置树**）：本配置只
    持有变量名 ``token_env``，实际 token 由 tools 域 sidecar 客户端在
    构造期从该变量读取。

    Attributes:
        enabled: 是否启用浏览器 sidecar（False = 不探测 / 不注册浏览器
            工具）。
        base_url: sidecar 服务基础 URL（compose 形态 127.0.0.1:8766）。
        token_env: 鉴权 token 环境变量名（实际 token 从该变量读取）。
        request_timeout_seconds: 单次请求超时秒数（invoke / 健康探测
            共用——浏览器操作长于纯 HTTP 工具，缺省 30s）。
    """

    enabled: bool = Field(default=False, description="是否启用浏览器 sidecar")
    base_url: str = Field(
        default="http://127.0.0.1:8766", min_length=1, description="sidecar 服务基础 URL"
    )
    token_env: EnvVarName = Field(
        default="BROWSER_SIDECAR_TOKEN", description="鉴权 token 环境变量名"
    )
    request_timeout_seconds: float = Field(
        default=30.0, gt=0, description="单次请求超时（invoke / 健康探测共用）"
    )

    model_config = SettingsConfigDict(
        env_prefix="TOOLS_BROWSER_SIDECAR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class TelegramSettings(BaseSettings):
    """Telegram 通道配置（env_prefix=``TELEGRAM_``——channels 域）。

    锁定决策：``enabled=False``（默认）——零配置开发可用、测试 hermetic；
    ``enabled=True`` 时 app lifespan 装配 Telegram 通道 runner（长轮询
    后台任务，见 docs/backend/channels.md）。

    bot token 经环境变量间接（与 llm 条目 ``api_key_env`` / SeekDB
    ``password_env`` 同模式——**密钥永不落 yaml / 配置树**）：本配置只
    持有变量名 ``bot_token_env``，实际 token 由 channels 域客户端在
    构造期从该变量读取；``enabled=True`` 且变量缺失 / 为空时启动期
    fail fast（``CHANNEL_TOKEN_MISSING``，中文错误信息）。

    Attributes:
        enabled: 是否启用 Telegram 通道（False = 不装配 runner）。
        bot_token_env: bot token 环境变量名（实际 token 从该变量读取）。
        api_base: Bot API 基础 URL（默认官方端点；可指向自建代理）。
        poll_timeout_seconds: getUpdates 长轮询超时秒数（Bot API 长轮询
            上限 50 秒——请求超时为该值 + 传输裕量）。
        owner_chat_id: 属主会话 ID（Telegram chat id 字符串形态；None =
            未配置——duty 轮值班通知的投递目标，由 duty 域消费，
            通道层自身不读此值）。
        backoff_base_seconds: 轮询失败退避基数秒（指数退避起点）。
        backoff_max_seconds: 退避封顶秒数（不得小于基数）。
        retry_after_min_seconds: 出站 429 延迟下界秒数（平台建议值过小 /
            为零时夹取到该值；不得高于 ``retry_after_max_seconds``）。
        retry_after_max_seconds: 出站 429 延迟上界秒数（平台建议值过大时
            夹取——单条消息不长期阻塞；不得小于 ``retry_after_min_seconds``）。
        retry_attempts: 出站 429 延迟重发总次数上限（含首次发送；≥1，
            1 即不重发——延迟重发适配器消费）。
        retry_budget_seconds: 出站 429 延迟重发的单条消息累计**计划**延迟
            上限秒数（不含调度器 tick 的迟到；不得低于
            ``retry_after_min_seconds``）。
        state_dir: 通道状态目录（offset 持久化 JSON 文件落此；相对路径
            按进程 CWD 解析）。
    """

    enabled: bool = Field(default=False, description="是否启用 Telegram 通道")
    bot_token_env: EnvVarName = Field(
        default="TELEGRAM_BOT_TOKEN", description="bot token 环境变量名"
    )
    api_base: str = Field(
        default="https://api.telegram.org", min_length=1, description="Bot API 基础 URL"
    )
    poll_timeout_seconds: int = Field(
        default=25, ge=1, le=50, description="getUpdates 长轮询超时秒数（Bot API 上限 50）"
    )
    owner_chat_id: str | None = Field(
        default=None, description="属主会话 ID（duty 通知目标；None = 未配置）"
    )
    backoff_base_seconds: float = Field(default=1.0, gt=0, description="退避基数秒")
    backoff_max_seconds: float = Field(default=60.0, gt=0, description="退避封顶秒数")
    retry_after_min_seconds: float = Field(
        default=1.0,
        gt=0,
        description="出站 429 重试延迟下界秒数（平台建议值过小 / 为零时夹取到该值）",
    )
    retry_after_max_seconds: float = Field(
        default=30.0,
        gt=0,
        description="出站 429 延迟上界秒数（平台建议值过大时夹取——单条消息不长期阻塞）",
    )
    retry_attempts: int = Field(
        default=2,
        ge=1,
        description="出站 429 延迟重发总次数上限（含首次发送；≥1，1 即不重发）",
    )
    retry_budget_seconds: float = Field(
        default=30.0,
        gt=0,
        description="出站 429 延迟重发的单条消息累计计划延迟上限秒数（>0）",
    )
    state_dir: str = Field(
        default="data/channels", min_length=1, description="通道状态目录（offset 持久化）"
    )

    model_config = SettingsConfigDict(
        env_prefix="TELEGRAM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("owner_chat_id", mode="before")
    @classmethod
    def _empty_owner_chat_id_to_none(cls, value: object) -> object:
        """env 面空字符串归一为 None（未配置语义）。

        Args:
            value: 原始值（env 注入时空字符串 = 未设置）。

        Returns:
            空字符串归一为 None；其余原样返回。
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _verify_backoff_bounds(self) -> TelegramSettings:
        """校验退避边界（backoff_max 不得小于 backoff_base）。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: backoff_max_seconds < backoff_base_seconds（装配
                错误面——封顶必须不小于基数）。
        """
        if self.backoff_max_seconds < self.backoff_base_seconds:
            raise ValueError(
                f"backoff_max_seconds({self.backoff_max_seconds}) 不得小于 "
                f"backoff_base_seconds({self.backoff_base_seconds})"
            )
        return self

    @model_validator(mode="after")
    def _verify_retry_after_bounds(self) -> TelegramSettings:
        """校验 429 重试延迟边界（下界不得高于上界——否则夹取方向反转）。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: ``retry_after_min_seconds > retry_after_max_seconds``
                （装配错误面——下界高于上界时每次限流重试都会立即触发，
                限流退避失去意义）。
        """
        if self.retry_after_min_seconds > self.retry_after_max_seconds:
            raise ValueError(
                f"TELEGRAM_RETRY_AFTER_MIN_SECONDS({self.retry_after_min_seconds}) "
                "不得高于 "
                f"TELEGRAM_RETRY_AFTER_MAX_SECONDS({self.retry_after_max_seconds})"
            )
        return self

    @model_validator(mode="after")
    def _verify_retry_budget(self) -> TelegramSettings:
        """校验重发预算下界（预算低于夹取下界即拒——每次 429 都会立即耗尽）。

        预算低于 ``retry_after_min_seconds`` 时每次 429 的夹取延迟都放不进
        剩余预算，重发形同虚设——装配错误面拒绝。预算低于
        ``retry_after_max_seconds`` 是合法形态（夹取后放不下的那次重发按
        预算耗尽放弃）。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: ``retry_budget_seconds < retry_after_min_seconds``
                （点名两个 env 键）。
        """
        if self.retry_budget_seconds < self.retry_after_min_seconds:
            raise ValueError(
                f"TELEGRAM_RETRY_BUDGET_SECONDS({self.retry_budget_seconds}) "
                "不得低于 "
                f"TELEGRAM_RETRY_AFTER_MIN_SECONDS({self.retry_after_min_seconds})"
            )
        return self


class QqChannelSettings(BaseSettings):
    """QQ 通道配置（env_prefix=``QQ_``——channels 域）。

    锁定决策：``enabled=False``（默认）——零配置开发可用、测试 hermetic；
    ``enabled=True`` 时 app lifespan 装配 QQ 通道适配器（NapCat OneBot
    v11 HTTP API 出站 + webhook 推送入站——**无长驻 runner**，与
    telegram 的差异见 docs/backend/channels.md QQ 一节）。

    双 token 环境变量间接（密钥永不落 yaml / 配置树——与 telegram
    ``bot_token_env`` 同模式；QQ 的差异是 token **可选**）：

        - ``access_token_env``——**出站**鉴权（NapCat HTTP API 侧的
          access token；配置时以 ``Authorization: Bearer`` 头携带）；
          NapCat 未开启鉴权是合法部署形态 → 变量为空时照常调用（无
          Authorization 头）；NapCat 开启而本侧未配 → 调用得 401/403 →
          ``CHANNEL_TOKEN_MISSING``（逐消息隔离，不阻断启动）；
        - ``webhook_token_env``——**入站**校验（NapCat 事件上报侧配置
          的 access token；webhook 端点按 ``Authorization: Bearer`` 恒时
          比较）。名字必须给出（留空属配置不完整，``Settings`` 构造
          期拒绝）；**token 本值为空 = 鉴权关闭**（仅适合 NapCat 与
          后端同机 / 可信内网部署）；``ENV=prod`` 且本通道启用时启动期
          fail-closed（空 token 拒绝启动，见
          :func:`packages.harness.config.auth_policy.ensure_auth_policy`）。

    Attributes:
        enabled: 是否启用 QQ 通道（False = 不装配适配器 / webhook 直传忽略）。
        http_api_base_url: NapCat HTTP API 基础 URL（单一动作对象包裹
            POST 的目标——见 harness/channels/qq/qq_client）。
        access_token_env: 出站 access token 环境变量名（名字必须给出；
            实际 token 从该变量读取，token 本值为空 = NapCat 未开启
            鉴权形态）。
        webhook_token_env: 入站 webhook 校验 token 环境变量名（名字必须
            给出；实际 token 从该变量读取，token 本值为空 = 开发 / 测试
            入站鉴权关闭——生产 ``ENV=prod`` 且通道启用时强制本值非空）。
        request_timeout_seconds: 单次动作请求超时秒数。
        max_body_bytes: 入站 webhook 请求体字节上限（字节——默认 8 MiB，
            容纳 OneBot 段数组内联的 ``base64://`` 媒体载荷；下界 1，0 会
            拒绝所有请求）。
    """

    enabled: bool = Field(default=False, description="是否启用 QQ 通道")
    http_api_base_url: str = Field(
        default="http://127.0.0.1:3000", min_length=1, description="NapCat HTTP API 基础 URL"
    )
    access_token_env: EnvVarName = Field(
        default="QQ_ACCESS_TOKEN", description="出站 access token 环境变量名"
    )
    webhook_token_env: EnvVarName = Field(
        default="QQ_WEBHOOK_TOKEN",
        description="入站 webhook 校验 token 环境变量名（生产环境通道启用时 token 值强制非空）",
    )
    request_timeout_seconds: float = Field(default=15.0, gt=0, description="单次动作请求超时（秒）")
    max_body_bytes: int = Field(
        default=8 * 1024 * 1024,
        ge=1,
        description="入站 webhook 请求体字节上限（字节——容纳合法 base64:// 媒体段）",
    )

    model_config = SettingsConfigDict(
        env_prefix="QQ_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class WecomChannelSettings(BaseSettings):
    """企业微信「智能机器人」长连接通道配置（env_prefix=``WECOM_``——channels 域）。

    锁定决策：``enabled=False``（默认）——零配置开发可用、测试 hermetic；
    ``enabled=True`` 时 app lifespan 装配长连接 runner（WebSocket 后台任务，
    见 docs/backend/channels.md「企业微信智能机器人长连接」）。

    凭据最小集与协议约束（官方文档《智能机器人长连接》）：长连接模式的订阅
    鉴权只需 **BotID + Secret**，素材上传与消息收发都在同一连接内完成——因此
    ``corp_id`` / ``agent_id`` / access_token 三件套**不引入**（经典自建应用的
    凭据面在长连接模式无消费点，配置树上出现即为死配置）。

    Secret 经环境变量间接（与 telegram ``bot_token_env`` / QQ
    ``access_token_env`` 同模式——**密钥永不落 yaml / 配置树**）：本配置只持有
    变量名 ``secret_env``，实际密钥由长连接客户端在构造期从该变量读取；
    ``enabled=True`` 且变量缺失 / 为空时装配期拒绝该通道（``CHANNEL_TOKEN_MISSING``）。

    Attributes:
        enabled: 是否启用企微长连接通道（False = 零连接 / 零后台任务）。
        bot_id: 智能机器人 BotID（管理后台创建机器人后「获取凭证」取得；
            enabled=True 时必填）。
        secret_env: 长连接专用密钥的环境变量名（实际密钥从该变量读取；与
            回调模式的 Token / EncodingAESKey 不是同一凭据）。
        ws_endpoint: 长连接 WebSocket 端点（官方为
            ``wss://openws.work.weixin.qq.com``——可指向代理）。
        request_timeout_seconds: 单条命令的应答超时秒数。
        heartbeat_interval_seconds: 应用层心跳间隔秒数（官方建议 30）。
        heartbeat_timeout_seconds: 心跳应答超时秒数（超时即判定连接失效并重连）。
        open_timeout_seconds: WebSocket 握手超时秒数。
        backoff_base_seconds: 重连退避基数秒（指数退避起点）。
        backoff_max_seconds: 重连退避封顶秒数（不得小于基数）。
        backoff_jitter_ratio: 退避抖动幅度比例（0-1；0 = 无抖动）。
        reply_window_seconds: 消息回调的回复有效期秒数（官方文档：24 小时内
            可回复该会话——超期出站降级为主动推送）。
    """

    enabled: bool = Field(default=False, description="是否启用企业微信智能机器人长连接通道")
    bot_id: str = Field(
        default="", description="智能机器人 BotID（enabled=true 时必填）"
    )
    secret_env: EnvVarName = Field(
        default="WECOM_SECRET", description="长连接专用密钥的环境变量名"
    )
    ws_endpoint: str = Field(
        default="wss://openws.work.weixin.qq.com",
        min_length=1,
        description="长连接 WebSocket 端点",
    )
    request_timeout_seconds: float = Field(
        default=15.0, gt=0, description="单条命令应答超时（秒）"
    )
    heartbeat_interval_seconds: float = Field(
        default=30.0, gt=0, description="应用层心跳间隔（秒——官方建议 30）"
    )
    heartbeat_timeout_seconds: float = Field(
        default=10.0, gt=0, description="心跳应答超时（秒——超时判定连接失效）"
    )
    open_timeout_seconds: float = Field(default=10.0, gt=0, description="WebSocket 握手超时（秒）")
    backoff_base_seconds: float = Field(default=1.0, gt=0, description="重连退避基数秒")
    backoff_max_seconds: float = Field(default=60.0, gt=0, description="重连退避封顶秒数")
    backoff_jitter_ratio: float = Field(
        default=0.3, ge=0, le=1, description="重连退避抖动幅度比例（0-1）"
    )
    reply_window_seconds: float = Field(
        default=86400.0, gt=0, description="消息回调回复有效期（秒——官方 24 小时）"
    )

    model_config = SettingsConfigDict(
        env_prefix="WECOM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _verify_channel_bounds(self) -> WecomChannelSettings:
        """校验通道配置不变式（退避边界 / 启用时必填 BotID / 心跳预算）。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: ``backoff_max_seconds < backoff_base_seconds``（封顶必须
                不小于基数）；``enabled=True`` 且 ``bot_id`` 为空（无身份无法
                订阅）；``heartbeat_timeout_seconds >= heartbeat_interval_seconds``
                （应答超时覆盖整个间隔会让心跳永远判定失败）。
        """
        if self.backoff_max_seconds < self.backoff_base_seconds:
            raise ValueError(
                f"backoff_max_seconds({self.backoff_max_seconds}) 不得小于 "
                f"backoff_base_seconds({self.backoff_base_seconds})"
            )
        if self.enabled and not self.bot_id.strip():
            raise ValueError("WECOM_ENABLED=true 时 WECOM_BOT_ID 必填（智能机器人 BotID）")
        if self.heartbeat_timeout_seconds >= self.heartbeat_interval_seconds:
            raise ValueError(
                f"heartbeat_timeout_seconds({self.heartbeat_timeout_seconds}) 必须小于 "
                f"heartbeat_interval_seconds({self.heartbeat_interval_seconds})"
            )
        return self


class DouyinChannelSettings(BaseSettings):
    """抖音 web 通道配置（env_prefix=``DOUYIN_``——channels 域）。

    锁定决策：``enabled=False``（默认）——零配置开发可用、测试 hermetic；
    ``enabled=True`` 时 app lifespan 装配轮询 runner（后台任务，见
    docs/backend/channels.md「抖音 web 通道」）。

    底座依赖（同底座约束）：抖音 web 通道**不自建浏览器**——它消费浏览器
    sidecar 的已登录页面（``TOOLS_BROWSER_SIDECAR_*`` 分节 + 持久化 profile
    里的抖音登录态），经 ``evaluate`` / ``navigate`` 工具读写会话。因此本分节
    不重复 sidecar 的地址与令牌配置；``DOUYIN_ENABLED=true`` 而 sidecar 未
    启用 / 未就绪时，装配期记 ERROR 并只跳过本通道（其余通道不受影响）。

    凭据面：登录态是浏览器 cookie（存在 sidecar 的 profiles 卷），**没有
    独立 token / secret env 键**——这是与 telegram / QQ / 企微的差别，也是
    「同底座」的直接结果。

    Attributes:
        enabled: 是否启用抖音 web 通道（False = 零轮询任务 / 零页面操作）。
        chat_url: 会话页 URL（空串 = 不导航，沿用 sidecar 当前页面——人工
            把页面停在抖音会话页的部署形态）。非空时经 sidecar ``navigate``
            打开一次，域名必须在 ``BROWSER_SIDECAR_ALLOWLIST`` 内。
        conversation_id: 目标会话标识（空串 = 由页面 URL 参数推断，仍为空时
            按 ``default`` 兜底——单会话部署形态）。
        poll_interval_seconds: 采集轮询间隔秒数（出站请求量的唯一闸）。
        max_messages_per_poll: 单次采集消息上限（1-100——脚本取时间序末尾）。
        evaluate_max_chars: 单次页面求值结果字符上限（字符——下界 / 上界
            1024-1048576 与浏览器 evaluate 工具的 wire 契约一致；超限受控
            失败而非静默截断）。
        evaluate_timeout_ms: 单次页面求值超时毫秒（毫秒——下界 / 上界
            100-120000 与浏览器 evaluate 工具的 wire 契约一致）。
        backoff_base_seconds: 轮询失败退避基数秒。
        backoff_max_seconds: 退避封顶秒数（不得小于基数）。
    """

    enabled: bool = Field(default=False, description="是否启用抖音 web 通道")
    chat_url: str = Field(
        default="",
        description="会话页 URL（空 = 不导航，沿用 sidecar 当前页面）",
    )
    conversation_id: str = Field(
        default="",
        description="目标会话标识（空 = 由页面 URL 推断 / default 兜底）",
    )
    poll_interval_seconds: float = Field(
        default=5.0, gt=0, description="采集轮询间隔秒数"
    )
    max_messages_per_poll: int = Field(
        default=20, ge=1, le=100, description="单次采集消息上限（1-100）"
    )
    evaluate_max_chars: int = Field(
        default=262144,
        ge=1024,
        le=1048576,
        description="单次页面求值结果字符上限（字符——边界与浏览器 evaluate 工具 wire 契约一致）",
    )
    evaluate_timeout_ms: int = Field(
        default=15000,
        ge=100,
        le=120000,
        description="单次页面求值超时毫秒（毫秒——边界与浏览器 evaluate 工具 wire 契约一致）",
    )
    backoff_base_seconds: float = Field(default=2.0, gt=0, description="轮询失败退避基数秒")
    backoff_max_seconds: float = Field(default=60.0, gt=0, description="退避封顶秒数")

    model_config = SettingsConfigDict(
        env_prefix="DOUYIN_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("chat_url")
    @classmethod
    def _validate_chat_url(cls, value: str) -> str:
        """校验会话页 URL（空串合法 = 不导航；非空必须 http/https）。

        Args:
            value: 原始配置值。

        Returns:
            去除首尾空白后的值。

        Raises:
            ValueError: 非空且协议不是 http/https（navigate 工具会拒绝，
                此处提前在配置面 fail fast）。
        """
        cleaned = value.strip()
        if cleaned and not cleaned.startswith(("http://", "https://")):
            raise ValueError("DOUYIN_CHAT_URL 必须是 http/https URL（空串 = 不导航）")
        return cleaned

    @model_validator(mode="after")
    def _verify_backoff_bounds(self) -> DouyinChannelSettings:
        """校验退避边界（封顶不得小于基数）。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: ``backoff_max_seconds < backoff_base_seconds``。
        """
        if self.backoff_max_seconds < self.backoff_base_seconds:
            raise ValueError(
                f"backoff_max_seconds({self.backoff_max_seconds}) 不得小于 "
                f"backoff_base_seconds({self.backoff_base_seconds})"
            )
        return self


class SmsForwarderChannelSettings(BaseSettings):
    """SmsForwarder 短信 / 通知转发通道配置（env_prefix=``SMS_FORWARDER_``）。

    入站通道：手机端 SmsForwarder 应用把短信 / 通知以 HTTP POST 转发到
    ``/api/v1/channels/sms-forwarder``；手机端在自定义请求头或查询参数里
    携带与 ``token`` 相同的鉴权值。锁定决策：``enabled=False``（默认）——
    零配置开发可用、测试 hermetic；``enabled=True`` 时 app lifespan 装配
    入站 runner（有界队列 + 固定 worker）与仅入站适配器。

    语义边界（与通道中立路由器的衔接）：

        - **仅入站**：SmsForwarder 的主动控制 API 并非所有部署形态都可用，
          本通道不做出站发送。适配器发送面返回空投递结果；人格回复仍照常
          生成并写入会话 / 记忆，供后续回合引用，手机端由用户自行阅读或
          回复（后续扩展可接主动控制 API）。
        - **短信默认接收、通知默认忽略**：``notifications_enabled=False``
          时 ``kind=notification`` 的转发按不可路由事件确认丢弃（不登记
          去重——手机端重投仍有意义）；短信（``kind=SMS`` / 缺省）恒接收。
        - **发送者不是人格身份**：手机号 / 联系名只作为会话键与来源标识；
          默认来源分级为 ``peer``（第三方发送者），仅当发送者命中
          ``owner_numbers`` 时才按主人来源落档。
        - **鉴权**：``token`` 非空时要求请求携带同一 token（常量时间比较）；
          空 = 开发 / 测试形态鉴权关闭。``ENV=prod`` 且本通道启用时空 token
          拒绝启动（见
          :func:`packages.harness.config.auth_policy.ensure_auth_policy`）。

    Attributes:
        enabled: 是否启用 SmsForwarder 入站通道（False = 不装配 runner /
            适配器；webhook 端点照常确认并丢弃）。
        token: 入站校验 token（SecretStr——repr 不泄露；空 = 鉴权关闭）。
            手机端以 ``Authorization: Bearer`` / ``X-SmsForwarder-Token``
            请求头或 ``?token=`` 查询参数携带同一值。
        notifications_enabled: 是否接收 ``kind=notification`` 的转发
            （False = 仅短信；通知事件确认丢弃）。
        owner_numbers: 属主号码 / 联系名清单（逗号分隔；空 = 全部发送者
            按 peer 落档）。命中时该会话的入站来源分级为 owner。
        max_body_bytes: 入站 webhook 请求体字节上限（字节——手机端转发是
            短文本载荷，默认 64 KiB 足够；下界 1，0 会拒绝所有请求）。
        content_dedup_window_ms: 无 ``msgid`` 载荷的内容去重窗口毫秒
            （毫秒——同发送者 + 同正文在窗口内只路由一次；0 = 不做内容
            去重，无 ``msgid`` 载荷重投即重路由）。
    """

    enabled: bool = Field(default=False, description="是否启用 SmsForwarder 入站通道")
    token: SecretStr = Field(
        default=SecretStr(""),
        description="入站校验 token（空 = 鉴权关闭；手机端以请求头或查询参数携带同一值）",
    )
    notifications_enabled: bool = Field(
        default=False,
        description="是否接收 kind=notification 的转发（False = 仅短信；通知事件确认丢弃）",
    )
    owner_numbers: str = Field(
        default="",
        description="属主号码 / 联系名清单（逗号分隔；空 = 全部发送者按 peer 落档）",
    )
    max_body_bytes: int = Field(
        default=64 * 1024,
        ge=1,
        description="入站 webhook 请求体字节上限（字节——短文本转发载荷）",
    )
    content_dedup_window_ms: int = Field(
        default=120_000,
        ge=0,
        description="无 msgid 载荷的内容去重窗口毫秒（毫秒；0 = 不做内容去重）",
    )

    model_config = SettingsConfigDict(
        env_prefix="SMS_FORWARDER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class WhatsAppChannelSettings(BaseSettings):
    """WhatsApp Cloud API 通道配置（env_prefix=``WHATSAPP_``——channels 域）。

    入站经 Meta webhook 推送（hub 校验 + ``X-Hub-Signature-256`` HMAC
    校验），出站经 Graph API 文本消息发送。锁定决策：``enabled=False``
    （默认）——零配置开发可用、测试 hermetic；``enabled=True`` 时 app
    lifespan 装配有界入站 runner 与文本出站适配器（24 小时客户服务窗
    判定——超窗自由格式消息拒绝，模板消息暂未实现）。

    凭据面（SecretStr 三分量——repr 不泄露）：
    ``verify_token``（hub 握手比对）、``app_secret``（webhook 签名密钥）、
    ``access_token``（Graph API Bearer）。``ENV=prod`` 且本通道启用时
    四项（上述三者 + ``phone_number_id``）任一为空即拒绝启动（见
    :func:`packages.harness.config.auth_policy.ensure_auth_policy`）；
    非生产环境空值分别表示对应校验关闭 / 发送时拒绝（开发 / 测试形态）。

    ``owner_numbers`` 使用 WhatsApp 独立归一（保留国家码，与短信口径
    不同）——清单条目须含国家码（如 ``+86 138 0013 8000``）；默认全部
    发送者按 ``peer`` 落档，仅命中清单时按主人来源处理。

    Attributes:
        enabled: 是否启用 WhatsApp Cloud API 通道（False = 不装配 runner /
            适配器；webhook 端点照常确认并丢弃）。
        verify_token: Meta webhook hub 校验 token（SecretStr；空 = 校验关闭，
            仅限开发 / 测试形态）。
        app_secret: Meta 应用密钥（SecretStr——webhook 签名 HMAC 密钥；
            空 = 签名校验关闭，仅限开发 / 测试形态）。
        access_token: Graph API 永久访问令牌（SecretStr；空 = 发送时以
            ``CHANNEL_TOKEN_MISSING`` 拒绝）。
        phone_number_id: 企业号码 ID（Graph API 出站路径段；启用时必填）。
        api_version: Graph API 版本段（默认 ``v21.0``）。
        api_base: Graph API 基础 URL（默认 ``https://graph.facebook.com``）。
        owner_numbers: 属主号码清单（逗号分隔；须含国家码，如
            ``+86 138 0013 8000``；空 = 全部发送者按 peer 落档）。
        max_body_bytes: 入站 webhook 请求体字节上限（字节——消息文本 /
            状态回执的推送载荷；下界 1，0 会拒绝所有请求且签名校验在体
            读取之后）。
        request_timeout_seconds: 单次 Graph API 请求超时秒数（秒——出站
            文本发送面的整体预算）。
    """

    enabled: bool = Field(default=False, description="是否启用 WhatsApp Cloud API 通道")
    verify_token: SecretStr = Field(
        default=SecretStr(""),
        description="Meta webhook hub 校验 token（空 = 校验关闭，仅开发 / 测试形态）",
    )
    app_secret: SecretStr = Field(
        default=SecretStr(""),
        description="Meta 应用密钥（webhook 签名 HMAC；空 = 签名校验关闭，仅开发 / 测试形态）",
    )
    access_token: SecretStr = Field(
        default=SecretStr(""),
        description="Graph API 永久访问令牌（空 = 发送时拒绝）",
    )
    phone_number_id: str = Field(
        default="", description="企业号码 ID（Graph API 出站路径段；启用时必填）"
    )
    api_version: str = Field(default="v21.0", min_length=1, description="Graph API 版本段")
    api_base: str = Field(
        default="https://graph.facebook.com", min_length=1, description="Graph API 基础 URL"
    )
    owner_numbers: str = Field(
        default="",
        description="属主号码清单（逗号分隔；须含国家码，如 +86 138 0013 8000；空 = 全部发送者按 peer 落档）",
    )
    max_body_bytes: int = Field(
        default=64 * 1024,
        ge=1,
        description="入站 webhook 请求体字节上限（字节——消息文本 / 状态回执推送载荷）",
    )
    request_timeout_seconds: float = Field(
        default=15.0, gt=0, description="单次 Graph API 请求超时（秒）"
    )

    model_config = SettingsConfigDict(
        env_prefix="WHATSAPP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class ChannelCommonSettings(BaseSettings):
    """通道公共容量配置（env_prefix=``CHANNEL_``——channels 域各通道共享）。

    各通道按自身具备的机制共用其中的值：去重窗口六个通道都读（telegram /
    QQ / 企微 / 抖音 / SmsForwarder / WhatsApp——含 QQ / 短信 / WhatsApp
    的 webhook 直调窗口）；入站队列 / worker / 观测节流为五个 runner 读
    （QQ / 企微 / SmsForwarder / WhatsApp / Telegram——Telegram 的长轮询
    runner 与 webhook runner 同形：入站经有界队列 + 固定 worker 消费）；
    附件 url 源重定向跳数与出站附件字节帽只有企微 runner 读。装配面
    （``app/main.py``）从 ``settings.channels.common`` 读取并把值作为
    **必填**构造参数传给各 runner——runner 侧不再持有同名常量兜底，
    直构造方一律显式给值。

    Attributes:
        dedup_window_size: 入站去重窗口容量（条——message_id / msgid /
            wamid 已见键上限，超出按 FIFO 淘汰最旧）。
        inbound_queue_size: 有界入站队列容量（条——队列满即丢弃该消息并计数）。
        inbound_worker_count: 入站 worker 数（个——多 worker 只提升跨聊天
            并行度，同聊天由路由器 per-chat 锁串行）。
        stats_interval_ms: 入站队列观测 INFO 节流间隔（毫秒——仅队列深度
            > 0 或丢弃有增量时输出）。
        media_max_redirects: 出站附件 ``url`` 源手动重定向跟随上限（跳——
            每跳重新校验目标防跳转私网）。
        outbound_attachment_max_bytes: 出站附件字节上限（字节——base64 /
            url / path 三种媒体源统一封顶，超限逐附件受控失败）。
    """

    dedup_window_size: int = Field(
        default=1024, ge=1, description="入站去重窗口容量（条——已见键上限，超容 FIFO 淘汰）"
    )
    inbound_queue_size: int = Field(
        default=64, ge=1, description="有界入站队列容量（条——队列满即丢弃并计数）"
    )
    inbound_worker_count: int = Field(
        default=2, ge=1, description="入站 worker 数（个——多 worker 只提升跨聊天并行度）"
    )
    stats_interval_ms: int = Field(
        default=60_000, ge=1, description="入站队列观测 INFO 节流间隔（毫秒）"
    )
    media_max_redirects: int = Field(
        default=3, ge=1, description="出站附件 url 源重定向跟随上限（跳——每跳重新校验）"
    )
    outbound_attachment_max_bytes: int = Field(
        default=8 * 1024 * 1024, ge=1, description="出站附件字节上限（字节——三种媒体源统一封顶）"
    )

    model_config = SettingsConfigDict(
        env_prefix="CHANNEL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class ChannelsSettings(BaseModel):
    """通道域配置分节（``Settings.channels``——多平台通道聚合容器）。

    当前含 telegram、qq（NapCat / OneBot v11）、企业微信智能机器人长连接、
    抖音 web、GUI 微信实验轨、SmsForwarder 短信 / 通知转发与 WhatsApp Cloud
    API 七个子模型；七个子模型之外另有 ``common`` 公共容量分节
    （``CHANNEL_`` env 面——各通道按自身机制共用的去重窗 / 队列 / worker /
    观测间隔 / 重定向跳数 / 附件字节帽，见 :class:`ChannelCommonSettings`）；
    多通道扩展（B站等）在此追加同级子模型（各自独立 env_prefix 的
    ``BaseSettings``——本工程约定：env 面子配置为 BaseSettings，聚合容器为
    普通 BaseModel）。

    Attributes:
        telegram: Telegram 通道配置（默认关闭）。
        qq: QQ 通道配置（默认关闭——NapCat OneBot v11）。
        wecom: 企业微信智能机器人长连接配置（默认关闭）。
        douyin: 抖音 web 通道配置（默认关闭——浏览器 sidecar 底座）。
        wechat_gui: GUI 微信实验轨配置（默认关闭——沙盒截图 + 键鼠注入）。
        sms_forwarder: SmsForwarder 短信 / 通知转发配置（默认关闭；仅入站）。
        whatsapp: WhatsApp Cloud API 配置（默认关闭；webhook 入站 + 文本出站）。
        common: 通道公共容量配置（各通道按自身机制共用的容量旋钮——
            ``CHANNEL_`` env 面）。
    """

    telegram: TelegramSettings = Field(
        default_factory=TelegramSettings, description="Telegram 通道配置"
    )
    qq: QqChannelSettings = Field(default_factory=QqChannelSettings, description="QQ 通道配置")
    wecom: WecomChannelSettings = Field(
        default_factory=WecomChannelSettings, description="企业微信智能机器人长连接配置"
    )
    douyin: DouyinChannelSettings = Field(
        default_factory=DouyinChannelSettings, description="抖音 web 通道配置"
    )
    wechat_gui: WechatGuiSettings = Field(
        default_factory=WechatGuiSettings, description="GUI 微信实验轨配置"
    )
    sms_forwarder: SmsForwarderChannelSettings = Field(
        default_factory=SmsForwarderChannelSettings,
        description="SmsForwarder 短信 / 通知转发配置（仅入站）",
    )
    whatsapp: WhatsAppChannelSettings = Field(
        default_factory=WhatsAppChannelSettings,
        description="WhatsApp Cloud API 配置（webhook 入站 + 文本出站）",
    )
    common: ChannelCommonSettings = Field(
        default_factory=ChannelCommonSettings,
        description="通道公共容量配置（去重窗 / 队列 / worker / 观测间隔 / 重定向 / 附件帽）",
    )


class TtsSettings(BaseSettings):
    """TTS 语音合成配置（env_prefix=``VOICE_TTS_``——voice 域）。

    锁定决策：``enabled=False``（默认）——语音是可选能力面：CosyVoice3
    包装服务是部署机上的外部本地进程（权重经 ``models/`` 子模块承载，
    compose 接线属部署侧事务），缺省零配置开发可用、测试 hermetic；
    ``enabled=True`` 时 voice 域 API / CLI ``--voice`` 方可消费。

    Attributes:
        enabled: 是否启用 TTS 合成（False = voice API / CLI 拒绝）。
        base_url: CosyVoice 包装服务基础 URL（部署契约见 harness/voice/
            tts_client 模块 docstring——POST /tts → audio/wav）。
        model_entry: 用量记账的模型条目名（usage 行 model_entry 列）。
        request_timeout_seconds: 单次合成请求超时秒数（音频合成耗时
            显著长于普通 API）。
        default_speaker: 缺省发音人（无人格 voice_profile 绑定时的回落
            值——CosyVoice 预置 speaker 名）。
        default_speed: 缺省语速（0.5-2.0；1.0 为自然语速）。
        text_max_chars: 单次合成文本上限（字符；``min_length=1`` 的请求
            文本面拒绝界——0 会让每一条非空文本都被拒绝，故下限 1；
            实时语音单句帽不得高于本键，超出在聚合器构造期拒绝）。
        daily_budget_global: 全局每日 TTS 合成调用数上限（0 = 不限；
            不得高于 ``USAGE_DAILY_BUDGET_MAX``——各分面每日预算的统一
            上限键，缺省 10,000；按 usage 行计数，跨 worker 近似一致
            ——软竞态）。
        daily_budget_persona: 单人格每日 TTS 合成调用数上限（0 = 不限；
            不得高于 ``USAGE_DAILY_BUDGET_MAX``；仅人格上下文调用受
            此档约束）。
        streaming_enabled: 流式合成通道开关（``VOICE_TTS_STREAMING_ENABLED``
            ——默认 false，关闭时走既有整句批量合成；两段式：能力总闸与
            流式通道分离，关闭不影响批量主链）。
        streaming_base_url: 流式合成 WebSocket 端点（部署契约见
            harness/voice/tts_stream_client 模块 docstring）。
        streaming_model: 流式合成握手的 model 字段值（部署侧模型名）。
        streaming_timeout_seconds: 流式合成握手 / 分片等待超时秒数。
        streaming_sample_rate_hz: 流式合成输出的 PCM16 采样率（Hz——下行
            WAV 封装用；CosyVoice 流式解码缺省 24kHz）。
    """

    enabled: bool = Field(default=False, description="是否启用 TTS 语音合成")
    base_url: str = Field(
        default="http://127.0.0.1:9880", min_length=1, description="CosyVoice 包装服务基础 URL"
    )
    model_entry: str = Field(
        default="cosyvoice3", min_length=1, description="用量记账模型条目名"
    )
    request_timeout_seconds: float = Field(
        default=30.0, gt=0, description="单次合成请求超时（秒）"
    )
    default_speaker: str = Field(
        default="中文女", min_length=1, description="缺省发音人（CosyVoice 预置 speaker）"
    )
    default_speed: float = Field(default=1.0, ge=0.5, le=2.0, description="缺省语速（0.5-2.0）")
    text_max_chars: int = Field(
        default=500,
        ge=1,
        description=(
            "单次合成文本上限（字符；0 与负值使 ``min_length=1`` 的请求"
            "文本面恒拒绝——下限 1；实时语音单句帽"
            " REALTIME_VOICE_SENTENCE_MAX_CHARS 不得高于本键，超出在"
            "聚合器构造期拒绝）"
        ),
    )
    daily_budget_global: int = Field(
        default=0,
        ge=0,
        validation_alias="TTS_DAILY_BUDGET_GLOBAL",
        description=(
            "全局每日 TTS 合成调用数上限（0 = 不限；不得高于 USAGE_DAILY_BUDGET_MAX"
            "——缺省 10,000，超出启动即拒绝；按 usage 行计数，跨 worker 近似一致）"
        ),
    )
    daily_budget_persona: int = Field(
        default=0,
        ge=0,
        validation_alias="TTS_DAILY_BUDGET_PERSONA",
        description=(
            "单人格每日 TTS 合成调用数上限（0 = 不限；不得高于 USAGE_DAILY_BUDGET_MAX"
            "——缺省 10,000；仅人格上下文调用受约束）"
        ),
    )
    streaming_enabled: bool = Field(
        default=False,
        description="流式合成通道开关（False = 走既有整句批量合成；失败自动回退批量）",
    )
    streaming_base_url: str = Field(
        default="ws://127.0.0.1:9880/realtime",
        min_length=1,
        description="CosyVoice 流式合成 WebSocket 端点（部署契约见 tts_stream_client）",
    )
    streaming_model: str = Field(
        default="cosyvoice3", min_length=1, description="流式合成握手 model 字段值"
    )
    streaming_timeout_seconds: float = Field(
        default=10.0, gt=0, description="流式合成握手 / 分片等待超时（秒）"
    )
    streaming_sample_rate_hz: int = Field(
        default=24000,
        ge=8000,
        le=48000,
        description="流式合成输出 PCM16 采样率（Hz——下行 WAV 封装用）",
    )

    model_config = SettingsConfigDict(
        env_prefix="VOICE_TTS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )


class AsrSettings(BaseSettings):
    """ASR 语音识别配置（env_prefix=``VOICE_ASR_``——voice 域）。

    锁定决策：``enabled=False``（默认）——与 TtsSettings 同可选能力面
    语义（Qwen3-ASR 经 vLLM 工具链以 OpenAI 兼容 audio 端点部署——
    部署契约见 harness/voice/asr_client 模块 docstring）。

    Attributes:
        enabled: 是否启用 ASR 转写（False = voice API 拒绝）。
        base_url: Qwen3-ASR 服务基础 URL（OpenAI 兼容路径由客户端拼接）。
        model_entry: 用量记账的模型条目名（兼作 multipart ``model`` 字段
            值——与部署侧模型 id 同名约定）。
        request_timeout_seconds: 单次转写请求超时秒数（音频上传 + 转写）。
        language: 缺省语言提示（None = 端点自动检测；请求级参数覆盖）。
        max_upload_bytes: ASR 上传请求体大小上限（字节；25MB 量级——
            音频载荷体积天然大于截图，与 look_at 图像上限键
            ``LOOK_AT_IMAGE_MAX_BYTES``（缺省 10485760 字节）同为
            资源面守卫但量级不同）。
        daily_budget_global: 全局每日 ASR 转写调用数上限（0 = 不限；
            不得高于 ``USAGE_DAILY_BUDGET_MAX``——各分面每日预算的统一
            上限键，缺省 10,000；按 usage 行计数，跨 worker 近似一致
            ——软竞态）。
        daily_budget_persona: 单人格每日 ASR 转写调用数上限（0 = 不限；
            不得高于 ``USAGE_DAILY_BUDGET_MAX``；仅人格上下文调用受
            此档约束）。
        streaming_enabled: 流式识别通道开关（``VOICE_ASR_STREAMING_ENABLED``
            ——默认 false，关闭时走既有整段批量转写；失败自动回退批量）。
        streaming_base_url: 流式识别 WebSocket 端点（部署契约见
            harness/voice/asr_stream_client 模块 docstring——沿用语部分节
            凭据，不重复鉴权键）。
        streaming_model: 流式识别握手的 model 字段值（部署侧模型名）。
        streaming_timeout_seconds: 流式识别握手 / 事件等待超时秒数。
        stream_send_queue_max: 喂帧发送队列上限（帧；溢出丢最旧——实时
            识别宁丢旧帧不阻塞收帧循环；0 会在流式客户端构造期被拒绝，
            故下限 1）。
        stream_close_timeout_seconds: 流式连接关闭握手预算秒数（对端不回
            关闭帧时仍须有界返回；0 会让握手零预算立即中止，故须为正）。
    """

    enabled: bool = Field(default=False, description="是否启用 ASR 语音识别")
    base_url: str = Field(
        default="http://127.0.0.1:8082", min_length=1, description="Qwen3-ASR 服务基础 URL"
    )
    model_entry: str = Field(
        default="qwen3-asr-0.6b", min_length=1, description="用量记账模型条目名（兼模型 id）"
    )
    request_timeout_seconds: float = Field(
        default=60.0, gt=0, description="单次转写请求超时（秒）"
    )
    language: str | None = Field(
        default=None, description="缺省语言提示（None = 端点自动检测）"
    )
    max_upload_bytes: int = Field(
        default=26214400,
        ge=1024,
        description="ASR 上传请求体上限（字节；25MB 量级——音频体积天然大于截图，"
        "与 look_at 图像上限键 LOOK_AT_IMAGE_MAX_BYTES（缺省 10485760 字节）"
        "同为资源面守卫）",
    )
    daily_budget_global: int = Field(
        default=0,
        ge=0,
        validation_alias="ASR_DAILY_BUDGET_GLOBAL",
        description=(
            "全局每日 ASR 转写调用数上限（0 = 不限；不得高于 USAGE_DAILY_BUDGET_MAX"
            "——缺省 10,000，超出启动即拒绝；按 usage 行计数，跨 worker 近似一致）"
        ),
    )
    daily_budget_persona: int = Field(
        default=0,
        ge=0,
        validation_alias="ASR_DAILY_BUDGET_PERSONA",
        description=(
            "单人格每日 ASR 转写调用数上限（0 = 不限；不得高于 USAGE_DAILY_BUDGET_MAX"
            "——缺省 10,000；仅人格上下文调用受约束）"
        ),
    )
    streaming_enabled: bool = Field(
        default=False,
        description="流式识别通道开关（False = 走既有整段批量转写；失败自动回退批量）",
    )
    streaming_base_url: str = Field(
        default="ws://127.0.0.1:8082/v1/realtime",
        min_length=1,
        description="Qwen3-ASR 流式识别 WebSocket 端点（部署契约见 asr_stream_client）",
    )
    streaming_model: str = Field(
        default="qwen3-asr-flash-realtime",
        min_length=1,
        description="流式识别握手 model 字段值",
    )
    streaming_timeout_seconds: float = Field(
        default=5.0, gt=0, description="流式识别握手 / 事件等待超时（秒）"
    )
    stream_send_queue_max: int = Field(
        default=32,
        ge=1,
        le=4096,
        description="流式识别喂帧发送队列上限（帧；溢出丢最旧——逐句 TTS 同类队列的既有界）",
    )
    stream_close_timeout_seconds: float = Field(
        default=1.0,
        gt=0,
        description="流式连接关闭握手预算（秒；对端不回关闭帧时仍须有界返回）",
    )

    model_config = SettingsConfigDict(
        env_prefix="VOICE_ASR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @field_validator("language", mode="before")
    @classmethod
    def _empty_language_to_none(cls, value: object) -> object:
        """env 面空字符串 / 纯空白归一为 None（自动检测语义）。

        Args:
            value: 原始值（env 注入时空字符串 = 未设置）。

        Returns:
            空 / 纯空白字符串归一为 None；其余原样返回。
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value


class VoiceSettings(BaseModel):
    """语音域配置分节（``Settings.voice``——TTS / ASR 聚合容器）。

    与 ``ChannelsSettings`` 同约定：env 面子配置为独立 env_prefix 的
    ``BaseSettings``，聚合容器为普通 BaseModel。

    Attributes:
        tts: TTS 合成配置（默认关闭——CosyVoice3 包装服务）。
        asr: ASR 转写配置（默认关闭——Qwen3-ASR OpenAI 兼容端点）。
    """

    tts: TtsSettings = Field(default_factory=TtsSettings, description="TTS 合成配置")
    asr: AsrSettings = Field(default_factory=AsrSettings, description="ASR 转写配置")


class WebSearchSettings(BaseSettings):
    """联网搜索运营配置（env_prefix=``SEARCH_``——search 域）。

    锁定决策：``enabled=False``（默认）——联网搜索是
    **可选能力面**（外部搜索 provider 经 HTTP 契约消费），缺省零配置
    开发可用、测试 hermetic；``enabled=True`` 且 config.yaml ``search``
    段无 provider 条目时启动期 fail fast（中文错误）。

    本类同时是 config.yaml ``search.web_search`` 子块的类型（分层加载链
    单类双源——yaml 子块键优先于 SEARCH_* env，与「代码默认 < .env <
    env < config.yaml」的文档化优先级一致：yaml 提供的键覆盖 env，
    未提供的键回落 env / 代码默认）。provider CRUD 持久化 ``search``
    段时会把当前生效值（env 已合并）一并落盘——yaml 是最高层，写入
    即固化（运维在 env 调值后再做 CRUD 会把 env 值固化进 yaml，
    .bak 备份与审计面可回溯）。

    Attributes:
        enabled: 是否启用联网搜索能力（False = 工具面 / 服务面不装配）。
        tool_enabled: 是否注册 ``web_search`` LLM 工具（duty 工具循环 +
            chat 工具循环共用；**工具仅在 enabled 与本开关同时为真时
            注册**——两级开关：能力总闸 + 工具面曝光闸）。
        daily_budget_per_persona: 单人格每日搜索调用数预算（按 usage
            行计数——含失败尝试行，防 provider 故障重试风暴绕过预算）。
        daily_budget_global: 全局每日搜索调用数预算（全部人格合计）。
        cooldown_seconds: provider 失败降级冷却秒数（冷却窗口内跳过
            该 provider 直落下一级；全部降级 → 清晰业务异常）。
    """

    enabled: bool = Field(default=False, description="是否启用联网搜索能力")
    tool_enabled: bool = Field(
        default=False, description="是否注册 web_search 工具（需 enabled 同时为真）"
    )
    daily_budget_per_persona: int = Field(
        default=50, ge=1, description="单人格每日搜索调用数预算"
    )
    daily_budget_global: int = Field(default=200, ge=1, description="全局每日搜索调用数预算")
    cooldown_seconds: int = Field(
        default=60, ge=1, description="provider 失败降级冷却秒数"
    )

    model_config = SettingsConfigDict(
        env_prefix="SEARCH_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class LookAtSettings(BaseSettings):
    """看图配置（env_prefix=``LOOK_AT_``——multimodal 域 look_at 请求面）。

    look_at 是视觉理解能力面（Qwen3-VL 经 OpenAI 兼容端点承接）；两键
    约束请求面的单一校验真源 ``LookAtRequestModel``——校验运行时重建设置
    类读生效值，env 即改即生效。图像以内存字节承接，上限是资源面守卫
    （防无限请求体内存缓冲；调用方先行压缩 / 裁剪）。

    Attributes:
        image_max_bytes: 单次 look_at 图像上限（字节；0 会拒绝每一张
            非空图像，故下限 1。约束（关系，非下界）：不得低于浏览器
            sidecar 的截图上限（6 MiB——sidecar 截图经 look_at 链路
            理解），否则每一张截图都在请求校验面被拒绝）。
        question_max_chars: 聚焦问题上限（字符；问题是大方向提示而非
            长指令，0 会拒绝每一个非空问题，故下限 1）。
    """

    image_max_bytes: int = Field(
        default=10_485_760,
        ge=1,
        description=(
            "单次 look_at 图像上限（字节；资源面守卫——超过由调用方先行"
            "压缩 / 裁剪。约束：不得低于浏览器 sidecar 的截图上限"
            "（6 MiB），否则 sidecar 截图在 look_at 请求校验面全被拒绝）"
        ),
    )
    question_max_chars: int = Field(
        default=200,
        ge=1,
        description="聚焦问题上限（字符；问题是大方向提示，不是长指令）",
    )

    model_config = SettingsConfigDict(
        env_prefix="LOOK_AT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class UsageSettings(BaseSettings):
    """用量预算配置（env_prefix=``USAGE_``）。

    单一键 ``USAGE_DAILY_BUDGET_MAX`` 承载全部每日预算分面（LLM / TTS /
    ASR / 声纹 / 搜索）的统一上限：各分面的 ``daily_budget_*`` 预算值不得
    高于本键——env 面在聚合器 ``Settings`` 构造期统一裁决（跨分节规则
    不落在任何分节类上），search 段 yaml 面由搜索注册表 loader 以同一
    规则拒绝。0 被拒绝：预算以每日调用数计（单位 = 次调用/日），上限
    为 0 会拒绝每一次调用——各分面「不限」语义由各预算键自身的 0 承载，
    本键只承载上限。上限同时是计数查询成本的护栏：预算闸按 usage 行
    游标分页计数，计数容量从本键派生（``USAGE_DAILY_BUDGET_MAX`` ÷
    每页 200 行，向上取整），误配的巨大值会让饱和计数退化为长串顺序
    查询——1_000_000 封顶挡住这类值。

    Attributes:
        daily_budget_max: 单日预算上限（单位 = 次调用/日；各分面
            ``daily_budget_*`` 预算的统一上限，≥1——0 会拒绝每一次调用，
            ≤1_000_000——饱和计数的顺序查询量护栏）。
    """

    daily_budget_max: int = Field(
        default=10_000,
        ge=1,
        le=1_000_000,
        description=(
            "单日预算上限（次调用/日；各分面 daily_budget_* 预算的统一上限"
            "——预算高于本值启动即拒绝；0 会拒绝每一次调用故下限为 1；"
            "1_000_000 为饱和计数成本的误值护栏）"
        ),
    )

    model_config = SettingsConfigDict(
        env_prefix="USAGE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


#: 各分面日预算字段登记表——(Settings 上的分节路径, 字段名, 运维 env 键)。
#: ``Settings`` 的聚合期校验（各分面预算不得高于 ``USAGE_DAILY_BUDGET_MAX``）
#: 是本表的唯一生产读者；env 键取运维实际设置的键——TTS / ASR 两分节的
#: 预算字段经 validation_alias 改名，类前缀 ``VOICE_TTS_`` / ``VOICE_ASR_``
#: 形态的键无人读取。
_DAILY_BUDGET_ROWS: tuple[tuple[str, str, str], ...] = (
    ("llm", "daily_budget_global", "LLM_DAILY_BUDGET_GLOBAL"),
    ("llm", "daily_budget_persona", "LLM_DAILY_BUDGET_PERSONA"),
    ("voice.tts", "daily_budget_global", "TTS_DAILY_BUDGET_GLOBAL"),
    ("voice.tts", "daily_budget_persona", "TTS_DAILY_BUDGET_PERSONA"),
    ("voice.asr", "daily_budget_global", "ASR_DAILY_BUDGET_GLOBAL"),
    ("voice.asr", "daily_budget_persona", "ASR_DAILY_BUDGET_PERSONA"),
    ("voiceprint", "daily_budget_global", "VOICEPRINT_DAILY_BUDGET_GLOBAL"),
    ("voiceprint", "daily_budget_persona", "VOICEPRINT_DAILY_BUDGET_PERSONA"),
    ("search", "daily_budget_per_persona", "SEARCH_DAILY_BUDGET_PER_PERSONA"),
    ("search", "daily_budget_global", "SEARCH_DAILY_BUDGET_GLOBAL"),
)


class Settings(BaseSettings):
    """全局配置聚合器——所有 env 面子配置的聚合入口。

    用法::

        from packages.harness.config.models import settings
        settings.server.host
        settings.database.type

    模块级 ``settings`` 不在导入期构造：首次属性访问时经 ``Settings()``
    构建并缓存进模块全局（PEP 562）。导入本模块不构造聚合器与单例——
    各子配置的缺省实例仍在导入期构造并读取环境，所以名字字段留空这一
    类配置不完整不再让导入本身失败，配置损坏的目录里向导与工具仍可
    导入本模块。首次访问发现配置不完整或非法时以 ``CONFIG_INVALID``
    拒绝启动并点名全部违规位置。
    测试经显式值构造隔离实例（``Settings(database=DatabaseConfig(type="sqlite"))``），
    零真实配置依赖；生产使用模块级单例 ``settings``（.env + 进程环境变量）。
    ``env_nested_delimiter="__"`` 允许 ``DATABASE__POOL_SIZE`` 形式的嵌套
    覆盖，同时各子配置自身的 env_prefix 独立生效（如 ``DATABASE_POOL_SIZE``）。

    Attributes:
        server: Web 服务配置。
        database: 数据库连接配置。
        log: 日志配置。
        pools: 共享池配置。
        llm: LLM 默认端点 env 面。
        seekdb: SeekDB 检索存储配置（enabled=False 默认——SQLite 回退）。
        channels: 通道域配置分节（telegram / qq 默认关闭）。
        duty: 值班轮配置（默认关闭）。
        dream_schedule: 梦境定时调度配置（默认关闭）。
        scheduler: 中央调度器配置（tick 间隔 + 停机排水封顶）。
        reminders: 提醒投递配置（失败上限 / 扫描批量 / 扫描间隔——
            REMINDER_ env 面）。
        tools_sandbox: 工具沙盒配置（默认关闭；沙盒为可选
            运行时，duty 工具面在沙盒不可达时回落到内置工具）。
        tools_browser_sidecar: 浏览器 sidecar 配置（默认关闭；sidecar
            为可选运行时——JS 渲染回退面，duty / chat 工具面在 sidecar
            不可达时回落到既有工具集）。
        voice: 语音域配置（TTS / ASR 默认关闭；外部本地
            模型服务经 HTTP 契约消费，部署接线属部署侧事务）。
        realtime_voice: 实时语音会话配置（默认关闭——REALTIME_VOICE_
            env 面；物理定义在
            :class:`packages.harness.voice.realtime_models.
            RealtimeVoiceSettings`，此处聚合引用）。
        voiceprint: 声纹配置（默认关闭——VOICEPRINT_ env 面；物理定义在
            :class:`packages.harness.voice.voiceprint_models.VoiceprintSettings`）。
        sticker: 表情包库配置（默认关闭——STICKER_ env 面；物理定义在
            :class:`packages.harness.multimodal.sticker_models.StickerSettings`）。
        look_at: 看图配置（look_at 请求面图像 / 聚焦问题边界——LOOK_AT_
            env 面）。
        search: 联网搜索运营配置（开关 / 工具面 / 预算 / 冷却——
            SEARCH_ env 面；provider 注册表经 config.yaml ``search``
            段承载，见 :class:`SearchConfig`）。
        usage: 用量预算配置（各分面每日预算的统一上限——USAGE_ env 面，
            见 :class:`UsageSettings`）。
        rhythm: 拟人节律配置（默认关闭——RHYTHM_ env 面；物理定义在
            :class:`packages.harness.rhythm.rhythm_models.RhythmSettings`，
            此处聚合引用——models 与 logic 分离约定不变）。
        flow: 心流门控配置（默认关闭——FLOW_ env 面；物理定义在
            :class:`packages.harness.chat.flow_models.FlowGateSettings`，
            此处聚合引用）。
        group_persona: 群聊多人格应答配置（默认关闭——GROUP_PERSONA_
            env 面；物理定义在
            :class:`packages.harness.chat.persona_rotation_models.
            GroupPersonaSettings`，此处聚合引用）。
        intent: 意图快径配置（默认开启——INTENT_ env 面；物理定义在
            :class:`packages.harness.intent.intent_models.IntentSettings`，
            此处聚合引用）。
        env: 运行环境标识（local / dev / test / prod——prod 触发生产
            鉴权 fail-closed 策略）。
    """

    server: ServerConfig = ServerConfig()
    database: DatabaseConfig = DatabaseConfig()
    log: LogConfig = LogConfig()
    pools: PoolsConfig = PoolsConfig()
    llm: LlmEndpointConfig = LlmEndpointConfig()
    seekdb: SeekDBSettings = SeekDBSettings()
    channels: ChannelsSettings = ChannelsSettings()
    duty: DutySettings = DutySettings()
    dream_schedule: DreamScheduleSettings = DreamScheduleSettings()
    scheduler: SchedulerSettings = SchedulerSettings()
    reminders: ReminderSettings = ReminderSettings()
    tools_sandbox: ToolsSandboxSettings = ToolsSandboxSettings()
    tools_browser_sidecar: ToolsBrowserSidecarSettings = ToolsBrowserSidecarSettings()
    voice: VoiceSettings = VoiceSettings()
    realtime_voice: RealtimeVoiceSettings = RealtimeVoiceSettings()
    voiceprint: VoiceprintSettings = VoiceprintSettings()
    sticker: StickerSettings = StickerSettings()
    look_at: LookAtSettings = LookAtSettings()
    search: WebSearchSettings = WebSearchSettings()
    usage: UsageSettings = UsageSettings()
    rhythm: RhythmSettings = RhythmSettings()
    flow: FlowGateSettings = FlowGateSettings()
    group_persona: GroupPersonaSettings = GroupPersonaSettings()
    intent: IntentSettings = IntentSettings()
    env: RuntimeEnv = Field(
        default=RuntimeEnv.LOCAL,
        description="运行环境标识（local / dev / test / prod）",
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _require_env_names(self) -> Settings:
        """必填环境变量名字段留空即拒绝构造（纯空白、含不可见字符、以 # 开头——名字不是开关）。

        名字字段承载密钥所在环境变量的名字，留空属配置不完整而非「关闭」。
        规则在聚合器统一裁决：子配置可单独带空名字构造（生产路径不单独
        构造子配置），聚合进 ``Settings`` 时拒绝——生产上的模块级单例与
        测试 / 工具的隔离构造 ``build_isolated_settings`` 都被覆盖。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: 任一必填名字字段留空（逐键点名并附声明默认值）。
        """
        blanks = find_blank_env_names(self)
        if blanks:
            named = "、".join(f"{key}（可填 {default}）" for key, default in blanks)
            raise ValueError(
                "环境变量名字段留空、含不可见字符或以 # 开头，拒绝启动："
                + named
                + "。这里填的是密钥所在环境变量的名字；留空不是关闭。"
            )
        return self

    @model_validator(mode="after")
    def _scheduler_stop_covers_tick_and_drain(self) -> Settings:
        """调度器停机等待必须覆盖 tick + 排水全程（聚合期跨分节校验）。

        ``SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS`` 短于
        ``SCHEDULER_TICK_SECONDS + SCHEDULER_DRAIN_TIMEOUT_SECONDS`` 之和时，
        停机 bounded 等待会在调度器仍在 tick 收尾 / 排水途中就超时 cancel
        ——优雅停机语义名存实亡。规则在聚合器统一裁决（子配置无法独立
        判断——tick 与排水在 ``SchedulerSettings``，等待在 ``ServerConfig``），
        生产模块级单例与测试 / 工具的隔离构造都被覆盖；缺省值（10.0 对
        1.0 + 5.0）通过，默认部署不被拒绝。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: 停机等待小于 tick + 排水之和（消息点名三个 env 键——
                等待 / tick / 排水——并携带当前值）。
        """
        wait = self.server.shutdown_scheduler_timeout_seconds
        tick = self.scheduler.tick_seconds
        drain = self.scheduler.drain_timeout_seconds
        # 浮点加法有舍入误差（0.1 + 0.2 > 0.3）——只拒绝确实短于之和的值，
        # 不拒绝只差浮点噪声的值。
        if wait < tick + drain and not math.isclose(wait, tick + drain):
            raise ValueError(
                "SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS 须不小于 "
                "SCHEDULER_TICK_SECONDS + SCHEDULER_DRAIN_TIMEOUT_SECONDS 之和"
                f"（当前 {wait:g}s < {tick:g}s + {drain:g}s——停机等待短于 "
                "tick + 排水会让调度任务在收尾 / 排水途中被强制取消）"
            )
        return self

    @model_validator(mode="after")
    def _daily_budgets_within_ceiling(self) -> Settings:
        """各分面每日预算不得高于 ``USAGE_DAILY_BUDGET_MAX``（聚合期跨分节校验）。

        预算计数器单日能数到的行数容量从预算上限键派生（上限 ÷ 每页
        200 行，向上取整）：预算高于上限时预算闸永远数不到预算值——
        限流静默失效而非报错。规则在聚合器统一裁决（跨分节：上限在
        ``UsageSettings``，预算分布在 LLM / 语音 / 声纹 / 搜索五个分节），
        生产模块级单例与测试 / 工具的隔离构造都被覆盖；各预算字段的
        0（不限）低于任何合法上限，默认部署不被拒绝。等于上限合法
        （恰好触发的预算闸语义不变）。search 段的 yaml 面不经过本聚合
        器，由搜索注册表 loader 以同一规则拒绝（见
        :func:`packages.harness.config.search_registry.load_search_config`）。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: 任一分面预算高于上限（消息点名该分节的运维 env
                键与其当前值、``USAGE_DAILY_BUDGET_MAX`` 与其当前值）。
        """
        ceiling = self.usage.daily_budget_max
        for path, field, env_key in _DAILY_BUDGET_ROWS:
            section: Any = self
            for part in path.split("."):
                section = getattr(section, part)
            budget = getattr(section, field)
            if budget > ceiling:
                raise ValueError(
                    f"{env_key}（当前 {budget}）须不大于 USAGE_DAILY_BUDGET_MAX"
                    f"（当前 {ceiling}）——日预算高于预算上限时预算闸永远无法"
                    "触发（计数容量按预算上限键派生）"
                )
        return self

    @model_validator(mode="after")
    def _realtime_sentence_cap_within_tts_cap(self) -> Settings:
        """实时语音单句帽不得高于 TTS 单次合成文本帽（聚合期跨分节校验）。

        实时语音按句送合成（逐句 TTS 分片播报）——单句帽高于 TTS 文本帽
        时，超过文本帽的句子在 TTS 请求校验面恒拒绝，逐句播报在该句
        永远失败；规则在聚合器统一裁决（跨分节：句帽在
        ``RealtimeVoiceSettings``，文本帽在 ``TtsSettings``），生产模块级
        单例与测试 / 工具的隔离构造都被覆盖。默认部署（80 对 500）通过。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: 单句帽高于文本帽（消息点名两个运维 env 键与各自
                当前值）。
        """
        sentence_cap = self.realtime_voice.sentence_max_chars
        tts_cap = self.voice.tts.text_max_chars
        if sentence_cap > tts_cap:
            raise ValueError(
                f"REALTIME_VOICE_SENTENCE_MAX_CHARS（当前 {sentence_cap}）须不大于 "
                f"VOICE_TTS_TEXT_MAX_CHARS（当前 {tts_cap}）——实时语音按句送合成，"
                "单句帽高于 TTS 文本帽时超帽句子在合成请求面恒被拒绝"
            )
        return self


# 全局单例——app 层 lifespan 与各业务模块共享；导入本模块不构造，
# 首次属性访问经下方模块级 __getattr__ 构建并缓存（PEP 562）。
# 测试不消费本单例（fixture 显式构造隔离 Settings，见 tests/conftest.py）。
if TYPE_CHECKING:
    settings: Settings


def _build_settings() -> Settings:
    """构造全局配置单例（校验失败收敛为 ``CONFIG_INVALID``——拒绝启动）。

    pydantic 的原始 ``ValidationError`` 含输入值转储，不适合作为启动失败
    的最终形态；此处收敛为业务异常：消息逐位置点名（复用
    ``format_validation_reason``），``details.errors`` 携带结构化清单。

    Returns:
        构造并校验通过的 :class:`Settings` 实例。

    Raises:
        BusinessException: 配置不完整或非法（``CONFIG_INVALID``）。
    """
    try:
        return Settings()
    except ValidationError as exc:
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message="配置不完整或非法，拒绝启动：" + format_validation_reason(exc, 2000),
            details={
                "errors": [
                    {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
                    for error in exc.errors()
                ]
            },
        ) from None


def __getattr__(name: str) -> Any:
    """模块级延迟属性（PEP 562）——``settings`` 首次访问时构造并缓存。

    Args:
        name: 被访问的模块属性名。

    Returns:
        ``name`` 为 ``settings`` 时返回全局配置单例。

    Raises:
        AttributeError: 访问的名字不是 ``settings``（模块无该属性）。
    """
    if name != "settings":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = _build_settings()
    globals()["settings"] = value
    return value


class MultimodalFallbackConfig(BaseModel):
    """多模态回退链配置（config.yaml ``llm.multimodal_fallback`` 段）。

    当 look_at 角色绑定的模型条目不支持多模态输入时，按
    「本地视觉端点 → 远程多模态端点」顺序回退（本地优先——低延迟 /
    零成本；远程兜底——本地不可用或能力不足）。两级均为可选配置，
    至少配置一级才构成有效回退链。

    Attributes:
        local: 本地视觉端点（低延迟辅助模型，如本地部署的 vision 模型）。
        remote: 远程多模态端点（公网 OpenAI 兼容多模态模型，兜底）。
    """

    local: LlmModelEntry | None = Field(
        default=None, description="本地视觉端点（回退链第一级，低延迟）"
    )
    remote: LlmModelEntry | None = Field(
        default=None, description="远程多模态端点（回退链第二级，兜底）"
    )

    @model_validator(mode="after")
    def _entries_must_be_able_to_generate(self) -> MultimodalFallbackConfig:
        """回退链条目必须能够生成（``max_output_tokens`` 不得为 0）。

        回退链的存在意义是为 look_at 生成图像描述——``max_output_tokens``
        为 0 是「只承接 embed 角色」条目的豁免形态，不能成为回退目标，
        否则声明 ``roles: [embed]`` 的零输出条目会经回退链进入生成面。

        Returns:
            自身（校验通过）。

        Raises:
            ValueError: ``local`` / ``remote`` 任一存在且其
                ``max_output_tokens`` 为 0（消息点名违规条目名）。
        """
        for entry in (self.local, self.remote):
            if entry is not None and entry.max_output_tokens == 0:
                raise ValueError(
                    f"回退链条目必须能够生成（{entry.name}）：max_output_tokens 不得为 0"
                )
        return self


def chat_bound_entry_names(
    role_bindings: Mapping[Any, Any],
    chat_targets: Iterable[object],
) -> frozenset[str]:
    """点名被绑到 chat 的条目名（容器地板校验与向导占位复判的同一裁决面）。

    ``role_bindings`` 把 ``chat`` 本身、或某个 chat 源策略的目标角色
    （``chat_targets``）绑到某条目名时，该名字在此点名——按解析器的名字
    表（后注册者覆盖），绑定由该名字的**最后一个**条目兑现。名字统一经
    :func:`binding_target` 去首尾空白——与容器字段校验器的比较口径一致，
    故调用方持原始 YAML 数据时结论与加载后相同。条目自身的 ``roles``
    声明不在此点名：声明面由调用方逐条读各自的 ``roles``（同名条目逐条
    裁决，一方的 roles 从不与另一方的数字混算）。对形态宽容（向导的
    原始数据可能缺 ``role_bindings`` 或形态非法）：键或值非字符串的绑定
    项不参与点名。

    Args:
        role_bindings: 角色 → 条目名的映射（键或值非字符串的项不参与）。
        chat_targets: chat 源策略声明的目标角色集合。

    Returns:
        被绑到 chat 的条目名集合（经 ``binding_target`` 归一——容器按
        条目名查回条目，向导只判成员资格）。
    """
    normalized_targets = {str(target) for target in chat_targets}
    bound: set[str] = set()
    for role, target in role_bindings.items():
        if not isinstance(role, str) or not isinstance(target, str):
            continue
        if role == "chat" or role in normalized_targets:
            bound.add(binding_target(target))
    return frozenset(bound)


class LlmConfig(BaseModel):
    """config.yaml ``llm`` 段——模型注册表 + 角色绑定 + 回退链 + 条件路由策略。

    config.yaml 示例::

        llm:
          models:
            - name: "main-chat"
              provider: "openai_compatible"
              base_url: "https://api.example.com/v1"
              api_key_env: "MAIN_CHAT_API_KEY"
              model: "glm-5.3"
              max_context_length: 131072
              max_input_tokens: 122880
              max_output_tokens: 8192
              roles: ["chat", "duty"]
              concurrency: 4
          role_bindings:
            chat: "main-chat"
          route_policies:
            - name: "night-chat"
              source_role: "chat"
              target_role: "chat_night"
              priority: 100
              condition:
                time_window:
                  start_hour: 22
                  end_hour: 6
                  timezone: "Asia/Shanghai"
          multimodal_fallback:
            local:
              name: "local-vision"
              base_url: "http://127.0.0.1:8001/v1"
              model: "qwen2.5-vl-7b"
              max_context_length: 8192
              max_input_tokens: 7168
              max_output_tokens: 1024
              multimodal: true
            remote:
              name: "remote-vision"
              base_url: "https://api.example.com/v1"
              api_key_env: "REMOTE_VISION_API_KEY"
              model: "glm-4.6v"
              max_context_length: 65536
              max_input_tokens: 61440
              max_output_tokens: 4096
              multimodal: true

    Attributes:
        models: LLM 模型条目列表（多 provider OpenAI 兼容注册表）。
        role_bindings: 显式角色绑定（角色 → 条目名；优先于条目自身 roles
            声明；角色名可为注册表五角色或条件路由策略声明的源 / 目标角色）。
        multimodal_fallback: look_at 角色非多模态时的回退链配置。
        route_policies: 条件路由策略列表（命中条件时原角色改由目标角色承接；
            默认空 = 零行为变更）。
    """

    models: list[LlmModelEntry] = Field(
        default_factory=list, description="LLM 模型条目列表（多端点注册表）"
    )
    role_bindings: dict[str, str] = Field(
        default_factory=dict,
        description="显式角色绑定（角色 → 条目名；优先于条目 roles 声明）",
    )
    multimodal_fallback: MultimodalFallbackConfig = Field(
        default_factory=MultimodalFallbackConfig,
        description="多模态回退链配置（本地视觉 → 远程多模态）",
    )
    route_policies: list[RoutePolicyModel] = Field(
        default_factory=list,
        description="条件路由策略（原角色在条件命中时改由目标角色承接；默认空）",
    )

    @field_validator("role_bindings", mode="before")
    @classmethod
    def _strip_binding_targets(cls, value: object) -> object:
        """绑定目标按条目名同形取值（去除首尾空白）。

        条目名由条目模型去除首尾空白，绑定目标是一个条目名——两者同形
        比较才对得上，带首尾空白的绑定不再静默失效。只处理字符串目标：
        非字符串目标原样交给字段校验拒绝，不做字符串化（``null`` 不得
        变成名为 ``"None"`` 的条目）。凡以任何途径构建容器（config.yaml /
        管理 API / 条件路由）同规则生效。

        Args:
            value: ``role_bindings`` 的原始输入。

        Returns:
            目标已去空白的 mapping；非 mapping 原样返回。
        """
        if not isinstance(value, dict):
            return value
        return {
            role: (binding_target(target) if isinstance(target, str) else target)
            for role, target in value.items()
        }

    @model_validator(mode="after")
    def _validate_role_bindings(self) -> LlmConfig:
        """校验角色绑定键为注册表角色或策略声明的源 / 目标角色。

        另两约束：显式绑定不得把「最大输出为 0」的条目指派给生成角色
        （embed 除外）——条目模型对输出为 0 的豁免以「只承接 embed」为
        前提，容器在此补上绑定路径的绕行口（绑定指向不存在条目名仍按
        未绑定处理，不在本面裁决）；承接 chat 有两条路径，各按条目自己
        的 ``max_input_tokens`` 受检（组装地板规则）——声明 chat 角色的
        条目逐条受检（解析器把角色给首个声明者，声明即可能承接），
        ``role_bindings`` 绑到 chat 或 chat 源策略目标角色的名字按名字表
        的最后一个条目受检；同名条目逐条裁决，一方的 roles 从不与另一
        方的数字混算。输入帽不高于对话组装地板
        （:func:`packages.harness.llm.limits.affords_chat_compose`）即
        拒绝——否则组装注入面装不下，配置即拒绝。

        Returns:
            自身（校验通过）。

        Raises:
            ValueError: 含未知角色名；输出为 0 的条目被绑定到生成角色；
                承接 chat 的条目输入帽不高于组装地板。
        """
        valid_roles = {member.value for member in ModelRole}
        for policy in self.route_policies:
            valid_roles.add(policy.source_role)
            valid_roles.add(policy.target_role)
        invalid = [role for role in self.role_bindings if role not in valid_roles]
        if invalid:
            raise ValueError(f"未知角色名: {invalid}（合法值: {sorted(valid_roles)}）")
        # 同名条目以最后一个为准（与解析器 rebuild 的后注册者覆盖裁决一致）
        # ——零输出判定按 last-wins 映射取值，避免首个重名条目误拒整份文件。
        zero_output_by_name = {
            entry.name: entry.max_output_tokens == 0 for entry in self.models
        }
        generating_bindings = sorted(
            (role, entry_name)
            for role, entry_name in self.role_bindings.items()
            if zero_output_by_name.get(entry_name, False) and role != ModelRole.EMBED.value
        )
        if generating_bindings:
            raise ValueError(f"输出为 0 的条目不能绑定生成角色: {generating_bindings}")
        # 承接 chat 的两条路径各按条目自己的数字受检（组装地板规则）——
        # 声明 chat 的条目逐条自检；被绑的名字按名字表取最后一个条目
        # （解析器把绑定兑现给该条目）。点名面经 chat_bound_entry_names，
        # 与向导的占位复判共享同一裁决。
        chat_policy_targets = {
            policy.target_role
            for policy in self.route_policies
            if policy.source_role == "chat"
        }
        bound_names = chat_bound_entry_names(self.role_bindings, chat_policy_targets)
        last_by_name: dict[str, LlmModelEntry] = {}
        for entry in self.models:
            last_by_name[entry.name] = entry
        to_judge: list[LlmModelEntry] = [
            entry for entry in self.models if ModelRole.CHAT in entry.roles
        ]
        for name in sorted(bound_names):
            bound_entry = last_by_name.get(name)
            if bound_entry is not None:
                to_judge.append(bound_entry)
        judged: set[int] = set()
        # 组装地板按 COMPOSE_BLOCK_ env 面的生效帽求和——判定与拒绝消息
        # 用同一份配置（构造一次，逐条目复用）。
        block_settings = ComposeBlockSettings()
        for entry in to_judge:
            if id(entry) in judged:
                continue
            judged.add(id(entry))
            if not affords_chat_compose(entry.max_input_tokens, block_settings=block_settings):
                raise ValueError(
                    f"条目 {entry.name} 承接 chat 但 max_input_tokens="
                    f"{entry.max_input_tokens} 不高于对话组装地板 "
                    f"{chat_compose_floor(block_settings)}（组装注入面装不下）"
                )
        return self

    @classmethod
    def default_models(cls) -> list[dict[str, Any]]:
        """返回 config.example.yaml 中 ``llm.models`` 的示例条目列表。

        示例数据的单一真相源——根 scripts/generate_examples_yaml.py 调用
        此方法生成 ``config.example.yaml`` 的 ``llm.models`` 段，保证示例
        永不与模型契约漂移。条目为 config.yaml 输入格式的 dict（键名与
        :func:`parse_model_entry` 输入键一致）。

        Returns:
            示例模型条目 dict 列表（主对话 / 梦境 / 本地视觉 / 本地嵌入）。
            三个能力字段为示例数值（满足条目模型的一致性规则：最大输出
            为 0 仅限 embed 专用、最大输入 + 最大输出不超过上下文总长）
            ——示例数据非推荐配比，部署侧按实际端点核定。
        """
        return [
            {
                "name": "main-chat",
                "provider": "openai_compatible",
                "base_url": "https://api.example.com/v1",
                "api_key_env": "MAIN_CHAT_API_KEY",
                "model": "glm-5.3",
                "max_context_length": 131072,
                "max_input_tokens": 122880,
                "max_output_tokens": 8192,
                "roles": ["chat", "duty"],
                "concurrency": 4,
            },
            {
                "name": "dream-writer",
                "provider": "openai_compatible",
                "base_url": "https://api.example.com/v1",
                "api_key_env": "DREAM_WRITER_API_KEY",
                "model": "glm-5.3-mini",
                "max_context_length": 131072,
                "max_input_tokens": 122880,
                "max_output_tokens": 8192,
                "roles": ["dream"],
                "concurrency": 2,
            },
            {
                "name": "local-vision",
                "provider": "openai_compatible",
                "base_url": "http://127.0.0.1:8001/v1",
                "api_key_env": "",
                "model": "qwen2.5-vl-7b",
                "max_context_length": 8192,
                "max_input_tokens": 7168,
                "max_output_tokens": 1024,
                "roles": ["look_at"],
                "concurrency": 2,
                "multimodal": True,
            },
            {
                "name": "local-embed",
                "provider": "openai_compatible",
                "base_url": "http://127.0.0.1:8002/v1",
                "api_key_env": "",
                "model": "bge-m3",
                "max_context_length": 8192,
                "max_input_tokens": 8192,
                "max_output_tokens": 0,
                "roles": ["embed"],
                "concurrency": 4,
            },
            {
                "name": "chat-night",
                "provider": "openai_compatible",
                "base_url": "https://api.example.com/v1",
                "api_key_env": "CHAT_NIGHT_API_KEY",
                "model": "glm-5.3-night",
                "max_context_length": 131072,
                "max_input_tokens": 122880,
                "max_output_tokens": 8192,
                "roles": [],
                "concurrency": 2,
            },
        ]

    @classmethod
    def default_role_bindings(cls) -> dict[str, str]:
        """返回示例角色绑定（条目自身 roles 声明已覆盖注册表五角色）。

        示例仅绑定条件路由策略的目标角色 ``chat_night``——注册表五角色由
        条目 ``roles`` 声明承接，无需显式绑定。

        Returns:
            角色绑定映射（策略目标角色 → 示例条目名）。
        """
        return {"chat_night": "chat-night"}

    @classmethod
    def default_route_policies(cls) -> list[dict[str, Any]]:
        """返回 config.example.yaml 中 ``llm.route_policies`` 的示例条目列表。

        示例数据的单一真相源——根 ``scripts/generate_examples_yaml.py``
        调用此方法生成模板的 ``route_policies`` 段，保证示例永不与模型契约
        漂移。示例为「夜间 chat 路由到 chat_night」的时段策略。

        Returns:
            示例策略 dict 列表（config.yaml 输入格式）。
        """
        return [
            {
                "name": "night-chat",
                "source_role": "chat",
                "target_role": "chat_night",
                "priority": 100,
                "condition": {
                    "time_window": {
                        "start_hour": 22,
                        "end_hour": 6,
                        "timezone": "Asia/Shanghai",
                    }
                },
                "fallback_to_source": True,
            }
        ]


# ---------------------------------------------------------------------------
# 联网搜索配置节（config.yaml ``search`` 段——provider 注册表 + web_search
# 子块；管理面见 harness/config/search_registry.py）
# ---------------------------------------------------------------------------

#: 搜索 provider kind 值域（bocha 主 / zhipu 兜底——两 provider 的 failover 次序）。
SEARCH_PROVIDER_KINDS: tuple[str, str] = ("bocha", "zhipu")

#: 各 kind 的缺省 API Key 环境变量名（api_key_env 间接——密钥本值永不落
#: yaml / 配置树；示例与测试面统一指向这两个变量）。
_DEFAULT_API_KEY_ENV_FOR_KIND: dict[str, str] = {
    "bocha": "SEARCH_BOCHA_API_KEY",
    "zhipu": "SEARCH_ZHIPU_API_KEY",
}

#: 各 kind 的缺省 base_url（官方端点——条目可覆写）。
_DEFAULT_BASE_URL_FOR_KIND: dict[str, str] = {
    "bocha": "https://api.bochaai.com",
    "zhipu": "https://open.bigmodel.cn",
}


def default_search_model_for_kind(kind: str) -> str:
    """按 kind 返回 provider 专属 model 字段缺省值。

    语义（provider 差异）：bocha 的 web-search 端点无模型选择参数——
    ``model`` 为观测标识（恒 ``web-search``）；zhipu 的
    ``/api/paas/v4/web_search`` 端点以 ``search_engine`` 字段选择引擎
    （``model`` 缺省 ``search_std`` 兜底档；可配 ``search_pro`` 等）。

    Args:
        kind: provider kind（bocha / zhipu）。

    Returns:
        该 kind 的 model 字段缺省值。

    Raises:
        ValueError: 未知 kind。
    """
    if kind == "bocha":
        return "web-search"
    if kind == "zhipu":
        return "search_std"
    raise ValueError(f"未知搜索 provider kind: {kind!r}（合法值: {list(SEARCH_PROVIDER_KINDS)}）")


class SearchProviderEntry(BaseModel):
    """搜索 provider 条目（config.yaml ``search.providers`` 列表项）。

    密钥不变式（与 llm 条目 ``api_key_env`` 同模式）：条目只携带
    环境变量名，密钥本值经 ``os.environ`` 在调用链解析点读取——
    **永不落 yaml / 配置树 / 响应面**。

    Attributes:
        name: 条目唯一标识（failover 链内引用；usage 行 model_entry 列）。
        kind: provider 类型（``bocha`` 博查 Web Search API / ``zhipu``
            智谱 Web Search API）。
        base_url: provider API 基础 URL（空 = 按 kind 缺省官方端点）。
        api_key_env: API Key 环境变量名（空 = 按 kind 缺省变量名；
            指向的变量为空时调用链 fail loud）。
        model: provider 专属模型 / 引擎标识（空 = 按 kind 缺省——bocha
            观测标识 ``web-search`` / zhipu 引擎码缺省 ``search_std``）。
        max_results: 单次搜索返回条数上限（1-20；请求级可覆盖）。
        timeout_seconds: 单次请求超时秒数（httpx.Timeout 全阶段）。
    """

    name: str = Field(min_length=1, max_length=64, description="条目唯一标识")
    kind: Literal["bocha", "zhipu"] = Field(description="provider 类型（bocha/zhipu）")
    base_url: str = Field(
        default="", min_length=0, max_length=512, description="API 基础 URL（空=按 kind 缺省）"
    )
    api_key_env: str = Field(
        default="",
        min_length=0,
        max_length=128,
        description="API Key 环境变量名（空=按 kind 缺省；密钥本值永不落 yaml）",
    )
    model: str = Field(
        default="", min_length=0, max_length=128, description="provider 专属模型/引擎标识（空=按 kind 缺省）"
    )
    max_results: int = Field(
        default=8, ge=1, le=20, description="单次搜索返回条数上限（1-20）"
    )
    timeout_seconds: float = Field(default=15.0, gt=0, le=120, description="单次请求超时（秒）")

    @field_validator("base_url")
    @classmethod
    def _refuse_base_url_userinfo(cls, value: str) -> str:
        """base_url 携带 userinfo 即拒绝（空值放行——kind 缺省由后置钩子物化）。

        与 llm 条目 :meth:`LlmModelEntry._refuse_base_url_userinfo` 同消息同
        口径；拒绝信息只陈述规则、永不携带提交值。

        Args:
            value: 原始字段值（空串 = 按 kind 缺省端点）。

        Returns:
            校验通过的原值。

        Raises:
            ValueError: URL 携带用户名或密码（userinfo）。
        """
        if not value.strip():
            return value
        if url_has_userinfo(value):
            raise ValueError(BASE_URL_USERINFO_MESSAGE)
        return value

    @model_validator(mode="after")
    def _fill_kind_defaults(self) -> SearchProviderEntry:
        """按 kind 物化缺省值（base_url / api_key_env / model 三个空值缝）。

        Returns:
            缺省物化后的实例（显式提供的值原样保留）。
        """
        if not self.base_url:
            self.base_url = _DEFAULT_BASE_URL_FOR_KIND[self.kind]
        if not self.api_key_env:
            self.api_key_env = _DEFAULT_API_KEY_ENV_FOR_KIND[self.kind]
        if not self.model:
            self.model = default_search_model_for_kind(self.kind)
        return self


class SearchConfig(BaseModel):
    """config.yaml ``search`` 段——搜索 provider 注册表 + web_search 子块。

    config.yaml 示例::

        search:
          providers:
            - name: "bocha-main"
              kind: "bocha"
              api_key_env: "SEARCH_BOCHA_API_KEY"
              max_results: 8
              timeout_seconds: 15
            - name: "zhipu-fallback"
              kind: "zhipu"
              model: "search_std"
              api_key_env: "SEARCH_ZHIPU_API_KEY"
          web_search:
            enabled: true
            tool_enabled: true
            daily_budget_per_persona: 50
            daily_budget_global: 200
            cooldown_seconds: 60

    failover 语义：``providers`` 列表序即尝试序（前者为主、后者兜底）；
    条目失败后进入降级冷却（``web_search.cooldown_seconds``），冷却窗口
    内跳过直落下一级；全部降级 → 清晰业务异常。

    Attributes:
        providers: provider 条目列表（列表序 = failover 尝试序；条目名
            节内唯一——管理面 CRUD 校验）。
        web_search: 运营子块（开关 / 工具面 / 预算 / 冷却——
            :class:`WebSearchSettings`；yaml 键优先于 SEARCH_* env）。
    """

    providers: list[SearchProviderEntry] = Field(
        default_factory=list, description="provider 条目列表（列表序=failover 尝试序）"
    )
    web_search: WebSearchSettings = Field(
        default_factory=WebSearchSettings, description="运营子块（开关/预算/冷却）"
    )


class JsonSchema(BaseModel):
    """JSON Schema Model Class——``ExtensionTool.parameters`` 字段类型。

    JSON Schema 字段高度动态（``type`` / ``properties`` / ``required`` /
    ``additionalProperties`` 等），使用 ``extra="allow"`` 容纳全部合法键。

    Attributes:
        type: schema 类型（``"object"`` / ``"string"`` / ``"array"`` 等）。
        properties: 属性定义（``type="object"`` 时使用）。
        required: 必填属性名列表。
        additional_properties: 是否允许额外属性（YAML/JSON 键名
            ``additionalProperties``）。
    """

    model_config = {"extra": "allow", "populate_by_name": True}

    type: str | None = Field(default=None, description="schema 类型")
    properties: dict[str, Any] = Field(default_factory=dict, description="属性定义")
    required: list[str] = Field(default_factory=list, description="必填属性名")
    additional_properties: bool | None = Field(
        default=None, alias="additionalProperties", description="是否允许额外属性"
    )


#: 请求头名称合法字符集（RFC 7230 token）。
_HEADER_NAME_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
#: 请求头值中的环境变量占位（``{env:VAR_NAME}``）。
_ENV_PLACEHOLDER_RE = re.compile(r"\{env:[A-Za-z_][A-Za-z0-9_]*\}")
#: 请求头字面值长度上限（超过即视为内联密钥——改用 ``{env:}`` 占位）。
_HEADER_LITERAL_MAX_LENGTH: int = 32
#: URL 查询串中的常见密钥参数名（小写匹配——值过长即视为内联密钥）。
_SECRET_QUERY_KEYS: frozenset[str] = frozenset(
    {
        "key",
        "token",
        "apikey",
        "api_key",
        "api-key",
        "secret",
        "access_token",
        "auth_token",
    }
)
#: URL 查询串密钥参数的字面值长度阈值（达到即拒绝——改走 header 占位）。
_SECRET_QUERY_MIN_LENGTH: int = 16
#: URL 查询串参数值中的 ``{参数名}`` 占位（与 :data:`_ARG_PLACEHOLDER_RE`
#: 同语法——只剔合法参数名，``{sk-...}`` 等含非法字符的原样计入字面长度）。
_QUERY_VALUE_PLACEHOLDER_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")
#: 结果点路径形态（``a`` / ``a.b`` / ``a.b.c``——段非空且不含点）。
_RESULT_PATH_RE = re.compile(r"^[^.]+(\.[^.]+)*$")


class HttpToolTargetModel(BaseModel):
    """外部 HTTP 扩展工具的目标端点（管理员在本地配置文件中声明）。

    信任边界：端点由管理员在 ``extensions_config.json`` 中定义，不做私网
    拦截（允许 ``127.0.0.1`` 等本地服务）；重定向被显式禁用，防止端点把
    请求带到配置之外的地址。

    Attributes:
        url: 目标地址（http/https；可含 ``{参数名}`` 占位，执行期按参数值
            做 URL 编码替换）。
        method: HTTP 方法（GET / POST，默认 POST）。
        headers: 请求头固定键值面（值可含 ``{env:VAR_NAME}`` 占位——密钥
            只存环境变量名，不存明文）。
        timeout_ms: 单次请求超时毫秒数（默认 5000，上限 30000）。
        response_max_bytes: 响应体字节上限（默认 65536；超限受控失败）。
        result_path: 从响应 JSON 提取结果的点路径（空 = 整个 JSON 文档）。
    """

    model_config = {"extra": "forbid"}

    url: str = Field(description="目标地址（http/https，可含参数占位）")
    method: Literal["GET", "POST"] = Field(default="POST", description="HTTP 方法")
    headers: Mapping[str, str] = Field(
        default_factory=dict,
        description="请求头（值可含 {env:VAR_NAME} 占位——不存明文密钥）",
    )
    timeout_ms: int = Field(
        default=5000, ge=1, le=30000, description="单次请求超时毫秒数（上限 30000）"
    )
    response_max_bytes: int = Field(
        default=65536, ge=1, description="响应体字节上限（默认 65536）"
    )
    result_path: str = Field(
        default="", description="响应 JSON 结果点路径（空 = 整个文档）"
    )

    @field_validator("url")
    @classmethod
    def _validate_url_scheme(cls, value: str) -> str:
        """校验 URL 协议 / 主机名 / userinfo / 密钥查询参数。

        Args:
            value: 原始 URL 字符串（可含 ``{参数名}`` 占位）。

        Returns:
            校验通过的原值。

        Raises:
            ValueError: 协议非法 / 主机名缺失 / 含 userinfo / 含 ``{env:}``
                占位 / 查询串含长字面密钥参数。
        """
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("扩展工具 url 必须是 http/https 协议且包含主机名")
        if url_has_userinfo(value):
            raise ValueError(
                "扩展工具 url 不支持 userinfo（密钥请改用 header 的 {env:} 占位）"
            )
        if "{env:" in value.lower():
            raise ValueError(
                "扩展工具 url 不支持 {env:} 占位（运行期不会替换，会按字面发送）；"
                "密钥请改用 header 的 {env:VAR_NAME}，或把值作为调用参数经 {参数名} 传入"
            )
        for key, query_value in parse_qsl(parsed.query, keep_blank_values=True):
            literal_value = _QUERY_VALUE_PLACEHOLDER_RE.sub("", query_value)
            if (
                key.lower() in _SECRET_QUERY_KEYS
                and len(literal_value) >= _SECRET_QUERY_MIN_LENGTH
            ):
                raise ValueError(
                    f"扩展工具 url 查询参数 {key} 疑似内联密钥；"
                    "请改用 header 的 {env:VAR_NAME} 占位"
                )
        return value

    @field_validator("method", mode="before")
    @classmethod
    def _normalize_method(cls, value: object) -> object:
        """归一 HTTP 方法大小写（GET / post → GET / POST）。

        Args:
            value: 原始字段值。

        Returns:
            字符串值统一大写；非字符串原样交给后续校验。
        """
        if isinstance(value, str):
            return value.upper()
        return value

    @field_validator("headers")
    @classmethod
    def _validate_headers(cls, value: Mapping[str, str]) -> Mapping[str, str]:
        """校验请求头名称与字面值（密钥只经环境变量占位引用）。

        ``{env:}`` 占位剔除后的剩余字面仍按同一组检查判定（大小写不敏感）
        ——占位存在不再豁免内联密钥。

        Args:
            value: 请求头映射。

        Returns:
            校验通过的映射。

        Raises:
            ValueError: 头名非法 / 字面值像密钥（``Bearer `` / ``Basic `` /
                ``sk-`` / 长度超过 32） / ``{env:}`` 占位语法非法——该拒绝
                点名请求头、陈述书写规则，不携带请求头的值（值可能内联密钥，
                且该消息会进入启动期报错）。
        """
        for name, header_value in value.items():
            if _HEADER_NAME_RE.fullmatch(name) is None:
                raise ValueError(f"扩展工具请求头名称非法: {name!r}")
            if "{env:" in header_value.lower():
                literal = _ENV_PLACEHOLDER_RE.sub("", header_value)
                if "{env:" in literal.lower():
                    raise ValueError(
                        f"扩展工具请求头 {name} 的 {{env:}} 占位语法非法；须写作 {{env:VAR_NAME}}"
                        "（小写 env，变量名以字母或下划线开头、只含字母数字下划线）"
                    )
            else:
                literal = header_value
            stripped = literal.strip()
            lowered = stripped.lower()
            has_scheme_secret = (
                lowered.startswith("bearer ") and bool(stripped[len("bearer ") :].strip())
            ) or (
                lowered.startswith("basic ") and bool(stripped[len("basic ") :].strip())
            ) or (lowered.startswith("sk-") and bool(stripped[len("sk-") :].strip()))
            if has_scheme_secret or len(stripped) > _HEADER_LITERAL_MAX_LENGTH:
                raise ValueError(
                    f"扩展工具请求头 {name} 疑似直接写入密钥；请改用 "
                    f"{{env:VAR_NAME}} 占位（值长度上限 {_HEADER_LITERAL_MAX_LENGTH}）"
                )
        return value

    @field_validator("result_path")
    @classmethod
    def _validate_result_path(cls, value: str) -> str:
        """校验结果点路径形态（空 = 整个 JSON 文档）。

        Args:
            value: 点路径字符串。

        Returns:
            校验通过的原值。

        Raises:
            ValueError: 路径非空且不符合 ``a`` / ``a.b`` 形态。
        """
        if not value:
            return value
        if _RESULT_PATH_RE.fullmatch(value) is None:
            raise ValueError("扩展工具 result_path 必须是 a 或 a.b 形态的点路径")
        return value


class ExtensionTool(BaseModel):
    """单个外部工具配置（LLM function calling schema + HTTP 执行面）。

    Attributes:
        name: 工具名称（唯一标识；与已注册工具同名时按
            ``ExtensionsConfig.allow_override_builtin`` 决定是否覆盖）。
        description: 工具描述（告诉 LLM 何时调用此工具）。
        parameters: 工具参数 schema（JSON Schema 格式；执行前按此 schema
            校验参数）。
        kind: 执行面类型（当前仅 ``http``）。
        http: HTTP 目标端点（``kind=http`` 时必填）。
        expose_to_peer: 是否对非 owner 回合（群聊 peer / 平台 untrusted）
            暴露本工具（默认 False——仅主人交互可触发外部副作用）。
    """

    name: str = Field(
        default="",
        pattern=r"^[A-Za-z0-9_-]{1,64}$",
        description="工具名称（唯一标识）",
    )
    description: str = Field(default="", description="工具描述（LLM 调用时机说明）")
    parameters: JsonSchema = Field(
        default_factory=JsonSchema, description="工具参数 schema（JSON Schema）"
    )
    kind: Literal["http"] = Field(default="http", description="执行面类型（http）")
    http: HttpToolTargetModel | None = Field(
        default=None, description="HTTP 目标端点（kind=http 时必填）"
    )
    expose_to_peer: bool = Field(
        default=False, description="是否对非 owner 回合暴露（默认仅 owner）"
    )

    @model_validator(mode="after")
    def _require_http_target(self) -> ExtensionTool:
        """校验 ``kind=http`` 时执行目标已声明。

        Returns:
            校验通过的实例。

        Raises:
            ValueError: ``kind=http`` 但缺少 ``http`` 目标。
        """
        if self.kind == "http" and self.http is None:
            raise ValueError("扩展工具 kind=http 时必须声明 http 目标")
        return self


class ExtensionsConfig(BaseModel):
    """extensions_config.json 的运行时表示。

    Attributes:
        enabled: 外部工具扩展总开关（默认关闭；关闭时零注册）。
        allow_override_builtin: 是否允许扩展工具覆盖已注册工具（默认
            关闭——防止误覆盖 ``search_memory`` / ``get_current_time``）。
        tools: 外部工具列表（每个工具定义 function calling schema + HTTP
            执行目标）。
    """

    enabled: bool = Field(default=False, description="外部工具扩展总开关")
    allow_override_builtin: bool = Field(
        default=False, description="是否允许扩展工具覆盖已注册工具"
    )
    tools: list[ExtensionTool] = Field(
        default_factory=list, description="外部工具列表（function calling schema + HTTP 目标）"
    )

    @classmethod
    def default_tools(cls) -> list[dict[str, Any]]:
        """返回 extensions_config.example.json 中的真实可执行示例工具列表。

        示例数据的单一真相源——根 scripts/generate_examples_json.py 调用
        此方法生成示例 JSON，保证示例永不与模型契约漂移。示例经
        :class:`ExtensionTool` 校验后序列化，模型收紧时示例同步失败。

        Returns:
            示例工具定义 dict 列表。
        """
        example = ExtensionTool.model_validate(
            {
                "name": "query_local_calendar",
                "description": "查询本地日历服务在指定日期的日程事件。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "date": {
                            "type": "string",
                            "description": "日期（YYYY-MM-DD）",
                        }
                    },
                    "required": ["date"],
                    "additionalProperties": False,
                },
                "kind": "http",
                "http": {
                    "url": "http://127.0.0.1:8091/calendar/query",
                    "method": "POST",
                    "headers": {"X-Auth-Token": "{env:CALENDAR_API_TOKEN}"},
                    "timeout_ms": 5000,
                    "response_max_bytes": 65536,
                    "result_path": "events",
                },
            }
        )
        return [example.model_dump(exclude_none=True, by_alias=True)]
