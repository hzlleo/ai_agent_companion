#!/usr/bin/env python3
"""ai_agent_companion — 配置向导（facade）。

交互式配置生成工具，基于 .env.example / config.example.yaml /
extensions_config.example.json 模板生成最终配置文件。

用法::

    pixi run setup                       # 交互式配置
    pixi run setup -- --dry-run          # 预览不写入
    pixi run setup -- --non-interactive  # 使用默认值（CI/自动化）

本模块是 facade——仅保留 CLI 主流程（``run_wizard`` / ``_prompt_field`` /
``_print_summary`` / ``main``）。其余职责拆分到子模块:

    - ``wizard_ui``        — ANSI 颜色、``_print_*`` 输出辅助、``_FIELD_LABELS``
    - ``wizard_fields``    — ``EnvField`` dataclass、敏感 / 布尔 / 数字值
      判定、``parse_bool_answer`` 严格布尔应答解析
    - ``wizard_parsers``   — ``parse_env_template`` / ``parse_yaml_template`` /
      ``parse_json_template``，以及以服务同一读取器解码 ``.env`` 值的
      ``read_env_file_values`` / ``decode_env_value``
    - ``wizard_generators``— ``build_setup_schema`` / ``generate_env_content`` /
      ``mask_sensitive`` / ``plan_config_files`` / ``apply_config_files`` /
      ``write_config_files`` / ``_STEP_DEFINITIONS``
    - ``wizard_dtos``      — ``SetupSchema`` / ``SetupField`` / ``SetupStep`` /
      ``SetupConfigFileEntry`` / ``ConfigFilePlan``
    - ``wizard_limits``    — ``judge_back_fill``（只读裁决——三种模式共用的
      中止理由清单：真实运行在写任何文件之前先裁决「将要留在盘上的
      config.yaml」，拒绝即不写任何文件）与 ``back_fill_model_limits``
      （写盘后对 config.yaml 模型条目做能力字段缺项回填——先重申同一裁决，
      再逐项询问 / 端点查询 ``max_model_len`` 预填上下文长度（回车采用、
      整数覆盖）/ 注册表规则校验 / 整段经加载器校验 / .bak 备份；
      ``--dry-run`` 下只报告缺项与裁决结果，不查端点）
    - ``wizard_paths``     — 模板 / 输出文件路径常量（本 facade 与
      ``wizard_generators`` 共享的叶子模块——两模块间无循环依赖，
      均经模块对象限定访问路径属性，测试 monkeypatch 一次即全局生效）

布尔应答契约（交互提示与注入式应答共用 ``parse_bool_answer``）:
    严格接受 ``y`` / ``yes`` / ``true`` / ``n`` / ``no`` / ``false``
    （大小写不敏感）；非法输入不默认可 / 默认否——交互模式重新提示
    （连续 3 次无效按 ``n`` 处理并提示），注入模式按「未提供」处理
    （回退当前值）并告警。

环境变量名字段契约（必填 ``*_ENV``——键集来自 ``env_names`` 的声明面）:
    名字字段承载密钥所在环境变量的名字而非密钥本值，不当敏感字段隐藏：
    明文提示并显示当前值，经普通输入读取；应答与当前值同时为空白时
    提示补填并重新询问（上限与布尔提示同——``_BOOL_PROMPT_MAX_ATTEMPTS``），
    上限内仍空白则按留空继续（由写入前检查统一裁决）。留空以服务读取
    ``.env`` 的解码值为准（python-dotenv 解码引号与行内注释；含不可见
    字符或以 ``#`` 开头的名字同罪——那是在写注释，不是在写名字）。

写入前必填名字检查契约:
    ``run_wizard`` 在写任何文件之前对收集值整体检查一次（真实运行在
    写入计划之前、``--dry-run`` 在预览之前）：模板承载的
    必填名字键仍有留空（纯空白、含不可见字符、以 ``#`` 开头——原文与
    写入文本的解码值两道判定，见 ``_refuse_blank_env_names``）即逐键
    点名（附声明默认值）并以
    ``_print_error`` 报告后 ``sys.exit(1)``——不写任何文件。键缺席不算
    留空（模板未承载的键在构造期回落声明默认值，聚合校验兜底）。

覆写确认契约（config.yaml / extensions_config.json 已存在且与模板
内容相异时）:
    交互模式经终端提示确认；注入式应答模式读 ``confirm_overwrite``
    注入键（严格布尔字面量，缺省 / 非法 = 拒绝——跳过写入并提示）；
    ``--non-interactive`` 模式一律拒绝（不静默丢弃 registry_admin
    管理内容）。.env 不受此契约约束（保留既有合并语义）。

关于 ``print()`` 的使用（约束合法例外）:
    本模块是 **CLI 工具**，通过 ``main()`` 入口被 ``pixi run setup`` 调用，
    所有 ``print()`` / ``input()`` 输出均为 CLI 交互式输出，面向终端
    用户，**非 runtime 日志**。后端服务运行时不会执行本模块主流程；
    如需在服务运行时记录日志，应使用 ``loguru`` logger。
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable
from pathlib import Path

from packages.harness.config import wizard_paths
from packages.harness.config.env_names import is_blank_env_name, required_env_name_defaults
from packages.harness.config.wizard_dtos import ConfigFilePlan
from packages.harness.config.wizard_fields import (
    EnvField,
    _is_numeric_value,
    parse_bool_answer,
)
from packages.harness.config.wizard_generators import (
    _STEP_DEFINITIONS,
    apply_config_files,
    mask_sensitive,
    plan_config_files,
    write_config_files,
)
from packages.harness.config.wizard_limits import (
    BackFillReport,
    ContextLengthProbe,
    back_fill_model_limits,
    judge_back_fill_file,
    judge_back_fill_text,
)
from packages.harness.config.wizard_parsers import (
    decode_env_value,
    parse_env_template,
    parse_json_template,
    parse_yaml_template,
    read_env_file_values,
)
from packages.harness.config.wizard_ui import (
    _Color,
    _print_error,
    _print_header,
    _print_info,
    _print_step,
    _print_success,
)

#: 布尔提示的最大重试次数（连续无效输入达到上限后按 ``n`` 处理）。
_BOOL_PROMPT_MAX_ATTEMPTS = 3

__all__ = [
    "main",
    "run_wizard",
]


# ---------------------------------------------------------------------------
# CLI 交互
# ---------------------------------------------------------------------------


def _prompt_field(
    field: EnvField,
    current_value: str,
    non_interactive: bool,
    *,
    input_fn: Callable[[str], str] | None = None,
    secret_fn: Callable[[str], str] | None = None,
) -> str:
    """交互式提示用户输入单个字段值。

    - 敏感字段使用 getpass（隐藏输入）
    - 环境变量名字段（必填 ``*_ENV`` 与可选的 ``SEEKDB_PASSWORD_ENV``）按普通
      文本处理：明文显示当前值；应答按服务读取 ``.env`` 的同一解码器解码
      （引号 / 行内注释），留空判定用解码后的值。必填名字另有：应答与当前
      值同时为空白时提示补填并重新询问（上限 ``_BOOL_PROMPT_MAX_ATTEMPTS``
      次），上限内仍空白按留空继续（写入前检查统一裁决）；可选名字既不重询
      也不受写入前检查。按规则算留空的应答（纯空白 / 含不可见字符 / 以
      ``#`` 开头）与留空同义——保留现值；必填名字在现值有效时、可选名字不论
      现值是否空白，都提示一句输入未被采用
    - 布尔字段严格解析 y/yes/true/n/no/false（大小写不敏感）：空输入
      保留当前值；非法输入重新提示（连续 ``_BOOL_PROMPT_MAX_ATTEMPTS``
      次无效后按 ``n`` 处理并提示）
    - 数字字段验证输入为数字
    - 空输入保留当前值/默认值

    Args:
        field: 字段元数据。
        current_value: 当前值（来自已有 .env 或模板默认值）。
        non_interactive: 为 True 时直接返回当前值，不提示。
        input_fn: 文本输入函数注入点（默认 ``input``；测试注入应答序列）。
        secret_fn: 敏感输入函数注入点（默认 ``getpass.getpass``；测试注入）。

    Returns:
        用户输入的新值或保留的当前值。
    """
    if non_interactive:
        return current_value

    read_line = input_fn if input_fn is not None else input
    read_secret = secret_fn if secret_fn is not None else getpass.getpass

    display = "***" if (field.is_sensitive and current_value) else current_value

    prompt_text = f"  {field.label} ({field.key})"
    if display:
        prompt_text += f" [当前: {display}]"
    prompt_text += ": "

    if field.is_sensitive:
        new_val = read_secret(prompt_text)
    elif field.field_type == "boolean":
        default_y = current_value.lower() == "true"
        hint = "Y/n" if default_y else "y/N"
        for _attempt in range(_BOOL_PROMPT_MAX_ATTEMPTS):
            raw = read_line(f"{prompt_text} ({hint}): ")
            if not raw.strip():
                return current_value
            parsed = parse_bool_answer(raw)
            if parsed is not None:
                return "true" if parsed else "false"
            _print_info("请输入 y/yes/true（是）或 n/no/false（否）。")
        _print_info(f"连续 {_BOOL_PROMPT_MAX_ATTEMPTS} 次无效输入，按 n 处理。")
        return "false"
    else:
        new_val = read_line(prompt_text).strip()
        if field.is_env_name:
            new_val = decode_env_value(new_val)
            required_names = required_env_name_defaults()
            is_required = field.key in required_names
            declared_default = required_names.get(field.key, "")
            for _attempt in range(_BOOL_PROMPT_MAX_ATTEMPTS - 1):
                if (
                    not is_required
                    or not is_blank_env_name(new_val)
                    or not is_blank_env_name(current_value)
                ):
                    break
                _print_info(
                    f"{field.key} 是环境变量名字段，不能留空——"
                    f"填密钥所在环境变量的名字，如 {declared_default}。"
                )
                new_val = decode_env_value(read_line(prompt_text).strip())
            if is_blank_env_name(new_val):
                # 按规则算空白的应答（纯空白 / 含不可见字符 / 以 # 开头）与留空
                # 同义：走下方「留空 = 保留现值」，不把注释或不可见字符带回。
                # 可选名字的现值可以是空白——输入被弃用同样要提示；必填名字在
                # 现值空白时已由重询提示与写入前拒绝说明，不再重复。
                if new_val and (not is_required or not is_blank_env_name(current_value)):
                    _print_info(
                        f"{field.key} 的输入 {new_val!r} 按规则算留空"
                        "（纯空白、注释或含不可见字符），保留现值。"
                    )
                new_val = ""

    if not new_val:
        return current_value

    if field.field_type == "number" and not _is_numeric_value(new_val):
        _print_info(f"值必须是数字，已忽略输入，使用默认值: {current_value}")
        return current_value

    return new_val


def _print_summary(values: dict[str, str], fields: list[EnvField]) -> None:
    """打印配置摘要（敏感字段打码）。

    Args:
        values: 字段值映射。
        fields: 字段元数据列表（提供中文标签）。
    """
    print(f"\n{_Color.CYAN}{'─' * 50}")
    print("  配置摘要")
    print(f"{'─' * 50}{_Color.RESET}")

    field_map: dict[str, EnvField] = {f.key: f for f in fields}
    masked = mask_sensitive(values)

    for step_name, prefixes in _STEP_DEFINITIONS:
        step_has_fields = False
        for key in values:
            if any(key.startswith(p) for p in prefixes):
                if not step_has_fields:
                    print(f"\n  [{step_name}]")
                    step_has_fields = True
                field = field_map.get(key)
                label = field.label if field else key
                print(f"    {label}: {masked[key]}")


def _confirm_overwrite_interactive(output: Path) -> bool:
    """交互式覆写确认（严格布尔解析，连续 3 次无效按 ``n`` 处理）。

    Args:
        output: 待覆写的管理面配置文件路径（提示中展示）。

    Returns:
        是否放行覆写。
    """
    for _attempt in range(_BOOL_PROMPT_MAX_ATTEMPTS):
        raw = input(f"确认覆写 {output.name}？(y/N): ")
        parsed = parse_bool_answer(raw)
        if parsed is not None:
            return parsed
        _print_info("请输入 y/yes/true（是）或 n/no/false（否）。")
    _print_info(f"连续 {_BOOL_PROMPT_MAX_ATTEMPTS} 次无效输入，按 n 处理。")
    return False


def _make_overwrite_confirm(
    answers: dict[str, str] | None,
    non_interactive: bool,
) -> Callable[[Path], bool]:
    """构造写入计划的覆写确认通道（按运行模式分派——``plan_config_files`` 用）。

    - 注入式应答模式（``answers`` 非 None）：读 ``confirm_overwrite``
      注入键做严格布尔解析，缺省 / 非法值一律拒绝（fail-safe）；
    - 交互模式：终端提示确认（见 :func:`_confirm_overwrite_interactive`）；
    - ``--non-interactive``：一律拒绝（无终端可确认，不静默覆写
      registry_admin 管理内容）。

    Args:
        answers: 注入式应答字典（None = 非注入模式）。
        non_interactive: 是否非交互模式。

    Returns:
        覆写确认回调（收到目标路径，返回是否放行覆写）。
    """
    if answers is not None:
        injected = answers

        def _injected_confirm(output: Path) -> bool:
            raw = injected.get("confirm_overwrite", "")
            parsed = parse_bool_answer(raw) if raw else False
            if raw and parsed is None:
                _print_info(f"注入应答 confirm_overwrite 非法布尔值（{raw!r}），按未提供处理。")
                return False
            return parsed is True

        return _injected_confirm

    if non_interactive:

        def _decline_confirm(output: Path) -> bool:
            return False

        return _decline_confirm

    return _confirm_overwrite_interactive


def _refuse_blank_env_names(values: dict[str, str]) -> None:
    """写入前对收集值做一次必填名字字段检查（留空即退出 1，不写任何文件）。

    模板承载的必填名字键仍有留空（纯空白、含不可见字符、以 ``#`` 开头）
    即逐键点名（附声明默认值）并退出——键缺席不算留空（模板未承载的键
    在构造期回落声明默认值，聚合校验兜底）。判定两道：写入文本本身，以及
    它经服务同一解码器（python-dotenv）解码后的值——向导与服务对「值是
    什么」不能有分歧；跨行的值只按首行解码，所以原文先判。

    Args:
        values: 已收集的字段值映射（键 → 值，写入时 ``=`` 右侧原文）。

    Raises:
        SystemExit: 任一模板承载的必填名字键值为空白（退出码 1）。
    """
    blanks = [
        (key, default)
        for key, default in required_env_name_defaults().items()
        if key in values
        and (
            is_blank_env_name(values[key])
            or is_blank_env_name(decode_env_value(values[key]))
        )
    ]
    if not blanks:
        return
    named = "、".join(f"{key}（可填 {default}）" for key, default in blanks)
    _print_error(
        "环境变量名字段留空、含不可见字符或以 # 开头，拒绝写入："
        + named
        + "。这里填的是密钥所在环境变量的名字；留空不是关闭。"
    )
    sys.exit(1)


def _judge_standing_config(plan: ConfigFilePlan) -> BackFillReport:
    """裁决将要留在盘上的 config.yaml（计划覆写时裁渲染文本，否则裁既有文件）。

    真实运行在写任何文件之前调用：覆写放行时盘上将出现计划渲染的内容，
    裁决对象即该文本；覆写被拒（跳过）时盘上保留既有文件，裁决对象即
    该文件——放行标记为 False 的前提是它已存在且无法视作与模板一致
    （内容相异，或读不了而无法比对），所以它可能不是合法的 UTF-8
    文本：读取经 loader，读不了 / 解析不了一律拒绝，不抛异常。裁决规则
    与回填完全一致（三种模式共用同一个裁决函数）；拒绝的处置（打印
    错误并退出 1、不写任何文件）由调用方承担。

    Args:
        plan: :func:`plan_config_files` 产出的写入计划。

    Returns:
        :class:`BackFillReport`（只读裁决——不打印、不写盘）。
    """
    if plan.write_config:
        return judge_back_fill_text(
            plan.config_content, config_path=wizard_paths.CONFIG_FILE, label="待写入的"
        )
    return judge_back_fill_file(wizard_paths.CONFIG_FILE)


def run_wizard(
    dry_run: bool = False,
    non_interactive: bool = False,
    *,
    answers: dict[str, str] | None = None,
    confirm: str = "y",
    probe: ContextLengthProbe | None = None,
) -> None:
    """运行配置向导主流程。

    1. 读取 .env.example 模板解析字段
    2. 如已有 .env，以现有值作为默认值
    3. 按步骤交互式收集用户输入（布尔应答严格解析，见模块 docstring）
    4. 展示配置摘要
    5. ``--dry-run``：先做必填名字字段检查（留空逐键点名退出 1），再对
       盘上 config.yaml 做与真实运行同一的只读裁决（``judge_back_fill``
       ——缺口之外的缺陷与任何数值都无法修复的条目同样拒绝，拒绝即
       退出 1；通过则报告缺项；不查端点、不问询），然后打印写入预览并
       返回——不写任何文件
    6. 确认后先做必填名字字段检查（留空退出 1、不写任何文件——见模块
       docstring），再把三件套做成写入计划（``plan_config_files``——
       config.yaml / extensions_config.json 覆写既有相异内容前在此经
       覆写确认通道裁决，见模块 docstring），随后对「将要留在盘上的
       config.yaml」（计划覆写时即计划渲染的文本、覆写被拒时即既有
       文件）做只读裁决（计划覆写时经 ``judge_back_fill_text`` 裁渲染
       文本、覆写被拒时经 ``judge_back_fill_file`` 读既有文件——读不了
       / 解析不了一律拒绝）——拒绝即打印错误并
       退出 1，不写任何文件
    7. 裁决通过才按计划写入三件套（``apply_config_files``），再对盘上
       config.yaml 做模型条目能力字段回填（``back_fill_model_limits``
       ——先重申同一裁决，随后逐条目向端点查询 ``max_model_len`` 并以
       报告值预填 ``max_context_length``（回车采用、整数覆盖），缺项
       逐项询问并按注册表规则校验，补齐后整段再经加载器校验；失败以
       ``_print_error`` 报告并退出 1；成功留 ``config.yaml.bak``）
    8. 打印成功收尾

    Args:
        dry_run: 为 True 时仅预览不写入（并对盘上 config.yaml 做与真实
            运行同一的只读裁决，通过则报告缺项——不查端点、不问询、
            不写任何文件）。
        non_interactive: 为 True 时使用默认值不提示（CI/自动化场景）。
        answers: 注入式应答（测试驱动入口）。非 None 时即全量注入面——
            命中 key 用注入值（空串视为保留默认值；布尔字段非法值按
            未提供处理并告警），未命中 key 保留当前值，全程零交互。
            ``confirm_overwrite`` 注入键控制管理面文件覆写（默认拒绝）。
            能力字段回填的应答键为 ``"{条目名}.{字段名}"``（
            ``max_context_length`` 空串在端点报告时取预填值）。
        confirm: 保存确认应答（默认 "y"；测试注入 "n" 可走取消分支）。
        probe: 能力字段回填的端点查证通道注入点（仅作用于真实运行的
            回填步骤；缺省为真实查询——测试注入替代实现保持零出站）。
    """
    _print_header()

    # 验证模板文件存在
    if not wizard_paths.ENV_EXAMPLE.exists():
        _print_error(f"模板文件不存在: {wizard_paths.ENV_EXAMPLE}")
        sys.exit(1)
    if not wizard_paths.CONFIG_EXAMPLE.exists():
        _print_error(f"模板文件不存在: {wizard_paths.CONFIG_EXAMPLE}")
        sys.exit(1)
    if not wizard_paths.EXTENSIONS_EXAMPLE.exists():
        _print_error(f"模板文件不存在: {wizard_paths.EXTENSIONS_EXAMPLE}")
        sys.exit(1)

    # 解析模板（同时验证 YAML / JSON 模板语法）
    fields = parse_env_template(wizard_paths.ENV_EXAMPLE)
    parse_yaml_template(wizard_paths.CONFIG_EXAMPLE)
    parse_json_template(wizard_paths.EXTENSIONS_EXAMPLE)
    _print_info(f"已加载 {len(fields)} 个配置项（模板: {wizard_paths.ENV_EXAMPLE.name}）")

    # 加载已有 .env 值作为默认值
    existing_values: dict[str, str] = {}
    decoded_name_values: dict[str, str] = {}
    if wizard_paths.ENV_FILE.exists():
        _print_info("检测到已有 .env 文件，将以现有值作为默认值。")
        existing_fields = parse_env_template(wizard_paths.ENV_FILE)
        existing_values = {f.key: f.default for f in existing_fields}
        # 环境变量名字段的现值以服务读取 .env 的同一解码器解码后的值为准
        # （引号 / 行内注释解码后再判断留空——向导与服务对值形态不能有
        # 分歧）；其余字段保持原文。可选名字字段同样处理：带行内注释的
        # 可选名字对服务是空值，不能被原文写回成一个名字。
        decoded_name_values = read_env_file_values(wizard_paths.ENV_FILE)
    # 模板同样经服务同一解码器读取：名字字段没有现值时回落到模板值，回落的
    # 也必须是服务读到的值（手改模板里的行内注释不是名字）。
    template_name_values = read_env_file_values(wizard_paths.ENV_EXAMPLE)

    # 按步骤收集用户输入
    use_defaults = dry_run or non_interactive
    values: dict[str, str] = {}
    injected = dict(answers) if answers is not None else None

    for step_name, prefixes in _STEP_DEFINITIONS:
        _print_step(step_name)

        for f in fields:
            if not any(f.key.startswith(p) for p in prefixes):
                continue
            if f.is_env_name:
                current = decoded_name_values.get(f.key)
                if current is None:
                    current = template_name_values.get(f.key)
                if current is None:
                    current = decode_env_value(f.default)
            else:
                current = existing_values.get(f.key, f.default)
            if injected is not None:
                injected_raw = injected.get(f.key, "")
                if f.field_type == "boolean" and injected_raw:
                    parsed_bool = parse_bool_answer(injected_raw)
                    if parsed_bool is None:
                        _print_info(
                            f"注入应答为非法布尔值（{f.key}={injected_raw!r}），按未提供处理。"
                        )
                        values[f.key] = current
                    else:
                        values[f.key] = "true" if parsed_bool else "false"
                else:
                    values[f.key] = injected_raw or current
                continue
            new_val = _prompt_field(f, current, use_defaults)
            values[f.key] = new_val

    # 展示摘要
    _print_summary(values, fields)

    # 确认并保存
    if dry_run:
        # 写入预览前先做必填名字字段检查（留空即退出 1——不写任何文件）。
        _refuse_blank_env_names(values)
        # dry-run 也不跳过能力字段回填的只读面：报告缺项清单并检查盘上
        # 既有 config.yaml 能否被加载器接受（不问询、不写任何文件——
        # 加载器拒绝的文件以错误面退出 1，与真实运行同一失败语义）。
        report = back_fill_model_limits(
            wizard_paths.CONFIG_FILE,
            dry_run=True,
            non_interactive=non_interactive,
            answers=injected,
        )
        if not report.ok:
            _print_error(report.message)
            sys.exit(1)
        if report.gaps:
            _print_info(report.message)
        _print_info("(--dry-run 模式，不写入文件)")
        preview = write_config_files(values, dry_run=True)
        for fname, content in preview.items():
            _print_info(f"\n--- {fname} (预览前 10 行) ---")
            for line in content.splitlines()[:10]:
                print(f"  {line}")
        return

    if not non_interactive and confirm not in ("", "y", "yes"):
        _print_info("已取消，未写入任何文件。")
        return

    # 写入前先做必填名字字段检查（留空即退出 1——不写任何文件）。
    _refuse_blank_env_names(values)
    # 三件套先做成写入计划：管理面文件覆写既有相异内容时，覆写确认在
    # 计划步裁决（写盘推迟到裁决之后——被拒的运行一个文件都不写）。
    overwrite_confirm = _make_overwrite_confirm(injected, non_interactive)
    plan = plan_config_files(values, confirm_overwrite=overwrite_confirm)

    # 裁决「将要留在盘上的 config.yaml」（计划覆写时即计划渲染文本、
    # 覆写被拒时即既有文件——与回填共用的只读裁决）：拒绝即退出 1 且
    # 不写任何文件（盘面配置 loader 不认，向导不得以「配置已保存」收尾）。
    standing_report = _judge_standing_config(plan)
    if not standing_report.ok:
        _print_error(standing_report.message)
        sys.exit(1)
    apply_config_files(plan)

    # 能力字段回填（盘上 config.yaml——覆写被拒时即既有保留内容；失败
    # 以 error 报告并退出 1）。真实运行注入端点查证通道；回填先重申同一
    # 裁决（它读文件而非计划——同进程内两者不可能分歧），随后问询。
    report = back_fill_model_limits(
        wizard_paths.CONFIG_FILE,
        non_interactive=non_interactive,
        answers=injected,
        probe=probe,
    )
    if not report.ok:
        _print_error(report.message)
        sys.exit(1)

    _print_success("配置已保存。请运行服务前检查 config.yaml 的模型注册表。")


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def main() -> None:
    """CLI 入口：解析命令行参数并运行向导。"""
    parser = argparse.ArgumentParser(
        description="ai_agent_companion 配置向导",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  pixi run setup                       # 交互式配置\n"
            "  pixi run setup -- --dry-run          # 预览不写入\n"
            "  pixi run setup -- --non-interactive  # 使用默认值\n"
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "预览将写入的内容，并对既有 config.yaml 做能力字段缺项报告与"
            "加载器可接受性检查（拒绝即退出 1）；不实际写入文件"
        ),
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="使用模板默认值，不交互式提示（适用于 CI/自动化场景）",
    )
    args = parser.parse_args()
    run_wizard(dry_run=args.dry_run, non_interactive=args.non_interactive)


if __name__ == "__main__":
    main()
