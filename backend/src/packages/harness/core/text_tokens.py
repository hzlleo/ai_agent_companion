"""token 近似估算纯函数（无 tokenizer——结构性预算的确定性估算）。

本模块是全后端唯一的文本 token 估算器之家：CJK 区段字符按 1 token/字
计，其余字符按 4 字符 ≈ 1 token 计（拉丁 BPE 经验值），向上取整。消费方
覆盖 chat 域（世界书 ``token_budget`` 装箱、组装结果观测）与 llm 域
（请求预算派生与发送前终检——见 ``llm/limits.py``）——估算器放在 core，
两个域包同向依赖（依赖方向无环：chat → core、llm → core）。

估算不是 tokenizer：chat 模板与工具包裹开销不计入，结果只用于结构性
预算的保守近似；同一文本恒同值（无随机性）。
"""

from __future__ import annotations

__all__ = [
    "estimate_text_tokens",
]


def _is_cjk_char(ch: str) -> bool:
    """判断字符是否属于 CJK 表意 / 注音 / 全角区段（1 字 ≈ 1 token）。

    Args:
        ch: 单字符。

    Returns:
        属于 CJK 相关区段返回 True。
    """
    code = ord(ch)
    return (
        0x3000 <= code <= 0x30FF  # CJK 标点 + 假名
        or 0x3400 <= code <= 0x4DBF  # CJK 扩展 A
        or 0x4E00 <= code <= 0x9FFF  # CJK 统一表意
        or 0xF900 <= code <= 0xFAFF  # CJK 兼容表意
        or 0xFF00 <= code <= 0xFFEF  # 全角形式
    )


def estimate_text_tokens(text: str) -> int:
    """粗估文本 token 数（无 tokenizer 的确定性近似）。

    估算规则（本工程约定）：CJK 区段字符按 1 token/字计；其余字符按
    4 字符 ≈ 1 token 计（拉丁 BPE 经验值）。世界书 ``token_budget``
    与组装结果观测均消费本估算——同一文本恒同值（无随机性）。

    Args:
        text: 待估文本。

    Returns:
        近似 token 数（非空文本至少 1）。
    """
    if not text:
        return 0
    cjk = sum(1 for ch in text if _is_cjk_char(ch))
    other = len(text) - cjk
    return cjk + (other + 3) // 4
