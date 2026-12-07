#!/usr/bin/env python3
"""门禁脚本向 git 询问「仓库的表述范围」的共用助手（纯标准库）。

三个门禁脚本——文档数字真相门（``check_doc_counts.py``）、文档遗留标记
冻结门（``todo_freeze_check.py``）、证据哈希根闭集门（``check_hash_roots.py``）
——经本模块问 git 三件事：哪些未跟踪条目被忽略、索引里哪些路径是 gitlink
（子模组指针）、索引里哪些是常规文件（证据哈希根闭集门取其清单）。向 git
要范围的门不再各自实现解析与子进程调用。

子进程环境：``GIT_DIR`` / ``GIT_INDEX_FILE`` / ``GIT_WORK_TREE`` 会让 git 指向
别的仓库、别的索引或别的工作树——继承它们时门禁会静默判错。本模块交给 git
的环境一律是剔除这三个变量后的副本；工作目录一律是调用方给出的仓库根。

本模块不决定退出码：git 无法执行或返回非零时抛 ``RuntimeError``，由调用方
按各自的退出码契约处理（三道门都是退出 2）。
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

#: 不交给 git 的环境变量——它们会让 git 指向别的仓库、别的索引或别的工作树。
_STRIPPED_ENV_NAMES: tuple[str, ...] = ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE")

#: 列出未跟踪且被忽略条目的参数（整目录被忽略时只有目录名，带尾斜杠）。
IGNORED_ARGS: tuple[str, ...] = (
    "ls-files",
    "-z",
    "--others",
    "--ignored",
    "--exclude-standard",
    "--directory",
)

#: 列出索引条目的参数（模式、对象号、stage、制表符、路径）。
STAGE_ARGS: tuple[str, ...] = ("ls-files", "-z", "--stage")

#: gitlink（子模组指针）的索引模式。
_GITLINK_MODE = "160000"


def git_environment(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """构造交给 git 的子进程环境：剔除三个仓库定位变量后的副本。

    Args:
        environ: 源环境映射；缺省取进程环境。源映射不被修改。

    Returns:
        新字典——除 ``GIT_DIR`` / ``GIT_INDEX_FILE`` / ``GIT_WORK_TREE``
        之外的全部键值原样保留。
    """
    source = os.environ if environ is None else environ
    return {key: value for key, value in source.items() if key not in _STRIPPED_ENV_NAMES}


def run_git(args: Sequence[str], *, root: Path) -> str:
    """以 ``root`` 为工作目录运行 git 并返回解码后的标准输出。

    交给 git 的环境是进程环境经 :func:`git_environment` 剔除三个仓库
    定位变量后的副本。

    Args:
        args: git 子命令与参数（不含 ``git`` 本身）。
        root: 子进程工作目录（调用方给出的仓库根）。

    Returns:
        git 的标准输出（UTF-8 解码，非法字节经转义保留）。

    Raises:
        RuntimeError: git 无法执行（附原始 ``OSError``）或返回非零
            （附 git 的标准错误）。退出码由调用方按各自的契约决定。
    """
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            check=False,
            env=git_environment(),
        )
    except OSError as exc:
        raise RuntimeError(
            f"无法执行 git（门禁需要在带 git 的 git 工作区内运行）: {exc}"
        ) from exc
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="surrogateescape")
        raise RuntimeError(
            f"git {' '.join(args[:2])} 失败（门禁需要在 git 工作区内运行）: {stderr}"
        )
    return completed.stdout.decode("utf-8", errors="surrogateescape")


def parse_ignored_entries(ls_files_output: str) -> tuple[frozenset[str], frozenset[str]]:
    """解析 ``git ls-files -z`` 输出的忽略条目为目录前缀与文件两个集合。

    Args:
        ls_files_output: git 的原始输出文本（以 NUL 分隔，已按 UTF-8 解码）。

    Returns:
        二元组（目录前缀集合，文件集合）：以 ``/`` 结尾的条目归入目录
        前缀，其余归入文件；两者均为相对仓库根的 POSIX 路径。
    """
    directories: set[str] = set()
    files: set[str] = set()
    for entry in ls_files_output.split("\0"):
        if not entry:
            continue
        if entry.endswith("/"):
            directories.add(entry)
        else:
            files.add(entry)
    return frozenset(directories), frozenset(files)


def drop_ignored_files(
    files: Iterable[Path],
    ignored_dirs: frozenset[str],
    ignored_files: frozenset[str],
    *,
    root: Path,
) -> list[Path]:
    """按 git 报告的忽略条目剔除候选文件，保持传入顺序。

    Args:
        files: 候选文件路径（按遍历顺序给出）。
        ignored_dirs: 被忽略的目录前缀集合（保留尾部 ``/``）。
        ignored_files: 被忽略的文件集合。
        root: 用于计算相对路径的仓库根。

    Returns:
        未被忽略的候选文件列表（顺序与传入一致）。
    """
    kept: list[Path] = []
    for path in files:
        relative = path.relative_to(root).as_posix()
        if relative in ignored_files:
            continue
        if any(relative.startswith(prefix) for prefix in ignored_dirs):
            continue
        kept.append(path)
    return kept


def parse_stage_entries(ls_files_output: str) -> tuple[list[str], frozenset[str]]:
    """解析 ``git ls-files -z --stage`` 输出为常规文件路径与 gitlink 路径。

    Args:
        ls_files_output: git 的原始输出文本（以 NUL 分隔，已按 UTF-8 解码）。

    Returns:
        二元组（常规文件路径列表，gitlink 路径集合）：模式 ``160000`` 的
        条目是 gitlink（子模组指针），其余为常规文件；常规文件去重并排序
        （合并冲突态下同一路径按 stage 出现多条，归并为一条），gitlink
        以 frozenset 返回。
    """
    regular: set[str] = set()
    gitlinks: set[str] = set()
    for entry in ls_files_output.split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        mode = meta.split(" ")[0]
        if mode == _GITLINK_MODE:
            gitlinks.add(path)
        else:
            regular.add(path)
    return sorted(regular), frozenset(gitlinks)


def ignored_entries(root: Path) -> tuple[frozenset[str], frozenset[str]]:
    """向 git 询问 ``root`` 仓库当前被忽略的目录前缀与文件。

    Args:
        root: 仓库根（子进程工作目录）。

    Returns:
        二元组（目录前缀集合，文件集合），与
        :func:`parse_ignored_entries` 的返回值同义。

    Raises:
        RuntimeError: git 无法执行或返回非零——扫描范围无法判定。
    """
    return parse_ignored_entries(run_git(IGNORED_ARGS, root=root))


def gitlink_paths(root: Path) -> frozenset[str]:
    """向 git 询问 ``root`` 仓库索引里的 gitlink（子模组指针）路径。

    Args:
        root: 仓库根（子进程工作目录）。

    Returns:
        gitlink 路径集合（相对仓库根的 POSIX 路径）。

    Raises:
        RuntimeError: git 无法执行或返回非零。
    """
    return parse_stage_entries(run_git(STAGE_ARGS, root=root))[1]
