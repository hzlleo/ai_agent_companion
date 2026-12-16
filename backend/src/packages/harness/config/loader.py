"""config.yaml + extensions_config.json 运行时加载器（分层加载 + 热重载地基）。

在 app lifespan 启动序列（见 ``app/main.py``）最先调用 ``load_all_config()``，将
config.yaml 的 ``llm`` 段（模型注册表 / 角色绑定 / 条件路由策略 /
多模态回退链）与
extensions_config.json 的 ``tools`` 加载到进程内运行时状态：

    - ``runtime_llm_config``   —— :class:`LlmConfig`（llm 段解析结果）
    - ``extensions_config``    —— :class:`ExtensionsConfig`（工具清单）
    - 模型解析器全局索引重建   —— ``rebuild_model_resolver``
    - 多模态回退链记录         —— ``record_multimodal_fallback``

分层加载链（优先级从低到高）::

    代码默认值（Field default）
        ↓
    .env 文件（pydantic-settings，Settings 各分节 env_prefix）
        ↓
    进程环境变量（pydantic-settings 语义：env 优先于 .env）
        ↓
    config.yaml / extensions_config.json（结构化面：llm 模型注册表 /
    工具清单——与 env 面不重叠，互不覆盖）

文件缺失为合法状态（debug 日志，保持默认值——首次部署 / 测试 scratch
CWD）；文件存在但解析失败为 ``CONFIG_INVALID`` fail loud（半生效配置
不可审计）。

纯函数入口：``load_config_structures``（读文件 + 顶层结构检查）、
``parse_config_text``（文本解析 + 顶层结构检查——前者的解析半程，供持有
文本的调用方复用）与 ``parse_llm_config_section``（``llm`` 段解析）为零
全局状态的公共解析面——非运行时消费方（配置向导的能力字段回填）复用
同一套读取与解析规则，不触碰运行时状态。

热重载地基：``register_reload_callback`` 注册重载后回调（轻量状态重置），
``load_all_config`` 每次完成即通知全部回调——重资源（引擎 / 池）重建由
app 层 lifespan 装配时按需接线，本模块只提供通知机制。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NoReturn

import yaml
from loguru import logger
from pydantic import ValidationError

from packages.harness.config.model_entry import (
    SUPPORTED_MODEL_ROLES,
    LlmModelEntry,
    parse_model_entry,
)
from packages.harness.config.model_resolver import (
    rebuild_model_resolver,
    reset_route_policy_warning,
)
from packages.harness.config.models import (
    ExtensionsConfig,
    LlmConfig,
    MultimodalFallbackConfig,
    Settings,
)
from packages.harness.config.multimodal_fallback_loader import record_multimodal_fallback
from packages.harness.config.validation_reason import (
    compose_refusal,
    format_validation_reason,
    rejection_cause,
    rejection_reason,
    yaml_failure_reason,
)
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.core.logging import setup_logging
from packages.harness.llm.default_endpoint import (
    DEFAULT_ENDPOINT_ENTRY_NAME,
    build_default_endpoint_entry,
    build_runtime_endpoint_config,
    is_partially_configured,
    log_incomplete_default_endpoint_once,
)
from packages.harness.llm.intimate_models import IntimateChannelConfig
from packages.harness.llm.route_policy_models import RoutePolicyModel

__all__ = [
    "KNOWN_TOP_LEVEL_SECTIONS",
    "LLM_SECTION_KEY",
    "SEARCH_SECTION_KEY",
    "runtime_llm_config",
    "extensions_config",
    "load_config_yaml",
    "load_config_structures",
    "parse_config_text",
    "parse_llm_config_section",
    "format_validation_reason",
    "load_extensions_config",
    "load_all_config",
    "register_reload_callback",
    "reset_config_runtime_state",
    "setup_logging_from_settings",
    "get_loaded_config_yaml_path",
    "apply_llm_config_to_runtime",
]

#: config.yaml 默认发现路径（CWD 相对——app 层从 backend/ 目录启动；
#: 测试经 ``load_all_config(config_dir=tmp_path)`` 显式注入）。
_CONFIG_YAML_PATH = Path("config.yaml")
#: extensions_config.json 默认发现路径。
_EXTENSIONS_JSON_PATH = Path("extensions_config.json")

#: config.yaml 的 llm 段键（本模块解析面——单一真源）。
LLM_SECTION_KEY: str = "llm"
#: config.yaml 的 search 段键（搜索域加载器消费——单一真源）。
SEARCH_SECTION_KEY: str = "search"
#: config.yaml 中由本进程解析的顶层段集合。``llm`` 段由本模块解析；
#: ``search`` 段由 :mod:`packages.harness.config.search_registry` 独立
#: 加载（同一文件、各自的管理面与热重建路径）——两段都不算未知键。
#: 白名单、未知键告警文案与各段加载器的键名均派生自本常量，避免多处硬编码。
KNOWN_TOP_LEVEL_SECTIONS: frozenset[str] = frozenset(
    {LLM_SECTION_KEY, SEARCH_SECTION_KEY}
)

#: 配置热重载回调注册表（load_all_config 完成后通知）。
_reload_callbacks: list[Callable[[], None]] = []

# ---------------------------------------------------------------------------
# 运行时状态（loader 单一真源；测试经 reset_config_runtime_state 复位）
# ---------------------------------------------------------------------------

#: llm 段解析结果（模型注册表 + 角色绑定 + 多模态回退链）。
runtime_llm_config: LlmConfig = LlmConfig()

#: extensions_config.json 解析结果（工具清单）。
extensions_config: ExtensionsConfig = ExtensionsConfig()

#: 最近一次成功加载使用的 config.yaml 路径（注册表管理服务
#: ``registry_admin`` 写路径消费——
#: 管理面原子持久化必须落在进程实际加载的同一文件上；None = 尚未加载）。
_loaded_config_yaml_path: Path | None = None


def register_reload_callback(cb: Callable[[], None]) -> None:
    """注册配置热重载回调（在 ``load_all_config`` 完成后调用）。

    Args:
        cb: 无参同步回调。仅做轻量状态重置，避免阻塞；重资源重建应在
            下次使用时惰性完成。
    """
    _reload_callbacks.append(cb)
    logger.debug("已注册配置热重载回调: {}", getattr(cb, "__name__", repr(cb)))


def _notify_reload_callbacks() -> None:
    """通知全部已注册回调：配置已重载。

    单个回调失败仅记录日志，不阻塞后续回调与加载主流程。
    """
    for cb in _reload_callbacks:
        try:
            cb()
        except Exception as exc:  # best-effort: 单回调失败不影响其他回调
            logger.opt(exception=True).warning(
                "配置热重载回调执行失败 (cb={}): {}",
                getattr(cb, "__name__", repr(cb)),
                exc,
            )


def _raise_config_invalid(source: str, exc: Exception) -> NoReturn:
    """把非解析点的解析/校验异常包装为 ``CONFIG_INVALID`` 业务异常并抛出。

    pydantic 的 ``ValidationError`` 经 :func:`format_validation_reason` 收敛
    为「位置: 规则」清单（上限 2000 字符）：pydantic 自身文本会在错误旁重复
    校验器的输入——被校验值的头尾都在——校验器内部的拒绝文案再干净，也无法
    单独把值挡在启动期报错之外；规则以「在哪里失败、说了什么」上报，且以
    ``from None`` 截断异常链（其文本经 Starlette / uvicorn 的启动失败
    traceback 整条打到终端，留 cause 等于把同一内容再送一遍）。

    YAML 解析器的失败不再经过本包装——:func:`parse_config_text` 的解析半程
    经 :func:`_raise_yaml_invalid` 由解析点上报：按出错位置与解析器的问题
    渲染，不带出错行、不带解析器从文件中读出的名字，异常链一律截断。今天
    到达本包装的是：pydantic ``ValidationError``（收敛文案、无 cause）；及
    其余调用点的读文件失败、JSON 解析错误与本模块构造的 ``ValueError``
    （顶层结构非 mapping 等——自身文本，cause 保留以便定位）。

    Args:
        source: 配置来源描述（文件路径等）。
        exc: 原始异常。

    Raises:
        BusinessException: 携带来源与原因的 ``CONFIG_INVALID`` 业务异常
            （校验异常的异常链被截断，其余异常保留原链）。
    """
    reason = rejection_reason(exc)
    raise BusinessException(
        code=ErrorCode.CONFIG_INVALID,
        details={"source": source, "reason": reason},
        message=f"配置解析失败（{source}）: {reason}",
    ) from rejection_cause(exc)


def _raise_yaml_invalid(source: str, exc: Exception) -> NoReturn:
    """把 ``yaml.safe_load`` 抛出的一切包装为 ``CONFIG_INVALID`` 并抛出（解析点专用）。

    原因经 :func:`yaml_failure_reason` 收敛：带标记的解析错误按出错位置与
    解析器的问题渲染（不带出错行、不带解析器读出的名字），其余
    ``YAMLError`` 保留全文，异类异常只以类名点名；拒绝一律 ``from None``
    ——安全加载并不总以 ``YAMLError`` 失败，凡 ``safe_load`` 抛出的都算
    解析器的失败，其文本或原文都不随异常链复读。

    Args:
        source: 配置来源描述（文件路径——进入 ``details`` 与包装文案）。
        exc: ``yaml.safe_load`` 抛出的任意异常。

    Raises:
        BusinessException: 携带来源与原因的 ``CONFIG_INVALID`` 业务异常
            （异常链一律截断）。
    """
    reason = yaml_failure_reason(exc)
    raise BusinessException(
        code=ErrorCode.CONFIG_INVALID,
        details={"source": source, "reason": reason},
        message=f"配置解析失败（{source}）: {reason}",
    ) from None


def parse_config_text(text: str, *, source: str) -> dict[str, object]:
    """将 config.yaml 文本解析为顶层 mapping（纯函数——零全局状态、零日志）。

    :func:`load_config_structures` 的解析半程：YAML 解析与顶层结构检查
    在此，供持有文本的调用方（配置向导裁决「将要写盘的文本」）复用同一
    解析与异常包装行为。YAML 解析失败由解析点经 :func:`_raise_yaml_invalid`
    上报——按出错位置与解析器的问题，绝不出错行、绝不带解析器从文件中
    读出的名字，且不保留 cause。

    Args:
        text: config.yaml 文本（UTF-8 解码后的内容）。
        source: 配置来源描述（文件路径——进入错误 ``details`` 与包装文案）。

    Returns:
        顶层 mapping（空文本 → 空 dict）。

    Raises:
        BusinessException: YAML 解析失败（解析点规则——位置 + 解析器问题，
            无 cause）或顶层结构非 mapping（``CONFIG_INVALID``——携带来源
            与原因）。
    """
    try:
        data = yaml.safe_load(text)
    except Exception as exc:
        _raise_yaml_invalid(source, exc)

    if data is None:
        return {}
    if not isinstance(data, dict):
        _raise_config_invalid(
            source, ValueError(f"顶层结构非 mapping（实际 {type(data).__name__}）")
        )
    return data


def load_config_structures(config_path: Path) -> dict[str, object]:
    """读取 config.yaml 并返回顶层 mapping（纯函数——零全局状态、零日志）。

    文件读取在此，YAML 解析与顶层结构检查交由 :func:`parse_config_text`
    完成（解析规则与异常包装同形）。

    Args:
        config_path: 目标 config.yaml 路径（文件必须存在）。

    Returns:
        顶层 mapping（空文件 → 空 dict）。

    Raises:
        BusinessException: 读取 / YAML 解析失败或顶层结构非 mapping
            （``CONFIG_INVALID``——携带来源与原因）。
    """
    try:
        raw_text = config_path.read_text(encoding="utf-8")
    except Exception as exc:
        _raise_config_invalid(str(config_path), exc)
    return parse_config_text(raw_text, source=str(config_path))


def parse_llm_config_section(data: Mapping[str, object], *, source: str) -> LlmConfig:
    """解析顶层 mapping 的 ``llm`` 段为 :class:`LlmConfig`（纯函数）。

    与 :func:`load_config_yaml` 共享同一解析与异常包装行为，但不读写
    任何运行时状态——供非运行时消费方（配置向导的能力字段回填）校验
    「盘上文件能否被加载器接受」。

    Args:
        data: config.yaml 顶层 mapping（``llm`` 键缺失 / 为 None 视为空段）。
        source: 配置来源描述（文件路径——进入错误 ``details`` 与包装文案）。

    Returns:
        解析后的 :class:`LlmConfig`。

    Raises:
        BusinessException: ``llm`` 段结构非法或模型条目校验失败
            （``CONFIG_INVALID``）原样上抛；其余解析异常包装为
            ``CONFIG_INVALID``。
    """
    llm_section = data.get(LLM_SECTION_KEY)
    if llm_section is None:
        llm_section = {}
    if not isinstance(llm_section, dict):
        _raise_config_invalid(source, ValueError("llm 段结构非 mapping"))

    try:
        return _parse_llm_section(llm_section, source=source)
    except BusinessException:
        raise
    except Exception as exc:
        _raise_config_invalid(source, exc)


def load_config_yaml(
    path: Path | None = None,
    *,
    config_dir: Path | None = None,
    intimate_config: IntimateChannelConfig | None = None,
) -> LlmConfig:
    """加载 config.yaml，解析 ``llm`` 段并更新运行时状态。

    解析成功后：更新 ``runtime_llm_config``、重建模型解析器索引与路由
    状态（策略 + 内置亲密通道；配置齐全的默认端点 env 面在此追加兜底
    条目 ``llm-default-endpoint``——只承接注册表未绑定的角色）、记录
    多模态回退链。文件缺失为合法状态：默认端点配置齐全时以空注册表 +
    兜底条目重建解析器（亲密通道配置同样写入），否则解析器保持原样。
    读取与结构检查、``llm`` 段
    解析分别委托给 :func:`load_config_structures` /
    :func:`parse_llm_config_section`（两者均零全局状态）；本函数只保留
    文件缺失分支、未知顶层键告警与运行时写回。

    Args:
        path: 显式文件路径（优先）。
        config_dir: 配置目录（``path`` 未给时拼接 ``config.yaml``）；
            两者均未给时用 CWD 相对默认路径。
        intimate_config: 内置亲密通道配置（None = 按 ``LLM_INTIMATE_*``
            env 现场构造——与网关缺省形态一致）。

    Returns:
        解析后的 :class:`LlmConfig`（未加载文件时返回当前运行时值）。

    Raises:
        BusinessException: 文件存在但 YAML 解析失败 / 结构非法 / 模型
            条目校验失败，或默认端点 env 面非法 / 能力字段不一致（无文件
            时同样裁决）——``CONFIG_INVALID``。
    """
    global runtime_llm_config, _loaded_config_yaml_path

    yaml_path = path or (config_dir / "config.yaml" if config_dir else _CONFIG_YAML_PATH)
    if not yaml_path.is_file():
        logger.debug("config.yaml 不存在 (path={})，跳过加载", yaml_path)
        # 文件缺失为合法状态：仍记录解析路径——注册表管理写路径
        # （``registry_admin``）在
        # 首次部署（尚无 config.yaml）时经本路径创建该文件。
        _loaded_config_yaml_path = yaml_path
        # 无注册表文件的部署以默认端点 env 面兜底：配置齐全即以空注册表
        # + 兜底条目重建解析器（亲密通道配置随之写入，与有文件时同一
        # 形态）；未配置 / 半配置时解析器保持原样。
        endpoint_config = build_runtime_endpoint_config()
        if is_partially_configured(endpoint_config):
            log_incomplete_default_endpoint_once(endpoint_config)
        default_entry = build_default_endpoint_entry(endpoint_config)
        if default_entry is not None:
            rebuild_model_resolver(
                [default_entry],
                {},
                route_policies=(),
                intimate_config=(
                    intimate_config if intimate_config is not None else IntimateChannelConfig()
                ),
            )
        return runtime_llm_config

    data = load_config_structures(yaml_path)

    unknown_top_keys = [key for key in data if key not in KNOWN_TOP_LEVEL_SECTIONS]
    if unknown_top_keys:
        logger.warning(
            "config.yaml 含未识别的顶层键（已忽略，仅解析 {} 段）: {}",
            " / ".join(sorted(KNOWN_TOP_LEVEL_SECTIONS)),
            unknown_top_keys,
        )

    config = parse_llm_config_section(data, source=str(yaml_path))

    runtime_llm_config = config
    _loaded_config_yaml_path = yaml_path
    _rebuild_runtime_resolver(config, intimate_config=intimate_config)
    record_multimodal_fallback(config.multimodal_fallback)
    logger.info(
        "config.yaml 已加载: {} 个模型条目, 已绑定角色={}, 条件路由策略={}, "
        "回退链(local={}, remote={})",
        len(config.models),
        sorted(config.role_bindings) or "(按条目声明)",
        len(config.route_policies),
        config.multimodal_fallback.local.name if config.multimodal_fallback.local else "(无)",
        config.multimodal_fallback.remote.name if config.multimodal_fallback.remote else "(无)",
    )
    return config


def _rebuild_runtime_resolver(
    config: LlmConfig, *, intimate_config: IntimateChannelConfig | None = None
) -> None:
    """重建全局解析器（模型索引 + 策略 + 内置通道）并登记路由别名。

    注册表五角色经 ``role_bindings`` 正常进入索引；条件路由策略与内置
    亲密通道由 ``rebuild_model_resolver`` 一并写入（关闭 / 半配置即清空）。
    默认端点 env 面配置齐全时构建兜底条目 ``llm-default-endpoint``，追加
    在注册表条目之后交给解析器——解析器先绑定显式角色绑定、再按条目顺序
    接受角色声明（先注册者胜出），兜底条目因此只承接注册表未绑定的角色，
    注册表自己的条目与绑定恒优先；半配置只告警一次、视为未配置；注册表
    里已有条目占用兜底条目名时不追加兜底（告警一次）。
    策略声明的源 / 目标角色不属于五角色面，重建后再按绑定条目登记为路由
    别名（config.yaml 的显式绑定优先于内置通道别名，保持既往语义；未知
    角色告警语义不变）；指向兜底条目名的别名绑定同此——端点配置齐全即
    登记为路由别名，否则按不存在的条目名告警。

    Args:
        config: llm 段配置。
        intimate_config: 内置亲密通道配置（None = 按 env 现场构造）。

    Raises:
        BusinessException: 默认端点 env 面非法 / 能力字段不一致
            （``CONFIG_INVALID``——fail loud，启动与热重建路径同规则）。
    """
    supported = {
        role: entry_name
        for role, entry_name in config.role_bindings.items()
        if role in SUPPORTED_MODEL_ROLES
    }
    resolved_intimate = (
        intimate_config if intimate_config is not None else IntimateChannelConfig()
    )
    endpoint_config = build_runtime_endpoint_config()
    if is_partially_configured(endpoint_config):
        log_incomplete_default_endpoint_once(endpoint_config)
    default_entry = build_default_endpoint_entry(endpoint_config)
    if default_entry is not None and any(
        entry.name == DEFAULT_ENDPOINT_ENTRY_NAME for entry in config.models
    ):
        logger.warning(
            "模型注册表已有条目占用兜底条目名，默认端点兜底条目不再追加: name={}",
            DEFAULT_ENDPOINT_ENTRY_NAME,
        )
        default_entry = None
    models = list(config.models)
    if default_entry is not None:
        models.append(default_entry)
    resolver = rebuild_model_resolver(
        models,
        supported,
        route_policies=config.route_policies,
        intimate_config=resolved_intimate,
    )
    known_entries = {entry.name for entry in models}
    for role, entry_name in config.role_bindings.items():
        if role in SUPPORTED_MODEL_ROLES:
            continue
        if entry_name not in known_entries:
            logger.warning(
                "显式角色绑定指向不存在的条目名，按未绑定处理: role={}, entry={}",
                role,
                entry_name,
            )
    for policy in config.route_policies:
        for role in (policy.source_role, policy.target_role):
            if role in SUPPORTED_MODEL_ROLES:
                continue
            bound_entry_name = config.role_bindings.get(role)
            if bound_entry_name is None:
                continue
            entry = resolver.get(bound_entry_name)
            if entry is not None:
                resolver.register_route_target(role, entry)


def _parse_llm_section(llm_section: dict[str, object], *, source: str | None = None) -> LlmConfig:
    """解析 ``llm`` 段 dict 为 :class:`LlmConfig`（条目经归一化入口）。

    模型条目与回退链的 ``ValidationError`` 分别收集、合并为**一个**
    ``CONFIG_INVALID`` 上抛（``details`` 携带来源与全部违规位置——运维
    手工修文件与向导回填一轮拿全清单；``details["reason"]`` 携带规则句，
    消息经 :func:`compose_refusal` 点名条目下标、名字与各自原因——终端
    一行即完整诊断）；两者之外的错误保持各自的既有上抛时机与形态（结构
    非法者消息即规则句；角色绑定与路由策略由 pydantic 拒绝，消息是它的文案）。

    Args:
        llm_section: ``llm`` 段原始 dict。
        source: 配置来源描述（None = 不进入 ``details``；非 None 时写入
            合并异常的 ``details["source"]``）。

    Returns:
        解析后的 :class:`LlmConfig`。

    Raises:
        BusinessException: 模型条目 / 回退链校验失败合并为一个
            ``CONFIG_INVALID``（``details``：``source``（给了 source 时）/
            ``entries``（有违规条目时）/ ``multimodal_fallback``（回退链
            失败时）/ ``reason``（规则句））；结构非法（models /
            role_bindings / multimodal_fallback / route_policies 容器形态）
            即刻上抛 ``CONFIG_INVALID``（``details`` 仅 ``reason``）。
        ValidationError: 角色绑定等容器字段校验失败。
    """
    raw_models = llm_section.get("models", [])
    if raw_models is None:
        raw_models = []
    if not isinstance(raw_models, list):
        rule = "llm.models 必须是列表"
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message=compose_refusal(rule, {"reason": rule}),
            details={"reason": rule},
        )
    # 逐条目收集 ValidationError（不 fail fast）——运维手工修文件与向导
    # 回填都需要完整清单；非 mapping 条目仍由 parse_model_entry 以
    # ``CONFIG_INVALID`` 即刻拒绝（结构错误不进收集面）。
    models: list[LlmModelEntry] = []
    invalid_entries: list[dict[str, object]] = []
    for index, raw_entry in enumerate(raw_models):
        try:
            models.append(parse_model_entry(raw_entry))
        except BusinessException as exc:
            # 非 mapping 成员：parse_model_entry 即刻拒绝（结构错误不进
            # 收集面），而拒绝面拿不到成员位置——re-raise 前把下标补进
            # details 并按同一合成器重拼消息（终端一行点名下标与类型）；
            # parse_model_entry 的其余结构拒绝（roles 形态 / 未知角色）
            # 自带条目名定位，保持原样上抛。
            if exc.details is not None and "got" in exc.details:
                exc.details["index"] = index
                exc.message = compose_refusal(exc.details["reason"], exc.details)
            raise
        except ValidationError as exc:
            name = raw_entry.get("name") if isinstance(raw_entry, dict) else None
            invalid_entries.append(
                {
                    "name": name if isinstance(name, str) else None,
                    "index": index,
                    "reason": format_validation_reason(exc, 200),
                }
            )

    raw_bindings = llm_section.get("role_bindings", {})
    if raw_bindings is None:
        raw_bindings = {}
    if not isinstance(raw_bindings, dict):
        rule = "llm.role_bindings 必须是 mapping"
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message=compose_refusal(rule, {"reason": rule}),
            details={"reason": rule},
        )

    raw_fallback = llm_section.get("multimodal_fallback", {})
    if raw_fallback is None:
        raw_fallback = {}
    if not isinstance(raw_fallback, dict):
        rule = "llm.multimodal_fallback 必须是 mapping"
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message=compose_refusal(rule, {"reason": rule}),
            details={"reason": rule},
        )
    fallback_failure: str | None = None
    try:
        fallback = MultimodalFallbackConfig.model_validate(raw_fallback)
    except ValidationError as exc:
        # 回退链条目与 models 同规则（直接经 model_validate，不经
        # parse_model_entry）；与 models 的违规清单合并为同一异常上抛。
        fallback = MultimodalFallbackConfig()
        fallback_failure = format_validation_reason(exc, 300)

    if invalid_entries or fallback_failure is not None:
        details: dict[str, object] = {}
        if source is not None:
            details["source"] = source
        if invalid_entries:
            details["entries"] = invalid_entries
        if fallback_failure is not None:
            details["multimodal_fallback"] = {"reason": fallback_failure}
        if invalid_entries and fallback_failure is not None:
            rule = (
                f"llm.models 中 {len(invalid_entries)} 个条目与"
                " multimodal_fallback 条目未通过模型校验"
                "（常见原因：能力字段缺失或不一致）"
            )
        elif invalid_entries:
            rule = (
                f"llm.models 中 {len(invalid_entries)} 个条目未通过模型校验"
                "（常见原因：能力字段缺失或不一致）"
            )
        else:
            rule = (
                "llm.multimodal_fallback 条目未通过模型校验"
                "（常见原因：能力字段缺失或不一致）"
            )
        details["reason"] = rule
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message=compose_refusal(rule, details),
            details=details,
        ) from None

    raw_policies = llm_section.get("route_policies", [])
    if raw_policies is None:
        raw_policies = []
    if not isinstance(raw_policies, list):
        rule = "llm.route_policies 必须是列表"
        raise BusinessException(
            code=ErrorCode.CONFIG_INVALID,
            message=compose_refusal(rule, {"reason": rule}),
            details={"reason": rule},
        )
    policies = [RoutePolicyModel.model_validate(item) for item in raw_policies]

    # 绑定原值直接交给容器：目标的去空白与非字符串键 / 目标的拒绝都在
    # LlmConfig 的字段校验器——加载器不在它前面做任何字符串化。
    return LlmConfig(
        models=models,
        role_bindings=raw_bindings,
        multimodal_fallback=fallback,
        route_policies=policies,
    )


def load_extensions_config(
    path: Path | None = None, *, config_dir: Path | None = None
) -> ExtensionsConfig:
    """加载 extensions_config.json，解析 ``tools`` 到运行时状态。

    Args:
        path: 显式文件路径（优先）。
        config_dir: 配置目录（``path`` 未给时拼接文件名）；两者均未给时
            用 CWD 相对默认路径。

    Returns:
        解析后的 :class:`ExtensionsConfig`（未加载文件时返回当前运行时值）。

    Raises:
        BusinessException: 文件存在但 JSON 解析失败 / 结构非法
            （``CONFIG_INVALID``）。
    """
    global extensions_config

    json_path = path or (
        config_dir / "extensions_config.json" if config_dir else _EXTENSIONS_JSON_PATH
    )
    if not json_path.is_file():
        logger.debug("extensions_config.json 不存在 (path={})，跳过加载", json_path)
        return extensions_config

    try:
        raw_text = json_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except Exception as exc:
        _raise_config_invalid(str(json_path), exc)

    if not isinstance(data, dict):
        _raise_config_invalid(
            str(json_path), ValueError(f"顶层结构非 mapping（实际 {type(data).__name__}）")
        )

    try:
        config = ExtensionsConfig.model_validate(data)
    except ValidationError as exc:
        _raise_config_invalid(str(json_path), exc)

    extensions_config = config
    if config.enabled and config.tools:
        logger.info("extensions_config.json 已加载: {} 个工具配置", len(config.tools))
    else:
        logger.debug(
            "extensions_config.json 已加载（未启用外部工具）: enabled={}, tools={}",
            config.enabled,
            len(config.tools),
        )
    return config


def load_all_config(
    *,
    config_dir: Path | None = None,
    intimate_config: IntimateChannelConfig | None = None,
) -> tuple[LlmConfig, ExtensionsConfig]:
    """一次性加载 config.yaml + extensions_config.json 并通知重载回调。

    在 app lifespan 启动序列（见 ``app/main.py``）最先调用（先于 ``pool_manager.start()``）。
    同步是知情决策：启动路径一次性、事件循环尚未服务请求，毫秒级本地
    文件读零影响；重资源热重建由重载回调 / lifespan 接线承担。

    Args:
        config_dir: 配置目录（None = CWD 相对默认路径；测试注入 tmp_path）。
        intimate_config: 内置亲密通道配置（None = 按 env 现场构造）。

    Returns:
        ``(llm 段配置, 工具清单)`` 二元组。

    Raises:
        BusinessException: 任一文件存在但解析失败，或默认端点 env 面非法 /
            能力字段不一致（无文件时同样裁决）——``CONFIG_INVALID``。
    """
    llm = load_config_yaml(config_dir=config_dir, intimate_config=intimate_config)
    extensions = load_extensions_config(config_dir=config_dir)
    _notify_reload_callbacks()
    return llm, extensions


def reset_config_runtime_state() -> None:
    """复位运行时状态（测试隔离用——llm 段 / 工具清单 / 路由状态 / 回调全清）。"""
    global runtime_llm_config, extensions_config, _loaded_config_yaml_path
    runtime_llm_config = LlmConfig()
    extensions_config = ExtensionsConfig()
    _loaded_config_yaml_path = None
    rebuild_model_resolver([], {}, route_policies=())
    reset_route_policy_warning()
    record_multimodal_fallback(None)
    _reload_callbacks.clear()


def get_loaded_config_yaml_path() -> Path:
    """返回进程当前绑定的 config.yaml 路径（注册表管理写路径消费）。

    优先返回最近一次 :func:`load_config_yaml` 实际解析的路径（显式
    ``path`` / ``config_dir`` / CWD 相对默认三者中实际生效者——含文件
    缺失的合法跳过形态）；从未加载过时回落 CWD 相对默认路径。注册表
    管理服务的原子持久化必须落在进程实际加载的同一文件上——经本访问器取径。

    Returns:
        当前绑定的 :class:`Path`（未加载过 = CWD 相对 ``config.yaml``）。
    """
    if _loaded_config_yaml_path is not None:
        return _loaded_config_yaml_path
    return _CONFIG_YAML_PATH


def apply_llm_config_to_runtime(
    config: LlmConfig, *, intimate_config: IntimateChannelConfig | None = None
) -> None:
    """将 :class:`LlmConfig` 整体应用到运行时状态（最小公开重建入口）。

    与 :func:`load_config_yaml` 的差异：入参是内存模型而非文件——供
    「已有可信配置对象、需整体换血运行时」的消费面使用（注册表管理
    服务 ``registry_admin`` 的**回滚路径**：热重建失败后把写前快照恢复到运行时）。三步与
    ``load_config_yaml`` 成功尾段完全一致（runtime_llm_config 赋值 →
    解析器与路由状态重建 → 回退链记录），保证两条路径行为不漂移。

    Args:
        config: 待应用的 LlmConfig（模型注册表 + 角色绑定 + 回退链）。
        intimate_config: 内置亲密通道配置（None = 按 env 现场构造）。
    """
    global runtime_llm_config
    runtime_llm_config = config
    _rebuild_runtime_resolver(config, intimate_config=intimate_config)
    record_multimodal_fallback(config.multimodal_fallback)


def setup_logging_from_settings(settings: Settings) -> None:
    """Settings.log → core ``setup_logging`` 接线（app lifespan 启动期调用）。

    依赖方向 config → core（合法；core 不反向感知 config），
    由本函数完成 ``LogConfig`` → ``core.logging_models.LoggingConfig``
    的字段映射。

    Args:
        settings: 全局（或隔离）Settings 实例。
    """
    setup_logging(settings.log.to_core_config())
