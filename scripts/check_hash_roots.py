#!/usr/bin/env python3
"""证据哈希根闭集门——哈希文件集合必须等于 git 已跟踪常规文件集合。

本门保证：``scripts/verify_slice.py`` 的 ``compute_tree_digest()`` 覆盖的
文件集合与 ``git ls-files --stage`` 列出的已跟踪常规文件集合（子模组指针
除外）完全相等。需要这道门的原因：哈希根是手工维护的列表，没有任何机制
把它绑定到仓库文件集合——漏登记的已跟踪文件被改动时证据哈希纹丝不动，
「同一 sha8」证明不了两次验收用的是同一份源码；混入哈希的本地产物则让
哈希随机器漂移，干净副本复算不出同一标识。两个方向任一出现差集，根
``gates`` 链在此处变红并列出文件清单。

子进程环境经 ``scripts/git_scope.py`` 剔除 ``GIT_DIR`` / ``GIT_INDEX_FILE`` /
``GIT_WORK_TREE``——继承它们时，门禁会指向别的仓库或索引而静默判错。

Exit:
    0 = 两个集合相等；1 = 存在差集（已跟踪文件漏登记 / 本地产物混入）；
    2 = ``git ls-files`` 无法执行或失败（本门需要在带 git 的 git 工作区内运行）。
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from pathlib import Path

#: scripts 目录（导入同目录的切片验收脚本用）。
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import git_scope
import verify_slice


def parse_tracked_paths(ls_files_output: str) -> list[str]:
    """解析 ``git ls-files -z --stage`` 输出为已跟踪常规文件路径列表。

    输出条目以 NUL 分隔，每条为 ``<mode> <object> <stage>``，其后是制表符
    与路径。排序、合并冲突态同路径多条的去重与子模组指针（模式 160000）
    的丢弃均由 ``git_scope.parse_stage_entries`` 完成，本函数取其常规文件
    列表。

    Args:
        ls_files_output: ``git ls-files -z --stage`` 的原始输出。

    Returns:
        已跟踪常规文件的仓库相对路径，去重并已排序。
    """
    return git_scope.parse_stage_entries(ls_files_output)[0]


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
        ls_files_output = git_scope.run_git(
            git_scope.STAGE_ARGS, root=verify_slice.REPO_ROOT
        )
    except RuntimeError as exc:
        print(f"[hash_roots] {exc}", file=sys.stderr)
        return 2
    tracked = parse_tracked_paths(ls_files_output)
    hashed = list(verify_slice.compute_tree_digest()[1])
    return run_check(tracked, hashed)


if __name__ == "__main__":
    raise SystemExit(main())
