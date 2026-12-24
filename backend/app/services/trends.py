"""Trend discovery from Google Trends RSS and curated news RSS feeds."""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from html import unescape
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.editorial import is_hard_blocked
from app.models.automation import TrendTopic

logger = logging.getLogger(__name__)

DEFAULT_RSS_FEEDS: dict[str, str] = {
    "https://vnexpress.net/rss/khoa-hoc.rss": "khoa-hoc",
    "https://vnexpress.net/rss/so-hoa.rss": "so-hoa",
    "https://vnexpress.net/rss/suc-khoe.rss": "suc-khoe",
    "https://feeds.bbci.co.uk/news/technology/rss.xml": "technology",
    "https://www.sciencedaily.com/rss/top/technology.xml": "science-tech",
    "https://www3.nhk.or.jp/rss/news/cat0.xml": "jp-news",
}

GOOGLE_TRENDS_RSS_URL = "https://trends.google.com/trending/rss?geo={region}"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _local(tag: str) -> str:
    """Strip an XML namespace from a tag name."""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _clean_text(value: str | None, max_len: int = 600) -> str:
    if not value:
        return ""
    text = _TAG_RE.sub(" ", unescape(value))
    return _WS_RE.sub(" ", text).strip()[:max_len]


def normalize_title(title: str) -> str:
    """Lowercase, whitespace-collapsed key used for deduplication."""
    return _WS_RE.sub(" ", (title or "").strip().lower())


def _child_text(element: ET.Element, name: str) -> str:
    for child in element:
        if _local(child.tag) == name:
            return (child.text or "").strip()
    return ""


def _parse_traffic(raw: str) -> float:
    """Convert '200K+', '2M+', '5,000+' style traffic strings to a float score."""
    text = (raw or "").strip().lower().replace(",", "").replace("+", "")
    if not text:
        return 0.0
    multiplier = 1.0
    if text.endswith("k"):
        multiplier, text = 1_000.0, text[:-1]
    elif text.endswith("m"):
        multiplier, text = 1_000_000.0, text[:-1]
    try:
        return float(text) * multiplier
    except ValueError:
        return 0.0


def _get_xml(url: str, timeout: float) -> ET.Element | None:
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=_HEADERS) as client:
            response = client.get(url)
            response.raise_for_status()
            return ET.fromstring(response.content)
    except Exception as exc:
        logger.info("trend feed unavailable", extra={"url": url, "error": str(exc)[:200]})
        return None


def fetch_google_trends_rss(
    region: str = "VN", limit: int = 15, timeout: float = 10.0
) -> list[dict[str, Any]]:
    """Fetch trending searches for a region; returns [] on any error."""
    root = _get_xml(GOOGLE_TRENDS_RSS_URL.format(region=region.upper()), timeout)
    if root is None:
        return []

    topics: list[dict[str, Any]] = []
    for item in root.iter():
        if _local(item.tag) != "item":
            continue
        title = _clean_text(_child_text(item, "title"), 300)
        if not title:
            continue

        news_title = ""
        news_url = ""
        for child in item:
            if _local(child.tag) == "news_item":
                news_title = _clean_text(_child_text(child, "news_item_title"), 300)
                news_url = _child_text(child, "news_item_url")
                break

        description = _clean_text(_child_text(item, "description"), 600)
        summary = news_title or description
        topics.append(
            {
                "source": "google_trends",
                "region": region.upper(),
                "title": title,
                "summary": summary,
                "url": (news_url or _child_text(item, "link"))[:500],
                "category": "trending-search",
                "score": _parse_traffic(_child_text(item, "approx_traffic")),
            }
        )
        if len(topics) >= limit:
            break
    return topics


