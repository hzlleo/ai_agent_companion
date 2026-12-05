"""chat 域句边界规则——「一句到哪里结束」的单一真相（纯函数 Unit）。

句末语义（chat 流式首段门与 realtime voice 句切共用——依赖方向
voice → chat，voice 侧经本单元消费同一规则，不再各持一份）：

    - **句末标点即边界**：``。！？!?；;…`` 与换行视为句末；
    - **收尾符号并入本句**：句末标点紧随的引号 / 括号 / 书名号不拆散
      （``。”`` 是一个完整句尾）；重复句末标点同样并入（``？！”`` 连写
      不丢字）；
    - **停顿标点不是边界**：``，,、：:`` 与空格只是停顿——本单元不做
      长度裁决，超长截断策略由各消费方自持（voice 的 TTS 分片、chat 的
      首段字符帽）。

纯函数 + 无 I/O：同一输入恒产出同一结果。
"""

from __future__ import annotations

__all__ = [
    "SENTENCE_TERMINATORS",
    "SENTENCE_CLOSERS",
    "find_sentence_boundary",
]

#: 句末标点（含换行——人格回复的换行即语气停顿）。
SENTENCE_TERMINATORS: frozenset[str] = frozenset("。！？!?；;…\n")

#: 句末标点后允许并入本句的收尾符号。
SENTENCE_CLOSERS: frozenset[str] = frozenset("”’」』）)】》〉\"")


def find_sentence_boundary(text: str) -> int | None:
    """定位最早句末边界（含紧随的收尾符号与重复句末标点）。

    Args:
        text: 待检文本（流式缓冲或整段文本）。

    Returns:
        可切分下标（边界之后——``text[:下标]`` 为含标点的完整一句）；
        无句末边界返回 None。
    """
    for index, char in enumerate(text):
        if char not in SENTENCE_TERMINATORS:
            continue
        cursor = index + 1
        while cursor < len(text) and (
            text[cursor] in SENTENCE_CLOSERS or text[cursor] in SENTENCE_TERMINATORS
        ):
            cursor += 1
        return cursor
    return None
