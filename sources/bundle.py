"""多源采集包：汇总真实响应信封，显式列出失败与未请求的缺口。"""

from __future__ import annotations

from typing import Any

from .evidence import SCHEMA_VERSION, utc_now


def build_bundle(
    sections: dict[str, dict[str, Any]],
    *,
    gaps: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """把 ``section -> 信封`` 合并为一个清单；不修改、不推算任何源信封。

    失败信封不会被补成空成功，缺失数据只进入 gaps / coverage，不写入 records。
    """

    items: list[dict[str, Any]] = []
    status_counts: dict[str, int] = {}
    source_counts: dict[str, dict[str, int]] = {}
    for section, envelope in sections.items():
        records = envelope.get("records")
        count = len(records) if isinstance(records, list) else 0
        status = str(envelope.get("status") or "unknown")
        source = str(envelope.get("source") or "unknown")
        items.append(
            {
                "section": section,
                "source": envelope.get("source"),
                "dataset": envelope.get("dataset"),
                "ok": bool(envelope.get("ok")),
                "status": status,
                "records_count": count,
                "envelope": envelope,
            }
        )
        status_counts[status] = status_counts.get(status, 0) + 1
        bucket = source_counts.setdefault(source, {})
        bucket[status] = bucket.get(status, 0) + 1
    gap_list = [dict(g) for g in (gaps or [])]
    requested = len(items)
    ok_count = sum(1 for i in items if i["ok"])
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": utc_now(),
        "bundle_kind": "multi_source_raw_collection",
        "sections": items,
        "gaps": gap_list,
        "coverage": {
            "requested_sections": requested,
            "sections_ok": ok_count,
            "sections_failed": requested - ok_count,
            "partial_sections": status_counts.get("partial", 0),
            "status_counts": status_counts,
            "by_source": source_counts,
            "gaps_count": len(gap_list),
        },
        "limitations": [
            "这是本次实际请求返回的原始证据汇总，不是“全球/全赛季完整数据库”。",
            "任何 auth_required、blocked_or_forbidden、rate_limited、schema_changed 或未请求项均为真实缺口，不补零、不估算、不合成。",
            "跨平台球员/赛事 ID 未自动对齐，指标口径未自动统一；下游评估须先按 data-dictionary.md 建立映射与证据等级。",
            "公开网页与第三方数据源不等于足球管理机构官方数据；商业授权与使用条款由使用者自行确认。",
        ],
    }


def subset_envelope(
    envelope: dict[str, Any],
    *,
    dataset: str,
    records: list[dict[str, Any]],
    coverage: dict[str, Any],
    note: str,
) -> dict[str, Any]:
    """从已成功的真实信封派生筛选视图，保留原证据与限制。"""

    if not envelope.get("ok"):
        raise ValueError("只能从成功的信封派生筛选视图")
    view = dict(envelope)
    view["dataset"] = dataset
    view["records"] = records
    view["coverage"] = coverage
    view["notes"] = list(envelope.get("notes", [])) + [note]
    return view
