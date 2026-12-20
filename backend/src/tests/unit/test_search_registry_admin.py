"""搜索注册表管理服务测试——SearchRegistryAdminService（基座 CRUD 消费面）。

测试策略（镜像 test_config_section_admin + test_models_api 双范式）：tmp
config.yaml 种子文件（llm 段 + search 段 + 未知顶层键）经
``load_search_config`` 隔离加载（运行时 + 写路径追踪就绪；复位由
conftest autouse fixture 承担）；故障注入与 LLM 管理面同法（注入仅
首次失败的重建钩子 / monkeypatch os.fsync）。

覆盖面：CRUD round-trip（落盘 + 热重建 + 备份字节一致 + 未知顶层键
与 llm 段保留）/ kind 缺省物化（空 base_url / api_key_env / model 按
kind 落盘显式值）/ 脱敏读取（响应面只回变量名）/ 唯一名 409 / 存在性
404 / name 不可变（请求体携带 name → 400）/ 删除唯一 provider 守卫
（启用 409 + 两步指引；关闭放行）/ 部分更新 merge / 校验零 I/O 副作用 /
原子写失败不留临时文件 / 重建失败内存回滚 / 并发读改写无丢失条目 /
web_search 子块持久化（env 已合并值整体落盘）。
"""

from __future__ import annotations

import asyncio
import re
import traceback
from pathlib import Path

import pytest
import yaml

from packages.harness.config import models as config_models
from packages.harness.config import search_registry
from packages.harness.config.models import ServerConfig, UsageSettings
from packages.harness.config.search_registry import (
    SearchProviderCreateDTO,
    SearchProviderUpdateDTO,
    SearchRegistryAdminService,
    load_search_config,
)
from packages.harness.config.settings import build_isolated_settings
from packages.harness.core.errors import BusinessException, ErrorCode

#: 种子 config.yaml（search 段双 provider + web_search 子块 + llm 段 +
#: 未知顶层键——节外保留断言面）。
_SEED_YAML = """
future_section:
  keep_me: true

llm:
  models: []

search:
  providers:
    - name: bocha-main
      kind: bocha
      base_url: http://bocha.test
      api_key_env: SEARCH_BOCHA_API_KEY
      model: web-search
      max_results: 8
      timeout_seconds: 15
    - name: zhipu-fallback
      kind: zhipu
      base_url: http://zhipu.test
      api_key_env: SEARCH_ZHIPU_API_KEY
      model: search_std
      max_results: 5
      timeout_seconds: 10
  web_search:
    enabled: true
    tool_enabled: true
    daily_budget_per_persona: 30
    daily_budget_global: 100
    cooldown_seconds: 45
"""


def _seed(path: Path, text: str = _SEED_YAML) -> bytes:
    """写入种子 yaml 并返回写前字节（备份一致性断言真源）。"""
    path.write_text(text, encoding="utf-8")
    return path.read_bytes()


def _read_search_section(path: Path) -> dict:
    """读取落盘 yaml 的 search 段。"""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data["search"]


