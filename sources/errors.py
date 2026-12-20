"""连接器异常类型。异常文本不得包含密码、令牌或认证头。"""

from __future__ import annotations

from typing import Any


class SourceError(Exception):
    """可序列化的数据源错误。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        hint: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.hint = hint
        self.context = context or {}

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
        }
        if self.hint:
            out["hint"] = self.hint
        if self.context:
            out["context"] = self.context
        return out


class NetworkError(SourceError):
    """DNS、TLS、超时或连接层错误；不包含请求头。"""


class HttpStatusError(Exception):
    """HTTP 非 2xx；保留响应供记录证据。"""

    def __init__(self, response: Any) -> None:
        super().__init__(f"HTTP {response.status}")
        self.response = response


class ResponseParseError(Exception):
    """响应无法解析为 JSON 或结构不符合预期。"""
