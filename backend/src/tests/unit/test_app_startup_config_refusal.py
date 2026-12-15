"""app 启动期配置拒绝的终端呈现测试——真实 create_app 经 uvicorn LifespanOn。

驱动方式与 uvicorn 生产路径同形：真实 ``create_app()`` 交给 ``uvicorn.Config``
的 lifespan 类，从临时目录按 CWD 发现 ``config.yaml``，捕获到达 stderr 的
文本（uvicorn.error 日志 + 异常 traceback）——启动拒绝的一行即完整诊断。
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

#: 两个坏条目夹在两个好条目之间的 config.yaml（坏条目在下标 1 与 3）。
_SCENARIO_TEXT = """llm:
  models:
    - name: good
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: ""
      model: m
      max_context_length: 8192
      max_input_tokens: 7168
      max_output_tokens: 1024
    - name: missing-output
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: ""
      model: m
      max_context_length: 8192
      max_input_tokens: 7168
    - name: good-two
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: ""
      model: m
      max_context_length: 8192
      max_input_tokens: 7168
      max_output_tokens: 1024
    - name: conflict
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: ""
      model: m
      max_context_length: 8192
      max_input_tokens: 8000
      max_output_tokens: 1024
"""


async def test_startup_failure_names_the_entry_in_the_terminal_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """启动拒绝的终端文本点名坏条目、缺写字段与规则，并以 uvicorn 启动失败行收尾。"""
    (tmp_path / "config.yaml").write_text(_SCENARIO_TEXT, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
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
    assert "missing-output" in text
    assert "max_output_tokens: Field required" in text
    assert "Application startup failed. Exiting." in text
