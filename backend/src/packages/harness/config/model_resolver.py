"""模型解析器——角色 → 模型条目的运行时裁决（热重建安全）。

解析序（单一真相，文档化于 docs/backend/config.md）::

    resolve(role)
        ↓ ① 显式角色绑定（llm.role_bindings[role] → 按条目名查表）
        ↓ ② 条目自身 roles 声明（注册表顺序，首个声明该角色的条目胜出；
    :      同一角色被多个条目重复声明时告警并保持先注册者）
        ↓ 未命中 → BusinessException(MODEL_NOT_FOUND, details 含角色名)

热重建语义：``rebuild`` 整体替换内部索引（条目表 + 角色→条目索引 +
条件路由策略 + 内置通道条目），已在途的已解析条目引用不受影响（条目为
不可变 Pydantic 模型）；调用方（loader 重载 / 配置推送通道）在任何时刻
rebuild 均安全。单事件循环内使用，索引替换为原子引用赋值，无需加锁。
内置亲密策略的转译收敛在本模块（``_assemble_route_state``）：loader 与
网关显式注入面共用同一实现，网关不再持有装配期策略快照。

全局单例：``get_model_resolver()`` 返回进程级解析器；loader 加载
config.yaml 后经 ``rebuild_model_resolver`` 重建。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from loguru import logger

from packages.harness.config.model_entry import (
    SUPPORTED_MODEL_ROLES,
    LlmModelEntry,
    ModelRole,
)
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.llm.intimate_models import IntimateChannelConfig
from packages.harness.llm.intimate_router import (
    build_intimate_entry,
    log_incomplete_intimate_config,
)
from packages.harness.llm.llm_models import ChatRequestParams
from packages.harness.llm.route_policy_models import (
    INTIMATE_BUILTIN_POLICY_NAME,
    INTIMATE_BUILTIN_PRIORITY,
    INTIMATE_TARGET_ROLE,
    RouteConditionModel,
    RoutePolicyModel,
)

__all__ = [
    "ModelResolver",
    "get_model_resolver",
    "rebuild_model_resolver",
    "reset_route_policy_warning",
]


class ModelResolver:
    """角色 → 模型条目解析器（热重建安全）。

    索引构建规则：

        - 条目按注册表顺序建立 ``name → entry`` 表（重名条目后者覆盖
          前者并告警——配置错误尽早暴露）；
        - ``role_bindings`` 中的显式绑定优先（角色 → 条目名 → 查表；
          绑定指向不存在的条目名 → 告警并视为未绑定，回退条目声明）；
        - 条目 ``roles`` 声明按顺序扫描，某角色已被索引则跳过并告警
          （先注册者胜出，跨调用稳定）。
    """

    def __init__(
        self,
        models: Sequence[LlmModelEntry] = (),
        role_bindings: Mapping[str, str] | None = None,
    ) -> None:
        """初始化解析器并构建索引。

        Args:
            models: 模型条目序列（注册表顺序即声明顺序）。
            role_bindings: 显式角色绑定（角色 → 条目名）。
        """
        self._models: list[LlmModelEntry] = []
        self._by_name: dict[str, LlmModelEntry] = {}
        self._by_role: dict[str, LlmModelEntry] = {}
        self._route_policies: tuple[RoutePolicyModel, ...] = ()
        self._builtin_route_entries: dict[str, LlmModelEntry] = {}
        self._intimate_config: IntimateChannelConfig | None = None
        self.rebuild(models, role_bindings)

    def rebuild(
        self,
        models: Sequence[LlmModelEntry],
        role_bindings: Mapping[str, str] | None = None,
        *,
        route_policies: Sequence[RoutePolicyModel] | None = None,
        intimate_config: IntimateChannelConfig | None = None,
    ) -> None:
        """整体重建索引（热重建入口——任意时刻调用安全）。

        路由状态与模型索引同属热重建面：传入 ``route_policies`` 时按用户
        策略 + 内置亲密通道一并重算并原子替换（关闭 / 半配置即清空内置
        条目与策略）；未传（``None``）表示只换模型索引、保留既有路由状态
        ——供直接调用方（测试 / 局部索引维护）模拟「别名丢失但策略仍在」
        的场景。生产加载器始终显式传入 ``route_policies``（可为空列表），
        因此关闭通道或删除策略会立即清空，不留陈旧快照。

        Args:
            models: 新的模型条目序列。
            role_bindings: 新的显式角色绑定（None = 无显式绑定）。
            route_policies: 用户条件路由策略（None = 保留既有路由状态；
                非 None = 按此重算，内置通道随之启停）。
            intimate_config: 内置亲密通道配置（None = 通道关闭 / 未注入）。
        """
        by_name: dict[str, LlmModelEntry] = {}
        for entry in models:
            existing = by_name.get(entry.name)
            if existing is not None:
                logger.warning("模型注册表存在重名条目，后者覆盖前者: name={}", entry.name)
            by_name[entry.name] = entry

        by_role: dict[str, LlmModelEntry] = {}
        bindings = role_bindings or {}
        for role, entry_name in bindings.items():
            if role not in SUPPORTED_MODEL_ROLES:
                logger.warning("显式角色绑定含未知角色，忽略: role={}", role)
                continue
            bound = by_name.get(entry_name)
            if bound is None:
                logger.warning(
                    "显式角色绑定指向不存在的条目名，按未绑定处理: role={}, entry={}",
                    role,
                    entry_name,
                )
                continue
            by_role[role] = bound

        for entry in models:
            for role in entry.roles:
                role_value = role.value if isinstance(role, ModelRole) else str(role)
                if role_value in by_role:
                    logger.warning(
                        "角色已被更早的条目/显式绑定承接，保持先注册者: role={}, "
                        "existing={}, skipped={}",
                        role_value,
                        by_role[role_value].name,
                        entry.name,
                    )
                    continue
                by_role[role_value] = entry

        if route_policies is None:
            policies = self._route_policies
            builtin_entries = self._builtin_route_entries
            resolved_intimate = self._intimate_config
        else:
            policies, builtin_entries = _assemble_route_state(
                route_policies, intimate_config
            )
            resolved_intimate = intimate_config
            # 内置通道别名只补空缺（config.yaml 显式绑定优先——loader 在其后
            # 登记非注册表角色绑定，语义与既往一致）。
            for role, entry in builtin_entries.items():
                by_role.setdefault(role, entry)

        # 原子引用替换——在途 resolve 不受半重建状态影响
        self._models = list(models)
        self._by_name = by_name
        self._by_role = by_role
        self._route_policies = tuple(policies)
        self._builtin_route_entries = dict(builtin_entries)
        self._intimate_config = resolved_intimate
        logger.info(
            "模型解析器索引已重建: models={}, roles={}, route_policies={}",
            len(self._models),
            sorted(self._by_role),
            len(self._route_policies),
        )

    def resolve(self, role: ModelRole | str) -> LlmModelEntry:
        """按角色解析模型条目（缺失即业务异常）。

        Args:
            role: 模型角色（枚举成员或角色名字符串）。

        Returns:
            该角色绑定的 :class:`LlmModelEntry`。

        Raises:
            BusinessException: 角色未绑定任何条目（``MODEL_NOT_FOUND``，
                details 含角色名与已绑定角色清单）。
        """
        entry = self.resolve_optional(role)
        if entry is None:
            role_value = role.value if isinstance(role, ModelRole) else str(role)
            raise BusinessException(
                code=ErrorCode.MODEL_NOT_FOUND,
                details={
                    "reason": "角色未绑定模型条目",
                    "role": role_value,
                    "bound_roles": sorted(self._by_role),
                    "known_entries": [entry.name for entry in self._models],
                },
            )
        return entry

    def resolve_optional(self, role: ModelRole | str) -> LlmModelEntry | None:
        """按角色解析模型条目（缺失返回 None）。

        Args:
            role: 模型角色。

        Returns:
            绑定的条目；未绑定返回 ``None``。
        """
        role_value = role.value if isinstance(role, ModelRole) else str(role)
        return self._by_role.get(role_value)

    def get(self, name: str) -> LlmModelEntry | None:
        """按条目名查表。

        Args:
            name: 条目唯一标识。

        Returns:
            条目实例；不存在返回 ``None``。
        """
        return self._by_name.get(name)

    def register_route_target(self, role: str, entry: LlmModelEntry) -> None:
        """登记非注册表角色的路由目标（程序化别名——不进入五角色注册面）。

        条件路由策略的目标角色 / 内置通道别名不属于 ``ModelRole`` 注册表，
        且不来自 config.yaml 的 ``role_bindings``；调用方（网关装配 / 测试）
        经本方法把条目挂到角色别名上，使 :meth:`resolve_optional` 可命中。
        与 ``rebuild`` 同为原子引用替换——在途已解析引用不受影响。

        Args:
            role: 路由角色别名（如内置通道的目标角色）。
            entry: 承接该角色的模型条目（同时进入按名查表与注册表快照）。
        """
        by_name = dict(self._by_name)
        by_name[entry.name] = entry
        models = [item for item in self._models if item.name != entry.name]
        models.append(entry)
        by_role = dict(self._by_role)
        by_role[role] = entry
        self._models = models
        self._by_name = by_name
        self._by_role = by_role
        logger.info("路由目标已登记: role={}, entry={}", role, entry.name)

    def resolve_route_target(self, role: ModelRole | str) -> LlmModelEntry | None:
        """按路由目标解析条目（角色别名优先，内置通道条目兜底）。

        与 :meth:`resolve_optional` 的差异仅在兜底面：内置通道条目按
        ``builtin_route_entries`` 保存，即使别名因局部重建丢失仍能按目标
        角色命中——路由求值与网关解析共用本方法，避免网关持有条目快照。

        Args:
            role: 路由角色别名。

        Returns:
            目标条目；未绑定且非内置通道目标时返回 ``None``。
        """
        role_value = role.value if isinstance(role, ModelRole) else str(role)
        entry = self._by_role.get(role_value)
        if entry is not None:
            return entry
        return self._builtin_route_entries.get(role_value)

    def configure_route_state(
        self,
        route_policies: Sequence[RoutePolicyModel],
        intimate_config: IntimateChannelConfig | None,
    ) -> None:
        """仅替换路由状态（模型索引不动——显式注入面）。

        网关构造显式传入策略 / 通道配置时经本方法写入注入的解析器；生产
        装配不调用（策略随 loader 热重建写入）。内置通道别名只补空缺，
        已显式登记的别名（``register_route_target``）不被覆盖；关闭时按
        对象身份删除旧内置通道别名，用户显式登记的别名保留。

        Args:
            route_policies: 用户条件路由策略（可为空）。
            intimate_config: 内置亲密通道配置（None = 关闭）。
        """
        policies, builtin_entries = _assemble_route_state(
            route_policies, intimate_config
        )
        by_role = dict(self._by_role)
        for role, old_entry in self._builtin_route_entries.items():
            if by_role.get(role) is old_entry:
                del by_role[role]
        for role, entry in builtin_entries.items():
            by_role.setdefault(role, entry)
        self._by_role = by_role
        self._route_policies = policies
        self._builtin_route_entries = builtin_entries
        self._intimate_config = intimate_config
        logger.info(
            "路由状态已更新: route_policies={}, builtin_entries={}",
            len(self._route_policies),
            sorted(self._builtin_route_entries),
        )

    @property
    def models(self) -> list[LlmModelEntry]:
        """当前注册表快照（声明顺序）。"""
        return list(self._models)

    @property
    def bound_roles(self) -> list[str]:
        """已绑定角色名快照（字典序）。"""
        return sorted(self._by_role)

    @property
    def route_policies(self) -> tuple[RoutePolicyModel, ...]:
        """当前生效的策略集合（用户策略 + 内置策略——随热重建更新）。"""
        return self._route_policies

    @property
    def builtin_route_entries(self) -> Mapping[str, LlmModelEntry]:
        """内置通道条目（按目标角色名索引——网关凭据判定消费）。"""
        return dict(self._builtin_route_entries)

    @property
    def intimate_config(self) -> IntimateChannelConfig | None:
        """内置亲密通道配置（None = 未注入 / 关闭）。"""
        return self._intimate_config


# ---------------------------------------------------------------------------
# 路由状态装配（内置亲密通道 → 策略 + 条目）——解析器单一转译点
# ---------------------------------------------------------------------------

#: 半配置 warning 的进程级标记（loader / 网关注入面共用——每进程一次）。
_incomplete_intimate_warned: bool = False


def _log_incomplete_once(config: IntimateChannelConfig) -> None:
    """半配置 warning 每进程只记一次（不随热重建刷屏）。

    Args:
        config: 亲密通道配置（缺失项来自 ``missing_env_keys``）。
    """
    global _incomplete_intimate_warned
    if _incomplete_intimate_warned:
        return
    log_incomplete_intimate_config(config)
    _incomplete_intimate_warned = True


def _assemble_route_state(
    route_policies: Sequence[RoutePolicyModel],
    intimate_config: IntimateChannelConfig | None,
) -> tuple[tuple[RoutePolicyModel, ...], dict[str, LlmModelEntry]]:
    """装配用户策略与内置亲密策略（后者优先级最低，用户策略可覆盖）。

    关闭 / 半配置一律不产生内置策略与条目（半配置只记一次 warning）；
    配置齐全时构建通道条目（温度缺省注入条目参数），条目按目标角色名
    索引供路由解析与凭据判定。

    Args:
        route_policies: 用户条件路由策略（声明序）。
        intimate_config: 内置亲密通道配置（None = 关闭）。

    Returns:
        ``(策略元组, 内置条目映射)``；内置条目映射为空表示通道未启用。
    """
    policies = list(route_policies)
    if intimate_config is None or not intimate_config.enabled:
        return tuple(policies), {}
    if not intimate_config.is_configured:
        _log_incomplete_once(intimate_config)
        return tuple(policies), {}
    entry = build_intimate_entry(intimate_config)
    if intimate_config.temperature is not None:
        entry = entry.model_copy(
            update={
                "default_params": ChatRequestParams(temperature=intimate_config.temperature)
            }
        )
    policies.append(
        RoutePolicyModel(
            name=INTIMATE_BUILTIN_POLICY_NAME,
            source_role=ModelRole.CHAT.value,
            target_role=INTIMATE_TARGET_ROLE,
            priority=INTIMATE_BUILTIN_PRIORITY,
            condition=RouteConditionModel(
                min_intimacy_level=intimate_config.min_intimacy_level,
                requires_summary=True,
            ),
            fallback_to_source=True,
        )
    )
    return tuple(policies), {INTIMATE_TARGET_ROLE: entry}


def reset_route_policy_warning() -> None:
    """复位半配置 warning 的进程级标记（测试隔离面）。"""
    global _incomplete_intimate_warned
    _incomplete_intimate_warned = False


# ---------------------------------------------------------------------------
# 全局单例——loader 加载 config.yaml 后重建；空注册表为初始态
# ---------------------------------------------------------------------------

_default_resolver = ModelResolver()


def get_model_resolver() -> ModelResolver:
    """返回进程级模型解析器单例。

    Returns:
        :class:`ModelResolver` 实例（对象身份恒定，``rebuild`` 原地重建索引）。
    """
    return _default_resolver


def rebuild_model_resolver(
    models: Sequence[LlmModelEntry],
    role_bindings: Mapping[str, str] | None = None,
    *,
    route_policies: Sequence[RoutePolicyModel] | None = None,
    intimate_config: IntimateChannelConfig | None = None,
) -> ModelResolver:
    """重建全局解析器索引与路由状态（loader 重载 / 配置推送通道调用）。

    转译逻辑收敛在本模块：``route_policies`` 非 None 时按用户策略 + 内置
    亲密通道重算（loader 加载与网关显式注入共用同一路径）；None 表示仅重建
    模型索引、保留既有路由状态。

    Args:
        models: 新的模型条目序列。
        role_bindings: 新的显式角色绑定。
        route_policies: 用户条件路由策略（None = 保留既有路由状态）。
        intimate_config: 内置亲密通道配置（None = 关闭）。

    Returns:
        重建后的全局 :class:`ModelResolver`（与单例同一对象）。
    """
    _default_resolver.rebuild(
        models,
        role_bindings,
        route_policies=route_policies,
        intimate_config=intimate_config,
    )
    return _default_resolver
