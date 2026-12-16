"""LLM 模型条目 Model Class——多 provider OpenAI 兼容模型注册表的单条目契约。

本工程的主 LLM 为远程 OpenAI 兼容端点（vLLM 0.32+ 等自持推理盒）；
本地辅助模型端点（vision / embedding / TTS / ASR）同样以条目形态进入
注册表——注册表是通用的「provider → base_url → model」三级寻址。

条目字段（本工程配置契约）：

    - ``name``         —— 条目唯一标识（角色绑定 / 日志追踪引用它）
    - ``provider``     —— provider 类型（本工程统一 OpenAI 兼容协议；
      保留字段以支持后续差异化协议）
    - ``base_url``     —— API 基础 URL（OpenAI 兼容端点根路径，含 ``/v1``）
    - ``api_key_env``  —— API Key 所在环境变量名（密钥永不落 yaml，统一走
      .env / 进程环境变量；本地端点可留空表示免鉴权）
    - ``model``        —— 模型名（传给 provider 的 model 参数）
    - ``max_context_length`` —— 上下文总长（token——提示 + 补全的上限）
    - ``max_input_tokens`` —— 最大输入 token 数（提示侧上限）
    - ``max_output_tokens`` —— 最大输出 token 数（生成侧上限；只承接
      embed 角色的条目可为 0）
    - ``roles``        —— 该条目承接的角色集（chat / duty / dream /
      look_at / embed；显式 role_bindings 优先于条目声明）
    - ``concurrency``  —— 该条目并发上限（per-entry 信号量限值；None = 用
      全局默认 ``POOLS_LLM_SEMAPHORE_LIMIT``）
    - ``multimodal``   —— 是否支持多模态输入（look_at 链路回退判据）
    - ``default_params`` —— 条目级缺省采样参数（None = 端点默认；仅在
      调用方未提供对应参数时补位——内置通道的通道默认参数挂载面）

:func:`parse_model_entry` 是单条目归一化的唯一入口（config.yaml 加载
与后续配置推送通道共用），:func:`resolve_api_key` 从环境变量解析密钥。
"""

from __future__ import annotations

import os
from enum import StrEnum
from typing import Any, Final
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from packages.harness.config.validation_reason import compose_refusal
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.llm.llm_models import ChatRequestParams

__all__ = [
    "ModelRole",
    "LlmModelEntry",
    "parse_model_entry",
    "binding_target",
    "resolve_api_key",
    "SUPPORTED_MODEL_ROLES",
    "BASE_URL_USERINFO_MESSAGE",
    "url_has_userinfo",
]


class ModelRole(StrEnum):
    """模型角色值域——陪伴智能体的五类模型用途。

    - ``chat``：主对话（日常陪聊、人格化回复）；
    - ``duty``：值班任务（日程提醒、例行巡检等结构化任务）；
    - ``dream``：梦境生成（记忆整理 / 梦境叙事写作）；
    - ``look_at``：多模态查看（图像理解；非多模态条目触发回退链）；
    - ``embed``：向量化（记忆检索 / 语义嵌入）。
    """

    CHAT = "chat"
    DUTY = "duty"
    DREAM = "dream"
    LOOK_AT = "look_at"
    EMBED = "embed"


#: 支持的角色集合（角色名校验真源）。
SUPPORTED_MODEL_ROLES: frozenset[str] = frozenset({member.value for member in ModelRole})


