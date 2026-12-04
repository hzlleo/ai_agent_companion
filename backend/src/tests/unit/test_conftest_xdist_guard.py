"""conftest 的 xdist 相对路径守卫——静默 0 收集必须变成显式报错。

覆盖两组场景：

    - 助手单测：以 ``runpy`` 执行真实 ``src/conftest.py`` 源文件（与会话
      启动同源），用假 config 驱动 ``_reject_xdist_relative_args``——
      非 xdist / ``-n 0`` / 绝对路径 / ``--pyargs`` 形态一律放行，
      xdist 加相对路径（含 ``::`` 节点后缀形态）或空收集面即
      ``pytest.UsageError``；
    - 端到端：真实 ``pytest -n 2 --collect-only`` 子进程——相对路径以
      退出码 4 失败且 stderr 携带守卫指引，绝对路径阴性对照收集齐全。

端到端必须以 backend 根为子进程 CWD：在继承的 scratch CWD 下 conftest
不加载、pytest 自身也以退出码 4 终止，只断言退出码会假绿。
"""

from __future__ import annotations

import asyncio
import os
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

#: 后端源码根 conftest（守卫助手的真实源文件）。
_CONFTEST_PATH = Path(__file__).resolve().parents[2] / "conftest.py"

#: backend 根（含 pyproject.toml；端到端子进程的工作目录）。
_BACKEND_ROOT = Path(__file__).resolve().parents[3]

#: 端到端采集对象（相对形态 / 绝对形态同文件，12 个用例）。
_E2E_RELATIVE = "src/tests/unit/test_whatsapp_settings.py"

#: 守卫报错文案的两个稳定锚点（指向绝对路径与推荐任务）。
_GUARD_ANCHORS = ("绝对路径", "pixi run tests-all")


def _load_conftest_module() -> SimpleNamespace:
    """以 runpy 执行真实 conftest 源文件并返回其命名空间。

    conftest 导入期会 chdir 到一次性 scratch 目录（CWD 隔离），执行后
    必须恢复调用方 CWD，避免污染同一进程内的后续用例。

    Returns:
        含 ``_reject_xdist_relative_args`` 等顶层符号的命名空间。
    """
    cwd = Path.cwd()
    try:
        namespace = runpy.run_path(str(_CONFTEST_PATH), run_name="conftest_xdist_guard")
    finally:
        os.chdir(cwd)
    return SimpleNamespace(**namespace)


def _fake_config(
    numprocesses: int | None,
    file_or_dir: list[str],
    pyargs: bool = False,
) -> SimpleNamespace:
    """构造守卫助手消费的最小 config 替身（只含读取的三个选项）。

    Args:
        numprocesses: ``-n`` 解析后的 worker 数（worker 侧为 None）。
        file_or_dir: 位置参数列表（裸调用为空列表）。
        pyargs: ``--pyargs`` 开关（模块名形态位置参数时为 True）。

    Returns:
        duck-type 兼容 ``pytest.Config`` 读取面的替身。
    """
    return SimpleNamespace(
        option=SimpleNamespace(
            numprocesses=numprocesses,
            file_or_dir=file_or_dir,
            pyargs=pyargs,
        )
    )


async def test_non_xdist_run_is_noop() -> None:
    """未加 ``-n``（numprocesses 为 None）时守卫不触发。"""
    module = _load_conftest_module()
    module._reject_xdist_relative_args(_fake_config(None, ["src/tests/"]))


async def test_zero_processes_is_noop() -> None:
    """``-n 0``（串行语义）时守卫不触发，相对路径照常可用。"""
    module = _load_conftest_module()
    module._reject_xdist_relative_args(_fake_config(0, ["src/tests/"]))


async def test_xdist_relative_path_raises_usage_error() -> None:
    """xdist 加相对路径参数——守卫以 ``pytest.UsageError`` 显式失败。"""
    module = _load_conftest_module()
    with pytest.raises(pytest.UsageError, match="pixi run tests-all"):
        module._reject_xdist_relative_args(
            _fake_config(2, ["src/tests/unit/test_whatsapp_settings.py"])
        )


async def test_xdist_relative_node_id_raises_usage_error() -> None:
    """相对路径带 ``::`` 节点后缀同样触发（守卫按 ``::`` 前的路径段判定）。"""
    module = _load_conftest_module()
    with pytest.raises(pytest.UsageError):
        module._reject_xdist_relative_args(
            _fake_config(4, [f"{_E2E_RELATIVE}::test_rejects_prod_without_credentials"])
        )


async def test_xdist_empty_positionals_raises_usage_error() -> None:
    """裸 ``pytest -n N``（位置参数为空）同样触发——收集面在 xdist 下不可靠。"""
    module = _load_conftest_module()
    with pytest.raises(pytest.UsageError):
        module._reject_xdist_relative_args(_fake_config(2, []))


async def test_xdist_absolute_path_is_noop() -> None:
    """xdist 加绝对路径参数——守卫放行（任务定义的合法形态）。"""
    module = _load_conftest_module()
    absolute = str(_BACKEND_ROOT / _E2E_RELATIVE)
    module._reject_xdist_relative_args(_fake_config(2, [absolute]))


async def test_xdist_pyargs_is_noop() -> None:
    """``--pyargs`` 形态（模块名位置参数没有路径语义）守卫放行。"""
    module = _load_conftest_module()
    module._reject_xdist_relative_args(_fake_config(2, ["app"], pyargs=True))


async def test_e2e_xdist_relative_path_fails_with_guard_message() -> None:
    """端到端：真实 ``pytest -n 2`` 相对路径——退出码 4 且 stderr 带守卫指引。"""
    assert (_BACKEND_ROOT / "pyproject.toml").is_file()
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "pytest",
        _E2E_RELATIVE,
        "-n",
        "2",
        "--collect-only",
        "-q",
        "-p",
        "no:cacheprovider",
        cwd=_BACKEND_ROOT,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
    assert proc.returncode == 4
    stderr_text = stderr.decode("utf-8", errors="replace")
    for anchor in _GUARD_ANCHORS:
        assert anchor in stderr_text, f"stderr 缺守卫锚点 {anchor}: {stderr_text!r}"
    assert stdout == b"" or b"tests collected" not in stdout


async def test_e2e_xdist_absolute_path_collects_everything() -> None:
    """端到端阴性对照：同文件绝对路径 + ``-n 2``——收集齐全退出码 0。"""
    absolute = str(_BACKEND_ROOT / _E2E_RELATIVE)
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "pytest",
        absolute,
        "-n",
        "2",
        "--collect-only",
        "-q",
        "-p",
        "no:cacheprovider",
        cwd=_BACKEND_ROOT,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, _stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
    assert proc.returncode == 0
    assert "12 tests collected" in stdout.decode("utf-8", errors="replace")
