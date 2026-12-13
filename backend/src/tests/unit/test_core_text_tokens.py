"""harness/core text_tokens 测试——token 近似估算契约（唯一估算器的家）。

估算规则契约：CJK 区段字符按 1 token/字计；其余字符按 4 字符 ≈ 1 token
计（向上取整）；空文本为 0。同一文本恒同值（无随机性）。
"""

from __future__ import annotations

from packages.harness.core.text_tokens import estimate_text_tokens


async def test_estimate_text_tokens_cjk_and_latin() -> None:
    """token 估算：CJK 1 字 1 token；拉丁 4 字符 1 token。"""
    assert estimate_text_tokens("") == 0
    assert estimate_text_tokens("你好世界") == 4
    assert estimate_text_tokens("abcd") == 1
    assert estimate_text_tokens("你好abcd") == 3
    assert estimate_text_tokens("你好abc") == 3  # 2 CJK + ceil(3/4)=1


async def test_estimate_text_tokens_rounds_the_latin_tail_up() -> None:
    """混合文本的拉丁尾部按 4 字符向上取整（7 个拉丁字符 = 2 token）。"""
    assert estimate_text_tokens("abc中文defg") == 4  # 2 CJK + ceil(7/4)=2
    assert estimate_text_tokens("一二三四五六") == 6
