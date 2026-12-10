"""环境变量名字段规则测试——留空拒绝启动的聚合校验与单例延迟构造。

覆盖矩阵：必填名字键逐键留空的聚合拒绝（env 键经各分节自身 env_prefix
读取——聚合器嵌套字段缺省实例在模块导入期即固化，用例以「进程环境留空
→ 分节新鲜构造 → 聚合」驱动真实读取面）；纯空白同罪；可选名字键留空
合法；导入不构造单例 / 首次访问拒绝（子进程自建最小环境——测试进程的
conftest 硬覆盖恒为非空名字，必须看到留空名字的用例不得继承本进程环境）；
出厂模板的值可直接构造单例。
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from packages.harness.config import wizard_paths
from packages.harness.config.env_names import declared_env_name_keys, required_env_name_defaults
from packages.harness.config.models import (
    ChannelsSettings,
    QqChannelSettings,
    SeekDBSettings,
    ServerConfig,
    Settings,
    TelegramSettings,
    ToolsBrowserSidecarSettings,
    ToolsSandboxSettings,
    WecomChannelSettings,
)
from packages.harness.config.wizard_parsers import parse_env_template

#: 被测源码根（backend/src——子进程经 sys.path 注入后导入被测模块）。
_SRC_DIR = Path(__file__).resolve().parents[2]

#: 子进程等待上限（秒）——进程级有界等待，无轮询。
_SUBPROCESS_TIMEOUT_SECONDS = 60

#: 必填名字键 → 聚合时新鲜构造的对应分节（读取留空 env 的真实构造面）。
_AGGREGATE_READ_PATHS: dict[str, Callable[[], dict[str, object]]] = {
    "SERVER_ADMIN_TOKEN_ENV": lambda: {"server": ServerConfig()},
    "TELEGRAM_BOT_TOKEN_ENV": lambda: {
        "channels": ChannelsSettings(telegram=TelegramSettings())
    },
    "QQ_ACCESS_TOKEN_ENV": lambda: {"channels": ChannelsSettings(qq=QqChannelSettings())},
    "QQ_WEBHOOK_TOKEN_ENV": lambda: {"channels": ChannelsSettings(qq=QqChannelSettings())},
    "WECOM_SECRET_ENV": lambda: {"channels": ChannelsSettings(wecom=WecomChannelSettings())},
    "TOOLS_SANDBOX_TOKEN_ENV": lambda: {"tools_sandbox": ToolsSandboxSettings()},
    "TOOLS_BROWSER_SIDECAR_TOKEN_ENV": lambda: {
        "tools_browser_sidecar": ToolsBrowserSidecarSettings()
    },
}


def _template_env_values() -> dict[str, str]:
    """出厂 ``.env.example`` 的 ``键 → 值`` 全表（子进程环境用）。"""
    return {field.key: field.default for field in parse_env_template(wizard_paths.ENV_EXAMPLE)}


def _run_python(
    code: str,
    env_extra: dict[str, str],
    work_dir: Path,
) -> subprocess.CompletedProcess[str]:
    """在自建最小环境中运行解释器（不继承测试进程环境）。

    基底只带 ``PATH`` / ``HOME``，再叠加用例所需的键值——conftest 的
    硬覆盖与开发者 shell 的同名变量都不会进入子进程。

    Args:
        code: 传给 ``python -c`` 的程序文本。
        env_extra: 叠加在最小基底之上的 env 键值。
        work_dir: 子进程工作目录（空目录 = 无 ``.env`` 可读）。

    Returns:
        捕获 stdout / stderr 的完成结果（有界超时）。
    """
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
    }
    env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=work_dir,
        env=env,
        capture_output=True,
        text=True,
        timeout=_SUBPROCESS_TIMEOUT_SECONDS,
        check=False,
    )


@pytest.mark.parametrize(
    ("blank_key", "declared_default"),
    sorted(required_env_name_defaults().items()),
)
async def test_blank_required_env_name_refuses_settings(
    blank_key: str, declared_default: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """任一必填名字键在进程环境留空：读取该键的 Settings 构造即拒绝并点名键与默认值。"""
    monkeypatch.setenv(blank_key, "")
    aggregate_kwargs = _AGGREGATE_READ_PATHS[blank_key]()
    with pytest.raises(ValidationError) as exc_info:
        Settings(**aggregate_kwargs)
    assert blank_key in str(exc_info.value)
    assert f"（可填 {declared_default}）" in str(exc_info.value)


async def test_every_blank_required_env_name_is_named_at_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """两个名字键同时留空：一次拒绝文本同时点名两键。"""
    monkeypatch.setenv("SERVER_ADMIN_TOKEN_ENV", "")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN_ENV", "")
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            server=ServerConfig(),
            channels=ChannelsSettings(telegram=TelegramSettings()),
        )
    text = str(exc_info.value)
    assert "SERVER_ADMIN_TOKEN_ENV" in text
    assert "TELEGRAM_BOT_TOKEN_ENV" in text


async def test_whitespace_only_env_name_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """纯空白名字与空串同罪：Settings 构造期拒绝并点名该键。"""
    monkeypatch.setenv("SERVER_ADMIN_TOKEN_ENV", "   ")
    with pytest.raises(ValidationError) as exc_info:
        Settings(server=ServerConfig())
    assert "SERVER_ADMIN_TOKEN_ENV" in str(exc_info.value)


async def test_optional_env_name_may_stay_blank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """可选名字键留空合法：它是声明的名字字段但不在必填面内，Settings 照常构造。"""
    monkeypatch.setenv("SEEKDB_PASSWORD_ENV", "")
    assert "SEEKDB_PASSWORD_ENV" in declared_env_name_keys()
    assert "SEEKDB_PASSWORD_ENV" not in required_env_name_defaults()
    settings = Settings(seekdb=SeekDBSettings())
    assert isinstance(settings, Settings)


async def test_sub_config_alone_tolerates_a_blank_name_until_aggregated() -> None:
    """名字留空的子配置可单独构造；聚合进 Settings 即拒绝并点名该键。"""
    sub_config = ServerConfig(admin_token_env="")
    assert sub_config.admin_token_env == ""
    with pytest.raises(ValidationError) as exc_info:
        Settings(server=sub_config)
    assert "SERVER_ADMIN_TOKEN_ENV" in str(exc_info.value)


@pytest.mark.parametrize(
    "invisible_name",
    [
        pytest.param("\u200b", id="zero-width-space"),
        pytest.param("\ufeff", id="bom"),
        pytest.param("\u2060", id="word-joiner"),
        pytest.param("ADMIN\u200b_AUTH_TOKEN", id="inside-a-name"),
    ],
)
async def test_name_with_invisible_characters_is_refused(invisible_name: str) -> None:
    """含不可见字符的名字（整串或夹在字母间）与留空同罪：聚合构造期拒绝并点名该键。"""
    with pytest.raises(ValidationError) as exc_info:
        Settings(server=ServerConfig(admin_token_env=invisible_name))
    assert "SERVER_ADMIN_TOKEN_ENV" in str(exc_info.value)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("#todo", id="hash-todo"),
        pytest.param("# fill me", id="space-comment"),
        pytest.param(" # x", id="quoted-space-comment"),
    ],
)
async def test_comment_shaped_env_name_is_refused(value: str) -> None:
    """以 # 开头的名字（含带引号、前导空格的注释）是在写注释而不是写名字：聚合构造期拒绝并点名该键。"""
    with pytest.raises(ValidationError) as exc_info:
        Settings(server=ServerConfig(admin_token_env=value))
    assert "SERVER_ADMIN_TOKEN_ENV" in str(exc_info.value)


