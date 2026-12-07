"""向 git 询问仓库表述范围的共用助手模块的行为自证。

覆盖 ``scripts/git_scope.py`` 的十二个用例：环境副本剔除 ``GIT_DIR`` /
``GIT_INDEX_FILE`` / ``GIT_WORK_TREE`` 且保留其余键值、缺省取进程环境、
运行 git 返回解码后的标准输出、继承的三个仓库定位变量不改变判定、git
返回非零时携其报错抛 ``RuntimeError``、git 无法执行同样抛、忽略条目输出
按尾部斜杠分桶、stage 输出按模式分出常规文件与 gitlink 并排序、合并冲突
态同路径多条去重、剔除忽略文件时保留形似路径、忽略条目询问给定根、
gitlink 路径列表来自给定仓库的索引。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载（脚本不是 backend/src
包树的成员，无法经包导入；且 conftest 在收集期把 CWD 切到 scratch 目录，
路径一律从本文件位置推导，不依赖工作目录）。需要仓库的用例在 pytest
临时目录内构建真实 git 仓库（``git init`` + ``git add``，需要提交的场合
以显式身份提交），并在第一条 git 命令之前把 ``HOME`` 与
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
from pathlib import Path
from types import ModuleType

import pytest

#: 仓库根（本文件位于 <repo>/backend/src/tests/unit/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 脚本文本路径。
_SCRIPT_PATH = REPO_ROOT / "scripts" / "git_scope.py"


def _load_script() -> ModuleType:
    """加载 git 范围助手模块（注册到 ``sys.modules`` 以支持内省）。

    Returns:
        已执行完成的脚本模块。
    """
    spec = importlib.util.spec_from_file_location("git_scope_under_test", _SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {_SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["git_scope_under_test"] = module
    spec.loader.exec_module(module)
    return module


WS = _load_script()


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
    """隔离 git 环境并返回新建临时仓库路径；须先于第一条 git 命令。

    Returns:
        临时仓库路径（尚未 ``git init``——由用例执行）。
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
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo


async def test_git_environment_drops_the_three_git_variables_and_keeps_the_rest() -> None:
    """环境副本剔除三个仓库定位变量，其余键值保留且源映射不被改动。"""
    source = {
        "PATH": "/usr/bin",
        "HOME": "/home/probe",
        "GIT_DIR": "/elsewhere/.git",
        "GIT_INDEX_FILE": "/elsewhere/.git/index",
        "GIT_WORK_TREE": "/elsewhere",
    }
    result = WS.git_environment(source)
    assert result == {"PATH": "/usr/bin", "HOME": "/home/probe"}
    assert result is not source
    assert len(source) == 5


async def test_git_environment_defaults_to_the_process_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """缺省取进程环境：探针键保留，仓库定位变量剔除。"""
    monkeypatch.setenv("GIT_WORK_TREE", "/elsewhere")
    monkeypatch.setenv("AAC_GIT_SCOPE_PROBE", "probe")
    result = WS.git_environment()
    assert "AAC_GIT_SCOPE_PROBE" in result
    assert "GIT_WORK_TREE" not in result


