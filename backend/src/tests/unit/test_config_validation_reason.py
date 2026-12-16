"""校验/解析异常原因收敛测试。

``format_validation_reason`` 的位置命名与有界截断；``format_yaml_error``
的「解析器原话 + 标记位置」渲染（七个误写形态与五个点名 token 的短语逐一
对照 pyyaml 字段构造的确切文本——短语不带解析器读出的名字）；
``yaml_failure_reason`` 对解析器抛出的一切的分类规则；``rejection_reason``
/ ``rejection_cause`` 按异常类别的分治规则；``compose_refusal`` 的拒绝
消息合成（固定部件次序 / 条目点名上限 / 键值对缺席规则）。
"""

from __future__ import annotations

import pytest
import yaml
from pydantic import ValidationError

from packages.harness.config.models import LlmConfig
from packages.harness.config.validation_reason import (
    compose_refusal,
    format_validation_reason,
    format_yaml_error,
    rejection_cause,
    rejection_reason,
    yaml_failure_reason,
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
        "found duplicate anchor; first occurrence\n"
        '  in "<unicode string>", line 5, column 16:\n'
        "second occurrence\n"
        '  in "<unicode string>", line 6, column 14:',
        id="duplicate-anchor",
    ),
    pytest.param(
        _T60_HEAD + "      api_key: !!nope " + _T60_SECRET + "\n",
        "could not determine a constructor for the tag\n"
        '  in "<unicode string>", line 5, column 16:',
        id="unknown-tag",
    ),
]

#: 五个点名文件内 token 的短语（任务书 §1 第二表）→ 应给的确切文本
#: （解析器原话丢掉读出的名字 + 各标记位置）。
_T60_NAME_PHRASE_SHAPES = [
    pytest.param(
        _T60_HEAD + "      api_key: *" + _T60_SECRET + "\n",
        "found undefined alias\n"
        '  in "<unicode string>", line 5, column 16:',
        id="undefined-alias",
    ),
    pytest.param(
        _T60_HEAD
        + "      api_key: &"
        + _T60_SECRET
        + " x\n      model: &"
        + _T60_SECRET
        + " m\n",
        "found duplicate anchor; first occurrence\n"
        '  in "<unicode string>", line 5, column 16:\n'
        "second occurrence\n"
        '  in "<unicode string>", line 6, column 14:',
        id="anchor-named-by-the-key",
    ),
    pytest.param(
        _T60_HEAD + "      api_key: !!" + _T60_SECRET + " x\n",
        "could not determine a constructor for the tag\n"
        '  in "<unicode string>", line 5, column 16:',
        id="tag-named-by-the-key",
    ),
    pytest.param(
        "%TAG !" + _T60_SECRET + "! tag:example.com,2000:\n"
        "%TAG !" + _T60_SECRET + "! tag:other.com,2000:\n" + _T60_HEAD,
        "duplicate tag handle\n"
        '  in "<unicode string>", line 2, column 1:',
        id="duplicate-tag-handle",
    ),
    pytest.param(
        _T60_HEAD + "      api_key: !" + _T60_SECRET + "!x\n",
        "while parsing a node\n"
        "found undefined tag handle\n"
        '  in "<unicode string>", line 5, column 16:',
        id="undefined-tag-handle",
    ),
]

#: 解析器异类异常的 reason 前缀（与实现字面同源——只经常量引用，不在断言内重写）。
_T60_PARSER_RAISED_PREFIX = "YAML 解析器抛出 "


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


async def test_compose_refusal_renders_the_wizard_form() -> None:
    """拒绝消息合成：entries 清单、回退链原因与键值对按固定次序入括号；
    空部件只剩规则句；点名至多十条、超出以计数句收尾；值为 None 的键不渲染。"""
    rendered = compose_refusal(
        "规则",
        {
            "entries": [{"index": 1, "name": "a", "reason": "x"}],
            "multimodal_fallback": {"reason": "r"},
            "index": 2,
            "got": "int",
        },
    )
    assert (
        rendered
        == "规则（entries: #1 a: x; multimodal_fallback: r; index=2; got=int）"
    )
    assert compose_refusal("规则", {}) == "规则"

    twelve = [
        {"index": index, "name": f"e{index}", "reason": "x"} for index in range(12)
    ]
    capped = compose_refusal("规则", {"entries": twelve})
    assert capped.count("#") == 10
    assert "#0 e0: x" in capped
    assert "#9 e9: x" in capped
    assert "#10" not in capped
    assert capped.endswith("; 另有 2 个条目未列出）")

    assert compose_refusal("规则", {"entry": None, "index": 0}) == "规则（index=0）"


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
    """Y1：四类异常——校验错误收敛文案且无 cause；其余三类保留全文与自身 cause。"""
    with pytest.raises(ValidationError) as validation_info:
        LlmConfig.model_validate({"role_bindings": {"chat": 5}})
    validation_exc = validation_info.value
    assert rejection_reason(validation_exc) == format_validation_reason(validation_exc, 2000)
    assert rejection_cause(validation_exc) is None

    plain_yaml_exc = yaml.YAMLError("yaml 面失败")
    assert rejection_reason(plain_yaml_exc) == "yaml 面失败"
    assert rejection_cause(plain_yaml_exc) is plain_yaml_exc

    value_exc = ValueError("constructed value error")
    assert rejection_reason(value_exc) == "constructed value error"
    assert rejection_cause(value_exc) is value_exc

    os_exc = OSError("constructed os error")
    assert rejection_reason(os_exc) == "constructed os error"
    assert rejection_cause(os_exc) is os_exc


@pytest.mark.parametrize(("text", "expected"), _T60_NAME_PHRASE_SHAPES)
async def test_format_yaml_error_writes_a_phrase_without_the_name_it_read(
    text: str, expected: str
) -> None:
    """Y7：五个点名 token 的短语——只写固定原话，解析器读出的名字不入文本。"""
    exc = _marked_error(text)
    rendered = format_yaml_error(exc)
    assert rendered == expected
    assert _T60_SECRET not in rendered
    assert "api_key" not in rendered


async def test_yaml_failure_reason_lets_only_a_yaml_error_speak() -> None:
    """Y10：解析器异常的分类规则——带标记的按位置渲染；其余 YAMLError 保留全文；异类只以类名点名。"""
    scanner_exc = _marked_error(_T60_SHAPE_A_TEXT)
    assert yaml_failure_reason(scanner_exc) == format_yaml_error(scanner_exc)

    reader_exc = yaml.reader.ReaderError(
        "<unicode string>", 5, 0x1F, "utf-8", "special characters are not allowed"
    )
    assert yaml_failure_reason(reader_exc) == str(reader_exc)

    plain_exc = yaml.YAMLError("plain")
    assert yaml_failure_reason(plain_exc) == "plain"

    key_exc = KeyError("k")
    key_expected = _T60_PARSER_RAISED_PREFIX + "KeyError"
    assert yaml_failure_reason(key_exc) == key_expected