class TestCrudRoundTrip:
    """增删改查全回环：落盘与热重建同步，缺省按类别物化，节外键与备份字节不损。"""
    async def test_create_persist_rebuild_roundtrip(self, tmp_path: Path) -> None:
        """创建：落盘 + 热重建（运行时从磁盘换血）+ 备份字节一致 + 节外保留。"""
        yaml_path = tmp_path / "config.yaml"
        original_bytes = _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        state = await admin.create_provider(
            SearchProviderCreateDTO(name="new-provider", kind="bocha"),
            yaml_path=yaml_path,
        )

        names = [entry.name for entry in state.providers]
        assert names == ["bocha-main", "zhipu-fallback", "new-provider"]
        assert state.providers[2].chain_position == 3
        on_disk = _read_search_section(yaml_path)
        assert [entry["name"] for entry in on_disk["providers"]] == names
        # 节外保留：llm 段 + 未知顶层键原样
        data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        assert data["future_section"] == {"keep_me": True}
        assert data["llm"] == {"models": []}
        # 备份 = 写前整文件字节；零临时文件残留
        backups = list(tmp_path.glob("config.yaml.bak-*"))
        assert len(backups) == 1
        assert backups[0].read_bytes() == original_bytes
        assert list(tmp_path.glob("config.yaml.tmp-*")) == []
        # 热重建：运行时从磁盘换血
        assert [e.name for e in search_registry.runtime_search_config.providers] == names

    async def test_create_kind_defaults_materialized(self, tmp_path: Path) -> None:
        """kind 缺省物化：空 base_url / api_key_env / model 按官方端点与
        缺省值落盘（显式值语义）。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(yaml_path, "other: 1\n")
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        await admin.create_provider(
            SearchProviderCreateDTO(name="zhipu-2", kind="zhipu"),
            yaml_path=yaml_path,
        )
        entry = _read_search_section(yaml_path)["providers"][-1]
        assert entry["base_url"] == "https://open.bigmodel.cn"
        assert entry["api_key_env"] == "SEARCH_ZHIPU_API_KEY"
        assert entry["model"] == "search_std"
        assert entry["max_results"] == 8
        assert entry["timeout_seconds"] == 15.0

    async def test_update_partial_merge(self, tmp_path: Path) -> None:
        """部分更新：仅出现字段生效；缺席字段保持原值。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        state = await admin.update_provider(
            "bocha-main",
            SearchProviderUpdateDTO(max_results=20, timeout_seconds=30.0),
            yaml_path=yaml_path,
        )
        entry = state.providers[0]
        assert entry.max_results == 20
        assert entry.timeout_seconds == 30.0
        assert entry.kind == "bocha"
        assert entry.base_url == "http://bocha.test"
        on_disk = _read_search_section(yaml_path)["providers"][0]
        assert on_disk["max_results"] == 20
        assert on_disk["base_url"] == "http://bocha.test"

    async def test_update_kind_switch_refills_defaults(self, tmp_path: Path) -> None:
        """kind 切换：按新 kind 物化空值缝（model / api_key_env / base_url）。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        await admin.update_provider(
            "bocha-main",
            SearchProviderUpdateDTO(kind="zhipu", base_url="", api_key_env="", model=""),
            yaml_path=yaml_path,
        )
        entry = _read_search_section(yaml_path)["providers"][0]
        assert entry["kind"] == "zhipu"
        assert entry["base_url"] == "https://open.bigmodel.cn"
        assert entry["api_key_env"] == "SEARCH_ZHIPU_API_KEY"
        assert entry["model"] == "search_std"

    async def test_delete_removes_entry(self, tmp_path: Path) -> None:
        """删除：条目移除 + 剩余链位次重排。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        state = await admin.delete_provider("bocha-main", yaml_path=yaml_path)
        assert [entry.name for entry in state.providers] == ["zhipu-fallback"]
        assert state.providers[0].chain_position == 1
        assert [e.name for e in search_registry.runtime_search_config.providers] == ["zhipu-fallback"]

    async def test_web_search_subblock_persisted_with_effective_values(
        self, tmp_path: Path
    ) -> None:
        """web_search 子块持久化：当前生效值整体落盘（yaml 提供值保持）。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        await admin.create_provider(
            SearchProviderCreateDTO(name="extra", kind="bocha"), yaml_path=yaml_path
        )
        subblock = _read_search_section(yaml_path)["web_search"]
        assert subblock == {
            "enabled": True,
            "tool_enabled": True,
            "daily_budget_per_persona": 30,
            "daily_budget_global": 100,
            "cooldown_seconds": 45,
        }


class TestGuardsAndValidation:
    """守卫与校验：重名冲突零副作用、未知条目报缺失，末条删除按能力开关裁决。"""
    async def test_create_duplicate_conflict(self, tmp_path: Path) -> None:
        """唯一名：重复创建 → CONFLICT + 零磁盘副作用。"""
        yaml_path = tmp_path / "config.yaml"
        original_bytes = _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        with pytest.raises(BusinessException) as exc_info:
            await admin.create_provider(
                SearchProviderCreateDTO(name="bocha-main", kind="bocha"),
                yaml_path=yaml_path,
            )
        assert exc_info.value.code == ErrorCode.CONFLICT
        assert yaml_path.read_bytes() == original_bytes
        assert list(tmp_path.glob("config.yaml.bak-*")) == []

    async def test_update_unknown_not_found(self, tmp_path: Path) -> None:
        """存在性：未知条目更新 → NOT_FOUND（details 携带已知清单）。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        with pytest.raises(BusinessException) as exc_info:
            await admin.update_provider(
                "ghost", SearchProviderUpdateDTO(max_results=1), yaml_path=yaml_path
            )
        assert exc_info.value.code == ErrorCode.NOT_FOUND
        assert exc_info.value.details is not None
        assert "bocha-main" in exc_info.value.details["known_providers"]

    async def test_delete_unknown_not_found(self, tmp_path: Path) -> None:
        """存在性：未知条目删除 → NOT_FOUND。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        with pytest.raises(BusinessException) as exc_info:
            await admin.delete_provider("ghost", yaml_path=yaml_path)
        assert exc_info.value.code == ErrorCode.NOT_FOUND

    async def test_delete_only_provider_guard_when_enabled(self, tmp_path: Path) -> None:
        """唯一 provider 守卫：能力启用 + 删最后一条 → CONFLICT + 两步指引。"""
        yaml_path = tmp_path / "config.yaml"
        original_bytes = _seed(
            yaml_path,
            "search:\n"
            "  providers:\n"
            "    - name: solo\n"
            "      kind: bocha\n"
            "      base_url: http://bocha.test\n"
            "  web_search:\n"
            "    enabled: true\n",
        )
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        with pytest.raises(BusinessException) as exc_info:
            await admin.delete_provider("solo", yaml_path=yaml_path)
        assert exc_info.value.code == ErrorCode.CONFLICT
        assert exc_info.value.details is not None
        assert exc_info.value.details["fix"] is not None
        assert yaml_path.read_bytes() == original_bytes

    async def test_delete_only_provider_allowed_when_disabled(self, tmp_path: Path) -> None:
        """守卫解除路径：能力关闭时允许清空注册表（零条目 + 关闭合法）。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(
            yaml_path,
            "search:\n"
            "  providers:\n"
            "    - name: solo\n"
            "      kind: bocha\n"
            "      base_url: http://bocha.test\n"
            "  web_search:\n"
            "    enabled: false\n",
        )
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        state = await admin.delete_provider("solo", yaml_path=yaml_path)
        assert state.providers == []
        assert search_registry.runtime_search_config.providers == []

    async def test_section_validator_rejects_duplicate_before_io(
        self, tmp_path: Path
    ) -> None:
        """节级校验钩子：mutate_section 直调携重复名 → CONFLICT 零 I/O。"""
        from packages.harness.config.models import (
            SearchConfig,
            SearchProviderEntry,
        )

        yaml_path = tmp_path / "config.yaml"
        original_bytes = _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        invalid = SearchConfig(
            providers=[
                SearchProviderEntry(name="dup", kind="bocha"),
                SearchProviderEntry(name="dup", kind="zhipu"),
            ]
        )
        with pytest.raises(BusinessException) as exc_info:
            await admin.mutate_section(invalid, yaml_path=yaml_path)
        assert exc_info.value.code == ErrorCode.CONFLICT
        assert yaml_path.read_bytes() == original_bytes