async def test_run_git_returns_decoded_stdout_from_the_given_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """以给定根为工作目录运行 git：非 ASCII 路径解码后出现在 stage 列表中。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, "docs/中文.md", "内容\n")
    _git(repo, "add", "docs/中文.md")
    output = WS.run_git(WS.STAGE_ARGS, root=repo)
    assert "docs/中文.md" in output


async def test_run_git_ignores_inherited_git_dir_index_and_work_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """进程环境里的三个仓库定位变量不交给 git：root=A 时列出的是 A 的文件。"""
    a = _use_repo(monkeypatch, tmp_path)
    _git(a, "init", "-q", "-b", "main")
    _write(a, "a.txt", "a\n")
    _git(a, "add", "a.txt")
    b = tmp_path / "other"
    b.mkdir()
    _git(b, "init", "-q", "-b", "main")
    _write(b, "b.txt", "b\n")
    _git(b, "add", "b.txt")
    monkeypatch.setenv("GIT_DIR", str(b / ".git"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(b / ".git" / "index"))
    monkeypatch.setenv("GIT_WORK_TREE", str(b))
    output = WS.run_git(WS.STAGE_ARGS, root=a)
    assert "a.txt" in output
    assert "b.txt" not in output


async def test_run_git_raises_with_gits_stderr_when_git_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """git 返回非零（根不是仓库）：RuntimeError 携带 git 自己的报错文本。

    git 按区域设置翻译报错；这里断言英文文本，故把区域设置固定为 ``C``。
    """
    monkeypatch.setenv("LC_ALL", "C")
    with pytest.raises(RuntimeError) as excinfo:
        WS.run_git(WS.STAGE_ARGS, root=tmp_path)
    assert "not a git repository" in str(excinfo.value)


async def test_run_git_raises_when_git_cannot_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """git 可执行文件缺失：RuntimeError 携带原始错误，不以 OSError 终止。"""

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise FileNotFoundError("No such file or directory: 'git'")

    monkeypatch.setattr(WS.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError) as excinfo:
        WS.run_git(WS.STAGE_ARGS, root=Path("."))
    assert "No such file or directory" in str(excinfo.value)


async def test_parse_ignored_entries_splits_directories_and_files() -> None:
    """NUL 分隔的输出按尾部斜杠分桶：目录前缀与文件各自成集合。"""
    assert WS.parse_ignored_entries("a/b/\0c/d\0\0") == (
        frozenset({"a/b/"}),
        frozenset({"c/d"}),
    )


async def test_parse_stage_entries_separates_regular_files_from_gitlinks() -> None:
    """stage 输出按模式分桶：gitlink 不入常规文件，常规文件排序返回。"""
    output = (
        "100755 3333333333333333333333333333333333333333 0"
        "\tdocker/wechat-gui/entrypoint.sh\0"
        "160000 2222222222222222222222222222222222222222 0"
        "\tmodels/Qwen3-ASR-0.6B\0"
        "100644 1111111111111111111111111111111111111111 0"
        "\tbackend/pixi.toml\0"
    )
    assert WS.parse_stage_entries(output) == (
        ["backend/pixi.toml", "docker/wechat-gui/entrypoint.sh"],
        frozenset({"models/Qwen3-ASR-0.6B"}),
    )


async def test_parse_stage_entries_deduplicates_conflict_stages() -> None:
    """合并冲突态下同一路径按 stage 1 / 2 各出现一条——去重为一条。"""
    output = (
        "100644 1111111111111111111111111111111111111111 1\tsrc/a.py\0"
        "100644 2222222222222222222222222222222222222222 2\tsrc/a.py\0"
    )
    assert WS.parse_stage_entries(output) == (["src/a.py"], frozenset())


async def test_drop_ignored_files_keeps_lookalike_paths(tmp_path: Path) -> None:
    """目录前缀保留尾部斜杠：``docs/evidence2`` 不落入 ``docs/evidence/`` 射程。"""
    relatives = (
        "docs/evidence/x.md",
        "docs/evidence2/x.md",
        "backend/coverage.json",
        "src/a.py",
    )
    candidates = [tmp_path / relative for relative in relatives]
    kept = WS.drop_ignored_files(
        candidates,
        frozenset({"docs/evidence/"}),
        frozenset({"backend/coverage.json"}),
        root=tmp_path,
    )
    assert [path.relative_to(tmp_path).as_posix() for path in kept] == [
        "docs/evidence2/x.md",
        "src/a.py",
    ]


async def test_ignored_entries_asks_git_for_the_given_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """忽略条目询问给定根：目录前缀带尾斜杠，被忽略文件单独成桶。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "scratch/\nnotes.local.md\n")
    _write(repo, "scratch/x.md", "x\n")
    _write(repo, "notes.local.md", "local\n")
    _write(repo, "README.md", "clean\n")
    _git(repo, "add", "README.md")
    assert WS.ignored_entries(repo) == (
        frozenset({"scratch/"}),
        frozenset({"notes.local.md"}),
    )


async def test_gitlink_paths_lists_the_index_gitlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """gitlink 路径列表来自给定仓库的索引：嵌套仓库的提交号注册为指针。"""
    repo = _use_repo(monkeypatch, tmp_path)
    _git(repo, "init", "-q", "-b", "main")
    nested = repo / "vendor" / "lib"
    nested.mkdir(parents=True)
    _git(nested, "init", "-q", "-b", "main")
    _write(nested, "README.md", "嵌套\n")
    _git(nested, "add", ".")
    _git(
        nested,
        "-c",
        "user.name=probe",
        "-c",
        "user.email=probe@example.invalid",
        "commit",
        "-q",
        "-m",
        "probe",
    )
    done = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=nested,
        check=True,
        capture_output=True,
        text=True,
    )
    sha = done.stdout.strip()
    _git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},vendor/lib")
    assert WS.gitlink_paths(repo) == frozenset({"vendor/lib"})