class LlmModelEntry(BaseModel):
    """单个 LLM 模型条目（模型注册表的一行）。

    密钥安全：条目只携带 ``api_key_env``（环境变量名），不携带密钥明文；
    运行时经 :func:`resolve_api_key` 解析（见 llm_wire 构建链）。

    条目恒携带三个能力字段（``max_context_length`` / ``max_input_tokens``
    / ``max_output_tokens``，无默认值——缺失即校验失败），三条一致性
    规则（最大输出为 0 仅限只承接 embed 角色的条目；最大输入 + 最大输出
    不超过上下文总长；条目级缺省 ``max_tokens`` 不超过最大输出）由
    :meth:`_validate_capability_limits` 在模型上强制，凡以任何途径
    构建条目（config.yaml / 回退链 / 管理 API / 亲密通道）同规则裁决。

    Attributes:
        name: 条目唯一标识（非空；角色绑定与日志引用）。
        provider: provider 类型（默认 ``openai_compatible``）。
        base_url: API 基础 URL（非空；OpenAI 兼容端点根路径含 ``/v1``）。
        api_key_env: API Key 环境变量名（空 = 本地免鉴权端点）。
        model: 模型名（非空；传给 provider 的 model 参数）。
        max_context_length: 上下文总长（token——提示 + 补全的上限；≥ 1）。
        max_input_tokens: 最大输入 token 数（提示侧上限；≥ 1）。
        max_output_tokens: 最大输出 token 数（生成侧上限；≥ 0；只承接
            embed 角色的条目可为 0）。
        roles: 该条目承接的角色集（可为空——仅供显式角色绑定引用）。
        concurrency: 条目并发上限（None = 全局默认）。
        multimodal: 是否支持多模态输入。
        default_params: 条目级缺省采样参数（None = 端点默认；调用方显式
            字段优先——只补齐调用方未设置的字段）。
    """

    model_config = ConfigDict(protected_namespaces=())

    name: str = Field(min_length=1, description="条目唯一标识（角色绑定引用）")
    provider: str = Field(default="openai_compatible", description="provider 类型")
    base_url: str = Field(min_length=1, description="API 基础 URL（含 /v1）")
    api_key_env: str = Field(default="", description="API Key 环境变量名（空=免鉴权）")
    model: str = Field(min_length=1, description="模型名（provider model 参数）")
    max_context_length: int = Field(ge=1, description="上下文总长（token——提示 + 补全的上限）")
    max_input_tokens: int = Field(ge=1, description="最大输入 token 数（提示侧上限）")
    max_output_tokens: int = Field(
        ge=0, description="最大输出 token 数（生成侧上限；只承接 embed 角色的条目可为 0）"
    )
    roles: list[ModelRole] = Field(default_factory=list, description="条目承接的角色集")
    concurrency: int | None = Field(default=None, ge=1, description="条目并发上限（None=全局默认）")
    multimodal: bool = Field(default=False, description="是否支持多模态输入")
    default_params: ChatRequestParams | None = Field(
        default=None,
        description="条目级缺省采样参数（None=端点默认；只补齐调用方未设置的字段）",
    )

    @field_validator("name", "base_url", "model")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        """去除首尾空白并拒绝空值（条目关键字段非空契约）。

        Args:
            value: 原始字段值。

        Returns:
            去除空白后的值。

        Raises:
            ValueError: 值为空 / 纯空白。
        """
        stripped = value.strip()
        if not stripped:
            raise ValueError("条目关键字段（name/base_url/model）不能为空")
        return stripped

    @field_validator("base_url")
    @classmethod
    def _refuse_base_url_userinfo(cls, value: str) -> str:
        """base_url 携带 userinfo 即拒绝（密钥只经 ``api_key_env`` 指向的环境变量提供）。

        在 :meth:`_strip_non_empty` 之后运行——读到的是已去空白、非空的值。
        凡以任何途径构建条目（config.yaml / 回退链 / 管理 API / 亲密通道）
        同规则裁决；拒绝信息只陈述规则、永不携带提交值（URL 可携带凭据，
        而该信息会到达响应、控制台与日志）。

        Args:
            value: 去除空白后的字段值。

        Returns:
            校验通过的原值。

        Raises:
            ValueError: URL 携带用户名或密码（userinfo）。
        """
        if url_has_userinfo(value):
            raise ValueError(BASE_URL_USERINFO_MESSAGE)
        return value

    @model_validator(mode="after")
    def _validate_capability_limits(self) -> LlmModelEntry:
        """按固定顺序校验三个能力字段的一致性规则。

        依次为：``max_output_tokens`` 为 0 仅限 ``roles`` 非空且全部为
        embed 的条目（无声明角色的条目仍可能被角色绑定指派生成角色，
        不可豁免）；最大输入 + 最大输出不得超过上下文总长；条目级缺省
        ``max_tokens``（设置时）不得超过 ``max_output_tokens``。

        Returns:
            自身（校验通过）。

        Raises:
            ValueError: 任一规则不满足（pydantic 包装为 ``ValidationError``，
                调用方按各自错误面包装）。
        """
        if self.max_output_tokens == 0 and (
            not self.roles or any(role is not ModelRole.EMBED for role in self.roles)
        ):
            raise ValueError("max_output_tokens 为 0 仅限只承接 embed 角色的条目")
        if self.max_input_tokens + self.max_output_tokens > self.max_context_length:
            raise ValueError("max_input_tokens + max_output_tokens 不得超过 max_context_length")
        if (
            self.default_params is not None
            and self.default_params.max_tokens is not None
            and self.default_params.max_tokens > self.max_output_tokens
        ):
            raise ValueError("default_params.max_tokens 不得超过 max_output_tokens")
        return self


