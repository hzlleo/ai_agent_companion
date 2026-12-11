"""模型目录探测 wire Model Classes —— ``GET /models`` 响应体的类型化形态。

本模块是 llm 域的 Unit 文件（Model Classes 优先于裸 dict）：模型列表响应
体的解析不手读字典，而是经 :class:`WireModelList` / :class:`WireModelCard`
类型化完成（与传输客户端的 ``WireChatCompletionResponse`` 同例）。只读取
本项目消费的两个字段——模型卡 ``id`` 与 ``max_model_len``；vLLM / OpenAI
端点附加的 ``object`` / ``created`` / ``owned_by`` 等字段由
``extra="ignore"`` 容忍（前向兼容）。

该字段不保证是整数——vLLM 的 LoRA 适配器卡携带 ``null``。
:func:`usable_max_model_len` 把一切非整数形态（缺省 / ``null`` / 布尔 /
字符串 / 浮点 / 容器）归一为 ``None``——调用方按「端点未报告」处理，而
不是判整个响应体畸形。归一以
``mode="before"`` 字段校验器接入：必须赶在 pydantic 宽松模式（lax mode）
的强转之前——否则 ``"32768"`` 会被强转为 ``32768``、``true`` 会被强转为
``1``，非整数形态就混进了预填面。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

__all__ = [
    "WireModelCard",
    "WireModelList",
    "usable_max_model_len",
]


def usable_max_model_len(value: object) -> int | None:
    """模型卡 ``max_model_len`` 原始值 → 可用的上下文长度整数（否则 None）。

    该字段不保证是整数——vLLM 的 LoRA 适配器卡携带 ``null``。调用方把
    非整数形态一律按「端点未报告」处理，而不是判整个响应体畸形——本函数
    即这一归一的收口点。
    ``bool`` 先于 ``int`` 排除：Python 中 ``bool`` 是 ``int`` 的子类，
    不先行拒绝的话 ``isinstance`` 检查会把 ``True`` / ``False`` 当作
    整数 ``1`` / ``0`` 放行。

    Args:
        value: 模型卡 ``max_model_len`` 的原始 JSON 值（形态不定）。

    Returns:
        ``value`` 为整数且非布尔时原样返回该整数；``None`` / bool /
        字符串 / 浮点 / 容器一律返回 ``None``。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


class WireModelCard(BaseModel):
    """wire 模型卡（模型列表响应 ``data[]`` 元素形态——只读两字段）。

    ``id`` 为空串的卡片永远不会是目标卡（探测按模型名与 ``id`` 精确
    相等选取）。``extra="ignore"`` 容忍端点附加字段（vLLM 卡携带
    ``object`` / ``created`` / ``owned_by``——本项目不读，丢弃不判错）。

    Attributes:
        id: 模型名（与探测目标模型名精确匹配；缺失时为空串）。
        max_model_len: 模型上下文长度（提示 + 补全的上限；None = 端点
            未报告或回传形态不可用）。
    """

    model_config = ConfigDict(extra="ignore")

    id: str = Field(default="", description="模型名（与探测目标精确匹配）")
    max_model_len: int | None = Field(
        default=None, description="模型上下文长度（未报告或形态不可用时为 None）"
    )

    @field_validator("max_model_len", mode="before")
    @classmethod
    def _normalize_max_model_len(cls, value: object) -> int | None:
        """非整数形态归一为 None（宽松强转前的收口——见模块 docstring）。

        Args:
            value: 端点回传的原始值。

        Returns:
            可用的整数，或 None（未报告 / 形态不可用）。
        """
        return usable_max_model_len(value)


class WireModelList(BaseModel):
    """wire 模型列表（``GET /models`` 响应体形态）。

    Attributes:
        data: 模型卡列表（必填——缺 ``data`` 键的响应体按畸形拒绝）。
    """

    model_config = ConfigDict(extra="ignore")

    data: list[WireModelCard] = Field(description="模型卡列表")
