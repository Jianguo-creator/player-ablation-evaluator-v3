"""Wyscout / Sofascore 连接器与公共传输层测试（全部离线）。"""

from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path

from sources.errors import SourceError
from sources.evidence import EvidenceRecorder
from sources.http import HttpResponse
from sources.sofascore import SofascoreClient
from sources.wyscout import WyscoutClient
from tests.helpers import FakeHttp, json_response


class WyscoutTests(unittest.TestCase):
    def test_missing_credentials_does_not_send_request(self) -> None:
        http = FakeHttp()
        client = WyscoutClient(http, username="", password="", min_interval=0)
        result = client.player("123")
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "auth_required")
        self.assertEqual(result["error"]["code"], "missing_credentials")
        self.assertEqual(http.calls, [])

    def test_basic_auth_in_header_only_and_secret_absent_from_envelope(self) -> None:
        secret = "never-print-this-password"
        username = "demo-user"
        http = FakeHttp(json_response({"wyId": 123, "name": "测试球员", "role": {"name": "CF"}}))
        client = WyscoutClient(http, username=username, password=secret, min_interval=0)
        result = client.player("123")
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["player"]["name"], "测试球员")
        self.assertEqual(len(http.calls), 1)
        call = http.calls[0]
        token = base64.b64encode(f"{username}:{secret}".encode()).decode()
        self.assertEqual(call["headers"]["Authorization"], "Basic " + token)
        self.assertEqual(call["url"], "https://apirest.wyscout.com/v3/players/123")
        self.assertEqual(call["params"], {"details": "currentTeam"})
        dumped = json.dumps(result, ensure_ascii=False)
        for forbidden in (secret, username, token, "Authorization", "Basic "):
            self.assertNotIn(forbidden, dumped)

    def test_http_401_is_failure_envelope_without_records(self) -> None:
        http = FakeHttp(json_response({"message": "invalid credentials"}, status=401))
        client = WyscoutClient(
            http, EvidenceRecorder(), username="demo-user", password="not-a-real-password", min_interval=0
        )
        result = client.search("Messi")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "authorization_required")
        # 约定：失败信封绝不携带 records/data，不能把错误伪装成空数据或零值。
        self.assertNotIn("records", result)
        self.assertNotIn("data", result)
        self.assertEqual(len(result["evidence"]), 1)
        self.assertNotIn("not-a-real-password", json.dumps(result, ensure_ascii=False))

    def test_forbidden_and_invalid_json_are_honest_failures(self) -> None:
        http = FakeHttp(
            json_response({"error": "blocked"}, status=403),
            HttpResponse(
                requested_url="https://example.invalid/",
                url="https://example.invalid/",
                status=200,
                headers={"content-type": "text/html; charset=utf-8"},
                body=b"<html>challenge page</html>",
            ),
        )
        client = SofascoreClient(http)
        first = client.search("Messi")
        self.assertFalse(first["ok"])
        self.assertEqual(first["error"]["code"], "blocked_or_forbidden")
        self.assertNotIn("records", first)
        self.assertNotIn("data", first)
        second = client.player("123")
        self.assertFalse(second["ok"])
        self.assertEqual(second["error"]["code"], "invalid_json")
        self.assertNotIn("records", second)
        self.assertNotIn("data", second)

    def test_sofascore_search_normalizes_results(self) -> None:
        payload = {
            "results": [
                {
                    "type": "player",
                    "entity": {
                        "id": 42,
                        "name": "Test Player",
                        "position": "F",
                        "country": {"name": "Testland"},
                        "team": {"id": 7, "name": "Test FC"},
                    },
                }
            ]
        }
        http = FakeHttp(json_response(payload))
        result = SofascoreClient(http).search("Test", limit=1)
        self.assertTrue(result["ok"])
        self.assertEqual(result["records"][0]["entity_id"], "42")
        self.assertEqual(result["records"][0]["team_name"], "Test FC")
        self.assertEqual(http.calls[0]["url"], "https://www.sofascore.com/api/v1/search/all")
        self.assertEqual(http.calls[0]["params"], {"q": "Test", "page": 0})
        self.assertIn("不是足球管理机构官方统计接口", result["limitations"][0])

    def test_sofascore_heatmap_preserves_raw_and_warns_about_coordinates(self) -> None:
        payload = {"heatmap": [{"x": 0.5, "y": 0.25}]}
        result = SofascoreClient(FakeHttp(json_response(payload))).player_heatmap("1", "2", "3")
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["raw"], payload)
        self.assertEqual(result["records"], [{"x": 0.5, "y": 0.25}])
        self.assertTrue(any("坐标" in line for line in result["limitations"]))
        self.assertIn("player_heatmap:1:2:3", result["dataset"])

    def test_sofascore_error_object_is_not_treated_as_data(self) -> None:
        result = SofascoreClient(
            FakeHttp(json_response({"error": {"code": "notFound", "message": "missing"}}))
        ).player("999")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "upstream_error")
        self.assertNotIn("records", result)
        self.assertNotIn("data", result)

    def test_invalid_base_url_rejected(self) -> None:
        with self.assertRaises(ValueError):
            WyscoutClient(FakeHttp(), base_url="http://apirest.wyscout.com/v3", username="a", password="b")
        with self.assertRaises(ValueError):
            SofascoreClient(FakeHttp(), base_url="https://user:pass@example.com/api")

    def test_season_players_paginates_and_stops_on_short_page(self) -> None:
        pages = [
            json_response({"players": [{"wyId": 1}, {"wyId": 2}]}),
            json_response({"players": [{"wyId": 3}]}),
        ]
        http = FakeHttp(*pages)
        client = WyscoutClient(http, EvidenceRecorder(), username="u", password="p", min_interval=0)
        result = client.season_players("10", page=1, limit=2, pages=5)
        self.assertTrue(result["ok"])
        self.assertEqual([r["wyId"] for r in result["records"]], [1, 2, 3])
        self.assertEqual(result["coverage"]["completed_pages"], [1, 2])
        self.assertTrue(result["coverage"]["stopped_on_short_page"])
        self.assertEqual([c["params"]["page"] for c in http.calls], [1, 2])
        self.assertEqual(http.calls[0]["params"]["fetch"], "season")

    def test_season_players_partial_when_later_page_fails(self) -> None:
        http = FakeHttp(
            json_response({"players": [{"wyId": 1}, {"wyId": 2}]}),
            json_response({"message": "slow down"}, status=429),
        )
        client = WyscoutClient(http, EvidenceRecorder(), username="u", password="p", min_interval=0)
        result = client.season_players("10", limit=2, pages=3)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "partial")
        self.assertEqual([r["wyId"] for r in result["records"]], [1, 2])
        self.assertEqual(result["error"]["code"], "rate_limited")
        self.assertEqual(len(result["evidence"]), 2)

    def test_network_error_becomes_failure_envelope(self) -> None:
        http = FakeHttp(SourceError("network_error", "模拟网络中断"))
        client = WyscoutClient(http, username="u", password="p", min_interval=0)
        result = client.career("123")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "network_error")
        self.assertNotIn("records", result)
        self.assertNotIn("data", result)

    def test_rate_limit_spacing_uses_sleep(self) -> None:
        clock = {"value": 100.0}
        waits: list[float] = []

        def monotonic() -> float:
            return clock["value"]

        def sleep(seconds: float) -> None:
            waits.append(seconds)
            clock["value"] += seconds

        http = FakeHttp(
            json_response({"wyId": 1, "name": "A"}),
            json_response({"wyId": 1, "name": "A"}),
        )
        client = WyscoutClient(
            http,
            username="u",
            password="p",
            min_interval=0.1,
            monotonic=monotonic,
            sleep=sleep,
        )
        self.assertTrue(client.player("1")["ok"])
        clock["value"] += 0.02
        self.assertTrue(client.player("1")["ok"])
        self.assertEqual(len(waits), 1)
        self.assertAlmostEqual(waits[0], 0.08, places=6)


class EvidenceRecorderTests(unittest.TestCase):
    def test_snapshot_written_and_hash_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            http = FakeHttp(json_response({"results": []}))
            recorder = EvidenceRecorder(Path(tmp) / "snapshots")
            result = SofascoreClient(http, recorder).search("anything")
            self.assertTrue(result["ok"])
            files = list((Path(tmp) / "snapshots").glob("*"))
            self.assertEqual(len(files), 1)
            self.assertEqual(files[0].read_bytes(), json_response({"results": []}).body)
            entry = result["evidence"][0]
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
            self.assertEqual(entry["http_status"], 200)


if __name__ == "__main__":
    unittest.main()