def resolve_api_key(api_key_env: str | None, fallback_env: str | None = None) -> str:
    """从环境变量解析 API Key。

    支持裸变量名与 ``${ENV_VAR}`` 形式；首选变量缺失时尝试兜底变量。
    密钥永不落 yaml——本函数是配置链与密钥的唯一交汇点。

    Args:
        api_key_env: 环境变量名（裸名或 ``${ENV_VAR}`` 形式；空 = 免鉴权端点，
            返回空串）。
        fallback_env: 首选变量缺失时的兜底变量名。

    Returns:
        解析出的 API Key 明文；变量未设置时返回空串。
    """
    if not api_key_env:
        return ""
    name = api_key_env.strip()
    if name.startswith("${") and name.endswith("}"):
        name = name[2:-1].strip()
    value = os.environ.get(name, "")
    if not value and fallback_env:
        value = os.environ.get(fallback_env, "")
    return value


#: base_url 携带 userinfo 的统一拒绝信息（两个条目模型与四个管理面校验器
#: 共用——消息点名字段与规则、指明密钥去处，永不携带提交值）。
BASE_URL_USERINFO_MESSAGE: Final = (
    "base_url 不支持 userinfo（密钥请经 api_key_env 指向的环境变量提供）"
)


def url_has_userinfo(value: str) -> bool:
    """判断 URL 是否携带 userinfo（用户名或密码任一存在即携带）。

    与扩展工具 url 校验同一口径（:meth:`HttpToolTargetModel._validate_url_scheme`
    的判定行收口于此）。``urlparse`` 读不了的形态（如 ``https://[::1]:8000@
    evil.example/v1`` 的括号 host）按不携带回答——各调用层保持自身对该形态
    的既有行为，本判定不引入新的拒绝面。

    Args:
        value: 待判定的 URL 字符串（可含首尾空白——``urlparse`` 自行剥离）。

    Returns:
        携带 userinfo 时 ``True``；不携带或 ``urlparse`` 抛 ``ValueError`` 时
        ``False``。
    """
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.username is not None or parsed.password is not None


def binding_target(value: str) -> str:
    """绑定目标按条目名同形取值——去除首尾空白。

    条目名由条目模型（:meth:`LlmModelEntry._strip_non_empty`）去除首尾
    空白；绑定目标是一个条目名，容器的字段校验器与配置向导按同一形态
    比较它——否则仅带首尾空白的写法（如 ``" dup "``）与去空白后的条目名
    对不上，绑定会静默失效。本函数只接受字符串：非字符串目标由
    :class:`LlmConfig` 的字段校验拒绝，不做字符串化。

    Args:
        value: 绑定目标的原始字符串值。

    Returns:
        去除首尾空白后的字符串。
    """
    return value.strip()


