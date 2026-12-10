"""校验异常原因收敛测试——format_validation_reason 纯函数的位置命名与有界截断。"""

from __future__ import annotations

from pydantic import ValidationError

from packages.harness.config.validation_reason import format_validation_reason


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
