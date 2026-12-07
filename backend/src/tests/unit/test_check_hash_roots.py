"""证据哈希根闭集门脚本的行为自证。

覆盖 ``scripts/check_hash_roots.py`` 的三个纯函数、入口的两个失败分支与
真实仓库上的闭集校验：解析 ``git ls-files -z --stage`` 输出并丢弃子模组
指针（模式 160000）、合并冲突态的同路径多条去重、双向差集按排序返回、
集合相等退出 0 / 存在差集退出 1 并点名文件；git 无法执行或返回非零时
退出 2；真实仓库用例要求 git 已跟踪的每个常规文件都被哈希、被哈希的每个
文件都被 git 跟踪——任一方向出现差集即退出 1；继承的 ``GIT_INDEX_FILE`` /
``GIT_DIR`` 经 ``git_scope`` 剔除，两种指向下入口仍退出 0。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载（脚本不是 backend/src
包树的成员，无法经包导入；且 conftest 在收集期把 CWD 切到 scratch 目录，
路径一律从本文件位置推导，不依赖工作目录）。建临时仓库的用例在第一条
git 命令之前、在真实仓库上让门禁问到 git 的用例在第一次门禁调用之前，
把 ``HOME`` 与 ``XDG_CONFIG_HOME`` 指向空目录、把用户级与系统级 git
配置指向空设备、清掉环境注入的配置项、模板目录、六个仓库定位变量与
``GIT_ATTR_SOURCE``。加载助手在本文件内重复一份而非跨测试模块导入
——测试模块之间保持零依赖。
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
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


def _git(repo: Path, *args: str) -> None:
    """在临时仓库内运行 git 命令（非零退出即抛出）。"""
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _isolate_git_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """隔离 git 环境；须先于第一条 git 命令或第一次门禁调用。

    用户级与系统级配置指向空设备；环境注入的配置（``GIT_CONFIG_COUNT`` 及
    其条目、``GIT_CONFIG_PARAMETERS``）、模板目录、六个仓库定位变量
    （``GIT_DIR``、``GIT_INDEX_FILE``、``GIT_WORK_TREE``、
    ``GIT_OBJECT_DIRECTORY``、``GIT_COMMON_DIR``、``GIT_QUARANTINE_PATH``）
    与属性来源 ``GIT_ATTR_SOURCE`` 一并清掉——用例里的 git 不带上运行它
    的那台机器的 git 配置，临时仓库也不写进别的仓库。

    Args:
        monkeypatch: pytest 的补丁夹具。
        tmp_path: 用例的临时目录（空的家目录建在其下）。
    """
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    for name in (
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_PARAMETERS",
        "GIT_TEMPLATE_DIR",
        "GIT_DIR",
        "GIT_INDEX_FILE",
        "GIT_WORK_TREE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_COMMON_DIR",
        "GIT_QUARANTINE_PATH",
        "GIT_ATTR_SOURCE",
    ):
        monkeypatch.delenv(name, raising=False)
    for name in list(os.environ):
        if name.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
            monkeypatch.delenv(name, raising=False)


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


async def test_parse_tracked_paths_deduplicates_conflict_stages() -> None:
    """合并冲突态下同一路径按 stage 1 / 2 各出现一条——去重为一条。"""
    output = (
        "100644 1111111111111111111111111111111111111111 1\tsrc/a.py\0"
        "100644 2222222222222222222222222222222222222222 2\tsrc/a.py\0"
    )
    assert MODULE.parse_tracked_paths(output) == ["src/a.py"]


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


async def test_main_exits_two_when_git_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """git 返回非零（如不在 git 工作区内）——退出 2 并透出 git 的报错。"""

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(
            args=["git", "ls-files"],
            returncode=128,
            stdout=b"",
            stderr=b"fatal: not a git repository",
        )

    monkeypatch.setattr(MODULE.git_scope.subprocess, "run", fake_run)
    assert MODULE.main([]) == 2
    assert "fatal: not a git repository" in capsys.readouterr().err


async def test_main_exits_two_when_git_is_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """git 可执行文件缺失——退出 2，不以未捕获异常终止。"""

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise FileNotFoundError("No such file or directory: 'git'")

    monkeypatch.setattr(MODULE.git_scope.subprocess, "run", fake_run)
    assert MODULE.main([]) == 2
    assert "No such file or directory" in capsys.readouterr().err


async def test_main_passes_under_inherited_index_and_git_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """继承的 ``GIT_INDEX_FILE`` / ``GIT_DIR`` 不交给 git：两种指向下入口都退出 0。"""
    _isolate_git_environment(monkeypatch, tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q", "-b", "main")
    empty_index = tmp_path / "empty-index"
    empty_index.write_bytes(b"")
    monkeypatch.setenv("GIT_INDEX_FILE", str(empty_index))
    assert MODULE.main([]) == 0
    monkeypatch.delenv("GIT_INDEX_FILE")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    assert MODULE.main([]) == 0
    monkeypatch.delenv("GIT_DIR")


async def test_repository_hashes_every_tracked_file_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """真实仓库闭集校验：git 已跟踪常规文件集合与哈希文件集合相等。"""
    _isolate_git_environment(monkeypatch, tmp_path)
    assert MODULE.main([]) == 0
