"""直播吧真实网页连接器：首页赛程列表、足球资讯列表、资讯正文。

直播吧没有在本次接入中提供可稳定核验的公开球员统计 API；本模块只提取
网页上真实存在的赛程条目和新闻文本，不把新闻标题当作球员能力数据。
"""

from __future__ import annotations

import html as html_lib
import re
import urllib.parse
from typing import Any

from .errors import SourceError
from .evidence import EvidenceRecorder, make_envelope
from .fetching import failure_envelope, fetch_response
from .http import HttpClient

SOURCE = "zhibo8"
HOME_URL = "https://www.zhibo8.com/"
NEWS_URL = "https://news.zhibo8.com/zuqiu/"
HEADERS = {
    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    "Referer": "https://www.zhibo8.com/",
}
_ALLOWED_ARTICLE_HOSTS = {"zhibo8.com", "www.zhibo8.com", "news.zhibo8.com", "m.zhibo8.com"}


def _clean(fragment: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _attrs(tag_attrs: str) -> dict[str, str]:
    output: dict[str, str] = {}
    for match in re.finditer(
        r'([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', tag_attrs
    ):
        output[match.group(1).lower()] = html_lib.unescape(
            next(group for group in match.groups()[1:] if group is not None)
        )
    return output


def _decode_page(body: bytes, headers: dict[str, str]) -> str:
    content_type = headers.get("content-type", "")
    head = body[:4096].lower()
    if "charset=gb" in content_type.lower() or b"charset=gb" in head:
        return body.decode("gb18030", errors="replace")
    return body.decode("utf-8", errors="replace")


def _article_url(url: str) -> str:
    url = html_lib.unescape(url.strip())
    if url.startswith("//"):
        url = "https:" + url
    elif url.startswith("/"):
        url = urllib.parse.urljoin(NEWS_URL, url)
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https"}:
        raise SourceError("invalid_argument", "文章 URL 必须是 http(s)。")
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_ARTICLE_HOSTS:
        raise SourceError(
            "invalid_argument",
            "文章 URL 必须位于 zhibo8.com 域名下。",
            hint="只接受直播吧自身的文章，不抓取第三方页面。",
        )
    if not re.search(r"\.htm(?:l)?$", parsed.path, re.I):
        raise SourceError("invalid_argument", "文章 URL 必须以 .htm 或 .html 结尾。")
    return urllib.parse.urlunsplit(("https", host, parsed.path, parsed.query, ""))


def parse_schedule(page: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    pattern = re.compile(
        r"<li\b([^>]*\bid=[\"']saishi[^>]*)>(.*?)</li>", re.S | re.I
    )
    for match in pattern.finditer(page):
        attrs = _attrs(match.group(1))
        body = match.group(2)
        if attrs.get("data-type") != "football":
            continue
        time_match = re.search(r"<time[^>]*>(.*?)</time>", body, re.S | re.I)
        league_match = re.search(
            r'<span\s+class=["\']_league["\'][^>]*>(.*?)</span>', body, re.S | re.I
        )
        teams_match = re.search(
            r'<span\s+class=["\']_teams["\'][^>]*>(.*?)<span>\s*-\s*</span>(.*?)</span>\s*</b>',
            body,
            re.S | re.I,
        )
        link_match = re.search(r'href=["\']([^"\']*match\d+v[^"\']*\.htm)', body, re.I)
        href = html_lib.unescape(link_match.group(1)) if link_match else None
        if href and href.startswith("//"):
            href = "https:" + href
        elif href and href.startswith("/"):
            href = "https://www.zhibo8.com" + href
        if href:
            href = href.split("?", 1)[0]
        matching_id = re.search(r"saishi(\d+)", attrs.get("id", ""))
        records.append(
            {
                "source": SOURCE,
                "sport": "football",
                "match_id": matching_id.group(1) if matching_id else None,
                "start_time": attrs.get("data-time"),
                "league": _clean(league_match.group(1)) if league_match else None,
                "team_A": _clean(teams_match.group(1)) if teams_match else None,
                "team_B": _clean(teams_match.group(2)) if teams_match else None,
                "live_url": href,
                "label": attrs.get("label"),
            }
        )
    return records


def parse_news(page: str, limit: int | None = None) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in re.finditer(
        r'<a\b([^>]*href=["\']([^"\']+)["\'][^>]*)>(.*?)</a>', page, re.S | re.I
    ):
        attrs = _attrs(match.group(1))
        href = html_lib.unescape(match.group(2))
        if href.startswith("//"):
            href = "https:" + href
        elif href.startswith("/"):
            href = "https://news.zhibo8.com" + href
        parsed = urllib.parse.urlsplit(href)
        if not (parsed.hostname or "").endswith("zhibo8.com"):
            continue
        date_match = re.search(r"/(20\d{2}-\d{2}-\d{2})/([0-9a-f]+)native\.htm", parsed.path, re.I)
        if not date_match:
            continue
        # www 与 news 可能指向同一篇稿件；规范到资讯域名，避免同一文章重复计数。
        canonical = urllib.parse.urlunsplit(("https", "news.zhibo8.com", parsed.path, "", ""))
        if canonical in seen:
            continue
        title = attrs.get("title") or _clean(match.group(3))
        title = re.sub(r"\s+", " ", html_lib.unescape(title)).strip()
        if not title:
            continue
        seen.add(canonical)
        records.append(
            {
                "source": SOURCE,
                "title": title,
                "url": canonical,
                "published_date": date_match.group(1),
                "zhibo8_id": date_match.group(2),
                "category": "足球",
            }
        )
        if limit is not None and len(records) >= limit:
            break
    return records


def parse_article(page: str, url: str) -> dict[str, Any]:
    title_match = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S | re.I)
    if not title_match:
        title_match = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    title = _clean(title_match.group(1)) if title_match else ""
    title = re.sub(r"\s*[-_|｜]\s*直播吧\s*$", "", title).strip()
    content_match = re.search(
        r'<div\b[^>]*\bid=["\']signals["\'][^>]*\bclass=["\'][^"\']*\bcontent\b[^"\']*["\'][^>]*>(.*?)</div>',
        page,
        re.S | re.I,
    )
    if content_match is None:
        # 属性顺序在不同模板中可能互换；限定“同时含 id=signals 与 class=content 的 div”。
        content_match = re.search(
            r'<div\b(?=[^>]*\bid=["\']signals["\'])(?=[^>]*\bclass=["\'][^"\']*\bcontent\b)[^>]*>(.*?)</div>',
            page,
            re.S | re.I,
        )
    if not title or content_match is None:
        raise SourceError(
            "schema_changed",
            "直播吧文章缺少标题或正文容器（div#signals.content）。",
            hint="页面可能改版或返回了风控页；请检查证据快照。",
        )
    content_html = content_match.group(1)
    paragraphs: list[str] = []
    for raw in re.findall(r"<p\b[^>]*>(.*?)</p>", content_html, re.S | re.I):
        text = _clean(raw)
        if text:
            paragraphs.append(text)
    images: list[str] = []
    for src in re.findall(r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']', content_html, re.I):
        src = html_lib.unescape(src)
        if src.startswith("//"):
            src = "https:" + src
        if src.startswith("http"):
            images.append(src)
    meta: dict[str, str] = {}
    for match in re.finditer(r"<meta\b([^>]+)>", page, re.I):
        attrs = _attrs(match.group(1))
        key = (attrs.get("name") or attrs.get("property") or "").lower()
        if key in {"description", "keywords", "article:published_time", "og:title", "weibo:article:create_at"}:
            meta[key] = attrs.get("content", "")
    published_date = None
    date_in_url = re.search(r"/(20\d{2}-\d{2}-\d{2})/", urllib.parse.urlsplit(url).path)
    if date_in_url:
        published_date = date_in_url.group(1)
    return {
        "source": SOURCE,
        "url": url,
        "title": title,
        "published_date_from_url": published_date,
        "published_time": meta.get("article:published_time") or meta.get("weibo:article:create_at"),
        "description": meta.get("description"),
        "keywords": meta.get("keywords"),
        "paragraphs": paragraphs,
        "text": "\n".join(paragraphs),
        "images": images,
    }


class Zhibo8Client:
    def __init__(
        self, http: HttpClient | None = None, recorder: EvidenceRecorder | None = None
    ) -> None:
        self.http = http or HttpClient(default_headers=HEADERS)
        self.recorder = recorder

    def _page(
        self, *, dataset: str, url: str, headers: dict[str, str] | None = None
    ) -> tuple[str, list[dict[str, Any]]]:
        response, entry = fetch_response(
            self.http,
            self.recorder,
            source=SOURCE,
            dataset=dataset,
            url=url,
            headers={**HEADERS, **(headers or {})},
        )
        return _decode_page(response.body, response.headers), [entry] if entry else []

    def schedule(self, date: str | None = None) -> dict[str, Any]:
        """首页可见的足球赛程；date 仅在已取得列表内按 data-time 的日期过滤。"""

        dataset = f"schedule:{date or 'homepage'}"
        try:
            if date:
                from datetime import date as date_type

                date_type.fromisoformat(date)
            page, evidence = self._page(dataset=dataset, url=HOME_URL)
            records = parse_schedule(page)
            total = len(records)
            if date:
                records = [r for r in records if str(r.get("start_time") or "").startswith(date)]
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                coverage={
                    "homepage_football_rows": total,
                    "returned": len(records),
                    "date_filter": date,
                },
                evidence=evidence,
                notes=[
                    "只包含直播吧首页当前展示的足球赛程条目，非全球完整赛程。",
                    "start_time 保留网页 data-time 原值（北京时间本地显示）；未提供历史日期翻页。",
                    "未提供比分/统计字段，不推算比分。",
                ],
            )
        except (SourceError, ValueError) as exc:
            if isinstance(exc, SourceError):
                return failure_envelope(exc, source=SOURCE, dataset=dataset)
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                ok=False,
                status="error",
                error={"code": "invalid_argument", "message": f"日期必须是 YYYY-MM-DD：{exc}"},
            )

    def news(self, limit: int = 50) -> dict[str, Any]:
        dataset = "news:football"
        try:
            if limit < 1 or limit > 500:
                raise SourceError("invalid_argument", "limit 必须在 1 到 500 之间。")
            page, evidence = self._page(dataset=dataset, url=NEWS_URL)
            all_records = parse_news(page)
            records = parse_news(page, limit=limit)
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=records,
                coverage={"homepage_news_links": len(all_records), "returned": len(records)},
                evidence=evidence,
                notes=["资讯列表只提供标题、链接与发布日期；正文需调用 zb article <url> 获取。"],
            )
        except SourceError as exc:
            return failure_envelope(exc, source=SOURCE, dataset=dataset)

    def article(self, url: str) -> dict[str, Any]:
        dataset = "article"
        try:
            canonical = _article_url(url)
            page, evidence = self._page(
                dataset=dataset, url=canonical, headers={"Referer": NEWS_URL}
            )
            article = parse_article(page, canonical)
            return make_envelope(
                source=SOURCE,
                dataset=dataset,
                records=[],
                data=article,
                coverage={
                    "paragraphs": len(article["paragraphs"]),
                    "characters": len(article["text"]),
                    "images": len(article["images"]),
                },
                evidence=evidence,
                notes=[
                    "正文为文章 div#signals.content 内段落文本；新闻叙述不是官方技术统计。",
                    "published_date_from_url 由链接日期得到；published_time 仅在页面元数据提供时存在。",
                ],
            )
        except SourceError as exc:
            return failure_envelope(exc, source=SOURCE, dataset=dataset)
