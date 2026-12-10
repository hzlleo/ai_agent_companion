"""环境变量名字段（``EnvVarName``）——「变量名」字段的单一声明点与遍历面。

若干分节字段（``SERVER_ADMIN_TOKEN_ENV`` / ``TELEGRAM_BOT_TOKEN_ENV`` /
``QQ_ACCESS_TOKEN_ENV`` / ``QQ_WEBHOOK_TOKEN_ENV`` / ``WECOM_SECRET_ENV`` /
``TOOLS_SANDBOX_TOKEN_ENV`` / ``TOOLS_BROWSER_SIDECAR_TOKEN_ENV``）持有的是
**密钥所在环境变量的名字**而非密钥本值——密钥永不落配置树，配置只间接引用。
名字留空（纯空白、含不可见字符、以 ``#`` 开头）不是「关闭」而是配置不完整：聚合器
``Settings`` 在构造期统一拒绝（见 ``Settings._require_env_names``）；模板
生成器照常下发声明默认值；配置向导按普通必填字段询问。

本模块只承载标记类型与遍历辅助。pydantic 忽略它不认识的注解元数据——
``Annotated[str, _EnvVarName()]`` 的标记实例原样落入 ``FieldInfo.metadata``，
不改变校验行为；三个消费面（聚合校验 / 模板生成器 / 配置向导）经本模块读取
同一声明，不再按键名的拼写猜测该字段是不是密钥。

依赖方向：``models`` → 本模块（单向）；聚合器根类 ``Settings`` 在
``required_env_name_defaults`` 函数体内导入——两模块顶层互相导入会形成
循环，函数体内导入是唯一的破环点。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from pydantic import BaseModel
from pydantic.fields import FieldInfo

__all__ = [
    "EnvVarName",
    "OptionalEnvVarName",
    "declared_env_name_keys",
    "env_key_of",
    "find_blank_env_names",
    "is_blank_env_name",
    "is_env_name_field",
    "iter_env_name_fields",
    "required_env_name_defaults",
]


class _EnvVarName:
    """``EnvVarName`` 注解的标记类（pydantic 不解释——仅落入 metadata 供读取）。"""


EnvVarName = Annotated[str, _EnvVarName()]
"""环境变量名字段的注解形态：语义为 ``str``，注解携带标记供遍历面识别。"""

OptionalEnvVarName = Annotated[str | None, _EnvVarName()]
"""可选的环境变量名字段：同样承载变量名，声明缺省值为空即不在拒绝面内。

