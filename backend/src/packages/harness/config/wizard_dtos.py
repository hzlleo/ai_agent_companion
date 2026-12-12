"""Setup Wizard Schema（Pydantic v2）——配置向导的结构化表单契约。

- ``SetupField``           —— 单个 .env 配置字段（表单渲染单元）
- ``SetupStep``            —— 配置向导步骤（一组逻辑相关的字段）
- ``SetupConfigFileEntry`` —— 配置文件模板/输出路径映射
- ``SetupSchema``          —— 向导全量表单 schema（steps + config_files）
- ``ConfigFilePlan``       —— 三件套写入计划（先计划后写盘）
"""

from __future__ import annotations

from pydantic import BaseModel, Field

__all__ = [
    "SetupField",
    "SetupStep",
    "SetupConfigFileEntry",
    "SetupSchema",
    "ConfigFilePlan",
]


class SetupField(BaseModel):
    """单个 .env 配置字段（表单渲染单元）。

    Attributes:
        key: 环境变量名（大写下划线，如 ``DATABASE_HOST``）。
        label: 字段中文标签（UI 展示用，缺失时回退到 key）。
        type: 字段类型——``password`` / ``boolean`` / ``number`` / ``text``。
        default: 模板默认值（始终为字符串，可能为空字符串）。
    """

    key: str
    label: str
    type: str
    default: str = ""


class SetupStep(BaseModel):
    """配置向导步骤（一组逻辑相关的 .env 字段）。

    Attributes:
        name: 步骤名称（如 ``"数据库配置"``）。
        fields: 该步骤下的字段列表。
    """

    name: str
    fields: list[SetupField] = Field(default_factory=list)


class SetupConfigFileEntry(BaseModel):
    """单个配置文件的模板/输出路径映射。

    Attributes:
        template: 模板文件名（如 ``.env.example``）。
        output: 输出文件名（如 ``.env``）。
    """

    template: str
    output: str


class SetupSchema(BaseModel):
    """向导全量表单 schema——基于 .example 文件动态生成的配置表单结构。

    Attributes:
        steps: 配置向导步骤列表（按展示顺序）。
        config_files: 三类配置文件的模板/输出路径映射
            （``env`` / ``config`` / ``extensions``）。
    """

    steps: list[SetupStep] = Field(default_factory=list)
    config_files: dict[str, SetupConfigFileEntry] = Field(default_factory=dict)


class ConfigFilePlan(BaseModel):
    """三件套写入计划（先计划后写盘——写盘动作只看本计划的放行标记）。

    配置向导的 ``plan_config_files`` 渲染三个文件内容并在计划步裁决两个
    管理面文件的覆写放行；``apply_config_files`` 只按本计划落盘——「是否
    写」的决定只发生在计划步，「写」只发生在应用步。

    Attributes:
        env_content: ``.env`` 渲染内容（应用步无条件写入——既有合并语义
            不受放行标记约束）。
        config_content: ``config.yaml`` 渲染内容（模板原文）。
        extensions_content: ``extensions_config.json`` 渲染内容（模板原文）。
        write_config: 是否放行写入 ``config.yaml``（目标缺失、与渲染内容
            一致、或覆写经确认通道放行时为 True）。
        write_extensions: 是否放行写入 ``extensions_config.json``（判定
            同 ``write_config``）。
    """

    env_content: str
    config_content: str
    extensions_content: str
    write_config: bool
    write_extensions: bool
