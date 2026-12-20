"""懂球帝连接器的离线测试（响应替身，不代表真实线上数据）。"""

from __future__ import annotations

import unittest

from sources.dongqiudi import DongqiudiClient
from tests.helpers import FakeHttp, json_response


class DongqiudiTests(unittest.TestCase):
    def test_competitions_only_keeps_football_with_player_rankings(self) -> None:
        payload = {
            "data": {
                "list": [
                    {
                        "title": "足球",
                        "data": [
                            {
                                "season_id": "100",
                                "competition_id": "1",
                                "name": "测试甲级联赛",
                                "season": {"title": "2025"},
                                "sub_tabs": [{"title": "球员榜", "url": "/ranking?season_id=100"}],
                            },
                            {
                                "season_id": "101",
                                "competition_id": "2",
                                "name": "无榜杯赛",
                                "season": {"title": "2025"},
                                "sub_tabs": [{"title": "赛程", "url": "/schedule"}],
                            },
                        ],
                    },
                    {"title": "篮球", "data": [{"season_id": "999", "name": "篮球联赛"}]},
                ]
            }
        }
        http = FakeHttp(json_response(payload))
        result = DongqiudiClient(http).competitions()
        self.assertTrue(result["ok"])
        self.assertEqual([r["season_id"] for r in result["records"]], ["100"])
        self.assertEqual(result["records"][0]["name"], "测试甲级联赛")
        self.assertEqual(http.calls[0]["params"]["app"], "dqd")
        self.assertEqual(
            http.calls[0]["url"],
            "https://sport-data.dongqiudi.com/soccer/biz/tab/data_menu",
        )

    def test_ranking_types_requests_season(self) -> None:
        payload = {
            "template": "ranking_types",
            "content": {
                "data": [
                    {"type": "goals", "name": "射手榜", "url": "/x"},
                    {"type": "assists", "name": "助攻榜", "url": "/y"},
                ]
            },
        }
        http = FakeHttp(json_response(payload))
        result = DongqiudiClient(http).ranking_types("100")
        self.assertTrue(result["ok"])
        self.assertEqual([r["type"] for r in result["records"]], ["goals", "assists"])
        self.assertEqual(result["records"][0]["name"], "射手榜")
        self.assertEqual(http.calls[0]["params"]["season_id"], "100")
        self.assertEqual(http.calls[0]["params"]["type"], "person")
        self.assertEqual(
            http.calls[0]["url"],
            "https://sport-data.dongqiudi.com/soccer/biz/data/ranking/person",
        )

    def test_player_stats_all_merges_and_marks_partial(self) -> None:
        catalog = {
            "template": "ranking_types",
            "content": {
                "data": [
                    {"type": "goals", "name": "进球"},
                    {"type": "assists", "name": "助攻"},
                    {"type": "rating", "name": "评分"},
                ]
            },
        }
        goals = {
            "content": [
                {
                    "person_id": "100",
                    "person_name": "李风",
                    "team_id": "10",
                    "team_name": "测试队",
                    "rank": 2,
                    "goals": 5,
                    "row_1": "5",
                },
                {
                    "person_id": "200",
                    "person_name": "Other",
                    "team_id": "20",
                    "team_name": "其他队",
                    "rank": 1,
                    "goals": 8,
                },
            ]
        }
        rating = {
            "content": [
                {
                    "person_id": "100",
                    "person_name": "李风",
                    "team_id": "10",
                    "team_name": "测试队",
                    "rank": 3,
                    "rating": 7.8,
                }
            ]
        }
        http = FakeHttp(
            json_response(catalog),
            json_response(goals),
            json_response({"message": "upstream down"}, status=500),
            json_response(rating),
        )
        result = DongqiudiClient(http).player_stats("100", types=["all"], player="李风")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "partial")
        cov = result["coverage"]
        self.assertEqual(cov["completed_types"], ["goals", "rating"])
        self.assertEqual(cov["failed_types"], ["assists"])
        self.assertEqual([r["person_id"] for r in result["records"]], ["100"])
        player = result["records"][0]
        self.assertEqual(player["metrics"], {"goals.goals": 5, "rating.rating": 7.8})
        self.assertEqual(player["rankings"]["goals"]["rank"], 2)
        self.assertEqual(player["rankings"]["rating"]["rank"], 3)
        self.assertNotIn("assists", player["rankings"])
        self.assertEqual(result["data"]["rows"][0]["row_1"], "5")

    def test_player_stats_filter_does_not_change_values(self) -> None:
        http = FakeHttp(
            json_response({"content": [{"person_id": "1", "person_name": "Alpha", "goals": 3, "rank": 1}]})
        )
        result = DongqiudiClient(http).player_stats("100", types=["goals"], player="Beta")
        self.assertTrue(result["ok"])
        self.assertEqual(result["records"], [])
        self.assertEqual(result["coverage"]["matched_players"], 0)
        self.assertEqual(result["coverage"]["completed_types"], ["goals"])

    def test_matches_filters_sport_and_utc_date(self) -> None:
        payload = {
            "list": [
                {"id": "a", "cmp_type": "soccer", "date_utc": "2025-01-02 18:00:00", "time_utc": "18:00", "team_A": "A"},
                {"id": "b", "cmp_type": "basketball", "date_utc": "2025-01-02 19:00:00"},
                {"id": "c", "cmp_type": "soccer", "date_utc": "2025-01-03 01:00:00", "time_utc": "01:00", "team_A": "C"},
                {"id": "d", "cmp_type": "soccer", "date_utc": "2025-01-02 08:00:00", "time_utc": "08:00", "team_A": "D"},
            ]
        }
        http = FakeHttp(json_response(payload))
        result = DongqiudiClient(http).matches("2025-01-02")
        self.assertTrue(result["ok"])
        self.assertEqual([r["id"] for r in result["records"]], ["d", "a"])
        self.assertEqual(result["coverage"]["soccer_rows"], 2)
        self.assertTrue(all(r["sport"] == "soccer" for r in result["records"]))

    def test_matches_rejects_invalid_date_without_request(self) -> None:
        http = FakeHttp()
        result = DongqiudiClient(http).matches("not-a-date")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "invalid_argument")
        self.assertEqual(http.calls, [])

    def test_standings_and_schedule_unwrap_rounds(self) -> None:
        standings_payload = {
            "content": {
                "rounds": [{"name": "A组", "content": {"data": [{"team": "甲", "points": 3}]}}],
                "description": "规则文本",
            }
        }
        schedule_payload = {
            "content": {"matches": [{"name": "第1轮", "data": [{"home": "甲", "away": "乙"}]}]}
        }
        http = FakeHttp(json_response(standings_payload), json_response(schedule_payload))
        client = DongqiudiClient(http)
        table = client.standings("100")
        calendar = client.schedule("100")
        self.assertTrue(table["ok"])
        self.assertEqual(table["records"][0]["group"], "A组")
        self.assertEqual(table["records"][0]["points"], 3)
        self.assertEqual(table["data"]["rules"], "规则文本")
        self.assertTrue(calendar["ok"])
        self.assertEqual(calendar["records"][0]["round_name"], "第1轮")
        self.assertEqual(calendar["records"][0]["home"], "甲")

    def test_match_rejects_non_numeric_id_without_request(self) -> None:
        http = FakeHttp()
        result = DongqiudiClient(http).match("abc")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "invalid_argument")
        self.assertEqual(http.calls, [])


if __name__ == "__main__":
    unittest.main()
