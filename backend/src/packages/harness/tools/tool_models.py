"""harness/tools 域——原生工具调用 registry（Model Class Unit 文件）。

本模块是 tools 域的 Unit 文件（Model Classes 优先于裸 dict）：

    - :class:`ToolSpecModel`       —— 工具规格（name / description /
      参数 JSON schema + 可选参数校验 Model Class）；
    - :class:`ToolResultModel`     —— 工具执行结果（ok / result JSON /
      error / 时延——executor 异常隔离的归一终态）；
    - :class:`ToolCallRequestModel` —— 执行请求（工具名 + 参数 dict——
      duty 轮把 LLM 响应的 :class:`ToolCallModel` 归一为本形态）；
    - 内置工具参数 Model Class：:class:`GetCurrentTimeArgsModel` /
      :class:`SearchMemoryArgsModel`（args 校验面——registry 执行前
      逐工具校验）；
    - :class:`MemorySearchFace`    —— 记忆检索服务注入面协议
      （结构化类型——真实 MemorySearchService 天然满足）。

执行器契约（registry 消费）：``Callable[[dict], Awaitable[dict]]``——
异步可调用、参数 dict 入 / 结果 dict 出；**无网络、无文件系统**（依赖
一律构造注入——内置工具零外部副作用；docker 沙盒执行器经同一契约
接入（见 ``tools/sandbox.py``），registry API 保持 executor 无关）。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from packages.harness.llm.llm_models import ToolParametersSchema
from packages.harness.memory.retrieval_models import (
    MemorySearchQueryDTO,
    MemorySearchResultDTO,
)

__all__ = [
    "ToolExecutor",
    "ToolErrorCode",
    "ToolSpecModel",
    "ToolResultModel",
    "ToolCallRequestModel",
    "GetCurrentTimeArgsModel",
    "SearchMemoryArgsModel",
    "MemorySearchFace",
    "ExtensionSkippedToolModel",
    "ExtensionRegistrationReportModel",
]

#: 工具执行器契约——参数 dict → 结果 dict（异步；异常由 registry 隔离）。
ToolExecutor = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class ToolErrorCode(StrEnum):
    """工具执行失败码（工具层自产失败的封闭词表——机器值）。

    码由工具边界自身产生：注册表机制失败、扩展 HTTP 运行期失败、沙盒与
    浏览器 sidecar 客户端失败。执行器抛出的业务异常码不在此枚举内——注册
    表按原值传播（如 ``PERSONA_CONTEXT_REQUIRED`` / ``SEARCH_BUDGET_EXCEEDED``），
    以保留更具体的成因。

    本枚举不是 HTTP 层的 ``ErrorCode``：成员不携带 ``http_status``，按业务
    异常码查询时回退 400；工具执行在进程内捕获这些异常，不会进入 HTTP
    异常处理器。

    成员分组：
        - 注册表机制：``UNREGISTERED_TOOL`` / ``ARGUMENT_VALIDATION_FAILED`` /
          ``ARGUMENT_VALIDATION_ERROR`` / ``EXECUTOR_ERROR``；
        - 扩展 HTTP 运行期：``EXTENSION_*``（装配期错误仍为 ``INTERNAL_ERROR``，
          不进入 :class:`ToolResultModel`）；
        - 沙盒客户端：``SANDBOX_*``；
        - 浏览器 sidecar 客户端：``BROWSER_*``。
    """

    # 注册表机制。
    UNREGISTERED_TOOL = "UNREGISTERED_TOOL"
    ARGUMENT_VALIDATION_FAILED = "ARGUMENT_VALIDATION_FAILED"
    ARGUMENT_VALIDATION_ERROR = "ARGUMENT_VALIDATION_ERROR"
    EXECUTOR_ERROR = "EXECUTOR_ERROR"
    # 扩展 HTTP 运行期（装配期错误仍为 INTERNAL_ERROR，不进入 ToolResultModel）。
    EXTENSION_PLACEHOLDER_MISSING = "EXTENSION_PLACEHOLDER_MISSING"
    EXTENSION_PLACEHOLDER_INVALID = "EXTENSION_PLACEHOLDER_INVALID"
    EXTENSION_TIMEOUT = "EXTENSION_TIMEOUT"
    EXTENSION_TRANSPORT_ERROR = "EXTENSION_TRANSPORT_ERROR"
    EXTENSION_HTTP_STATUS = "EXTENSION_HTTP_STATUS"
    EXTENSION_RESPONSE_TOO_LARGE = "EXTENSION_RESPONSE_TOO_LARGE"
    EXTENSION_INVALID_JSON = "EXTENSION_INVALID_JSON"
    EXTENSION_RESULT_PATH_MISSING = "EXTENSION_RESULT_PATH_MISSING"
    # 沙盒客户端（直接构造 ToolResultModel）。
    SANDBOX_TOKEN_MISSING = "SANDBOX_TOKEN_MISSING"
    SANDBOX_UNREACHABLE = "SANDBOX_UNREACHABLE"
    SANDBOX_HTTP_STATUS = "SANDBOX_HTTP_STATUS"
    SANDBOX_WIRE_INVALID = "SANDBOX_WIRE_INVALID"
    SANDBOX_TOOL_FAILED = "SANDBOX_TOOL_FAILED"
    # 浏览器 sidecar 客户端（直接构造 ToolResultModel）。
    BROWSER_TOKEN_MISSING = "BROWSER_TOKEN_MISSING"
    BROWSER_UNREACHABLE = "BROWSER_UNREACHABLE"
    BROWSER_HTTP_STATUS = "BROWSER_HTTP_STATUS"
    BROWSER_WIRE_INVALID = "BROWSER_WIRE_INVALID"
    BROWSER_TOOL_FAILED = "BROWSER_TOOL_FAILED"


class ToolSpecModel(BaseModel):
    """工具规格（注册面——name / description / 参数 schema + 校验模型）。

    Attributes:
        name: 工具名（registry 内唯一——重复注册后写覆盖前写）。
        description: 工具描述（进入 LLM 请求 tools 面——告知模型何时调用）。
        args_schema: 参数 JSON Schema（OpenAI 兼容 ``function.parameters``
            形态）。
        args_model: 参数校验 Model Class（None = 不校验——registry 执行前
            经 ``model_validate`` 归一参数并物化默认值；校验失败 →
            ok=False 结果，不上抛）。
    """

    model_config = {"arbitrary_types_allowed": True}

    name: str = Field(
        pattern=r"^[A-Za-z0-9_-]{1,64}$",
        description="工具名（唯一标识）",
    )
    description: str = Field(default="", description="工具描述（模型调用时机说明）")
    args_schema: ToolParametersSchema = Field(
        default_factory=ToolParametersSchema, description="参数 JSON Schema"
    )
    args_model: type[BaseModel] | None = Field(
        default=None, description="参数校验 Model Class（None = 不校验）"
    )


class ToolResultModel(BaseModel):
    """工具执行结果（registry 归一终态——恒不抛异常的执行契约）。

    Attributes:
        tool: 工具名（echo 回调用面）。
        ok: 是否成功（False = 未知工具 / 参数校验失败 / 执行器异常——
            三类失败均归一为本形态，不上抛）。
        result: 结果 JSON（成功时为执行器返回 dict；失败恒空 dict）。
        error: 失败原因（成功为 None；人读中文字符串——供模型调整与人工
            诊断，不承担机器分类）。
        error_code: 失败错误码（成功为 None；机器值——工具域成员或传播的
            业务异常码；固定大写蛇形，不含空白与中文）。
        latency_ms: 单次执行时延（epoch 毫秒差；含失败路径耗时）。

    失败原因分两路：``error`` 是给模型与人看的文本说明，``error_code``
    是给日志、持久化与测试用的稳定分类；两者并存，互不替代。历史持久化
    记录没有错误码时按 None 解码。
    """

    tool: str = Field(description="工具名（echo）")
    ok: bool = Field(default=True, description="是否成功")
    result: dict[str, Any] = Field(default_factory=dict, description="结果 JSON")
    error: str | None = Field(default=None, description="失败原因（成功为 None）")
    error_code: str | None = Field(
        default=None,
        pattern=r"^[A-Z][A-Z0-9_]{0,63}$",
        description="失败错误码（机器值——ToolErrorCode 或传播的 BusinessException.code；成功为 None）",
    )
    latency_ms: int = Field(default=0, ge=0, description="单次执行时延（毫秒）")


class ToolCallRequestModel(BaseModel):
    """工具执行请求（duty 轮 → registry 的调用归一形态）。

    Attributes:
        name: 工具名。
        arguments: 调用参数（JSON 对象——LLM 响应已解析 dict）。
    """

    name: str = Field(min_length=1, description="工具名")
    arguments: dict[str, Any] = Field(default_factory=dict, description="调用参数")


class GetCurrentTimeArgsModel(BaseModel):
    """get_current_time 参数面（无参数——空 schema 的校验锚点）。"""

    model_config = {"extra": "forbid"}


class SearchMemoryArgsModel(BaseModel):
    """search_memory 参数面（查询 / 条数上限 / 检索模式）。

    Attributes:
        query: 检索文本（keyword 模式 = 关键词；dense / hybrid = 待
            向量化查询文本）。
        limit: 返回条数上限（1-20，默认 5）。
        mode: 检索模式（默认 keyword——SQLite 回退存储零向量依赖；
            dense / hybrid 经注入的检索服务向量化）。
    """

    model_config = {"extra": "forbid"}

    query: str = Field(min_length=1, max_length=512, description="检索文本")
    limit: int = Field(default=5, ge=1, le=20, description="返回条数上限（1-20）")
    mode: Literal["keyword", "dense", "hybrid"] = Field(
        default="keyword", description="检索模式（默认 keyword）"
    )


class MemorySearchFace(Protocol):
    """记忆检索服务注入面协议（search_memory 工具的依赖契约）。

    结构化类型：真实
    :class:`packages.harness.memory.retrieval.MemorySearchService` 天然
    满足（同签名 ``search``）；测试注入 fake 服务同形态。
    """

    async def search(self, query: MemorySearchQueryDTO) -> list[MemorySearchResultDTO]:
        """执行检索（人格隔离谓词由查询 DTO 的 persona_id 承载）。

        Args:
            query: 检索查询 DTO。

        Returns:
            结果 DTO 列表。
        """
        ...


class ExtensionSkippedToolModel(BaseModel):
    """被跳过的外部扩展工具（装配报告条目）。

    Attributes:
        name: 工具名。
        reason: 跳过原因（环境变量缺失 / 同名冲突等人读文本）。
    """

    name: str = Field(description="工具名")
    reason: str = Field(description="跳过原因（人读文本）")


class ExtensionRegistrationReportModel(BaseModel):
    """外部工具扩展装配报告（注册 / 跳过计数与明细）。

    Attributes:
        registered: 成功注册的工具名列表（注册序）。
        skipped: 被跳过的工具与原因列表。
    """

    registered: list[str] = Field(default_factory=list, description="成功注册的工具名")
    skipped: list[ExtensionSkippedToolModel] = Field(
        default_factory=list, description="被跳过的工具与原因"
    )

    @property
    def registered_count(self) -> int:
        """成功注册的工具数。"""
        return len(self.registered)

    @property
    def skipped_count(self) -> int:
        """被跳过的工具数。"""
        return len(self.skipped)
