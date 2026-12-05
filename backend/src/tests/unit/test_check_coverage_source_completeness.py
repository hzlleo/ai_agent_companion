"""覆盖率门禁脚本磁盘-报告完整性检查（``--source-root``）行为与接线自证。

覆盖两件事：

    - 门禁脚本 ``scripts/check_coverage_per_module.py`` 的 ``--source-root``
      行为：磁盘上存在而报告中缺席的源文件（``.py`` 与 ``.pyw``）在 enforce
      模式被点名并退出 1；全部在报退出 0；选项默认关闭；report 模式不生效；
      非 Python 文件与 ``__pycache__`` 目录不计入；报告目录之外的缺席文件
      以绝对路径显示，报告目录以未解析形态传入时缺席文件仍显示为相对路径；
      源目录不存在是输入错误（退出 2）；
    - 采集配置（``backend/.coveragerc-xdist`` 的 ``[run] source``）与
      ``coverage-gates`` 任务行的接线：任务行 ``--source-root`` 的取值必须
      与采集配置的 source 目录一一对应，``COVERAGE_SOURCE_ROOT=`` 行内赋值
      必须恰好一个——目录清单漂移而任务行未跟上时本文件变红。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载（脚本不是 backend/src
包树的成员，无法经包导入；且 conftest 在收集期把 CWD 切到 scratch 目录，
路径一律从本文件位置推导，不依赖工作目录）。加载助手在本文件内重复一份
而非跨测试模块导入——测试模块之间保持零依赖。
"""

from __future__ import annotations

import configparser
import importlib.util
import json
import re
import shlex
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

#: 仓库根（本文件位于 <repo>/backend/src/tests/unit/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 后端工程根（``coverage-gates`` 任务与采集配置所在目录）。
_BACKEND_ROOT = REPO_ROOT / "backend"

#: 脚本文本路径。
_SCRIPT_PATH = REPO_ROOT / "scripts" / "check_coverage_per_module.py"

#: 覆盖率采集配置路径（``[run] source`` 定义测量哪些目录）。
_COLLECTION_CONFIG_PATH = _BACKEND_ROOT / ".coveragerc-xdist"

#: 任务行内代表后端工程根的占位符（执行任务时由 pixi 展开为绝对路径）。
_PROJECT_ROOT_PLACEHOLDER = "$PIXI_PROJECT_ROOT"

#: 从任务行提取 ``COVERAGE_SOURCE_ROOT`` 赋值的正则（第 1 组为被赋的值）。
_SOURCE_ROOT_ASSIGNMENT = re.compile(r"\bCOVERAGE_SOURCE_ROOT=(\S+)")