def fetch_rss_feed(
    url: str, category: str = "news", limit: int = 10, timeout: float = 10.0
) -> list[dict[str, Any]]:
    """Parse a standard RSS 2.0 or Atom feed; returns [] on any error."""
    root = _get_xml(url, timeout)
    if root is None:
        return []

    topics: list[dict[str, Any]] = []
    for node in root.iter():
        if _local(node.tag) not in {"item", "entry"}:
            continue
        title = _clean_text(_child_text(node, "title"), 300)
        if not title:
            continue

        link = _child_text(node, "link")
        if not link:
            for child in node:
                if _local(child.tag) == "link" and child.attrib.get("href"):
                    link = child.attrib["href"]
                    break
        summary = _clean_text(
            _child_text(node, "description")
            or _child_text(node, "summary")
            or _child_text(node, "content"),
            600,
        )
        region = "GLOBAL"
        if ".vn" in url or "vnexpress" in url:
            region = "VN"
        elif "nhk.or.jp" in url or ".jp/" in url:
            region = "JP"
        elif "sciencedaily.com" in url:
            region = "US"
        topics.append(
            {
                "source": "rss",
                "region": region,
                "title": title,
                "summary": summary,
                "url": link[:500],
                "category": category[:80],
                "score": float(max(1, limit - len(topics))),
            }
        )
        if len(topics) >= limit:
            break
    return topics


def _normalize_feeds(custom_feeds: Iterable[Any] | dict[str, str] | None) -> dict[str, str]:
    if not custom_feeds:
        return {}
    if isinstance(custom_feeds, dict):
        return {str(k): str(v) for k, v in custom_feeds.items()}
    feeds: dict[str, str] = {}
    for entry in custom_feeds:
        if isinstance(entry, str):
            feeds[entry] = "news"
        elif isinstance(entry, (tuple, list)) and entry:
            feeds[str(entry[0])] = str(entry[1]) if len(entry) > 1 else "news"
    return feeds


def _topic_to_dict(topic: TrendTopic) -> dict[str, Any]:
    return {
        "id": topic.id,
        "source": topic.source,
        "region": topic.region,
        "title": topic.title,
        "summary": topic.summary,
        "url": topic.url,
        "category": topic.category,
        "score": topic.score,
        "status": topic.status,
    }


def discover_and_store_trends(
    session: Session,
    regions: Iterable[str] = ("US", "JP", "VN"),
    include_rss: bool = True,
    custom_feeds: Iterable[Any] | dict[str, str] | None = None,
    limit_per_source: int = 10,
) -> dict[str, Any]:
    """Fetch trends, hard-block unsafe spam, deduplicate, and insert clean topics."""
    fetched: list[dict[str, Any]] = []
    for region in regions:
        fetched.extend(fetch_google_trends_rss(region=region, limit=limit_per_source))

    feeds: dict[str, str] = {}
    if include_rss:
        feeds.update(DEFAULT_RSS_FEEDS)
    feeds.update(_normalize_feeds(custom_feeds))
    for url, category in feeds.items():
        fetched.extend(fetch_rss_feed(url, category=category, limit=limit_per_source))

    known = {normalize_title(t) for t in session.scalars(select(TrendTopic.title)).all()}

    added: list[TrendTopic] = []
    blocked_count = 0
    for item in fetched:
        if is_hard_blocked(item.get("title", ""), item.get("summary", "")):
            blocked_count += 1
            logger.info(
                "Blocked unsafe trend topic at Layer 1",
                extra={"title": item.get("title", "")[:120]},
            )
            continue
        key = normalize_title(item["title"])
        if not key or key in known:
            continue
        known.add(key)
        topic = TrendTopic(
            source=item["source"],
            region=item["region"],
            title=item["title"][:300],
            summary=item.get("summary", ""),
            url=item.get("url", ""),
            category=item.get("category", "general"),
            score=float(item.get("score", 0.0)),
        )
        session.add(topic)
        added.append(topic)

    if added:
        session.commit()

    payload: dict[str, Any] = {
        "added": len(added),
        "total_fetched": len(fetched),
        "topics": [_topic_to_dict(t) for t in added],
    }
    if fetched or blocked_count > 0:
        payload["blocked_count"] = blocked_count
    return payload
