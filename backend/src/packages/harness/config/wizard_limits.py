"""配置向导能力字段回填——config.yaml 模型条目补齐三个能力字段（CLI 步骤）。

定位：``pixi run setup`` 真实运行在写任何文件之前，先以
:func:`judge_back_fill` 裁决「将要留在盘上的 ``config.yaml``」（拒绝即
不写任何文件）；写完三件套后，再对盘上 ``config.yaml`` 做一次能力字段
（``max_context_length`` / ``max_input_tokens`` / ``max_output_tokens``）
缺项检查与交互回填——条目缺任一字段即逐项询问、按注册表同一条目规则
（:func:`parse_model_entry` / ``LlmModelEntry.model_validate``）校验后写回。
执行边界：本模块只被 CLI 向导（``wizard.run_wizard``）调用，问询与提示均为
CLI 交互输出（``print`` / ``input`` 例外与 ``wizard.py`` 同口径）；端点
查证经 :mod:`packages.harness.llm.model_catalog` 的同步桥一次完成（尽力
而为——任何失败只表现为「端点未报告」，问询照常）。

裁决（``judge_back_fill``——三种模式共用的同一个只读裁决函数，依次检查、
任一不过即以拒绝返回）：``llm`` 段须为 mapping → 缺项检测 → 无缺项时整段
经加载器校验（拒绝消息不点出来源——裁决对象既可能是盘上既有文件，也
可能是将要写盘的文本）
→ 有缺项时先判「缺口条目之外」（把缺口条目从段中摘除、名字最后由被摘除
条目承载的绑定改指空名后交加载器裁决——零输出规则只读 models、对重名取
最后一个，这类绑定离开缺口的数值无从裁决，按未绑定处理而角色名仍受检；
拒绝原因的条目下标映射回文件位置——缺口之外的缺陷问询无法修复）→ 全部
缺口条目统一不可修复预检（缺项以占位三元组填满后按注册表同一条目规则
预检，models 与回退链两级同规则——无名条目 / 角色面被拒 / 校验失败落在
问询够不着的位置均不进入问询；占位值自身引发的规则违反按可修复放行）
→ 每个缺口条目按补齐后的形态原位复判（回填只问缺项、改不了已有数值：
缺的最大输出依次以 0 与最小可生成值（条目缺省 ``max_tokens``，未设置
时 1）为候选拷贝、缺的最大输入取 1（承接 chat 的条目取组装地板 + 1）、缺
的最大上下文取足够大占位数与补齐后输入 + 输出之和中的较大者——首个被加
载器接受的候选即放行，全部候选被拒即以最后一个候选的原因拒绝——最后
一个候选能生成，它被拒或是求和规则（输入 + 输出超过上下文），或是组装
地板规则（承接 chat 的条目在册的最大输入不高于地板——回填改不了在册
的数值）；输出已有时候选唯一，原因就是它被拒的那条规则）。裁决不打印、
不查端点、不问询、不写
任何文件、不区分模式；另两个入口：:func:`judge_back_fill_text`（向导裁决
「将要写盘的渲染文本」）与 :func:`judge_back_fill_file`（裁决盘上文件——
读不了 / 解析不了一律拒绝）。

不变量（锁定）：本步骤**不得**以成功收尾一个加载器会拒绝的 ``config.yaml``
——读取经 :func:`load_config_structures`（文本形态经 :func:`parse_config_text`，
同一解析半程）、整段校验经 :func:`parse_llm_config_section`（loader 的
公共纯函数入口），解析失败 / 结构非法 / 补齐后整段（以将要写盘的渲染
文本为准）仍不通过加载器校验一律 ``ok=False`` 返回，未写盘、未建备份。

流程（``back_fill_model_limits``）：读文件（loader 纯函数）→ 裁决
（:func:`judge_back_fill`——拒绝或无缺项即按裁决返回；dry-run 与非交互
模式因此同样被不可修复条目拦下）→ dry-run 只报告（不查端点、不问询、
不写任何文件）→ 非交互失败返回清单（不查端点）→ 向全部缺口条目端点查询
``max_model_len``（一次、逐条目、连接 / 读 / 写 / 取连接各步五秒——首问
之前；目标端点 / 模型名读取自条目规则
（去除首尾空白等）产出的条目对象，与运行时读取同形；探测异常或结果
数量不符按全部未报告降级）→ 打印查证提示与逐条目查证结果 → 逐字段问询（``max_context_length``
在端点报告时以报告值预填——回车采用、整数覆盖；其余字段与端点未报告时
照旧整数问询；单字段非整数就地重询，上限内未得到整数即中止）→ 整条目
按注册表规则校验（预检已拦下能力字段之外的失败，此处仅能力字段问题的
失败整条目重询，上限轮后中止；预填值在重询轮再次提供）→ 渲染
``yaml.safe_dump`` → 以渲染文本整段经加载器校验（渲染产物仍是加载器
拒绝的形态时不写盘）→ 临时文件 + fsync → 留 ``config.yaml.bak`` 备份
（备份复制同样经自身临时文件 + ``os.replace`` 原子换名——复制中断不截断
旧备份）→ ``os.replace`` 原子换名（备份 / 临时写 / 换名任一 ``OSError``
→ 失败报告返回：原文件不动、不留临时文件；该文件为 safe_dump 重写——
原注释丢失，备份保留）。

注入模式（``answers``）与 ``wizard.py`` 既有形态一致：提示应答取自
``answers["{条目名}.{字段名}"]``，全程零真实交互；``max_context_length``
的空串应答在端点报告时取预填值、端点未报告时按非整数处理；``non_interactive``
模式发现缺项即失败返回清单（无终端可问询，不静默写入半配置文件）。
中止语义（锁定）：任何问询中止路径（缺口之外缺陷 / 硬性缺陷预检 / 单字段
非整数上限 / 条目校验上限 / 注入应答缺席 / EOF / 整段校验不过）**不写
config.yaml、不建备份**；写回阶段的 ``OSError`` 同样 ``ok=False`` 返回且
原文件字节不变（``.bak`` 可能已刷新为写前同内容快照）。
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final

import yaml
from pydantic import BaseModel, TypeAdapter, ValidationError

from packages.harness.config.llm_wire import resolve_entry_api_key
from packages.harness.config.loader import (
    LLM_SECTION_KEY,
    format_validation_reason,
    load_config_structures,
    parse_config_text,
    parse_llm_config_section,
)
from packages.harness.config.model_entry import (
    LlmModelEntry,
    binding_target,
    parse_model_entry,
)
from packages.harness.config.models import (
    LlmEndpointConfig,
    chat_bound_entry_names,
)
from packages.harness.config.wizard_ui import _print_info
from packages.harness.core.errors import BusinessException
from packages.harness.core.time_utils import now_ms
from packages.harness.llm.limits import ComposeBlockSettings, chat_compose_floor
from packages.harness.llm.llm_models import ChatRequestParams
from packages.harness.llm.model_catalog import (
    CatalogOutcome,
    CatalogProbe,
    CatalogTarget,
    fetch_context_lengths,
)

__all__ = [
    "LIMIT_KEYS",
    "ContextLengthProbe",
    "EntryLimitsGap",
    "BackFillReport",
    "find_entries_missing_limits",
    "judge_back_fill",
    "judge_back_fill_text",
    "judge_back_fill_file",
    "back_fill_model_limits",
]

#: 端点查证通道的形态（向导可注入替代实现——测试零出站）。
ContextLengthProbe = Callable[[Sequence[CatalogTarget]], Sequence[CatalogProbe]]

#: 条目能力字段键（config.yaml 输入格式——与 LlmModelEntry 字段一一对应）。
LIMIT_KEYS: Final[tuple[str, ...]] = (
    "max_context_length",
    "max_input_tokens",
    "max_output_tokens",
)

#: 单字段 / 单条目问询重试上限（非整数连续 3 次 / 条目校验连续 3 轮不过即中止）。
_LIMIT_PROMPT_MAX_ATTEMPTS: Final[int] = 3

#: 查证方法提示（端点查证完成后打印一次——已查询的说明在前，端点未报告
#: 时操作员仍可按后两项人工查证）。
_LOOKUP_HINT: Final[str] = (
    "查证方法：已向各条目端点查询 GET /v1/models 的 max_model_len"
    "（有则预填上下文长度，回车采用）；端点未报告时请查："
    "vLLM 的 --max-model-len；模型卡的 context length"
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
            恒 False；dry-run 有缺项 = True 并以 ``gaps`` 报告缺口、不写
            任何文件；中止 / 非交互有缺项 / 写回失败 = False）。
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
    """缺项条目 → ``(缺口记录, 原始条目引用)`` 配对（写回复用同一引用）。

    同一 dict 对象只收录一次（按对象 ``id()`` 去重——``yaml.safe_load``
    把 YAML alias 解析为同一对象，不去重则同一缺口被逐项询问两次、端点
    被探测两次）；保留发现序中的首次出现——对象同时位于 ``models`` 与
    某回退链级时，保留的缺口记录携带 ``models`` 段的段标识与条目规则。
    写回填入这一个对象，``yaml.safe_dump`` 即在两个位置渲染同一份数值。
    """
    pairs: list[tuple[EntryLimitsGap, dict[str, object]]] = []
    collected_ids: set[int] = set()
    for section, raw_entry in _iter_candidate_entries(llm_section):
        if id(raw_entry) in collected_ids:
            continue
        missing = _missing_limit_keys(raw_entry)
        if missing:
            collected_ids.add(id(raw_entry))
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
        键不存在或值为 None 均记缺；非 mapping 成员留给 loader；同一
        dict 对象只计一次——见 :func:`_collect_gap_pairs`）。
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
        prompt_text: 提示文本（``段 · 条目名 · 字段``；端点报告预填时附
            「端点报告 …」后缀）。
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
        BusinessException: 条目结构面被拒（非 mapping / roles 形态非法 /
            未知角色）——数值无法触及，预检按不可修复中止。
        ValidationError: 条目违反注册表契约（能力字段缺失 / 越界 /
            一致性规则不符）——失败位置决定预检裁决与补齐后整条目重询。
    """
    if section == "models":
        return parse_model_entry(raw_entry)
    return LlmModelEntry.model_validate(raw_entry)


