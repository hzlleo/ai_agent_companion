"""证据哈希根闭集门脚本的行为自证。

覆盖 ``scripts/check_hash_roots.py`` 的三个纯函数与真实仓库上的闭集校验：
解析 ``git ls-files --stage`` 输出并丢弃子模组指针（模式 160000）、双向
差集按排序返回、集合相等退出 0 / 存在差集退出 1 并点名文件；真实仓库
用例要求 git 已跟踪的每个常规文件都被哈希、被哈希的每个文件都被 git
跟踪——任一方向出现差集即退出 1。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载（脚本不是 backend/src
包树的成员，无法经包导入；且 conftest 在收集期把 CWD 切到 scratch 目录，
路径一律从本文件位置推导，不依赖工作目录）。加载助手在本文件内重复一份
而非跨测试模块导入——测试模块之间保持零依赖。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

#: 仓库根（本文件位于 <repo>/backend/src/tests/unit/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 脚本文本路径。
_SCRIPT_PATH = REPO_ROOT / "scripts" / "check_hash_roots.py"


def _load_script() -> ModuleType:
    """加载闭集门脚本模块（注册到 ``sys.modules`` 以支持内省）。

    Returns:
        已执行完成的脚本模块。
    """
    spec = importlib.util.spec_from_file_location(
        "check_hash_roots_under_test", _SCRIPT_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {_SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_hash_roots_under_test"] = module
    spec.loader.exec_module(module)
    return module


MODULE = _load_script()


async def test_parse_tracked_paths_drops_submodule_pointers() -> None:
    """子模组指针（模式 160000）不进已跟踪文件集合，其余条目排序保留。"""
    output = (
        "100644 1111111111111111111111111111111111111111 0\tbackend/pixi.toml\0"
        "160000 2222222222222222222222222222222222222222 0\tmodels/Qwen3-ASR-0.6B\0"
        "100755 3333333333333333333333333333333333333333 0\tdocker/wechat-gui/entrypoint.sh\0"
    )
    assert MODULE.parse_tracked_paths(output) == [
        "backend/pixi.toml",
        "docker/wechat-gui/entrypoint.sh",
    ]


async def test_diff_lists_missing_and_extra_in_sorted_order() -> None:
    """双向差集各自排序返回：缺登记在前、多登记在后。"""
    missing, extra = MODULE.diff_hashed_against_tracked(
        ["b.py", "c.py"], ["c.py", "a.py"]
    )
    assert missing == ["a.py"]
    assert extra == ["b.py"]


async def test_equal_sets_pass() -> None:
    """两集合同元素不同顺序——差集为空。"""
    assert MODULE.diff_hashed_against_tracked(["b.py", "a.py"], ["a.py", "b.py"]) == (
        [],
        [],
    )


async def test_run_check_exits_one_for_unhashed_tracked_file(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """已跟踪文件未入哈希根——退出 1 并点名该文件。"""
    exit_code = MODULE.run_check(["src/a.py"], [])
    assert exit_code == 1
    assert "src/a.py" in capsys.readouterr().err


async def test_run_check_exits_one_for_untracked_hashed_file(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """本地产物混入哈希——退出 1 并点名该文件。"""
    exit_code = MODULE.run_check([], ["docs/x.md"])
    assert exit_code == 1
    assert "docs/x.md" in capsys.readouterr().err


async def test_run_check_passes_on_equal_sets() -> None:
    """集合相等——退出 0。"""
    assert MODULE.run_check(["a.py"], ["a.py"]) == 0


async def test_repository_hashes_every_tracked_file_and_nothing_else() -> None:
    """真实仓库闭集校验：git 已跟踪常规文件集合与哈希文件集合相等。"""
    assert MODULE.main([]) == 0
