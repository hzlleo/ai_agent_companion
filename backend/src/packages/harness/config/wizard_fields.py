"""Setup Wizard — 字段定义与值类型判断。

提供:

    - ``EnvField``: 单个 .env 配置字段 dataclass（含 ``is_sensitive`` /
      ``is_env_name`` / ``field_type`` 三个派生判定）
    - ``_is_sensitive_key``: 判断 key 是否为敏感字段
    - ``is_sensitive_env_key``: 判断 key 是否按敏感字段处理（命中关键词且不是
      环境变量名字段——询问分类与摘要打码共用的唯一判定）
    - ``_is_bool_value``: 判断值是否为布尔型
    - ``_is_numeric_value``: 判断值是否为纯数字
    - ``parse_bool_answer``: 严格解析布尔应答（y/yes/true/n/no/false）
    - ``stringify_env_value``: 将值转换为 .env 字符串格式

敏感判定与名字字段判定分流：环境变量名字段（必填 ``*_ENV`` 与可选的
``SEEKDB_PASSWORD_ENV``——键在 ``declared_env_name_keys()`` 内，声明来自
``env_names`` 的 ``EnvVarName`` / ``OptionalEnvVarName`` 注解）承载的是密钥
所在环境变量的名字而非密钥本值，不当敏感字段隐藏，按普通文本明文询问；
重询与写盘前拒绝只针对其中的必填名字（``required_env_name_defaults()``）。

依赖 ``wizard_ui._FIELD_LABELS`` 提供字段中文标签映射。
"""

from __future__ import annotations

from dataclasses import dataclass

from packages.harness.config.env_names import declared_env_name_keys
from packages.harness.config.wizard_ui import _FIELD_LABELS

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

# 敏感字段关键词（小写匹配）
_SENSITIVE_PARTS: tuple[str, ...] = ("password", "secret", "token", "api_key")


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------


@dataclass
class EnvField:
    """单个 .env 配置字段。

    Attributes:
        key: 环境变量名（大写下划线）。
        default: 模板中的默认值（可能为空字符串）。
        comment: 模板中该字段上方的注释（用于辅助说明）。
    """

    key: str
    default: str
    comment: str = ""

    @property
    def is_sensitive(self) -> bool:
        """是否为敏感字段（密码、密钥等；环境变量名字段不是敏感字段——名字不是密钥）。"""
        return is_sensitive_env_key(self.key)

    @property
    def is_env_name(self) -> bool:
        """是否为环境变量名字段（必填或可选——询问面据此按名字语义分流）。"""
        return self.key in declared_env_name_keys()

    @property
    def field_type(self) -> str:
        """推断字段类型: password / boolean / number / text。"""
        if self.is_env_name:
            return "text"
        if self.is_sensitive:
            return "password"
        if _is_bool_value(self.default):
            return "boolean"
        if _is_numeric_value(self.default):
            return "number"
        return "text"

    @property
    def label(self) -> str:
        """字段的中文标签（用于 UI 展示）。"""
        return _FIELD_LABELS.get(self.key, self.key)


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------


def _is_sensitive_key(key: str) -> bool:
    """判断 key 是否为敏感字段。

    Args:
        key: 环境变量名。

    Returns:
        命中敏感关键词（password/secret/token/api_key，小写匹配）返回 True。
    """
    normalized = key.lower()
    return any(part in normalized for part in _SENSITIVE_PARTS)


def is_sensitive_env_key(key: str) -> bool:
    """判断 key 是否按敏感字段处理（询问分类与摘要打码共用的唯一判定）。

    命中敏感关键词且不是环境变量名字段——名字字段承载的是密钥所在环境
    变量的名字而非密钥本值，按键名拼写命中关键词也不当敏感字段处理；必填
    与可选的名字字段一视同仁（都不是密钥）。

    Args:
        key: 环境变量名。

    Returns:
        需要按敏感字段处理（隐藏输入 / 摘要打码）返回 True。
    """
    return _is_sensitive_key(key) and key not in declared_env_name_keys()


def _is_bool_value(value: str) -> bool:
    """判断值是否为布尔型（"true"/"false"，大小写不敏感）。

    Args:
        value: 模板默认值字符串。

    Returns:
        布尔字面量返回 True。
    """
    return value.lower() in ("true", "false")


def _is_numeric_value(value: str) -> bool:
    """判断值是否为纯数字（含负数）。

    Args:
        value: 模板默认值字符串。

    Returns:
        纯数字返回 True（空串返回 False）。
    """
    if not value:
        return False
    return value.lstrip("-").isdigit()


def parse_bool_answer(value: str) -> bool | None:
    """严格解析布尔应答字面量（大小写不敏感）。

    合法字面量：``y`` / ``yes`` / ``true`` → True；``n`` / ``no`` /
    ``false`` → False。交互提示与注入式应答共用本判定，非法输入不
    默认可 / 默认否——由调用方按「重新提示」或「按未提供处理」。

    Args:
        value: 用户输入 / 注入应答的原始字符串（前后空白容忍）。

    Returns:
        解析出的布尔值；无效应答（含空串）返回 ``None``。
    """
    normalized = value.strip().lower()
    if normalized in ("y", "yes", "true"):
        return True
    if normalized in ("n", "no", "false"):
        return False
    return None


def stringify_env_value(value: str | int | bool | float) -> str:
    """将值转换为 .env 字符串格式。

    布尔值转为 ``"true"``/``"false"``（小写），其他类型使用 ``str()``。

    Args:
        value: 原始值（可能来自 JSON body 的 int/bool/string）。

    Returns:
        .env 兼容的字符串值。
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)
