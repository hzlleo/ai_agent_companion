"""harness/tools 域——外部 HTTP 扩展工具执行器（管理员声明 → registry 装配）。

职责链（管理员配置文件 → LLM 工具调用）::

    extensions_config.json（管理员本地文件——信任边界）
        ↓ ExtensionTool / HttpToolTargetModel（config 域模型校验）
        ↓ build_extension_tool（参数 schema → 校验 Model Class；
        ↓     {env:} 占位在构造期解析——缺失即装配失败）
        ↓ ToolRegistry.register（与内置工具同一执行入口）
        ↓ duty / chat 工具循环（LLM function calling）
        ↓ 占位替换（URL 路径 / header；URL 值编码、header 值禁换行）
        ↓ 共享 httpx 池发送（超时上限 / 响应字节帽 / 显式禁重定向）
        ↓ 状态码校验 → JSON 解析 → result_path 提取 → 文本结果

设计决策：

    - **参数校验复用 registry 面**：``parameters`` JSON Schema 在构造期
      编译为 pydantic Model Class 并挂到 ``ToolSpecModel.args_model``——
      调用参数经 registry 的既有校验链归一，执行器不重复校验；
    - **密钥只存环境变量名**：header 值以 ``{env:VAR_NAME}`` 占位声明，
      构造期从进程环境解析；缺失变量使该工具装配失败并被装配层跳过
      （warn-and-continue），不阻塞其它工具；
    - **重定向禁用**：请求恒带 ``follow_redirects=False``——端点无法把
      请求带向配置之外的地址（防 SSRF 重定向绕过）；
    - **失败恒不抛到对话层**：运行时失败统一转
      :class:`~packages.harness.core.errors.BusinessException`，经 registry
      归一为 ``ok=False`` + 受控中文错误文本（与内置 / 沙盒工具同语义）；
    - **信任边界**：端点由管理员在本地文件定义，不做私网拦截；本模块只
      保证协议白名单、占位编码、响应帽与重定向禁用。
"""

from __future__ import annotations

import json
import os
import re
import warnings
from collections.abc import Callable, Mapping
from typing import Annotated, Any, Literal
from urllib.parse import quote

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError as JsonSchemaError
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PydanticUserError,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    ValidationError,
    create_model,
    field_validator,
)
from pydantic_core import SchemaError

from packages.harness.config.models import ExtensionTool, HttpToolTargetModel, JsonSchema
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.core.time_utils import now_ms
from packages.harness.llm.llm_models import ToolParametersSchema
from packages.harness.tools.tool_models import (
    ToolErrorCode,
    ToolExecutor,
    ToolSpecModel,
)

__all__ = [
    "HttpClientFactory",
    "ToolClock",
    "build_extension_tool",
]

#: 共享 HTTP 客户端工厂（执行期调用——生命周期归 pools.PoolManager / 测试注入）。
HttpClientFactory = Callable[[], httpx.AsyncClient]

#: 时钟注入面（结果时间戳——测试可控）。
ToolClock = Callable[[], int]

#: 参数占位形态（``{参数名}``；``{env:VAR}`` 因含冒号不会被本式命中）。
_ARG_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
#: 环境变量占位形态（``{env:VAR_NAME}``）。
_ENV_PLACEHOLDER_RE = re.compile(r"\{env:([A-Za-z_][A-Za-z0-9_]*)\}")

#: 数值类型的 Python 注解（``number`` 同时接受整数与浮点，符合 JSON Schema）。
_NUMBER_ANNOTATION: Any = StrictFloat | StrictInt
#: 数组类型的 Python 注解（元素约束在编译期叠加）。
_ARRAY_ANNOTATION: Any = list[Any]

#: JSON Schema 基础类型 → Python 注解（动态参数模型编译面）。
#: JSON Schema 语义不接受字符串强转——一律使用 pydantic 严格类型。
_SCHEMA_PYTHON_TYPES: dict[str, Any] = {
    "string": StrictStr,
    "integer": StrictInt,
    "number": _NUMBER_ANNOTATION,
    "boolean": StrictBool,
    "array": _ARRAY_ANNOTATION,
    "object": dict[str, Any],
}

#: 仅提供标注语义、不参与校验的关键字（type 缺省时允许单独出现）。
_ANNOTATION_ONLY_KEYS: frozenset[str] = frozenset(
    {
        "description",
        "title",
        "default",
        "examples",
        "deprecated",
        "$comment",
        "format",
    }
)

#: 仅提供元数据语义、忽略不参与校验的注解关键字。
#: ``contentEncoding`` / ``contentMediaType`` / ``contentSchema`` 是内容
#: 注解，``readOnly`` / ``writeOnly`` 是写入提示，``$defs`` / ``$id`` /
#: ``$anchor`` 是引用与标识元数据；编译器不据此约束取值。
_IGNORED_ANNOTATION_KEYS: frozenset[str] = frozenset(
    {
        "contentEncoding",
        "contentMediaType",
        "contentSchema",
        "readOnly",
        "writeOnly",
        "$defs",
        "$id",
        "$anchor",
    }
)

#: 嵌套 ``object`` 的内部属性面——``object`` 只校验为映射，内部约束不展开。
_NESTED_OBJECT_KEYS: frozenset[str] = frozenset(
    {"properties", "required", "additionalProperties"}
)

#: 有 ``type`` 时允许出现的全部关键字（白名单——集合外一律装配期拒绝）。
_SUPPORTED_KEYS: frozenset[str] = (
    _ANNOTATION_ONLY_KEYS
    | _IGNORED_ANNOTATION_KEYS
    | _NESTED_OBJECT_KEYS
    | frozenset(
        {
            "type",
            "enum",
            "const",
            "pattern",
            "minLength",
            "maxLength",
            "minimum",
            "maximum",
            "minItems",
            "maxItems",
            "items",
        }
    )
)