def _abort_report(gaps: tuple[EntryLimitsGap, ...], reason: str) -> BackFillReport:
    """构造中止报告（锁定语义：不写文件、不建备份）。"""
    return BackFillReport(ok=False, gaps=gaps, written=False, message=reason)


#: 自洽占位三元组（C=2 / I=1 / O=1）：硬性缺陷预检与端点探测目标条目
#: 共用——预检以它把缺项填满，让「能力字段之外」的缺陷在预检处暴露；
#: 探测目标条目以它替换三个能力字段，让条目可按注册表规则校验。由此
#: 引发的规则违反按可修复处理（真实数值补齐后再裁决）。
_PLACEHOLDER_LIMITS: Final[dict[str, int]] = {
    "max_context_length": 2,
    "max_input_tokens": 1,
    "max_output_tokens": 1,
}

#: 原位复判的补齐拷贝里，缺的最大上下文长度的填充下限：拷贝实际取该数
#: 与补齐后输入 + 输出之和中的较大者（见 :func:`_filled_copy`）——取哪
#: 个上下文都不小于输入 + 输出，缺失的上下文因此永远不会违反求和规则。
_IN_PLACE_CONTEXT_PLACEHOLDER: Final[int] = 2**31

#: 缺的最大上下文取较大者时，对补齐拷贝的输入 / 输出原值按条目模型同一
#: 方式整型化（YAML 引号串等形态——预检已过，整型化不会失败）。
_INT: Final = TypeAdapter(int)


#: ``_describe_rejection`` 以 ``<key>=<value>`` 形态逐项附入括号的结构键
#: （loader 合并异常与 :func:`parse_model_entry` 结构拒绝共有的定位键）。
_DETAIL_RENDER_KEYS: Final[tuple[str, ...]] = ("reason", "entry", "index", "invalid_roles", "got")


def _describe_rejection(exc: BusinessException) -> str:
    """把拒绝异常渲染为运维可读文本（message + ``details`` 摘要）。

    ``BusinessException`` 未显式给 ``message`` 时回退为错误码字符串，真正
    的违规定位（哪个条目 / 哪条规则）在 ``details``——直接打印 message 只见
    ``CONFIG_INVALID`` 裸码。渲染规则：``entries`` 逐条以
    ``#<index> <name>: <reason>`` 拼接；``multimodal_fallback`` 取其
    ``reason``；其余结构键以 ``<key>=<value>`` 附入括号；``reason`` 已被
    message 嵌入时（loader 包装形态的 message 以同一 reason 文本收尾）不再
    重复。

    Args:
        exc: loader / :func:`parse_model_entry` 产出的拒绝异常。

    Returns:
        可直接附在报告 message 中的拒绝描述（``details`` 为空时即 message）。
    """
    if not exc.details:
        return exc.message
    parts: list[str] = []
    entries = exc.details.get("entries")
    if isinstance(entries, list):
        rendered = [
            f"#{item.get('index')} {item.get('name')}: {item.get('reason')}"
            for item in entries
            if isinstance(item, dict)
        ]
        if rendered:
            parts.append("entries: " + "; ".join(rendered))
    fallback = exc.details.get("multimodal_fallback")
    if isinstance(fallback, dict) and fallback.get("reason"):
        parts.append(f"multimodal_fallback: {fallback.get('reason')}")
    for key in _DETAIL_RENDER_KEYS:
        value = exc.details.get(key)
        if value is None:
            continue
        if key == "reason" and str(value) in exc.message:
            continue
        parts.append(f"{key}={value}")
    if not parts:
        return exc.message
    return f"{exc.message}（{'; '.join(parts)}）"