class TestFailurePaths:
    """故障路径：原子写失败不留临时文件且字节不变，重建失败回滚运行时快照。"""
    async def test_atomic_write_failure_leaves_no_temp_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """原子写失败：fsync 注入失败 → INTERNAL_ERROR + 零残留 + 字节不变。"""
        yaml_path = tmp_path / "config.yaml"
        original_bytes = _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        def raise_fsync(fd: int) -> None:
            """注入 fsync 失败。"""
            raise OSError("forced fsync failure")

        monkeypatch.setattr("os.fsync", raise_fsync)
        with pytest.raises(BusinessException) as exc_info:
            await admin.create_provider(
                SearchProviderCreateDTO(name="never-landed", kind="bocha"),
                yaml_path=yaml_path,
            )
        assert exc_info.value.code == ErrorCode.INTERNAL_ERROR
        assert list(tmp_path.glob("config.yaml.tmp-*")) == []
        assert yaml_path.read_bytes() == original_bytes

    async def test_rebuild_failure_rolls_back_runtime(self, tmp_path: Path) -> None:
        """热重建失败：运行时回滚写前快照 + 磁盘保留新内容 + CONFIG_INVALID。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(yaml_path)
        load_search_config(yaml_path)
        snapshot_before = search_registry.runtime_search_config.model_copy(deep=True)
        admin = SearchRegistryAdminService()

        calls: list[int] = []
        real_rebuild = admin._rebuild_from_disk

        def flaky_rebuild(path: Path) -> None:
            """仅首次失败的重建钩子。"""
            if not calls:
                calls.append(1)
                raise RuntimeError("forced rebuild failure")
            real_rebuild(path)

        admin._rebuild_from_disk = flaky_rebuild
        with pytest.raises(BusinessException) as exc_info:
            await admin.create_provider(
                SearchProviderCreateDTO(name="rollback-entry", kind="bocha"),
                yaml_path=yaml_path,
            )
        assert exc_info.value.code == ErrorCode.CONFIG_INVALID
        assert "回滚" in exc_info.value.message
        assert search_registry.runtime_search_config == snapshot_before
        # 磁盘语义：保留新内容 + .bak 写前备份
        assert "rollback-entry" in [
            entry["name"] for entry in _read_search_section(yaml_path)["providers"]
        ]
        assert len(list(tmp_path.glob("config.yaml.bak-*"))) >= 1

    async def test_unparseable_existing_rejected(self, tmp_path: Path) -> None:
        """既有 yaml 不可解析：拒绝覆写 + 原字节保留。"""
        yaml_path = tmp_path / "config.yaml"
        admin = SearchRegistryAdminService()
        for garbage in (b"{ invalid flow", b"- a\n- b\n"):
            yaml_path.write_bytes(garbage)
            with pytest.raises(BusinessException) as exc_info:
                await admin.create_provider(
                    SearchProviderCreateDTO(name="clobber", kind="bocha"),
                    yaml_path=yaml_path,
                )
            assert exc_info.value.code == ErrorCode.CONFIG_INVALID
            assert yaml_path.read_bytes() == garbage


class TestConcurrencyAndLoad:
    """并发与加载：写锁内读改写无丢失条目，缺文件走默认，脱敏面只回变量名。"""
    async def test_write_lock_serializes_read_modify_write(self, tmp_path: Path) -> None:
        """锁内读改写：并发两条 create 全部落盘（无丢失更新）。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(yaml_path, "search:\n  providers: []\n  web_search:\n    enabled: false\n")
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        await asyncio.gather(
            admin.create_provider(
                SearchProviderCreateDTO(name="concurrent-a", kind="bocha"),
                yaml_path=yaml_path,
            ),
            admin.create_provider(
                SearchProviderCreateDTO(name="concurrent-b", kind="zhipu"),
                yaml_path=yaml_path,
            ),
        )
        names = [entry.name for entry in search_registry.runtime_search_config.providers]
        assert sorted(names) == ["concurrent-a", "concurrent-b"]
        on_disk_names = [entry["name"] for entry in _read_search_section(yaml_path)["providers"]]
        assert sorted(on_disk_names) == ["concurrent-a", "concurrent-b"]

    async def test_load_missing_file_keeps_defaults(self, tmp_path: Path) -> None:
        """文件缺失合法态：保持默认运行时 + 写路径仍指向该路径。"""
        missing = tmp_path / "absent.yaml"
        config = load_search_config(missing)
        assert config.providers == []
        assert config.web_search.enabled is False

    async def test_load_invalid_section_fails_loud(self, tmp_path: Path) -> None:
        """search 段结构非法：CONFIG_INVALID fail loud。"""
        yaml_path = tmp_path / "config.yaml"
        yaml_path.write_text("search: [not, a, mapping]\n", encoding="utf-8")
        with pytest.raises(BusinessException) as exc_info:
            load_search_config(yaml_path)
        assert exc_info.value.code == ErrorCode.CONFIG_INVALID

    async def test_masked_state_no_key_values(self, tmp_path: Path) -> None:
        """脱敏读取：state 只回 api_key_env 变量名（密钥值永不出现）。"""
        yaml_path = tmp_path / "config.yaml"
        _seed(yaml_path)
        load_search_config(yaml_path)
        admin = SearchRegistryAdminService()

        state = await admin.state()
        for entry in state.providers:
            assert entry.api_key_env in {"SEARCH_BOCHA_API_KEY", "SEARCH_ZHIPU_API_KEY"}
            assert "test-only" not in entry.model_dump_json()
        assert state.web_search.enabled is True
        assert state.web_search.daily_budget_per_persona == 30


