"""Wyscout 官方 REST API 连接器（v3，Basic Access Authentication）。

官方文档：https://apidocs.wyscout.com/ ，API 基址：
https://apirest.wyscout.com/v3 。本模块只使用 Wyscout/Hudl 合法授权给用户的
账号，凭证仅从参数或环境变量读取，永不写入 URL、证据、错误或日志。

接口版本可能变化；解析结构不符时明确返回 schema_changed，不回退到样例数据。
"""

from __future__ import annotations

import base64
import os
import re
import time
import urllib.parse
from typing import Any, Callable

from .errors import SourceError
from .evidence import EvidenceRecorder, make_envelope
from .fetching import failure_envelope, fetch_json
from .http import HttpClient

SOURCE = "wyscout"
DEFAULT_BASE_URL = "https://apirest.wyscout.com/v3"
DEFAULT_HEADERS = {"Accept": "application/json"}
_ID_RE = re.compile(r"^[1-9][0-9]{0,15}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_, -]{1,120}$")
_OBJ_TYPES = {"player", "team", "competition", "referee"}


def _validate_base_url(raw: str) -> str:
    value = raw.strip().rstrip("/")
    parts = urllib.parse.urlsplit(value)
    is_local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
    if parts.scheme != "https" and not (parts.scheme == "http" and is_local):
        raise ValueError("Wyscout base URL 必须是 https（本机测试除外）")
    if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("Wyscout base URL 不能包含凭证、查询串或片段")
    return value


def _id(value: Any, label: str) -> str:
    text = str(value).strip()
    if not _ID_RE.fullmatch(text):
        raise SourceError("invalid_argument", f"{label} 必须是正整数字符串。")
    return text


def _optional_token(value: str | None, label: str) -> str | None:
    if value is None:
        return None
    if not _TOKEN_RE.fullmatch(value):
        raise SourceError(
            "invalid_argument", f"{label} 含不支持的字符或过长（最多 120 字符）。"
        )
    return value


