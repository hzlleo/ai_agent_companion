"""chat 域句边界规则测试——句末标点 / 收尾符号 / 重复标点 / 停顿标点。

锁定语义：边界下标落在首个句末标点（及其收尾符号、重复句末标点）之后；
停顿标点与无标点文本不构成边界（长度裁决属消费方——voice 的 TTS 分片帽、
chat 流式首段门的字符帽）。
"""

from __future__ import annotations

from packages.harness.chat.sentence_boundary import find_sentence_boundary


async def test_boundary_returns_index_after_first_terminator() -> None:
    """边界下标在首个句末标点之后（``text[:下标]`` 为含标点的完整一句）。"""
    assert find_sentence_boundary("你好。今天？") == 3


async def test_boundary_skips_closers_and_repeated_terminators() -> None:
    """收尾引号与重复句末标点并入本句（``？！”`` 连写不拆散、不丢字）。"""
    assert find_sentence_boundary("真的吗？！”接着") == 6


async def test_boundary_is_none_without_terminator() -> None:
    """无句末标点：无边界（None——消费方自行按长度裁决）。"""
    assert find_sentence_boundary("没有标点的文本") is None


async def test_boundary_ignores_pause_marks() -> None:
    """停顿标点不是边界（逗号只作停顿，不切句）。"""
    assert find_sentence_boundary("等等，再说") is None


async def test_every_terminator_forms_a_boundary() -> None:
    """每个句末标点（字面逐一枚举——含半角与换行）各自构成边界（边界紧随其后）。"""
    for mark in ("。", "！", "？", "?", "!", "；", ";", "…", "\n"):
        assert find_sentence_boundary("好" + mark + "接") == 2


async def test_every_closer_joins_the_sentence() -> None:
    """每个收尾符号（字面逐一枚举）并入本句（边界落在「句末标点 + 收尾符」之后）。"""
    for closer in ("”", "’", "」", "』", "）", ")", "】", "》", "〉", '"'):
        assert find_sentence_boundary("好。" + closer + "接") == 3
