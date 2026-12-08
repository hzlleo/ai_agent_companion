"""通道层发送者归一纯函数测试——SMS 中国码口径、WhatsApp 保国家码口径、通知包名口径。"""

from __future__ import annotations

import pytest

from packages.harness.channels.phone_numbers import (
    is_android_package_name,
    normalize_notification_sender,
    normalize_phone_identifier,
    normalize_whatsapp_wa_id,
    parse_phone_owner_numbers,
    parse_whatsapp_owner_numbers,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+86 138-0013-8000", "13800138000"),
        ("0086 13800138000", "13800138000"),
        ("8613800138000", "13800138000"),
        ("+1 (555) 123-4567", "15551234567"),
        ("15551234567", "15551234567"),
        (" Alice.Wang ", "alicewang"),
        ("", ""),
        ("()", ""),
    ],
)
async def test_normalize_phone_identifier_matrix(raw: str, expected: str) -> None:
    """归一矩阵：分隔符剥离 / 中国码前缀归一 / 联系名小写 / 空值。"""
    assert normalize_phone_identifier(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("8613800138000", "8613800138000"),
        ("+86 138 0013 8000", "8613800138000"),
        ("+86.138.0013.8000", "8613800138000"),
        ("0086 13800138000", "008613800138000"),
        ("+1 (555) 123-4567", "15551234567"),
        ("15551234567", "15551234567"),
        (" Alice.Wang ", "alicewang"),
        ("", ""),
    ],
)
async def test_normalize_whatsapp_wa_id_preserves_country_code(
    raw: str, expected: str
) -> None:
    """WhatsApp 归一：剥分隔符与前导 +，保留国家码（不剥 86 / 0086）。"""
    assert normalize_whatsapp_wa_id(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("com.example.app", True),
        ("com.whatsapp", True),
        ("Com.Example.App", True),
        ("com.example_app", True),
        (" com.example.app ", True),
        ("john.smith", True),
        ("comexampleapp", False),
        ("john", False),
        ("138.0013.8000", False),
        ("com.1example", False),
        ("com.example-app", False),
        ("com.example.", False),
        (".com.example", False),
        ("com.example.app\n.evil", False),
        ("com\n.example", False),
        ("Jöhn.Smith", False),
        ("", False),
    ],
)
async def test_is_android_package_name_matrix(raw: str, expected: bool) -> None:
    """包名形态判定矩阵：按 ``.`` 切段段数 ≥ 2 且每段以 ASCII 字母开头、整段匹配（只判形态——kind 由调用方先行）。"""
    assert is_android_package_name(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("com.example.app", "com.example.app"),
        ("Com.Example.App", "Com.Example.App"),
        (" com.whatsapp ", "com.whatsapp"),
        ("comexampleapp", "comexampleapp"),
        ("+86 138-0013-8000", "13800138000"),
        ("Alice Wang", "alicewang"),
        ("John.Smith", "John.Smith"),
        ("", ""),
    ],
)
async def test_normalize_notification_sender_matrix(raw: str, expected: str) -> None:
    """通知发送者归一矩阵：包名形态取原串（保留点与大小写），其余电话归一。"""
    assert normalize_notification_sender(raw) == expected


async def test_parse_phone_owner_numbers_normalizes_and_skips_empty() -> None:
    """属主清单：逗号分隔归一、空白与空项跳过。"""
    owners = parse_phone_owner_numbers("+86 138-0013-8000, 妈妈 ,")
    assert owners == frozenset({"13800138000", "妈妈"})


async def test_parse_phone_owner_numbers_empty_input() -> None:
    """空清单 → 空集（全部发送者按 peer 落档）。"""
    assert parse_phone_owner_numbers("") == frozenset()


async def test_parse_whatsapp_owner_numbers_preserves_country_code() -> None:
    """WhatsApp 属主清单：展示形态归一时保留国家码，空项跳过。"""
    owners = parse_whatsapp_owner_numbers("+86 138 0013 8000, 妈妈 ,")
    assert owners == frozenset({"8613800138000", "妈妈"})
