"""LLM 亲密回复通道配置面——独立的 ``LLM_INTIMATE_*`` 环境契约。

定位：长期陪伴对话里的亲密表达需要一个**可选的独立模型端点**——主对话
模型可能挂着偏保守的输出策略，运营可以另起一个按亲密语气调过的端点承接
「关系已经走到那一步」的回合，其余回合仍走既有 chat 角色通道。本模块只
承载配置面；内置策略的转译入口在
``config/model_resolver._assemble_route_state``，条目由
:mod:`packages.harness.llm.intimate_router` 的 ``build_intimate_entry``
构建（模型与逻辑分文件）。

配置面（``LLM_INTIMATE_`` 前缀的独立 ``BaseSettings`` 子类——不经
config 域 ``Settings`` 聚合，与 ``COMPLIANCE_`` / ``INJECTION_`` 同形态）：

    - 通道**默认关闭**：``LLM_INTIMATE_ENABLED=false``，且通道只在本类
      六个必填项（base_url / api_key / model + 三个能力字段
      max_context_length / max_input_tokens / max_output_tokens）全部
      非空时才算配置齐全；
    - 半配置策略（锁定）：全局开关为真但必填项缺任一项时，**整通道视为
      未启用**并回退默认通道；半配置 warning 每进程一次
      （``config/model_resolver._log_incomplete_once``），指出缺失的环境
      变量名——不因半配置抛错阻断回复；
    - 通道标识 ``roles:intimate`` 只在本模块的环境面存在，**不进入**
      config 域 ``ModelRole`` 注册表（注册表角色面维持五角色不变，亲密
      通道不是可被角色绑定引用的注册表条目）。

路由输入只有一项：本轮关系摘要的 ``intimacy_level``（0-3）。关系摘要
缺失（未接线 / 读取降级为空摘要）时输入为 ``None`` 或 0，内置策略条件
不命中并回退默认通道——亲密通道不自行读库、不猜关系状态。

依赖方向：pydantic / pydantic-settings only（配置面不导入其他 harness
域，防环；注册表条目构建在 router 模块完成）。
"""

from __future__ import annotations

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = [
    "INTIMATE_CHANNEL_ENTRY_NAME",
    "INTIMATE_ENV_PREFIX",
    "DEFAULT_INTIMATE_MIN_INTIMACY_LEVEL",
    "IntimateChannelConfig",
]


#: 亲密通道环境变量前缀（``LLM_INTIMATE_*``——配置面单一真源）。
INTIMATE_ENV_PREFIX: str = "LLM_INTIMATE_"

#: 亲密通道在用量埋点里的条目名（与注册表条目名区分，便于用量面板观测）。
INTIMATE_CHANNEL_ENTRY_NAME: str = "llm-intimate-channel"

#: 触发亲密通道的最低亲密等级缺省值（关系摘要 intimacy_level 0-3 同轴）。
DEFAULT_INTIMATE_MIN_INTIMACY_LEVEL: int = 2


