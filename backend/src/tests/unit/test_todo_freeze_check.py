"""文档遗留标记冻结门脚本的行为自证。

覆盖 ``scripts/todo_freeze_check.py`` 的十个用例：同一行的两次出现各计
一次、被忽略文件不计数、未被忽略的未跟踪文件照计、命中忽略规则的已跟踪
文件照计、enforce 对回升退出 1 并点名文件、基线一致时退出 0、git 失败时
退出 2 并透出 git 的报错、报告模式的文档总数只数被统计的文件、继承的
``GIT_WORK_TREE`` 不改变计数、真实仓库上门禁整体退出 0。

标记词从被测模块的词表取用，本文件不书写这些字面。脚本以 ``importlib``
从仓库 ``scripts/`` 直接加载（脚本不是 backend/src 包树的成员，无法经包
导入；且 conftest 在收集期把 CWD 切到 scratch 目录，路径一律从本文件
位置推导，不依赖工作目录）。仓库用例在 pytest 临时目录内构建真实 git
仓库（``git init`` + ``git add``）；建仓库的用例在第一条 git 命令之前、
在真实仓库上让门禁问到 git 的用例在第一次门禁调用之前，把 ``HOME`` 与
``XDG_CONFIG_HOME`` 指向空目录、把用户级与系统级 git 配置指向空设备、
清掉环境注入的配置项、模板目录、六个仓库定位变量与 ``GIT_ATTR_SOURCE``
——用户或系统的配置与排除文件（含 XDG 默认排除文件）因此够不着用例。
加载助手在本文件内重复一份而非跨测试模块导入——测试模块之间保持零依赖。
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

#: 仓库根（本文件位于 <repo>/backend/src/tests/unit/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 脚本文本路径。
_SCRIPT_PATH = REPO_ROOT / "scripts" / "todo_freeze_check.py"


def _load_script() -> ModuleType:
    """加载遗留标记冻结门脚本模块（注册到 ``sys.modules`` 以支持内省）。

    Returns:
        已执行完成的脚本模块。
    """
    spec = importlib.util.spec_from_file_location(
        "todo_freeze_check_under_test", _SCRIPT_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {_SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["todo_freeze_check_under_test"] = module
    spec.loader.exec_module(module)
    return module


MODULE = _load_script()

#: 被测门统计的标记词表（从被测模块取用，本文件不书写这些字面）。
MARKERS = MODULE._MARKERS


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
    """隔离 git 环境并把被测模块的根、文档根与基线路径指向新建临时仓库。

    须先于第一条 git 命令调用。

    Returns:
        临时仓库路径（尚未 ``git init``——由用例执行）。
    """
    _isolate_git_environment(monkeypatch, tmp_path)
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setattr(MODULE, "REPO_ROOT", repo)
    monkeypatch.setattr(MODULE, "DOCS_ROOT", repo / "docs")
    monkeypatch.setattr(MODULE, "BASELINE_PATH", tmp_path / "baseline.json")
    return repo


def _write_baseline(counts: dict[str, int]) -> None:
    """向基线路径写入与被测门 schema 相同的基线文件。"""
    payload = {
        "version": MODULE._BASELINE_VERSION,
        "note": "probe",
        "total": sum(counts.values()),
        "files": counts,
    }
    MODULE.BASELINE_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


async def test_counts_each_marker_occurrence_per_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同一行的两次出现各计一次：逐文件计数只收录非零文件。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, "docs/a.md", MARKERS[0] + " " + MARKERS[1] + "\n")
    _write(repo, "docs/clean.md", "干净\n")
    assert MODULE.count_markers() == {"docs/a.md": 2}


async def test_ignored_file_is_not_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """被 git 忽略的文档不计数：被忽略目录之下的文件不入清单。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "docs/evidence/\n")
    _write(repo, "docs/evidence/x.md", MARKERS[0] + "\n")
    assert MODULE.count_markers() == {}


async def test_untracked_file_that_is_not_ignored_is_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未被忽略的未跟踪文档照计。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "")
    _write(repo, "docs/draft.md", MARKERS[0] + "\n")
    assert MODULE.count_markers() == {"docs/draft.md": 1}


async def test_tracked_file_matching_an_ignore_pattern_is_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """命中忽略规则的已跟踪文档照计（git 从不忽略已跟踪文件）。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "*.local.md\n")
    _write(repo, "docs/notes.local.md", MARKERS[0] + "\n")
    _git(repo, "add", "-f", "docs/notes.local.md")
    assert MODULE.count_markers() == {"docs/notes.local.md": 1}


async def test_enforce_exits_one_on_regression_and_names_the_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """基线为空而文档出现标记：enforce 退出 1 并在 stderr 点名文件。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, "docs/a.md", MARKERS[0] + "\n")
    _write_baseline({})
    assert MODULE.main(["--enforce"]) == 1
    assert "docs/a.md" in capsys.readouterr().err


async def test_enforce_passes_at_baseline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """基线与计数一致：enforce 退出 0。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, "docs/a.md", MARKERS[0] + "\n")
    _write_baseline({"docs/a.md": 1})
    assert MODULE.main(["--enforce"]) == 0


async def test_enforce_exits_two_when_git_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """git 返回非零：扫描范围无法判定，enforce 退出 2 并透出 git 的报错。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, "docs/a.md", MARKERS[0] + "\n")
    _write_baseline({"docs/a.md": 1})

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(
            args=["git", "ls-files"],
            returncode=128,
            stdout=b"",
            stderr=b"fatal: not a git repository",
        )

    monkeypatch.setattr(MODULE.git_scope.subprocess, "run", fake_run)
    assert MODULE.main(["--enforce"]) == 2
    assert "fatal: not a git repository" in capsys.readouterr().err


async def test_report_counts_only_files_that_are_counted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """报告模式的文档总数只数被统计的文件：被忽略的不入内。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "docs/evidence/\n")
    _write(repo, "docs/evidence/x.md", MARKERS[0] + "\n")
    _write(repo, "docs/a.md", MARKERS[0] + "\n")
    _write(repo, "docs/b.md", MARKERS[0] + "\n")
    assert MODULE.main([]) == 0
    assert "文档 2 份" in capsys.readouterr().out


async def test_ignored_file_stays_uncounted_under_an_inherited_work_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """继承的 ``GIT_WORK_TREE`` 不交给 git：被忽略文档仍不计数。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "docs/evidence/\n")
    _write(repo, "docs/evidence/x.md", MARKERS[0] + "\n")
    _write(repo, "docs/a.md", MARKERS[0] + "\n")
    (repo / "sub").mkdir()
    monkeypatch.setenv("GIT_WORK_TREE", str(repo / "sub"))
    assert MODULE.count_markers() == {"docs/a.md": 1}


async def test_repository_gate_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """真实仓库上门禁整体通过：棘轮校验无回升。"""
    _isolate_git_environment(monkeypatch, tmp_path)
    assert MODULE.main(["--enforce"]) == 0
