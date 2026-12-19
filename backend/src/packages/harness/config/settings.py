"""Settings 隔离构造助手——测试 / 工具场景的确定性构造入口。

物理定义位置说明：``Settings`` 聚合器、全部子配置 Model Class 与全局
单例 ``settings`` 均定义在 :mod:`packages.harness.config.models`（models
与 logic 分离约定；全局单例消费方直接从该模块导入）。本模块只承载
:func:`build_isolated_settings`——显式值构造隔离 ``Settings`` 实例
（零 .env 文件 / 零全局单例依赖）；签名中引用的子配置类型是参数
注解与默认值构造的使用（非再导出）。

依赖方向：config 域内部（settings → models），合法。
"""

from __future__ import annotations

from packages.harness.chat.flow_models import FlowGateSettings
from packages.harness.config.models import (
    ChannelsSettings,
    DatabaseConfig,
    DreamScheduleSettings,
    DutySettings,
    LlmEndpointConfig,
    LogConfig,
    LookAtSettings,
    PoolsConfig,
    ReminderSettings,
    SchedulerSettings,
    SeekDBSettings,
    ServerConfig,
    Settings,
    ToolsBrowserSidecarSettings,
    ToolsSandboxSettings,
    UsageSettings,
    VoiceSettings,
    WebSearchSettings,
)
from packages.harness.intent.intent_models import IntentSettings
from packages.harness.rhythm.rhythm_models import RhythmSettings
from packages.harness.voice.realtime_models import RealtimeVoiceSettings

__all__ = ["build_isolated_settings"]


def build_isolated_settings(
    *,
    database: DatabaseConfig | None = None,
    log: LogConfig | None = None,
    pools: PoolsConfig | None = None,
    server: ServerConfig | None = None,
    llm: LlmEndpointConfig | None = None,
    seekdb: SeekDBSettings | None = None,
    channels: ChannelsSettings | None = None,
    duty: DutySettings | None = None,
    dream_schedule: DreamScheduleSettings | None = None,
    scheduler: SchedulerSettings | None = None,
    reminders: ReminderSettings | None = None,
    tools_sandbox: ToolsSandboxSettings | None = None,
    tools_browser_sidecar: ToolsBrowserSidecarSettings | None = None,
    voice: VoiceSettings | None = None,
    realtime_voice: RealtimeVoiceSettings | None = None,
    look_at: LookAtSettings | None = None,
    search: WebSearchSettings | None = None,
    usage: UsageSettings | None = None,
    rhythm: RhythmSettings | None = None,
    flow: FlowGateSettings | None = None,
    intent: IntentSettings | None = None,
) -> Settings:
    """构造隔离 Settings 实例（测试 / 工具专用）。

    显式传入的子配置原样嵌入（已是模型实例时 pydantic 直接采用，不重读
    env——确定性构造）；未传入的分节使用代码默认值。

    Args:
        database: 数据库配置（None = 代码默认）。
        log: 日志配置（None = 代码默认）。
        pools: 池配置（None = 代码默认）。
        server: 服务配置（None = 代码默认）。
        llm: LLM 默认端点配置（None = 代码默认）。
        seekdb: SeekDB 检索存储配置（None = 代码默认——enabled=False
            的 SQLite 回退形态）。
        channels: 通道域配置（None = 代码默认——telegram 关闭形态；
            通道 lifespan 测试注入 enabled=True 形态）。
        duty: 值班轮配置（None = 代码默认——关闭形态；duty lifespan
            测试注入 enabled=True 形态）。
        dream_schedule: 梦境调度配置（None = 代码默认——关闭形态）。
        scheduler: 中央调度器配置（None = 代码默认——tick 1.0s）。
        reminders: 提醒投递配置（None = 代码默认——失败上限 3 / 批量 100 /
            间隔 60.0s；提醒装配测试注入自定义形态）。
        tools_sandbox: 工具沙盒配置（None = 代码默认——关闭形态；
            沙盒 lifespan 测试注入 enabled=True 形态）。
        tools_browser_sidecar: 浏览器 sidecar 配置（None = 代码默认——
            关闭形态；sidecar lifespan 测试注入 enabled=True 形态）。
        voice: 语音域配置（None = 代码默认——TTS / ASR 关闭形态；
            voice 测试注入 enabled=True 形态）。
        realtime_voice: 实时语音会话配置（None = 代码默认——关闭形态；
            realtime 测试注入 enabled=True 形态）。
        look_at: 看图配置（None = 代码默认——图像 / 聚焦问题缺省边界；
            look_at 请求面测试注入小上限形态）。
        search: 联网搜索运营配置（None = 代码默认——关闭形态；
            search lifespan 测试注入 enabled=True 形态）。
        usage: 用量预算配置（None = 代码默认——上限键取缺省 10,000；
            预算上限矩阵测试注入更紧 / 更松的上限形态）。
        rhythm: 拟人节律配置（None = 代码默认——关闭形态；rhythm /
            通道装配测试注入 enabled=True 形态）。
        flow: 心流门控配置（None = 代码默认——关闭形态；通道路由器
            测试注入 enabled=True 形态）。
        intent: 意图快径配置（None = 代码默认——开启形态；关闭面
            测试注入 enabled=False 形态）。

    Returns:
        隔离 :class:`Settings` 实例（与全局单例无关联）。
    """
    return Settings(
        server=server if server is not None else ServerConfig(),
        database=database if database is not None else DatabaseConfig(),
        log=log if log is not None else LogConfig(),
        pools=pools if pools is not None else PoolsConfig(),
        llm=llm if llm is not None else LlmEndpointConfig(),
        seekdb=seekdb if seekdb is not None else SeekDBSettings(),
        channels=channels if channels is not None else ChannelsSettings(),
        duty=duty if duty is not None else DutySettings(),
        dream_schedule=dream_schedule if dream_schedule is not None else DreamScheduleSettings(),
        scheduler=scheduler if scheduler is not None else SchedulerSettings(),
        reminders=reminders if reminders is not None else ReminderSettings(),
        tools_sandbox=tools_sandbox if tools_sandbox is not None else ToolsSandboxSettings(),
        tools_browser_sidecar=(
            tools_browser_sidecar if tools_browser_sidecar is not None else ToolsBrowserSidecarSettings()
        ),
        voice=voice if voice is not None else VoiceSettings(),
        realtime_voice=realtime_voice if realtime_voice is not None else RealtimeVoiceSettings(),
        look_at=look_at if look_at is not None else LookAtSettings(),
        search=search if search is not None else WebSearchSettings(),
        usage=usage if usage is not None else UsageSettings(),
        rhythm=rhythm if rhythm is not None else RhythmSettings(),
        flow=flow if flow is not None else FlowGateSettings(),
        intent=intent if intent is not None else IntentSettings(),
    )
