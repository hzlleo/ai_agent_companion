"""文档数字真相门脚本措辞扫描范围的行为自证。

覆盖 ``scripts/check_doc_counts.py`` 的十四个用例：被忽略文件与被忽略
目录之下的文件不报、未被忽略的未跟踪文件照报、命中忽略规则的已跟踪
文件照报、索引里的 gitlink 路径不走树（带或不带 ``.git`` 目录）、未登记
的嵌套仓库照扫而其路径被忽略后整目录不入扫描面、异处同名目录不受
gitlink 修剪牵连、gitlink 清单失败时入口退出 2、被忽略清单失败时入口
退出 2、继承的 ``GIT_WORK_TREE`` 不改变扫描面、git 无法执行时入口退出 2、
git 失败时退出 2 并把 git 的报错写到 stderr、真实仓库上门禁整体退出 0。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载（脚本不是 backend/src
包树的成员，无法经包导入；且 conftest 在收集期把 CWD 切到 scratch 目录，
路径一律从本文件位置推导，不依赖工作目录）。仓库用例在 pytest 临时目录
内构建真实 git 仓库（``git init`` + ``git add``，嵌套仓库需要提交的场合
以显式身份提交）；建仓库的用例在第一条 git 命令之前、在真实仓库上让
门禁问到 git 的用例在第一次门禁调用之前，把 ``HOME`` 与
``XDG_CONFIG_HOME`` 指向空目录、把用户级与系统级 git 配置指向空设备、
清掉环境注入的配置项、模板目录、六个仓库定位变量与 ``GIT_ATTR_SOURCE``
——用户或系统的配置与排除文件（含 XDG 默认排除文件）因此够不着用例。
加载助手在本文件内重复一份而非跨测试模块导入——测试模块之间保持零依赖。
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

import pytest

#: 仓库根（本文件位于 <repo>/backend/src/tests/unit/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 脚本文本路径。
_SCRIPT_PATH = REPO_ROOT / "scripts" / "check_doc_counts.py"

# 门禁禁止的裸行锁存储引擎泛称；由两段字面拼接而成，避免本文件的源码
# 文本命中该措辞规则而被门禁点名。
PHRASE = "Inno" + "DB"


def _load_script() -> ModuleType:
    """加载文档数字真相门脚本模块（注册到 ``sys.modules`` 以支持内省）。

    Returns:
        已执行完成的脚本模块。
    """
    spec = importlib.util.spec_from_file_location(
        "check_doc_counts_under_test", _SCRIPT_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {_SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_doc_counts_under_test"] = module
    spec.loader.exec_module(module)
    return module


MODULE = _load_script()


def _git(repo: Path, *args: str) -> None:
    """在临时仓库内运行 git 命令（非零退出即抛出）。"""
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _write(repo: Path, relative: str, text: str) -> Path:
    """在临时仓库内写入 UTF-8 文本文件并返回其路径。"""
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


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


def _use_repo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """隔离 git 环境并把被测模块的根指向新建的临时仓库；须先于第一条 git 命令。

    Returns:
        临时仓库路径（尚未 ``git init``——由用例执行）。
    """
    _isolate_git_environment(monkeypatch, tmp_path)
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setattr(MODULE, "REPO_ROOT", repo)
    monkeypatch.setattr(MODULE, "_WORDING_ROOT", repo)
    return repo


def _located(problems: list[str]) -> list[tuple[str, int]]:
    """把问题串缩减为（路径, 行号）二元组列表（机器值断言用）。"""
    located: list[tuple[str, int]] = []
    for problem in problems:
        path, line, _ = problem.split(":", 2)
        located.append((path, int(line)))
    return located


def _names(paths: list[Path]) -> list[str]:
    """把路径列表缩减为相对仓库根的 POSIX 路径列表。"""
    return [path.relative_to(MODULE.REPO_ROOT).as_posix() for path in paths]


def _nested_repository(parent: Path, relative: str, *files: tuple[str, str]) -> str:
    """在 parent 下 relative 处创建嵌套 git 仓库：写入文件、提交并返回提交号。

    Args:
        parent: 外层目录（嵌套仓库创建在其下 relative 处）。
        relative: 嵌套仓库相对 parent 的路径。
        files: （相对嵌套仓库根的路径, 文本）对。

    Returns:
        嵌套仓库的 HEAD 提交号。
    """
    nested = parent / relative
    nested.mkdir(parents=True)
    _git(nested, "init", "-q", "-b", "main")
    for name, text in files:
        path = nested / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(nested, "add", ".")
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=probe",
            "-c",
            "user.email=probe@example.invalid",
            "commit",
            "-q",
            "-m",
            "probe",
        ],
        cwd=nested,
        check=True,
        capture_output=True,
    )
    done = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=nested,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


async def test_ignored_file_is_not_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """被 git 忽略的文件不入扫描面：短语不报，扫描清单只含未忽略文件。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "notes.local.md\n")
    _write(repo, "notes.local.md", PHRASE + "\n")
    _write(repo, "README.md", "clean\n")
    _git(repo, "add", "README.md")
    assert MODULE._wording_problems() == []
    assert _names(MODULE._wording_files()) == ["README.md"]


async def test_untracked_file_that_is_not_ignored_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未被忽略的未跟踪文件仍在扫描面：短语照报。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "")
    _write(repo, "draft.md", PHRASE + "\n")
    assert _located(MODULE._wording_problems()) == [("draft.md", 1)]


