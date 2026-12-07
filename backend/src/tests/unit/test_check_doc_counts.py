"""文档数字真相门脚本措辞扫描范围的行为自证。

覆盖 ``scripts/check_doc_counts.py`` 的九个用例：解析 ``git ls-files``
的 NUL 分隔输出并按尾部斜杠分出目录前缀与文件、剔除忽略条目时保留形似
路径（``docs/evidence2`` 不落入 ``docs/evidence/`` 的射程）与传入顺序、
被忽略文件与被忽略目录之下的文件不报、未忽略的未跟踪文件照报、命中忽略
规则的已跟踪文件照报、git 无法执行时入口退出 2、git 失败时退出 2 并把
git 的报错写到 stderr、真实仓库上门禁整体退出 0。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载（脚本不是 backend/src
包树的成员，无法经包导入；且 conftest 在收集期把 CWD 切到 scratch 目录，
路径一律从本文件位置推导，不依赖工作目录）。仓库用例在 pytest 临时目录
内构建真实 git 仓库（``git init`` + ``git add``，不提交），并在第一条
git 命令之前把 ``HOME`` 与 ``XDG_CONFIG_HOME`` 指向空目录、把用户级与
系统级 git 配置指向空设备——用户或系统的配置与排除文件（含 XDG 默认
排除文件）因此够不着用例。加载助手在本文件内重复一份而非跨测试模块
导入——测试模块之间保持零依赖。
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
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


def _use_repo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """隔离 git 环境并把被测模块的根指向新建的临时仓库；须先于第一条 git 命令。

    Returns:
        临时仓库路径（尚未 ``git init``——由用例执行）。
    """
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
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


async def test_parse_ignored_entries_splits_directories_and_files() -> None:
    """NUL 分隔的输出按尾部斜杠分桶：目录前缀与文件各自成集合。"""
    assert MODULE.parse_ignored_entries("a/b/\0c/d\0\0") == (
        frozenset({"a/b/"}),
        frozenset({"c/d"}),
    )


async def test_drop_ignored_files_keeps_lookalike_paths(tmp_path: Path) -> None:
    """目录前缀保留尾部斜杠：``docs/evidence2`` 不落入 ``docs/evidence/`` 射程。"""
    relatives = (
        "docs/evidence/x.md",
        "docs/evidence2/x.md",
        "backend/coverage.json",
        "src/a.py",
    )
    candidates = [tmp_path / relative for relative in relatives]
    kept = MODULE.drop_ignored_files(
        candidates,
        frozenset({"docs/evidence/"}),
        frozenset({"backend/coverage.json"}),
        root=tmp_path,
    )
    assert [path.relative_to(tmp_path).as_posix() for path in kept] == [
        "docs/evidence2/x.md",
        "src/a.py",
    ]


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

    monkeypatch.setattr(MODULE.subprocess, "run", fake_run)
    assert MODULE.main() == 2
    assert "fatal: not a git repository" in capsys.readouterr().err


async def test_main_exits_two_when_git_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """git 可执行文件缺失——入口退出 2，不以未捕获异常终止。"""

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise FileNotFoundError("No such file or directory: 'git'")

    monkeypatch.setattr(MODULE.subprocess, "run", fake_run)
    assert MODULE.main() == 2


async def test_repository_gate_passes() -> None:
    """真实仓库上门禁整体通过：计数一致、措辞无命中、git 判定可用。"""
    assert MODULE.main() == 0
