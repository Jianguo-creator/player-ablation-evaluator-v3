"""Sofascore 公开网页 API 连接器（只读、低频率、不绕过反爬）。

Sofascore 是第三方商业数据平台，并非国际足联/各国足协的官方统计接口。
默认访问其网站前端使用的 https://www.sofascore.com/api/v1 。本模块：
  * 不伪造 Cookie/令牌，不自动求解验证码，不伪装 TLS 指纹，不切换代理绕过封锁；
  * 仅发送普通 GET，403/429 等原样记录为失败信封，不返回任何合成数据；
  * 允许通过环境变量 SOFASCORE_BASE_URL 指向用户已获授权、结构兼容的网关。

当前网络环境可能被 Cloudflare 拦截（HTTP 403），此时失败信封即为诚实结果。
由于本环境无法取得成功响应校验字段，statistics/heatmap 等保留原始结构并明确
标注“结构需以真实成功响应确认”，不擅自解释坐标或统计单位。
"""

from __future__ import annotations

import os
import re
import urllib.parse
from typing import Any

from .errors import SourceError
from .evidence import EvidenceRecorder, make_envelope
from .fetching import failure_envelope, fetch_json
from .http import HttpClient

SOURCE = "sofascore"
DEFAULT_BASE_URL = "https://www.sofascore.com/api/v1"
DEFAULT_HEADERS = {
    "Accept": "application/json",
    "Referer": "https://www.sofascore.com/",
}
_ID_RE = re.compile(r"^[1-9][0-9]{0,15}$")
_STAT_TYPES = ("overall", "attack", "defence", "passing", "goalkeeping", "possession", "other")


def _validate_base_url(raw: str) -> str:
    value = raw.strip().rstrip("/")
    parts = urllib.parse.urlsplit(value)
    is_local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
    if parts.scheme != "https" and not (parts.scheme == "http" and is_local):
        raise ValueError("Sofascore base URL 必须是 https（本机测试除外）")
    if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("Sofascore base URL 不能包含凭证、查询串或片段")
    return value


def _id(value: Any, label: str) -> str:
    text = str(value).strip()
    if not _ID_RE.fullmatch(text):
        raise SourceError("invalid_argument", f"{label} 必须是正整数字符串。")
    return text


