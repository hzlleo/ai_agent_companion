"""覆盖率门禁脚本的文件数完整性下限（``--min-files``）行为自证。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载（不依赖 ``chdir`` /
子进程），在 ``tmp_path`` 构造 coverage.json——文件数低于下限的「截断」
形态在 enforce 模式必须退出 1（报错文案含实测数与阈值），文件数达标的
完整形态退出 0；未开启下限（默认关闭）与 report 模式行为不变。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

#: 仓库根（本文件位于 <repo>/backend/src/tests/unit/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 脚本文本路径。
_SCRIPT_PATH = REPO_ROOT / "scripts" / "check_coverage_per_module.py"


def _load_script() -> ModuleType:
    """加载覆盖率门禁脚本模块（注册到 ``sys.modules`` 以支持内省）。

    Returns:
        已执行完成的脚本模块。
    """
    spec = importlib.util.spec_from_file_location(
        "check_coverage_per_module_under_test", _SCRIPT_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {_SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_coverage_per_module_under_test"] = module
    spec.loader.exec_module(module)
    return module


MODULE = _load_script()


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


async def test_enforce_fails_when_classified_files_below_min(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """归类文件总数低于下限——enforce 退出 1，文案含实测数与阈值。"""
    coverage_json = _write_coverage_json(
        tmp_path / "coverage.json",
        ["src/app/main.py", "src/app/api/routes.py", "src/packages/harness/llm/client.py"],
    )
    exit_code = MODULE.main(
        [str(coverage_json), "--enforce", "--profile", "backend", "--min-files", "200"]
    )
    assert exit_code == 1
    stderr = capsys.readouterr().err
    assert "3" in stderr
    assert "200" in stderr


async def test_enforce_passes_when_classified_files_meet_min(tmp_path: Path) -> None:
    """归类文件总数达到下限——enforce 正常通过逐组门禁退出 0。"""
    coverage_json = _write_coverage_json(
        tmp_path / "coverage.json",
        ["src/app/main.py", "src/app/api/routes.py", "src/packages/harness/llm/client.py"],
    )
    exit_code = MODULE.main(
        [str(coverage_json), "--enforce", "--profile", "backend", "--min-files", "2"]
    )
    assert exit_code == 0


async def test_min_files_disabled_by_default(tmp_path: Path) -> None:
    """未传 ``--min-files``（默认关闭）——小文件数同样退出 0，向后兼容。"""
    coverage_json = _write_coverage_json(
        tmp_path / "coverage.json",
        ["src/app/main.py"],
    )
    exit_code = MODULE.main([str(coverage_json), "--enforce", "--profile", "backend"])
    assert exit_code == 0


async def test_report_mode_ignores_min_files(tmp_path: Path) -> None:
    """report 模式不受下限影响——恒退出 0（下限仅在 enforce 生效）。"""
    coverage_json = _write_coverage_json(
        tmp_path / "coverage.json",
        ["src/app/main.py"],
    )
    exit_code = MODULE.main([str(coverage_json), "--profile", "backend", "--min-files", "200"])
    assert exit_code == 0