class WyscoutClient:
    """Wyscout 官方 API 客户端。

    环境变量：WYSCOUT_USERNAME、WYSCOUT_PASSWORD、可选 WYSCOUT_BASE_URL
    （仅用于已获授权的兼容网关）。官方限制 12 请求/秒；默认 0.1 秒节流。
    缺失凭证时方法返回 status=auth_required 的统一失败信封，不发起请求。
    """

    def __init__(
        self,
        http: HttpClient | None = None,
        recorder: EvidenceRecorder | None = None,
        *,
        username: str | None = None,
        password: str | None = None,
        base_url: str | None = None,
        min_interval: float = 0.1,
        monotonic: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.http = http or HttpClient(default_headers=DEFAULT_HEADERS)
        self.recorder = recorder
        self.base_url = _validate_base_url(
            base_url or os.environ.get("WYSCOUT_BASE_URL") or DEFAULT_BASE_URL
        )
        self._username = username if username is not None else os.environ.get("WYSCOUT_USERNAME")
        self._password = password if password is not None else os.environ.get("WYSCOUT_PASSWORD")
        self.min_interval = max(0.0, min_interval)
        self._monotonic = monotonic or time.monotonic
        self._sleep = sleep or time.sleep
        self._last_request = 0.0

    @property
    def configured(self) -> bool:
        return bool(self._username and self._password)

    def _auth_error(self, dataset: str) -> dict[str, Any]:
        error = SourceError(
            "missing_credentials",
            "缺少 Wyscout 授权凭证。",
            hint=(
                "请向 Wyscout/Hudl 取得 API 授权后设置环境变量 "
                "WYSCOUT_USERNAME 与 WYSCOUT_PASSWORD；本程序不会匿名绕过授权。"
            ),
        )
        return make_envelope(
            source=SOURCE,
            dataset=dataset,
            ok=False,
            status="auth_required",
            error=error.to_dict(),
            limitations=["未发起网络请求：没有可用的 Wyscout 授权凭证。"],
        )

    def _get(
        self, dataset: str, path: str, params: dict[str, Any] | None = None
    ) -> tuple[Any, list[dict[str, Any]]]:
        if not self.configured:
            raise SourceError(
                "missing_credentials",
                "缺少 Wyscout 授权凭证。",
                hint="设置 WYSCOUT_USERNAME 与 WYSCOUT_PASSWORD（需由 Wyscout/Hudl 合法授权）。",
            )
        if self._last_request:
            wait = self.min_interval - (self._monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        token = base64.b64encode(
            (str(self._username) + ":" + str(self._password)).encode("utf-8")
        ).decode("ascii")
        headers = {**DEFAULT_HEADERS, "Authorization": "Basic " + token}
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        self._last_request = self._monotonic()
        return fetch_json(
            self.http,
            self.recorder,
            source=SOURCE,
            dataset=dataset,
            url=self.base_url + path,
            params=clean or None,
            headers=headers,
        )

    def _failure(self, exc: SourceError, dataset: str) -> dict[str, Any]:
        if exc.code == "missing_credentials":
            return self._auth_error(dataset)
        return failure_envelope(exc, source=SOURCE, dataset=dataset)

    def search(
        self,
        query: str,
        *,
        obj_type: str = "player",
        gender: str | None = None,
    ) -> dict[str, Any]:
        dataset = f"search:{obj_type}:{query}"
        try:
            text = str(query).strip()
            if not text or len(text) > 100:
                raise SourceError("invalid_argument", "query 长度必须在 1 到 100 之间。")
            if obj_type not in _OBJ_TYPES:
                raise SourceError("invalid_argument", "obj_type 必须是 player/team/competition/referee。")
            if gender not in {None, "men", "women"}:
                raise SourceError("invalid_argument", "gender 只能是 men 或 women。")
            payload, evidence = self._get(
                dataset,
                "/search",
                {"query": text, "objType": obj_type, "gender": gender},
            )
            if not isinstance(payload, list):
                raise SourceError(
                    "schema_changed",
                    "Wyscout /search 响应不是对象列表。",
                    context={"evidence": evidence},
                )
            records = [item for item in payload if isinstance(item, dict)]
            if len(records) != len(payload):
                raise SourceError(
                    "schema_changed",
                    "Wyscout /search 列表包含非对象元素。",
                    context={"evidence": evidence},
                )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                coverage={"returned": len(records), "obj_type": obj_type, "gender": gender},
                evidence=evidence,
                notes=["结果来自 Wyscout 官方 /search；仅请求了单一 objType。"],
                limitations=["搜索结果可能不包含全部同名对象；无关全量数据库声明。"],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def player(self, player_id: str, *, details: str | None = "currentTeam") -> dict[str, Any]:
        dataset = f"player:{player_id}"
        try:
            pid = _id(player_id, "player_id")
            details = _optional_token(details, "details")
            payload, evidence = self._get(dataset, f"/players/{pid}", {"details": details})
            if not isinstance(payload, dict):
                raise SourceError(
                    "schema_changed", "Wyscout /players 响应不是对象。", context={"evidence": evidence}
                )
            if not payload.get("wyId") or not (payload.get("name") or payload.get("shortName")):
                raise SourceError(
                    "schema_changed",
                    "Wyscout 球员对象缺少 wyId 或姓名。",
                    context={"evidence": evidence},
                )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=[],
                data={"player": payload},
                coverage={"player_id": pid},
                evidence=evidence,
                notes=["球员档案与 currentTeam 等详情均保留 Wyscout 原始字段。"],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def advanced_stats(
        self,
        player_id: str,
        comp_id: str,
        *,
        season_id: str | None = None,
        round_id: str | None = None,
        match_day: str | None = None,
        details: str | None = None,
        fetch: str | None = None,
    ) -> dict[str, Any]:
        dataset = f"player_advanced_stats:{player_id}:{comp_id}"
        try:
            pid = _id(player_id, "player_id")
            cid = _id(comp_id, "comp_id")
            sid = _id(season_id, "season_id") if season_id is not None else None
            rid = _id(round_id, "round_id") if round_id is not None else None
            if match_day is not None and not re.fullmatch(r"[0-9]{1,2}([-/][0-9]{1,2}){0,2}", match_day):
                raise SourceError("invalid_argument", "match_day 格式应为 1、1-2 或 YYYY-MM-DD 等日期片段。")
            details = _optional_token(details, "details")
            fetch = _optional_token(fetch, "fetch")
            params = {
                "compId": cid,
                "seasonId": sid,
                "roundId": rid,
                "matchDay": match_day,
                "details": details,
                "fetch": fetch,
            }
            payload, evidence = self._get(
                dataset, f"/players/{pid}/advancedstats", params
            )
            if not isinstance(payload, dict):
                raise SourceError(
                    "schema_changed",
                    "Wyscout 球员高级统计响应不是对象。",
                    context={"evidence": evidence},
                )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=[],
                data={
                    "statistics": payload,
                    "request": {"player_id": pid, "comp_id": cid, "season_id": sid},
                },
                coverage={"player_id": pid, "comp_id": cid, "season_id": sid},
                evidence=evidence,
                notes=["高级统计返回 average/total 等原始口径；本程序不做单位换算或指标推断。"],
                limitations=["统计口径是所请求赛事/赛季（不是自动匹配的所有赛事总和）。"],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def matches(self, player_id: str, *, season_id: str | None = None) -> dict[str, Any]:
        dataset = f"player_matches:{player_id}"
        try:
            pid = _id(player_id, "player_id")
            sid = _id(season_id, "season_id") if season_id is not None else None
            payload, evidence = self._get(
                dataset, f"/players/{pid}/matches", {"seasonId": sid}
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("matches"), list):
                raise SourceError(
                    "schema_changed",
                    "Wyscout 球员比赛响应缺少 matches 列表。",
                    context={"evidence": evidence},
                )
            records = [r for r in payload["matches"] if isinstance(r, dict)]
            if len(records) != len(payload["matches"]):
                raise SourceError(
                    "schema_changed",
                    "Wyscout 球员比赛列表含非对象元素。",
                    context={"evidence": evidence},
                )
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                coverage={"player_id": pid, "season_id": sid, "returned": len(records)},
                evidence=evidence,
                notes=["比赛列表保持 API 返回的顺序与字段；不做跨赛季补全。"],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def career(self, player_id: str, *, details: str = "team,competition,season") -> dict[str, Any]:
        dataset = f"player_career:{player_id}"
        try:
            pid = _id(player_id, "player_id")
            details = _optional_token(details, "details") or ""
            payload, evidence = self._get(
                dataset, f"/players/{pid}/career", {"details": details or None}
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("career"), list):
                raise SourceError(
                    "schema_changed",
                    "Wyscout 生涯响应缺少 career 列表。",
                    context={"evidence": evidence},
                )
            records = [r for r in payload["career"] if isinstance(r, dict)]
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                coverage={"player_id": pid, "returned": len(records), "details": details},
                evidence=evidence,
                notes=["生涯汇总按 Wyscout 返回；未出现的赛季/赛事不补零。"],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def transfers(self, player_id: str, *, details: str = "teams") -> dict[str, Any]:
        dataset = f"player_transfers:{player_id}"
        try:
            pid = _id(player_id, "player_id")
            details = _optional_token(details, "details")
            payload, evidence = self._get(
                dataset, f"/players/{pid}/transfers", {"details": details}
            )
            if not isinstance(payload, dict):
                raise SourceError(
                    "schema_changed", "Wyscout 转会响应不是对象。", context={"evidence": evidence}
                )
            raw_transfer = payload.get("transfer")
            records: list[dict[str, Any]] = []
            if isinstance(raw_transfer, list):
                records = [r for r in raw_transfer if isinstance(r, dict)]
            elif isinstance(raw_transfer, dict):
                records = [raw_transfer]
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                data={"raw": payload},
                coverage={"player_id": pid, "returned": len(records)},
                evidence=evidence,
                notes=["原始响应完整保存在 data.raw；transfer 可能是单条或多条。"],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def squad(self, team_id: str, *, season_id: str | None = None) -> dict[str, Any]:
        dataset = f"team_squad:{team_id}:{season_id or 'current'}"
        try:
            tid = _id(team_id, "team_id")
            sid = _id(season_id, "season_id") if season_id is not None else None
            payload, evidence = self._get(
                dataset, f"/teams/{tid}/squad", {"seasonId": sid}
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("squad"), list):
                raise SourceError(
                    "schema_changed",
                    "Wyscout 球队阵容响应缺少 squad 列表。",
                    context={"evidence": evidence},
                )
            records = [r for r in payload["squad"] if isinstance(r, dict)]
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                data={"coach": payload.get("coach"), "team_id": tid, "season_id": sid},
                coverage={"team_id": tid, "season_id": sid, "returned": len(records)},
                evidence=evidence,
                notes=["阵容来自 Wyscout 官方接口；未返回的球员不推断其存在或缺失。"],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)

    def season_players(
        self,
        season_id: str,
        *,
        search: str | None = None,
        page: int = 1,
        limit: int = 100,
        pages: int = 1,
    ) -> dict[str, Any]:
        """逐页抓取赛季球员；pages 为最多页数（上限 100），不足 limit 提前停。"""

        dataset = f"season_players:{season_id}"
        try:
            sid = _id(season_id, "season_id")
            if not 1 <= int(page) <= 10_000 or not 1 <= int(limit) <= 100 or not 1 <= int(pages) <= 100:
                raise SourceError("invalid_argument", "page/pages 须在 1..10000/1..100，limit 须在 1..100。")
            if search is not None and (not str(search).strip() or len(str(search)) > 100):
                raise SourceError("invalid_argument", "search 长度必须在 1 到 100 之间。")
            all_records: list[dict[str, Any]] = []
            all_evidence: list[dict[str, Any]] = []
            completed_pages: list[int] = []
            short_page = False
            failed: SourceError | None = None
            for offset in range(int(pages)):
                current = int(page) + offset
                params: dict[str, Any] = {"limit": int(limit), "page": current, "fetch": "season"}
                if search is not None:
                    params["search"] = str(search).strip()
                try:
                    payload, ev = self._get(
                        f"{dataset}:page:{current}", f"/seasons/{sid}/players", params
                    )
                except SourceError as exc:
                    failed = exc
                    all_evidence.extend(exc.context.get("evidence", []))
                    exc.context.pop("evidence", None)
                    break
                all_evidence.extend(ev)
                raw_players = payload.get("players") if isinstance(payload, dict) else payload
                if not isinstance(raw_players, list) or not all(isinstance(p, dict) for p in raw_players):
                    failed = SourceError(
                        "schema_changed",
                        "Wyscout 赛季球员响应缺少合法的 players 列表。",
                    )
                    break
                completed_pages.append(current)
                all_records.extend(raw_players)
                if len(raw_players) < int(limit):
                    short_page = True
                    break
            coverage = {
                "season_id": sid,
                "search": search,
                "start_page": int(page),
                "max_pages": int(pages),
                "limit": int(limit),
                "completed_pages": completed_pages,
                "returned": len(all_records),
                "stopped_on_short_page": short_page,
            }
            if failed is not None:
                if all_records:
                    return make_envelope(
                        source=SOURCE,
                        dataset=dataset,
                        ok=True,
                        status="partial",
                        records=all_records,
                        coverage=coverage,
                        evidence=all_evidence,
                        error={"code": failed.code, "message": failed.message, "hint": failed.hint},
                        limitations=["部分分页成功，后续页失败；未把缺失页面补为空或推算数据。"],
                    )
                raise failed
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=all_records,
                coverage=coverage,
                evidence=all_evidence,
                notes=["赛季球员按 Wyscout API 分页返回；每页原始顺序保留。"],
                limitations=[
                    "最多抓取 pages 页；若达到页数上限且最后一页仍满，可能还有更多记录未取。"
                ],
            )
        except SourceError as exc:
            return self._failure(exc, dataset)
