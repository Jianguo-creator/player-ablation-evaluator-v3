#!/usr/bin/env python3
"""四源实时数据联调（v3.1.2）。

只调用真实上游并保存实际响应，不携带样例、不补零、不估算。脚本把结果区分为：

* pass    ：拿到了可解析的真实上游数据；
* gap     ：上游明确未授权或受限（Wyscout auth_required、Sofascore 403/429 等）；
* fail    ：开放源预期可用却失败，或出现 schema_changed / 网络错误等，需要排查；
* skipped ：因前置数据不足而未能发起该检查。

退出码 0 表示没有 fail；外部授权的 gap 不等同于代码失败，但会写入 gaps 与报告。
默认把原始快照和 summary.json 写到 validation/evidence/live-check/（已被 .gitignore 忽略）。

用法（在项目根目录）：
    python validation/live_data_check.py --season-id 27502 --match-date 2026-12-20
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sources.dongqiudi import DongqiudiClient  # noqa: E402
from sources.evidence import EvidenceRecorder, SCHEMA_VERSION, write_json  # noqa: E402
from sources.http import HttpClient  # noqa: E402
from sources.sofascore import SofascoreClient  # noqa: E402
from sources.wyscout import WyscoutClient  # noqa: E402
from sources.zhibo8 import Zhibo8Client  # noqa: E402


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _evidence_summary(envelope: dict[str, Any]) -> list[dict[str, Any]]:
    """只提取可公开的证据元数据；不复制请求头，也不回显环境变量。"""

    out: list[dict[str, Any]] = []
    for entry in envelope.get("evidence", []) or []:
        if not isinstance(entry, dict):
            continue
        out.append(
            {
                "http_status": entry.get("http_status"),
                "bytes": entry.get("bytes"),
                "sha256": entry.get("sha256"),
                "snapshot_file": entry.get("snapshot_file"),
                "fetched_at_utc": entry.get("fetched_at_utc"),
            }
        )
    return out


def _classify(envelope: dict[str, Any], expectation: str) -> str:
    if envelope.get("ok") is True:
        return "pass"
    status = str(envelope.get("status") or "")
    error = envelope.get("error") if isinstance(envelope.get("error"), dict) else {}
    code = str(error.get("code") or "")
    if expectation == "licensed" and (
        status in {"auth_required", "unauthorized", "auth_failed"}
        or code in {"missing_credentials", "authorization_required"}
    ):
        return "gap"
    if expectation == "restricted" and (
        status in {"blocked_or_forbidden", "rate_limited", "auth_required"}
        or code in {"blocked_or_forbidden", "rate_limited"}
    ):
        return "gap"
    return "fail"


def _check(
    name: str,
    source: str,
    envelope: dict[str, Any],
    *,
    expectation: str,
    records: int | None = None,
) -> dict[str, Any]:
    raw_records = envelope.get("records")
    if records is None and isinstance(raw_records, list):
        records = len(raw_records)
    error = envelope.get("error") if isinstance(envelope.get("error"), dict) else {}
    return {
        "name": name,
        "source": source,
        "dataset": envelope.get("dataset"),
        "outcome": _classify(envelope, expectation),
        "upstream_status": envelope.get("status"),
        "data_received": bool(envelope.get("ok")),
        "records_count": records,
        "coverage": envelope.get("coverage") or {},
        "error_code": error.get("code"),
        "error_message": str(error.get("message") or "")[:500] or None,
        "notes": envelope.get("notes") or [],
        "limitations": envelope.get("limitations") or [],
        "evidence": _evidence_summary(envelope),
        "_envelope": envelope,
    }


def _skipped(name: str, source: str, reason: str) -> dict[str, Any]:
    return {
        "name": name,
        "source": source,
        "dataset": None,
        "outcome": "skipped",
        "upstream_status": "skipped",
        "data_received": False,
        "records_count": None,
        "coverage": {},
        "error_code": "not_attempted",
        "error_message": reason,
        "notes": [],
        "limitations": [],
        "evidence": [],
        "_envelope": None,
    }


def run_check(args: argparse.Namespace) -> dict[str, Any]:
    started_at = utc_now()
    out_dir = Path(args.out_dir).expanduser().resolve()
    snapshot_dir = out_dir / "snapshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    recorder = EvidenceRecorder(snapshot_dir)
    checks: list[dict[str, Any]] = []

    # ------------------------------------------------------------ 懂球帝
    dqd = DongqiudiClient(HttpClient(timeout=float(args.timeout)), recorder)
    env = dqd.competitions()
    checks.append(_check("dongqiudi.competitions", "dongqiudi", env, expectation="open"))

    catalog = dqd.ranking_types(args.season_id)
    checks.append(_check("dongqiudi.ranking_types", "dongqiudi", catalog, expectation="open"))
    catalog_types = [
        str(r.get("type")) for r in (catalog.get("records") or []) if isinstance(r, dict) and r.get("type")
    ]

    stats = dqd.player_stats(args.season_id, types=["all"])
    check = _check("dongqiudi.player_stats_all", "dongqiudi", stats, expectation="open")
    if catalog_types:
        cov = stats.get("coverage") or {}
        completed = set(cov.get("completed_types") or [])
        missing = [t for t in catalog_types if t not in completed]
        failed = list(cov.get("failed_types") or [])
        check["catalog_completeness"] = {
            "catalog_types": len(catalog_types),
            "completed_types": len(completed),
            "missing_from_completed": missing,
            "upstream_failed_types": failed,
            "complete": stats.get("ok") is True and not missing and not failed,
        }
    checks.append(check)

    for name, env in (
        ("dongqiudi.standings", dqd.standings(args.season_id)),
        ("dongqiudi.schedule", dqd.schedule(args.season_id)),
        ("dongqiudi.matches", dqd.matches(args.match_date)),
    ):
        checks.append(_check(name, "dongqiudi", env, expectation="open"))

    matches_env = checks[-1]["_envelope"] or {}
    match_id = None
    for row in matches_env.get("records") or []:
        if isinstance(row, dict) and row.get("match_id"):
            match_id = str(row["match_id"])
            break
    if match_id:
        env = dqd.match(match_id)
        checks.append(_check(f"dongqiudi.match:{match_id}", "dongqiudi", env, expectation="open"))
    else:
        checks.append(
            _skipped("dongqiudi.match", "dongqiudi", "matches 未返回可用 match_id，未猜测一个 ID 请求详情。")
        )

    # ------------------------------------------------------------ 直播吧
    zb = Zhibo8Client(HttpClient(timeout=float(args.timeout)), recorder)
    env = zb.schedule()
    checks.append(_check("zhibo8.schedule", "zhibo8", env, expectation="open"))
    news = zb.news(limit=args.zb_news_limit)
    checks.append(_check("zhibo8.news", "zhibo8", news, expectation="open"))

    candidate_urls: list[str] = []
    for row in news.get("records") or []:
        if isinstance(row, dict) and isinstance(row.get("url"), str) and row["url"] not in candidate_urls:
            candidate_urls.append(row["url"])
    if not candidate_urls:
        checks.append(
            _skipped("zhibo8.article", "zhibo8", "news 未返回可用链接，未编造文章 URL。")
        )
    else:
        for index, url in enumerate(candidate_urls[:3], start=1):
            env = zb.article(url)
            paragraphs = int((env.get("coverage") or {}).get("paragraphs") or 0)
            check = _check(
                f"zhibo8.article[{index}]",
                "zhibo8",
                env,
                expectation="open",
                records=paragraphs,
            )
            checks.append(check)
            if env.get("ok"):
                break

    # ------------------------------------------------------------ Wyscout（授权源）
    wyscout = WyscoutClient(HttpClient(timeout=float(args.timeout)), recorder)
    env = wyscout.search("Erling Haaland", obj_type="player")
    checks.append(
        _check(
            "wyscout.search",
            "wyscout",
            env,
            expectation="licensed",
        )
    )

    # ------------------------------------------------------------ Sofascore（受限第三方网页 API）
    sofascore = SofascoreClient(HttpClient(timeout=float(args.timeout)), recorder)
    env = sofascore.search("Erling Haaland", limit=5)
    checks.append(
        _check(
            "sofascore.search",
            "sofascore",
            env,
            expectation="restricted",
        )
    )

    summary_checks: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    for item in checks:
        public = {k: v for k, v in item.items() if k != "_envelope"}
        summary_checks.append(public)
        if item["outcome"] in {"gap", "fail", "skipped"}:
            gaps.append(
                {
                    "name": item["name"],
                    "outcome": item["outcome"],
                    "upstream_status": item["upstream_status"],
                    "error_code": item["error_code"],
                    "message": item["error_message"],
                }
            )

    by_outcome: dict[str, int] = {}
    for item in summary_checks:
        by_outcome[item["outcome"]] = by_outcome.get(item["outcome"], 0) + 1

    summary = {
        "schema_version": SCHEMA_VERSION,
        "report_kind": "live_data_source_check",
        "started_at_utc": started_at,
        "finished_at_utc": utc_now(),
        "inputs": {
            "season_id": args.season_id,
            "match_date": args.match_date,
            "zb_news_limit": args.zb_news_limit,
        },
        "counts": {
            "checks": len(summary_checks),
            **by_outcome,
            "network_responses_recorded": len(recorder.entries),
        },
        "ok": by_outcome.get("fail", 0) == 0,
        "checks": summary_checks,
        "gaps": gaps,
        "limitations": [
            "这只是一次时点联调，不代表全历史、全联赛、全指标覆盖。",
            "懂球帝、直播吧、Sofascore 是第三方公开网页/接口，不是足球管理机构官方数据；Wyscout 数据必须由合法授权账号取得。",
            "原始证据快照仅在 --out-dir/snapshots 下；本摘要不包含授权头、Cookie 或环境变量。",
            "Wyscout auth_required 表示未发起请求；Sofascore 403/429 表示本次被拒绝，两者都没有用合成数据补齐。",
        ],
    }
    return {"summary": summary, "out_dir": out_dir, "summary_path": out_dir / "summary.json"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="player-ablation-evaluator v3.1.2 四源实时数据联调")
    parser.add_argument("--season-id", default="27502", help="懂球帝赛季 ID（默认 27502；以 competitions 列表为准）")
    parser.add_argument(
        "--match-date",
        default=datetime.now(timezone.utc).date().isoformat(),
        help="懂球帝比赛列表日期 YYYY-MM-DD（按接口 date_utc 的 UTC 日期；默认今天 UTC）",
    )
    parser.add_argument("--zb-news-limit", type=int, default=5, help="直播吧资讯列表条数（1-500）")
    parser.add_argument("--timeout", type=float, default=30.0, help="单请求超时秒数")
    parser.add_argument(
        "--out-dir",
        default=str(ROOT / "validation" / "evidence" / "live-check"),
        help="summary.json 与 snapshots 输出目录（默认 validation/evidence/live-check）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    result = run_check(args)
    summary = result["summary"]
    write_json(result["summary_path"], summary)

    counts = summary["counts"]
    print(
        "四源实时联调：共 {checks} 项；通过 {pass_n}，缺口 {gap_n}，失败 {fail_n}，跳过 {skip_n}；保存真实响应 {net} 条。".format(
            checks=counts["checks"],
            pass_n=counts.get("pass", 0),
            gap_n=counts.get("gap", 0),
            fail_n=counts.get("fail", 0),
            skip_n=counts.get("skipped", 0),
            net=counts.get("network_responses_recorded", 0),
        )
    )
    for item in summary["checks"]:
        count = item.get("records_count")
        print(
            f"[{item['outcome']:<7}] {item['name']}  upstream={item['upstream_status']}  records={count}"
            + (f"  error={item['error_code']}" if item.get("error_code") else "")
        )
    if summary["gaps"]:
        print("缺口/失败（均保留在 summary.json，不用样例补位）：")
        for gap in summary["gaps"]:
            print(f"  - {gap['name']}: {gap['outcome']} / {gap['upstream_status']} / {gap['error_code']}")
    print(f"摘要：{result['summary_path']}")
    print(f"原始响应：{Path(args.out_dir).expanduser().resolve() / 'snapshots'}")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
