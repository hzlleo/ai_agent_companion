"""校验/解析异常原因收敛测试。

``format_validation_reason`` 的位置命名与有界截断；``format_yaml_error``
的「解析器原话 + 标记位置」渲染（七个误写形态逐一对照 pyyaml 字段构造的
确切文本）；``rejection_reason`` / ``rejection_cause`` 按异常类别的分治规则。
"""

from __future__ import annotations

import pytest
import yaml
from pydantic import ValidationError

from packages.harness.config.models import LlmConfig
from packages.harness.config.validation_reason import (
    format_validation_reason,
    format_yaml_error,
    rejection_cause,
    rejection_reason,
)

#: 七个误写形态共用的文件头（与任务书 §1 一致）。
_T60_HEAD = "llm:\n  models:\n    - name: main\n      base_url: https://h/v1\n"
#: 内联密钥样例（断言面：任何拒绝文案都不得携带它）。
_T60_SECRET = "sk-live-SECRET1234567890"
#: 形态 A——引号未闭合（Y1 的 MarkedYAMLError 行取它构造异常）。
_T60_SHAPE_A_TEXT = _T60_HEAD + '      api_key: "' + _T60_SECRET + "\n"

#: 七个误写形态 → ``format_yaml_error`` 应给的确切文本（pyyaml 字段构造面）。
_T60_YAML_SHAPES = [
    pytest.param(
        _T60_SHAPE_A_TEXT,
        "while scanning a quoted scalar\n"
        '  in "<unicode string>", line 5, column 16:\n'
        "found unexpected end of stream\n"
        '  in "<unicode string>", line 6, column 1:',
        id="unterminated-quote",
    ),
    pytest.param(
        _T60_HEAD + "      api_key: " + _T60_SECRET + ": [x\n",
        "mapping values are not allowed here\n"
        '  in "<unicode string>", line 5, column 40:',
        id="mapping-value-on-a-scalar",
    ),
    pytest.param(
        _T60_HEAD + "      api_key: " + _T60_SECRET + "\n        model: m\n",
        "mapping values are not allowed here\n"
        '  in "<unicode string>", line 6, column 14:',
        id="bad-indentation",
    ),
    pytest.param(
        _T60_HEAD + "      api_key:\t" + _T60_SECRET + "\n",
        "while scanning for the next token\n"
        "found character '\\t' that cannot start any token\n"
        '  in "<unicode string>", line 5, column 15:',
        id="tab-before-the-value",
    ),
    pytest.param(
        _T60_HEAD + "      roles: [" + _T60_SECRET + "\n",
        "while parsing a flow sequence\n"
        '  in "<unicode string>", line 5, column 14:\n'
        "expected ',' or ']', but got '<stream end>'\n"
        '  in "<unicode string>", line 6, column 1:',
        id="flow-sequence-left-open",
    ),
    pytest.param(
        _T60_HEAD + "      api_key: &a " + _T60_SECRET + "\n      model: &a m\n",
        "found duplicate anchor 'a'; first occurrence\n"
        '  in "<unicode string>", line 5, column 16:\n'
        "second occurrence\n"
        '  in "<unicode string>", line 6, column 14:',
        id="duplicate-anchor",
    ),
    pytest.param(
        _T60_HEAD + "      api_key: !!nope " + _T60_SECRET + "\n",
        "could not determine a constructor for the tag 'tag:yaml.org,2002:nope'\n"
        '  in "<unicode string>", line 5, column 16:',
        id="unknown-tag",
    ),
]


def _marked_error(text: str) -> yaml.error.MarkedYAMLError:
    """解析误写文本并返回其标记型异常（文本必须触发解析失败）。"""
    try:
        yaml.safe_load(text)
    except yaml.error.MarkedYAMLError as exc:
        return exc
    raise AssertionError("expected the given text to fail YAML parsing")


async def test_format_validation_reason_names_every_location_and_cuts() -> None:
    """两条错误（其一为模型级空定位）都进清单；超过上限即有界截断。"""
    exc = ValidationError.from_exception_data(
        "settings",
        [
            {"type": "missing", "loc": ("alpha",), "input": {}},
            {"type": "missing", "loc": (), "input": {}},
        ],
    )
    full = format_validation_reason(exc, 10_000)
    assert "alpha" in full
    assert len(full.split("; ")) == 2
    limited = format_validation_reason(exc, 20)
    assert len(limited) <= 20
    assert len(full) > 20


@pytest.mark.parametrize(("text", "expected"), _T60_YAML_SHAPES)
async def test_format_yaml_error_names_place_and_problem_not_the_line(
    text: str, expected: str
) -> None:
    """Y0：七个误写形态——文本 = 解析器原话 + 各标记位置，出错行与密钥不入文本。"""
    exc = _marked_error(text)
    rendered = format_yaml_error(exc)
    assert rendered == expected
    assert _T60_SECRET not in rendered
    assert "api_key" not in rendered


async def test_rejection_reason_and_cause_follow_the_exception_kind() -> None:
    """Y1：五类异常——校验错误与带标记的 YAML 解析错误收敛文案且无 cause；其余三类保留全文与自身 cause。"""
    with pytest.raises(ValidationError) as validation_info:
        LlmConfig.model_validate({"role_bindings": {"chat": 5}})
    validation_exc = validation_info.value
    assert rejection_reason(validation_exc) == format_validation_reason(validation_exc, 2000)
    assert rejection_cause(validation_exc) is None

    parser_exc = _marked_error(_T60_SHAPE_A_TEXT)
    assert rejection_reason(parser_exc) == format_yaml_error(parser_exc)
    assert rejection_cause(parser_exc) is None

    plain_yaml_exc = yaml.YAMLError("yaml 面失败")
    assert rejection_reason(plain_yaml_exc) == "yaml 面失败"
    assert rejection_cause(plain_yaml_exc) is plain_yaml_exc

    value_exc = ValueError("constructed value error")
    assert rejection_reason(value_exc) == "constructed value error"
    assert rejection_cause(value_exc) is value_exc

    os_exc = OSError("constructed os error")
    assert rejection_reason(os_exc) == "constructed os error"
    assert rejection_cause(os_exc) is os_exc