def _remap_rejection_indices(exc: BusinessException, file_positions: list[int]) -> None:
    """把裁决拷贝得到的拒绝下标就地改写为文件位置（loader 原地改写同例）。

    加载器按「它拿到的列表」为成员编号——裁决的是摘除缺口条目后的拷贝，
    编号是拷贝内位置；``file_positions[i]`` 是拷贝第 ``i`` 个成员在文件
    ``models`` 列表中的位置。映射规则：``details["index"]`` 与
    ``details["entries"][i]["index"]`` 在值为 ``int`` 且落在映射范围内时
    改写为对应文件位置；其余形态（缺失 / 非整数 / 越界）原样保留——
    下标缺位时运维看到的定位不因映射而变。

    Args:
        exc: 加载器对拷贝的拒绝异常（``details`` 就地改写）。
        file_positions: 拷贝成员 → 文件位置映射（``models`` 非 list 时为空）。
    """
    if exc.details is None:
        return
    raw_index = exc.details.get("index")
    if isinstance(raw_index, int) and 0 <= raw_index < len(file_positions):
        exc.details["index"] = file_positions[raw_index]
    entries = exc.details.get("entries")
    if isinstance(entries, list):
        for item in entries:
            if not isinstance(item, dict):
                continue
            entry_index = item.get("index")
            if isinstance(entry_index, int) and 0 <= entry_index < len(file_positions):
                item["index"] = file_positions[entry_index]


def _fault_outside_gaps(
    data: Mapping[str, object],
    gap_pairs: list[tuple[EntryLimitsGap, dict[str, object]]],
    config_path: Path,
    keep_filled: dict[int, dict[str, object]] | None = None,
) -> str | None:
    """缺口条目之外的缺陷裁决（摘除缺口条目、名字最后由被摘除条目承载的绑定改指空名后交加载器裁决）。

    构建浅拷贝：顶层与 ``llm`` 段各一层。拷贝的 ``models`` 保留全部非缺口
    成员（按同一 dict 对象的身份剔除——非 mapping 成员留给加载器），并
    记录每个保留成员在文件 ``models`` 列表中的位置（供拒绝下标映射回
    文件）；拷贝的 ``multimodal_fallback`` 为去掉缺口级的拷贝；拷贝的
    ``role_bindings`` 保留全部绑定，其中「目标所指的名字在 ``models`` 里
    的最后一个承载者是被摘除的缺口条目」的绑定改指空名——字符串的条目名
    与绑定目标都经 :func:`binding_target` 取同形（与容器的字段校验器同一
    形态），非字符串的名字与目标不参与比较、原样留给容器拒绝；名字的最后
    承载者是保留下来的条目、或只出现在回退链两级时，绑定原样保留；
    ``role_bindings`` 非 mapping 时保持共享引用，由加载器拒绝拷贝；其余
    键全部共享。

    ``keep_filled`` 给出「缺口条目对象身份 → 补齐拷贝」时，这些条目不
    摘除，在 ``models`` 与回退链两级的每个出现位置原位换成补齐拷贝，名字
    最后由它们承载的绑定也原样保留——于是只读已有数值的容器规则（回退链
    条目必须能够生成、输出为 0 的条目不能绑定生成角色）与已有数值之间的
    一致性规则现在就按补齐后的形态裁决。

    摘除缺口条目的裁决是可靠的，条件有二。其一，容器的零输出规则按绑定
    读取条目名、只读 ``models``、并对重名取最后一个：名字最后由缺口条目
    承载的绑定离开缺口的数值无从裁决，改指空名（条目模型拒绝空名，空名
    必然不指向任何保留条目，绑定按未绑定处理——补齐后的整段校验自会
    裁决它）；名字最后由保留条目承载的绑定现在就能裁决，且与补齐后的
    真实裁决同值，原样保留。绑定的角色名一律留在拷贝里，未知角色照旧在
    首问之前被拒绝。其二，拒绝原因里的条目下标经文件位置映射改写——
    加载器按它拿到的列表编号，拷贝内下标不是文件位置。其余面：路由策略
    不引用条目、空 models 与缺级回退链均合法。拷贝被加载器拒绝即意味着
    存在问询无法修复的缺口之外缺陷。

    Args:
        data: config.yaml 顶层 mapping（``llm`` 段必须已是 mapping）。
        gap_pairs: ``(缺口记录, 原始条目引用)`` 配对（身份剔除依据）。
        config_path: 目标 config.yaml 路径（进入加载器拒绝的来源标注）。
        keep_filled: 原位保留的缺口条目（对象身份 → 补齐拷贝；缺省全部
            摘除）。

    Returns:
        缺口之外缺陷的渲染原因（None = 拷贝被接受——无缺口之外缺陷）。
    """
    gap_entry_ids = {id(raw_entry) for _gap, raw_entry in gap_pairs}
    kept_fills = keep_filled or {}
    raw_llm_section = data.get(LLM_SECTION_KEY)
    llm_copy: dict[str, object] = (
        dict(raw_llm_section) if isinstance(raw_llm_section, dict) else {}
    )
    file_positions: list[int] = []
    # 每个名字在 models 里的最后一个承载者是否是「被摘除的」缺口条目：零输出
    # 规则只读 models、对重名取最后一个，所以只有「最后承载者就是被摘除的
    # 缺口条目」的绑定离开缺口的数值无从裁决；回退链两级的名字不进这张表
    # （规则不读它们）。原位保留的补齐拷贝按保留条目对待——它已有的数值
    # 现在就能裁决。
    last_bearer_is_removed: dict[str, bool] = {}
    raw_models = llm_copy.get("models")
    if isinstance(raw_models, list):
        kept_members: list[object] = []
        for file_index, member in enumerate(raw_models):
            if isinstance(member, dict):
                raw_name = member.get("name")
                if isinstance(raw_name, str):
                    last_bearer_is_removed[binding_target(raw_name)] = (
                        id(member) in gap_entry_ids and id(member) not in kept_fills
                    )
            if id(member) in kept_fills:
                kept_members.append(kept_fills[id(member)])
                file_positions.append(file_index)
            elif id(member) not in gap_entry_ids:
                kept_members.append(member)
                file_positions.append(file_index)
        llm_copy["models"] = kept_members
    raw_bindings = llm_copy.get("role_bindings")
    if isinstance(raw_bindings, dict):
        # 改指空名的绑定：角色名留在拷贝里继续受检；字符串目标经
        # binding_target 取值——与容器的字段校验器同形，查表口径即容器自身
        # 的比较；非字符串目标原样保留，由容器拒绝。条目模型拒绝空名，空名
        # 必然不指向任何保留条目——零输出规则据此按未绑定处理。
        llm_copy["role_bindings"] = {
            role: (
                ""
                if isinstance(target, str)
                and last_bearer_is_removed.get(binding_target(target), False)
                else target
            )
            for role, target in raw_bindings.items()
        }
    raw_fallback = llm_copy.get("multimodal_fallback")
    if isinstance(raw_fallback, dict):
        fallback_copy: dict[str, object] = dict(raw_fallback)
        for level in ("local", "remote"):
            level_entry = raw_fallback.get(level)
            if not isinstance(level_entry, dict):
                continue
            if id(level_entry) in kept_fills:
                fallback_copy[level] = kept_fills[id(level_entry)]
            elif id(level_entry) in gap_entry_ids:
                fallback_copy.pop(level, None)
        llm_copy["multimodal_fallback"] = fallback_copy
    data_copy: dict[str, object] = dict(data)
    data_copy[LLM_SECTION_KEY] = llm_copy
    try:
        parse_llm_config_section(data_copy, source=str(config_path))
    except BusinessException as exc:
        _remap_rejection_indices(exc, file_positions)
        return _describe_rejection(exc)
    return None


