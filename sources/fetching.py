"""连接器共用的请求、证据记录与错误分类。"""

from __future__ import annotations

import json
from typing import Any

from .errors import ResponseParseError, SourceError
from .evidence import EvidenceRecorder
from .http import HttpClient, HttpResponse


def _status_error(response: HttpResponse, entry: dict[str, Any]) -> SourceError:
    status = response.status
    evidence = [entry]
    context = {"http_status": status, "evidence": evidence}
    if status == 401:
        return SourceError(
            "authorization_required",
            "HTTP 401：该接口需要有效授权凭证。",
            hint="请通过环境变量提供你自己的有效凭证；程序不会伪造或复用未知令牌。",
            context=context,
        )
    if status == 403:
        return SourceError(
            "blocked_or_forbidden",
            "HTTP 403：数据源拒绝访问（可能是反爬/令牌/地域限制）。",
            hint="本次未取得数据，不绕过访问控制；可稍后重试、降低频率或使用获授权的官方渠道。",
            context=context,
        )
    if status == 429:
        return SourceError(
            "rate_limited",
            "HTTP 429：请求过于频繁。",
            retryable=True,
            hint="等待数据源要求的冷却时间后再试，不要用并发轰炸。",
            context=context,
        )
    if status >= 500:
        return SourceError(
            "upstream_error",
            f"HTTP {status}：数据源服务暂时异常。",
            retryable=True,
            hint="稍后再试；保留本地错误证据。",
            context=context,
        )
    return SourceError(
        "http_error",
        f"HTTP {status}：请求未被接受。",
        hint="检查资源标识、参数或接口版本是否仍然有效。",
        context=context,
    )


def fetch_response(
    http: HttpClient,
    recorder: EvidenceRecorder | None,
    *,
    source: str,
    dataset: str,
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[HttpResponse, dict[str, Any] | None]:
    """发起一次真实请求并返回响应；非 2xx 抛带证据的 SourceError。"""

    response = http.request(url, params=params, headers=headers)
    entry = (
        recorder.record(
            source=source, dataset=dataset, response=response, params=params
        )
        if recorder is not None
        else None
    )
    if not 200 <= response.status < 300:
        error = _status_error(response, entry or {})
        error.context.setdefault("http_status", response.status)
        raise error
    return response, entry


def fetch_json(
    http: HttpClient,
    recorder: EvidenceRecorder | None,
    *,
    source: str,
    dataset: str,
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[Any, list[dict[str, Any]]]:
    response, entry = fetch_response(
        http,
        recorder,
        source=source,
        dataset=dataset,
        url=url,
        params=params,
        headers=headers,
    )
    try:
        data = json.loads(response.body.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SourceError(
            "invalid_json",
            f"数据源返回内容不是合法 JSON：{type(exc).__name__}",
            hint="接口可能返回了风控 HTML、登录页或错误页；请检查证据快照，不要当作数据使用。",
            context={"evidence": [entry] if entry else []},
        ) from None
    return data, [entry] if entry else []


def failure_envelope(
    error: SourceError, *, source: str, dataset: str
) -> dict[str, Any]:
    """把异常转成可写盘的失败信封（不包含任何数据记录）。"""

    from .evidence import make_error_envelope

    evidence = error.context.pop("evidence", None) if error.context else None
    return make_error_envelope(
        source=source,
        dataset=dataset,
        error=error,
        evidence=evidence or [],
    )
