"""切片证据哈希根的守卫测试——覆盖率采集配置与门禁定义文件必须参与源码树哈希。

证据哈希（``scripts/verify_slice.py`` 的 ``compute_tree_digest``）只枚举手工
维护的哈希根列表内的文件；根列表与门禁链实际读取的文件之间没有自动绑定，
漏登记的文件被改动时哈希不变，「同一哈希」就证明不了两次验收用的是同一份
门禁定义。本文件钉住三件事：

    - ``coverage-gates`` 任务行内 ``COVERAGE_PROCESS_START=`` 指向的覆盖率
      采集配置在哈希文件集合内；
    - 门禁定义文件（后端工程清单、后端工具链配置、红探针清单、哈希脚本
      自身）在哈希文件集合内；
    - 前端锁文件在哈希文件集合内——因此前端安装命令必须是永不改写锁
      文件的那一个（``npm ci``）：``npm install`` 会改写被哈希的锁文件，
      安装过的树与干净检出算出不同的标识。

配置路径从 ``backend/pixi.toml`` 的任务行解析而非写死：守卫必须在任务被指向
哈希根之外的配置文件时变红，写死路径只能钉住当前取值。判定面取
``compute_tree_digest()`` 返回的文件哈希表的键集合——它才是证据实际哈希到
的文件（跳过规则生效后的结果）；该键集合在模块导入时计算一次，三个用例共用
同一份结果。
"""

from __future__ import annotations

import importlib.util
import re
import sys
import tomllib
from pathlib import Path
from types import ModuleType

#: 仓库根（本文件位于 <repo>/backend/src/tests/unit/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 后端工程根（``coverage-gates`` 任务定义在其中的 ``pixi.toml``）。
_BACKEND_ROOT = REPO_ROOT / "backend"

#: 前端工程根（安装任务定义在其中的 ``pixi.toml``）。
_FRONTEND_ROOT = REPO_ROOT / "frontend"

#: 证据哈希脚本的文件路径。
_SCRIPT_PATH = REPO_ROOT / "scripts" / "verify_slice.py"

#: 任务行内代表后端工程根的占位符（执行任务时由 pixi 展开为绝对路径）。
_PROJECT_ROOT_PLACEHOLDER = "$PIXI_PROJECT_ROOT"

#: 从任务行提取 ``COVERAGE_PROCESS_START`` 赋值的正则（第 1 组为被赋的值）。
_COVERAGE_CONFIG_ASSIGNMENT = re.compile(r"\bCOVERAGE_PROCESS_START=(\S+)")


def _load_script() -> ModuleType:
    """加载证据哈希脚本模块（注册到 ``sys.modules`` 以支持内省）。

    Returns:
        已执行完成的脚本模块。
    """
    spec = importlib.util.spec_from_file_location(
        "verify_slice_hash_roots_under_test", _SCRIPT_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {_SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["verify_slice_hash_roots_under_test"] = module
    spec.loader.exec_module(module)
    return module


MODULE = _load_script()

#: 证据哈希实际覆盖的仓库相对路径集合（``compute_tree_digest()`` 返回的文件级
#: 哈希表的键集合）。一次 ``compute_tree_digest()`` 调用要读取约 800 个文件、
#: 耗时约 0.17 秒，故该集合只在模块导入时计算一次，两个用例共用同一份结果。
_HASHED_RELATIVE_PATHS: frozenset[str] = frozenset(MODULE.compute_tree_digest()[1])


def _coverage_config_relative_path() -> str:
    """从 ``coverage-gates`` 任务行解析覆盖率采集配置的仓库相对路径。

    任务定义在 ``pixi.toml`` 顶层 ``[tasks]`` 表；其 ``cmd`` 以行内赋值
    ``COVERAGE_PROCESS_START=$PIXI_PROJECT_ROOT/<文件>`` 指向采集配置，占位符
    代表后端工程根，故映射为仓库相对路径 ``backend/<文件>``。任务行内该赋值
    必须恰好一个，否则无法确定门禁实际读取的是哪一份配置。

    Returns:
        形如 ``backend/<文件>`` 的仓库相对路径。

    Raises:
        AssertionError: 任务行内 ``COVERAGE_PROCESS_START=`` 赋值的个数不是恰好
            一个（消息携带实际个数与任务行）；或该唯一赋值的取值不以
            ``$PIXI_PROJECT_ROOT/`` 开头（消息携带违规取值）。
    """
    with (_BACKEND_ROOT / "pixi.toml").open("rb") as handle:
        manifest = tomllib.load(handle)
    command: str = manifest["tasks"]["coverage-gates"]["cmd"]
    values = _COVERAGE_CONFIG_ASSIGNMENT.findall(command)
    if len(values) != 1:
        raise AssertionError(
            f"coverage-gates 任务行内 COVERAGE_PROCESS_START 赋值"
            f"应有且仅有 1 个，实际 {len(values)} 个: {command!r}"
        )
    value = values[0]
    prefix = f"{_PROJECT_ROOT_PLACEHOLDER}/"
    if not value.startswith(prefix):
        raise AssertionError(f"COVERAGE_PROCESS_START 取值不以 {prefix} 开头: {value!r}")
    return f"backend/{value.removeprefix(prefix)}"


async def test_coverage_collection_config_is_hashed() -> None:
    """``coverage-gates`` 任务行指向的覆盖率采集配置在证据哈希文件集合内。

    采集配置决定覆盖率门禁测量什么；任务被改指到哈希根之外的文件时本用例必须
    变红，否则同一哈希证明不了两次验收用的是同一份采集口径。
    """
    config_path = _coverage_config_relative_path()
    assert config_path in _HASHED_RELATIVE_PATHS


async def test_gate_definition_files_are_hashed() -> None:
    """门禁定义文件（工程清单 / 工具链配置 / 红探针清单 / 哈希脚本）在证据哈希文件集合内。"""
    assert {
        "backend/pixi.toml",
        "backend/pyproject.toml",
        "backend/red_manifest.toml",
        "scripts/verify_slice.py",
    } <= _HASHED_RELATIVE_PATHS


async def test_frontend_install_does_not_rewrite_hashed_files() -> None:
    """前端安装命令是 ``npm ci``——``npm install`` 会改写参与证据哈希的锁文件。

    前端锁文件 ``frontend/package-lock.json`` 在哈希文件集合内；安装命令
    改写它的瞬间，「安装过的树」与「干净检出」就不再算出同一标识，所以
    安装命令必须钉死为永不写锁文件的 ``npm ci``。
    """
    with (_FRONTEND_ROOT / "pixi.toml").open("rb") as handle:
        manifest = tomllib.load(handle)
    assert manifest["tasks"]["install"]["cmd"] == "npm ci"