def _runtime_fallback_api_key() -> str | None:
    """运行时默认端点的兜底密钥（与网关兜底同一来源——构造失败时不兜底）。

    来源即 :class:`LlmEndpointConfig` 的默认构造：进程环境与 ``.env``
    （pydantic-settings 前缀 ``LLM_``）。网关自身的兜底在 ``config.models``
    导入时以同一构造建成——真实进程里两者读取同一值。构造抛异常时返回
    ``None``：本步骤不读兜底，条目密钥解析按「变量未设置且无兜底」处理。
    """
    try:
        return LlmEndpointConfig().api_key.get_secret_value() or None
    except Exception:
        return None


def _endpoint_entry(section: str, raw_entry: dict[str, object]) -> LlmModelEntry:
    """缺口条目 → 端点探测目标读取面（条目规则产出的形态——运行时同款）。

    构建占位拷贝：三个能力字段先行去除、再以自洽占位三元组
    :data:`_PLACEHOLDER_LIMITS` 补回（缺口条目缺其中若干项，占位组合
    让条目可按规则校验）；``default_params`` 一并去除——它的上限规则
    （``max_tokens`` 不超过最大输出）裁决的是运维尚未键入的输出数值，
    与端点读取无关；随后按与
    预检相同的分派（``parse_model_entry`` / ``LlmModelEntry.model_validate``）
    校验——``base_url`` / ``model`` 由此得到去除首尾空白、非空的形态，
    ``api_key_env`` 原样取条目规则接受的那个字符串（去空白与非空校验只
    作用于前两者），探测目标从该条目对象读取，与运行时读取完全一致
    （不从原始 mapping 直接取值）。

    Args:
        section: 条目所在段（``models`` 经归一化入口；回退链两级直接
            ``model_validate``）。
        raw_entry: 缺口条目原始 dict（预检已通过——结构面合法）。

    Returns:
        条目规则校验通过的 :class:`LlmModelEntry`。
    """
    probe_source = {
        key: value
        for key, value in raw_entry.items()
        if key not in LIMIT_KEYS and key != "default_params"
    }
    probe_source.update(_PLACEHOLDER_LIMITS)
    return _validate_entry(section, probe_source)


def _probe_failure_reason(probe: CatalogProbe) -> str:
    """端点未报告时的运维可读原因（outcome → 文案；detail 类只透传）。"""
    if probe.outcome is CatalogOutcome.MODEL_NOT_LISTED:
        return "模型不在端点的列表里"
    if probe.outcome is CatalogOutcome.NOT_REPORTED:
        return "响应不带该字段"
    if probe.outcome is CatalogOutcome.MALFORMED:
        return "响应无法解析"
    if probe.outcome is CatalogOutcome.NO_ENDPOINT:
        return "条目缺少 base_url 或 model"
    return probe.detail


def _probe_result_line(gap: EntryLimitsGap, probe: CatalogProbe) -> str:
    """单条目查证结果行（REPORTED 带数值，否则带未报告原因）。"""
    if probe.outcome is CatalogOutcome.REPORTED:
        return (
            f"端点查证：{gap.section} · {gap.display_name}"
            f"：max_model_len={probe.context_length}"
        )
    return (
        f"端点查证：{gap.section} · {gap.display_name}"
        f"：端点未报告 max_model_len（{_probe_failure_reason(probe)}）"
    )


def _pre_check_unfixable_reason(
    gap: EntryLimitsGap, raw_entry: dict[str, object]
) -> str | None:
    """回填前不可修复预检（首问之前执行——问询无法修复的条目一律就地中止）。

    预检拒绝的是问询够不着的缺陷（models 与回退链两级同规则）：缺项以
    占位三元组（C=2 / I=1 / O=1——自洽）填满后按注册表同一条目规则预检
    （``parse_model_entry`` / ``LlmModelEntry`` 按段分派）。三类不可修复：
    条目没有非空字符串 ``name``（应答键与提示定位面失效）；
    ``BusinessException``（角色面等结构缺陷——数值无法触及）；
    ``ValidationError`` 的失败位置落在问询够不着的地方——能力字段之外
    （name / roles / base_url / 条目级参数等），或虽在能力字段上但该字段
    并不缺项（回填只问缺项，改不了它已有的值）。占位三元组在既有字段
    组合下引发的规则违反（位置全落在缺项的能力字段或模型级空位）属可
    修复面——真实数值补齐后再裁决，预检不据此中止；既有数值是否还留有
    可补齐的余地不在此处定论，此后由 :func:`_fill_refusal` 对每个缺口
    条目逐一原位复判（见 :func:`_judge_back_fill`）。

    Args:
        gap: 缺项记录。
        raw_entry: 原始条目 dict。

    Returns:
        不可修复的原因文本（None = 可进入问询）。
    """
    name = raw_entry.get("name")
    if not (isinstance(name, str) and name.strip()):
        return (
            "条目缺少非空 name（应答键与提示定位面失效），已中止（未写盘）：\n"
            f"  - {gap.describe()}"
        )
    probe = dict(raw_entry)
    for key in gap.missing:
        probe[key] = _PLACEHOLDER_LIMITS[key]
    try:
        _validate_entry(gap.section, probe)
    except BusinessException as exc:
        return (
            "条目存在回填无法修复的缺陷（缺项以占位值预检即被拒绝），已中止（未写盘）：\n"
            f"  - {gap.describe()}\n  原因：{_describe_rejection(exc)}"
        )
    except ValidationError as exc:
        if _validation_failure_is_unfixable(exc, gap):
            return (
                "条目存在回填无法修复的缺陷（校验失败落在问询够不着的位置），已中止（未写盘）：\n"
                f"  - {gap.describe()}\n  原因：{format_validation_reason(exc, 300)}"
            )
        # 占位三元组在既有字段组合下可能引发规则违反——那是可修复面
        # （真实数值补齐后再裁决），预检不据此中止。
    return None


def _validation_failure_is_unfixable(exc: ValidationError, gap: EntryLimitsGap) -> bool:
    """补齐后的条目校验失败是否落在问询够不着的位置（回填无法修复）。

    失败位置落在**缺项**的能力字段上属于可修复面（回填会问它）；空位置
    仅模型级规则（校验器抛出的 ``ValueError``——缺项以占位值代入时在
    既有字段组合下引发的规则违反）可修复。其余问询无法触及，立即中止：
    能力字段之外（name / roles / base_url / 条目级参数等）、空位置的非
    规则失败（如条目级参数整体形态非契约），以及落在**并不缺项**的能力
    字段上的失败——回填只问缺项，改不了它已有的值。

    Args:
        exc: 补齐后条目的 pydantic 校验异常。
        gap: 缺项记录（判定失败位置是否落在回填会问的字段上）。

    Returns:
        True 表示存在问询够不着的失败位置（不可修复）。
    """
    return any(
        (
            bool(error["loc"])
            and (
                any(part not in LIMIT_KEYS for part in error["loc"])
                or error["loc"][0] not in gap.missing
            )
        )
        or (not error["loc"] and error["type"] != "value_error")
        for error in exc.errors()
    )