class SofascoreClient:
    """Sofascore 网页 API 只读客户端。

    可通过 http 注入离线测试替身；SOFASCORE_BASE_URL 仅覆盖基址。
    失败时返回 ok=False 的统一信封，error.code 区分 blocked_or_forbidden、
    rate_limited、schema_changed 等；不抛出未处理的网络异常。
    """

    def __init__(
        self,
        http: HttpClient | None = None,
        recorder: EvidenceRecorder | None = None,
        *,
        base_url: str | None = None,
    ) -> None:
        self.http = http or HttpClient(default_headers=DEFAULT_HEADERS)
        self.recorder = recorder
        self.base_url = _validate_base_url(
            base_url or os.environ.get("SOFASCORE_BASE_URL") or DEFAULT_BASE_URL
        )

    def _get(
        self, dataset: str, path: str, params: dict[str, Any] | None = None
    ) -> tuple[Any, list[dict[str, Any]]]:
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        payload, evidence = fetch_json(
            self.http,
            self.recorder,
            source=SOURCE,
            dataset=dataset,
            url=self.base_url + path,
            params=clean or None,
            headers=DEFAULT_HEADERS,
        )
        if isinstance(payload, dict) and set(payload) == {"error"}:
            error = payload.get("error")
            code = error.get("code") if isinstance(error, dict) else None
            message = error.get("message") if isinstance(error, dict) else str(error)
            raise SourceError(
                "upstream_error",
                f"Sofascore 返回错误对象（code={code}）：{message}",
                hint="这通常是上游拒绝或资源不存在；保留证据，不把错误对象当数据。",
                context={"evidence": evidence},
            )
        return payload, evidence

    @staticmethod
    def _blocked_limitations() -> list[str]:
        return [
            "Sofascore 是第三方商业数据平台，不是足球管理机构官方统计接口。",
            "访问受官网可用性、地域与反爬策略影响；被拒绝时不绕过、不伪造数据。",
            "返回字段口径与坐标语义以当次原始响应为准，未经确认不得直接当标准指标使用。",
        ]

    def _failure(self, exc: SourceError, dataset: str) -> dict[str, Any]:
        envelope = failure_envelope(exc, source=SOURCE, dataset=dataset)
        envelope["limitations"] = self._blocked_limitations()
        return envelope

    def search(self, query: str, *, limit: int = 20) -> dict[str, Any]:
        dataset = f"search:{query}"
        try:
            text = str(query).strip()
            if not text or len(text) > 100:
                raise SourceError("invalid_argument", "query 长度必须在 1 到 100 之间。")
            if not 1 <= int(limit) <= 100:
                raise SourceError("invalid_argument", "limit 必须在 1 到 100 之间。")
            payload, evidence = self._get(dataset, "/search/all", {"q": text, "page": 0})
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise SourceError(
                    "schema_changed",
                    "Sofascore /search/all 响应缺少 results 列表。",
                    context={"evidence": evidence},
                )
            records: list[dict[str, Any]] = []
            for item in payload["results"]:
                if not isinstance(item, dict):
                    raise SourceError(
                        "schema_changed",
                        "Sofascore 搜索结果列表含非对象元素。",
                        context={"evidence": evidence},
                    )
                entity = item.get("entity") if isinstance(item.get("entity"), dict) else {}
                team = entity.get("team") if isinstance(entity.get("team"), dict) else {}
                country = entity.get("country") if isinstance(entity.get("country"), dict) else {}
                entity_id = entity.get("id")
                records.append(
                    {
                        "source": SOURCE,
                        "result_type": item.get("type"),
                        "entity_id": str(entity_id) if entity_id is not None else None,
                        "name": entity.get("name"),
                        "team_id": str(team.get("id")) if team.get("id") is not None else None,
                        "team_name": team.get("name"),
                        "country": country.get("name") or entity.get("country"),
                        "position": entity.get("position"),
                        "entity": entity,
                    }
                )
            selected = records[: int(limit)]
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=selected,
                coverage={
                    "query": text,
                    "api_results": len(records),
                    "returned": len(selected),
                    "limit": int(limit),
                    "page": 0,
                },
                evidence=evidence,
                notes=["records 为搜索结果的规范化索引，原始实体保存在每条记录的 entity 字段。"],
                limitations=self._blocked_limitations()
                + ["limit 只截取本次 API 返回的前 N 条，不等同于全站搜索结果总数。"],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def player(self, player_id: str) -> dict[str, Any]:
        dataset = f"player:{player_id}"
        try:
            pid = _id(player_id, "player_id")
            payload, evidence = self._get(dataset, f"/player/{pid}")
            if isinstance(payload, dict) and isinstance(payload.get("player"), dict):
                profile = payload["player"]
            elif isinstance(payload, dict) and payload.get("id") is not None and payload.get("name"):
                profile = payload
            else:
                raise SourceError(
                    "schema_changed",
                    "Sofascore 球员响应既不是预期 player 包装，也不是含 id/name 的球员对象。",
                    context={"evidence": evidence},
                )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=[],
                data={"player": profile, "raw": payload},
                coverage={"requested_player_id": pid},
                evidence=evidence,
                notes=["档案字段保留原始值（如 height 的单位、preferredFoot 的取值以响应为准）。"],
                limitations=self._blocked_limitations(),
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def player_stats(
        self,
        player_id: str,
        tournament_id: str,
        season_id: str,
        *,
        stat_type: str = "overall",
    ) -> dict[str, Any]:
        dataset = f"player_stats:{player_id}:{tournament_id}:{season_id}:{stat_type}"
        try:
            pid = _id(player_id, "player_id")
            tid = _id(tournament_id, "tournament_id")
            sid = _id(season_id, "season_id")
            kind = str(stat_type).strip().lower()
            if kind not in _STAT_TYPES:
                raise SourceError(
                    "invalid_argument", "stat_type 必须是 " + "/".join(_STAT_TYPES) + "。"
                )
            payload, evidence = self._get(
                dataset,
                f"/player/{pid}/unique-tournament/{tid}/season/{sid}/statistics/{kind}",
            )
            if not isinstance(payload, dict) or "statistics" not in payload:
                raise SourceError(
                    "schema_changed",
                    "Sofascore 球员统计响应缺少 statistics 字段。",
                    context={"evidence": evidence},
                )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=[],
                data={
                    "statistics": payload["statistics"],
                    "raw": payload,
                    "request": {
                        "player_id": pid,
                        "tournament_id": tid,
                        "season_id": sid,
                        "stat_type": kind,
                    },
                },
                coverage={
                    "player_id": pid,
                    "tournament_id": tid,
                    "season_id": sid,
                    "stat_type": kind,
                },
                evidence=evidence,
                notes=["统计对象原样保留；字段如 expectedGoals、goals、minutesPlayed 等不做重命名。"],
                limitations=self._blocked_limitations()
                + ["统计仅属于请求的指定赛事/赛季，不自动推断其他赛事或所有赛季汇总。"],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def player_events(self, player_id: str, *, page: int = 0) -> dict[str, Any]:
        dataset = f"player_events:{player_id}:{page}"
        try:
            pid = _id(player_id, "player_id")
            if not 0 <= int(page) <= 100:
                raise SourceError("invalid_argument", "page 必须在 0 到 100 之间。")
            payload, evidence = self._get(
                dataset, f"/player/{pid}/events/last/{int(page)}"
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
                raise SourceError(
                    "schema_changed",
                    "Sofascore 球员比赛事件响应缺少 events 列表。",
                    context={"evidence": evidence},
                )
            records = [r for r in payload["events"] if isinstance(r, dict)]
            if len(records) != len(payload["events"]):
                raise SourceError(
                    "schema_changed",
                    "Sofascore 球员比赛列表含非对象元素。",
                    context={"evidence": evidence},
                )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                coverage={"player_id": pid, "page": int(page), "returned": len(records)},
                evidence=evidence,
                notes=["官方网页端点 events/last 的原始条目；单场详细事件需按比赛另行请求。"],
                limitations=self._blocked_limitations()
                + ["page=0 为最近一页（按端点语义）；是否还有下一页以实际返回为准。"],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def player_transfers(self, player_id: str) -> dict[str, Any]:
        dataset = f"player_transfers:{player_id}"
        try:
            pid = _id(player_id, "player_id")
            payload, evidence = self._get(dataset, f"/player/{pid}/transfer-history")
            if not isinstance(payload, dict):
                raise SourceError(
                    "schema_changed",
                    "Sofascore 转会历史响应不是对象。",
                    context={"evidence": evidence},
                )
            raw_records: Any = None
            for key in ("transferHistory", "transfers", "history"):
                if isinstance(payload.get(key), list):
                    raw_records = payload[key]
                    break
            records = [r for r in raw_records if isinstance(r, dict)] if isinstance(raw_records, list) else []
            notes = ["转会记录保留原始字段；data.raw 保留完整响应。"]
            limitations = self._blocked_limitations()
            if not isinstance(raw_records, list):
                limitations = limitations + [
                    "本次成功响应未识别到 transferHistory/transfers/history 列表，未猜测其结构；请直接查看 data.raw。"
                ]
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                data={"raw": payload},
                coverage={"player_id": pid, "returned": len(records)},
                evidence=evidence,
                notes=notes,
                limitations=limitations,
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def player_heatmap(
        self, player_id: str, tournament_id: str, season_id: str
    ) -> dict[str, Any]:
        dataset = f"player_heatmap:{player_id}:{tournament_id}:{season_id}"
        try:
            pid = _id(player_id, "player_id")
            tid = _id(tournament_id, "tournament_id")
            sid = _id(season_id, "season_id")
            payload, evidence = self._get(
                dataset,
                f"/player/{pid}/unique-tournament/{tid}/season/{sid}/heatmap",
            )
            if not isinstance(payload, dict):
                raise SourceError(
                    "schema_changed",
                    "Sofascore 热区响应不是对象。",
                    context={"evidence": evidence},
                )
            points = payload.get("heatmap")
            if not isinstance(points, list):
                raise SourceError(
                    "schema_changed",
                    "Sofascore 热区响应缺少 heatmap 列表。",
                    context={"evidence": evidence},
                )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=[p for p in points if isinstance(p, dict)],
                data={
                    "raw": payload,
                    "request": {"player_id": pid, "tournament_id": tid, "season_id": sid},
                },
                coverage={
                    "player_id": pid,
                    "tournament_id": tid,
                    "season_id": sid,
                    "returned_points": len(points),
                },
                evidence=evidence,
                notes=["热区点保留原始表示（可能是对象列表，也可能包含坐标数组）。"],
                limitations=self._blocked_limitations()
                + [
                    "坐标系统、归一化范围、样本量与是否含替补/定位球口径尚未由成功响应验证；"
                    "在确认前不得直接渲染为真实坐标热图。"
                ],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)