标记必须写在最外层——``EnvVarName | None`` 展开后 pydantic 不保留内层注解
的标记（``FieldInfo.metadata`` 为空），可选形态因此单独声明。
"""


def _is_env_name(field_info: FieldInfo) -> bool:
    """判断字段注解是否携带环境变量名字标记。

    Args:
        field_info: pydantic ``FieldInfo``。

    Returns:
        携带 ``_EnvVarName`` 标记返回 ``True``。
    """
    return any(isinstance(meta, _EnvVarName) for meta in field_info.metadata)


def is_env_name_field(model_cls: type[BaseModel], field_name: str) -> bool:
    """判断类的指定字段是否为环境变量名字段。

    Args:
        model_cls: pydantic 模型类。
        field_name: 字段名。

    Returns:
        字段存在且注解携带标记返回 ``True``；字段不存在返回 ``False``。
    """
    field_info = model_cls.model_fields.get(field_name)
    return field_info is not None and _is_env_name(field_info)


def env_key_of(model_cls: type[BaseModel], field_name: str) -> str:
    """推导字段对应的 env 键（``env_prefix`` + 字段名大写）。

    与 pydantic-settings 的默认拼接规则一致。本规则覆盖的名字字段均未声明
    ``validation_alias``；若未来某个名字字段声明了别名，实际生效的 env 键
    会来自别名集合，需要另行处理（参照模板生成器 ``_get_env_var_name`` 的
    别名逻辑），本函数不做该展开。

    Args:
        model_cls: pydantic 模型类（``env_prefix`` 取自其 ``model_config``）。
        field_name: 字段名。

    Returns:
        该字段对应的环境变量键名（大写）。
    """
    env_prefix = model_cls.model_config.get("env_prefix") or ""
    return f"{env_prefix}{field_name}".upper()


def iter_env_name_fields(model_cls: type[BaseModel]) -> Iterator[tuple[str, FieldInfo]]:
    """按声明序迭代类的环境变量名字段。

    Args:
        model_cls: pydantic 模型类。

    Yields:
        ``(字段名, FieldInfo)`` 二元组（仅名字字段）。
    """
    for field_name, field_info in model_cls.model_fields.items():
        if _is_env_name(field_info):
            yield field_name, field_info


def _iter_model_classes(model_cls: type[BaseModel]) -> Iterator[type[BaseModel]]:
    """深度优先遍历模型树（本类 + 嵌套 ``BaseModel`` 注解字段的子类）。

    Args:
        model_cls: 根模型类（聚合器）。

    Yields:
        树上的每个模型类（先根后子树，按字段声明序）。
    """
    yield model_cls
    for field_info in model_cls.model_fields.values():
        annotation = field_info.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            yield from _iter_model_classes(annotation)


def required_env_name_defaults() -> dict[str, str]:
    """聚合器全部必填名字字段的 ``env 键 → 声明默认值`` 映射。

    从 ``Settings`` 出发递归遍历模型字段树。「必填」指声明默认值 strip 后
    非空——``SEEKDB_PASSWORD_ENV``（默认 ``None``）可留空继承权威库密码，
    不在映射内。声明即覆盖：新名字字段标注 ``EnvVarName`` 后自动进入本
    映射，无需另行登记。

    Returns:
        ``{env 键: 声明默认值}`` 映射（覆盖聚合树上的全部必填名字字段）。
    """
    from packages.harness.config.models import Settings

    required: dict[str, str] = {}
    for model_cls in _iter_model_classes(Settings):
        for field_name, field_info in iter_env_name_fields(model_cls):
            default = field_info.default
            if isinstance(default, str) and default.strip():
                required[env_key_of(model_cls, field_name)] = default
    return required


def declared_env_name_keys() -> frozenset[str]:
    """聚合器全部环境变量名字段的 env 键（必填与可选都在内）。

    名字不是密钥：向导据此判定某个键不按敏感字段处理——必填与可选一视同仁
    （必填与否只决定「留空是否拒绝」，见 :func:`required_env_name_defaults`）。

    Returns:
        env 键集合（覆盖聚合树上的全部名字字段）。
    """
    from packages.harness.config.models import Settings

    return frozenset(
        env_key_of(model_cls, field_name)
        for model_cls in _iter_model_classes(Settings)
        for field_name, _field_info in iter_env_name_fields(model_cls)
    )


def _walk_model_instances(instance: BaseModel) -> Iterator[BaseModel]:
    """深度优先遍历实例树（本实例 + 全部嵌套 ``BaseModel`` 字段值的子实例）。

    Args:
        instance: 根实例（聚合器或任意子配置）。

    Yields:
        树上的每个模型实例（先根后子树，按字段声明序）。
    """
    yield instance
    for field_name, _field_info in instance.__class__.model_fields.items():
        value = getattr(instance, field_name)
        if isinstance(value, BaseModel):
            yield from _walk_model_instances(value)


def is_blank_env_name(value: object) -> bool:
    """判断名字值是否视为留空（聚合校验与向导共用的唯一判定）。

    四种形态同罪：非 ``str``；``strip()`` 后为空（纯空白与空串）；含不可见
    字符（``str.isprintable()`` 为 ``False``——零宽空格 U+200B / BOM U+FEFF /
    词连接符 U+2060 等格式字符不可见，带它们的名字在消费点查不到变量、
    解析为空 token，与留空同属一类故障）；去首尾空白后以 ``#`` 开头
    （``.env`` 里 ``#`` 引出注释——``KEY=  # note``、``KEY=#todo`` 与带引号
    的 ``KEY=" # note"`` 都是在写注释而不是在写名字，服务会把后两种读成
    名字）。

    Args:
        value: 待判定的字段值（任意类型——非字符串一律视为留空）。

    Returns:
        视为留空返回 ``True``。
    """
    if not isinstance(value, str):
        return True
    if not value.strip():
        return True
    if value.strip().startswith("#"):
        return True
    return not value.isprintable()


def find_blank_env_names(instance: BaseModel) -> list[tuple[str, str]]:
    """找出实例树上留空的必填名字字段。

    只看必填名字字段（声明默认值 strip 后非空）；字段值经
    :func:`is_blank_env_name` 判定为留空即上榜——非字符串、纯空白、空串
    与含不可见字符、以 ``#`` 开头的名字同罪。

    Args:
        instance: 聚合器或任意子配置实例。

    Returns:
        ``(env 键, 声明默认值)`` 列表（按树遍历序；无留空为空列表）。
    """
    blanks: list[tuple[str, str]] = []
    for sub_instance in _walk_model_instances(instance):
        for field_name, field_info in iter_env_name_fields(sub_instance.__class__):
            default = field_info.default
            if not (isinstance(default, str) and default.strip()):
                continue
            value = getattr(sub_instance, field_name)
            if is_blank_env_name(value):
                blanks.append((env_key_of(sub_instance.__class__, field_name), default))
    return blanks
