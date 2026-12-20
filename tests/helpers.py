"""离线测试替身：只在内存中模拟 HTTP 响应，不会发起任何真实网络请求。"""

from __future__ import annotations

import json
from typing import Any

from sources.evidence import make_envelope
from sources.http import HttpResponse


def json_response(payload: Any, *, status: int = 200, url: str = "https://example.invalid/") -> HttpResponse:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return HttpResponse(
        requested_url=url,
        url=url,
        status=status,
        headers={"content-type": "application/json; charset=utf-8"},
        body=body,
    )


def html_response(page: str, *, status: int = 200, url: str = "https://example.invalid/", charset: str = "utf-8") -> HttpResponse:
    return HttpResponse(
        requested_url=url,
        url=url,
        status=status,
        headers={"content-type": f"text/html; charset={charset}"},
        body=page.encode("gb18030" if charset.lower() in {"gbk", "gb2312", "gb18030"} else "utf-8"),
    )


class FakeHttp:
    """按队列返回预置 HttpResponse/异常，并记录调用头与查询参数。"""

    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def request(self, url: str, *, params: Any = None, headers: Any = None, method: str = "GET", timeout: Any = None) -> HttpResponse:
        self.calls.append(
            {"url": url, "params": dict(params or {}), "headers": dict(headers or {}), "method": method}
        )
        if not self.responses:
            raise AssertionError("FakeHttp 未配置更多响应；连接器可能发出了意外请求")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            return item(url=url, params=params, headers=headers)
        return item


def ok_envelope(source: str, dataset: str, records: list[dict[str, Any]] | None = None, data: Any = None) -> dict[str, Any]:
    return make_envelope(source=source, dataset=dataset, records=records or [], data=data or {})