#: 任务书 §1 形态 A——引号未闭合的文件文本与应给的原因文本。
_T60_SHAPE_A_TEXT = (
    "llm:\n  models:\n    - name: main\n      base_url: https://h/v1\n"
    '      api_key: "sk-live-SECRET1234567890\n'
)
_T60_SHAPE_A_REASON = (
    "while scanning a quoted scalar\n"
    '  in "<unicode string>", line 5, column 16:\n'
    "found unexpected end of stream\n"
    '  in "<unicode string>", line 6, column 1:'
)
#: 搜索段加载解析失败文案的前缀（与实现字面同源——只经常量引用，不在断言内重写）。
_T60_SEARCH_PARSE_PREFIX = "config.yaml 解析失败（搜索段加载）: "


async def test_unparseable_yaml_reported_by_place_not_the_line(tmp_path: Path) -> None:
    """Y5：引号未闭合（搜索段加载）——消息=前缀+位置文本；source/reason 契约；无 cause、traceback 不带密钥。"""
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text(_T60_SHAPE_A_TEXT, encoding="utf-8")
    with pytest.raises(BusinessException) as exc_info:
        load_search_config(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.message == _T60_SEARCH_PARSE_PREFIX + _T60_SHAPE_A_REASON
    assert exc.details["source"] == str(yaml_path)
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason == _T60_SHAPE_A_REASON
    for leaked in (_T60_SHAPE_A_TEXT, "sk-live-SECRET1234567890", "api_key"):
        assert leaked not in exc.message
        assert leaked not in reason
    assert exc.__cause__ is None
    traceback_text = "".join(traceback.format_exception(exc))
    assert "sk-live-SECRET1234567890" not in traceback_text
    assert "api_key" not in traceback_text


#: 任务书 §1 形态——三个内建 tag（Y8）：解析器自身 KeyError / ValueError 的文件文本与类名。
_T60_TAGGED_SHAPES = [
    pytest.param(
        "llm:\n  models:\n    - name: main\n      base_url: https://h/v1\n"
        "      api_key: !!bool sk-live-SECRET1234567890\n",
        "KeyError",
        id="bool",
    ),
    pytest.param(
        "llm:\n  models:\n    - name: main\n      base_url: https://h/v1\n"
        "      api_key: !!int sk-live-SECRET1234567890\n",
        "ValueError",
        id="int",
    ),
    pytest.param(
        "llm:\n  models:\n    - name: main\n      base_url: https://h/v1\n"
        "      api_key: !!float sk-live-SECRET1234567890\n",
        "ValueError",
        id="float",
    ),
]
#: 解析器异类异常的 reason 前缀（与实现字面同源——只经常量引用，不在断言内重写）。
_T60_PARSER_RAISED_PREFIX = "YAML 解析器抛出 "
#: 密钥的小写形态（pyyaml 对 !!bool 的报错文本使用小写——大小写各验一遍）。
_T60_SECRET_LOWER = "sk-live-secret1234567890"


@pytest.mark.parametrize(("text", "exc_class_name"), _T60_TAGGED_SHAPES)
async def test_parser_internal_exception_is_named_by_its_class_only(
    tmp_path: Path, text: str, exc_class_name: str
) -> None:
    """Y8：解析器自身的 KeyError / ValueError（搜索段加载）——只以类名上报，密钥不入消息、原因与 traceback。"""
    expected_reason = _T60_PARSER_RAISED_PREFIX + exc_class_name
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text(text, encoding="utf-8")
    with pytest.raises(BusinessException) as exc_info:
        load_search_config(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.details["source"] == str(yaml_path)
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason == expected_reason
    assert exc.message == _T60_SEARCH_PARSE_PREFIX + expected_reason
    for leaked in (text, "sk-live-SECRET1234567890", _T60_SECRET_LOWER, "api_key"):
        assert leaked not in exc.message
        assert leaked not in reason
    assert exc.__cause__ is None
    traceback_text = "".join(traceback.format_exception(exc))
    for leaked in ("sk-live-SECRET1234567890", _T60_SECRET_LOWER, "api_key"):
        assert leaked not in traceback_text


async def test_unreadable_file_keeps_its_text_and_cause(tmp_path: Path) -> None:
    """Y9：读取失败（非 UTF-8 字节）——读步骤保留自身文本与 cause（不落入解析器的规则）。"""
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_bytes(b"\xff\xfeconfig")
    with pytest.raises(BusinessException) as exc_info:
        load_search_config(config_dir=tmp_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert isinstance(exc.__cause__, UnicodeDecodeError)
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason == str(exc.__cause__)
    assert exc.message == _T60_SEARCH_PARSE_PREFIX + reason
    assert exc.details["source"] == str(yaml_path)


#: provider 的 base_url 携带凭据的 config.yaml 文本。
_CREDENTIALS_PROVIDER_YAML = (
    "search:\n"
    "  providers:\n"
    "    - name: cred-provider\n"
    "      kind: bocha\n"
    "      base_url: https://alice:s3cret@example.com/v1\n"
)


async def test_load_search_config_refuses_a_credentials_base_url(tmp_path: Path) -> None:
    """provider 携带凭据 base_url → CONFIG_INVALID，原因点名定位与规则且不回显。"""
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text(_CREDENTIALS_PROVIDER_YAML, encoding="utf-8")
    with pytest.raises(BusinessException) as exc_info:
        load_search_config(yaml_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.__cause__ is None
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason.startswith("providers.0.base_url: ")
    assert "userinfo" in reason
    for token in ("alice", "s3cret"):
        assert token not in exc.message
        assert token not in reason


async def test_load_search_config_names_the_field_without_the_input_dump(tmp_path: Path) -> None:
    """max_results 越界的拒绝只带定位与规则文本，不带输入转储与文档链接。"""
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text(
        "search:\n"
        "  providers:\n"
        "    - name: range-provider\n"
        "      kind: bocha\n"
        "      max_results: 99\n",
        encoding="utf-8",
    )
    with pytest.raises(BusinessException) as exc_info:
        load_search_config(yaml_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.__cause__ is None
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason.startswith("providers.0.max_results: ")
    for text in (exc.message, reason):
        assert "providers.0.max_results" in text
        assert "input_value" not in text
        assert "errors.pydantic.dev" not in text


async def test_rebuild_hook_refuses_like_the_loader(tmp_path: Path) -> None:
    """热重建钩子对凭据文件抛出与加载器同形的 CONFIG_INVALID 而非裸 ValidationError。"""
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text(_CREDENTIALS_PROVIDER_YAML, encoding="utf-8")
    with pytest.raises(BusinessException) as exc_info:
        search_registry._rebuild_runtime_from_yaml(yaml_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.__cause__ is None
    reason = exc.details["reason"]
    assert isinstance(reason, str)
    assert reason.startswith("providers.0.base_url: ")
    assert "userinfo" in reason
    for token in ("alice", "s3cret"):
        assert token not in exc.message
        assert token not in reason


async def test_the_search_registry_administrator_follows_the_settings_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """搜索注册表管理面无覆盖时持久化读取 SERVER_CONFIG_BACKUP_KEEP（单例 2 → 5 次持久化保留 2 份）。"""
    monkeypatch.setattr(
        config_models,
        "settings",
        build_isolated_settings(server=ServerConfig(config_backup_keep=2)),
        raising=False,
    )
    yaml_path = tmp_path / "config.yaml"
    _seed(yaml_path)
    load_search_config(yaml_path)
    admin = SearchRegistryAdminService()

    for index in range(5):
        await admin.create_provider(
            SearchProviderCreateDTO(name=f"rot-{index}", kind="bocha"),
            yaml_path=yaml_path,
        )
    backups = list(tmp_path.glob("config.yaml.bak-*"))
    assert len(backups) == 2


async def test_a_yaml_search_budget_above_the_ceiling_is_refused_naming_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """yaml 预算高于生效上限键：加载拒绝 CONFIG_INVALID 点名两键与 yaml 路径，运行时不换血。"""
    monkeypatch.setattr(
        config_models,
        "settings",
        build_isolated_settings(usage=UsageSettings(daily_budget_max=1_000)),
        raising=False,
    )
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text(
        "search:\n  web_search:\n    daily_budget_global: 5000\n", encoding="utf-8"
    )
    with pytest.raises(BusinessException) as exc_info:
        load_search_config(yaml_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    tokens = re.split(r"[^A-Za-z0-9_]+", exc.message)
    assert "SEARCH_DAILY_BUDGET_GLOBAL" in tokens, exc.message
    assert tokens[tokens.index("SEARCH_DAILY_BUDGET_GLOBAL") + 1] == "5000", exc.message
    assert "USAGE_DAILY_BUDGET_MAX" in tokens, exc.message
    assert tokens[tokens.index("USAGE_DAILY_BUDGET_MAX") + 1] == "1000", exc.message
    assert exc.details["source"] == str(yaml_path)
    assert search_registry.runtime_search_config.web_search.daily_budget_global != 5000


async def test_a_yaml_search_budget_within_a_raised_ceiling_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """yaml 预算位于抬高后的上限键之内：加载成功且运行时携带该值。"""
    monkeypatch.setattr(
        config_models,
        "settings",
        build_isolated_settings(usage=UsageSettings(daily_budget_max=20_000)),
        raising=False,
    )
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text(
        "search:\n  web_search:\n    daily_budget_global: 15000\n", encoding="utf-8"
    )
    config = load_search_config(yaml_path)
    assert config.web_search.daily_budget_global == 15000
    assert search_registry.runtime_search_config.web_search.daily_budget_global == 15000
