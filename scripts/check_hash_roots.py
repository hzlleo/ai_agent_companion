#!/usr/bin/env python3
"""证据哈希根闭集门——哈希文件集合必须等于 git 已跟踪常规文件集合。

本门保证：``scripts/verify_slice.py`` 的 ``compute_tree_digest()`` 覆盖的
文件集合与 ``git ls-files --stage`` 列出的已跟踪常规文件集合（子模组指针
除外）完全相等。需要这道门的原因：哈希根是手工维护的列表，没有任何机制
把它绑定到仓库文件集合——漏登记的已跟踪文件被改动时证据哈希纹丝不动，
「同一 sha8」证明不了两次验收用的是同一份源码；混入哈希的本地产物则让
哈希随机器漂移，干净副本复算不出同一标识。两个方向任一出现差集，根
``gates`` 链在此处变红并列出文件清单。

Exit:
    0 = 两个集合相等；1 = 存在差集（已跟踪文件漏登记 / 本地产物混入）；
    2 = ``git ls-files`` 无法执行或失败（本门需要在带 git 的 git 工作区内运行）。
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

#: scripts 目录（导入同目录的切片验收脚本用）。
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import verify_slice

#: 子模组指针的 git 模式（不是本树的文件，不参与集合比较）。
_SUBMODULE_MODE = "160000"


def parse_tracked_paths(ls_files_output: str) -> list[str]:
    """解析 ``git ls-files -z --stage`` 输出为已跟踪常规文件路径列表。

    输出条目以 NUL 分隔，每条为 ``<mode> <object> <stage>``，其后是制表符
    与路径；模式 ``160000`` 的条目是子模组指针（不是本树的文件），直接
    丢弃。合并冲突态下同一路径按 stage 1 / 2 / 3 出现多条，去重后排序。

    Args:
        ls_files_output: ``git ls-files -z --stage`` 的原始输出。

    Returns:
        已跟踪常规文件的仓库相对路径，去重并已排序。
    """
    paths: set[str] = set()
    for entry in ls_files_output.split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        mode = meta.split(" ")[0]
        if mode == _SUBMODULE_MODE:
            continue
        paths.add(path)
    return sorted(paths)


def diff_hashed_against_tracked(
    hashed: Iterable[str], tracked: Iterable[str]
) -> tuple[list[str], list[str]]:
    """比较哈希文件集合与已跟踪文件集合，返回双向差集。

    Args:
        hashed: 被哈希的仓库相对路径集合。
        tracked: git 已跟踪的仓库相对路径集合。

    Returns:
        ``(missing, extra)``——``missing`` 为已跟踪但未入哈希的路径，
        ``extra`` 为被哈希但未被 git 跟踪的路径；两者均已排序。
    """
    hashed_set = set(hashed)
    tracked_set = set(tracked)
    return sorted(tracked_set - hashed_set), sorted(hashed_set - tracked_set)


def run_check(tracked: list[str], hashed: list[str]) -> int:
    """校验已跟踪文件集合与哈希文件集合相等，并打印结果。

    Args:
        tracked: git 已跟踪的常规文件路径列表。
        hashed: 证据哈希覆盖的文件路径列表。

    Returns:
        0 = 集合相等；1 = 存在差集（漏登记的已跟踪文件 / 混入哈希的
        本地产物）。
    """
    missing, extra = diff_hashed_against_tracked(hashed, tracked)
    if not missing and not extra:
        print(f"[hash_roots] 已跟踪文件与哈希文件集合一致: {len(tracked)}")
        return 0
    if missing:
        print(
            f"[hash_roots] 未入哈希根的已跟踪文件（{len(missing)}）——"
            "scripts/verify_slice.py 的 _HASH_ROOTS 漏登记:",
            file=sys.stderr,
        )
        for path in missing:
            print(f"  - {path}", file=sys.stderr)
    if extra:
        print(
            f"[hash_roots] 被哈希但未被 git 跟踪的文件（{len(extra)}）——"
            "本地产物混入哈希会让标识随机器漂移:",
            file=sys.stderr,
        )
        for path in extra:
            print(f"  - {path}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：取 git 已跟踪文件集合与证据哈希文件集合做闭集校验。

    Args:
        argv: 命令行参数（本门无选项，未使用；保留形参以对齐门禁脚本
            的入口形态）。

    Returns:
        进程退出码：0 = 集合相等；1 = 存在差集；2 = git ls-files 无法执行或失败。
    """
    try:
        completed = subprocess.run(
            ["git", "ls-files", "-z", "--stage"],
            cwd=verify_slice.REPO_ROOT,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        print(
            "[hash_roots] 无法执行 git ls-files（本门需要在带 git 的 git 工作区"
            f"内运行）: {exc}",
            file=sys.stderr,
        )
        return 2
    if completed.returncode != 0:
        print(
            "[hash_roots] git ls-files 失败（本门需要在 git 工作区内运行）:",
            file=sys.stderr,
        )
        print(
            completed.stderr.decode("utf-8", errors="surrogateescape"),
            file=sys.stderr,
        )
        return 2
    tracked = parse_tracked_paths(
        completed.stdout.decode("utf-8", errors="surrogateescape")
    )
    hashed = list(verify_slice.compute_tree_digest()[1])
    return run_check(tracked, hashed)


if __name__ == "__main__":
    raise SystemExit(main())