async def test_the_singleton_is_built_once_and_cached() -> None:
    """单例首次访问构建并缓存：同进程重复访问为同一实例且模块全局落位。"""
    import packages.harness.config.models as models_module

    first = models_module.settings
    assert models_module.settings is first
    assert "settings" in vars(models_module)


async def test_importing_the_models_module_does_not_construct_settings(
    tmp_path: Path,
) -> None:
    """导入 config.models 不构造单例：模块全局里没有 settings（七键全空仍导入成功）。"""
    code = (
        "import sys; sys.path.insert(0, r'" + str(_SRC_DIR) + "'); "
        "import packages.harness.config.models as models_module; "
        "print('settings' in vars(models_module))"
    )
    env_extra = dict.fromkeys(required_env_name_defaults(), "")
    completed = _run_python(code, env_extra, tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "False"


async def test_first_access_of_the_singleton_refuses_with_a_named_error(
    tmp_path: Path,
) -> None:
    """首次访问单例即拒绝：错误文本点名留空键与拒绝启动，无 pydantic 输入转储。"""
    env_extra = _template_env_values()
    env_extra["SERVER_ADMIN_TOKEN_ENV"] = ""
    code = (
        "import sys; sys.path.insert(0, r'" + str(_SRC_DIR) + "'); "
        "from packages.harness.config.models import settings"
    )
    completed = _run_python(code, env_extra, tmp_path)
    assert completed.returncode != 0
    assert "SERVER_ADMIN_TOKEN_ENV" in completed.stderr
    assert "（可填 ADMIN_AUTH_TOKEN）" in completed.stderr
    assert "拒绝启动" in completed.stderr
    assert "input_value" not in completed.stderr


async def test_the_shipped_template_constructs_settings(tmp_path: Path) -> None:
    """出厂模板的值即环境：单例构造成功且 admin 名字键取声明默认值。"""
    env_extra = _template_env_values()
    declared = required_env_name_defaults()
    for key, default in declared.items():
        assert env_extra[key] == default
    code = (
        "import sys; sys.path.insert(0, r'" + str(_SRC_DIR) + "'); "
        "from packages.harness.config.models import settings; "
        "print(settings.server.admin_token_env)"
    )
    completed = _run_python(code, env_extra, tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "ADMIN_AUTH_TOKEN"
