"""player-ablation-evaluator v3.1 真实数据 CLI（仅 Python 标准库）。

退出码：0 = 请求成功；1 = 全部/单个请求失败或参数错误（失败信封仍输出）；
2 = 多源采集包至少有 1 个成功 section，但存在失败、部分成功或明确记录的缺口。
任何失败都不会回退到旧版示例数据或合成数据。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

from .bundle import build_bundle, subset_envelope
from .dongqiudi import DongqiudiClient
from .evidence import EvidenceRecorder
from .http import HttpClient
from .sofascore import SofascoreClient
from .wyscout import WyscoutClient
from .zhibo8 import Zhibo8Client


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("必须是整数") from None
    if value < 1:
        raise argparse.ArgumentTypeError("必须是正整数")
    return value


def _non_negative_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("必须是整数") from None
    if value < 0:
        raise argparse.ArgumentTypeError("不能为负数")
    return value


def _positive_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("必须是数字") from None
    if not value > 0:
        raise argparse.ArgumentTypeError("必须大于 0")
    return value


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output", "-o", help="将 JSON 写入指定文件（UTF-8）；默认输出到 stdout")
    parser.add_argument("--evidence-dir", help="可选：保存真实响应快照与 SHA-256 的目录")
    parser.add_argument("--timeout", type=_positive_float, default=30.0, help="单请求超时秒数（默认 30）")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m sources",
        description="足球真实数据只读连接器：懂球帝 / 直播吧 / Wyscout / Sofascore",
        epilog="提示：Wyscout 需要 WYSCOUT_USERNAME 与 WYSCOUT_PASSWORD；Sofascore 可能因地域/反爬返回 403。失败时如实返回缺口。",
    )
    top = parser.add_subparsers(dest="source", required=True, metavar="SOURCE")

    # ------------------------------------------------------------ Dongqiudi
    dqd = top.add_parser("dqd", help="懂球帝公开网页 API（无需登录）")
    dsub = dqd.add_subparsers(dest="action", required=True, metavar="ACTION")
    p = dsub.add_parser("competitions", help="足球赛事/赛季目录（含球员榜的赛事）")
    _add_common(p)
    p.set_defaults(handler=_cmd_dqd_competitions)
    p = dsub.add_parser("ranking-types", help="某赛季可用的球员榜类型")
    p.add_argument("--season-id", required=True)
    _add_common(p)
    p.set_defaults(handler=_cmd_dqd_ranking_types)
    p = dsub.add_parser("player-stats", help="一个或多个球员榜，可按球员过滤")
    p.add_argument("--season-id", required=True)
    p.add_argument("--types", help="逗号分隔的榜单类型；all 表示目录内全部（默认 goals,assists,rating）")
    p.add_argument("--player", help="按 person_id 精确或球员名子串过滤（不改变原始数值）")
    p.add_argument("--limit", type=_non_negative_int)
    _add_common(p)
    p.set_defaults(handler=_cmd_dqd_player_stats)
    p = dsub.add_parser("matches", help="某 UTC 日期的重要足球赛事")
    p.add_argument("--date", required=True, help="YYYY-MM-DD，按接口 date_utc 的 UTC 日期筛选")
    _add_common(p)
    p.set_defaults(handler=_cmd_dqd_matches)
    p = dsub.add_parser("standings", help="某赛季积分榜")
    p.add_argument("--season-id", required=True)
    _add_common(p)
    p.set_defaults(handler=_cmd_dqd_standings)
    p = dsub.add_parser("schedule", help="某赛季赛程")
    p.add_argument("--season-id", required=True)
    _add_common(p)
    p.set_defaults(handler=_cmd_dqd_schedule)
    p = dsub.add_parser("match", help="单场详情 + 概览 + 阵容（原始可核对字段）")
    p.add_argument("--match-id", required=True)
    _add_common(p)
    p.set_defaults(handler=_cmd_dqd_match)

    # ------------------------------------------------------------ Zhibo8
    zb = top.add_parser("zb", help="直播吧公开网页解析（无需登录）")
    zsub = zb.add_subparsers(dest="action", required=True, metavar="ACTION")
    p = zsub.add_parser("schedule", help="首页当前展示的足球赛程列表")
    p.add_argument("--date", help="可选：仅在首页列表内按 start_time 日期前缀过滤")
    _add_common(p)
    p.set_defaults(handler=_cmd_zb_schedule)
    p = zsub.add_parser("news", help="足球新闻列表")
    p.add_argument("--limit", type=_positive_int, default=50)
    _add_common(p)
    p.set_defaults(handler=_cmd_zb_news)
    p = zsub.add_parser("article", help="抓取并解析一篇直播吧新闻正文")
    p.add_argument("--url", required=True)
    _add_common(p)
    p.set_defaults(handler=_cmd_zb_article)

    # ------------------------------------------------------------ Wyscout
    wy = top.add_parser("wyscout", help="Wyscout 官方 API v3（需有效凭证与授权）")
    wysub = wy.add_subparsers(dest="action", required=True, metavar="ACTION")
    p = wysub.add_parser("search", help="搜索球员/球队/赛事/裁判")
    p.add_argument("--query", required=True)
    p.add_argument("--obj-type", choices=("player", "team", "competition", "referee"), default="player")
    p.add_argument("--gender", choices=("men", "women"))
    p.add_argument("--limit", type=_positive_int, default=20, help="仅截取本次真实搜索结果")
    _add_common(p)
    p.set_defaults(handler=_cmd_wy_search)
    p = wysub.add_parser("player", help="球员档案")
    p.add_argument("--player-id", required=True)
    p.add_argument("--details", default="currentTeam")
    _add_common(p)
    p.set_defaults(handler=_cmd_wy_player)
    p = wysub.add_parser("advanced-stats", help="球员指定赛事/赛季的高级统计")
    p.add_argument("--player-id", required=True)
    p.add_argument("--comp-id", required=True)
    p.add_argument("--season-id")
    p.add_argument("--round-id")
    p.add_argument("--match-day")
    p.add_argument("--details")
    p.add_argument("--fetch")
    _add_common(p)
    p.set_defaults(handler=_cmd_wy_advanced)
    p = wysub.add_parser("matches", help="球员比赛列表")
    p.add_argument("--player-id", required=True)
    p.add_argument("--season-id")
    _add_common(p)
    p.set_defaults(handler=_cmd_wy_matches)
    p = wysub.add_parser("career", help="球员生涯赛季汇总")
    p.add_argument("--player-id", required=True)
    p.add_argument("--details", default="team,competition,season")
    _add_common(p)
    p.set_defaults(handler=_cmd_wy_career)
    p = wysub.add_parser("transfers", help="球员转会记录")
    p.add_argument("--player-id", required=True)
    p.add_argument("--details", default="teams")
    _add_common(p)
    p.set_defaults(handler=_cmd_wy_transfers)
    p = wysub.add_parser("squad", help="球队阵容")
    p.add_argument("--team-id", required=True)
    p.add_argument("--season-id")
    _add_common(p)
    p.set_defaults(handler=_cmd_wy_squad)
    p = wysub.add_parser("season-players", help="按赛季分页枚举球员")
    p.add_argument("--season-id", required=True)
    p.add_argument("--search")
    p.add_argument("--page", type=_positive_int, default=1)
    p.add_argument("--limit", type=_positive_int, default=100, help="每页数量，官方上限 100")
    p.add_argument("--pages", type=_positive_int, default=1, help="最多连续抓取的页数")
    _add_common(p)
    p.set_defaults(handler=_cmd_wy_season_players)

    # ------------------------------------------------------------ Sofascore
    sf = top.add_parser("sf", help="Sofascore 网页 API（第三方、受限；不绕过反爬）")
    sfsub = sf.add_subparsers(dest="action", required=True, metavar="ACTION")
    p = sfsub.add_parser("search", help="全站搜索")
    p.add_argument("--query", required=True)
    p.add_argument("--limit", type=_positive_int, default=20)
    _add_common(p)
    p.set_defaults(handler=_cmd_sf_search)
    p = sfsub.add_parser("player", help="球员档案")
    p.add_argument("--player-id", required=True)
    _add_common(p)
    p.set_defaults(handler=_cmd_sf_player)
    p = sfsub.add_parser("player-stats", help="球员指定赛事/赛季统计")
    p.add_argument("--player-id", required=True)
    p.add_argument("--tournament-id", required=True)
    p.add_argument("--season-id", required=True)
    p.add_argument(
        "--stat-type",
        choices=("overall", "attack", "defence", "passing", "goalkeeping", "possession", "other"),
        default="overall",
    )
    _add_common(p)
    p.set_defaults(handler=_cmd_sf_player_stats)
    p = sfsub.add_parser("player-events", help="球员最近比赛列表")
    p.add_argument("--player-id", required=True)
    p.add_argument("--page", type=_non_negative_int, default=0)
    _add_common(p)
    p.set_defaults(handler=_cmd_sf_player_events)
    p = sfsub.add_parser("player-transfers", help="球员转会历史（原始响应）")
    p.add_argument("--player-id", required=True)
    _add_common(p)
    p.set_defaults(handler=_cmd_sf_player_transfers)
    p = sfsub.add_parser("player-heatmap", help="球员热区 JSON（原始表示；使用前必须确认坐标口径）")
    p.add_argument("--player-id", required=True)
    p.add_argument("--tournament-id", required=True)
    p.add_argument("--season-id", required=True)
    _add_common(p)
    p.set_defaults(handler=_cmd_sf_player_heatmap)

    # ------------------------------------------------------------ Bundle
    b = top.add_parser("bundle", help="四源多 section 抓取；显式记录失败、未请求项与缺口")
    _add_common(b)
    b.add_argument("--zb-date", help="直播吧首页赛程按日期前缀过滤")
    b.add_argument("--zb-news-limit", type=_non_negative_int, default=8, help="0 表示不请求；默认 8")
    b.add_argument("--zb-article", action="append", default=[], help="可重复：指定新闻正文 URL")
    b.add_argument("--dqd-season", help="懂球帝 season_id；提供时抓榜单目录、全部榜单、积分榜、赛程")
    b.add_argument("--dqd-types", default="all", help="逗号分隔或 all；默认 all")
    b.add_argument("--dqd-player", help="可选：懂球帝球员过滤")
    b.add_argument("--dqd-match-date", help="可选：YYYY-MM-DD；抓取该 UTC 日重要赛事")
    b.add_argument("--dqd-match-id", action="append", default=[], help="可重复：抓取单场详情")
    b.add_argument("--wyscout-search", help="可选：Wyscout 搜索词")
    b.add_argument("--wyscout-obj-type", choices=("player", "team", "competition", "referee"), default="player")
    b.add_argument("--wyscout-gender", choices=("men", "women"))
    b.add_argument("--wyscout-search-limit", type=_positive_int, default=10)
    b.add_argument("--wyscout-player", help="Wyscout wyId")
    b.add_argument("--wyscout-comp", help="Wyscout compId（用于 advanced-stats）")
    b.add_argument("--wyscout-season", help="Wyscout seasonId")
    b.add_argument("--wyscout-round")
    b.add_argument("--wyscout-match-day")
    b.add_argument("--wyscout-details")
    b.add_argument("--wyscout-fetch")
    b.add_argument("--wyscout-team", help="Wyscout team wyId → squad")
    b.add_argument("--wyscout-squad-season")
    b.add_argument("--wyscout-season-players", action="store_true", help="配合 --wyscout-season：枚举该赛季球员")
    b.add_argument("--wyscout-page-limit", type=_positive_int, default=100)
    b.add_argument("--wyscout-pages", type=_positive_int, default=10)
    b.add_argument("--sofascore-search")
    b.add_argument("--sofascore-search-limit", type=_positive_int, default=10)
    b.add_argument("--sofascore-player")
    b.add_argument("--sofascore-tournament")
    b.add_argument("--sofascore-season")
    b.add_argument(
        "--sofascore-stat-type",
        choices=("overall", "attack", "defence", "passing", "goalkeeping", "possession", "other"),
        default="overall",
    )
    b.set_defaults(handler=_cmd_bundle)
    return parser


def _emit(payload: dict[str, Any], args: argparse.Namespace) -> int:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if getattr(args, "output", None):
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"已写入 {path}（成功={payload.get('ok', False)}，状态={payload.get('status', 'bundle')}）")
    else:
        sys.stdout.write(text)
        sys.stdout.flush()
    if payload.get("bundle_kind") == "multi_source_raw_collection":
        cov = payload["coverage"]
        if cov["requested_sections"] == 0:
            return 1
        if cov["sections_ok"] == cov["requested_sections"] and not payload["gaps"]:
            return 0
        return 2 if cov["sections_ok"] > 0 else 1
    return 0 if payload.get("ok") else 1


def _http(args: argparse.Namespace) -> HttpClient:
    return HttpClient(timeout=float(getattr(args, "timeout", 30.0)))


def _recorder(args: argparse.Namespace) -> EvidenceRecorder:
    return EvidenceRecorder(getattr(args, "evidence_dir", None))


def _run_simple(args: argparse.Namespace, get_env: Callable[[], dict[str, Any]]) -> int:
    try:
        env = get_env()
    except ValueError as exc:
        env = {
            "schema_version": "3.1.0",
            "source": args.source,
            "dataset": getattr(args, "action", "unknown"),
            "ok": False,
            "status": "error",
            "records": [],
            "data": {},
            "coverage": {},
            "evidence": [],
            "error": {"code": "invalid_argument", "message": str(exc)},
            "notes": [],
            "limitations": [],
        }
    return _emit(env, args)


# ------------------------------------------------------------------ DQD handlers
def _cmd_dqd_competitions(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: DongqiudiClient(_http(args), _recorder(args)).competitions())


def _cmd_dqd_ranking_types(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: DongqiudiClient(_http(args), _recorder(args)).ranking_types(args.season_id))


def _cmd_dqd_player_stats(args: argparse.Namespace) -> int:
    types = [t.strip() for t in args.types.split(",") if t.strip()] if args.types else None
    return _run_simple(
        args,
        lambda: DongqiudiClient(_http(args), _recorder(args)).player_stats(
            args.season_id, types=types, player=args.player, limit=args.limit
        ),
    )


def _cmd_dqd_matches(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: DongqiudiClient(_http(args), _recorder(args)).matches(args.date))


def _cmd_dqd_standings(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: DongqiudiClient(_http(args), _recorder(args)).standings(args.season_id))


def _cmd_dqd_schedule(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: DongqiudiClient(_http(args), _recorder(args)).schedule(args.season_id))


def _cmd_dqd_match(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: DongqiudiClient(_http(args), _recorder(args)).match(args.match_id))


# ------------------------------------------------------------------ Zhibo8 handlers
def _cmd_zb_schedule(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: Zhibo8Client(_http(args), _recorder(args)).schedule(args.date))


def _cmd_zb_news(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: Zhibo8Client(_http(args), _recorder(args)).news(limit=args.limit))


def _cmd_zb_article(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: Zhibo8Client(_http(args), _recorder(args)).article(args.url))


# ------------------------------------------------------------------ Wyscout handlers
def _wyscout(args: argparse.Namespace) -> WyscoutClient:
    return WyscoutClient(_http(args), _recorder(args))


def _cmd_wy_search(args: argparse.Namespace) -> int:
    def get_env() -> dict[str, Any]:
        env = _wyscout(args).search(args.query, obj_type=args.obj_type, gender=args.gender)
        if env.get("ok"):
            records = env["records"]
            env = subset_envelope(
                env,
                dataset=env["dataset"],
                records=records[: args.limit],
                coverage={**env.get("coverage", {}), "returned": min(len(records), args.limit), "limit": args.limit},
                note="records 截取至 --limit；截断不代表上游没有更多结果。",
            )
        return env

    return _run_simple(args, get_env)


def _cmd_wy_player(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: _wyscout(args).player(args.player_id, details=args.details))


def _cmd_wy_advanced(args: argparse.Namespace) -> int:
    return _run_simple(
        args,
        lambda: _wyscout(args).advanced_stats(
            args.player_id,
            args.comp_id,
            season_id=args.season_id,
            round_id=args.round_id,
            match_day=args.match_day,
            details=args.details,
            fetch=args.fetch,
        ),
    )


def _cmd_wy_matches(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: _wyscout(args).matches(args.player_id, season_id=args.season_id))


def _cmd_wy_career(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: _wyscout(args).career(args.player_id, details=args.details))


def _cmd_wy_transfers(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: _wyscout(args).transfers(args.player_id, details=args.details))


def _cmd_wy_squad(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: _wyscout(args).squad(args.team_id, season_id=args.season_id))


def _cmd_wy_season_players(args: argparse.Namespace) -> int:
    return _run_simple(
        args,
        lambda: _wyscout(args).season_players(
            args.season_id, search=args.search, page=args.page, limit=args.limit, pages=args.pages
        ),
    )


# ------------------------------------------------------------------ Sofascore handlers
def _sofascore(args: argparse.Namespace) -> SofascoreClient:
    return SofascoreClient(_http(args), _recorder(args))


def _cmd_sf_search(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: _sofascore(args).search(args.query, limit=args.limit))


def _cmd_sf_player(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: _sofascore(args).player(args.player_id))


def _cmd_sf_player_stats(args: argparse.Namespace) -> int:
    return _run_simple(
        args,
        lambda: _sofascore(args).player_stats(
            args.player_id, args.tournament_id, args.season_id, stat_type=args.stat_type
        ),
    )


def _cmd_sf_player_events(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: _sofascore(args).player_events(args.player_id, page=args.page))


def _cmd_sf_player_transfers(args: argparse.Namespace) -> int:
    return _run_simple(args, lambda: _sofascore(args).player_transfers(args.player_id))


def _cmd_sf_player_heatmap(args: argparse.Namespace) -> int:
    return _run_simple(
        args,
        lambda: _sofascore(args).player_heatmap(args.player_id, args.tournament_id, args.season_id),
    )


# ------------------------------------------------------------------ Bundle collector
def collect_bundle(
    args: argparse.Namespace,
    *,
    dqd: Any | None = None,
    zb: Any | None = None,
    wyscout: Any | None = None,
    sofascore: Any | None = None,
    recorder: EvidenceRecorder | None = None,
) -> dict[str, Any]:
    """按显式参数采集；为所有未请求范围写入 gaps，不默认伪造或补值。"""

    rec = recorder if recorder is not None else _recorder(args)
    dqd_c = dqd if dqd is not None else DongqiudiClient(_http(args), rec)
    zb_c = zb if zb is not None else Zhibo8Client(_http(args), rec)
    wy_c = wyscout if wyscout is not None else WyscoutClient(_http(args), rec)
    sf_c = sofascore if sofascore is not None else SofascoreClient(_http(args), rec)
    sections: dict[str, dict[str, Any]] = {}
    gaps: list[dict[str, str]] = []

    def gap(section: str, reason: str) -> None:
        gaps.append({"section": section, "reason": reason})

    # ---- 直播吧
    if args.zb_date:
        sections["zb_schedule"] = zb_c.schedule(args.zb_date)
    else:
        gap("zb_schedule", "未提供 --zb-date；不默认按本地日期推断")
    if args.zb_news_limit > 0:
        sections["zb_news"] = zb_c.news(limit=args.zb_news_limit)
    else:
        gap("zb_news", "--zb-news-limit=0，未请求")
    for index, url in enumerate(args.zb_article, start=1):
        sections[f"zb_article_{index}"] = zb_c.article(url)

    # ---- 懂球帝
    if args.dqd_match_date:
        sections["dqd_matches"] = dqd_c.matches(args.dqd_match_date)
    else:
        gap("dqd_matches", "未提供 --dqd-match-date")
    for index, match_id in enumerate(args.dqd_match_id, start=1):
        sections[f"dqd_match_{index}"] = dqd_c.match(match_id)
    if args.dqd_season:
        season = args.dqd_season
        catalog = dqd_c.ranking_types(season)
        sections["dqd_ranking_types"] = catalog
        requested_types = [t.strip() for t in str(args.dqd_types).split(",") if t.strip()]
        if not requested_types:
            requested_types = ["all"]
            gap("dqd_player_stats", "--dqd-types 为空，未请求")
        elif catalog.get("ok"):
            available = {str(r.get("type")) for r in catalog.get("records", []) if r.get("type")}
            unknown = [t for t in requested_types if t != "all" and t not in available]
            if unknown:
                gap("dqd_player_stats", "榜单目录未提供这些类型，未请求：" + ",".join(unknown))
            requested_types = [t for t in requested_types if t == "all" or t in available]
        if requested_types:
            sections["dqd_player_stats"] = dqd_c.player_stats(
                season, types=requested_types, player=args.dqd_player
            )
        sections["dqd_standings"] = dqd_c.standings(season)
        sections["dqd_schedule"] = dqd_c.schedule(season)
    else:
        for sec in ("dqd_ranking_types", "dqd_player_stats", "dqd_standings", "dqd_schedule"):
            gap(sec, "未提供 --dqd-season")

    # ---- Wyscout
    if args.wyscout_search:
        env = wy_c.search(
            args.wyscout_search, obj_type=args.wyscout_obj_type, gender=args.wyscout_gender
        )
        if env.get("ok"):
            limit = args.wyscout_search_limit
            env = subset_envelope(
                env,
                dataset=env["dataset"],
                records=env.get("records", [])[:limit],
                coverage={**env.get("coverage", {}), "returned": min(len(env.get("records", [])), limit), "limit": limit},
                note="records 截取至 --wyscout-search-limit；截断不代表上游没有更多结果。",
            )
        sections["wyscout_search"] = env
    if args.wyscout_player:
        pid = args.wyscout_player
        sections["wyscout_player"] = wy_c.player(pid)
        sections["wyscout_career"] = wy_c.career(pid)
        sections["wyscout_transfers"] = wy_c.transfers(pid)
        if args.wyscout_season:
            sections["wyscout_matches"] = wy_c.matches(pid, season_id=args.wyscout_season)
        else:
            gap("wyscout_matches", "已提供 --wyscout-player 但未提供 --wyscout-season")
        if args.wyscout_comp:
            sections["wyscout_advanced_stats"] = wy_c.advanced_stats(
                pid,
                args.wyscout_comp,
                season_id=args.wyscout_season,
                round_id=args.wyscout_round,
                match_day=args.wyscout_match_day,
                details=args.wyscout_details,
                fetch=args.wyscout_fetch,
            )
        else:
            gap("wyscout_advanced_stats", "未提供 --wyscout-comp；高级统计需要赛事 ID")
    else:
        for sec in ("wyscout_player", "wyscout_career", "wyscout_transfers", "wyscout_matches", "wyscout_advanced_stats"):
            gap(sec, "未提供 --wyscout-player")
    if args.wyscout_team:
        sections["wyscout_squad"] = wy_c.squad(args.wyscout_team, season_id=args.wyscout_squad_season)
    if args.wyscout_season_players:
        if args.wyscout_season:
            sections["wyscout_season_players"] = wy_c.season_players(
                args.wyscout_season,
                page=1,
                limit=args.wyscout_page_limit,
                pages=args.wyscout_pages,
            )
        else:
            gap("wyscout_season_players", "需要同时提供 --wyscout-season")
    else:
        gap(
            "wyscout_season_players",
            "未指定 --wyscout-season-players"
            + ("；已提供 --wyscout-season，但未请求赛季球员枚举" if args.wyscout_season else ""),
        )

    # ---- Sofascore
    if args.sofascore_search:
        sections["sofascore_search"] = sf_c.search(args.sofascore_search, limit=args.sofascore_search_limit)
    if args.sofascore_player:
        sid = args.sofascore_player
        sections["sofascore_player"] = sf_c.player(sid)
        sections["sofascore_player_events"] = sf_c.player_events(sid)
        sections["sofascore_player_transfers"] = sf_c.player_transfers(sid)
        if args.sofascore_tournament and args.sofascore_season:
            sections["sofascore_player_stats"] = sf_c.player_stats(
                sid,
                args.sofascore_tournament,
                args.sofascore_season,
                stat_type=args.sofascore_stat_type,
            )
            sections["sofascore_player_heatmap"] = sf_c.player_heatmap(
                sid, args.sofascore_tournament, args.sofascore_season
            )
        else:
            gap("sofascore_player_stats", "需要同时提供 --sofascore-tournament 与 --sofascore-season")
            gap("sofascore_player_heatmap", "需要同时提供 --sofascore-tournament 与 --sofascore-season")
    else:
        for sec in (
            "sofascore_player",
            "sofascore_player_events",
            "sofascore_player_transfers",
            "sofascore_player_stats",
            "sofascore_player_heatmap",
        ):
            gap(sec, "未提供 --sofascore-player")
    return build_bundle(sections, gaps=gaps)


def _cmd_bundle(args: argparse.Namespace) -> int:
    result = collect_bundle(args)
    return _emit(result, args)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except BrokenPipeError:
        return 1
    except OSError as exc:
        # 文件写入、快照目录权限等；不把可能的路径凭证之外的任何环境变量打印出来。
        error = {
            "schema_version": "3.1.0",
            "source": args.source,
            "dataset": getattr(args, "action", "unknown"),
            "ok": False,
            "status": "error",
            "error": {"code": "io_error", "message": f"{type(exc).__name__}: {exc}"},
        }
        sys.stderr.write(json.dumps(error, ensure_ascii=False) + "\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
