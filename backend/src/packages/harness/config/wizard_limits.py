"""配置向导能力字段回填——config.yaml 模型条目补齐三个能力字段（CLI 步骤）。

定位：``pixi run setup`` 写完三件套后，对盘上既有 ``config.yaml`` 做一次
能力字段（``max_context_length`` / ``max_input_tokens`` / ``max_output_tokens``）
缺项检查与交互回填——条目缺任一字段即逐项询问、按注册表同一条目规则
（:func:`parse_model_entry` / ``LlmModelEntry.model_validate``）校验后写回，
写前留 ``config.yaml.bak`` 备份（该文件为 ``yaml.safe_dump`` 重写——原
注释丢失，备份保留）。执行边界：本模块只被 CLI 向导（``wizard.run_wizard``）
调用，问询与提示均为 CLI 交互输出（``print`` / ``input`` 例外与
``wizard.py`` 同口径）；不查询任何端点（查证提示打印，数值由人工输入）。

注入模式（``answers``）与 ``wizard.py`` 既有形态一致：提示应答取自
``answers["{条目名}.{字段名}"]``，全程零真实交互；``non_interactive`` 模式
发现缺项即失败返回清单（无终端可问询，不静默写入半配置文件）；``dry_run``
只报告缺项、不写任何文件。中止语义（锁定）：任何中止路径（非整数重试
上限 / 条目校验重试上限 / 注入应答缺席 / EOF）**不写文件、不建备份**。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Final

import yaml
from pydantic import BaseModel, ValidationError

from packages.harness.config.model_entry import LlmModelEntry, parse_model_entry
from packages.harness.config.wizard_ui import _print_info

__all__ = [
    "LIMIT_KEYS",
    "EntryLimitsGap",
    "BackFillReport",
    "find_entries_missing_limits",
    "back_fill_model_limits",
]

#: 条目能力字段键（config.yaml 输入格式——与 LlmModelEntry 字段一一对应）。
LIMIT_KEYS: Final[tuple[str, ...]] = (
    "max_context_length",
    "max_input_tokens",
    "max_output_tokens",
)

#: 单字段 / 单条目问询重试上限（非整数连续 3 次 / 条目校验连续 3 轮不过即中止）。
_LIMIT_PROMPT_MAX_ATTEMPTS: Final[int] = 3

#: 查证方法提示（首项询问前打印一次——数值来源为部署侧事实，本向导不查端点）。
_LOOKUP_HINT: Final[str] = (
    "查证方法：vLLM 的 --max-model-len；模型卡的 context length；GET /v1/models 的 max_model_len"
)


class EntryLimitsGap(BaseModel):
    """单个能力字段缺项条目（回填问询单元）。

    Attributes:
        section: 条目所在段（``models`` / ``multimodal_fallback.local`` /
            ``multimodal_fallback.remote``）。
        name: 条目名（config.yaml ``name`` 键；缺失时为 None——展示面
            以占位呈现）。
        missing: 缺失的能力字段键元组（键序同 ``LIMIT_KEYS``）。
    """

    section: str
    name: str | None = None
    missing: tuple[str, ...] = ()

    @property
    def display_name(self) -> str:
        """条目展示名（提示 / 报告面——无名条目以占位呈现）。"""
        return self.name if self.name else "<未命名条目>"

    def describe(self) -> str:
        """单行描述（报告消息与问询定位共用——「段 · 名（缺字段清单）」）。"""
        return f"{self.section} · {self.display_name}（缺 {', '.join(self.missing)}）"


class BackFillReport(BaseModel):
    """回填步骤结果报告（``run_wizard`` 失败分支的打印与退出依据）。

    Attributes:
        ok: 回填是否成立（成功写回 = True；无缺项 = True 且 ``written``
            恒 False；缺项未补齐——中止 / 非交互 / dry-run = False）。
        gaps: 发现的缺项条目元组（发现序）。
        written: 是否已写回文件（True 时 ``config.yaml.bak`` 必然已生成）。
        message: 面向运维的结果消息（成功 / 无缺项 / 中止原因 / 缺项清单）。
    """

    ok: bool
    gaps: tuple[EntryLimitsGap, ...] = ()
    written: bool = False
    message: str = ""


def _missing_limit_keys(raw_entry: dict[str, object]) -> tuple[str, ...]:
    """计算单条目缺失的能力字段键（键不存在或值为 None 均记缺）。"""
    return tuple(key for key in LIMIT_KEYS if raw_entry.get(key) is None)


def _iter_candidate_entries(
    llm_section: dict[str, object],
) -> list[tuple[str, dict[str, object]]]:
    """按发现序枚举待检条目（段标识 + 原始条目 dict）。

    非 mapping 成员跳过（交由 loader 按各自错误面裁决——回填只处理
    可补键的 mapping 条目；回退链某级为 None（未配置）同样跳过）。

    Args:
        llm_section: config.yaml ``llm`` 段原始 dict。

    Returns:
        ``(段标识, 条目)`` 列表（models 列表序 → 回退链 local → remote）。
    """
    candidates: list[tuple[str, dict[str, object]]] = []
    raw_models = llm_section.get("models")
    if isinstance(raw_models, list):
        for raw_entry in raw_models:
            if isinstance(raw_entry, dict):
                candidates.append(("models", raw_entry))
    raw_fallback = llm_section.get("multimodal_fallback")
    if isinstance(raw_fallback, dict):
        for level in ("local", "remote"):
            raw_entry = raw_fallback.get(level)
            if isinstance(raw_entry, dict):
                candidates.append((f"multimodal_fallback.{level}", raw_entry))
    return candidates


def _collect_gap_pairs(
    llm_section: dict[str, object],
) -> list[tuple[EntryLimitsGap, dict[str, object]]]:
    """缺项条目 → ``(缺口记录, 原始条目引用)`` 配对（写回复用同一引用）。"""
    pairs: list[tuple[EntryLimitsGap, dict[str, object]]] = []
    for section, raw_entry in _iter_candidate_entries(llm_section):
        missing = _missing_limit_keys(raw_entry)
        if missing:
            name = raw_entry.get("name")
            pairs.append(
                (
                    EntryLimitsGap(
                        section=section,
                        name=name if isinstance(name, str) else None,
                        missing=missing,
                    ),
                    raw_entry,
                )
            )
    return pairs


def find_entries_missing_limits(llm_section: dict[str, object]) -> list[EntryLimitsGap]:
    """找出 ``llm`` 段内缺任一能力字段的条目（models 列表 + 回退链两级）。

    Args:
        llm_section: config.yaml ``llm`` 段原始 dict。

    Returns:
        缺项条目清单（发现序：models 列表序 → 回退链 local → remote；
        键不存在或值为 None 均记缺；非 mapping 成员留给 loader）。
    """
    return [gap for gap, _raw in _collect_gap_pairs(llm_section)]


def _read_answer(
    read_line: Callable[[str], str],
    input_fn: Callable[[str], str] | None,
    answers: dict[str, str] | None,
    prompt_text: str,
    answers_key: str | None,
) -> str | None:
    """读取一次字段应答（注入模式取 ``answers``；交互模式经 ``read_line``）。

    Args:
        read_line: 实际读取通道（``input_fn`` 或内置 ``input``）。
        input_fn: 注入的读取函数（注入模式下仅承载提示文本送达——应答以
            ``answers`` 为准，读取函数返回值被忽略，不触碰 stdin）。
        answers: 注入式应答字典（None = 交互模式）。
        prompt_text: 提示文本（``段 · 条目名 · 字段``）。
        answers_key: 注入应答键（条目无名时为 None——视为应答缺席）。

    Returns:
        应答原文；注入应答缺席 / 交互 EOF 返回 None。
    """
    if answers is not None:
        if input_fn is not None:
            input_fn(prompt_text)
        if answers_key is None:
            return None
        return answers.get(answers_key)
    try:
        return read_line(prompt_text)
    except EOFError:
        return None


def _parse_int_or_none(raw_value: str) -> int | None:
    """应答原文 → 整数（非整数形态返回 None——由调用方决定重询 / 中止）。"""
    try:
        return int(raw_value.strip())
    except ValueError:
        return None


def _validate_entry(section: str, raw_entry: dict[str, object]) -> LlmModelEntry:
    """按注册表同一条目规则校验补齐后的条目（向导不可写入 loader 拒绝的条目）。

    Args:
        section: 条目所在段（``models`` 经归一化入口；回退链两级直接
            ``model_validate``）。
        raw_entry: 补齐后的原始条目 dict。

    Returns:
        校验通过的 :class:`LlmModelEntry`。

    Raises:
        ValidationError: 条目违反注册表契约（能力字段缺失 / 越界 /
            一致性规则不符）。
    """
    if section == "models":
        return parse_model_entry(raw_entry)
    return LlmModelEntry.model_validate(raw_entry)


def _abort_report(gaps: tuple[EntryLimitsGap, ...], reason: str) -> BackFillReport:
    """构造中止报告（锁定语义：不写文件、不建备份）。"""
    return BackFillReport(ok=False, gaps=gaps, written=False, message=reason)


def back_fill_model_limits(
    config_path: Path,
    *,
    non_interactive: bool,
    dry_run: bool,
    input_fn: Callable[[str], str] | None = None,
    answers: dict[str, str] | None = None,
) -> BackFillReport:
    """检查 config.yaml 条目能力字段缺项并交互回填（写前备份，中止不动盘）。

    流程：读文件 → 缺项检测 → 无缺项直接返回（文件不动）→ dry-run 只
    报告 → 非交互失败返回清单 → 逐条目逐字段问询（注入模式取 ``answers``；
    非整数连续重试上限次即中止）→ 整条目按注册表规则校验（连续重试上限
    轮不过即中止）→ 全部通过后写 ``config.yaml.bak`` 备份并以
    ``yaml.safe_dump`` 写回。

    Args:
        config_path: 目标 config.yaml 路径（备份写在同目录
            ``config.yaml.bak``，覆盖旧备份）。
        non_interactive: 非交互模式（发现缺项即失败返回清单，不问询）。
        dry_run: 只报告缺项，不问询不写盘。
        input_fn: 文本输入函数注入点（默认 ``input``；注入模式下仅承载
            提示文本送达——应答以 ``answers`` 为准，不触碰 stdin）。
        answers: 注入式应答（键 ``"{条目名}.{字段名}"``；缺席键 = 该条目
            未填满，整轮中止并返回清单）。

    Returns:
        :class:`BackFillReport`（中止 / 拒绝路径 ``written=False`` 且文件
        与备份均未动）。
    """
    if not config_path.is_file():
        return BackFillReport(
            ok=True, gaps=(), written=False, message="config.yaml 不存在，跳过能力字段回填"
        )
    raw_text = config_path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw_text)
    llm_section = data.get("llm") if isinstance(data, dict) else None
    if not isinstance(llm_section, dict):
        return BackFillReport(
            ok=True, gaps=(), written=False, message="config.yaml 无 llm 段，跳过能力字段回填"
        )

    gap_pairs = _collect_gap_pairs(llm_section)
    if not gap_pairs:
        return BackFillReport(
            ok=True,
            gaps=(),
            written=False,
            message=(
                "全部模型条目均已携带能力字段"
                "（max_context_length / max_input_tokens / max_output_tokens）"
            ),
        )
    gaps = tuple(gap for gap, _raw in gap_pairs)
    gap_list = "\n".join(gap.describe() for gap in gaps)
    if dry_run:
        return BackFillReport(
            ok=False,
            gaps=gaps,
            written=False,
            message=f"检测到能力字段缺项（dry-run 只报告，不写入）：\n{gap_list}",
        )
    if non_interactive:
        return BackFillReport(
            ok=False,
            gaps=gaps,
            written=False,
            message=(
                "config.yaml 存在能力字段缺项，非交互模式不回填——请交互运行"
                " pixi run setup 或手工补齐以下条目：\n"
                f"{gap_list}"
            ),
        )

    _print_info(_LOOKUP_HINT)
    read_line = input_fn if input_fn is not None else input

    for gap, raw_entry in gap_pairs:
        completed = False
        abort_reason = ""
        for _attempt in range(_LIMIT_PROMPT_MAX_ATTEMPTS):
            round_values: dict[str, int] = {}
            unfilled = False
            for key in gap.missing:
                raw_answer = _read_answer(
                    read_line,
                    input_fn,
                    answers,
                    f"{gap.section} · {gap.display_name} · {key}",
                    f"{gap.name}.{key}" if gap.name else None,
                )
                if raw_answer is None:
                    unfilled = True
                    break
                parsed = _parse_int_or_none(raw_answer)
                if parsed is None:
                    _print_info(f"值必须是整数，请重新输入（{key}）。")
                    continue
                round_values[key] = parsed
            if unfilled:
                abort_reason = (
                    "应答缺席（注入模式）或输入流结束（交互模式），"
                    "以下条目未能填满能力字段，已中止（未写盘）：\n"
                    f"  - {gap.describe()}"
                )
                break
            if len(round_values) < len(gap.missing):
                continue
            for key, value in round_values.items():
                raw_entry[key] = value
            try:
                _validate_entry(gap.section, raw_entry)
            except ValidationError as exc:
                for key in round_values:
                    raw_entry.pop(key, None)
                abort_reason = (
                    "条目补齐后未通过注册表校验，已中止（未写盘）：\n"
                    f"  - {gap.describe()}\n  原因：{str(exc)[:300]}"
                )
                _print_info(f"条目校验未通过，请重新输入该条目（原因：{str(exc)[:200]}）。")
                continue
            completed = True
            break
        if not completed:
            if not abort_reason:
                abort_reason = (
                    f"非整数输入达到 {_LIMIT_PROMPT_MAX_ATTEMPTS} 次重试上限，"
                    "已中止（未写盘）：\n"
                    f"  - {gap.describe()}"
                )
            return _abort_report(gaps, abort_reason)

    backup_path = config_path.parent / (config_path.name + ".bak")
    backup_path.write_bytes(config_path.read_bytes())
    config_path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return BackFillReport(
        ok=True,
        gaps=gaps,
        written=True,
        message=(
            "能力字段回填完成（已写入 config.yaml；原文件注释经 safe_dump 重写丢失，"
            f"备份保留于 {backup_path.name}）"
        ),
    )
