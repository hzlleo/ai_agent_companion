"""chat 域 Model Classes——会话回合 / 会话状态 / 消息组装结果（Unit 文件）。

会话状态约定（含可选持久化）：

    - **历史内存态 + 可选持久化**：会话回合列表存活于
      :class:`ChatSessionStateModel` 对象内；``ChatService`` 绑定持久化
      服务（``session_id`` 非空）时，reply / stream_reply 的用户与助手
      回合同步落 ``ff_chat_messages``（消息行经 memory 域
      ``ChatSessionService`` 追加）；未绑定时行为与纯内存态一致
      （既有测试面零变更）；
    - **卡片快照**：会话创建时从人格注册表快照 chara card（运行期管理面
      编辑不热更到在途会话——会话以创建时刻的正典为准，文档化决策；
      resume 恢复时按会话归属人格重取**当前**卡片）；
    - **token 预算近似上限**：无 tokenizer，以「回合数滑动窗口 +
      单回合字符上限」两个结构性上限近似 token 预算（防无限膨胀的
      in-memory 历史拖爆上下文窗口）；持久化消息不受滑动窗口约束
      （全量记录——内存窗口只是上下文组装面）；世界书条目预算的
      token 估算与选择算法链见 chat 域 ``world_book`` 模块。

时间字段全部 epoch 毫秒（``core.time_utils.now_ms``）。
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from packages.harness.chat.world_book import WorldBookTurnStateModel
from packages.harness.core.time_utils import now_ms
from packages.harness.llm.llm_models import ChatMessageModel, ChatMessageRole
from packages.harness.persona.chara_card import CharaCardModel

__all__ = [
    "ChatTurnModel",
    "ChatSessionStateModel",
    "MessageCompositionResult",
    "ToolLoopResultModel",
    "StreamGateOutcomeModel",
]


class ChatTurnModel(BaseModel):
    """会话回合（单条历史消息的会话内存态记录）。

    与 llm 域 :class:`~packages.harness.llm.llm_models.ChatMessageModel` 的
    分工：回合模型是**会话历史的持久语义面**（携带时间戳，持久化落库
    时即此形态）；组装请求时由 service 层映射为传输面消息模型（不含
    时间戳）。

    Attributes:
        role: 回合角色（user=用户输入；assistant=人格回复；system=
            显式系统注入——组装链不落 system 回合，保留值域完备性）。
        content: 回合文本内容（非空）。
        ts_ms: 回合产生时间（epoch 毫秒）。
    """

    role: ChatMessageRole = Field(description="回合角色")
    content: str = Field(min_length=1, description="回合文本内容（非空）")
    ts_ms: int = Field(default_factory=now_ms, description="回合产生时间（epoch 毫秒）")


class ChatSessionStateModel(BaseModel):
    """人格感知聊天会话状态（内存态——每会话对象一份；可选持久化）。

    Attributes:
        persona_id: 绑定人格主键（人格注册表 ``ff_personas.id``）。
        persona_name: 绑定人格注册名（展示 / 日志面）。
        display_name: 绑定人格展示名。
        card: 人格卡片快照（会话创建时刻的 chara card v2 正典）。
        session_id: 持久化会话主键（``ff_chat_sessions.id``；None = 纯
            内存态——未绑定持久化服务或创建时未提供数据库会话）。
        turns: 会话回合列表（时间序——追加式）。
        max_history_turns: 历史回合数上限（滑动窗口：超出丢最老回合）。
        max_turn_chars: 单回合字符上限（超长输入截断保护）。
        world_book_state: 世界书回合状态（冷却判定的组装计数 + 注入
            追踪；会话作用域内存态——**无持久化**，重启即复位；由
            ``ChatService`` 在每次组装后回存功能式推进结果）。
        pending_compliance_nudge: 待发角色提醒标记（流式收尾合规检测命中
            且允许重试时置位的一次性内存态——``COMPLIANCE_MAX_RETRIES=0``
            时命中只记日志、不置位；下一轮 ``reply`` / ``stream_reply`` 的
            首次尝试消费：消息末尾追加一次【角色提醒】块；**从不写入
            回合 / 落库**，进程结束即消失）。
    """

    persona_id: int = Field(gt=0, description="绑定人格主键")
    persona_name: str = Field(min_length=1, description="绑定人格注册名")
    display_name: str = Field(default="", description="绑定人格展示名")
    card: CharaCardModel = Field(description="人格卡片快照（chara card v2）")
    session_id: int | None = Field(
        default=None, description="持久化会话主键（None=纯内存态）"
    )
    turns: list[ChatTurnModel] = Field(default_factory=list, description="会话回合列表")
    max_history_turns: int = Field(default=64, ge=2, description="历史回合数上限（滑动窗口）")
    max_turn_chars: int = Field(default=2000, ge=1, description="单回合字符上限（截断保护）")
    world_book_state: WorldBookTurnStateModel = Field(
        default_factory=WorldBookTurnStateModel,
        description="世界书回合状态（冷却追踪——会话作用域内存态）",
    )
    pending_compliance_nudge: bool = Field(
        default=False,
        description="待发角色提醒（流式收尾检测命中且允许重试时置位的一次性标记——下一轮生成消费）",
    )

    def append_turn(self, role: ChatMessageRole, content: str) -> ChatTurnModel:
        """追加回合（空内容拒绝 + 超长截断 + 滑动窗口裁剪）。

        Args:
            role: 回合角色。
            content: 回合文本（空白内容抛业务异常；超 ``max_turn_chars``
                截断到上限——防单条巨幅输入拖爆上下文）。

        Returns:
            已追加的 :class:`ChatTurnModel`。

        Raises:
            ValueError: 内容为空 / 纯空白。
        """
        stripped = content.strip()
        if not stripped:
            raise ValueError("回合内容不能为空")
        capped = stripped[: self.max_turn_chars]
        turn = ChatTurnModel(role=role, content=capped)
        self.turns.append(turn)
        # 滑动窗口：超出上限时丢最老回合（保持最近 max_history_turns 条）
        overflow = len(self.turns) - self.max_history_turns
        if overflow > 0:
            del self.turns[:overflow]
        return turn

    def clear_turns(self) -> None:
        """清空会话回合（/clear 命令面——保留人格绑定与卡片快照）。"""
        self.turns.clear()


class MessageCompositionResult(BaseModel):
    """消息组装结果（compose_messages 的输出契约）。

    Attributes:
        messages: 完整请求消息序列（system 首块 + 全部历史回合 + 历史后
            再注入末块——可直接交给 llm 网关）。
        system_prompt: 组装后的完整 system 提示文本（章程 + 世界书
            before 段 + 人格正典 + 世界书 after 段）。
        post_history_message: 历史后再注入文本（卡片未声明时为 None）。
        included_book_entries: 实际注入的世界书条目数（constant + 触发）。
        estimated_system_tokens: system 提示的近似 token 估算值。
        world_book_state: 推进后的世界书回合状态（组装调用 +1 与本次
            注入记录——**组装是纯函数不回写会话态**，由 ChatService
            消费后回存；直调测试忽略即丢弃，功能式语义）。
        emotion_summary: 本次注入的心情摘要行（非中性情绪时由调用方
            经 emotion 域产出并传入；None = 未注入——纯观测面）。
        current_message_wrapped: 当轮入站 user 回合是否被不可信内容定界帧
            包裹（False = 未包裹——直调 / 防御停用形态）。
        injection_hint: 本次追加的注入提示块文本（None = 未触发提示）。
        history_turns_dropped: 按上下文预算从请求里省略的历史回合数
            （组装携带预算时保留历史尾部、丢弃最老超出部分；无预算恒 0）。
    """

    messages: list[ChatMessageModel] = Field(description="完整请求消息序列")
    system_prompt: str = Field(description="组装后的完整 system 提示文本")
    post_history_message: str | None = Field(
        default=None, description="历史后再注入文本（未声明为 None）"
    )
    included_book_entries: int = Field(default=0, ge=0, description="实际注入的世界书条目数")
    estimated_system_tokens: int = Field(default=0, ge=0, description="system 提示近似 token 估算")
    world_book_state: WorldBookTurnStateModel = Field(
        default_factory=WorldBookTurnStateModel,
        description="推进后的世界书回合状态（会话层回存面）",
    )
    emotion_summary: str | None = Field(
        default=None, description="本次注入的心情摘要行（None = 未注入）"
    )
    current_message_wrapped: bool = Field(
        default=False, description="当轮入站回合是否被定界包裹"
    )
    injection_hint: str | None = Field(
        default=None, description="本次追加的注入提示块（None = 未触发）"
    )
    history_turns_dropped: int = Field(
        default=0,
        ge=0,
        description="按上下文预算从请求里省略的历史回合数",
    )


class ToolLoopResultModel(BaseModel):
    """有界工具循环的结果（最终回复 + 尾部轮次）。

    尾部轮次是循环内部生成的 assistant 工具调用轮与已包裹的 tool 反馈轮
    （按生成序）——**不进入会话历史 / 持久化**，只供合规重试沿用工具证据：
    重试请求以「组装消息 + 尾部轮次 + 角色提醒」为基底，保留模型看到过的
    工具调用与结果，但不携带工具面、不重新执行工具。

    Attributes:
        content: 循环产出的最终回复文本（空串 = 模型未产出）。
        tail_messages: 工具调用与反馈轮次（无工具调用时为空列表）。
    """

    content: str = Field(description="工具循环最终回复文本")
    tail_messages: list[ChatMessageModel] = Field(
        default_factory=list, description="assistant 工具调用轮 + 已包裹 tool 反馈轮"
    )


class StreamGateOutcomeModel(BaseModel):
    """流式首段门的结果（门与调用方之间的回传面）。

    Attributes:
        retried: 首段命中后是否已关流重试（True = 消费方收到的全部来自
            重试流——收尾不再对全文做二次检测）。
        opening_violated: 首段命中且重试禁用（门在命中处记日志——收尾检测
            跳过该流；可重试时置位的是 ``retried``）。
    """

    retried: bool = Field(default=False, description="首段命中后是否已关流重试")
    opening_violated: bool = Field(
        default=False,
        description="首段命中且重试禁用：门在命中处记日志，收尾检测跳过该流（可重试时置位的是 retried）",
    )
