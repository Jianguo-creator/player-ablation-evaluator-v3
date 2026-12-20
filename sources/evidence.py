"""证据封装、响应快照与敏感信息清理。"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "3.1.0"
_SENSITIVE_KEYS = {
    "token",
    "access_token",
    "api_key",
    "apikey",
    "key",
    "secret",
    "password",
    "passwd",
    "pwd",
    "auth",
    "authorization",
    "signature",
    "sig",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_query_value(key: str) -> bool:
    return key.lower().replace("-", "_") in _SENSITIVE_KEYS


def sanitize_url(url: str) -> str:
    """移除 userinfo，并把常见敏感查询参数值替换为 REDACTED。"""

    try:
        parts = urllib.parse.urlsplit(url)
        hostname = parts.hostname or ""
        if parts.port:
            hostname = f"{hostname}:{parts.port}"
        netloc = hostname
        if parts.username or parts.password:
            netloc = "REDACTED@" + netloc
        pairs = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        safe_pairs = [
            (key, "REDACTED" if _safe_query_value(key) else value)
            for key, value in pairs
        ]
        query = urllib.parse.urlencode(safe_pairs, doseq=True)
        return urllib.parse.urlunsplit(
            (parts.scheme, netloc, parts.path, query, parts.fragment)
        )
    except Exception:
        return re.sub(
            r"(?i)(token|api[_-]?key|secret|password)=([^&]+)",
            r"\1=REDACTED",
            url,
        )


class EvidenceRecorder:
    """记录每次真实响应；可选保存原始响应快照与 SHA-256。"""

    def __init__(self, snapshot_dir: str | Path | None = None) -> None:
        self.snapshot_dir = (
            Path(snapshot_dir).expanduser().resolve() if snapshot_dir else None
        )
        self.entries: list[dict[str, Any]] = []
        self._seq = 0
        if self.snapshot_dir:
            self.snapshot_dir.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        *,
        source: str,
        dataset: str,
        response: Any,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._seq += 1
        body: bytes = response.body or b""
        digest = hashlib.sha256(body).hexdigest()
        content_type = response.headers.get("content-type", "")
        ext = (
            ".json"
            if (
                "json" in content_type.lower()
                or body.lstrip()[:1] in {b"{", b"["}
            )
            else ".txt"
        )
        snapshot_file: str | None = None
        if self.snapshot_dir:
            safe_source = re.sub(r"[^a-z0-9_-]", "", source.lower()) or "source"
            safe_dataset = (
                re.sub(r"[^a-z0-9_-]", "-", dataset.lower())[:48] or "response"
            )
            snapshot_file = (
                f"{self._seq:04d}-{safe_source}-{safe_dataset}-{digest[:12]}{ext}"
            )
            path = (self.snapshot_dir / snapshot_file).resolve()
            if path.parent != self.snapshot_dir:
                raise ValueError("非法快照文件名")
            path.write_bytes(body)
        safe_params = {
            key: ("REDACTED" if _safe_query_value(key) else value)
            for key, value in (params or {}).items()
        }
        entry: dict[str, Any] = {
            "source": source,
            "dataset": dataset,
            "requested_url": sanitize_url(response.requested_url),
            "final_url": sanitize_url(response.url),
            "http_status": response.status,
            "fetched_at_utc": utc_now(),
            "sha256": digest,
            "bytes": len(body),
            "content_type": content_type,
        }
        if safe_params:
            entry["params"] = safe_params
        if snapshot_file:
            entry["snapshot_file"] = snapshot_file
        self.entries.append(entry)
        return entry


def make_envelope(
    *,
    source: str,
    dataset: str,
    ok: bool = True,
    status: str | None = None,
    records: list[dict[str, Any]] | None = None,
    data: dict[str, Any] | None = None,
    coverage: dict[str, Any] | None = None,
    evidence: list[dict[str, Any]] | None = None,
    error: dict[str, Any] | None = None,
    notes: list[str] | None = None,
    limitations: list[str] | None = None,
) -> dict[str, Any]:
    """统一的来源结果封装。ok=False 时绝不携带 records/data。"""

    actual_status = status or ("ok" if ok else "error")
    doc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "source": source,
        "source_kind": "third_party_public_or_authorized",
        "dataset": dataset,
        "ok": bool(ok),
        "status": actual_status,
        "generated_at_utc": utc_now(),
        "evidence": evidence or [],
    }
    if coverage is not None:
        doc["coverage"] = coverage
    if notes:
        doc["notes"] = notes
    if limitations:
        doc["limitations"] = limitations
    if error is not None:
        doc["error"] = error
    if ok:
        if records is not None:
            doc["records"] = records
        if data is not None:
            doc["data"] = data
    return doc


def make_error_envelope(
    *,
    source: str,
    dataset: str,
    error: Any,
    evidence: list[dict[str, Any]] | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    err = (
        error.to_dict()
        if hasattr(error, "to_dict")
        else {"code": "unknown_error", "message": str(error)}
    )
    status_value = status or err.get("status") or "error"
    return make_envelope(
        source=source,
        dataset=dataset,
        ok=False,
        status=status_value,
        evidence=evidence or [],
        error=err,
    )


def write_json(path: str | Path, payload: Any) -> Path:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target