#: 缺省 ``type`` 时允许出现的键——只有标注类键合法，值约束与类型判别键
#: （``enum`` / ``items`` / ``properties`` 等）都因缺少类型归属而拒绝。
_ANNOTATION_KEYS_WITHOUT_TYPE: frozenset[str] = (
    _ANNOTATION_ONLY_KEYS | _IGNORED_ANNOTATION_KEYS | {"type"}
)

#: 失败原因里按 JSON Schema 键名拼装的字段顺序（人读定位面）。
_REASON_KEY_ORDER: tuple[str, ...] = (
    "type",
    "enum",
    "pattern",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "minItems",
    "maxItems",
)

#: 错误文本中的响应片段字节 / 字符上限（不含响应头）。
_ERROR_SNIPPET_MAX_BYTES: int = 256
_ERROR_SNIPPET_MAX_CHARS: int = 200


def _extension_error(tool_name: str, message: str) -> BusinessException:
    """构造扩展工具装配失败异常（受控中文文本——装配层捕获后跳过该工具）。

    装配期失败由扩展注册流程捕获并写入跳过报告，不经过
    :class:`~packages.harness.tools.registry.ToolRegistry`，因此码值固定为
    ``INTERNAL_ERROR``；执行期失败改用 :func:`_extension_runtime_error`。

    Args:
        tool_name: 工具名。
        message: 失败原因（人读文本）。

    Returns:
        携带 ``INTERNAL_ERROR`` 的业务异常。
    """
    return BusinessException(
        code=ErrorCode.INTERNAL_ERROR,
        message=f"扩展工具 {tool_name} {message}",
    )


def _extension_runtime_error(
    tool_name: str, code: ToolErrorCode, message: str
) -> BusinessException:
    """构造扩展工具运行期失败异常（受控中文文本——registry 归一 ok=False）。

    Args:
        tool_name: 工具名。
        code: 运行期失败码（具体成因）。
        message: 失败原因（人读文本）。

    Returns:
        携带具体失败码的业务异常。
    """
    return BusinessException(
        code=code,
        message=f"扩展工具 {tool_name} {message}",
    )


def _schema_key_labels(sub_schema: Mapping[str, Any]) -> str:
    """把子模式中出现的 JSON Schema 关键字拼成失败原因片段。

    Args:
        sub_schema: 属性或数组元素子模式。

    Returns:
        以 ``/`` 连接的关键字名（无匹配时为 ``schema``）。
    """
    present = [key for key in _REASON_KEY_ORDER if key in sub_schema]
    return "/".join(present) if present else "schema"


def _scalar_type(
    sub_schema: Mapping[str, Any], prop_name: str, tool_name: str
) -> tuple[Any, bool]:
    """把 JSON Schema ``type`` 解析为严格 Python 注解与可空标记。

    ``type`` 为字符串时映射为单一严格基类型；为数组时仅接受恰含一个
    ``"null"`` 与一个基类型名的两元素形态（顺序无关），返回基类型与
    ``True``（可空）。混合联合（如 ``["integer", "string"]``）叠加值约束
    在运行期会对不匹配分支抛裸 ``TypeError``，因此在装配期拒绝。

    Args:
        sub_schema: 属性或数组元素子模式。
        prop_name: 属性名（错误文本定位面）。
        tool_name: 工具名（错误文本定位面）。

    Returns:
        ``(Python 注解, 是否可空)``；``type`` 缺省时为 ``(Any, False)``。

    Raises:
        BusinessException: ``type`` 为字符串 ``"null"`` / 未知类型，或
            ``type`` 数组不是 ``[基类型, "null"]`` 两元素形态。
    """
    raw_type = sub_schema.get("type")
    if raw_type is None:
        return Any, False
    if isinstance(raw_type, str):
        if raw_type == "null":
            raise _extension_error(
                tool_name,
                f'参数 {prop_name} 的 type 不能是字符串 "null"'
                '（可空请写 ["类型", "null"]）',
            )
        mapped = _SCHEMA_PYTHON_TYPES.get(raw_type)
        if mapped is None:
            raise _extension_error(
                tool_name, f"参数 {prop_name} 的 type 非法: {raw_type!r}"
            )
        return mapped, False
    if isinstance(raw_type, list):
        non_null = [item for item in raw_type if item != "null"]
        if len(raw_type) != 2 or len(non_null) != 1:
            raise _extension_error(
                tool_name,
                f'参数 {prop_name} 的 type 数组仅支持 ["类型", "null"] 两元素: '
                f"{raw_type!r}",
            )
        base_name = non_null[0]
        if not isinstance(base_name, str) or base_name not in _SCHEMA_PYTHON_TYPES:
            raise _extension_error(
                tool_name,
                f"参数 {prop_name} 的 type 数组含非法类型: {raw_type!r}",
            )
        return _SCHEMA_PYTHON_TYPES[base_name], True
    raise _extension_error(
        tool_name, f"参数 {prop_name} 的 type 形态非法: {raw_type!r}"
    )


