"""懂球帝真实数据连接器（公开网页 API，非官方 SDK）。

接口和字段来自 2026-12-20 的真实响应核对；第三方接口可能变更或受限。
连接器只声明实际取得的字段，不做跨源补值、不生成合成球员。
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any, Iterable

from .errors import SourceError
from .evidence import EvidenceRecorder, make_envelope
from .fetching import failure_envelope, fetch_json
from .http import HttpClient

SOURCE = "dongqiudi"
HEADERS = {
    "Referer": "https://www.dongqiudi.com/",
    "Accept": "application/json,text/plain,*/*",
}
MENU_URL = "https://sport-data.dongqiudi.com/soccer/biz/tab/data_menu"
# 榜单目录与单榜数据是两个不同接口：前者返回 ranking_types，后者返回具体球员行。
RANKING_CATALOG_URL = "https://sport-data.dongqiudi.com/soccer/biz/data/ranking/person"
RANK_URL = "https://sport-data.dongqiudi.com/soccer/biz/data/person_ranking"
IMPORTANT_URL = "https://www.dongqiudi.com/api/data/tab/new/important"
DETAIL_URL = "https://www.dongqiudi.com/api/data/detail/match/{match_id}"
OVERVIEW_URL = "https://www.dongqiudi.com/api/data/overview/match/{match_id}"
LINEUP_URL = "https://www.dongqiudi.com/sport-data/soccer/biz/dqd/v1/match/lineup/{match_id}"
STANDING_URL = "https://sport-data.dongqiudi.com/soccer/biz/data/standing"
SCHEDULE_URL = "https://sport-data.dongqiudi.com/soccer/biz/data/schedule"

_RANK_META = {
    "rank",
    "person_id",
    "person_name",
    "team_id",
    "team_name",
    "row_1",
    "row_2",
}
_META_FIELDS = _RANK_META | {
    "logo",
    "team_logo",
    "person_logo",
    "scheme",
    "url",
    "weex_info",
    "is_up",
    "is_new",
    "trend",
    "status",
    "type",
}


def _slug(value: Any) -> str:
    return str(value).strip().lower().replace(" ", "_")


class DongqiudiClient:
    def __init__(
        self, http: HttpClient | None = None, recorder: EvidenceRecorder | None = None
    ) -> None:
        self.http = http or HttpClient(default_headers=HEADERS)
        self.recorder = recorder

    # ------------------------------------------------------------------ 赛事目录
    def competitions(self) -> dict[str, Any]:
        dataset = "competitions"
        try:
            payload, evidence = fetch_json(
                self.http,
                self.recorder,
                source=SOURCE,
                dataset=dataset,
                url=MENU_URL,
                params={
                    "app": "dqd",
                    "lang": "zh-cn",
                    "platform": "ios",
                    "version": "853",
                },
                headers=HEADERS,
            )
            football = next(
                (
                    group
                    for group in payload.get("data", {}).get("list", [])
                    if group.get("title") == "足球"
                ),
                None,
            )
            if football is None:
                raise SourceError(
                    "schema_changed",
                    "赛事菜单中未找到“足球”分组。",
                    hint="懂球帝菜单结构可能已调整，请保存证据并更新解析器。",
                    context={"evidence": evidence},
                )
            records: list[dict[str, Any]] = []
            seen: set[str] = set()
            for comp in _walk_competitions(football.get("data", [])):
                season_id = comp.get("season_id")
                if season_id is None or str(season_id) in seen:
                    continue
                tabs = {
                    tab.get("title"): tab.get("url")
                    for tab in (comp.get("sub_tabs") or [])
                    if isinstance(tab, dict)
                }
                if not tabs.get("球员榜"):
                    continue
                seen.add(str(season_id))
                season = comp.get("season") or {}
                records.append(
                    {
                        "source": SOURCE,
                        "competition_id": comp.get("competition_id", comp.get("id")),
                        "season_id": str(season_id),
                        "name": comp.get("label") or comp.get("name"),
                        "season": season.get("title"),
                        "country_code": comp.get("country_code"),
                        "tabs": tabs,
                    }
                )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                coverage={"competitions": len(records), "country": "足球分组"},
                evidence=evidence,
                notes=["赛季与赛事名称来自返回的菜单；仅保留带球员榜的足球赛事。"],
            )
        except SourceError as exc:
            return failure_envelope(exc, source=SOURCE, dataset=dataset)

    # ------------------------------------------------------------------ 球员榜
    def ranking_types(self, season_id: str | None = None) -> dict[str, Any]:
        """读取某赛季的球员榜目录；不带 season_id 时接口通常返回空目录。"""

        dataset = f"ranking_types:{season_id or 'unspecified'}"
        try:
            payload, evidence = fetch_json(
                self.http,
                self.recorder,
                source=SOURCE,
                dataset=dataset,
                url=RANKING_CATALOG_URL,
                params={
                    "app": "dqd",
                    "version": "853",
                    "platform": "ios",
                    "type": "person",
                    "season_id": season_id,
                    "language": "zh-cn",
                    "app_type": "",
                },
                headers=HEADERS,
            )
            rows = _require_list(payload, "content", "data", evidence=evidence)
            records = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                records.append(
                    {
                        "source": SOURCE,
                        "type": str(row.get("type")),
                        "name": row.get("name"),
                        "url": row.get("url"),
                    }
                )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                coverage={"ranking_types": len(records)},
                evidence=evidence,
            )
        except SourceError as exc:
            return failure_envelope(exc, source=SOURCE, dataset=dataset)

    def _ranking(
        self, season_id: str, ranking_type: str, dataset: str
    ) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
        payload, evidence = fetch_json(
            self.http,
            self.recorder,
            source=SOURCE,
            dataset=dataset,
            url=RANK_URL,
            params={
                "app": "dqd",
                "version": "853",
                "platform": "ios",
                "type": ranking_type,
                "season_id": season_id,
            },
            headers=HEADERS,
        )
        rows = _require_list(payload, "content", "data", evidence=evidence)
        records: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            metrics: dict[str, float | int] = {}
            for key, value in row.items():
                if key in _META_FIELDS or key.startswith("row_"):
                    continue
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    metrics[f"{ranking_type}.{key}"] = value
            rank_value = row.get("rank")
            if isinstance(rank_value, str) and rank_value.strip().isdigit():
                rank_value = int(rank_value)
            records.append(
                {
                    "source": SOURCE,
                    "season_id": str(season_id),
                    "type": ranking_type,
                    "rank": rank_value,
                    "person_id": _as_id(row.get("person_id")),
                    "person_name": row.get("person_name"),
                    "team_id": _as_id(row.get("team_id")),
                    "team_name": row.get("team_name"),
                    "row_1": row.get("row_1"),
                    "row_2": row.get("row_2"),
                    "metrics": metrics,
                    "raw": row,
                }
            )
        return records, payload, evidence

    def player_stats(
        self,
        season_id: str,
        *,
        types: Iterable[str] | None = None,
        player: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """获取一个或多个真实球员榜单。

        types=None 仅取 goals、assists、rating 三个常用榜单；types=["all"]
        会先读取榜单目录再逐个获取。player 可按 person_id 或球员名子串过滤，
        过滤只减少返回行，不改变接口返回的排名或数值。
        """

        dataset = f"player_stats:{season_id}"
        try:
            evidence: list[dict[str, Any]] = []
            requested = list(types) if types else ["goals", "assists", "rating"]
            completed: list[str] = []
            failed: list[dict[str, Any]] = []
            if any(str(t).lower() == "all" for t in requested):
                catalog = self.ranking_types(str(season_id))
                if not catalog.get("ok"):
                    err = SourceError(
                        catalog.get("error", {}).get("code", "ranking_catalog_failed"),
                        catalog.get("error", {}).get("message", "无法读取球员榜目录"),
                        context={"upstream_error": catalog.get("error")},
                    )
                    raise err
                evidence.extend(catalog.get("evidence", []))
                requested = [r["type"] for r in catalog.get("records", []) if r.get("type")]
            players: dict[str, dict[str, Any]] = {}
            raw_rows: list[dict[str, Any]] = []
            for ranking_type in dict.fromkeys(requested):
                subtotal: list[dict[str, Any]] = []
                try:
                    rows, _payload, ev = self._ranking(
                        str(season_id), ranking_type, f"{dataset}:{ranking_type}"
                    )
                except SourceError as exc:
                    # 失败榜单不伪装成空榜，也不影响已成功取得的真实榜单。
                    failed.append(
                        {
                            "type": ranking_type,
                            "error": {
                                "code": exc.code,
                                "message": exc.message,
                                "hint": exc.hint,
                            },
                        }
                    )
                    evidence.extend(exc.context.get("evidence", []))
                    exc.context.pop("evidence", None)
                    continue
                evidence.extend(ev)
                completed.append(ranking_type)
                before = len(rows)
                if player:
                    needle = str(player).strip().casefold()
                    rows = [
                        r
                        for r in rows
                        if str(r.get("person_id", "")).casefold() == needle
                        or needle in str(r.get("person_name") or "").casefold()
                    ]
                subtotal = rows
                raw_rows.extend(rows)
                for row in rows:
                    pid = str(row.get("person_id") or "")
                    if not pid:
                        continue
                    entry = players.setdefault(
                        pid,
                        {
                            "source": SOURCE,
                            "season_id": str(season_id),
                            "person_id": pid,
                            "person_name": row.get("person_name"),
                            "team_id": row.get("team_id"),
                            "team_name": row.get("team_name"),
                            "metrics": {},
                            "rankings": {},
                        },
                    )
                    entry["metrics"].update(row.get("metrics", {}))
                    entry["rankings"][ranking_type] = {
                        "rank": row.get("rank"),
                        "row_1": row.get("row_1"),
                        "row_2": row.get("row_2"),
                    }
                    if row.get("team_name"):
                        entry["team_name"] = row.get("team_name")
            merged = sorted(
                players.values(),
                key=lambda p: (
                    _rank_sort_key(
                        p["rankings"].get(completed[0], {}).get("rank")
                        if completed
                        else None
                    ),
                    str(p.get("person_id")),
                ),
            )
            if limit is not None:
                if limit < 0:
                    raise ValueError("limit 不能为负数")
                merged_for_output = merged[:limit]
            else:
                merged_for_output = merged
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                status="ok" if completed and not failed else ("partial" if completed else "error"),
                ok=bool(completed),
                records=merged_for_output,
                data={"rows": raw_rows},
                coverage={
                    "season_id": str(season_id),
                    "requested_types": list(dict.fromkeys(requested)),
                    "completed_types": completed,
                    "failed_types": [f["type"] for f in failed],
                    "matched_players": len(merged),
                    "returned_players": len(merged_for_output),
                    "player_filter": player,
                    "limit": limit,
                },
                evidence=evidence,
                error={"failed_rankings": failed} if failed else None,
                notes=[
                    "榜单通常只含靠前球员，不等于全联赛所有球员。",
                    "不同榜单的指标挂在 metrics 的 '<榜单>.<原始字段>' 键下；缺失榜单不补零。",
                    "球员榜仅覆盖有统计项入选的球员，不应解读为完整出场/伤停/体质数据。",
                ],
            )
        except SourceError as exc:
            return failure_envelope(exc, source=SOURCE, dataset=dataset)
        except ValueError as exc:
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                ok=False,
                status="error",
                error={"code": "invalid_argument", "message": str(exc)},
            )

    # ------------------------------------------------------------------ 当日赛程
    def matches(self, date: str) -> dict[str, Any]:
        dataset = f"matches:{date}"
        try:
            date_type.fromisoformat(date)
            payload, evidence = fetch_json(
                self.http,
                self.recorder,
                source=SOURCE,
                dataset=dataset,
                url=IMPORTANT_URL,
                params={
                    "start": f"{date} 00:00:00",
                    "init": "1",
                    "platform": "www",
                    "version": "576",
                },
                headers=HEADERS,
            )
            rows = payload.get("list")
            if not isinstance(rows, list):
                raise SourceError(
                    "schema_changed",
                    "重要赛事响应缺少 list 数组。",
                    context={"evidence": evidence},
                )
            records = [
                {
                    **row,
                    "source": SOURCE,
                    "sport": row.get("cmp_type") or row.get("match_type"),
                }
                for row in rows
                if isinstance(row, dict) and row.get("cmp_type") == "soccer"
            ]
            # API 的 start 是宽窗口起点；只返回 date_utc 落在该 UTC 日期且为足球的行。
            records = [
                r for r in records if str(r.get("date_utc", "")).startswith(date)
            ]
            records.sort(
                key=lambda r: (str(r.get("date_utc") or ""), str(r.get("time_utc") or ""))
            )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                coverage={
                    "soccer_rows": len(records),
                    "filter": "cmp_type == 'soccer' 且 date_utc 的 UTC 日期匹配",
                    "raw_rows": len(rows),
                },
                evidence=evidence,
                notes=[
                    "只收录“重要赛事”接口返回的比赛，不是全球全部赛程。",
                    "date_utc/time_utc/start_play 保留接口原值；筛选按 UTC 日期。",
                ],
            )
        except (ValueError, SourceError) as exc:
            if isinstance(exc, SourceError):
                return failure_envelope(exc, source=SOURCE, dataset=dataset)
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                ok=False,
                status="error",
                error={
                    "code": "invalid_argument",
                    "message": f"日期必须是 YYYY-MM-DD：{exc}",
                },
            )

    # ------------------------------------------------------------------ 积分榜/赛程
    def standings(self, season_id: str) -> dict[str, Any]:
        dataset = f"standings:{season_id}"
        try:
            payload, evidence = fetch_json(
                self.http,
                self.recorder,
                source=SOURCE,
                dataset=dataset,
                url=STANDING_URL,
                params={
                    "season_id": season_id,
                    "app": "dqd",
                    "version": "853",
                    "platform": "ios",
                    "language": "zh-cn",
                    "app_type": "",
                },
                headers=HEADERS,
            )
            content = payload.get("content") or {}
            rounds = content.get("rounds") or []
            records: list[dict[str, Any]] = []
            for group in rounds:
                round_info = group.get("name") if isinstance(group, dict) else None
                nested = (group.get("content") or {}).get("data") if isinstance(group, dict) else []
                for row in nested or []:
                    if isinstance(row, dict):
                        records.append(
                            {"source": SOURCE, "season_id": str(season_id), "group": round_info, **row}
                        )
            if not records and not isinstance(rounds, list):
                raise SourceError("schema_changed", "积分榜响应缺少 content.rounds。", context={"evidence": evidence})
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                data={"season_id": str(season_id), "rules": content.get("description")},
                coverage={
                    "season_id": str(season_id),
                    "rows": len(records),
                    "round_groups": len(rounds),
                },
                evidence=evidence,
                notes=["仅返回接口给出的积分榜字段；不同赛事的分组/阶段含义不同。"],
            )
        except SourceError as exc:
            return failure_envelope(exc, source=SOURCE, dataset=dataset)

    def schedule(self, season_id: str) -> dict[str, Any]:
        dataset = f"schedule:{season_id}"
        try:
            payload, evidence = fetch_json(
                self.http,
                self.recorder,
                source=SOURCE,
                dataset=dataset,
                url=SCHEDULE_URL,
                params={
                    "season_id": season_id,
                    "app": "dqd",
                    "version": "853",
                    "platform": "ios",
                    "language": "zh-cn",
                    "app_type": "",
                    "round_all": "1",
                },
                headers=HEADERS,
            )
            content = payload.get("content") or {}
            rounds = content.get("matches") or []
            records: list[dict[str, Any]] = []
            for group in rounds:
                if not isinstance(group, dict):
                    continue
                round_name = group.get("name")
                for row in group.get("data") or []:
                    if isinstance(row, dict):
                        records.append(
                            {"source": SOURCE, "season_id": str(season_id), "round_name": round_name, **row}
                        )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                data={"season_id": str(season_id)},
                coverage={
                    "season_id": str(season_id),
                    "matches": len(records),
                    "round_groups": len(rounds),
                },
                evidence=evidence,
                notes=["保留接口原始时间字符串与状态；未开赛比分字段为空是源数据事实。"],
            )
        except SourceError as exc:
            return failure_envelope(exc, source=SOURCE, dataset=dataset)

    # ------------------------------------------------------------------ 单场详情
    def match(self, match_id: str) -> dict[str, Any]:
        dataset = f"match:{match_id}"
        evidence: list[dict[str, Any]] = []
        try:
            if not str(match_id).isdigit():
                raise SourceError("invalid_argument", "match_id 必须是数字。")
            detail, ev = fetch_json(
                self.http,
                self.recorder,
                source=SOURCE,
                dataset=dataset + ":detail",
                url=DETAIL_URL.format(match_id=match_id),
                params={"platform": "iphone", "version": "862"},
                headers=HEADERS,
            )
            evidence.extend(ev)
            overview, ev = fetch_json(
                self.http,
                self.recorder,
                source=SOURCE,
                dataset=dataset + ":overview",
                url=OVERVIEW_URL.format(match_id=match_id),
                headers=HEADERS,
            )
            evidence.extend(ev)
            lineup, ev = fetch_json(
                self.http,
                self.recorder,
                source=SOURCE,
                dataset=dataset + ":lineup",
                url=LINEUP_URL.format(match_id=match_id),
                params={"app": "dqd", "lang": "zh-cn"},
                headers=HEADERS,
            )
            evidence.extend(ev)
            extracted = _extract_match(detail, overview, lineup, str(match_id))
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=extracted["players"],
                data=extracted,
                coverage=extracted["coverage"],
                evidence=evidence,
                notes=extracted["notes"],
            )
        except SourceError as exc:
            evidence.extend(exc.context.get("evidence", []))
            exc.context.pop("evidence", None)
            out = failure_envelope(exc, source=SOURCE, dataset=dataset)
            out["evidence"] = evidence
            return out


# ---------------------------------------------------------------------- 解析助手
def _walk_competitions(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        if "sub_tabs" in value or "season_id" in value:
            yield value
        for child in value.values():
            if isinstance(child, (dict, list)):
                yield from _walk_competitions(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_competitions(child)


def _require_list(
    payload: Any, *keys: str, evidence: list[dict[str, Any]]
) -> list[Any]:
    """从若干候选顶层字段中取出数组。

    懂球帝不同接口/版本可能用 ``content`` 直接在顶层返回数组，也可能使用
    ``data``、或 ``content.data`` / ``data.list`` 包裹。这里只接受数组形式，
    不把对象、字符串或其他字段猜成列表，避免把异常响应当成空数据。
    """

    if isinstance(payload, dict):
        for key in keys:
            if key not in payload:
                continue
            value = payload[key]
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                for nested_key in ("data", "list", "items", "content"):
                    nested = value.get(nested_key)
                    if isinstance(nested, list):
                        return nested
    raise SourceError(
        "schema_changed",
        f"响应缺少可识别的数组字段（候选：{' / '.join(keys)}）。",
        hint="接口结构可能已变更；请保留证据快照并更新解析器。",
        context={"evidence": evidence},
    )


def _as_id(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    return text or None


def _rank_sort_key(rank: Any) -> tuple[int, float]:
    try:
        return (0, float(rank))
    except (TypeError, ValueError):
        return (1, float("inf"))


def _extract_match(
    detail: Any, overview: Any, lineup: Any, match_id: str
) -> dict[str, Any]:
    summary = detail.get("matchSample", {}) if isinstance(detail, dict) else {}
    players: list[dict[str, Any]] = []
    absences: list[dict[str, Any]] = []
    formations: dict[str, Any] = {}
    if isinstance(lineup, dict):
        persons = lineup.get("persons") or {}
        for side in ("team_A", "team_B"):
            team = persons.get(side) or {}
            if isinstance(team, dict):
                formations[side] = {
                    "team_id": team.get("team_id"),
                    "team_name": team.get("team_name"),
                    "formation": team.get("formation"),
                    "coach": team.get("coach"),
                }
                for role in ("lineups", "sub"):
                    for player in team.get(role) or []:
                        if not isinstance(player, dict):
                            continue
                        stats = player.get("statistics") or {}
                        stat_values: dict[str, Any] = {}
                        details = stats.get("details") or []
                        if isinstance(details, list):
                            for group in details:
                                if not isinstance(group, dict):
                                    continue
                                group_name = group.get("name") or group.get("title")
                                for item in group.get("details") or group.get("data") or []:
                                    if isinstance(item, dict):
                                        key = str(item.get("name") or item.get("title") or "")
                                        if key:
                                            stat_values[f"{group_name}.{key}" if group_name else key] = item.get("value", item.get("value_text"))
                        players.append(
                            {
                                "source": SOURCE,
                                "match_id": match_id,
                                "side": side,
                                "squad_role": role,
                                "team_id": team.get("team_id"),
                                "team_name": team.get("team_name"),
                                "person_id": _as_id(player.get("person_id")),
                                "person_name": player.get("person") or player.get("name"),
                                "shirtnumber": player.get("shirtnumber"),
                                "position": player.get("position"),
                                "formation_place": player.get("formation_place"),
                                "rate": player.get("rate"),
                                "is_mvp": player.get("is_mvp"),
                                "captain": player.get("captain"),
                                "nationality_name": player.get("nationality_name"),
                                "has_heatmaps": player.get("has_heatmaps"),
                                "summaries": stats.get("summaries") or [],
                                "detailed_statistics": stat_values,
                                "raw": player,
                            }
                        )
        sideline = lineup.get("sideline") or {}
        for side in ("team_A", "team_B"):
            side_data = sideline.get(side) or []
            if isinstance(side_data, dict):
                side_data = side_data.get("data") or []
            for item in side_data:
                if isinstance(item, dict):
                    absences.append({"side": side, "source": SOURCE, **item})
    overview_events = overview.get("events") if isinstance(overview, dict) else None
    overview_statistics = overview.get("statistics") if isinstance(overview, dict) else None
    return {
        "source": SOURCE,
        "match_id": match_id,
        "match": summary,
        "players": players,
        "absences": absences,
        "formations": formations,
        "overview": {
            "status": overview.get("status") if isinstance(overview, dict) else None,
            "match_status": overview.get("match_status") if isinstance(overview, dict) else None,
            "events": overview_events,
            "statistics": overview_statistics,
        },
        "coverage": {
            "match_id": match_id,
            "players": len(players),
            "absences": len(absences),
            "has_overview_statistics": bool(overview_statistics),
            "has_events": bool(overview_events),
        },
        "notes": [
            "position_x/position_y 为阵容/阵型站位，不是追踪热区坐标。",
            "forecasts 是预测阵容，未混入实际出场球员。",
            "overview.events/statistics 保留接口原始结构；未推算缺失指标。",
        ],
    }