def _output_candidates(raw_entry: dict[str, object]) -> list[object]:
    """缺口条目的最大输出候选值（升序——0 在前、最小可生成值在后）。

    最大输出已有即唯一候选（原样保留——只读已有数值的规则按它裁决）；
    缺项时两个候选：先 0（输出为 0 仅限 embed 专用、不被生成绑定指名且
    非回退链条目——不合资格的条目由注册表自身的规则在裁决时拒绝，先试
    它不会放行任何补不上的条目），再最小可生成值——条目缺省
    ``max_tokens`` 有值时取它（经 :class:`ChatRequestParams` 校验读取，
    与注册表同一读取面——``default_params`` 不为 None 即读取：mapping 与
    已构建的 :class:`ChatRequestParams` 实例都是注册表接受的形态，二者
    同读），否则 1：能生成的输出里它最小，给求和规则留出的余地最大，且
    天然满足缺省 ``max_tokens`` 不得超过最大输出的规则。

    前提：不可修复预检已先拒绝 ``default_params`` 形态非法的条目——读取
    候选时它要么缺席 / 为 None，要么可经 :class:`ChatRequestParams` 校验
    （mapping 或该类的实例——此处的校验异常没有调用方接住，依赖该前提）。

    Args:
        raw_entry: 缺口条目原始 dict（不可修复预检已通过）。

    Returns:
        候选值列表（非空——最大输出已有时恰一个，缺项时恰两个）。
    """
    if raw_entry.get("max_output_tokens") is not None:
        return [raw_entry["max_output_tokens"]]
    params = raw_entry.get("default_params")
    if params is not None:
        validated = ChatRequestParams.model_validate(params)
        if validated.max_tokens is not None:
            return [0, validated.max_tokens]
    return [0, 1]


def _filled_copy(
    gap: EntryLimitsGap,
    raw_entry: dict[str, object],
    output_tokens: object,
    *,
    serves_chat: bool,
) -> dict[str, object]:
    """缺口条目的补齐拷贝（原位复判用——候选拷贝按补齐后的形态受检）。

    已有数值原样保留；缺的最大输入取 1，但承接 chat 的条目取
    ``chat_compose_floor(ComposeBlockSettings()) + 1``——地板规则禁止承接
    chat 的条目拿不高于地板的输入帽（地板按 ``COMPOSE_BLOCK_`` env 面
    的生效帽求和），占位 1 会让原位复判把每一个缺输入的 chat 缺口条目都
    判成「补不上」而拒绝问询，而那恰是回填存在的流程；地板 + 1 是运维本可
    给出的值，拷贝据此受检，不改变问询只补缺项的语义。缺的最大输出取
    ``output_tokens``（候选值——见 :func:`_output_candidates`），缺的最大
    上下文取 :data:`_IN_PLACE_CONTEXT_PLACEHOLDER` 与补齐后输入 + 输出之
    和中的较大者（和按条目模型同一方式整型化——预检已过，不会失败）——
    只补缺项。于是只读已有数值的规则（输出为 0 的三条：仅限 embed 专用 /
    不得绑定生成角色 / 回退链条目必须能够生成；条目级缺省 ``max_tokens``
    不得超过最大输出）、组装地板规则与补齐数值之间的求和规则，按补齐后
    的形态受检；上下文缺项时取较大者恒 ≥ 输入 + 输出，求和规则恒有解，
    不会误判。

    Args:
        gap: 缺项记录。
        raw_entry: 缺口条目原始 dict。
        output_tokens: 缺的最大输出取的候选值（候选值——见
            :func:`_output_candidates`）。
        serves_chat: 该条目是否承接 chat（缺的最大输入据此取地板 + 1 或 1
            ——判定口径见 :func:`_fill_refusal`：自身 roles 声明 chat，或
            它是 ``llm.models`` 中其名字的最后一个条目且该名字被
            :func:`chat_bound_entry_names` 点名）。

    Returns:
        补齐后的拷贝。
    """
    filled = dict(raw_entry)
    if "max_input_tokens" in gap.missing:
        filled["max_input_tokens"] = (
            chat_compose_floor(ComposeBlockSettings()) + 1 if serves_chat else 1
        )
    if "max_output_tokens" in gap.missing:
        filled["max_output_tokens"] = output_tokens
    if "max_context_length" in gap.missing:
        filled["max_context_length"] = max(
            _IN_PLACE_CONTEXT_PLACEHOLDER,
            _INT.validate_python(filled["max_input_tokens"])
            + _INT.validate_python(filled["max_output_tokens"]),
        )
    return filled


def _fill_refusal(
    data: Mapping[str, object],
    gap_pairs: list[tuple[EntryLimitsGap, dict[str, object]]],
    config_path: Path,
    gap: EntryLimitsGap,
    raw_entry: dict[str, object],
) -> str | None:
    """单个缺口条目的候选补齐裁决（首个被加载器接受的候选即放行）。

    先从原始数据裁决该条目是否承接 chat：它自身的 ``roles`` 声明 chat
    （经 ``getattr(role, "value", role)`` 同形比较），或其名字（经
    :func:`binding_target` 去空白）在 :func:`chat_bound_entry_names` 的
    点名集合里——同名条目逐条裁决，声明面读自己的 ``roles``，绑定面由
    名字表的最后一个条目兑现。缺 ``name`` / ``roles`` 或形态非法按宽容
    口径处理——非字符串名字与不可迭代的 roles 不参与判定；
    ``role_bindings`` / ``route_policies`` 缺席或非 mapping / 非 list 时
    不经绑定面点名，条目只有自身 roles 声明 chat 才算承接。再逐候选构建
    补齐拷贝（:func:`_filled_copy`——承接 chat 的条目缺的最大输入取地板
    + 1，其余取 1：占位 1 会被地板规则拒绝，把问询可以补上的 chat 缺口
    条目误判成不可修复）并以 :func:`_fault_outside_gaps` 原位裁决：首个
    候选被接受（返回 None）即该条目存在问询可能补上的数值，搜索以 None
    结束；全部候选被拒即条目已有的数值排除了任何应答，返回**最后一个**
    候选的原因——输出缺项时候选依次为 0 与最小可生成值，最后一个候选能
    生成，它被拒或是求和规则（输入 + 输出超过上下文），或是组装地板规则
    （承接 chat 的条目在册的最大输入不高于地板——回填改不了在册的数
    值）；输出已有时候选唯一，原因就是它被拒的那条规则。

    Args:
        data: config.yaml 顶层 mapping（``llm`` 段必须已是 mapping）。
        gap_pairs: ``(缺口记录, 原始条目引用)`` 配对（身份剔除依据）。
        config_path: 目标 config.yaml 路径（进入加载器拒绝的来源标注）。
        gap: 当前缺口记录。
        raw_entry: 当前缺口条目原始 dict。

    Returns:
        全部候选被拒时的原因文本（None = 存在被接受的候选——问询可继续）。
    """
    raw_llm_section = data.get(LLM_SECTION_KEY)
    llm_section = raw_llm_section if isinstance(raw_llm_section, dict) else {}
    raw_bindings = llm_section.get("role_bindings")
    bindings = raw_bindings if isinstance(raw_bindings, Mapping) else {}
    raw_policies = llm_section.get("route_policies")
    chat_targets: list[object] = []
    if isinstance(raw_policies, list):
        for policy in raw_policies:
            if isinstance(policy, dict) and policy.get("source_role") == "chat":
                chat_targets.append(policy.get("target_role"))
    raw_roles = raw_entry.get("roles")
    roles: list[object] = list(raw_roles) if isinstance(raw_roles, list) else []
    bound_names = chat_bound_entry_names(bindings, chat_targets)
    raw_name = raw_entry.get("name")
    # 绑定面由名字表的最后一个条目兑现（resolver 的 by_name 同一口径——
    # 后者覆盖前者）：models 逐成员记录每个名字的最后承载者身份，非
    # mapping 成员与非字符串名字不参与；models 非 list 时没有名字表，
    # 绑定面不点名任何条目。
    last_of_name: dict[str, int] = {}
    raw_models = llm_section.get("models")
    if isinstance(raw_models, list):
        for member in raw_models:
            if not isinstance(member, dict):
                continue
            member_name = member.get("name")
            if isinstance(member_name, str):
                last_of_name[binding_target(member_name)] = id(member)
    serves_chat = any(getattr(role, "value", role) == "chat" for role in roles) or (
        isinstance(raw_name, str)
        and last_of_name.get(binding_target(raw_name)) == id(raw_entry)
        and binding_target(raw_name) in bound_names
    )
    refusal: str | None = None
    for candidate in _output_candidates(raw_entry):
        refusal = _fault_outside_gaps(
            data,
            gap_pairs,
            config_path,
            {
                id(raw_entry): _filled_copy(
                    gap, raw_entry, candidate, serves_chat=serves_chat
                )
            },
        )
        if refusal is None:
            return None
    return refusal