def _normalize_schema_keys(
    sub_schema: Mapping[str, Any], prop_name: str, tool_name: str
) -> dict[str, Any]:
    """把 ``const`` 归一为单成员 ``enum``（含数组元素子模式的递归）。

    ``const`` 与 ``enum`` 同时声明时按类型严格交集裁决：交集为空说明两条
    约束互相矛盾，装配期拒绝；交集非空则两者同时成立的唯一取值就是
    ``const``，归一为 ``enum=[const]`` 与原语义等价。

    Args:
        sub_schema: 属性子模式。
        prop_name: 属性名（错误文本定位面）。
        tool_name: 工具名（错误文本定位面）。

    Returns:
        归一后的子模式副本（``const`` 键已移除）。

    Raises:
        BusinessException: ``const`` 与 ``enum`` 无交集。
    """
    normalized = dict(sub_schema)
    if "const" in normalized:
        const_value = normalized["const"]
        enum_values = normalized.get("enum")
        if isinstance(enum_values, list) and enum_values:
            intersects = any(
                type(member) is type(const_value) and member == const_value
                for member in enum_values
            )
            if not intersects:
                raise _extension_error(
                    tool_name,
                    f"参数 {prop_name} 的 const 与 enum 无交集: "
                    f"const={const_value!r}, enum={enum_values!r}",
                )
        normalized["enum"] = [const_value]
        del normalized["const"]
    items = normalized.get("items")
    if isinstance(items, Mapping):
        normalized["items"] = _normalize_schema_keys(items, prop_name, tool_name)
    return normalized


def _sub_schema_mapping(
    raw: Any, prop_name: str, tool_name: str
) -> Mapping[str, Any]:
    """把属性 / 元素子模式规范为映射；布尔 schema 装配期拒绝。

    JSON Schema 允许 ``properties`` 的值或 ``items`` 写成布尔 schema，但编译器
    只为映射形态生成字段与元素约束，布尔形态会被静默当作空模式——装配期
    显式拒绝，避免模型按未生效的约束组织参数。

    Args:
        raw: 子模式原始值（映射 / 布尔 / ``None``）。
        prop_name: 属性名（错误文本定位面）。
        tool_name: 工具名（错误文本定位面）。

    Returns:
        子模式映射（``None`` 视为空映射）。

    Raises:
        BusinessException: 子模式为布尔 schema。
    """
    if isinstance(raw, bool):
        raise _extension_error(
            tool_name, f"参数 {prop_name} 的布尔 schema 未支持"
        )
    return raw if isinstance(raw, Mapping) else {}


def _validate_property_keywords(
    sub_schema: Mapping[str, Any], prop_name: str, tool_name: str
) -> None:
    """按白名单裁决子模式关键字（拒绝未实现断言与缺类型的约束）。

    有 ``type`` 时只允许 :data:`_SUPPORTED_KEYS` 内的键；集合外任何断言
    关键字都会让模型按未生效的约束组织参数，故装配期拒绝。缺省 ``type``
    时只有标注类键合法——任何值约束都因缺少类型判别而无法编译。

    Args:
        sub_schema: 属性或数组元素子模式。
        prop_name: 属性名（错误文本定位面）。
        tool_name: 工具名（错误文本定位面）。

    Raises:
        BusinessException: 缺省 ``type`` 却含非标注键，或含白名单外的关键字。
    """
    if sub_schema.get("type") is None:
        extra = sorted(set(sub_schema) - _ANNOTATION_KEYS_WITHOUT_TYPE)
        if extra:
            raise _extension_error(
                tool_name, f"参数 {prop_name} 缺少 type 却声明了约束: {extra}"
            )
    unsupported = sorted(set(sub_schema) - _SUPPORTED_KEYS)
    if unsupported:
        raise _extension_error(
            tool_name,
            f"参数 {prop_name} 的 schema 含未支持的关键字: {unsupported}",
        )


def _annotation_for_schema(
    sub_schema: Mapping[str, Any],
    prop_name: str,
    tool_name: str,
    *,
    depth: int = 0,
) -> Any:
    """把子模式编译为 Python 注解（标量严格类型 / 可空联合 / 数组元素面）。

    Args:
        sub_schema: 属性或数组元素子模式。
        prop_name: 属性名（错误文本定位面）。
        tool_name: 工具名（错误文本定位面）。
        depth: 数组嵌套层数（0 = 属性顶层）。

    Returns:
        Python 类型注解；数组按 ``items`` 递归编译元素注解与元素级约束。

    Raises:
        BusinessException: 嵌套数组（深度 ≥ 2）的元素级 ``enum`` / ``const``
            未支持——逐元素枚举校验器只挂在直接 ``items`` 层。
    """
    base_type, nullable = _scalar_type(sub_schema, prop_name, tool_name)
    annotation = base_type
    if base_type is _ARRAY_ANNOTATION:
        items = sub_schema.get("items")
        item_schema = _sub_schema_mapping(items, prop_name, tool_name)
        _validate_property_keywords(item_schema, prop_name, tool_name)
        nested_enum = item_schema.get("enum")
        if depth >= 1 and (
            "const" in item_schema
            or (isinstance(nested_enum, list) and nested_enum)
        ):
            raise _extension_error(
                tool_name,
                f"参数 {prop_name} 的嵌套数组 enum 未支持（深度 {depth + 1}）",
            )
        item_annotation = _annotation_for_schema(
            item_schema, prop_name, tool_name, depth=depth + 1
        )
        item_base_type, _ = _scalar_type(item_schema, prop_name, tool_name)
        item_constraints = _field_constraints(item_schema, item_base_type)
        item_constraints.pop("description", None)
        if item_constraints:
            item_annotation = Annotated[item_annotation, Field(**item_constraints)]
        annotation = list.__class_getitem__(item_annotation)
    if nullable:
        annotation = annotation | None
    return annotation


