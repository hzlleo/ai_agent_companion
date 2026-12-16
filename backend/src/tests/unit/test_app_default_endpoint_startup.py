"""app 启动期的默认端点兜底测试——真实 create_app 经 uvicorn LifespanOn。

驱动方式与 uvicorn 生产路径同形：真实 ``create_app()`` 交给 ``uvicorn.Config``
的 lifespan 类，从临时目录按 CWD 发现 ``config.yaml``（两例均不提供该文件），
捕获到达 stderr 的文本（uvicorn.error 日志 + 异常 traceback）——启动成功
与否与终端一行即完整诊断。
"""

from __future__ import annotations

import io
import logging
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest
import uvicorn

from app.main import create_app
from packages.harness.config.loader import reset_config_runtime_state
from packages.harness.config.model_entry import ModelRole
from packages.harness.config.model_resolver import get_model_resolver


def _set_limit_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """设置默认端点三个能力键（base_url / model 两键已由根 conftest 提供）。"""
    monkeypatch.setenv("LLM_MAX_CONTEXT_LENGTH", "32768")
    monkeypatch.setenv("LLM_MAX_INPUT_TOKENS", "30720")
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "2048")


async def test_startup_without_a_config_file_resolves_chat_from_the_default_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """无 config.yaml 且默认端点配置齐全：启动成功，chat 角色由兜底条目承接。"""
    monkeypatch.chdir(tmp_path)
    _set_limit_env(monkeypatch)
    captured = io.StringIO()
    handler = logging.StreamHandler(captured)
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    uvicorn_error = logging.getLogger("uvicorn.error")
    propagate = uvicorn_error.propagate
    uvicorn_error.addHandler(handler)
    uvicorn_error.propagate = False
    lifespan = None
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(captured):
            config = uvicorn.Config(create_app(), log_config=None, lifespan="on")
            config.load()
            lifespan = config.lifespan_class(config)
            await lifespan.startup()
        assert lifespan.startup_failed is False
        assert (
            get_model_resolver().resolve(ModelRole.CHAT).name == "llm-default-endpoint"
        )
    finally:
        uvicorn_error.removeHandler(handler)
        uvicorn_error.propagate = propagate
        if lifespan is not None and not lifespan.startup_failed:
            await lifespan.shutdown()
        reset_config_runtime_state()


async def test_a_refused_base_url_refuses_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """携带 userinfo 的 LLM_BASE_URL：启动拒绝，终端文本点名 base_url 且不回显 URL。"""
    monkeypatch.chdir(tmp_path)
    bad_url = "https://alice:s3cret@example.com/v1"
    monkeypatch.setenv("LLM_BASE_URL", bad_url)
    _set_limit_env(monkeypatch)
    captured = io.StringIO()
    handler = logging.StreamHandler(captured)
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    uvicorn_error = logging.getLogger("uvicorn.error")
    propagate = uvicorn_error.propagate
    uvicorn_error.addHandler(handler)
    uvicorn_error.propagate = False
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(captured):
            config = uvicorn.Config(create_app(), log_config=None, lifespan="on")
            config.load()
            lifespan = config.lifespan_class(config)
            await lifespan.startup()
    finally:
        uvicorn_error.removeHandler(handler)
        uvicorn_error.propagate = propagate
        reset_config_runtime_state()
    text = captured.getvalue()
    assert lifespan.startup_failed is True
    assert "base_url" in text
    assert bad_url not in text
    assert "alice" not in text
    assert "s3cret" not in text
