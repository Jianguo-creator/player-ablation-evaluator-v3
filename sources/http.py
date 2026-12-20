"""基于标准库的只读 HTTP 客户端。

设计约束：只读 GET/HEAD 请求；不自动重试挑战、不绕过验证码；不跟随到
非 HTTP(S) 协议；错误信息不包含认证头或环境变量。
"""

from __future__ import annotations

import gzip
import http.client
import json
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass, field
from typing import Any

from .errors import HttpStatusError, NetworkError, ResponseParseError

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


@dataclass
class HttpResponse:
    requested_url: str
    url: str
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""

    @property
    def text(self) -> str:
        content_type = self.headers.get("content-type", "")
        charset = "utf-8"
        for part in content_type.split(";")[1:]:
            part = part.strip()
            if part.lower().startswith("charset="):
                charset = part.split("=", 1)[1].strip().strip("\"'") or "utf-8"
                break
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        try:
            return json.loads(self.body.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ResponseParseError(f"响应不是合法 JSON：{exc}") from None


class HttpClient:
    """最小化 HTTP 客户端，可注入 opener 以便离线测试。"""

    def __init__(
        self,
        *,
        timeout: float = 30.0,
        user_agent: str = DEFAULT_USER_AGENT,
        default_headers: dict[str, str] | None = None,
        ssl_context: ssl.SSLContext | None = None,
        opener: Any | None = None,
        max_bytes: int = 30_000_000,
    ) -> None:
        self.timeout = timeout
        self.user_agent = user_agent
        self.default_headers = dict(default_headers or {})
        self.max_bytes = max_bytes
        if opener is not None:
            self._opener = opener
        else:
            context = ssl_context or ssl.create_default_context()
            self._opener = urllib.request.build_opener(
                urllib.request.ProxyHandler(),
                urllib.request.HTTPSHandler(context=context),
            )

    def request(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        method: str = "GET",
        timeout: float | None = None,
    ) -> HttpResponse:
        if method.upper() not in {"GET", "HEAD"}:
            raise ValueError("只允许只读 GET/HEAD 请求")
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            query = urllib.parse.urlencode(clean, doseq=True)
            url = url + ("&" if "?" in url else "?") + query
        request_headers = {
            "User-Agent": self.user_agent,
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
            "Accept-Encoding": "gzip, deflate",
        }
        request_headers.update(self.default_headers)
        if headers:
            request_headers.update(headers)
        request_headers.setdefault("Connection", "close")
        request = urllib.request.Request(
            url, headers=request_headers, method=method.upper()
        )
        try:
            with self._opener.open(
                request, timeout=timeout or self.timeout
            ) as response:
                body = response.read(self.max_bytes + 1)
                if len(body) > self.max_bytes:
                    raise NetworkError(
                        "response_too_large",
                        f"响应超过 {self.max_bytes} 字节上限，未截断保存",
                    )
                headers_out: dict[str, str] = {}
                for key, value in response.headers.items():
                    if key.lower() in {"set-cookie", "authorization", "proxy-authorization"}:
                        continue
                    headers_out[key.lower()] = value
                body = self._decode_content(body, headers_out.get("content-encoding", ""))
                return HttpResponse(
                    requested_url=url,
                    url=response.geturl(),
                    status=response.status,
                    headers=headers_out,
                    body=body,
                )
        except urllib.error.HTTPError as exc:
            # HTTPError 本身是响应对象，读取后返回以便保存错误证据。
            try:
                body = exc.read(self.max_bytes + 1)
                headers_out = {}
                for key, value in exc.headers.items():
                    if key.lower() in {"set-cookie", "authorization", "proxy-authorization"}:
                        continue
                    headers_out[key.lower()] = value
                body = self._decode_content(body, headers_out.get("content-encoding", ""))
            except Exception:
                body = b""
                headers_out = {}
            return HttpResponse(
                requested_url=url,
                url=getattr(exc, "url", url) or url,
                status=exc.code,
                headers=headers_out,
                body=body,
            )
        except (
            urllib.error.URLError,
            TimeoutError,
            socket.timeout,
            OSError,
            http.client.HTTPException,
            ssl.SSLError,
        ) as exc:
            reason = getattr(exc, "reason", None) or exc
            raise NetworkError(
                "network_error",
                f"网络请求失败：{type(reason).__name__}: {reason}",
                retryable=True,
                hint="检查网络、系统代理、DNS、系统时间或 TLS 根证书；程序未绕过证书校验。",
            ) from None

    @staticmethod
    def _decode_content(body: bytes, encoding: str) -> bytes:
        encoding = (encoding or "").lower().strip()
        try:
            if encoding == "gzip":
                return gzip.decompress(body)
            if encoding == "deflate":
                try:
                    return zlib.decompress(body)
                except zlib.error:
                    return zlib.decompress(body, -zlib.MAX_WBITS)
        except (OSError, zlib.error):
            return body
        return body

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[Any, HttpResponse]:
        response = self.request(url, params=params, headers=headers)
        if response.status >= 400:
            raise HttpStatusError(response)
        try:
            data = json.loads(response.body.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ResponseParseError(f"响应不是合法 JSON：{exc}") from None
        return data, response