def _integer_constraint(value: Any) -> int | None:
    """把整数型长度 / 条目约束归一为 ``int``（接受 ``2.0`` 这类整值浮点写法）。

    Args:
        value: schema 中 ``minLength`` / ``maxLength`` / ``minItems`` /
            ``maxItems`` 的原始值。

    Returns:
        整数约束值；布尔、非数值与非整值浮点返回 ``None``（视作未声明）。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _field_constraints(
    sub_schema: Mapping[str, Any],
    base_type: Any,
) -> dict[str, Any]:
    """提取属性子模式的校验约束（长度 / 数值范围 / 正则 / 数组长度）。

    约束归属按解析后的基类型判定，不做 ``type`` 字符串直比——``number``
    与 ``integer`` 共用数值范围。

    Args:
        sub_schema: 属性或数组元素子模式。
        base_type: 已解析的基类型。

    Returns:
        ``Field`` 关键字参数字典。
    """
    constraints: dict[str, Any] = {}
    description = sub_schema.get("description")
    if isinstance(description, str) and description:
        constraints["description"] = description
    if base_type is StrictInt or base_type is _NUMBER_ANNOTATION:
        minimum = sub_schema.get("minimum")
        maximum = sub_schema.get("maximum")
        if isinstance(minimum, (int, float)) and not isinstance(minimum, bool):
            constraints["ge"] = minimum
        if isinstance(maximum, (int, float)) and not isinstance(maximum, bool):
            constraints["le"] = maximum
    elif base_type is StrictStr:
        pattern = sub_schema.get("pattern")
        if isinstance(pattern, str):
            constraints["pattern"] = pattern
        min_length = _integer_constraint(sub_schema.get("minLength"))
        max_length = _integer_constraint(sub_schema.get("maxLength"))
        if min_length is not None:
            constraints["min_length"] = min_length
        if max_length is not None:
            constraints["max_length"] = max_length
    elif base_type is _ARRAY_ANNOTATION:
        min_items = _integer_constraint(sub_schema.get("minItems"))
        max_items = _integer_constraint(sub_schema.get("maxItems"))
        if min_items is not None:
            constraints["min_length"] = min_items
        if max_items is not None:
            constraints["max_length"] = max_items
    return constraints


def _make_enum_validator(
    allowed: list[Any], is_required: bool
) -> Callable[[Any, Any], Any]:
    """构造类型严格的 enum 成员匹配校验器（after 模式）。

    成员匹配要求 Python 类型完全一致（``True`` 与 ``1`` 互不匹配）。
    非必填字段的 ``None`` 是「未提供」的物化值，旁路成员匹配；必填字段
    的 ``None`` 是否合法由基类型与成员集合共同裁决。

    Args:
        allowed: enum 允许值。
        is_required: 字段是否必填（显式传入，避免闭包捕获循环变量）。

    Returns:
        pydantic after-validator 函数。
    """
    members = tuple(allowed)

    def _validate_enum(cls: Any, value: Any) -> Any:
        """校验取值命中 enum 成员。"""
        if value is None and not is_required:
            return value
        if any(type(value) is type(member) and value == member for member in members):
            return value
        raise ValueError(f"不在 enum 允许值内: {list(members)}")

    return _validate_enum


def _make_items_enum_validator(allowed: list[Any]) -> Callable[[Any, Any], Any]:
    """构造数组元素级 enum 校验器（after 模式逐元素匹配）。

    Args:
        allowed: 元素 enum 允许值。

    Returns:
        pydantic after-validator 函数。
    """
    members = tuple(allowed)

    def _validate_items(cls: Any, value: Any) -> Any:
        """逐个校验数组元素命中 enum 成员。"""
        if value is None:
            return value
        for element in value:
            if not any(
                type(element) is type(member) and element == member
                for member in members
            ):
                raise ValueError(f"元素不在 enum 允许值内: {element!r}")
        return value

    return _validate_items


def _compile_property_field(
    sub_schema: Mapping[str, Any],
    prop_name: str,
    is_required: bool,
    tool_name: str,
) -> tuple[Any, Any, list[tuple[str, Any]]]:
    """编译单个属性的字段定义与 enum 校验器。

    Args:
        sub_schema: 已归一的属性子模式。
        prop_name: 属性名。
        is_required: 属性是否在 ``required`` 中。
        tool_name: 工具名（错误文本定位面）。

    Returns:
        ``(注解, Field 定义, [(校验器名, 校验器)])``。
    """
    _validate_property_keywords(sub_schema, prop_name, tool_name)
    _reject_inverted_ranges(sub_schema, prop_name, tool_name)
    base_type, nullable = _scalar_type(sub_schema, prop_name, tool_name)
    annotation = _annotation_for_schema(sub_schema, prop_name, tool_name)
    constraints = _field_constraints(sub_schema, base_type)
    field_validators: list[tuple[str, Any]] = []
    enum_values = sub_schema.get("enum")
    if isinstance(enum_values, list) and enum_values:
        field_validators.append(
            (
                f"_enum_{prop_name}",
                field_validator(prop_name, mode="after")(
                    _make_enum_validator(list(enum_values), is_required)
                ),
            )
        )
    if base_type is _ARRAY_ANNOTATION:
        items = sub_schema.get("items")
        if isinstance(items, Mapping):
            item_enum = items.get("enum")
            if isinstance(item_enum, list) and item_enum:
                field_validators.append(
                    (
                        f"_items_enum_{prop_name}",
                        field_validator(prop_name, mode="after")(
                            _make_items_enum_validator(list(item_enum))
                        ),
                    )
                )
    if not is_required and not nullable:
        annotation = annotation | None
    if is_required:
        field_info = Field(..., validate_default=True, **constraints)
    else:
        field_info = Field(
            default=sub_schema.get("default"),
            validate_default=True,
            **constraints,
        )
    return annotation, field_info, field_validators


def _reject_inverted_ranges(
    sub_schema: Mapping[str, Any], prop_name: str, tool_name: str
) -> None:
    """静态拒绝倒置范围（装配期 schema 自相矛盾）。

    Args:
        sub_schema: 属性子模式（含 ``items`` 时递归）。
        prop_name: 属性名（错误文本定位面）。
        tool_name: 工具名（错误文本定位面）。

    Raises:
        BusinessException: ``minimum > maximum`` / ``minLength > maxLength`` /
            ``minItems > maxItems``。
    """
    for lower_key, upper_key in (
        ("minimum", "maximum"),
        ("minLength", "maxLength"),
        ("minItems", "maxItems"),
    ):
        lower = sub_schema.get(lower_key)
        upper = sub_schema.get(upper_key)
        if (
            isinstance(lower, (int, float))
            and not isinstance(lower, bool)
            and isinstance(upper, (int, float))
            and not isinstance(upper, bool)
            and lower > upper
        ):
            raise _extension_error(
                tool_name,
                f"参数 {prop_name} 的 schema 约束倒置: "
                f"{lower_key}={lower} > {upper_key}={upper}",
            )
    items = sub_schema.get("items")
    if isinstance(items, Mapping):
        _reject_inverted_ranges(items, prop_name, tool_name)


def _is_member_failure(
    error: Mapping[str, Any], prop_name: str, *, as_array: bool
) -> bool:
    """判断单条校验错误是否归因于本字段的成员，而非数组级长度约束。

    Args:
        error: pydantic 校验错误条目。
        prop_name: 属性名。
        as_array: True = 单元数组探针，排除数组级长度错误。

    Returns:
        是否为本字段成员级失败。
    """
    loc = error.get("loc") or ()
    if not loc or loc[0] != prop_name:
        return False
    return not (
        as_array
        and len(loc) == 1
        and error.get("type") in {"too_short", "too_long"}
    )


def _verify_enum_members(
    args_model: type[BaseModel],
    prop_name: str,
    members: list[Any],
    sub_schema: Mapping[str, Any],
    tool_name: str,
    *,
    as_array: bool,
) -> None:
    """逐成员隔离校验 enum；全部成员都不满足本字段约束即装配期拒绝。

    每个成员单独构造最小 payload 并只统计本字段的错误——不拼其余属性的
    探针值，错误归因不随属性顺序漂移。重叠 ``type`` 与值约束（含数组
    元素级）由此一次性裁决。数组级长度约束（``minItems`` / ``maxItems``）
    不是成员失败，单元数组探针必须排除它们，否则合法成员会被长度阈值误判。

    Args:
        args_model: 已编译的参数校验 Model Class。
        prop_name: 枚举属性名。
        members: 枚举成员（数组元素级时为元素允许值）。
        sub_schema: 参与约束的 schema 节点（属性或 ``items``）。
        tool_name: 工具名（错误文本定位面）。
        as_array: True = 以单元数组 ``[member]`` 校验元素级 enum。

    Raises:
        BusinessException: 全部成员校验都在本字段产生错误。
    """
    all_failed = True
    for member in members:
        payload_value = [member] if as_array else member
        try:
            args_model.model_validate({prop_name: payload_value})
        except ValidationError as exc:
            own_error = any(
                _is_member_failure(error, prop_name, as_array=as_array)
                for error in exc.errors()
            )
            if not own_error:
                all_failed = False
        else:
            all_failed = False
    if all_failed:
        labels = _schema_key_labels(sub_schema)
        raise _extension_error(
            tool_name,
            f"参数 {prop_name} 的 enum 成员均不满足 {labels} 约束: {members}",
        )


def _verify_defaults(
    args_model: type[BaseModel],
    properties: Mapping[str, Mapping[str, Any]],
    tool_name: str,
) -> None:
    """空参校验一次，拒绝不满足自身约束的 ``default``。

    必填字段的缺失错误（``missing``）不代表默认值问题；其余错误说明某个
    省略参数的物化默认值无法通过类型 / 值约束（LLM 省略该参数时会在
    运行期失败），装配期即拒绝并定位到具体字段。

    Args:
        args_model: 已编译的参数校验 Model Class。
        properties: 归一后的属性子模式（错误文本取 JSON Schema 键名）。
        tool_name: 工具名（错误文本定位面）。

    Raises:
        BusinessException: 空参校验出现非 ``missing`` 错误。
    """
    try:
        args_model.model_validate({})
    except ValidationError as exc:
        failures = [error for error in exc.errors() if error["type"] != "missing"]
        if not failures:
            return
        first = failures[0]
        loc = first["loc"]
        prop_name = str(loc[0]) if loc else ""
        sub_schema = properties.get(prop_name, {})
        labels = _schema_key_labels(sub_schema)
        raise _extension_error(
            tool_name,
            f"参数 {prop_name} 的 default={sub_schema.get('default')!r} "
            f"不满足 {labels} 约束: {first['msg']}",
        ) from exc


def _verify_args_model(
    args_model: type[BaseModel],
    properties: Mapping[str, Mapping[str, Any]],
    tool_name: str,
) -> None:
    """对编译结果做单属性单成员的隔离自检（装配期矛盾 schema 受控失败）。

    Args:
        args_model: 已编译的参数校验 Model Class。
        properties: 归一后的属性子模式（``const`` 已变为单成员 enum）。
        tool_name: 工具名（错误文本定位面）。

    Raises:
        BusinessException: 某属性 enum（含数组元素级）的全部成员都不满足
            约束；或某属性的 ``default`` 不满足自身约束。
    """
    for prop_name, sub_schema in properties.items():
        enum_values = sub_schema.get("enum")
        if isinstance(enum_values, list) and enum_values:
            _verify_enum_members(
                args_model,
                prop_name,
                list(enum_values),
                sub_schema,
                tool_name,
                as_array=False,
            )
        items = sub_schema.get("items")
        if isinstance(items, Mapping):
            item_enum = items.get("enum")
            if isinstance(item_enum, list) and item_enum:
                _verify_enum_members(
                    args_model,
                    prop_name,
                    list(item_enum),
                    items,
                    tool_name,
                    as_array=True,
                )
    _verify_defaults(args_model, properties, tool_name)


def _reject_undeclared_required(schema: JsonSchema, tool_name: str) -> None:
    """拒绝 ``required`` 引用未声明属性的 schema（元 schema 不检查该语义）。

    Args:
        schema: 工具参数 JSON Schema。
        tool_name: 工具名（错误文本定位面）。

    Raises:
        BusinessException: ``required`` 含 ``properties`` 未声明的属性名。
    """
    missing = set(schema.required) - set(schema.properties)
    if missing:
        raise _extension_error(
            tool_name,
            f"参数 schema required 引用未声明属性: {sorted(missing)}",
        )


def _reject_empty_enums(
    sub_schema: Mapping[str, Any], prop_name: str, tool_name: str
) -> None:
    """拒绝空 ``enum`` 列表（含 ``items`` 递归；空列表会让约束全部失效）。

    Args:
        sub_schema: 属性子模式。
        prop_name: 属性名（错误文本定位面）。
        tool_name: 工具名（错误文本定位面）。

    Raises:
        BusinessException: ``enum`` 为空列表。
    """
    enum_values = sub_schema.get("enum")
    if isinstance(enum_values, list) and not enum_values:
        raise _extension_error(tool_name, f"参数 {prop_name} 的 enum 为空")
    items = sub_schema.get("items")
    if isinstance(items, Mapping):
        _reject_empty_enums(items, prop_name, tool_name)


def _build_args_model(schema: JsonSchema, *, tool_name: str) -> type[BaseModel]:
    """把工具 ``parameters`` JSON Schema 编译为参数校验 Model Class。

    Args:
        schema: 工具参数 JSON Schema。
        tool_name: 工具名（装配期 schema 自检的错误文本定位面）。

    Returns:
        动态 pydantic Model Class（registry 执行前经 ``model_validate``
        校验并物化默认值）。

    Raises:
        BusinessException: 参数 schema 未通过元 schema 校验（非法长度 / 非法
            类型数组 / enum 非列表 / properties 子值非 schema / items 元组
            形态等）；``required`` 引用未声明属性；``enum`` 为空列表；缺省
            ``type`` 却声明约束 / 含未支持断言关键字 / ``type`` 数组形态
            非法；参数 schema 无法编译（非法正则 / 负长度 / 超大长度 /
            属性名遮蔽 BaseModel 属性 / 键名冲突等）；或编译结果存在
            ``enum`` 全成员不满足 / ``default`` 不满足自身约束的矛盾。
            全部失败均在装配期隔离，不阻塞启动。
    """
    extra: Literal["allow", "forbid"] = (
        "forbid" if schema.additional_properties is False else "allow"
    )
    # 属性名遮蔽 BaseModel 属性时 create_model 只发 UserWarning 并照常注册，
    # 运行期访问被遮蔽属性语义不定——把警告升级为异常，与编译失败同路隔离。
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        # 元 schema 只裁决结构合法性；format_checker=None 关闭 Python re 对
        # pattern 的预校验——正则方言的裁决权只归 pydantic-core（Rust）。
        try:
            Draft202012Validator.check_schema(
                schema.model_dump(exclude_none=True, by_alias=True),
                format_checker=None,
            )
        except JsonSchemaError as exc:
            raise _extension_error(
                tool_name, f"参数 schema 非法: {str(exc.message)[:160]}"
            ) from exc
        _reject_undeclared_required(schema, tool_name)
        for enum_prop_name, prop_raw_schema in schema.properties.items():
            prop_schema = _sub_schema_mapping(
                prop_raw_schema, enum_prop_name, tool_name
            )
            _reject_empty_enums(prop_schema, enum_prop_name, tool_name)
        properties: dict[str, Mapping[str, Any]] = {}
        field_definitions: dict[str, Any] = {}
        validators: dict[str, Any] = {}
        required = set(schema.required)
        for prop_name, raw_schema in schema.properties.items():
            raw_prop_schema = _sub_schema_mapping(raw_schema, prop_name, tool_name)
            sub_schema = _normalize_schema_keys(raw_prop_schema, prop_name, tool_name)
            properties[prop_name] = sub_schema
            annotation, field_info, field_validators = _compile_property_field(
                sub_schema, prop_name, prop_name in required, tool_name
            )
            field_definitions[prop_name] = (annotation, field_info)
            validators.update(field_validators)
        try:
            args_model: type[BaseModel] = create_model(
                "ExtensionToolArgsModel",
                __config__=ConfigDict(extra=extra),
                __validators__=validators,
                **field_definitions,
            )
        except (SchemaError, PydanticUserError, ValueError, TypeError) as exc:
            raise _extension_error(
                tool_name,
                f"参数 schema 无法编译: {type(exc).__name__}: {str(exc)[:160]}",
            ) from exc
        except UserWarning as exc:
            raise _extension_error(
                tool_name, f"参数 schema 属性名遮蔽 BaseModel 属性: {exc}"
            ) from exc
    dropped = set(field_definitions) - set(args_model.model_fields)
    if dropped:
        raise _extension_error(
            tool_name,
            "参数 schema 属性名与 pydantic 保留名冲突，无法编译: "
            f"{sorted(dropped)}",
        )
    _verify_args_model(args_model, properties, tool_name)
    return args_model


def _declared_placeholders(template: str) -> set[str]:
    """提取模板中的参数占位名集合。

    Args:
        template: URL / header 值模板。

    Returns:
        占位参数名集合。
    """
    return {match.group(1) for match in _ARG_PLACEHOLDER_RE.finditer(template)}


def _ensure_declared(
    template: str, declared: set[str], tool_name: str, label: str
) -> None:
    """校验模板中的参数占位均已声明（装配期 fail loud）。

    Args:
        template: URL / header 值模板。
        declared: 工具参数 schema 已声明的属性名集合。
        tool_name: 工具名（错误文本定位面）。
        label: 模板来源标签（``url`` / ``请求头 X``）。

    Raises:
        BusinessException: 模板引用了未声明的参数占位。
    """
    for placeholder in _declared_placeholders(template):
        if placeholder not in declared:
            raise _extension_error(
                tool_name, f"{label} 引用了未声明的参数占位 {{{placeholder}}}"
            )


def _resolve_env_headers(headers: Mapping[str, str], tool_name: str) -> dict[str, str]:
    """构造期解析 header 值中的 ``{env:VAR}`` 占位。

    Args:
        headers: 配置声明的请求头映射。
        tool_name: 工具名（错误文本定位面）。

    Returns:
        环境变量已解析的请求头映射。

    Raises:
        BusinessException: 环境变量缺失 / 占位语法非法 / 解析值含换行。
    """
    resolved: dict[str, str] = {}
    for header_name, header_value in headers.items():
        resolved[header_name] = _resolve_env_value(header_value, tool_name, header_name)
    return resolved


def _resolve_env_value(header_value: str, tool_name: str, header_name: str) -> str:
    """解析单个 header 值中的环境变量占位。

    Args:
        header_value: header 原始值。
        tool_name: 工具名（错误文本定位面）。
        header_name: header 名称（错误文本定位面）。

    Returns:
        解析后的 header 值。

    Raises:
        BusinessException: 环境变量缺失 / 占位语法非法 / 解析值含换行。
    """

    def _replace(match: re.Match[str]) -> str:
        """替换单个环境变量占位。"""
        variable = match.group(1)
        env_value = os.environ.get(variable, "")
        if not env_value:
            raise _extension_error(
                tool_name,
                f"请求头 {header_name} 引用的环境变量 {variable} 未设置",
            )
        return env_value

    resolved = _ENV_PLACEHOLDER_RE.sub(_replace, header_value)
    if "{env:" in resolved:
        raise _extension_error(
            tool_name, f"请求头 {header_name} 的 {{env:}} 占位语法非法"
        )
    if "\r" in resolved or "\n" in resolved:
        raise _extension_error(tool_name, f"请求头 {header_name} 含换行")
    return resolved


def _render_placeholders(
    template: str,
    args: Mapping[str, Any],
    tool_name: str,
    label: str,
    *,
    url_encode: bool,
) -> str:
    """执行期替换参数占位（URL 值编码 / header 值禁换行）。

    Args:
        template: URL / header 值模板。
        args: 调用参数（registry 校验物化后）。
        tool_name: 工具名（错误文本定位面）。
        label: 模板来源标签。
        url_encode: True = 替换值做 URL 编码（URL 路径面）。

    Returns:
        替换后的字符串。

    Raises:
        BusinessException: 占位参数缺少调用值 / header 替换值含换行。
    """

    def _replace(match: re.Match[str]) -> str:
        """替换单个参数占位。"""
        parameter = match.group(1)
        if parameter not in args:
            raise _extension_runtime_error(
                tool_name,
                ToolErrorCode.EXTENSION_PLACEHOLDER_MISSING,
                f"{label} 占位参数 {{{parameter}}} 缺少调用值",
            )
        raw_value = args[parameter]
        if isinstance(raw_value, str):
            text = raw_value
        elif isinstance(raw_value, (dict, list)):
            text = json.dumps(raw_value, ensure_ascii=False, separators=(",", ":"))
        else:
            text = str(raw_value)
        if url_encode:
            return quote(text, safe="")
        if "\r" in text or "\n" in text:
            raise _extension_runtime_error(
                tool_name,
                ToolErrorCode.EXTENSION_PLACEHOLDER_INVALID,
                f"{label} 占位参数 {{{parameter}}} 含换行",
            )
        return text

    return _ARG_PLACEHOLDER_RE.sub(_replace, template)


def _truncate_snippet(body: bytes) -> str:
    """截断响应体为错误文本片段（不含响应头）。

    Args:
        body: 响应体原始字节。

    Returns:
        去空白并截断后的文本片段。
    """
    text = body[:_ERROR_SNIPPET_MAX_BYTES].decode("utf-8", errors="replace").strip()
    return text[:_ERROR_SNIPPET_MAX_CHARS]


def _extract_result(payload: Any, result_path: str, tool_name: str) -> Any:
    """按点路径从响应 JSON 提取结果。

    Args:
        payload: 已解析的响应 JSON。
        result_path: 点路径（空 = 整个文档）。
        tool_name: 工具名（错误文本定位面）。

    Returns:
        提取到的 JSON 值。

    Raises:
        BusinessException: 路径未命中。
    """
    if not result_path:
        return payload
    current: Any = payload
    for segment in result_path.split("."):
        if not isinstance(current, Mapping) or segment not in current:
            raise _extension_runtime_error(
                tool_name,
                ToolErrorCode.EXTENSION_RESULT_PATH_MISSING,
                f"result_path 未命中: {result_path}",
            )
        current = current[segment]
    return current


async def _execute_http_call(
    *,
    tool_name: str,
    target: HttpToolTargetModel,
    resolved_headers: Mapping[str, str],
    url_placeholder_names: set[str],
    args: dict[str, Any],
    http_client_factory: HttpClientFactory,
    clock: ToolClock,
) -> dict[str, Any]:
    """执行一次外部 HTTP 工具调用（失败恒转受控业务异常）。

    Args:
        tool_name: 工具名。
        target: HTTP 目标端点。
        resolved_headers: 环境变量已解析的请求头。
        url_placeholder_names: URL 占位引用的参数名（GET 查询面排除项）。
        args: 调用参数。
        http_client_factory: 共享 HTTP 客户端工厂。
        clock: 时钟注入面（结果时间戳）。

    Returns:
        成功结果 dict（``text`` 为提取后的文本；另含状态码与时间戳）。

    Raises:
        BusinessException: 传输失败 / 超时 / 非 2xx / 响应超限 / 非 JSON /
            result_path 未命中 / 占位值含换行。
    """
    payload = {key: value for key, value in args.items() if value is not None}
    url = _render_placeholders(
        target.url, payload, tool_name, "url", url_encode=True
    )
    headers = {
        header_name: _render_placeholders(
            header_value,
            payload,
            tool_name,
            f"请求头 {header_name}",
            url_encode=False,
        )
        for header_name, header_value in resolved_headers.items()
    }
    timeout = httpx.Timeout(target.timeout_ms / 1000)
    body = bytearray()
    try:
        client = http_client_factory()
        request_kwargs: dict[str, Any] = {
            "headers": headers,
            "timeout": timeout,
            "follow_redirects": False,
        }
        if target.method == "GET":
            query = {
                key: value
                for key, value in payload.items()
                if key not in url_placeholder_names
            }
            request_kwargs["params"] = query or None
        else:
            request_kwargs["json"] = payload
        async with client.stream(target.method, url, **request_kwargs) as response:
            status_code = response.status_code
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if not 200 <= status_code < 300:
                    if len(body) >= _ERROR_SNIPPET_MAX_BYTES:
                        break
                elif len(body) > target.response_max_bytes:
                    await response.aclose()
                    raise _extension_runtime_error(
                        tool_name,
                        ToolErrorCode.EXTENSION_RESPONSE_TOO_LARGE,
                        f"响应体超过 {target.response_max_bytes} 字节上限",
                    )
    except httpx.TimeoutException as exc:
        raise _extension_runtime_error(
            tool_name,
            ToolErrorCode.EXTENSION_TIMEOUT,
            f"请求超时（{target.timeout_ms}ms）",
        ) from exc
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
        raise _extension_runtime_error(
            tool_name,
            ToolErrorCode.EXTENSION_TRANSPORT_ERROR,
            f"请求失败: {type(exc).__name__}",
        ) from exc

    body_bytes = bytes(body)
    if not 200 <= status_code < 300:
        snippet = _truncate_snippet(body_bytes)
        suffix = f": {snippet}" if snippet else ""
        raise _extension_runtime_error(
            tool_name,
            ToolErrorCode.EXTENSION_HTTP_STATUS,
            f"返回非成功状态 {status_code}{suffix}",
        )
    try:
        decoded = json.loads(body_bytes)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise _extension_runtime_error(
            tool_name, ToolErrorCode.EXTENSION_INVALID_JSON, "响应不是合法 JSON"
        ) from exc
    extracted = _extract_result(decoded, target.result_path, tool_name)
    if isinstance(extracted, str):
        text = extracted
    else:
        text = json.dumps(extracted, ensure_ascii=False, separators=(",", ":"))
    return {
        "text": text,
        "status_code": status_code,
        "fetched_at_ms": clock(),
    }


def build_extension_tool(
    spec: ExtensionTool,
    target: HttpToolTargetModel,
    *,
    http_client_factory: HttpClientFactory,
    clock: ToolClock | None = None,
) -> tuple[ToolSpecModel, ToolExecutor]:
    """构建外部 HTTP 工具（规格 + 执行器——registry.register 装配面）。

    Args:
        spec: 外部工具声明（name / description / parameters）。
        target: HTTP 目标端点（构造期解析 ``{env:}`` 占位）。
        http_client_factory: 共享 HTTP 客户端工厂（执行期调用）。
        clock: 时钟注入面（None = core.now_ms）。

    Returns:
        ``(spec, executor)`` 二元组（经 registry 注册）。

    Raises:
        BusinessException: 占位未声明 / 环境变量缺失 / header 换行 /
            参数 schema 非法或自相矛盾（类型形态、缺省类型的约束声明、
            未支持关键字、``enum`` 全成员不满足、``default`` 不满足约束等）。
    """
    declared = set(spec.parameters.properties)
    _ensure_declared(target.url, declared, spec.name, "url")
    for header_name, header_value in target.headers.items():
        _ensure_declared(header_value, declared, spec.name, f"请求头 {header_name}")
    resolved_headers = _resolve_env_headers(target.headers, spec.name)
    args_model = _build_args_model(spec.parameters, tool_name=spec.name)
    tool_spec = ToolSpecModel(
        name=spec.name,
        description=spec.description,
        args_schema=ToolParametersSchema.model_validate(
            spec.parameters.model_dump(exclude_none=True, by_alias=True)
        ),
        args_model=args_model,
    )
    url_placeholder_names = _declared_placeholders(target.url)
    resolved_clock: ToolClock = clock if clock is not None else now_ms

    async def _execute(args: dict[str, Any]) -> dict[str, Any]:
        """执行器闭包（委托 HTTP 调用；失败经 registry 归一）。"""
        return await _execute_http_call(
            tool_name=spec.name,
            target=target,
            resolved_headers=resolved_headers,
            url_placeholder_names=url_placeholder_names,
            args=args,
            http_client_factory=http_client_factory,
            clock=resolved_clock,
        )

    return tool_spec, _execute