def _load_script() -> ModuleType:
    """加载覆盖率门禁脚本模块（注册到 ``sys.modules`` 以支持内省）。

    Returns:
        已执行完成的脚本模块。
    """
    spec = importlib.util.spec_from_file_location(
        "check_coverage_source_completeness_under_test", _SCRIPT_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {_SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_coverage_source_completeness_under_test"] = module
    spec.loader.exec_module(module)
    return module


MODULE = _load_script()


def _write_source_tree(base: Path) -> list[str]:
    """在 base 下构造最小源码树（无 ``__init__.py`` 的命名空间形态）。

    Args:
        base: 树根目录（通常为 ``tmp_path``）。

    Returns:
        三个源文件相对 ``base`` 的 POSIX 路径。
    """
    relatives = [
        "src/app/main.py",
        "src/packages/harness/core/a.py",
        "src/packages/harness/llm/b.py",
    ]
    for rel in relatives:
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("", encoding="utf-8")
    return relatives


def _write_coverage_json(path: Path, file_keys: list[str]) -> Path:
    """构造全覆盖形态的 coverage.json（每文件 10 语句全命中）。

    Args:
        path: 目标 json 路径。
        file_keys: ``files`` 段的相对路径键。

    Returns:
        写入完成的 json 路径。
    """
    payload = {
        "files": {
            key: {"summary": {"num_statements": 10, "covered_lines": 10}}
            for key in file_keys
        }
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _coverage_gates_command() -> str:
    """从后端工程清单读取 ``coverage-gates`` 任务行。

    Returns:
        任务 ``cmd`` 原文。
    """
    with (_BACKEND_ROOT / "pixi.toml").open("rb") as handle:
        manifest = tomllib.load(handle)
    command: str = manifest["tasks"]["coverage-gates"]["cmd"]
    return command


def _task_source_root_values(command: str) -> list[str]:
    """提取任务行内全部 ``--source-root`` 选项的取值。

    Args:
        command: ``coverage-gates`` 任务 ``cmd`` 原文。

    Returns:
        每个紧跟 ``--source-root`` 记号的取值（按出现顺序）。
    """
    tokens = shlex.split(command)
    values: list[str] = []
    for index, token in enumerate(tokens):
        if token == "--source-root" and index + 1 < len(tokens):
            values.append(tokens[index + 1])
    return values


def _configured_source_directories(command: str) -> list[str]:
    """把采集配置的 ``[run] source`` 解析为与任务行同形的目录列表。

    配置里的 source 条目带 ``${COVERAGE_SOURCE_ROOT}`` 占位；该占位由任务
    行内的行内赋值注入（配置读取时做环境变量替换），故取任务行内唯一的
    ``COVERAGE_SOURCE_ROOT=`` 赋值替换之。

    Args:
        command: ``coverage-gates`` 任务 ``cmd`` 原文。

    Returns:
        采集配置实际测量的目录列表（每项为 ``<赋值>/app`` 形态）。

    Raises:
        AssertionError: 任务行内 ``COVERAGE_SOURCE_ROOT=`` 赋值不是恰好一个
            （消息携带实际个数与任务行）；或该唯一赋值不以
            ``$PIXI_PROJECT_ROOT/`` 开头（消息携带违规取值）；或采集配置
            缺少 ``[run] source`` 选项（消息携带配置文件路径）。
    """
    values = _SOURCE_ROOT_ASSIGNMENT.findall(command)
    if len(values) != 1:
        raise AssertionError(
            f"coverage-gates 任务行内 COVERAGE_SOURCE_ROOT 赋值"
            f"应有且仅有 1 个，实际 {len(values)} 个: {command!r}"
        )
    value = values[0]
    prefix = f"{_PROJECT_ROOT_PLACEHOLDER}/"
    if not value.startswith(prefix):
        raise AssertionError(f"COVERAGE_SOURCE_ROOT 取值不以 {prefix} 开头: {value!r}")
    parser = configparser.RawConfigParser()
    parser.read(_COLLECTION_CONFIG_PATH, encoding="utf-8")
    if not parser.has_option("run", "source"):
        raise AssertionError(f"采集配置缺少 [run] source 选项: {_COLLECTION_CONFIG_PATH}")
    raw_entries = parser.get("run", "source")
    entries = [entry.strip() for entry in raw_entries.replace("\n", ",").split(",")]
    return [
        entry.replace("${COVERAGE_SOURCE_ROOT}", value) for entry in entries if entry
    ]


async def test_enforce_fails_when_source_file_is_missing_from_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """磁盘源文件缺席报告——enforce 退出 1 并点名缺席文件。"""
    _write_source_tree(tmp_path)
    coverage_json = _write_coverage_json(tmp_path / "coverage.json", ["src/app/main.py"])
    exit_code = MODULE.main(
        [
            str(coverage_json),
            "--enforce",
            "--profile",
            "backend",
            "--source-root",
            str(tmp_path / "src/app"),
            "--source-root",
            str(tmp_path / "src/packages"),
        ]
    )
    assert exit_code == 1
    stderr = capsys.readouterr().err
    assert "src/packages/harness/core/a.py" in stderr
    assert "src/packages/harness/llm/b.py" in stderr
    assert "src/app/main.py" not in stderr


async def test_enforce_passes_when_every_source_file_is_reported(tmp_path: Path) -> None:
    """三个磁盘源文件全部在报——enforce 退出 0。"""
    _write_source_tree(tmp_path)
    coverage_json = _write_coverage_json(
        tmp_path / "coverage.json",
        [
            "src/app/main.py",
            "src/packages/harness/core/a.py",
            "src/packages/harness/llm/b.py",
        ],
    )
    exit_code = MODULE.main(
        [
            str(coverage_json),
            "--enforce",
            "--profile",
            "backend",
            "--source-root",
            str(tmp_path / "src/app"),
            "--source-root",
            str(tmp_path / "src/packages"),
        ]
    )
    assert exit_code == 0


async def test_source_root_is_disabled_by_default(tmp_path: Path) -> None:
    """未传 ``--source-root``（默认关闭）——报告缺文件也退出 0，向后兼容。"""
    _write_source_tree(tmp_path)
    coverage_json = _write_coverage_json(tmp_path / "coverage.json", ["src/app/main.py"])
    exit_code = MODULE.main([str(coverage_json), "--enforce", "--profile", "backend"])
    assert exit_code == 0


async def test_report_mode_ignores_source_root(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """report 模式不受 ``--source-root`` 影响——缺文件恒退出 0。"""
    _write_source_tree(tmp_path)
    coverage_json = _write_coverage_json(tmp_path / "coverage.json", ["src/app/main.py"])
    exit_code = MODULE.main(
        [
            str(coverage_json),
            "--profile",
            "backend",
            "--source-root",
            str(tmp_path / "src/app"),
            "--source-root",
            str(tmp_path / "src/packages"),
        ]
    )
    assert exit_code == 0
    assert "src/packages/harness/core/a.py" not in capsys.readouterr().err


async def test_non_python_files_and_bytecode_caches_are_ignored(tmp_path: Path) -> None:
    """非 Python 文件与 ``__pycache__`` 目录（含其中的 ``.py``）不计入——全部在报退出 0。"""
    _write_source_tree(tmp_path)
    (tmp_path / "src/app/README.md").write_text("", encoding="utf-8")
    (tmp_path / "src/app/notes.pyc").write_text("", encoding="utf-8")
    pycache = tmp_path / "src/app/__pycache__"
    pycache.mkdir(parents=True)
    (pycache / "main.cpython-312.pyc").write_text("", encoding="utf-8")
    (pycache / "stray.py").write_text("", encoding="utf-8")
    coverage_json = _write_coverage_json(
        tmp_path / "coverage.json",
        [
            "src/app/main.py",
            "src/packages/harness/core/a.py",
            "src/packages/harness/llm/b.py",
        ],
    )
    exit_code = MODULE.main(
        [
            str(coverage_json),
            "--enforce",
            "--profile",
            "backend",
            "--source-root",
            str(tmp_path / "src/app"),
            "--source-root",
            str(tmp_path / "src/packages"),
        ]
    )
    assert exit_code == 0


async def test_pyw_files_count_as_source_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``.pyw`` 与 ``.py`` 同为源文件——缺席报告即退出 1 并被点名。"""
    _write_source_tree(tmp_path)
    (tmp_path / "src/app/gui.pyw").write_text("", encoding="utf-8")
    coverage_json = _write_coverage_json(
        tmp_path / "coverage.json",
        [
            "src/app/main.py",
            "src/packages/harness/core/a.py",
            "src/packages/harness/llm/b.py",
        ],
    )
    exit_code = MODULE.main(
        [
            str(coverage_json),
            "--enforce",
            "--profile",
            "backend",
            "--source-root",
            str(tmp_path / "src/app"),
            "--source-root",
            str(tmp_path / "src/packages"),
        ]
    )
    assert exit_code == 1
    assert "src/app/gui.pyw" in capsys.readouterr().err


async def test_missing_source_root_directory_is_an_input_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``--source-root`` 指向不存在的目录——输入错误退出 2。"""
    coverage_json = _write_coverage_json(tmp_path / "coverage.json", ["src/app/main.py"])
    exit_code = MODULE.main(
        [
            str(coverage_json),
            "--enforce",
            "--profile",
            "backend",
            "--source-root",
            str(tmp_path / "absent"),
        ]
    )
    assert exit_code == 2
    assert "absent" in capsys.readouterr().err


async def test_find_unreported_source_files_counts_and_lists_missing_paths(
    tmp_path: Path,
) -> None:
    """直接调用：报告键相对 / 绝对形态混用，计数与缺席清单正确。"""
    _write_source_tree(tmp_path)
    checked, missing = MODULE.find_unreported_source_files(
        [tmp_path / "src/app", tmp_path / "src/packages"],
        ["src/app/main.py", str(tmp_path / "src/packages/harness/llm/b.py")],
        tmp_path,
    )
    assert checked == 3
    assert missing == ["src/packages/harness/core/a.py"]


async def test_missing_files_outside_report_root_are_shown_as_absolute_paths(
    tmp_path: Path,
) -> None:
    """源目录在报告目录之外——缺席文件以绝对 POSIX 路径显示。"""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "x.py").write_text("", encoding="utf-8")
    report_root = tmp_path / "report"
    report_root.mkdir()
    checked, missing = MODULE.find_unreported_source_files([elsewhere], [], report_root)
    assert checked == 1
    assert missing == [(elsewhere / "x.py").resolve().as_posix()]


async def test_report_root_is_resolved_before_display_paths_are_built(
    tmp_path: Path,
) -> None:
    """报告目录以含 ``..`` 的未解析形态传入——缺席文件仍显示为相对路径。"""
    report_root = tmp_path / "report"
    (report_root / "src").mkdir(parents=True)
    (report_root / "src" / "x.py").write_text("", encoding="utf-8")
    unresolved = report_root / ".." / "report"
    checked, missing = MODULE.find_unreported_source_files(
        [unresolved / "src"], [], unresolved
    )
    assert checked == 1
    assert missing == ["src/x.py"]


async def test_gate_task_checks_every_configured_source_directory() -> None:
    """任务行 ``--source-root`` 取值与采集配置 source 目录一一对应（排序相等）。"""
    command = _coverage_gates_command()
    assert sorted(_configured_source_directories(command)) == sorted(
        _task_source_root_values(command)
    )