def _judge_back_fill(
    data: Mapping[str, object], *, config_path: Path
) -> tuple[BackFillReport, list[tuple[EntryLimitsGap, dict[str, object]]]]:
    """:func:`judge_back_fill` 的裁决本体——同时给出缺口配对。

    回填的问询与端点查证循环要用「缺口记录 → 原始条目引用」配对，而
    :class:`BackFillReport` 只携带缺口记录；裁决与配对出自同一次收集。

    Returns:
        ``(裁决报告, 缺口配对)``——报告恒 ``written=False``；配对在裁决
        通过且确有缺口时非空（其余分支为空列表）。
    """
    raw_llm_section = data.get(LLM_SECTION_KEY)
    if raw_llm_section is None:
        llm_section: dict[str, object] = {}
    elif isinstance(raw_llm_section, dict):
        llm_section = raw_llm_section
    else:
        return (
            BackFillReport(
                ok=False,
                written=False,
                message="config.yaml 无法解析：llm 段结构非 mapping",
            ),
            [],
        )

    gap_pairs = _collect_gap_pairs(llm_section)
    gaps = tuple(gap for gap, _raw in gap_pairs)

    if not gap_pairs:
        # 无缺项：整段经加载器校验——加载器拒绝的形态不得以成功收尾
        # （问询没有缺口可问，拒绝理由必须在此给出）。
        try:
            parse_llm_config_section(data, source=str(config_path))
        except BusinessException as exc:
            return (
                BackFillReport(
                    ok=False,
                    written=False,
                    message=f"config.yaml 未通过加载器校验：{_describe_rejection(exc)}",
                ),
                [],
            )
        return (
            BackFillReport(
                ok=True,
                gaps=(),
                written=False,
                message=(
                    "全部模型条目均已携带能力字段"
                    "（max_context_length / max_input_tokens / max_output_tokens）"
                ),
            ),
            [],
        )

    outside_reason = _fault_outside_gaps(data, gap_pairs, config_path)
    if outside_reason is not None:
        return (
            _abort_report(
                gaps,
                "config.yaml 存在缺口条目之外的缺陷（回填无法修复），"
                f"已中止（未提问、未写盘）：\n  原因：{outside_reason}",
            ),
            [],
        )

    for gap, raw_entry in gap_pairs:
        unfixable_reason = _pre_check_unfixable_reason(gap, raw_entry)
        if unfixable_reason is not None:
            return _abort_report(gaps, unfixable_reason), []
        # 全部缺口条目都按补齐后的形态原位复判、与点名它的绑定同裁——
        # 回填只问缺项，条目已有的数值就此定论；任何候选拷贝都被拒的
        # 条目首问前拒绝（问询没有可补的数值）。
        kept_reason = _fill_refusal(data, gap_pairs, config_path, gap, raw_entry)
        if kept_reason is not None:
            return (
                _abort_report(
                    gaps,
                    "条目已有的能力数值回填改变不了（回填只补缺项），补齐后仍被"
                    f"注册表规则拒绝，已中止（未提问、未写盘）：\n  - {gap.describe()}\n"
                    f"  原因：{kept_reason}",
                ),
                [],
            )

    return BackFillReport(ok=True, gaps=gaps, written=False, message=""), gap_pairs


def judge_back_fill(
    data: Mapping[str, object], *, config_path: Path
) -> BackFillReport:
    """回填前只读裁决（三种模式共用的中止理由清单——不打印、不查端点、不问询、不写盘）。

    依次裁决（任一不过即以拒绝返回，后续检查不再发生）：``llm`` 段须为
    mapping；缺项检测；无缺项时整段经加载器校验——加载器拒绝的形态不得
    以成功收尾（拒绝消息不点出来源：裁决对象既可能是盘上既有文件，也
    可能是向导将要写盘的文本，来源由加载器拒绝里的路径或
    :func:`judge_back_fill_text` 的标签给出）；有缺项时先判「缺口条目之外」
    （裁决细节见 :func:`_fault_outside_gaps`——拷贝被拒即存在问询无法
    修复的缺口之外缺陷）；再对全部缺口条目统一做不可修复预检（细节见
    :func:`_pre_check_unfixable_reason`——任一条目不可修复即拒绝）；每个
    缺口条目再按补齐后的形态原位复判——回填只问缺项、改不了已有数值：
    缺的最大输出依次以 0 与最小可生成值（条目缺省 ``max_tokens``，未设置
    时 1）为候选拷贝、缺的最大输入取 1（承接 chat 的条目取组装地板 + 1）、
    缺的最大上下文取足够大占位数与补齐后输入 + 输出之和中的较大者，首个
    被加载器接受的候选即放行；全部候选被拒即以最后一个候选的原因拒绝——
    最后一个候选能生成，它被拒或是求和规则（输入 + 输出超过上下文），或
    是组装地板规则（承接 chat 的条目在册的最大输入不高于地板——回填改不
    了在册的数值）；输出已有时候选唯一，原因就是它被拒的那条规则。
    全部通过即返回 ``ok=True``
    携带缺口清单：有缺口
    时 ``message`` 为空（问询可以开始），无缺口时 ``message`` 为「全部条目
    均已携带能力字段」。

    Args:
        data: config.yaml 顶层 mapping（:func:`load_config_structures` /
            :func:`parse_config_text` 的产物）。
        config_path: 目标 config.yaml 路径（进入加载器拒绝的来源标注）。

    Returns:
        :class:`BackFillReport`（恒 ``written=False``——本函数不写任何
        文件；``ok=True`` 且缺口非空表示问询可以开始）。
    """
    return _judge_back_fill(data, config_path=config_path)[0]