async def test_tracked_file_matching_an_ignore_pattern_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """命中忽略规则的已跟踪文件仍在扫描面（git 从不忽略已跟踪文件）。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "*.local.md\n")
    _write(repo, "kept.local.md", PHRASE + "\n")
    _write(repo, "notes.local.md", PHRASE + "\n")
    _git(repo, "add", "-f", "kept.local.md")
    assert _located(MODULE._wording_problems()) == [("kept.local.md", 1)]


async def test_file_under_an_ignored_directory_is_not_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """被忽略目录之下的文件不入扫描面：只报目录外的未忽略文件。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "scratch/\n")
    _write(repo, "scratch/bad.md", PHRASE + "\n")
    _write(repo, "draft.md", PHRASE + "\n")
    assert _located(MODULE._wording_problems()) == [("draft.md", 1)]


async def test_gitlink_path_is_not_scanned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """索引里的 gitlink 路径不走树：子模组内容（含其忽略的文件）不入扫描面。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    sha = _nested_repository(
        repo, "vendor/lib", (".gitignore", "junk/\n"), ("junk/y.md", PHRASE + "\n")
    )
    _git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},vendor/lib")
    _write(repo, "draft.md", PHRASE + "\n")
    assert _located(MODULE._wording_problems()) == [("draft.md", 1)]
    assert _names(MODULE._wording_files()) == ["draft.md"]


async def test_gitlink_path_without_a_git_directory_is_not_scanned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """gitlink 路径不带 ``.git`` 目录同样不走树：指针在索引即足够。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    sha = _nested_repository(tmp_path, "seed", ("seed.txt", "seed\n"))
    _write(repo, "vendor/lib/note.md", PHRASE + "\n")
    _git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},vendor/lib")
    assert MODULE._wording_problems() == []
    assert _names(MODULE._wording_files()) == []


async def test_untracked_nested_repository_is_scanned_unless_its_path_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未登记为 gitlink 的嵌套仓库照扫；其路径被忽略后整目录不入扫描面。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "")
    _nested_repository(repo, "vendor/tool", ("notes.md", PHRASE + "\n"))
    assert _located(MODULE._wording_problems()) == [("vendor/tool/notes.md", 1)]
    _write(repo, ".gitignore", "vendor/\n")
    assert MODULE._wording_problems() == []


async def test_directory_named_like_a_gitlink_elsewhere_is_still_scanned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """gitlink 按整条仓库相对路径修剪：异处同名目录不受牵连。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    sha = _nested_repository(
        repo, "vendor/lib", (".gitignore", "junk/\n"), ("junk/y.md", PHRASE + "\n")
    )
    _git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},vendor/lib")
    _write(repo, "tools/lib/keep.md", PHRASE + "\n")
    assert _located(MODULE._wording_problems()) == [("tools/lib/keep.md", 1)]


async def test_scope_cannot_be_judged_when_the_gitlink_listing_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """gitlink 清单失败 = 扫描范围无法判定：入口退出 2。"""

    def fake_run_git(args: Sequence[str], *, root: Path) -> str:
        if "--stage" in args:
            raise RuntimeError(
                "git ls-files 失败（门禁需要在 git 工作区内运行）: "
                "fatal: not a git repository"
            )
        return ""

    monkeypatch.setattr(MODULE.git_scope, "run_git", fake_run_git)
    assert MODULE.main() == 2


async def test_scope_cannot_be_judged_when_the_ignored_listing_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """被忽略清单失败 = 扫描范围无法判定：入口退出 2。"""

    def fake_run_git(args: Sequence[str], *, root: Path) -> str:
        if "--ignored" in args:
            raise RuntimeError(
                "git ls-files 失败（门禁需要在 git 工作区内运行）: "
                "fatal: not a git repository"
            )
        return ""

    monkeypatch.setattr(MODULE.git_scope, "run_git", fake_run_git)
    assert MODULE.main() == 2


async def test_scan_scope_is_unchanged_under_inherited_work_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """继承的 ``GIT_WORK_TREE`` 不交给 git：扫描面与干净时一致。"""
    _isolate_git_environment(monkeypatch, tmp_path)
    clean = _names(MODULE._wording_files())
    assert clean
    monkeypatch.setenv("GIT_WORK_TREE", str(REPO_ROOT / "backend"))
    assert _names(MODULE._wording_files()) == clean


async def test_main_exits_two_when_git_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """git 返回非零——扫描范围无法判定，入口退出 2 并透出 git 的报错。"""

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(
            args=["git", "ls-files"],
            returncode=128,
            stdout=b"",
            stderr=b"fatal: not a git repository",
        )

    monkeypatch.setattr(MODULE.git_scope.subprocess, "run", fake_run)
    assert MODULE.main() == 2
    assert "fatal: not a git repository" in capsys.readouterr().err


async def test_main_exits_two_when_git_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """git 可执行文件缺失——入口退出 2，不以未捕获异常终止。"""

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise FileNotFoundError("No such file or directory: 'git'")

    monkeypatch.setattr(MODULE.git_scope.subprocess, "run", fake_run)
    assert MODULE.main() == 2


async def test_repository_gate_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """真实仓库上门禁整体通过：计数一致、措辞无命中、git 判定可用。"""
    _isolate_git_environment(monkeypatch, tmp_path)
    assert MODULE.main() == 0
