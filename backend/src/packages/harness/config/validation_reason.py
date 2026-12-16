"""校验/解析异常的原因收敛（公共纯函数）。

``format_validation_reason`` 把 pydantic 校验异常收敛为「定位: 原因」分号清单
（有界截断）；``format_yaml_error`` 把 YAML 解析异常（``MarkedYAMLError``）收敛
为「解析器原话 + 标记位置」多行文本——文本只由异常自身字段构造，从不读标记
持有的缓冲区（``get_snippet`` / ``str(mark)`` 会带出错行的内容），且五个点名
文件内 token 的短语只写固定原话、丢掉解析器从文件中读出的名字；
``yaml_failure_reason`` 对 ``yaml.safe_load`` 抛出的一切给出收敛原因——带标记
的解析错误按位置渲染、其余 ``YAMLError`` 保留全文、异类异常只以类名点名
（绝不携带其文本）；``rejection_reason`` / ``rejection_cause`` 按异常类别给出
loader 包装面的拒绝文案与其 cause——pydantic 校验异常的文本即全部信息（文案
不复读校验器的输入、异常链不再复读原文），其余异常保留 ``str(exc)`` 与原
cause（YAML 解析异常不再经过此二者——各解析点经 ``yaml_failure_reason``
以上报并截断 cause）。``compose_refusal`` 把规则句与 ``details`` 定位键合成
一条拒绝消息（entries 点名清单 + 回退链原因 + 键值对）——loader 的 ``llm``
段拒绝点与配置向导的拒绝渲染共用同一合成器，终端一行即完整诊断、向导不再
重复渲染。消费方：loader 自身的 ``details`` 渲染、配置聚合器
构造期的启动拒绝（``models`` 的单例守卫）与配置向导的能力字段回填
（中止 / 重询原因面）——models 不能反向导入 loader（loader 导入 models），
故物理定义落在本模块，loader 经导入转出保持既有
``loader.format_validation_reason`` 解析路径。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

import yaml
from pydantic import ValidationError

__all__ = [
    "compose_refusal",
    "format_validation_reason",
    "format_yaml_error",
    "rejection_cause",
    "rejection_reason",
    "yaml_failure_reason",
]

#: pydantic 校验异常原因文本的字符上限（loader 包装既有口径——保持不变）。
_VALIDATION_REASON_LIMIT: Final[int] = 2000

#: ``compose_refusal`` 以 ``<key>=<value>`` 形态逐项附入括号的结构键
#: （:func:`parse_model_entry` 结构拒绝的定位键，``index`` 由 loader 在
#: re-raise 前补入；规则句本身经 ``details["reason"]`` 进入消息，不在键值对之列）。
_DETAIL_RENDER_KEYS: Final[tuple[str, ...]] = ("entry", "index", "invalid_roles", "got")

#: ``entries`` 点名清单随拒绝消息列出的条目上限（超出的部分以计数句收尾）。
_ENTRY_RENDER_LIMIT: Final[int] = 10

#: 五个以「固定原话 + 空格 + 引号内 token」构造的 pyyaml 短语 → 原话收尾的
#: 固定尾巴（无尾为 ``None``）。pyyaml 以 ``repr`` 拼接 token（单引号或双引号
#: 皆有可能），故开头按「原话 + 空格」（不含引号字符）判定；尾巴（如重复
#: 锚点的 ``; first occurrence``）位于引号之后，按行尾判定。
_TOKEN_PHRASES: Final[tuple[tuple[str, str | None], ...]] = (
    ("found undefined alias ", None),
    ("found duplicate anchor ", "; first occurrence"),
    ("could not determine a constructor for the tag ", None),
    ("duplicate tag handle ", None),
    ("found undefined tag handle ", None),
)

#: 解析器异类异常 reason 的前缀（后接异常类名——文本绝不入 reason）。
_PARSER_RAISED_PREFIX: Final[str] = "YAML 解析器抛出 "


def format_validation_reason(exc: ValidationError, limit: int) -> str:
    """把 pydantic ``ValidationError`` 收敛为「定位: 原因」分号清单（有界截断）。

    逐条取 ``exc.errors()`` 的 ``loc``（点号拼接——模型级规则 loc 为空元组，
    记为「条目」）与 ``msg``——不携带 pydantic 的说明 URL，缺失字段与规则
    违反的每个位置都逐一命名。公共纯函数：loader 自身的 ``details`` 渲染
    与非运行时消费方（配置向导的能力字段回填——中止 / 重询原因面）共用，
    保证两处拒绝文案同源不漂移。

    Args:
        exc: pydantic 校验异常。
        limit: 结果字符串上限（字符数）。

    Returns:
        有界的原因清单文本。
    """
    return "; ".join(
        f"{'.'.join(str(part) for part in error['loc']) or '条目'}: {error['msg']}"
        for error in exc.errors()
    )[:limit]


def compose_refusal(rule: str, details: Mapping[str, object]) -> str:
    """把规则句与 ``details`` 定位键合成一条拒绝消息（纯函数——只读这些键）。

    部件按固定次序：``entries`` 逐条 ``#<index> <name>: <reason>``（至多
    :data:`_ENTRY_RENDER_LIMIT` 条，超出的以「另有 N 个条目未列出」收尾）；
    ``multimodal_fallback`` 的 ``reason``；:data:`_DETAIL_RENDER_KEYS` 各键
    以 ``<key>=<value>`` 附入（缺席或值为 ``None`` 的键跳过）。无任何部件时
    即规则句本身；否则 ``rule（parts）``。只读条目名、下标、类型名与角色名
    ——提交值（URL、密钥、采样参数等）永不进入消息。loader 的 ``llm`` 段
    拒绝点与配置向导的拒绝渲染共用本函数：两处文案同源不漂移，同一段拒绝
    只渲染一次。

    Args:
        rule: 规则句（``details["reason"]`` 的字面）。
        details: 拒绝异常携带的定位键（缺失或为空 mapping 时即规则句）。

    Returns:
        可直接上屏 / 落报告的拒绝消息。
    """
    parts: list[str] = []
    entries = details.get("entries")
    if isinstance(entries, list):
        rendered = [
            f"#{item.get('index')} {item.get('name')}: {item.get('reason')}"
            for item in entries
            if isinstance(item, dict)
        ]
        if rendered:
            overflow = len(rendered) - _ENTRY_RENDER_LIMIT
            listed = rendered[:_ENTRY_RENDER_LIMIT]
            if overflow > 0:
                listed.append(f"另有 {overflow} 个条目未列出")
            parts.append("entries: " + "; ".join(listed))
    fallback = details.get("multimodal_fallback")
    if isinstance(fallback, dict) and fallback.get("reason"):
        parts.append(f"multimodal_fallback: {fallback.get('reason')}")
    for key in _DETAIL_RENDER_KEYS:
        value = details.get(key)
        if value is None:
            continue
        parts.append(f"{key}={value}")
    if not parts:
        return rule
    return f"{rule}（{'; '.join(parts)}）"


def _mark_place(mark: yaml.error.Mark) -> str:
    """把标记渲染为其位置行（与 pyyaml ``Mark.__str__`` 的位置半行同形）。

    两空格 + ``in "<name>"`` + line / column（各自 +1）+ 行尾冒号——与
    pyyaml 自写的位置行逐字符同形；``get_snippet`` 不调用，标记持有的
    缓冲区内容（出错行的文本）不入结果。

    Args:
        mark: pyyaml 错误标记（name / line / column 取自其字段）。

    Returns:
        位置行文本（``  in "<unicode string>", line L, column C:`` 形态）。
    """
    return f'  in "{mark.name}", line {mark.line + 1}, column {mark.column + 1}:'


def _phrase_without_token(line: str) -> str:
    """把点名文件内 token 的解析器短语写作不带该名字的固定原话。

    行首命中 :data:`_TOKEN_PHRASES` 的某个原话（含尾随空格、不含引号字符
    ——pyyaml 的 ``repr`` 可能取单引号或双引号）时，只写原话（去尾随空格），
    行尾命中该短语的固定尾巴时再接上尾巴；其余行原样返回。解析器读出的
    token（别名 / 锚点 / tag / tag handle——操作员写在文件里的值）因此
    从不入渲染文本。

    Args:
        line: pyyaml 的一行原话（context 或 problem）。

    Returns:
        去 token 后的原话，或原行本身（未命中任何短语时）。
    """
    for opener, tail in _TOKEN_PHRASES:
        if line.startswith(opener):
            stripped = opener.rstrip()
            if tail is not None and line.endswith(tail):
                return stripped + tail
            return stripped
    return line


def format_yaml_error(exc: yaml.error.MarkedYAMLError) -> str:
    """把 YAML 解析异常收敛为「解析器原话 + 标记位置」多行文本。

    行序与取舍与 pyyaml ``MarkedYAMLError.__str__`` 一致：context；context
    标记的位置（problem 缺失、problem 标记缺失，或两标记的 name / line /
    column 任一不同时才写——与 pyyaml 同规则）；problem；problem 标记的
    位置；note。与 ``str(exc)`` 的两处差别：标记只写位置、不追加
    ``get_snippet()`` 的缓冲区摘录——出错行的内容因此从不进入文本，密钥
    即使写在出错行上也不会随拒绝外泄；context 与 problem 经
    :func:`_phrase_without_token` 去 token——五个点名文件内 token 的短语
    （未定义别名 / 重复锚点 / 未知 tag / 重复与未定义 tag handle）只写固定
    原话，解析器读出的名字不入文本。

    Args:
        exc: pyyaml 标记型解析异常（ScannerError / ParserError /
            ComposerError / ConstructorError）。

    Returns:
        多行文本（行以换行符连接——解析器原话与各标记的位置行）。
    """
    lines: list[str] = []
    if exc.context is not None:
        lines.append(_phrase_without_token(exc.context))
    if exc.context_mark is not None and (
        exc.problem is None
        or exc.problem_mark is None
        or exc.context_mark.name != exc.problem_mark.name
        or exc.context_mark.line != exc.problem_mark.line
        or exc.context_mark.column != exc.problem_mark.column
    ):
        lines.append(_mark_place(exc.context_mark))
    if exc.problem is not None:
        lines.append(_phrase_without_token(exc.problem))
    if exc.problem_mark is not None:
        lines.append(_mark_place(exc.problem_mark))
    if exc.note is not None:
        lines.append(exc.note)
    return "\n".join(lines)


def yaml_failure_reason(exc: Exception) -> str:
    """对 ``yaml.safe_load`` 抛出的一切给出收敛原因（解析点专用规则）。

    带标记的解析错误经 :func:`format_yaml_error` 渲染（解析器原话去 token
    + 位置，不带出错行的内容）；其余 ``YAMLError``（如 ``ReaderError``——
    写编解码器或字符码与位置，无行）保留 ``str(exc)``；异类异常（解析器
    内部放出的 ``KeyError`` / ``ValueError`` / ``AttributeError`` 等）只写
    「前缀 + 类名」——其文本可能由解析器以读出的值构造（``!!bool`` /
    ``!!int`` / ``!!float`` 之后的值即如此），故一律不入 reason。安全加载
    并不总以 ``YAMLError`` 失败，故解析点不得按异常类别分治，一律经本
    函数取文案，且拒绝一律 ``from None``（cause 不保留）。

    Args:
        exc: ``yaml.safe_load`` 抛出的任意异常。

    Returns:
        收敛后的原因文本（不带出错行、不带解析器读出的名字；pyyaml 原话
        点名的单个字符照旧）。
    """
    if isinstance(exc, yaml.error.MarkedYAMLError):
        return format_yaml_error(exc)
    if isinstance(exc, yaml.YAMLError):
        return str(exc)
    return f"{_PARSER_RAISED_PREFIX}{type(exc).__name__}"


def rejection_reason(exc: Exception) -> str:
    """按异常类别给出 loader 包装面的拒绝文案（消息与 ``details`` 同源不漂移）。

    pydantic ``ValidationError`` 经 :func:`format_validation_reason` 收敛
    （上限 :data:`_VALIDATION_REASON_LIMIT`——其文本会在错误旁重复校验器的
    输入）；其余异常取 ``str(exc)``。YAML 解析异常不再经过本函数——各
    解析点经 :func:`yaml_failure_reason` 收敛并截断 cause。

    Args:
        exc: 待收敛的原始异常。

    Returns:
        拒绝文案文本。
    """
    if isinstance(exc, ValidationError):
        return format_validation_reason(exc, _VALIDATION_REASON_LIMIT)
    return str(exc)


def rejection_cause(exc: Exception) -> Exception | None:
    """按异常类别给出 loader 包装面拒绝异常的 cause（``raise … from`` 实参）。

    pydantic ``ValidationError`` 返 ``None``——其文本在错误旁重复校验器的
    输入，启动失败时异常链会整条打到终端（Starlette 把它格式化进
    ``lifespan.startup.failed``，uvicorn 原样记日志），留 cause 等于把同一
    内容再送一遍；其余异常返回原异常本身——保留定位链。YAML 解析异常不再
    经过本函数——各解析点的拒绝一律 ``from None``。

    Args:
        exc: 待判定的原始异常。

    Returns:
        ``None``（校验异常）或原异常本身。
    """
    if isinstance(exc, ValidationError):
        return None
    return exc