class IntimateChannelConfig(BaseSettings):
    """亲密回复通道配置（env_prefix=``LLM_INTIMATE_``——llm 域本地设置）。

    全部字段可选：未配置的字段保持空值，通道按
    :attr:`is_configured` 判定为未启用。``enabled`` 是运维总闸，与配置
    齐全性共同决定通道是否可用（见模块 docstring 半配置策略）。

    Attributes:
        enabled: 是否开启亲密通道路由（默认 False——零行为变更；True 且
            必填项齐全时才可能被路由选中）。
        base_url: 亲密端点 API 基础 URL（OpenAI 兼容端点根路径，含
            ``/v1``；空 = 未配置）。
        api_key: 亲密端点 API Key（SecretStr 存储，repr 不泄露；空 = 未
            配置——本通道不回落全局 ``LLM_API_KEY``，独立端点独立凭据）。
        model: 亲密端点模型名（传给 provider 的 model 参数；空 = 未配置）。
        temperature: 亲密通道缺省采样温度（None = 不注入，沿用调用方参数 /
            端点默认；调用方显式 temperature 优先）。
        min_intimacy_level: 触发亲密通道的最低亲密等级（0-3；默认 2——
            与关系摘要的 intimacy_level 同轴）。
        max_context_length: 亲密端点模型上下文总长（token；≥ 1；空 =
            未配置——通道按半配置处理）。
        max_input_tokens: 亲密端点模型最大输入 token 数（≥ 1；空 = 未配置）。
        max_output_tokens: 亲密端点模型最大输出 token 数（≥ 1——本通道条目
            不声明角色，0 恒不可用；空 = 未配置）。
    """

    enabled: bool = Field(default=False, description="是否开启亲密通道路由（默认关闭；需配置齐全）")
    base_url: str = Field(
        default="", max_length=512, description="亲密端点 API 基础 URL（空=未配置）"
    )
    api_key: SecretStr = Field(
        default=SecretStr(""), description="亲密端点 API Key（空=未配置；repr 不泄露）"
    )
    model: str = Field(default="", max_length=256, description="亲密端点模型名（空=未配置）")
    temperature: float | None = Field(
        default=None, ge=0.0, le=2.0, description="亲密通道缺省采样温度（留空 = 不注入）"
    )
    min_intimacy_level: int = Field(
        default=DEFAULT_INTIMATE_MIN_INTIMACY_LEVEL,
        ge=0,
        le=3,
        description="触发亲密通道的最低亲密等级（0-3）",
    )
    max_context_length: int | None = Field(
        default=None, ge=1, description="亲密端点模型上下文总长（token；留空 = 未配置）"
    )
    max_input_tokens: int | None = Field(
        default=None, ge=1, description="亲密端点模型最大输入 token 数（留空 = 未配置）"
    )
    max_output_tokens: int | None = Field(
        default=None,
        ge=1,
        description="亲密端点模型最大输出 token 数（≥ 1——本通道条目不声明角色，0 恒不可用；留空 = 未配置）",
    )

    model_config = SettingsConfigDict(
        env_prefix=INTIMATE_ENV_PREFIX,
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("base_url", "model")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        """去除首尾空白（空串语义保持「未配置」——不在这里拒绝空值）。

        Args:
            value: 原始字段值。

        Returns:
            去除首尾空白后的值。
        """
        return value.strip()

    @field_validator("api_key")
    @classmethod
    def _strip_secret(cls, value: SecretStr) -> SecretStr:
        """去除密钥首尾空白（仅空白等同未配置——与 base_url / model 同语义）。

        Args:
            value: 原始密钥值。

        Returns:
            去除首尾空白后的密钥（空串保持「未配置」语义）。
        """
        return SecretStr(value.get_secret_value().strip())

    @field_validator(
        "temperature", "max_context_length", "max_input_tokens", "max_output_tokens", mode="before"
    )
    @classmethod
    def _blank_numeric_env_to_none(cls, value: object) -> object:
        """留空的 env 值归一为 None（``.env`` 中留空即「未配置 / 不注入」）。

        数值型可空字段（temperature 与三个能力字段）经 ``.env`` / 进程
        环境变量注入时为字符串形态：空白字符串会因 int / float 解析失败
        在启动路径抛裸 ``ValidationError``——与文档「空 = 未配置 / 不注入」
        的契约相悖。本校验器只把 strip 后为空的字符串归一为 None（缺省
        语义），其余值原样放行交由 pydantic 类型校验（非整数仍拒绝）。

        Args:
            value: 原始输入（env 面为字符串；显式构造可为 None / 数值）。

        Returns:
            None（strip 后为空的字符串）或原值不变。
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def is_configured(self) -> bool:
        """通道必填项是否齐全（base_url / api_key / model 与三个能力字段全部就绪）。

        Returns:
            True 表示配置齐全（仍须 ``enabled=True`` 才会被路由选中）。
        """
        return not self.missing_env_keys

    @property
    def missing_env_keys(self) -> tuple[str, ...]:
        """缺失的必填环境变量名（半配置排障面——warning 与文档同源）。

        Returns:
            缺失项对应的 ``LLM_INTIMATE_*`` 变量名元组（按 base_url /
            api_key / model / max_context_length / max_input_tokens /
            max_output_tokens 固定顺序；空元组 = 配置齐全）。
        """
        missing: list[str] = []
        if not self.base_url:
            missing.append(f"{INTIMATE_ENV_PREFIX}BASE_URL")
        if not self.api_key.get_secret_value().strip():
            missing.append(f"{INTIMATE_ENV_PREFIX}API_KEY")
        if not self.model:
            missing.append(f"{INTIMATE_ENV_PREFIX}MODEL")
        if self.max_context_length is None:
            missing.append(f"{INTIMATE_ENV_PREFIX}MAX_CONTEXT_LENGTH")
        if self.max_input_tokens is None:
            missing.append(f"{INTIMATE_ENV_PREFIX}MAX_INPUT_TOKENS")
        if self.max_output_tokens is None:
            missing.append(f"{INTIMATE_ENV_PREFIX}MAX_OUTPUT_TOKENS")
        return tuple(missing)
