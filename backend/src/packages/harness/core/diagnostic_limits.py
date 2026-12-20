"""诊断文本截断常量——全后端错误诊断面共用的四个截断长度。

每个常量截什么、进哪里：

- :data:`ERROR_BODY_SNIPPET_LIMIT` —— HTTP 响应体片段的截断长度（300 字符），
  进业务异常 ``details`` 的 ``body_snippet`` 键（voice / search / channels
  各客户端的非 200 与契约破坏路径）。
- :data:`LLM_ERROR_SNIPPET_LIMIT` —— LLM 客户端错误诊断载体的截断长度
  （500 字符）：非 200 响应体、choices 为空时的 wire 回显、SSE 行片段，
  进 ``details`` 的 ``body_snippet`` / ``line_snippet`` 键（``llm/client.py``）。
- :data:`ERROR_DETAIL_SNIPPET_LIMIT` —— 异常文本进入 ``details`` 诊断键的
  截断长度（300 字符）：``parse_error`` / ``reason`` 等（llm / tools /
  multimodal / config / app 各处对 ``str(exc)`` 的切片）。
- :data:`ERROR_REASON_SNIPPET_LIMIT` —— 异常文本进入 ``details`` 诊断键的
  截断长度（200 字符）：``parse_error`` / ``reason``（voice / channels /
  tools 各处对 ``str(exc)`` 的切片）。

不并入本模块的同类切片（各自的截断机制或用途不同，保持就地声明）：
``tools/extension_tools.py`` 的两段截断（先按字节再按字符——不同机制）、
``search/search_models.py`` 的结果摘要截断（搜索结果反馈面，非错误体）、
f 字符串内的 ``[:160]`` 原因拼接、``sticker_service`` 的标注错误列
（数据库列文本）、日志消息切片（``qq_webhook`` / ``sms_forwarder`` /
``wecom`` / ``whatsapp`` models / ``dreaming`` 等——日志正文，非错误详情）。
"""

from typing import Final

__all__ = [
    "ERROR_BODY_SNIPPET_LIMIT",
    "ERROR_DETAIL_SNIPPET_LIMIT",
    "ERROR_REASON_SNIPPET_LIMIT",
    "LLM_ERROR_SNIPPET_LIMIT",
]

#: HTTP 响应体片段进入错误 ``details``（``body_snippet``）的截断长度。
ERROR_BODY_SNIPPET_LIMIT: Final[int] = 300

#: LLM 客户端错误诊断载体（响应体 / wire 回显 / SSE 行片段）的截断长度。
LLM_ERROR_SNIPPET_LIMIT: Final[int] = 500

#: 异常文本进入 ``details`` 诊断键（``parse_error`` / ``reason``）的截断长度。
ERROR_DETAIL_SNIPPET_LIMIT: Final[int] = 300

#: 异常文本进入 ``details`` 诊断键（``parse_error`` / ``reason``）的截断长度。
ERROR_REASON_SNIPPET_LIMIT: Final[int] = 200