def parse_model_entry(
    raw: object,
) -> LlmModelEntry:
    """将单个模型条目原始 dict 归一化为 :class:`LlmModelEntry`。

    归一化规则：

        - 字段值按 config.yaml 原值直接交由 :class:`LlmModelEntry` 校验
          （无加载前字符串化）——与回退链两级（直接 ``model_validate``）
          同口径。五个字符串字段（name / provider / base_url / api_key_env /
          model）拒绝一切非字符串形态（null / 数字 / 布尔 / 列表）；
          ``concurrency`` 按模型的整数读取：整数、整数形态的浮点与数字
          字符串（如 ``2.0`` / ``"8"``）收敛为 int，带小数部分的数与非
          数字文本被拒；``multimodal`` 按模型的布尔读取：布尔、0 与 1
          （含 ``0.0`` / ``1.0``）以及 true / false 的常见写法（yes / no、
          on / off、t / f、y / n、"1" / "0"，不分大小写）被接受，null、
          其余字符串、其余数字、列表被拒；
        - ``roles`` 接受 list[str]，逐项按 :class:`ModelRole` 校验（未知
          角色名 → ``CONFIG_INVALID``，含合法值提示）；
        - 键名固定为本工程契约（name / provider / base_url / api_key_env /
          model / max_context_length / max_input_tokens / max_output_tokens /
          roles / concurrency / multimodal），无历史别名；三个能力字段
          （max_context_length / max_input_tokens / max_output_tokens）必填，
          条目缺写的键不透传（pydantic 以 missing——Field required 拒绝，
          location 为字段名），显式 ``null`` 原值透传（pydantic 以
          int_type——Input should be a valid integer 拒绝）。

    Args:
        raw: 模型条目原始值（config.yaml 解析 / 配置推送通道的解码产物；
            非 mapping 原值在入口即拒）。

    Returns:
        归一化后的 :class:`LlmModelEntry`。

    Raises:
        BusinessException: 键类型非法（``CONFIG_INVALID``——消息由
            :func:`compose_refusal` 在拒绝点合成，点名条目 / 类型；非 mapping
            成员的下标由 loader 补入后重拼）。
            pydantic 字段校验失败（空值 / 越界）原样上抛 ``ValidationError``，
            由调用方（loader）统一包装为 ``CONFIG_INVALID``。
    """
    if not isinstance(raw, dict):
        rule = "模型条目必须是 mapping"
        details: dict[str, object] = {"reason": rule, "got": type(raw).__name__}
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message=compose_refusal(rule, details),
            details=details,
        )

    roles_raw = raw.get("roles", [])
    if not isinstance(roles_raw, list):
        rule = "roles 必须是列表"
        details = {"reason": rule, "entry": str(raw.get("name", ""))}
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message=compose_refusal(rule, details),
            details=details,
        )
    roles: list[str] = [str(role) for role in roles_raw]
    invalid = [role for role in roles if role not in SUPPORTED_MODEL_ROLES]
    if invalid:
        rule = "模型条目含未知角色"
        details = {
            "reason": rule,
            "entry": str(raw.get("name", "")),
            "invalid_roles": invalid,
            "valid_roles": sorted(SUPPORTED_MODEL_ROLES),
        }
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message=compose_refusal(rule, details),
            details=details,
        )

    default_params_raw = raw.get("default_params")
    default_params = (
        ChatRequestParams.model_validate(default_params_raw)
        if default_params_raw is not None
        else None
    )

    entry_input: dict[str, Any] = {
        "name": raw.get("name", ""),
        "provider": raw.get("provider", "openai_compatible"),
        "base_url": raw.get("base_url", ""),
        "api_key_env": raw.get("api_key_env", ""),
        "model": raw.get("model", ""),
        "roles": [ModelRole(role) for role in roles],
        "concurrency": raw.get("concurrency"),
        "multimodal": raw.get("multimodal", False),
        "default_params": default_params,
    }
    # 三个能力字段只在条目写了该键时原值透传：缺写读作缺失（pydantic
    # missing——Field required），显式 null 仍交模型按整数类型拒绝。
    for limit_key in ("max_context_length", "max_input_tokens", "max_output_tokens"):
        if limit_key in raw:
            entry_input[limit_key] = raw[limit_key]
    return LlmModelEntry(**entry_input)
