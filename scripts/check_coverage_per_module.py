"""按模块覆盖率门禁脚本（report / enforce 双模式）。

读取 coverage.py 生成的 ``coverage.json``（``pytest --cov --cov-report=json:...``
或 ``coverage json`` 产物），按**可配置粒度**把文件聚合为模块组，逐组计算
行覆盖率并与阈值比较：

    - **backend 剖面**：``src/packages/harness/<子包>/`` 包级一组 +
      app 层按 ``main.py`` / ``api/`` / ``middleware/`` 分组；
    - **tool-sandbox 剖面**：``docker/tool-sandbox-agent`` 树——树根
      ``server.py`` 单文件一组 + ``src/tool_sandbox/<module>.py`` 逐模块
      一组（与 backend 逐模块同口径的机器门禁）；
    - **browser-sidecar 剖面**：``docker/browser-sidecar`` 树——树根
      ``server.py`` 单文件一组 + ``src/browser_sidecar/<module>.py`` 逐
      模块一组（同 tool-sandbox 口径）；
    - **wechat-gui 剖面**：``docker/wechat-gui`` 树——``src/wechat_gui_poc/
      <module>.py`` 逐模块一组（该树无 server.py 入口，门禁脚本即入口）。

聚合口径：组内 ``num_statements`` / ``covered_lines`` **求和**后计算百分比
（不是对单文件百分比求均值——避免零覆盖小文件被高覆盖大文件平均掉）。

跳过规则：任何路径段含 ``tests`` 的文件、``conftest.py``、``__pycache__``
不参与分组（测试基建自身的覆盖不进业务门禁）。

两种模式：

    - ``--report``（默认）——打印逐组覆盖率表，恒退出 0；
    - ``--enforce``——任一低于 ``--threshold``（默认 80）即打印缺口并退出 1。

enforce 模式另支持文件数完整性下限 ``--min-files``：覆盖率采集面残缺时
（如并行采集只落了单进程数据）逐组百分比仍可能全部达标——以归类文件
总数对照下限拦截这种「组门禁结构性失明」形态，低于下限即退出 1。

enforce 模式另支持磁盘-报告完整性检查 ``--source-root``（可重复）：源
目录下的每个 Python 源文件都必须出现在报告中，缺出的文件被点名并退出
1——从未被测试导入的模块对逐组门禁不可见，该检查把磁盘与报告直接对照，
不依赖 coverage 自身的文件发现逻辑。报告键相对报告所在目录（coverage.json
的父目录）或为绝对路径；两侧统一解析为绝对路径后比较。

Args（CLI）:
    coverage_json: coverage.json 路径（相对 CWD 或绝对路径）。
    --profile: ``auto``（按文件路径自动识别）/ ``backend`` / ``tool-sandbox``
        / ``browser-sidecar`` / ``wechat-gui``。
    --threshold: 门禁阈值百分比，默认 80。
    --min-files: 归类文件总数下限（int，默认 None = 关闭）。仅 ``--enforce``
        生效：归类文件总数低于该值即退出 1（coverage 数据完整性守卫）。
    --source-root: 磁盘-报告完整性检查的源目录（Path，可重复传，默认
        None = 关闭）。仅 ``--enforce`` 生效：目录下每个 Python 源文件都
        必须出现在报告中，缺出的文件被点名并退出 1。
    --enforce: 强制模式（缺省为 report 模式）。

Raises:
    SystemExit: ``--enforce`` 下存在低于阈值的模块组、归类文件总数低于
        ``--min-files`` 或磁盘源文件未出现在覆盖率报告中（退出码 1）；
        coverage.json 缺失 / 剖面无法识别 / 无可分组文件 /
        ``--source-root`` 不是目录（退出码 2）。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

#: coverage.json 内文件键为 POSIX 风格相对路径；据此归一。
_HARNESS_PREFIX = "src/packages/harness/"
_APP_PREFIX = "src/app/"

#: 沙盒树包前缀（pixi 项目根 = docker/tool-sandbox-agent；coverage.json
#: 以该根为 CWD 生成——键形如 ``src/tool_sandbox/<module>.py``）。
_SANDBOX_PKG_PREFIX = "src/tool_sandbox/"

#: 浏览器 sidecar 树包前缀（pixi 项目根 = docker/browser-sidecar；
#: coverage.json 键形如 ``src/browser_sidecar/<module>.py``）。
_BROWSER_PKG_PREFIX = "src/browser_sidecar/"

#: GUI 微信沙盒树包前缀（pixi 项目根 = docker/wechat-gui；coverage.json
#: 键形如 ``src/wechat_gui_poc/<module>.py``——本树无 server.py 入口）。
_WECHAT_GUI_PKG_PREFIX = "src/wechat_gui_poc/"

#: 不参与分组计数的路径片段。
_SKIP_SEGMENTS = frozenset({"tests", "__pycache__"})

#: 磁盘-报告完整性检查视为 Python 源文件的后缀集合。
_SOURCE_FILE_SUFFIXES = frozenset({".py", ".pyw"})

#: 磁盘-报告完整性检查不进入的目录名集合（字节码缓存）。
_SOURCE_SKIP_DIRECTORIES = frozenset({"__pycache__"})


def _is_skippable(rel_path: PurePosixPath) -> bool:
    """判断文件是否不参与业务覆盖分组。

    Args:
        rel_path: 相对 coverage 运行根的 POSIX 风格路径。

    Returns:
        True 表示跳过（测试文件 / conftest / pycache）。
    """
    if rel_path.name == "conftest.py":
        return True
    return any(seg in _SKIP_SEGMENTS for seg in rel_path.parts)


def _classify_backend(rel_path: PurePosixPath) -> str | None:
    """backend 剖面分组规则：harness 子包包级 + app 层按交付层分组。

    Args:
        rel_path: 相对路径。

    Returns:
        组名（如 ``harness/eval`` / ``app/api``）；不属于任何组返回 None。
    """
    parts = rel_path.parts
    posix = rel_path.as_posix()
    if posix.startswith(_HARNESS_PREFIX):
        rest = parts[3:]  # src/packages/harness 之后
        if len(rest) >= 2:
            return f"harness/{rest[0]}"
        return f"harness/{rest[0]}" if rest else None
    if posix.startswith(_APP_PREFIX):
        rest = parts[2:]  # src/app 之后
        if not rest:
            return None
        if rest[0].endswith(".py"):
            return "app/<root>" if rest[0] != "main.py" else "app/main.py"
        return f"app/{rest[0]}"
    return None


def _classify_tool_sandbox(rel_path: PurePosixPath) -> str | None:
    """tool-sandbox 剖面分组规则：server.py 单文件一组 + 包内逐模块一组。

    Args:
        rel_path: 相对沙盒树 pixi 项目根的路径。

    Returns:
        组名（如 ``server.py`` / ``tool_sandbox/bili_tools.py``）；不属于
        任何组返回 None。
    """
    posix = rel_path.as_posix()
    if posix == "server.py":
        return "server.py"
    if posix.startswith(_SANDBOX_PKG_PREFIX):
        rest = rel_path.parts[2:]  # src/tool_sandbox 之后
        if rest:
            # 逐模块分组（镜像 backend 对 harness 根级单文件的 <file>.py 组名
            # 约定；沙盒包为扁平模块——无子包层级）。
            return f"tool_sandbox/{rest[0]}"
    return None


def _classify_browser_sidecar(rel_path: PurePosixPath) -> str | None:
    """browser-sidecar 剖面分组规则：server.py 单文件一组 + 包内逐模块一组。

    Args:
        rel_path: 相对浏览器 sidecar 树 pixi 项目根的路径。

    Returns:
        组名（如 ``server.py`` / ``browser_sidecar/browser.py``）；不属于
        任何组返回 None。
    """
    posix = rel_path.as_posix()
    if posix == "server.py":
        return "server.py"
    if posix.startswith(_BROWSER_PKG_PREFIX):
        rest = rel_path.parts[2:]  # src/browser_sidecar 之后
        if rest:
            # 逐模块分组（与 tool-sandbox 剖面同口径——扁平模块）。
            return f"browser_sidecar/{rest[0]}"
    return None


def _classify_wechat_gui(rel_path: PurePosixPath) -> str | None:
    """wechat-gui 剖面分组规则：包内逐模块一组。

    Args:
        rel_path: 相对沙盒树 pixi 项目根的路径。

    Returns:
        组名（如 ``wechat_gui_poc/poc_gate.py``）；不属于任何组返回 None。
    """
    posix = rel_path.as_posix()
    if posix.startswith(_WECHAT_GUI_PKG_PREFIX):
        rest = rel_path.parts[2:]  # src/wechat_gui_poc 之后
        if rest:
            return f"wechat_gui_poc/{rest[0]}"
    return None


#: 剖面 → 分组函数（backend / tool-sandbox / browser-sidecar / wechat-gui 四树）。
_PROFILES: dict[str, Callable[[PurePosixPath], str | None]] = {
    "backend": _classify_backend,
    "tool-sandbox": _classify_tool_sandbox,
    "browser-sidecar": _classify_browser_sidecar,
    "wechat-gui": _classify_wechat_gui,
}


def detect_profile(file_keys: list[str]) -> str:
    """按 coverage.json 的文件键自动识别剖面。

    Args:
        file_keys: coverage.json ``files`` 的键列表。

    Returns:
        ``"backend"`` / ``"tool-sandbox"`` / ``"browser-sidecar"`` /
        ``"wechat-gui"``。

    Raises:
        SystemExit: 无法识别（退出码 2）。
    """
    for key in file_keys:
        if key.startswith(_APP_PREFIX) or key.startswith(_HARNESS_PREFIX):
            return "backend"
    for key in file_keys:
        if key.startswith(_SANDBOX_PKG_PREFIX) or key == "server.py":
            return "tool-sandbox"
    for key in file_keys:
        if key.startswith(_BROWSER_PKG_PREFIX):
            return "browser-sidecar"
    for key in file_keys:
        if key.startswith(_WECHAT_GUI_PKG_PREFIX):
            return "wechat-gui"
    print(
        "[check_coverage_per_module] 无法从 coverage.json 识别剖面"
        "（无 backend / tool-sandbox / browser-sidecar / wechat-gui 路径），"
        "请检查 --cov 范围",
        file=sys.stderr,
    )
    raise SystemExit(2)


def group_coverage(files: dict[str, Any], classify: Callable[[PurePosixPath], str | None]) -> dict[str, dict[str, int]]:
    """把 coverage.json 的 files 段聚合为逐组行覆盖统计。

    Args:
        files: coverage.json 的 ``files`` 字典（路径 → summary/statements）。
        classify: 分组函数。

    Returns:
        组名 → {"statements": 总语句数, "covered": 覆盖行数, "files": 文件数}。
    """
    grouped: dict[str, dict[str, int]] = {}
    for raw_key, payload in files.items():
        rel_path = PurePosixPath(raw_key.replace("\\", "/"))
        if _is_skippable(rel_path):
            continue
        group = classify(rel_path)
        if group is None:
            continue
        summary = payload["summary"]
        bucket = grouped.setdefault(group, {"statements": 0, "covered": 0, "files": 0})
        bucket["statements"] += summary["num_statements"]
        bucket["covered"] += summary["covered_lines"]
        bucket["files"] += 1
    return grouped


def iter_source_files(root: Path) -> Iterator[Path]:
    """按排序顺序枚举目录下的全部 Python 源文件（递归）。

    目录无需 ``__init__.py``（PEP 420 命名空间包形态同样计入）；名为
    ``__pycache__`` 的子目录不进入——字节码缓存不是源文件。

    Args:
        root: 源目录（应存在且为目录；调用方先行校验）。

    Yields:
        后缀为 ``.py`` / ``.pyw`` 的文件路径，按完整路径排序输出。
    """
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in _SOURCE_FILE_SUFFIXES:
            continue
        if any(part in _SOURCE_SKIP_DIRECTORIES for part in path.parts):
            continue
        yield path


def find_unreported_source_files(
    source_roots: Sequence[Path], reported_keys: Iterable[str], report_root: Path
) -> tuple[int, list[str]]:
    """对照磁盘源文件与覆盖率报告键，找出未进报告的磁盘文件。

    报告键相对报告所在目录或为绝对路径；磁盘文件与报告键统一解析为绝对
    路径后比较，杜绝相对 / 绝对形态差异造成的漏判。

    Args:
        source_roots: 源目录列表（每个都必须是存在的目录）。
        reported_keys: coverage.json ``files`` 段的键（相对报告目录或绝对）。
        report_root: 报告键的基准目录（coverage.json 所在目录）。

    Returns:
        ``(checked, missing)``——``checked`` 为各源目录下找到的 Python 源
        文件总数；``missing`` 为未出现在报告中的磁盘文件，显示为相对
        ``report_root`` 的 POSIX 路径（无法相对时用绝对 POSIX 路径），已排序。
    """
    report_base = report_root.resolve()
    reported: set[Path] = set()
    for key in reported_keys:
        candidate = Path(key)
        resolved = candidate if candidate.is_absolute() else report_base / candidate
        reported.add(resolved.resolve())
    checked = 0
    missing: list[str] = []
    for root in source_roots:
        for path in iter_source_files(root):
            checked += 1
            resolved = path.resolve()
            if resolved in reported:
                continue
            try:
                shown = resolved.relative_to(report_base).as_posix()
            except ValueError:
                shown = resolved.as_posix()
            missing.append(shown)
    return checked, sorted(missing)


def main(argv: list[str] | None = None) -> int:
    """CLI 入口。

    Args:
        argv: 命令行参数（None 时取 sys.argv[1:]）。

    Returns:
        进程退出码：report 恒 0；enforce 全达标 0、有缺口 1；输入错误 2。

    Raises:
        SystemExit: coverage.json 缺失 / 剖面未知 / 无可分组文件（退出码 2）。
    """
    parser = argparse.ArgumentParser(
        description="按模块覆盖率门禁（report / enforce）"
    )
    parser.add_argument("coverage_json", type=Path, help="coverage.json 路径")
    parser.add_argument(
        "--profile",
        choices=("auto", "backend", "tool-sandbox", "browser-sidecar", "wechat-gui"),
        default="auto",
        help="分组剖面（默认 auto 自动识别）",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=80.0,
        help="门禁阈值百分比（默认 80）",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        default=True,
        help="报告模式：打印逐组覆盖率表并退出 0（默认行为，显式声明便于与 --enforce 对举）",
    )
    parser.add_argument(
        "--min-files",
        type=int,
        default=None,
        help="归类文件总数下限（coverage 数据完整性守卫；低于即退出 1，默认关闭）",
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        action="append",
        metavar="DIR",
        default=None,
        help="磁盘-报告完整性检查的源目录（可重复传；仅 --enforce 生效：目录"
             "下每个 Python 源文件都必须出现在报告中，缺出的文件退出 1，默认"
             "关闭）",
    )
    parser.add_argument(
        "--enforce",
        action="store_true",
        help="强制模式：低于阈值即退出 1（与 --report 同给时以 --enforce 为准）",
    )
    args = parser.parse_args(argv)

    if not args.coverage_json.exists():
        print(
            f"[check_coverage_per_module] coverage.json 不存在: {args.coverage_json}\n"
            "先生成: pytest <测试路径> --cov=<源码根> --cov-report=json:coverage.json",
            file=sys.stderr,
        )
        return 2

    payload = json.loads(args.coverage_json.read_text(encoding="utf-8"))
    files = payload.get("files", {})
    if not files:
        print("[check_coverage_per_module] coverage.json 无文件数据", file=sys.stderr)
        return 2

    profile = (
        detect_profile(list(files.keys())) if args.profile == "auto" else args.profile
    )
    grouped = group_coverage(files, _PROFILES[profile])
    if not grouped:
        print(
            f"[check_coverage_per_module] 剖面 {profile} 下无文件被分组"
            "（检查 --cov 范围与剖面匹配）",
            file=sys.stderr,
        )
        return 2

    if args.enforce and args.min_files is not None:
        total_files = sum(bucket["files"] for bucket in grouped.values())
        if total_files < args.min_files:
            print(
                f"[check_coverage_per_module] 归类文件总数 {total_files} 低于"
                f"完整性下限 {args.min_files}——coverage 数据不完整"
                "（并行采集时检查全部 worker 是否落盘）",
                file=sys.stderr,
            )
            return 1

    if args.enforce and args.source_root:
        report_root = args.coverage_json.resolve().parent
        for root in args.source_root:
            if not root.is_dir():
                print(
                    f"[check_coverage_per_module] --source-root 不是目录: {root}",
                    file=sys.stderr,
                )
                return 2
        checked, missing = find_unreported_source_files(
            args.source_root, files.keys(), report_root
        )
        if missing:
            print(
                f"[check_coverage_per_module] 有 {len(missing)} 个磁盘源文件"
                "未出现在覆盖率报告中——从未被导入的模块对逐组门禁不可见:",
                file=sys.stderr,
            )
            for path in missing:
                print(f"  - {path}", file=sys.stderr)
            return 1
        print(f"[check_coverage_per_module] 磁盘源文件 {checked} 个全部出现在覆盖率报告中")

    name_width = max(len(g) for g in grouped)
    header = (
        f"{'module'.ljust(name_width)}  files  statements  covered"
        f"  percent  gate(>={args.threshold:g})"
    )
    print(f"[profile: {profile}]")
    print(header)
    print("-" * len(header))

    failures: list[str] = []
    for group in sorted(grouped):
        bucket = grouped[group]
        statements = bucket["statements"]
        percent = (bucket["covered"] / statements * 100.0) if statements else 100.0
        ok = percent >= args.threshold
        marker = "PASS" if ok else "MISS"
        print(
            f"{group.ljust(name_width)}  {bucket['files']:>5}  "
            f"{statements:>10}  {bucket['covered']:>7}  {percent:>6.1f}%  {marker}"
        )
        if not ok:
            failures.append(
                f"  {group}: {percent:.1f}% < {args.threshold:g}%"
                f"（covered {bucket['covered']}/{statements}）"
            )

    if args.enforce and failures:
        print(
            "[check_coverage_per_module] 按模块覆盖率门禁未达标:\n"
            + "\n".join(failures),
            file=sys.stderr,
        )
        return 1
    if args.enforce:
        print(f"[check_coverage_per_module] 全部 {len(grouped)} 组 ≥ {args.threshold:g}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
