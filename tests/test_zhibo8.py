"""直播吧公开页面解析的离线测试。"""

from __future__ import annotations

import unittest

from sources.zhibo8 import Zhibo8Client, parse_article, parse_news, parse_schedule
from tests.helpers import FakeHttp, html_response


def schedule_page() -> str:
    return (
        '<ul>'
        '<li id="saishi101" data-type="football" data-time="2026-12-20 20:00" label="测试联赛">'
        '<time>20:00</time><span class="_league">测试联赛</span>'
        '<b><span class="_teams">甲队<span> - </span>乙队</span></b>'
        '<a href="//www.zhibo8.com/match101v1.htm?from=home">直播</a>'
        '</li>'
        '<li id="saishi102" data-type="basketball" data-time="2026-12-20 21:00">'
        '<span class="_league">篮球</span><b><span class="_teams">丙<span> - </span>丁</span></b></li>'
        '<li id="saishi103" data-type="football" data-time="2026-12-21 02:00" label="英超">'
        '<span class="_league">英超</span><b><span class="_teams">A<span> - </span>B</span></b>'
        '<a href="/match103v1.htm">直播</a></li>'
        '</ul>'
    )


class Zhibo8ParserTests(unittest.TestCase):
    def test_parse_schedule_keeps_only_football_and_normalizes_links(self) -> None:
        rows = parse_schedule(schedule_page())
        self.assertEqual([r["match_id"] for r in rows], ["101", "103"])
        first = rows[0]
        self.assertEqual(first["sport"], "football")
        self.assertEqual(first["start_time"], "2026-12-20 20:00")
        self.assertEqual(first["league"], "测试联赛")
        self.assertEqual(first["team_A"], "甲队")
        self.assertEqual(first["team_B"], "乙队")
        self.assertEqual(first["live_url"], "https://www.zhibo8.com/match101v1.htm")
        self.assertEqual(rows[1]["live_url"], "https://www.zhibo8.com/match103v1.htm")
        self.assertEqual(first["source"], "zhibo8")

    def test_parse_news_deduplicates_and_keeps_only_matching_links(self) -> None:
        page = (
            '<a href="//news.zhibo8.com/zuqiu/2026-12-20/abcdef12native.htm" title="新闻一">备用标题</a>'
            '<a href="https://www.zhibo8.com/zuqiu/2026-12-20/abcdef12native.htm">重复</a>'
            '<a href="https://news.zhibo8.com/zuqiu/2026-12-19/0123abcdnative.htm">新闻二</a>'
            '<a href="https://example.com/zuqiu/2026-12-20/ffffffffnative.htm">外站</a>'
            '<a href="https://news.zhibo8.com/zuqiu/2026-12-20/not-a-news-link.htm">非新闻</a>'
        )
        rows = parse_news(page)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["title"], "新闻一")
        self.assertEqual(rows[0]["url"], "https://news.zhibo8.com/zuqiu/2026-12-20/abcdef12native.htm")
        self.assertEqual(rows[0]["published_date"], "2026-12-20")
        self.assertEqual(rows[0]["zhibo8_id"], "abcdef12")
        self.assertEqual(rows[1]["title"], "新闻二")
        self.assertEqual(len(parse_news(page, limit=1)), 1)

    def test_parse_article_extracts_text_images_and_metadata(self) -> None:
        page = (
            '<html><head><meta property="article:published_time" content="2026-12-20T10:00:00+08:00">'
            '<meta name="description" content="摘要"></head><body>'
            '<h1>测试标题 - 直播吧</h1>'
            '<div class="content" id="signals">'
            '<p>第一段 <strong>强调</strong></p><p> </p><p>第二段 &amp; 更多</p>'
            '<img src="//cdn.example.com/a.jpg"><img src="https://cdn.example.com/b.png">'
            '<img src="/relative.jpg"></div></body></html>'
        )
        url = "https://news.zhibo8.com/zuqiu/2026-12-20/abcdef12native.htm"
        article = parse_article(page, url)
        self.assertEqual(article["title"], "测试标题")
        self.assertEqual(article["paragraphs"], ["第一段 强调", "第二段 & 更多"])
        self.assertEqual(article["text"], "第一段 强调\n第二段 & 更多")
        self.assertEqual(
            article["images"], ["https://cdn.example.com/a.jpg", "https://cdn.example.com/b.png"]
        )
        self.assertEqual(article["published_date_from_url"], "2026-12-20")
        self.assertEqual(article["published_time"], "2026-12-20T10:00:00+08:00")
        self.assertEqual(article["description"], "摘要")


class Zhibo8ClientTests(unittest.TestCase):
    def test_client_schedule_decodes_gb18030_and_filters_in_page(self) -> None:
        http = FakeHttp(html_response(schedule_page(), charset="gb2312"))
        result = Zhibo8Client(http).schedule("2026-12-21")
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["records"][0]["team_A"], "A")
        self.assertEqual(result["coverage"], {"homepage_football_rows": 2, "returned": 1, "date_filter": "2026-12-21"})
        self.assertEqual(http.calls[0]["url"], "https://www.zhibo8.com/")
        self.assertIn("只包含直播吧首页当前展示的足球赛程条目", result["notes"][0])

    def test_client_rejects_foreign_domain_before_network(self) -> None:
        http = FakeHttp()
        result = Zhibo8Client(http).article("https://evil.example/zuqiu/2026-12-20/abcdef12native.htm")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "invalid_argument")
        self.assertEqual(http.calls, [])

    def test_client_rejects_non_article_path_before_network(self) -> None:
        http = FakeHttp()
        result = Zhibo8Client(http).article("https://news.zhibo8.com/zuqiu/")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "invalid_argument")
        self.assertEqual(http.calls, [])

    def test_client_news_limits_without_hiding_total(self) -> None:
        page = (
            '<a href="https://news.zhibo8.com/zuqiu/2026-12-20/abcdef12native.htm">新闻一</a>'
            '<a href="https://news.zhibo8.com/zuqiu/2026-12-19/0123abcdnative.htm">新闻二</a>'
        )
        http = FakeHttp(html_response(page))
        result = Zhibo8Client(http).news(limit=1)
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["coverage"], {"homepage_news_links": 2, "returned": 1})
        self.assertEqual(http.calls[0]["url"], "https://news.zhibo8.com/zuqiu/")

    def test_client_article_schema_change_is_reported(self) -> None:
        http = FakeHttp(html_response("<html><body><h1>标题</h1><p>没有正文容器</p></body></html>"))
        result = Zhibo8Client(http).article(
            "https://news.zhibo8.com/zuqiu/2026-12-20/abcdef12native.htm"
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "schema_changed")
        self.assertNotIn("records", result)
        self.assertNotIn("data", result)

    def test_client_article_success_has_data_not_records(self) -> None:
        page = (
            '<h1>标题</h1><div id="signals" class="content"><p>正文</p></div>'
        )
        http = FakeHttp(html_response(page))
        url = "https://news.zhibo8.com/zuqiu/2026-12-20/abcdef12native.htm"
        result = Zhibo8Client(http).article(url)
        self.assertTrue(result["ok"])
        self.assertEqual(result["records"], [])
        self.assertEqual(result["data"]["text"], "正文")
        self.assertEqual(http.calls[0]["url"], url)
        self.assertEqual(http.calls[0]["headers"]["Referer"], "https://news.zhibo8.com/zuqiu/")


if __name__ == "__main__":
    unittest.main()
