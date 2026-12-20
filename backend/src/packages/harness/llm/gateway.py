"""LLM 网关——角色路由 / 池门控 / 用量埋点的模型调用门面。

调用链（单一真相，文档化于 docs/backend/llm.md）::

    chat_by_role(role, messages, params)
        ↓ ① config.model_resolver.resolve(role)          —— 角色解析
        ↓ ② config.llm_wire.build_llm_wire_config(entry) —— wire 构建（密钥收口）
        ↓ ③ pools.entry_gate(entry)                       —— 熔断预检 + 信号量
        ↓ ④ llm.client.chat / stream                     —— 传输（tenacity 重试）
        ↓ ⑤ usage 发射（成功 / 失败路径均落账）            —— 注入式记录器

设计决策：

    - **llm 不硬依赖 usage 域**：网关持有注入的异步记录器
      (:data:`UsageRecorder`)；默认接线经 :func:`wire_default_usage_recorder`
      （app 装配调用，函数体内惰性 import usage 域——模块导入期零耦合）；
    - **client 按调用瞬时构建**（零连接资源）：wire 配置随 config 热重建
      自然生效，无缓存失效问题；
    - **熔断结果上报**：client 调用成功 → ``record_success``；失败 →
      ``record_failure``（pools llm_pool 文档化的网关调用点契约）。
      例外：``VALIDATION_ERROR``（本地编程错误——空向量化输入 / 流式
      携带多模态内容分块等，未触达端点）在 ``entry_gate`` 之前拒绝且
      不计熔断失败——端点健康信号只反映真实传输结果；
    - **每次请求携带 max_tokens（审计 A-1）**：chat / stream 请求经
      :mod:`packages.harness.llm.limits` 的 ``limits_for_request`` 派生
      ``max_tokens``——调用方显式值优先，缺省回落条目缺省参数，再回落
      ``max_output_tokens``，永不越过输出帽；请求体因此恒携带该字段；
    - **装不下的提示词在发送前拒绝**：预算派生后即做终检——
      ``prompt_text_tokens(messages) + request_max_tokens`` 超过条目
      ``max_context_length`` 时抛 ``VALIDATION_ERROR``（details 携带
      prompt_tokens / max_tokens / max_context_length / model），发生
      在日预算闸、client 构建与 entry_gate 之前，不计条目熔断失败——
      此前 oversized 提示词被原样发出、以端点 400 的
      ``LLM_CALL_FAILED`` 回到调用方；
    - **纯预算查询**：:meth:`LlmGateway.resolve_limits` 按角色解析条目
      并返回预算五数（不发送、不建 client——调用方装配前的能力查询面）；
    - **用量发射恒不阻断主调用**：记录器异常仅告警（用量是观测面，
      不是业务面）；
    - **上下文轴**：persona_id / request_id 显式参数优先，缺省读
      core.context 上下文变量（请求中间件已绑定则自动携带）。

条件路由与内置亲密策略（``roles:intimate``——可选独立端点，默认关闭）：

    - 配置面在 :mod:`packages.harness.llm.route_policy_models`（策略 / 条件 /
      时段契约）与 :mod:`packages.harness.llm.intimate_models`
      （``LLM_INTIMATE_*`` env），求值纯函数在
      :mod:`packages.harness.llm.route_policy`；调用方只传本轮关系摘要的
      ``intimacy_level``（0-3），端点 / 模型 / 凭据选择全部在本网关完成；
    - 用户策略经 config.yaml ``llm.route_policies`` 装配；原角色在条件命中
      时改由目标角色条目承接，``resolved_purpose`` 仍按原角色（预算 / 用量
      归属不变）；
    - 内置亲密策略由配置解析器在装配 / 热重建时转译（
      ``name="__intimate_builtin"``、源角色 chat、目标角色 intimate、优先级
      最低、``requires_summary=True``、允许回落）——网关只读解析器的策略
      与内置条目，不持装配期快照；既有 ``LLM_INTIMATE_*`` env 面与语义不变，
      用户策略可覆盖；
    - 命中判据：全局开关开启 + base_url / api_key / model 齐备 + 本轮
      等级不低于配置阈值 + 关系摘要可用；摘要缺失（None）或读取降级
      （空摘要 = 0）时回退默认通道——默认路径请求字节与未启用形态一致；
    - 命中路径复用公共 HTTP 池与条目池（专属条目名
      ``llm-intimate-channel``——信号量 / 熔断 / 用量归属独立）；
    - **不做静默换道**：已配置并被选中的通道调用失败按既有错误语义上抛
      （连接 / 状态 / 解析映射不变），不自动重试默认通道；
    - 半配置（开关开启但必填项缺失）整通道视为未启用，本网关在装配期记
      一条 warning（不逐回合刷屏）。
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from typing import Final

from loguru import logger

from packages.harness.config.llm_wire import LlmClientConfigModel, build_llm_wire_config
from packages.harness.config.model_entry import LlmModelEntry, ModelRole
from packages.harness.config.model_resolver import ModelResolver, get_model_resolver
from packages.harness.config.models import Settings
from packages.harness.config.models import settings as global_settings
from packages.harness.core.context import persona_id_var, request_id_var
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.core.time_utils import now_ms
from packages.harness.llm.client import LlmHttpClient
from packages.harness.llm.intimate_models import IntimateChannelConfig
from packages.harness.llm.limits import (
    ContextBudgetModel,
    limits_for_request,
    prompt_text_tokens,
)
from packages.harness.llm.llm_models import (
    DEFAULT_PROMPT_LOGPROBS,
    DEFAULT_TOP_LOGPROBS,
    ChatMessageModel,
    ChatRequestParams,
    ChatResponseModel,
    ChatStreamChunkModel,
    EmbeddingsResponseModel,
    LlmUsageEvent,
    TokenUsageModel,
    ToolDefinitionModel,
    messages_have_content_parts,
)
from packages.harness.llm.route_policy import evaluate_route
from packages.harness.llm.route_policy_models import (
    INTIMATE_TARGET_ROLE,
    ConditionResultModel,
    PolicyEvalTraceModel,
    RouteDecisionModel,
    RouteDecisionReason,
    RoutePolicyModel,
)
from packages.harness.pools.llm_pool import LlmEntryPool
from packages.harness.pools.manager import PoolManager, get_pool_manager
from packages.harness.usage.budget_limits import BUDGET_COUNT_PAGE_LIMIT

__all__ = [
    "LlmGateway",
    "UsageCounter",
    "UsageRecorder",
    "wire_default_usage_counter",
    "wire_default_usage_recorder",
]


#: 用量记录器契约——网关 → usage 域的注入式异步回调。
UsageRecorder = Callable[[LlmUsageEvent], Awaitable[None]]
#: 预算计数面契约——(persona_id, 日桶起点毫秒) → 当日用量行数（None = 全局）。
UsageCounter = Callable[[str | None, int], Awaitable[int]]

#: UTC 日桶宽（毫秒）——预算「今日」边界（与 usage 域 time_bucket=day 同口径）。
DAY_BUCKET_MS: Final[int] = 86_400_000
#: 慢调用 WARN 阈值毫秒（仅 WARN——不重试、不中断）。
SLOW_CALL_WARN_MS: Final[int] = 10_000


def _role_value(role: ModelRole | str) -> str:
    """角色归一为字符串值（ModelRole 成员 / 角色名兼容）。"""
    return role.value if isinstance(role, ModelRole) else str(role)


def _format_route_condition(condition: ConditionResultModel) -> str:
    """格式化单条条件结果（亲密度上下沿按 ``intimacy.min`` / ``intimacy.max`` 区分）。

    Args:
        condition: 条件求值结果（亲密度上下沿的 ``detail`` 含 ``min=`` /
            ``max=`` 标记）。

    Returns:
        ``dimension:matched`` 文本；亲密度维度带上下沿后缀。
    """
    dimension: str = condition.dimension
    if dimension == "intimacy":
        if "min=" in condition.detail:
            dimension = "intimacy.min"
        elif "max=" in condition.detail:
            dimension = "intimacy.max"
    return f"{dimension}:{condition.matched}"


def _format_route_trace(trace: Sequence[PolicyEvalTraceModel]) -> str:
    """格式化求值轨迹摘要（``policy→[dimension:matched,...]``，不含消息内容）。

    Args:
        trace: 源角色匹配策略的求值轨迹。

    Returns:
        紧凑轨迹摘要（多条策略以 ``; `` 分隔；亲密度上下沿分别写作
        ``intimacy.min`` / ``intimacy.max``）。
    """
    return "; ".join(
        f"{entry.policy_name}→["
        + ",".join(_format_route_condition(condition) for condition in entry.conditions)
        + "]"
        for entry in trace
    )


class LlmGateway:
    """角色路由 LLM 网关（门面——编排 config / pools / client / usage）。

    构造注入（测试 / 装配友好）：resolver / pool_manager / settings /
    usage_recorder 均可显式注入；缺省分别回落全局单例（resolver 与
    pool_manager 为调用时读取——app lifespan 装配后生效）。
    """

    def __init__(
        self,
        *,
        resolver: ModelResolver | None = None,
        pool_manager: PoolManager | None = None,
        settings: Settings | None = None,
        usage_recorder: UsageRecorder | None = None,
        usage_counter: UsageCounter | None = None,
        clock: Callable[[], int] = now_ms,
        retry_attempts: int | None = None,
        retry_wait_seconds: float | None = None,
        retry_after_max_seconds: float | None = None,
        top_logprobs: int | None = DEFAULT_TOP_LOGPROBS,
        prompt_logprobs: int | None = DEFAULT_PROMPT_LOGPROBS,
        intimate_config: IntimateChannelConfig | None = None,
        route_policies: Sequence[RoutePolicyModel] | None = None,
    ) -> None:
        """初始化网关。

        Args:
            resolver: 模型解析器（None = 全局单例，调用时读取）。
            pool_manager: 池管理器（None = 全局单例，调用时读取）。
            settings: Settings（None = config 全局单例；仅用其 llm 兜底
                密钥与 llm_request_timeout_seconds）。
            usage_recorder: 用量记录器（None = 未接线——零记录，app
                装配时经 wire_default_usage_recorder 绑定）。
            usage_counter: 预算计数面（None = 零预算门禁——纯编排 /
                测试形态；app 装配经 wire_default_usage_counter 绑定）。
            clock: 时钟（epoch 毫秒——预算日桶 / 时延统计 / 时段路由，
                测试注入）。
            retry_attempts: 传输重试总次数上限（含首次）显式覆盖（None =
                读 Settings.llm.retry_attempts——env ``LLM_RETRY_ATTEMPTS``，
                默认 3）。
            retry_wait_seconds: 指数退避基数秒显式覆盖（None = 读
                Settings.llm.retry_wait_seconds——env
                ``LLM_RETRY_WAIT_SECONDS``，默认 0.5）。
            retry_after_max_seconds: Retry-After 等待封顶秒数显式覆盖
                （None = 读 Settings.llm.retry_after_max_seconds——env
                ``LLM_RETRY_AFTER_MAX_SECONDS``，默认 30.0）。
            top_logprobs: 每次生成位置回传的前 N 候选数（None = 省略
                该字段；app 装配从 ``Settings.llm.top_logprobs`` 传入——
                env ``LLM_TOP_LOGPROBS``）。
            prompt_logprobs: 提示词 token logprobs 数（None = 省略；app
                装配从 ``Settings.llm.prompt_logprobs`` 传入——env
                ``LLM_PROMPT_LOGPROBS``；流式请求仍恒省该字段）。
            intimate_config: 亲密回复通道配置（仅显式注入面——测试 / 局部
                装配；None = 不覆盖解析器既有路由状态。显式传入时经
                ``resolver.configure_route_state`` 写入注入的解析器，生产
                装配不传（通道状态由 loader 热重建写入）。
            route_policies: 条件路由策略（仅显式注入面——测试 / 局部装配；
                None = 不覆盖解析器既有策略。生产装配不传，经 loader 从
                config.yaml ``llm.route_policies`` 写入解析器）。
        """
        self._resolver = resolver
        self._pool_manager = pool_manager
        self._settings = settings
        self._usage_recorder = usage_recorder
        self._usage_counter = usage_counter
        self._clock = clock
        self._retry_attempts = retry_attempts
        self._retry_wait_seconds = retry_wait_seconds
        self._retry_after_max_seconds = retry_after_max_seconds
        self._top_logprobs = top_logprobs
        self._prompt_logprobs = prompt_logprobs
        if route_policies is not None or intimate_config is not None:
            target = self._resolver if self._resolver is not None else get_model_resolver()
            target.configure_route_state(
                tuple(route_policies or ()),
                intimate_config if intimate_config is not None else IntimateChannelConfig(),
            )

    @property
    def route_policies(self) -> tuple[RoutePolicyModel, ...]:
        """当前生效的策略集合（实时读解析器——随热重建更新，无装配快照）。"""
        resolver = self._resolver if self._resolver is not None else get_model_resolver()
        return resolver.route_policies

    @property
    def _policies(self) -> tuple[RoutePolicyModel, ...]:
        """既有读取面兼容别名（与 :attr:`route_policies` 同源）。"""
        return self.route_policies

    # ------------------------------------------------------------------
    # 角色门面（chat / stream）
    # ------------------------------------------------------------------

    async def chat_by_role(
        self,
        role: ModelRole | str,
        messages: Sequence[ChatMessageModel],
        params: ChatRequestParams | None = None,
        *,
        persona_id: str | None = None,
        purpose: str | None = None,
        request_id: str | None = None,
        tools: Sequence[ToolDefinitionModel] | None = None,
        tool_choice: str | None = None,
        intimacy_level: int | None = None,
    ) -> ChatResponseModel:
        """按角色非流式调用（角色解析 → 条目直连链；含原生工具调用面）。

        条件路由（用户策略 + 内置亲密策略——见模块 docstring「条件路由与
        内置亲密策略」）：命中时端点 / 模型 / 凭据换用目标角色条目，消息与
        工具面原样透传；未命中（含策略条件不满足、内置通道关闭 / 配置不
        全 / 摘要缺失 / 等级不足）走原角色通道，请求字节不变。用量归属的
        ``purpose`` 恒为原角色用途。

        请求恒携带 ``max_tokens``（审计 A-1：调用方值优先、条目缺省参数
        补位、输出帽兜底、永不越过输出帽）；装不下的提示词（估算文本 +
        ``max_tokens`` 超过条目上下文总长）在日预算闸与 entry_gate 之前
        以 ``VALIDATION_ERROR`` 拒绝——不计条目熔断失败。

        Args:
            role: 模型角色（chat / duty / dream / look_at / embed）。
            messages: 聊天消息序列（含 assistant 工具调用轮 / tool 结果轮）。
            params: 采样参数（None = 条目缺省参数；``max_tokens`` 恒被补齐——调用方值优先、条目缺省补位、``max_output_tokens`` 兜底；端点默认只作用于仍未设置的字段）。
            persona_id: 人格 ID（None = 读请求上下文；无人格上下文则
                用量记录 persona_id 为空——系统调用）。
            purpose: 用量用途覆盖（None = 角色名）。
            request_id: 请求追踪 ID（None = 读请求上下文）。
            tools: 原生工具定义列表（None / 空 = 不携带工具面；仅非流式
                ——流式传输面恒 content-only，与 tools 组合在请求体构建层
                拒绝）。
            tool_choice: 工具选择策略（None = ``auto``——模型自行决定）。
            intimacy_level: 本轮关系摘要的亲密等级（0-3；None = 摘要不可用
                ——默认通道；调用方只声明输入，通道选择在本网关完成）。

        Returns:
            归一响应（content 与 tool_calls 可并存——tool_calls 非空时
            调用方走工具循环；用量发射契约不变，亲密通道用量以通道条目名
            落账）。

        Raises:
            BusinessException: 角色未绑定（``MODEL_NOT_FOUND``——仅在默认
                通道路径可能发生）；提示词装不下（``VALIDATION_ERROR``
                ——发送前终检，details 含 prompt_tokens / max_tokens /
                max_context_length / model，不计熔断失败）；条目熔断中
                （``LLM_REQUEST_FAILED``）；传输失败（见 client 映射表
                ——含 tool_calls arguments 非法 JSON）；亲密通道调用失败
                同语义上抛，不静默改走默认通道。
        """
        resolved_purpose = purpose if purpose is not None else _role_value(role)
        entry = self._resolve_entry(role, resolved_purpose, intimacy_level)
        return await self._chat_for_entry(
            entry,
            messages,
            params,
            persona_id=persona_id,
            purpose=resolved_purpose,
            request_id=request_id,
            tools=tools,
            tool_choice=tool_choice,
            wire_api_key=self._route_wire_api_key(entry),
        )

    async def stream_by_role(
        self,
        role: ModelRole | str,
        messages: Sequence[ChatMessageModel],
        params: ChatRequestParams | None = None,
        *,
        persona_id: str | None = None,
        purpose: str | None = None,
        request_id: str | None = None,
        intimacy_level: int | None = None,
    ) -> AsyncGenerator[ChatStreamChunkModel, None]:
        """按角色流式调用（异步生成器——角色解析在首个迭代步发生）。

        条件路由与非流式同判据（``intimacy_level`` 输入、通道选择在本网关
        完成）；命中时流式端点换用目标角色条目，增量块形态不变。请求恒
        携带 ``max_tokens``（审计 A-1，与非流式同规则）；装不下的提示词
        在日预算闸与 entry_gate 之前以 ``VALIDATION_ERROR`` 拒绝（首个
        迭代步抛出——异步生成器语义），不计条目熔断失败。

        Args:
            role: 模型角色。
            messages: 聊天消息序列。
            params: 采样参数（None = 条目缺省参数；``max_tokens`` 恒被补齐——调用方值优先、条目缺省补位、``max_output_tokens`` 兜底；端点默认只作用于仍未设置的字段）。
            persona_id: 人格 ID（None = 读请求上下文）。
            purpose: 用量用途覆盖（None = 角色名）。
            request_id: 请求追踪 ID（None = 读请求上下文）。
            intimacy_level: 本轮关系摘要的亲密等级（0-3；None = 摘要不可用
                ——默认通道）。

        Yields:
            归一增量块（末块携带 usage 时被网关聚合进用量记录）。

        Raises:
            BusinessException: 角色未绑定（``MODEL_NOT_FOUND``——仅默认
                通道路径）；消息携带多模态内容分块（``VALIDATION_ERROR``
                ——流式恒 content-only，门控前拒绝且不计条目熔断失败）；
                提示词装不下（``VALIDATION_ERROR``——发送前终检，details
                含 prompt_tokens / max_tokens / max_context_length /
                model，不计熔断失败）；条目熔断中（``LLM_REQUEST_FAILED``）；
                传输失败（首个迭代步抛出——异步生成器语义；含流中段传输
                中断映射）；亲密通道调用失败同语义上抛，不静默改走默认通道。
        """
        resolved_purpose = purpose if purpose is not None else _role_value(role)
        entry = self._resolve_entry(role, resolved_purpose, intimacy_level)
        async for chunk in self._stream_for_entry(
            entry,
            messages,
            params,
            persona_id=persona_id,
            purpose=resolved_purpose,
            request_id=request_id,
            wire_api_key=self._route_wire_api_key(entry),
        ):
            yield chunk

    # ------------------------------------------------------------------
    # 角色门面（预算查询）
    # ------------------------------------------------------------------

    def resolve_limits(
        self,
        role: ModelRole | str,
        *,
        purpose: str | None = None,
        intimacy_level: int | None = None,
        params: ChatRequestParams | None = None,
    ) -> ContextBudgetModel:
        """按角色解析条目并返回单次请求的预算五数（纯查询——不发送不建 client）。

        条目裁决与 ``chat_by_role`` 完全同路（条件路由求值 → 生效角色解析
        ——含策略命中 / 回落 / 未绑定语义）；预算按 :mod:`packages.harness.
        llm.limits` 的 A-1 / A-2 派生——``request_max_tokens`` 为调用方
        ``params``（与条目缺省参数合并后）的 ``max_tokens`` 截到输出帽，
        ``input_budget_tokens`` 为 ``min(max_input, max_context − request_
        max_tokens)``。纯查询面：装配前能力核对、调用方预算预估——不发
        请求、不建传输 client、不触条目熔断与日预算闸。

        Args:
            role: 模型角色。
            purpose: 用量用途覆盖（None = 角色名——与发送链同一裁决输入，
                影响用途条件的路由命中）。
            intimacy_level: 本轮关系摘要的亲密等级（0-3；None = 摘要不可用
                ——与发送链同一判据）。
            params: 调用方采样参数（None = 只看条目缺省与输出帽）。

        Returns:
            预算五数（条目三能力字段 + A-1 / A-2 派生两数）。

        Raises:
            BusinessException: 角色未绑定（``MODEL_NOT_FOUND``——与
                ``chat_by_role`` 同语义同错误）。
        """
        resolved_purpose = purpose if purpose is not None else _role_value(role)
        entry = self._resolve_entry(role, resolved_purpose, intimacy_level)
        budget, _carried = limits_for_request(
            entry.max_context_length,
            entry.max_input_tokens,
            entry.max_output_tokens,
            self._merge_entry_default_params(entry, params),
        )
        return budget

    async def embed_by_role(
        self,
        texts: Sequence[str],
        *,
        persona_id: str | None = None,
        request_id: str | None = None,
    ) -> EmbeddingsResponseModel:
        """按 embed 角色批量向量化（角色解析 → 条目直连链）。

        调用链与 ``chat_by_role`` 同构（wire 构建 → entry_gate → client
        → 用量发射）；差异仅传输面（POST /embeddings）与 purpose（恒
        ``embed``——usage 域枚举既有成员）。

        Args:
            texts: 待向量化文本列表（非空——空输入 ``VALIDATION_ERROR``）。
            persona_id: 人格 ID（None = 读请求上下文；无人格上下文则
                用量记录 persona_id 为空——系统调用）。
            request_id: 请求追踪 ID（None = 读请求上下文）。

        Returns:
            归一向量化响应（vectors 与输入同序同长）。

        Raises:
            BusinessException: embed 角色未绑定（``MODEL_NOT_FOUND``）；
                空输入列表（``VALIDATION_ERROR``——网关入口先行拒绝，
                不计条目熔断失败）；条目熔断中（``LLM_REQUEST_FAILED``）；
                传输失败（见 client 映射表）。
        """
        resolved_persona = persona_id if persona_id is not None else persona_id_var.get()
        await self._enforce_daily_budget(resolved_persona)
        entry = self._resolve_role(ModelRole.EMBED)
        resolved_request_id = request_id if request_id is not None else request_id_var.get()
        client = self._build_client(entry)
        entry_pool = self._require_entry_pool()
        breaker = entry_pool.get_entry_breaker(entry)
        started_ms = self._clock()
        try:
            if not texts:
                # 本地编程错误在 entry_gate 之前拒绝——不计条目熔断失败
                # （端点健康信号只反映真实传输结果）。
                raise BusinessException(
                    code=ErrorCode.VALIDATION_ERROR,
                    message="向量化输入不能为空",
                    details={"model": entry.model},
                )
            async with entry_pool.entry_gate(entry):
                try:
                    response = await client.embeddings(texts)
                except BusinessException as exc:
                    if exc.code != ErrorCode.VALIDATION_ERROR:
                        breaker.record_failure()
                    raise
                breaker.record_success()
            await self._emit_usage(
                entry=entry,
                purpose="embed",
                persona_id=resolved_persona,
                request_id=resolved_request_id,
                status="success",
                usage=response.usage,
                ts_ms=started_ms,
                latency_ms=self._clock() - started_ms,
                error_code=None,
            )
            self._maybe_warn_slow(entry, purpose="embed", latency_ms=self._clock() - started_ms)
            return response
        except BusinessException as exc:
            self._log_call_failure(entry, purpose="embed", exc=exc)
            await self._emit_usage(
                entry=entry,
                purpose="embed",
                persona_id=resolved_persona,
                request_id=resolved_request_id,
                status="error",
                usage=None,
                ts_ms=started_ms,
                latency_ms=self._clock() - started_ms,
                error_code=str(exc.code),
            )
            raise

    # ------------------------------------------------------------------
    # 条目直连（look_at 回退链 / 显式条目调用）
    # ------------------------------------------------------------------

    async def chat_for_entry(
        self,
        entry: LlmModelEntry,
        messages: Sequence[ChatMessageModel],
        params: ChatRequestParams | None = None,
        *,
        persona_id: str | None = None,
        purpose: str = "chat",
        request_id: str | None = None,
        tools: Sequence[ToolDefinitionModel] | None = None,
        tool_choice: str | None = None,
    ) -> ChatResponseModel:
        """按显式条目非流式调用（跳过角色解析；回退链消费面；含工具面）。

        全链：wire 构建 → entry_gate（熔断 + 信号量）→ client.chat →
        用量发射（成功 / 失败均落账）。请求恒携带 ``max_tokens``（审计
        A-1：调用方值优先、条目缺省参数补位、输出帽兜底、永不越过输出
        帽）；装不下的提示词在 entry_gate 之前以 ``VALIDATION_ERROR``
        拒绝（不计条目熔断失败——与非流式角色链同一终检）。

        Args:
            entry: 模型条目（注册表条目或回退链条目）。
            messages: 聊天消息序列（含 assistant 工具调用轮 / tool 结果轮）。
            params: 采样参数（None = 条目缺省参数；``max_tokens`` 恒被补齐——调用方值优先、条目缺省补位、``max_output_tokens`` 兜底；端点默认只作用于仍未设置的字段）。
            persona_id: 人格 ID（None = 读请求上下文）。
            purpose: 用量用途（chat / duty / dream / look_at / embed /
                tts / asr / tool；usage 域枚举校验）。
            request_id: 请求追踪 ID（None = 读请求上下文）。
            tools: 原生工具定义列表（None / 空 = 不携带工具面；仅非流式）。
            tool_choice: 工具选择策略（None = ``auto``）。

        Returns:
            归一响应（content 与 tool_calls 可并存）。

        Raises:
            BusinessException: 提示词装不下（``VALIDATION_ERROR``——发送前
                终检，details 含 prompt_tokens / max_tokens /
                max_context_length / model，不计熔断失败）；条目熔断中
                （``LLM_REQUEST_FAILED``，details 含冷却剩余毫秒）；传输
                失败（见 client 映射表——含 tool_calls arguments 非法 JSON）。
        """
        return await self._chat_for_entry(
            entry,
            messages,
            params,
            persona_id=persona_id,
            purpose=purpose,
            request_id=request_id,
            tools=tools,
            tool_choice=tool_choice,
            wire_api_key=None,
        )

    async def _chat_for_entry(
        self,
        entry: LlmModelEntry,
        messages: Sequence[ChatMessageModel],
        params: ChatRequestParams | None,
        *,
        persona_id: str | None,
        purpose: str,
        request_id: str | None,
        tools: Sequence[ToolDefinitionModel] | None,
        tool_choice: str | None,
        wire_api_key: str | None,
    ) -> ChatResponseModel:
        """条目级非流式调用实现（含可选 wire 密钥覆盖——路由目标凭据）。

        条目直连与条件路由目标共用同一条传输链：wire 构建（密钥覆盖时直接
        用路由目标凭据，不回落全局密钥）→ entry_gate（熔断 + 信号量）→
        client.chat → 用量发射；条目 ``default_params`` 只补齐调用方未设置
        的采样字段。合并后经 :mod:`packages.harness.llm.limits` 派生请求
        预算：请求恒携带 ``max_tokens``（审计 A-1），装不下的提示词在日
        预算闸、client 构建与 entry_gate 之前以 ``VALIDATION_ERROR`` 拒绝
        （不计条目熔断失败）。

        Args:
            entry: 模型条目（池键 / 用量归属面）。
            messages: 聊天消息序列。
            params: 采样参数（None = 条目缺省参数；``max_tokens`` 恒被补齐——调用方值优先、条目缺省补位、``max_output_tokens`` 兜底；端点默认只作用于仍未设置的字段）。
            persona_id: 人格 ID（None = 读请求上下文）。
            purpose: 用量用途。
            request_id: 请求追踪 ID（None = 读请求上下文）。
            tools: 原生工具定义列表（None / 空 = 不携带工具面）。
            tool_choice: 工具选择策略（None = ``auto``）。
            wire_api_key: wire 密钥覆盖（None = 走条目 ``api_key_env`` →
                全局兜底解析；非 None = 直接用该明文，路由目标的独立凭据面）。

        Returns:
            归一响应（content 与 tool_calls 可并存）。

        Raises:
            BusinessException: 提示词装不下（``VALIDATION_ERROR``——发送前
                终检，details 含 prompt_tokens / max_tokens /
                max_context_length / model，不计熔断失败）；条目熔断中
                （``LLM_REQUEST_FAILED``）；传输失败（见 client 映射表）。
        """
        resolved_persona = persona_id if persona_id is not None else persona_id_var.get()
        resolved_request_id = request_id if request_id is not None else request_id_var.get()
        effective_params = self._merge_entry_default_params(entry, params)
        limits, effective_params = limits_for_request(
            entry.max_context_length,
            entry.max_input_tokens,
            entry.max_output_tokens,
            effective_params,
        )
        self._refuse_overflow(entry, messages, limits)
        await self._enforce_daily_budget(resolved_persona)
        client = self._build_client(entry, wire_api_key=wire_api_key)
        entry_pool = self._require_entry_pool()
        breaker = entry_pool.get_entry_breaker(entry)
        started_ms = self._clock()
        try:
            async with entry_pool.entry_gate(entry):
                try:
                    response = await client.chat(
                        messages, effective_params, tools=tools, tool_choice=tool_choice
                    )
                except BusinessException as exc:
                    if exc.code != ErrorCode.VALIDATION_ERROR:
                        breaker.record_failure()
                    raise
                breaker.record_success()
            await self._emit_usage(
                entry=entry,
                purpose=purpose,
                persona_id=resolved_persona,
                request_id=resolved_request_id,
                status="success",
                usage=response.usage,
                ts_ms=started_ms,
                latency_ms=self._clock() - started_ms,
                error_code=None,
            )
            self._maybe_warn_slow(
                entry, purpose=purpose, latency_ms=self._clock() - started_ms
            )
            return response
        except BusinessException as exc:
            self._log_call_failure(entry, purpose=purpose, exc=exc)
            await self._emit_usage(
                entry=entry,
                purpose=purpose,
                persona_id=resolved_persona,
                request_id=resolved_request_id,
                status="error",
                usage=None,
                ts_ms=started_ms,
                latency_ms=self._clock() - started_ms,
                error_code=str(exc.code),
            )
            raise

    # ------------------------------------------------------------------
    # 内部——解析 / 装配
    # ------------------------------------------------------------------

    def _resolve_role(self, role: ModelRole | str) -> LlmModelEntry:
        """角色解析（缺省全局解析器——loader 热重建后自动生效）。

        路由别名缺失时按解析器的内置通道条目兜底（条目快照归解析器所有，
        网关不持有）；仍未命中则走既有 ``MODEL_NOT_FOUND`` 语义。

        Raises:
            BusinessException: 角色未绑定（``MODEL_NOT_FOUND``）。
        """
        resolver = self._resolver if self._resolver is not None else get_model_resolver()
        entry = resolver.resolve_route_target(role)
        if entry is not None:
            return entry
        return resolver.resolve(role)

    def _resolve_entry(
        self,
        role: ModelRole | str,
        resolved_purpose: str,
        intimacy_level: int | None,
    ) -> LlmModelEntry:
        """裁决本轮生效条目（条件路由求值 → 生效角色解析——角色链单一入口）。

        ``chat_by_role`` / ``stream_by_role`` / :meth:`resolve_limits` 共用：
        先按策略与内置亲密通道求值生效角色，再解析为条目。``purpose`` 由
        调用方先归一（显式覆盖或角色名）后传入——求值与日志使用同一值。

        Args:
            role: 本轮原角色。
            resolved_purpose: 已归一的调用用途（对话类型维度输入）。
            intimacy_level: 本轮关系摘要的亲密等级（0-3；None = 摘要不可用）。

        Returns:
            本轮承接请求的模型条目。

        Raises:
            BusinessException: 生效角色未绑定（``MODEL_NOT_FOUND``——含
                禁止回落的策略路径）。
        """
        decision = self._evaluate_route(role, intimacy_level, resolved_purpose)
        return self._resolve_role(decision.effective_role)

    @staticmethod
    def _refuse_overflow(
        entry: LlmModelEntry,
        messages: Sequence[ChatMessageModel],
        limits: ContextBudgetModel,
    ) -> None:
        """发送前终检：估算文本 + ``max_tokens`` 超过上下文总长即拒绝。

        判据（锁定）：``prompt_text_tokens(messages) + request_max_tokens
        > max_context_length``——估算文本（字符串内容整体 / 文本分块累计，
        图片不计）加本次生成预留仍装不下即拒。发生在日预算闸、client 构建
        与 entry_gate 之前：不触达端点、不计条目熔断失败（提示词装不下是
        调用方输入的形状问题，不是端点健康信号）。

        Args:
            entry: 承接请求的模型条目（details 的 model 来源）。
            messages: 聊天消息序列。
            limits: 本轮请求的预算五数（A-1 / A-2 派生产物）。

        Raises:
            BusinessException: ``VALIDATION_ERROR``——details 携带
                ``prompt_tokens`` / ``max_tokens`` / ``max_context_length``
                / ``model``。
        """
        prompt_tokens = prompt_text_tokens(messages)
        if prompt_tokens + limits.request_max_tokens <= limits.max_context_length:
            return
        raise BusinessException(
            code=ErrorCode.VALIDATION_ERROR,
            message=(
                "提示词超出模型上下文：prompt_tokens="
                f"{prompt_tokens} + max_tokens={limits.request_max_tokens}"
                f" > max_context_length={limits.max_context_length}"
                f"（model={entry.model}）"
            ),
            details={
                "prompt_tokens": prompt_tokens,
                "max_tokens": limits.request_max_tokens,
                "max_context_length": limits.max_context_length,
                "model": entry.model,
            },
        )

    def _require_pool_manager(self) -> PoolManager:
        """取池管理器（注入优先；缺省全局单例；未装配 fail loud）。"""
        manager = self._pool_manager if self._pool_manager is not None else get_pool_manager()
        if manager is None or not manager.started:
            raise BusinessException(
                code=ErrorCode.INTERNAL_ERROR,
                message="公共池未初始化，请先在 lifespan startup 中调用 pool_manager.start()",
            )
        return manager

    def _require_entry_pool(self) -> LlmEntryPool:
        """取 LLM 条目池（信号量 + 熔断器注册表）。"""
        return self._require_pool_manager().get_llm_entry_pool()

    def _route_wire_api_key(self, entry: LlmModelEntry) -> str | None:
        """路由目标的 wire 凭据覆盖（仅内置亲密通道条目，按条目身份判定）。

        凭据属于内置通道**条目本身**，不跟随 ``intimate`` 角色别名——当
        config.yaml 把 ``intimate`` 别名绑定到另一条目时，该条目仍走自身
        ``api_key_env`` 解析链，通道密钥不会发往错误端点。判定按解析器
        持有的内置条目实例（对象身份），admin 在 config.yaml 建同名条目
        也不会套上通道密钥。

        Args:
            entry: 本轮解析到的模型条目。

        Returns:
            内置亲密通道条目的明文密钥；其余条目 ``None``（走条目密钥解析）。
        """
        resolver = self._resolver if self._resolver is not None else get_model_resolver()
        builtin_entry = resolver.builtin_route_entries.get(INTIMATE_TARGET_ROLE)
        if entry is not builtin_entry:
            return None
        config = resolver.intimate_config
        if config is None:
            return None
        return config.api_key.get_secret_value()

    def _evaluate_route(
        self, role: ModelRole | str, intimacy_level: int | None, purpose: str
    ) -> RouteDecisionModel:
        """裁决本轮生效角色（条件路由纯函数——策略实时读解析器）。

        Args:
            role: 本轮原角色。
            intimacy_level: 本轮关系摘要的亲密等级（0-3；None = 摘要不可用）。
            purpose: 本轮调用用途（对话类型维度输入）。

        Returns:
            裁决结果（生效角色 / 策略名 / 原因 / 求值轨迹）；回落路径的 info
            与未命中 direct 的 debug 日志附带轨迹摘要，routed 只记策略名与
            原因。
        """
        resolver = self._resolver if self._resolver is not None else get_model_resolver()
        source_role = _role_value(role)
        decision = evaluate_route(
            source_role,
            resolver.route_policies,
            intimacy_level=intimacy_level,
            now_ms=self._route_now_ms(),
            has_summary=intimacy_level is not None,
            purpose=purpose,
            resolver=resolver,
        )
        if decision.reason in (
            RouteDecisionReason.FALLBACK_UNBOUND,
            RouteDecisionReason.FALLBACK_ERROR,
        ):
            logger.info(
                "条件路由回落: policy={}, source_role={}, effective_role={},"
                " reason={}, trace={}",
                decision.policy_name,
                source_role,
                decision.effective_role,
                decision.reason.value,
                _format_route_trace(decision.trace),
            )
        elif decision.reason is RouteDecisionReason.ROUTED:
            logger.info(
                "条件路由: policy={}, source_role={}, effective_role={}, reason={}",
                decision.policy_name,
                source_role,
                decision.effective_role,
                decision.reason.value,
            )
        elif decision.trace:
            logger.debug(
                "条件路由未命中: source_role={}, reason={}, trace={}",
                source_role,
                decision.reason.value,
                _format_route_trace(decision.trace),
            )
        return decision

    def _route_now_ms(self) -> int:
        """求值时刻（仅在存在时段条件时读时钟——无时段策略零时钟消耗）。

        Returns:
            epoch 毫秒；无时段条件时返回 0（时段判定不会被调用）。
        """
        resolver = self._resolver if self._resolver is not None else get_model_resolver()
        if any(policy.condition.time_window is not None for policy in resolver.route_policies):
            return self._clock()
        return 0

    @staticmethod
    def _merge_entry_default_params(
        entry: LlmModelEntry, params: ChatRequestParams | None
    ) -> ChatRequestParams | None:
        """合并条目缺省采样参数（调用方显式字段优先，只补齐空缺）。

        Args:
            entry: 模型条目（可携带通道默认参数）。
            params: 调用方采样参数（None = 全默认）。

        Returns:
            合并后的参数（None = 条目与调用方均无默认——端点默认）。
        """
        defaults = entry.default_params
        if defaults is None:
            return params
        if params is None:
            return defaults
        missing = {
            name: value
            for name in ChatRequestParams.model_fields
            if getattr(params, name) is None
            if (value := getattr(defaults, name)) is not None
        }
        if not missing:
            return params
        return params.model_copy(update=missing)

    def _build_client(
        self, entry: LlmModelEntry, *, wire_api_key: str | None = None
    ) -> LlmHttpClient:
        """按条目瞬时构建传输 client（共享 HTTP 池 + wire 配置）。

        密钥兜底：条目声明 ``api_key_env`` 但变量未设置时，回落
        Settings.llm.api_key（env 面 LLM_API_KEY）；Settings 缺省用
        config 全局单例。``wire_api_key`` 非 None 时直接用该明文构建 wire
        配置（亲密通道凭据来自 ``LLM_INTIMATE_API_KEY``，不参与全局兜底）。

        logprobs 旋钮（``top_logprobs`` / ``prompt_logprobs``）原样透传
        传输 client；流式请求的 ``prompt_logprobs`` 由 client 层强制省略。
        重试三值（``retry_attempts`` / ``retry_wait_seconds`` /
        ``retry_after_max_seconds``）按「构造期显式覆盖优先，否则
        Settings.llm 同名键（env ``LLM_RETRY_*``）」解析。

        Args:
            entry: 模型条目（base_url / model / provider 来源）。
            wire_api_key: wire 密钥覆盖（None = 走条目密钥解析链）。

        Returns:
            可执行单次调用的传输客户端。
        """
        settings = self._settings if self._settings is not None else global_settings
        if wire_api_key is not None:
            wire = LlmClientConfigModel(
                provider=entry.provider,
                base_url=entry.base_url,
                api_key=wire_api_key,
                model=entry.model,
                concurrency=entry.concurrency,
                multimodal=entry.multimodal,
            )
        else:
            fallback_key = settings.llm.api_key.get_secret_value() or None
            wire = build_llm_wire_config(entry, fallback_api_key=fallback_key)
        timeout_seconds = settings.pools.llm_request_timeout_seconds
        retry_attempts = (
            self._retry_attempts
            if self._retry_attempts is not None
            else settings.llm.retry_attempts
        )
        retry_wait_seconds = (
            self._retry_wait_seconds
            if self._retry_wait_seconds is not None
            else settings.llm.retry_wait_seconds
        )
        retry_after_max_seconds = (
            self._retry_after_max_seconds
            if self._retry_after_max_seconds is not None
            else settings.llm.retry_after_max_seconds
        )
        return LlmHttpClient(
            wire,
            self._require_pool_manager().get_http_client(),
            request_timeout_seconds=timeout_seconds,
            retry_attempts=retry_attempts,
            retry_wait_seconds=retry_wait_seconds,
            retry_after_max_seconds=retry_after_max_seconds,
            top_logprobs=self._top_logprobs,
            prompt_logprobs=self._prompt_logprobs,
        )

    async def _stream_for_entry(
        self,
        entry: LlmModelEntry,
        messages: Sequence[ChatMessageModel],
        params: ChatRequestParams | None,
        *,
        persona_id: str | None,
        purpose: str,
        request_id: str | None,
        wire_api_key: str | None = None,
    ) -> AsyncGenerator[ChatStreamChunkModel, None]:
        """按条目流式调用（内部生成器——门控 / 熔断 / 用量聚合一体）。

        用量聚合：末块携带 usage（include_usage 声明）时以其为准；
        其余以零用量落账（调用计数 + 时延仍有观测价值）。消费方提前
        终止（GeneratorExit）不落账——无终态结果（文档化决策）。请求恒
        携带 ``max_tokens``（审计 A-1，与非流式同规则）；装不下的提示词
        在日预算闸、client 构建与 entry_gate 之前以 ``VALIDATION_ERROR``
        拒绝（首个迭代步抛出——异步生成器语义，不计条目熔断失败）。

        Args:
            entry: 模型条目（池键 / 用量归属面）。
            messages: 聊天消息序列。
            params: 采样参数（None = 条目缺省参数；``max_tokens`` 恒被补齐——调用方值优先、条目缺省补位、``max_output_tokens`` 兜底；端点默认只作用于仍未设置的字段）。
            persona_id: 人格 ID（None = 读请求上下文）。
            purpose: 用量用途。
            request_id: 请求追踪 ID（None = 读请求上下文）。
            wire_api_key: wire 密钥覆盖（None = 条目密钥解析链；路由目标
                传其独立凭据）。
        """
        resolved_persona = persona_id if persona_id is not None else persona_id_var.get()
        resolved_request_id = request_id if request_id is not None else request_id_var.get()
        effective_params = self._merge_entry_default_params(entry, params)
        limits, effective_params = limits_for_request(
            entry.max_context_length,
            entry.max_input_tokens,
            entry.max_output_tokens,
            effective_params,
        )
        self._refuse_overflow(entry, messages, limits)
        await self._enforce_daily_budget(resolved_persona)
        client = self._build_client(entry, wire_api_key=wire_api_key)
        entry_pool = self._require_entry_pool()
        breaker = entry_pool.get_entry_breaker(entry)
        started_ms = self._clock()
        aggregated_usage: TokenUsageModel | None = None
        try:
            if messages_have_content_parts(messages):
                # 本地编程错误在 entry_gate 之前拒绝——不计条目熔断失败
                # （流式传输面恒 content-only，与请求体构建层守卫同语义）。
                raise BusinessException(
                    code=ErrorCode.VALIDATION_ERROR,
                    message="流式请求不支持多模态内容分块（流式传输面恒 content-only 纯文本）",
                    details={"messages_with_parts": len(messages)},
                )
            async with entry_pool.entry_gate(entry):
                try:
                    async for chunk in client.stream(messages, effective_params):
                        if chunk.usage is not None:
                            aggregated_usage = chunk.usage
                        yield chunk
                except BusinessException as exc:
                    if exc.code != ErrorCode.VALIDATION_ERROR:
                        breaker.record_failure()
                    raise
                breaker.record_success()
            await self._emit_usage(
                entry=entry,
                purpose=purpose,
                persona_id=resolved_persona,
                request_id=resolved_request_id,
                status="success",
                usage=aggregated_usage,
                ts_ms=started_ms,
                latency_ms=self._clock() - started_ms,
                error_code=None,
            )
            self._maybe_warn_slow(
                entry, purpose=purpose, latency_ms=self._clock() - started_ms
            )
        except BusinessException as exc:
            self._log_call_failure(entry, purpose=purpose, exc=exc)
            await self._emit_usage(
                entry=entry,
                purpose=purpose,
                persona_id=resolved_persona,
                request_id=resolved_request_id,
                status="error",
                usage=aggregated_usage,
                ts_ms=started_ms,
                latency_ms=self._clock() - started_ms,
                error_code=str(exc.code),
            )
            raise
        except GeneratorExit:
            logger.info(
                "流式调用被消费方提前终止，用量不落账: entry={}, purpose={}",
                entry.name,
                purpose,
            )
            raise

    # ------------------------------------------------------------------
    # 内部——用量发射 / 失败日志
    # ------------------------------------------------------------------

    async def _enforce_daily_budget(self, persona_id: str | None) -> None:
        """LLM 日预算门禁（persona 档先行——更紧的先报；超限即抛）。

        计数口径 = 当日 usage 行（UTC 日桶；DB 口径，跨 worker 近似一致，
        存在软竞态——并发请求可能同时通过同一剩余额度，见
        docs/backend/llm.md「日预算闸与慢调用观测」）。两档均 0 = 不限（零计数查询）。

        Args:
            persona_id: 人格 ID（None = 系统调用——跳过 persona 档）。

        Raises:
            BusinessException: 任一档超限（``RATE_LIMITED``——details 含
                scope / used / limit）。
        """
        counter = self._usage_counter
        if counter is None:
            return
        llm_settings = (self._settings if self._settings is not None else global_settings).llm
        persona_limit = llm_settings.daily_budget_persona
        global_limit = llm_settings.daily_budget_global
        if persona_limit <= 0 and global_limit <= 0:
            return
        day_start = (self._clock() // DAY_BUCKET_MS) * DAY_BUCKET_MS
        if persona_id is not None and persona_limit > 0:
            persona_used = await counter(persona_id, day_start)
            if persona_used >= persona_limit:
                self._raise_budget_exceeded(
                    scope="persona", used=persona_used, limit=persona_limit, persona_id=persona_id
                )
        if global_limit > 0:
            global_used = await counter(None, day_start)
            if global_used >= global_limit:
                self._raise_budget_exceeded(
                    scope="global", used=global_used, limit=global_limit, persona_id=None
                )

    @staticmethod
    def _raise_budget_exceeded(
        *, scope: str, used: int, limit: int, persona_id: str | None
    ) -> None:
        """抛预算超限错误（统一 message / details 形状）。

        Args:
            scope: 超限档位（persona / global）。
            used: 当日已用行数。
            limit: 该档上限。
            persona_id: 人格 ID（global 档为 None）。

        Raises:
            BusinessException: ``RATE_LIMITED``（429）。
        """
        details: dict[str, object] = {"scope": scope, "used": used, "limit": limit}
        if persona_id is not None:
            details["persona_id"] = persona_id
        logger.warning(
            "LLM 日预算已用尽（调用前拒绝）: scope={}, used={}, limit={}, persona={}",
            scope,
            used,
            limit,
            persona_id,
        )
        raise BusinessException(
            code=ErrorCode.RATE_LIMITED,
            message=f"LLM 每日预算已用尽（{scope}）: used={used}, limit={limit}",
            details=details,
        )

    @staticmethod
    def _maybe_warn_slow(entry: LlmModelEntry, *, purpose: str, latency_ms: int) -> None:
        """慢调用 WARN（阈值常量；只输出标识与时延，不打印消息内容）。

        Args:
            entry: 调用的模型条目。
            purpose: 调用用途。
            latency_ms: 端到端时延毫秒。
        """
        if latency_ms < SLOW_CALL_WARN_MS:
            return
        logger.warning(
            "LLM 慢调用: entry={}, model={}, purpose={}, latency_ms={}",
            entry.name,
            entry.model,
            purpose,
            latency_ms,
        )

    @staticmethod
    def _log_call_failure(entry: LlmModelEntry, *, purpose: str, exc: BusinessException) -> None:
        """LLM 调用失败告警（网关失败捕获点统一单条日志——不与 client 重复）。

        字段面（无密钥 / 无 PII）：条目名与模型名是配置标识；``cause``
        为业务异常的中文消息一行；``status_code`` 仅在端点返回非成功
        状态时携带（details 内取值，缺失不输出）。

        Args:
            entry: 失败调用归属的模型条目。
            purpose: 调用用途。
            exc: 捕获的业务异常（错误码 / 消息 / 可选 HTTP 状态）。
        """
        status_code = exc.details.get("status_code") if exc.details else None
        logger.warning(
            "LLM 调用失败: entry={}, model={}, purpose={}, error_code={},"
            " status_code={}, cause={}",
            entry.name,
            entry.model,
            purpose,
            str(exc.code),
            status_code,
            exc.message,
        )

    async def _emit_usage(
        self,
        *,
        entry: LlmModelEntry,
        purpose: str,
        persona_id: str | None,
        request_id: str | None,
        status: str,
        usage: TokenUsageModel | None,
        ts_ms: int,
        latency_ms: int,
        error_code: str | None,
    ) -> None:
        """发射用量事件（未接线时 no-op；记录器异常仅告警不阻断）。

        Args:
            entry: 模型条目。
            purpose: 调用用途。
            persona_id: 人格 ID（None = 系统调用）。
            request_id: 请求追踪 ID。
            status: 结果（success / error）。
            usage: 用量（None = 零用量落账——错误路径 / 端点未回传）。
            ts_ms: 调用发起时间（epoch 毫秒）。
            latency_ms: 端到端时延毫秒。
            error_code: 失败错误码（成功为 None）。
        """
        recorder = self._usage_recorder
        if recorder is None:
            return
        tokens = usage if usage is not None else TokenUsageModel()
        event = LlmUsageEvent(
            ts_ms=ts_ms,
            persona_id=persona_id,
            purpose=purpose,
            model_entry=entry.name,
            provider=entry.provider,
            input_tokens=tokens.input_tokens,
            output_tokens=tokens.output_tokens,
            total_tokens=tokens.total_tokens,
            latency_ms=latency_ms,
            status=status,
            request_id=request_id,
            error_code=error_code,
        )
        try:
            await recorder(event)
        except Exception:
            logger.opt(exception=True).warning(
                "用量记录发射失败（不阻断主调用）: entry={}, purpose={}, status={}",
                entry.name,
                purpose,
                status,
            )


def wire_default_usage_recorder() -> UsageRecorder:
    """装配默认用量记录器（绑定 usage 域服务——app 装配调用）。

    llm 域不硬依赖 usage 域：本函数是唯一接线点，函数体内惰性 import
    （调用时才解析 usage 模块——llm 模块导入期零耦合）。装配形态::

        gateway = LlmGateway(usage_recorder=wire_default_usage_recorder())

    Returns:
        将 :class:`LlmUsageEvent` 映射为 ``UsageCreateDTO`` 落库的异步
        记录器。
    """
    from packages.harness.usage.dtos import UsageCreateDTO
    from packages.harness.usage.models import UsagePurpose, UsageStatus
    from packages.harness.usage.service import UsageService

    service = UsageService()

    async def _record(event: LlmUsageEvent) -> None:
        """事件 → usage 域创建 DTO（值域枚举化）→ 落库。"""
        await service.create(
            UsageCreateDTO(
                ts_ms=event.ts_ms,
                persona_id=event.persona_id,
                model_entry=event.model_entry,
                provider=event.provider,
                purpose=UsagePurpose(event.purpose),
                input_tokens=event.input_tokens,
                output_tokens=event.output_tokens,
                total_tokens=event.total_tokens,
                latency_ms=event.latency_ms,
                status=UsageStatus(event.status),
                request_id=event.request_id,
                error_code=event.error_code,
            )
        )

    return _record


def wire_default_usage_counter(*, page_cap: int) -> UsageCounter:
    """装配默认预算计数面（绑定 usage 域查询——app 装配调用）。

    计数口径 = 当日 UTC 日桶内的 **LLM 用途** usage 行（chat / duty /
    dream / look_at / embed / tool；含失败行）：TTS / ASR / voiceprint /
    search 各自独立预算，不占用本闸（边界见 docs/backend/llm.md）。
    跨 worker 各自查询同一张表，结果近似全局一致（软竞态：并发请求可能
    同时通过同一剩余额度）。

    Args:
        page_cap: 预算计数翻页数上限（装配点从 ``USAGE_DAILY_BUDGET_MAX``
            经 :func:`packages.harness.usage.budget_limits.
            budget_count_page_cap` 派生后传入——本函数不读配置）。

    Returns:
        ``(persona_id, day_start_ms) → 当日行数`` 的异步计数器。
    """
    from packages.harness.usage.dtos import UsageQueryDTO
    from packages.harness.usage.models import LLM_BUDGET_PURPOSES
    from packages.harness.usage.service import UsageService

    service = UsageService()

    async def _count(persona_id: str | None, day_start_ms: int) -> int:
        """游标分页统计当日 LLM 用途行数（页数安全上限防异常膨胀）。"""
        total = 0
        cursor: str | None = None
        for _ in range(page_cap):
            page = await service.query(
                UsageQueryDTO(
                    persona_id=persona_id,
                    start_ms=day_start_ms,
                    purposes=tuple(LLM_BUDGET_PURPOSES),
                    cursor=cursor,
                    limit=BUDGET_COUNT_PAGE_LIMIT,
                )
            )
            total += len(page.items)
            cursor = page.next_cursor
            if not cursor:
                break
        return total

    return _count