def judge_back_fill_text(
    content: str, *, config_path: Path, label: str
) -> BackFillReport:
    """文本形态的只读裁决（:func:`parse_config_text` 后交 :func:`judge_back_fill`）。

    供持有「将要写盘的文本」的调用方（向导在覆写放行之后、写盘之前）与
    持有既有文件原文的调用方共用同一解析与裁决——解析失败即拒绝，拒绝
    消息以 ``label`` 点名文本来源（「待写入的」/「既有」），裁决规则与
    :func:`judge_back_fill` 完全一致。

    Args:
        content: config.yaml 文本（UTF-8 解码后的内容）。
        config_path: 目标 config.yaml 路径（进入加载器拒绝的来源标注）。
        label: 拒绝消息中的文本来源标签（``待写入的`` / ``既有``）。

    Returns:
        :class:`BackFillReport`（文本无法解析时 ``ok=False``、消息形如
        「{label} config.yaml 无法解析：…」；其余同 :func:`judge_back_fill`）。
    """
    try:
        data = parse_config_text(content, source=str(config_path))
    except BusinessException as exc:
        return BackFillReport(
            ok=False,
            written=False,
            message=f"{label} config.yaml 无法解析：{_describe_rejection(exc)}",
        )
    return judge_back_fill(data, config_path=config_path)


def _unreadable_file_report(exc: BusinessException) -> BackFillReport:
    """既有 config.yaml 读不了 / 解析不了时的拒绝报告（两个读盘入口共用同一句）。"""
    return BackFillReport(
        ok=False, written=False, message=f"既有 config.yaml 无法解析：{_describe_rejection(exc)}"
    )


def judge_back_fill_file(config_path: Path) -> BackFillReport:
    """盘上 config.yaml 的只读裁决（读不了 / 解析不了一律拒绝并点名「既有」）。

    与 :func:`back_fill_model_limits` 读同一个文件、同一种读法：读取失败
    （不存在 / 无权限 / 非 UTF-8）与解析失败都由 loader 包装成
    ``CONFIG_INVALID``，本函数把它渲染为拒绝——调用方拿到的是报告而不是
    异常。

    Args:
        config_path: 目标 config.yaml 路径。

    Returns:
        :class:`BackFillReport`（读不了 / 解析不了时 ``ok=False``、消息以
        「既有 config.yaml 无法解析」开头；其余同 :func:`judge_back_fill`）。
    """
    try:
        data = load_config_structures(config_path)
    except BusinessException as exc:
        return _unreadable_file_report(exc)
    return judge_back_fill(data, config_path=config_path)


