"""CLI、采集包与缺口账本测试（全部离线）。"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sources import cli
from sources.bundle import build_bundle, subset_envelope
from tests.helpers import ok_envelope


class FakeBundleClients:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def _env(self, name: str, records: list[dict] | None = None, data: dict | None = None) -> dict:
        self.calls.append(name)
        env = ok_envelope("dongqiudi", name, records=records, data=data)
        env["ok"] = True
        env["status"] = "ok"
        return env

    def ranking_types(self, season: str) -> dict:
        return self._env("dqd_ranking_types", [{"type": "goals"}, {"type": "assists"}])

    def player_stats(self, season: str, **kwargs: object) -> dict:
        self.last_player_stats_kwargs = kwargs
        return self._env("dqd_player_stats", [{"person_id": "1", "person_name": "甲"}])

    def standings(self, season: str) -> dict:
        return self._env("dqd_standings", [{"team": "甲"}])

    def schedule(self, season: str) -> dict:
        return self._env("dqd_schedule", [{"home": "甲"}])

    def matches(self, date: str) -> dict:
        return self._env("dqd_matches", [{"id": "m"}])

    def match(self, match_id: str) -> dict:
        return self._env("dqd_match", [{"id": match_id}])


class FakeDqd(FakeBundleClients):
    pass


class FakeZb:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def news(self, limit: int = 50) -> dict:
        self.calls.append("news")
        env = ok_envelope("zhibo8", "news:football", records=[{"title": "新闻"}])
        env["ok"] = True
        return env

    def article(self, url: str) -> dict:
        self.calls.append("article")
        env = ok_envelope("zhibo8", "article", data={"url": url, "text": "正文"})
        env["ok"] = True
        return env

    def schedule(self, date: str | None = None) -> dict:
        self.calls.append("schedule")
        env = ok_envelope("zhibo8", "schedule", records=[{"match_id": "z"}])
        env["ok"] = True
        return env


class FakeWy:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.advanced_kwargs: dict = {}

    def search(self, query: str, **kwargs: object) -> dict:
        self.calls.append("search")
        env = ok_envelope("wyscout", "search", records=[{"wyId": 1}, {"wyId": 2}, {"wyId": 3}])
        env["ok"] = True
        return env

    def player(self, player_id: str, **kwargs: object) -> dict:
        self.calls.append("player")
        env = ok_envelope("wyscout", "player", data={"player": {"wyId": player_id}})
        env["ok"] = True
        return env

    def career(self, player_id: str, **kwargs: object) -> dict:
        self.calls.append("career")
        env = ok_envelope("wyscout", "career", records=[{"seasonId": 1}])
        env["ok"] = True
        return env

    def transfers(self, player_id: str, **kwargs: object) -> dict:
        self.calls.append("transfers")
        env = ok_envelope("wyscout", "transfers", records=[])
        env["ok"] = True
        return env

    def matches(self, player_id: str, **kwargs: object) -> dict:
        self.calls.append("matches")
        env = ok_envelope("wyscout", "matches", records=[{"matchId": 9}])
        env["ok"] = True
        return env

    def advanced_stats(self, player_id: str, comp_id: str, **kwargs: object) -> dict:
        self.calls.append("advanced_stats")
        self.advanced_kwargs = kwargs
        env = ok_envelope("wyscout", "advanced", data={"statistics": {"average": {}}})
        env["ok"] = True
        return env

    def squad(self, team_id: str, **kwargs: object) -> dict:
        self.calls.append("squad")
        env = ok_envelope("wyscout", "squad", records=[{"wyId": 3}])
        env["ok"] = True
        return env

    def season_players(self, season_id: str, **kwargs: object) -> dict:
        self.calls.append("season_players")
        env = ok_envelope("wyscout", "season_players", records=[{"wyId": 1}])
        env["ok"] = True
        return env


class FakeSf:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def search(self, query: str, **kwargs: object) -> dict:
        self.calls.append("search")
        env = ok_envelope("sofascore", "search", records=[{"entity_id": "9"}])
        env["ok"] = True
        return env

    def player(self, player_id: str) -> dict:
        self.calls.append("player")
        env = ok_envelope("sofascore", "player", data={"player": {"id": 9}})
        env["ok"] = True
        return env

    def player_events(self, player_id: str, **kwargs: object) -> dict:
        self.calls.append("events")
        env = ok_envelope("sofascore", "events", records=[{"id": 1}])
        env["ok"] = True
        return env

    def player_transfers(self, player_id: str) -> dict:
        self.calls.append("transfers")
        env = ok_envelope("sofascore", "transfers", records=[{"id": 2}])
        env["ok"] = True
        return env

    def player_stats(self, player_id: str, tournament_id: str, season_id: str, **kwargs: object) -> dict:
        self.calls.append("stats")
        env = ok_envelope("sofascore", "stats", data={"statistics": {"goals": 1}})
        env["ok"] = True
        return env

    def player_heatmap(self, player_id: str, tournament_id: str, season_id: str) -> dict:
        self.calls.append("heatmap")
        env = ok_envelope("sofascore", "heatmap", records=[{"x": 1, "y": 2}])
        env["ok"] = True
        return env


class BundleTests(unittest.TestCase):
    def test_build_bundle_counts_statuses_and_gaps(self) -> None:
        good = ok_envelope("a", "one", records=[{"id": 1}])
        bad = {"schema_version": "3.1.0", "source": "b", "dataset": "two", "ok": False, "status": "blocked_or_forbidden", "records": [], "error": {"code": "blocked_or_forbidden"}}
        bundle = build_bundle({"one": good, "two": bad}, gaps=[{"section": "three", "reason": "未请求"}])
        self.assertEqual(bundle["bundle_kind"], "multi_source_raw_collection")
        self.assertEqual([s["section"] for s in bundle["sections"]], ["one", "two"])
        self.assertEqual(bundle["sections"][0]["records_count"], 1)
        self.assertEqual(bundle["sections"][1]["status"], "blocked_or_forbidden")
        self.assertEqual(bundle["coverage"]["requested_sections"], 2)
        self.assertEqual(bundle["coverage"]["sections_ok"], 1)
        self.assertEqual(bundle["coverage"]["sections_failed"], 1)
        self.assertEqual(bundle["coverage"]["status_counts"], {"ok": 1, "blocked_or_forbidden": 1})
        self.assertEqual(bundle["coverage"]["by_source"], {"a": {"ok": 1}, "b": {"blocked_or_forbidden": 1}})
        self.assertEqual(bundle["gaps"], [{"section": "three", "reason": "未请求"}])
        self.assertEqual(bundle["sections"][0]["envelope"], good)

    def test_subset_envelope_rejects_failure_and_does_not_mutate_original(self) -> None:
        good = ok_envelope("a", "one", records=[{"id": 1}, {"id": 2}])
        subset = subset_envelope(good, dataset="one:limit", records=good["records"][:1], coverage={"limit": 1}, note="截断")
        self.assertEqual(len(subset["records"]), 1)
        self.assertEqual(subset["dataset"], "one:limit")
        self.assertEqual(subset["coverage"], {"limit": 1})
        self.assertEqual(good["dataset"], "one")
        self.assertEqual(len(good["records"]), 2)
        self.assertNotIn("截断", good.get("notes", []))
        with self.assertRaises(ValueError):
            subset_envelope({"ok": False}, dataset="x", records=[], coverage={}, note="x")

    def test_collect_bundle_requested_sections_and_explicit_gaps(self) -> None:
        args = cli.build_parser().parse_args(
            [
                "bundle",
                "--dqd-season", "100",
                "--zb-news-limit", "1",
                "--zb-article", "https://news.zhibo8.com/zuqiu/2026-12-20/abcdef12native.htm",
                "--wyscout-search", "Alpha",
                "--wyscout-search-limit", "2",
                "--sofascore-player", "9",
                "--sofascore-tournament", "17",
                "--sofascore-season", "20",
            ]
        )
        dqd, zb, wy, sf = FakeDqd(), FakeZb(), FakeWy(), FakeSf()
        bundle = cli.collect_bundle(args, dqd=dqd, zb=zb, wyscout=wy, sofascore=sf)
        sections = {s["section"]: s for s in bundle["sections"]}
        self.assertEqual(
            set(sections),
            {
                "zb_news", "zb_article_1", "dqd_ranking_types", "dqd_player_stats", "dqd_standings", "dqd_schedule",
                "wyscout_search", "sofascore_player", "sofascore_player_events", "sofascore_player_transfers",
                "sofascore_player_stats", "sofascore_player_heatmap",
            },
        )
        self.assertEqual(dqd.last_player_stats_kwargs["types"], ["all"])
        self.assertEqual(len(sections["wyscout_search"]["envelope"]["records"]), 2)
        gap_sections = {g["section"] for g in bundle["gaps"]}
        for expected in ("zb_schedule", "dqd_matches", "wyscout_player", "wyscout_season_players"):
            self.assertIn(expected, gap_sections)
        self.assertEqual(bundle["coverage"]["requested_sections"], 12)
        self.assertEqual(bundle["coverage"]["sections_ok"], 12)
        self.assertEqual(bundle["coverage"]["sections_failed"], 0)
        self.assertEqual(
            {s["source"] for s in bundle["sections"]},
            {"dongqiudi", "zhibo8", "wyscout", "sofascore"},
        )
        self.assertTrue(all(s["envelope"]["records"] is not None for s in bundle["sections"]))
        self.assertNotIn("dqd_matches", dqd.calls)

    def test_collect_bundle_wyscout_player_and_team_and_season_players(self) -> None:
        args = cli.build_parser().parse_args(
            [
                "bundle",
                "--dqd-season", "100",
                "--dqd-types", "goals,unknown",
                "--wyscout-player", "77",
                "--wyscout-comp", "5",
                "--wyscout-season", "2025",
                "--wyscout-team", "8",
                "--wyscout-season-players",
                "--wyscout-round", "12",
                "--wyscout-match-day", "3",
                "--wyscout-details", "average",
                "--wyscout-fetch", "player",
            ]
        )
        dqd, zb, wy, sf = FakeDqd(), FakeZb(), FakeWy(), FakeSf()
        bundle = cli.collect_bundle(args, dqd=dqd, zb=zb, wyscout=wy, sofascore=sf)
        sections = {s["section"]: s for s in bundle["sections"]}
        for name in ("wyscout_player", "wyscout_career", "wyscout_transfers", "wyscout_matches", "wyscout_advanced_stats", "wyscout_squad", "wyscout_season_players"):
            self.assertIn(name, sections)
        self.assertEqual(wy.advanced_kwargs, {"season_id": "2025", "round_id": "12", "match_day": "3", "details": "average", "fetch": "player"})
        self.assertEqual(dqd.last_player_stats_kwargs["types"], ["goals"])
        gaps = {g["section"]: g["reason"] for g in bundle["gaps"]}
        self.assertIn("unknown", gaps["dqd_player_stats"])
        self.assertEqual(bundle["coverage"]["sections_ok"], 12)
        self.assertEqual(bundle["coverage"]["sections_failed"], 0)
        self.assertEqual(bundle["coverage"]["requested_sections"], 12)


class CliOutputTests(unittest.TestCase):
    def test_cli_wyscout_missing_credentials_is_nonzero_json_without_network(self) -> None:
        stream = io.StringIO()
        with mock.patch.dict(os.environ, {"WYSCOUT_USERNAME": "", "WYSCOUT_PASSWORD": ""}, clear=False):
            with contextlib.redirect_stdout(stream):
                code = cli.main(["wyscout", "player", "--player-id", "123"])
        self.assertEqual(code, 1)
        payload = json.loads(stream.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "missing_credentials")

    def test_cli_invalid_date_returns_failure_envelope(self) -> None:
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = cli.main(["dqd", "matches", "--date", "not-a-date"])
        self.assertEqual(code, 1)
        payload = json.loads(stream.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "invalid_argument")
        self.assertNotIn("records", payload)
        self.assertNotIn("data", payload)

    def test_emit_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "result.json"
            args = argparse.Namespace(output=str(path))
            good = ok_envelope("a", "one", records=[{"名": "甲"}])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli._emit(good, args), 0)
            written = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(written["records"][0]["名"], "甲")
            bad = {"ok": False, "status": "blocked_or_forbidden", "records": []}
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli._emit(bad, args), 1)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli._emit(build_bundle({"one": good}), args), 0)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli._emit(build_bundle({"one": good}, gaps=[{"section": "x", "reason": "未请求"}]), args), 2)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli._emit(build_bundle({"one": bad}), args), 1)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli._emit(build_bundle({}), args), 1)

    def test_parser_exposes_all_sources(self) -> None:
        parser = cli.build_parser()
        for source in ("dqd", "zb", "wyscout", "sf", "bundle"):
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    parser.parse_args([source, "--help"])
            self.assertEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
