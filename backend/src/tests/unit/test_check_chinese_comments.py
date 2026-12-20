"""中文注释门禁自证——测试文件的路由与精简检查面经 ``main`` 全链驱动。

脚本以 ``importlib`` 从仓库 ``scripts/`` 直接加载，不依赖 ``chdir`` / 子进程；
用例在 ``tmp_path`` 临时树上驱动 ``main``（C7 直接调用谓词），违例行解析成（路径, 行, 种类, 名字）、
汇总行解析成键值——不钉中文说明文字、字段顺序与未点名的字段。
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

#: 仓库根（本文件位于 <repo>/backend/src/tests/unit/）。
REPO_ROOT = Path(__file__).resolve().parents[4]

#: 脚本文本路径。
_SCRIPT_PATH = REPO_ROOT / "scripts" / "check_chinese_comments.py"


def _load_script() -> ModuleType:
    """加载中文注释门禁脚本模块（注册到 ``sys.modules`` 以支持 dataclass 解析）。"""
    spec = importlib.util.spec_from_file_location("check_chinese_comments_under_test", _SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载脚本模块: {_SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_chinese_comments_under_test"] = module
    spec.loader.exec_module(module)
    return module


MODULE = _load_script()

#: 违例行形态：``{rel}:{lineno}: {kind} `{name}` {detail}``——说明文字不入组。
_VIOLATION_RE = re.compile(r"^(?P<rel>.+):(?P<line>\d+): (?P<kind>\S+) `(?P<name>[^`]+)` ")

#: 汇总行键值形态：``key=value``。
_SUMMARY_ENTRY_RE = re.compile(r"([a-z_]+)=([0-9]+)")


def _write(tmp_path: Path, rel: str, text: str) -> None:
    """在临时仓库根下按相对路径写入一个待检文件。"""
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _parse_violations(out: str) -> list[tuple[str, int, str, str]]:
    """解析门禁 stdout 里的违例行为（路径, 行号, 种类, 名字）元组。"""
    rows: list[tuple[str, int, str, str]] = []
    for line in out.splitlines():
        match = _VIOLATION_RE.match(line)
        if match is not None:
            rows.append(
                (
                    match.group("rel"),
                    int(match.group("line")),
                    match.group("kind"),
                    match.group("name"),
                )
            )
    return rows


def _parse_summary(out: str) -> dict[str, int]:
    """解析门禁 stdout 的汇总行为键值表（首个含 ``=`` 的报告行）。"""
    for line in out.splitlines():
        if line.startswith("[check_chinese_comments]") and "=" in line:
            return {key: int(value) for key, value in _SUMMARY_ENTRY_RE.findall(line)}
    raise AssertionError("门禁未打印汇总行")


def _run_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    roots: dict[str, list[str]],
    tree: str,
) -> tuple[int, list[tuple[str, int, str, str]], dict[str, int]]:
    """把仓库根与树根指向临时树后驱动门禁入口，返回（退出码, 违例元组, 汇总键值）。"""
    monkeypatch.setattr(MODULE, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(MODULE, "_TREE_ROOTS", roots)
    code = MODULE.main(["--tree", tree])
    out = capsys.readouterr().out
    return code, _parse_violations(out), _parse_summary(out)


async def test_test_file_class_without_docstring_is_red(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """测试文件里缺 docstring 的顶层公开类被点名（模块与方法不点名）。"""
    _write(
        tmp_path,
        "src/tests/unit/test_x.py",
        "class TestFoo:\n"
        "    def test_it(self) -> None:\n"
        "        assert True\n",
    )
    code, violations, _summary = _run_gate(
        tmp_path, monkeypatch, capsys, {"guard": ["src"]}, "guard"
    )
    assert code == 1
    assert violations == [("src/tests/unit/test_x.py", 1, "class", "TestFoo")]


async def test_test_file_class_with_english_docstring_is_red(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """测试文件里只有英文 docstring 的公开类同样变红（中文要求照查）。"""
    _write(
        tmp_path,
        "src/tests/unit/test_english_doc.py",
        '"""中文模块说明。"""\n\n\nclass TestFoo:\n    """Tests foo."""\n',
    )
    code, violations, _summary = _run_gate(
        tmp_path, monkeypatch, capsys, {"guard": ["src"]}, "guard"
    )
    assert code == 1
    assert violations == [("src/tests/unit/test_english_doc.py", 4, "class", "TestFoo")]


async def test_test_file_class_with_cjk_docstring_is_green_and_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """带中文 docstring 的测试类通过且计入 test_files。"""
    _write(
        tmp_path,
        "src/tests/unit/test_green.py",
        '"""中文模块说明。"""\n\n\nclass TestFoo:\n    """测试容器类，钉住中文 docstring 的通过面。"""\n',
    )
    code, violations, summary = _run_gate(
        tmp_path, monkeypatch, capsys, {"guard": ["src"]}, "guard"
    )
    assert code == 0
    assert violations == []
    assert summary["test_files"] == 1


async def test_test_file_checks_top_level_public_classes_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """测试文件只查顶层公开类——函数、方法、嵌套类与私有类全部放过。"""
    _write(
        tmp_path,
        "src/tests/unit/test_surface.py",
        "def helper() -> None:\n"
        "    pass\n"
        "\n"
        "\n"
        "class TestFoo:\n"
        '    """测试容器类。"""\n'
        "\n"
        "    def test_missing_doc(self) -> None:\n"
        "        assert True\n"
        "\n"
        "    class Inner:\n"
        "        pass\n"
        "\n"
        "\n"
        "class _Helper:\n"
        "    def exposed(self) -> None:\n"
        "        pass\n",
    )
    code, violations, summary = _run_gate(
        tmp_path, monkeypatch, capsys, {"guard": ["src"]}, "guard"
    )
    assert code == 0
    assert violations == []
    assert summary["hints"] == 0


async def test_production_file_rules_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """生产文件四条违例照旧点名，且不进 test_files 计数。"""
    assert MODULE._is_test_file(tmp_path / "src" / "app" / "x.py") is False
    _write(
        tmp_path,
        "src/app/x.py",
        "class Foo:\n"
        "    pass\n"
        "\n"
        "\n"
        "class Baz:\n"
        '    """Baz."""\n'
        "\n"
        "\n"
        "def bar() -> None:\n"
        "    pass\n"
        "\n"
        "\n"
        "class _Skip:\n"
        "    def exposed(self) -> None:\n"
        "        pass\n",
    )
    code, violations, summary = _run_gate(
        tmp_path, monkeypatch, capsys, {"guard": ["src"]}, "guard"
    )
    assert code == 1
    assert set(violations) == {
        ("src/app/x.py", 1, "module", "x.py"),
        ("src/app/x.py", 1, "class", "Foo"),
        ("src/app/x.py", 5, "class", "Baz"),
        ("src/app/x.py", 9, "function", "bar"),
    }
    assert len(violations) == 4
    assert summary["test_files"] == 0


async def test_test_file_non_test_named_public_class_requires_docstring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """测试文件里名字不带 Test 的公开类同样要求中文 docstring。"""
    _write(
        tmp_path,
        "src/tests/unit/test_clock.py",
        '"""中文模块说明。"""\n\n\nclass FakeClock:\n    pass\n\n\nclass TestFoo:\n    """中文容器说明。"""\n',
    )
    code, violations, _summary = _run_gate(
        tmp_path, monkeypatch, capsys, {"guard": ["src"]}, "guard"
    )
    assert code == 1
    assert violations == [("src/tests/unit/test_clock.py", 4, "class", "FakeClock")]


async def test_is_test_file_predicate_table(tmp_path: Path) -> None:
    """_is_test_file 真值表——目录段、conftest 与 test_* / *_test.py 名字，排除假近亲。"""
    assert MODULE._is_test_file(tmp_path / "a" / "tests" / "b" / "helper.py") is True
    assert MODULE._is_test_file(tmp_path / "a" / "testing" / "x.py") is True
    assert MODULE._is_test_file(tmp_path / "a" / "test" / "x.py") is True
    assert MODULE._is_test_file(tmp_path / "a" / "b" / "conftest.py") is True
    assert MODULE._is_test_file(tmp_path / "a" / "b" / "test_x.py") is True
    assert MODULE._is_test_file(tmp_path / "a" / "b" / "x_test.py") is True
    assert MODULE._is_test_file(tmp_path / "a" / "app" / "x.py") is False
    assert MODULE._is_test_file(tmp_path / "a" / "app" / "tests_helper.py") is False
    assert MODULE._is_test_file(tmp_path / "a" / "b" / "conftest_extra.py") is False


async def test_frontend_test_file_stays_out_of_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """前端测试命名文件留在检查面外——不进 ast.parse 也不计数。"""
    _write(
        tmp_path,
        "src/x.test.ts",
        'describe("guard", () => {\n  it("parses", () => {\n    expect(1).toBe(1);\n  });\n});\n',
    )
    code, violations, summary = _run_gate(
        tmp_path, monkeypatch, capsys, {"frontend": ["src"]}, "frontend"
    )
    assert code == 0
    assert violations == []
    assert summary["test_files"] == 0


async def test_unparsable_file_is_reported_and_the_scan_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """语法解析失败的文件被点名且扫描继续——同批文件照常检查，坏测试文件不入 test_files。"""
    _write(tmp_path, "src/app/broken.py", "def broken(:\n    pass\n")
    _write(
        tmp_path,
        "src/app/ok.py",
        '"""中文模块说明。"""\n\n\ndef ok() -> None:\n    pass\n',
    )
    _write(tmp_path, "src/tests/unit/test_broken.py", "def broken(:\n    pass\n")
    code, violations, summary = _run_gate(
        tmp_path, monkeypatch, capsys, {"guard": ["src"]}, "guard"
    )
    assert code == 1
    assert violations == [
        ("src/app/broken.py", 1, "module", "broken.py"),
        ("src/app/ok.py", 4, "function", "ok"),
        ("src/tests/unit/test_broken.py", 1, "module", "test_broken.py"),
    ]
    assert summary["files"] == 3
    assert summary["test_files"] == 0
