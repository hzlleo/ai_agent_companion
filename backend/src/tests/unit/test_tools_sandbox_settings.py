"""工具沙盒配置测试——ToolsSandboxSettings env 面映射 / 默认值 / 聚合。

覆盖矩阵：代码默认值（enabled=False——可选运行时锁定决策；经 delenv
隔离构造）；env 覆写（TOOLS_SANDBOX_ 前缀逐键）；校验（timeout 非正
拒绝 / token_env 非空）；Settings 聚合嵌入 + build_isolated_settings
透传（默认关闭 / 注入开启）；conftest 硬覆盖面（S3 隔离锚点）。
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from packages.harness.config.models import Settings, ToolsSandboxSettings
from packages.harness.config.settings import build_isolated_settings

#: ToolsSandboxSettings 的全部 env 键（默认值隔离构造用）。
_ALL_ENV_KEYS = (
    "TOOLS_SANDBOX_ENABLED",
    "TOOLS_SANDBOX_BASE_URL",
    "TOOLS_SANDBOX_TOKEN_ENV",
    "TOOLS_SANDBOX_REQUEST_TIMEOUT_SECONDS",
)


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """删除全部 TOOLS_SANDBOX_ env 键（代码默认值隔离面）。"""
    for key in _ALL_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


class TestDefaults:
    """出厂默认：无环境注入时沙盒保持停用并落在本地回环，聚合分节与隔离构建继承同一形态。"""
    async def test_code_defaults(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """代码默认值：关闭 + 回环端点 + token 间接 + 15s 超时。"""
        _clear_env(monkeypatch)
        settings = ToolsSandboxSettings()
        assert settings.enabled is False
        assert settings.base_url == "http://127.0.0.1:8765"
        assert settings.token_env == "SANDBOX_TOKEN"
        assert settings.request_timeout_seconds == 15.0

    async def test_aggregated_in_settings(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Settings 聚合：tools_sandbox 分节类型与关闭形态（分节字段级默认
        由 test_code_defaults 的新鲜构造覆盖——聚合器字段缺省实例在模块
        导入期即固化，受 conftest env 影响属预期）。"""
        _clear_env(monkeypatch)
        settings = Settings()
        assert isinstance(settings.tools_sandbox, ToolsSandboxSettings)
        assert settings.tools_sandbox.enabled is False

    async def test_isolated_settings_default_off(self) -> None:
        """build_isolated_settings：未注入 = 关闭形态。"""
        settings = build_isolated_settings()
        assert settings.tools_sandbox.enabled is False

    async def test_isolated_settings_passthrough(self) -> None:
        """build_isolated_settings：注入开启形态原样嵌入。"""
        settings = build_isolated_settings(
            tools_sandbox=ToolsSandboxSettings(
                enabled=True,
                base_url="http://127.0.0.1:9999",
                token_env="CUSTOM_SANDBOX_TOKEN",
                request_timeout_seconds=5.0,
            )
        )
        assert settings.tools_sandbox.enabled is True
        assert settings.tools_sandbox.base_url == "http://127.0.0.1:9999"
        assert settings.tools_sandbox.token_env == "CUSTOM_SANDBOX_TOKEN"
        assert settings.tools_sandbox.request_timeout_seconds == 5.0


class TestEnvFace:
    """覆盖通道：前缀变量逐键改写构造结果，测试桩的硬覆盖保证用例不受宿主环境牵连。"""
    async def test_env_overrides(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """env 覆写：TOOLS_SANDBOX_ 前缀逐键生效。"""
        monkeypatch.setenv("TOOLS_SANDBOX_ENABLED", "true")
        monkeypatch.setenv("TOOLS_SANDBOX_BASE_URL", "http://10.0.0.5:8765")
        monkeypatch.setenv("TOOLS_SANDBOX_TOKEN_ENV", "CUSTOM_SANDBOX_TOKEN")
        monkeypatch.setenv("TOOLS_SANDBOX_REQUEST_TIMEOUT_SECONDS", "8.5")
        settings = ToolsSandboxSettings()
        assert settings.enabled is True
        assert settings.base_url == "http://10.0.0.5:8765"
        assert settings.token_env == "CUSTOM_SANDBOX_TOKEN"
        assert settings.request_timeout_seconds == 8.5

    async def test_conftest_hard_overrides_active(self) -> None:
        """conftest 硬覆盖：默认关闭 + 测试 token 间接（S3 隔离面）。"""
        settings = ToolsSandboxSettings()
        assert settings.enabled is False
        assert settings.token_env == "SANDBOX_TEST_TOKEN"


class TestValidation:
    """守门规则：零或负超时即拒，空凭证名与空端点同样拦下，聚合处报错点名问题键。"""
    async def test_timeout_must_be_positive(self) -> None:
        """校验：request_timeout_seconds 非正拒绝。"""
        with pytest.raises(ValidationError):
            ToolsSandboxSettings(request_timeout_seconds=0)
        with pytest.raises(ValidationError):
            ToolsSandboxSettings(request_timeout_seconds=-1.0)

    async def test_token_env_must_be_non_empty(self) -> None:
        """校验：token_env 留空的子配置可单独构造，聚合进 Settings 即拒绝并点名该键（名字拒绝启动锚点）。"""
        sub_config = ToolsSandboxSettings(token_env="")
        assert sub_config.token_env == ""
        with pytest.raises(ValidationError) as exc_info:
            Settings(tools_sandbox=sub_config)
        assert "TOOLS_SANDBOX_TOKEN_ENV" in str(exc_info.value)

    async def test_base_url_must_be_non_empty(self) -> None:
        """校验：base_url 空串拒绝。"""
        with pytest.raises(ValidationError):
            ToolsSandboxSettings(base_url="")