def _atomic_write_with_backup(config_path: Path, content: str) -> Path:
    """渲染内容落盘：先经临时文件写好新版，再原子备份原文件，最后原子换名。

    步骤顺序（锁定）：目标临时文件（write + flush + fsync）→ 备份复制
    （``config.yaml.bak``——覆盖旧备份；备份同样经自身临时文件 + fsync +
    ``os.replace`` 原子换名：备份复制中途中断不截断旧备份，旧备份要么被
    整份替换、要么原样保留；目标临时写失败时旧备份原样保留）→
    ``os.replace`` 原子换名（在 ``try`` 内——换名失败同样清理临时文件）。
    成功 / 失败路径均不留临时文件；任一步失败目标文件恒为完整旧版。

    Args:
        config_path: 目标 config.yaml 路径（备份 ``config.yaml.bak`` 写在同目录）。
        content: 已渲染的完整文件文本（``yaml.safe_dump`` 产物）。

    Returns:
        备份文件路径。

    Raises:
        OSError: 临时写入 / 备份复制 / 换名失败（调用方包装为失败报告）。
    """
    tmp_path = config_path.with_name(f"{config_path.name}.tmp-{now_ms()}")
    backup_path = config_path.parent / (config_path.name + ".bak")
    backup_tmp_path = config_path.with_name(f"{config_path.name}.bak.tmp-{now_ms()}")
    try:
        with tmp_path.open("w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        with backup_tmp_path.open("wb") as backup_handle:
            backup_handle.write(config_path.read_bytes())
            backup_handle.flush()
            os.fsync(backup_handle.fileno())
        os.replace(backup_tmp_path, backup_path)
        os.replace(tmp_path, config_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        backup_tmp_path.unlink(missing_ok=True)
        raise
    return backup_path


def back_fill_model_limits(
    config_path: Path,
    *,
    non_interactive: bool,
    dry_run: bool = False,
    input_fn: Callable[[str], str] | None = None,
    answers: dict[str, str] | None = None,
    probe: ContextLengthProbe | None = None,
) -> BackFillReport:
    """检查 config.yaml 条目能力字段缺项并交互回填（写前备份，中止不动盘）。

    流程：读文件（loader 纯函数——解析失败即失败返回）→ :func:`judge_back_fill`
    只读裁决（三种模式共用的同一个裁决函数——``llm`` 段 mapping、缺项
    检测、无缺项时整段经加载器校验、缺口条目之外的缺陷、全部缺口条目
    统一不可修复预检（每个缺口条目再按补齐后的形态原位复判——缺的最大
    输出依次以 0 与最小可生成值（缺省 ``max_tokens``，未设置时 1）为
    候选拷贝裁决，首个被加载器接受的候选即放行、全部候选被拒即拒绝）；
    拒绝或无缺项即按裁决返回——dry-run 与非交互模式
    因此同样被不可修复条目拦下，问询之前的全部中止理由集中在裁决一处）
    → dry-run
    只报告（不查端点、不问询、不写任何文件）→ 非交互失败返回清单（不查
    端点）→ 端点查证（逐条目
    一次 ``GET /v1/models`` 读 ``max_model_len``；目标端点 / 模型名读取
    自条目规则产出的条目对象——去除首尾空白等，与运行时读取同形；
    探测异常或结果数量不符按「全部未报告」降级，向导不被打断）→ 打印
    查证提示与逐条目查证结果 → 逐字段问询（``max_context_length`` 在端点报告时以报告值预填
    ——回车（空应答）采用、整数覆盖；其余照旧；注入模式取 ``answers``；
    单字段非整数就地重询，上限内未得到整数即中止）→ 整条目按注册表规则
    校验（预检已拦下能力字段之外的失败，仅能力字段问题的失败整条目
    重询，连续上限轮不过即中止；预填值在重询轮再次提供）→ 渲染 →
    以渲染文本整段经加载器校验 → 临时文件 + fsync → 备份（经自身临时
    文件原子换名）→ ``os.replace`` 原子换名（写回 ``OSError`` 以失败报告
    返回——原文件不动、不留临时文件）。

    Args:
        config_path: 目标 config.yaml 路径（备份写在同目录
            ``config.yaml.bak``，覆盖旧备份）。
        non_interactive: 非交互模式（发现缺项即失败返回清单，不问询）。
        dry_run: 与真实运行同一裁决（:func:`judge_back_fill`——缺口之外的
            缺陷与任何数值都无法修复的条目同样拒绝），通过则只报告缺项；
            不查端点、不问询、不写任何文件。
        input_fn: 文本输入函数注入点（默认 ``input``；注入模式下仅承载
            提示文本送达——应答以 ``answers`` 为准，不触碰 stdin）。
        answers: 注入式应答（键 ``"{条目名}.{字段名}"``；``max_context_length``
            空串在端点报告时取预填值；缺席键 = 该条目未填满，整轮中止
            并返回清单）。
        probe: 端点查证通道注入点（缺省为向全部缺口条目端点发起的真实
            查询；测试注入替代实现以保持零出站）。

    Returns:
        :class:`BackFillReport`（中止 / 拒绝路径 ``written=False`` 且文件
        与备份均未动；写回 I/O 失败路径原文件字节不变——``.bak`` 可能已
        刷新为写前同内容快照）。
    """
    if not config_path.is_file():
        return BackFillReport(
            ok=True, gaps=(), written=False, message="config.yaml 不存在，跳过能力字段回填"
        )

    try:
        data = load_config_structures(config_path)
    except BusinessException as exc:
        return _unreadable_file_report(exc)

    # 三种模式共用的只读裁决（:func:`judge_back_fill` 的本体——裁决与
    # 缺口配对出自同一次收集）：拒绝或无缺项即按裁决返回——dry-run 与
    # 非交互模式同样被不可修复条目拦下。
    verdict, gap_pairs = _judge_back_fill(data, config_path=config_path)
    if not verdict.ok or not verdict.gaps:
        return verdict

    gaps = verdict.gaps
    gap_list = "\n".join(gap.describe() for gap in gaps)

    if dry_run:
        return BackFillReport(
            ok=True,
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

    # 端点查证（首问之前，全部条目一次完成）：逐条目目标按
    # 发现序构造——base_url / model / api_key_env 读取自条目规则校验后
    # 的条目对象（条目模型去除首尾空白，与运行时读取同形），密钥经
    # resolve_entry_api_key 以运行时兜底解析（免鉴权条目不读兜底）；
    # 探测通道异常或结果数量不符一律按「全部未报告」降级——向导不被
    # 端点问题打断。
    fallback_api_key = _runtime_fallback_api_key()
    targets: list[CatalogTarget] = []
    for gap, raw_entry in gap_pairs:
        entry = _endpoint_entry(gap.section, raw_entry)
        targets.append(
            CatalogTarget(
                base_url=entry.base_url,
                model=entry.model,
                api_key=resolve_entry_api_key(
                    entry.api_key_env,
                    fallback_api_key=fallback_api_key,
                ),
            )
        )
    probe_fn = probe if probe is not None else fetch_context_lengths
    try:
        probes = list(probe_fn(targets))
    except Exception as exc:
        probes = [
            CatalogProbe(None, CatalogOutcome.PROBE_FAILED, type(exc).__name__)
            for _target in targets
        ]
    if len(probes) != len(targets):
        probes = [
            CatalogProbe(None, CatalogOutcome.PROBE_FAILED, "探测结果数量与条目数不符")
            for _target in targets
        ]

    _print_info(_LOOKUP_HINT)
    for (gap, _raw_entry), probe_result in zip(gap_pairs, probes, strict=True):
        _print_info(_probe_result_line(gap, probe_result))
    read_line = input_fn if input_fn is not None else input
    prefills = [
        probe_result.context_length
        if probe_result.outcome is CatalogOutcome.REPORTED
        else None
        for probe_result in probes
    ]

    for index, (gap, raw_entry) in enumerate(gap_pairs):
        context_prefill = prefills[index]
        completed = False
        abort_reason = ""
        for _round in range(_LIMIT_PROMPT_MAX_ATTEMPTS):
            round_values: dict[str, int] = {}
            unfilled = False
            aborted_key = ""
            for key in gap.missing:
                prefill = context_prefill if key == "max_context_length" else None
                prompt_text = f"{gap.section} · {gap.display_name} · {key}"
                if prefill is not None:
                    prompt_text = (
                        f"{prompt_text} [端点报告 {prefill}：回车采用，或输入其它整数]"
                    )
                value: int | None = None
                absent = False
                for _attempt in range(_LIMIT_PROMPT_MAX_ATTEMPTS):
                    raw_answer = _read_answer(
                        read_line,
                        input_fn,
                        answers,
                        prompt_text,
                        f"{gap.name}.{key}",
                    )
                    if raw_answer is None:
                        absent = True
                        break
                    if prefill is not None and not raw_answer.strip():
                        value = prefill
                        break
                    parsed = _parse_int_or_none(raw_answer)
                    if parsed is None:
                        _print_info(f"值必须是整数，请重新输入（{key}）。")
                        continue
                    value = parsed
                    break
                if absent:
                    unfilled = True
                    break
                if value is None:
                    aborted_key = key
                    break
                round_values[key] = value
            if unfilled:
                abort_reason = (
                    "应答缺席（注入模式）或输入流结束（交互模式），"
                    "以下条目未能填满能力字段，已中止（未写盘）：\n"
                    f"  - {gap.describe()}"
                )
                break
            if len(round_values) < len(gap.missing):
                abort_reason = (
                    f"非整数输入达到 {_LIMIT_PROMPT_MAX_ATTEMPTS} 次重试上限，"
                    "已中止（未写盘）：\n"
                    f"  - {gap.describe()}\n  字段：{aborted_key}"
                )
                break
            for key, value in round_values.items():
                raw_entry[key] = value
            try:
                _validate_entry(gap.section, raw_entry)
            except ValidationError as exc:
                # 预检已拦下能力字段之外的全部失败面——此处失败只剩能力
                # 字段的值与规则问题：整条目重询（上限轮后中止）。
                for key in round_values:
                    raw_entry.pop(key, None)
                abort_reason = (
                    "条目补齐后未通过注册表校验，已中止（未写盘）：\n"
                    f"  - {gap.describe()}\n"
                    f"  原因：{format_validation_reason(exc, 300)}"
                )
                _print_info(
                    f"条目校验未通过，请重新输入该条目（原因：{format_validation_reason(exc, 200)}）。"
                )
                continue
            completed = True
            break
        if not completed:
            return _abort_report(gaps, abort_reason)

    # 全部缺项补齐：渲染后以「将要写盘的文本」整段经加载器校验——渲染
    # 产物仍是加载器拒绝的形态时不写盘（向导不以「配置已保存」收尾一个
    # loader 不认的文件）。
    content = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    try:
        parse_llm_config_section(yaml.safe_load(content), source=str(config_path))
    except BusinessException as exc:
        return _abort_report(
            gaps, f"补齐后 config.yaml 仍未通过加载器校验：{_describe_rejection(exc)}"
        )

    try:
        backup_path = _atomic_write_with_backup(config_path, content)
    except OSError as exc:
        return _abort_report(
            gaps,
            "config.yaml 原子写回失败（原文件字节不变、无临时文件残留）：\n"
            f"  原因：{type(exc).__name__}: {exc}",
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
