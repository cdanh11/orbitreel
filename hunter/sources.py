"""Source adapters for collecting raw viral, science, and curated signals."""

from __future__ import annotations

import logging
import os
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable
from urllib.parse import urlparse

import httpx

from hunter.schema import RawSignal

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "OrbitReel-ContentHunter/1.0 (+https://orbitreel.local)"


@runtime_checkable
class SourceAdapter(Protocol):
    """Protocol implemented by all content hunter source adapters."""

    name: str

    def fetch(self, *, market: Literal["US", "JP"] = "US", limit: int = 20) -> list[RawSignal]:
        """Fetch normalized RawSignal items for the requested market."""
        ...


class YouTubeOutlierAdapter:
    """YouTube Data API v3 outlier detector (views / max(subs, 1000) >= 3.0)."""

    name = "youtube_outlier"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        min_outlier_ratio: float = 3.0,
        query: str = "satisfying physics simulation OR 3d explainer",
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("YOUTUBE_API_KEY")
        self.min_outlier_ratio = min_outlier_ratio
        self.query = query
        self._client = client

    def fetch(self, *, market: Literal["US", "JP"] = "US", limit: int = 20) -> list[RawSignal]:
        if not self.api_key:
            return []

        region = "JP" if market == "JP" else "US"
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=15.0)
        try:
            search_resp = client.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={
                    "part": "snippet",
                    "type": "video",
                    "order": "viewCount",
                    "maxResults": min(max(limit, 1), 25),
                    "regionCode": region,
                    "q": self.query,
                    "key": self.api_key,
                },
            )
            search_resp.raise_for_status()
            items = search_resp.json().get("items", [])
            if not items:
                return []

            video_ids = [
                it["id"]["videoId"] for it in items if it.get("id", {}).get("videoId")
            ]
            channel_ids = list(
                {
                    it["snippet"]["channelId"]
                    for it in items
                    if it.get("snippet", {}).get("channelId")
                }
            )
            if not video_ids:
                return []

            vid_resp = client.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={
                    "part": "statistics",
                    "id": ",".join(video_ids),
                    "key": self.api_key,
                },
            )
            vid_resp.raise_for_status()
            views_by_vid = {
                v["id"]: int(v.get("statistics", {}).get("viewCount", 0))
                for v in vid_resp.json().get("items", [])
            }

            subs_by_ch: dict[str, int] = {}
            if channel_ids:
                ch_resp = client.get(
                    "https://www.googleapis.com/youtube/v3/channels",
                    params={
                        "part": "statistics",
                        "id": ",".join(channel_ids),
                        "key": self.api_key,
                    },
                )
                ch_resp.raise_for_status()
                subs_by_ch = {
                    c["id"]: int(c.get("statistics", {}).get("subscriberCount", 0))
                    for c in ch_resp.json().get("items", [])
                }

            signals: list[RawSignal] = []
            for it in items:
                vid = it.get("id", {}).get("videoId")
                snippet = it.get("snippet", {})
                ch_id = snippet.get("channelId", "")
                if not vid:
                    continue
                views = views_by_vid.get(vid, 0)
                subs = subs_by_ch.get(ch_id, 0)
                ratio = views / max(subs, 1000)
                if ratio < self.min_outlier_ratio:
                    continue
                pub_raw = snippet.get("publishedAt")
                pub_dt = (
                    datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                    if isinstance(pub_raw, str)
                    else None
                )
                signals.append(
                    RawSignal(
                        signal_id=f"yt:{vid}",
                        source=self.name,
                        title=snippet.get("title", ""),
                        url=f"https://www.youtube.com/watch?v={vid}",
                        summary=snippet.get("description", "")[:400],
                        author_or_channel=snippet.get("channelTitle", ""),
                        published_at=pub_dt,
                        views=views,
                        subscribers=subs,
                        outlier_ratio=round(ratio, 2),
                        tags=["youtube", "outlier"],
                        market=market,
                    )
                )
            return signals[:limit]
        except httpx.HTTPError as exc:
            logger.warning("YouTubeOutlierAdapter HTTP error: %s", exc)
            return []
        finally:
            if owns_client:
                client.close()


class RedditJsonAdapter:
    """Public Reddit .json feed adapter for simulation, science & curiosity subreddits."""

    name = "reddit_json"
    DEFAULT_SUBREDDITS: tuple[str, ...] = (
        "Simulated",
        "oddlysatisfying",
        "dataisbeautiful",
        "interestingasfuck",
        "todayilearned",
        "explainlikeimfive",
        "Damnthatsinteresting",
        "askscience",
        "physicsgifs",
    )

    def __init__(
        self,
        *,
        subreddits: Sequence[str] | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.subreddits = tuple(subreddits) if subreddits else self.DEFAULT_SUBREDDITS
        self._client = client

    def fetch(self, *, market: Literal["US", "JP"] = "US", limit: int = 20) -> list[RawSignal]:
        per_sub = max(1, (limit + len(self.subreddits) - 1) // len(self.subreddits))
        owns_client = self._client is None
        client = self._client or httpx.Client(
            timeout=15.0,
            headers={"User-Agent": DEFAULT_USER_AGENT},
        )
        signals: list[RawSignal] = []
        try:
            for sub in self.subreddits:
                try:
                    resp = client.get(
                        f"https://www.reddit.com/r/{sub}/hot.json",
                        params={"limit": per_sub},
                    )
                    resp.raise_for_status()
                    children = resp.json().get("data", {}).get("children", [])
                except (httpx.HTTPError, ValueError) as exc:
                    logger.warning("RedditJsonAdapter failed for r/%s: %s", sub, exc)
                    continue

                for child in children:
                    post = child.get("data", {})
                    if post.get("stickied") or post.get("over_18"):
                        continue
                    post_id = post.get("id", "")
                    permalink = post.get("permalink", "")
                    created_utc = post.get("created_utc")
                    pub_dt = (
                        datetime.fromtimestamp(float(created_utc), tz=UTC)
                        if created_utc
                        else None
                    )
                    signals.append(
                        RawSignal(
                            signal_id=f"reddit:{sub}:{post_id}",
                            source=f"reddit:r/{sub}",
                            title=post.get("title", ""),
                            url=f"https://www.reddit.com{permalink}" if permalink else None,
                            summary=str(post.get("selftext", ""))[:400],
                            author_or_channel=post.get("author", ""),
                            published_at=pub_dt,
                            upvotes=int(post.get("score", 0)),
                            comments=int(post.get("num_comments", 0)),
                            tags=["reddit", sub.lower()],
                            market=market,
                        )
                    )
            return signals[:limit]
        finally:
            if owns_client:
                client.close()


class TrendsAndScienceAdapter:
    """Google Trends RSS, Hacker News top stories, and Science/Curiosity RSS adapter."""

    name = "trends_and_science"
    DEFAULT_CURIOSITY_RSS_URLS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
        (
            "quanta_science",
            "https://api.quantamagazine.org/feed/",
            ("science", "curiosity", "quanta"),
        ),
        (
            "sciencedaily_offbeat",
            "https://www.sciencedaily.com/rss/strange_offbeat.xml",
            ("science", "weird_fact", "curiosity"),
        ),
    )

    def __init__(
        self,
        *,
        hn_limit: int = 5,
        science_rss_url: str = "https://en.wikipedia.org/w/api.php?action=featuredfeed&feed=featured&feedformat=rss",
        curiosity_rss_urls: Sequence[tuple[str, str, tuple[str, ...]]] | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.hn_limit = hn_limit
        self.science_rss_url = science_rss_url
        self.curiosity_rss_urls = (
            tuple(curiosity_rss_urls)
            if curiosity_rss_urls is not None
            else self.DEFAULT_CURIOSITY_RSS_URLS
        )
        self._client = client

    def _parse_rss(
        self, xml_text: str, *, source: str, market: Literal["US", "JP"], tags: list[str]
    ) -> list[RawSignal]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as exc:
            logger.warning("RSS parse error for %s: %s", source, exc)
            return []

        signals: list[RawSignal] = []
        for idx, item in enumerate(root.findall(".//item")):
            title = (item.findtext("title") or "").strip()
            if not title:
                continue
            link = (item.findtext("link") or "").strip() or None
            desc = (item.findtext("description") or "").strip()[:400]
            signals.append(
                RawSignal(
                    signal_id=f"{source}:{idx}:{abs(hash(title)) % 100000}",
                    source=source,
                    title=title,
                    url=link,
                    summary=desc,
                    tags=list(tags),
                    market=market,
                )
            )
        return signals

    def fetch(self, *, market: Literal["US", "JP"] = "US", limit: int = 20) -> list[RawSignal]:
        geo = "JP" if market == "JP" else "US"
        owns_client = self._client is None
        client = self._client or httpx.Client(
            timeout=15.0,
            headers={"User-Agent": DEFAULT_USER_AGENT},
        )
        signals: list[RawSignal] = []
        try:
            # 1. Google Trends RSS
            try:
                tr_resp = client.get(
                    "https://trends.google.com/trending/rss",
                    params={"geo": geo},
                )
                tr_resp.raise_for_status()
                signals.extend(
                    self._parse_rss(
                        tr_resp.text,
                        source="google_trends",
                        market=market,
                        tags=["trends", geo.lower()],
                    )
                )
            except httpx.HTTPError as exc:
                logger.warning("Google Trends RSS error: %s", exc)

            # 2. Hacker News top stories
            try:
                hn_resp = client.get("https://hacker-news.firebaseio.com/v0/topstories.json")
                hn_resp.raise_for_status()
                story_ids = hn_resp.json()[: self.hn_limit]
                for sid in story_ids:
                    item_resp = client.get(
                        f"https://hacker-news.firebaseio.com/v0/item/{sid}.json"
                    )
                    item_resp.raise_for_status()
                    story = item_resp.json() or {}
                    title = story.get("title", "").strip()
                    if not title:
                        continue
                    signals.append(
                        RawSignal(
                            signal_id=f"hn:{sid}",
                            source="hacker_news",
                            title=title,
                            url=story.get("url")
                            or f"https://news.ycombinator.com/item?id={sid}",
                            author_or_channel=story.get("by", ""),
                            upvotes=int(story.get("score", 0)),
                            comments=int(story.get("descendants", 0)),
                            tags=["hacker_news", "tech"],
                            market=market,
                        )
                    )
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("Hacker News error: %s", exc)

            # 3. Science / Wikipedia RSS
            try:
                sci_resp = client.get(self.science_rss_url)
                sci_resp.raise_for_status()
                signals.extend(
                    self._parse_rss(
                        sci_resp.text,
                        source="science_rss",
                        market=market,
                        tags=["science", "wikipedia"],
                    )
                )
            except httpx.HTTPError as exc:
                logger.warning("Science RSS error: %s", exc)

            # 4. Weird-science / curiosity RSS endpoints
            for src_name, rss_url, rss_tags in self.curiosity_rss_urls:
                try:
                    cur_resp = client.get(rss_url)
                    cur_resp.raise_for_status()
                    signals.extend(
                        self._parse_rss(
                            cur_resp.text,
                            source=src_name,
                            market=market,
                            tags=list(rss_tags),
                        )
                    )
                except httpx.HTTPError as exc:
                    logger.warning("Curiosity RSS error (%s): %s", src_name, exc)

            return signals[:limit]
        finally:
            if owns_client:
                client.close()


class CuratedSocialDropAdapter:
    """Ingests user-supplied FB/IG/X URLs + notes cleanly without browser scraping."""

    name = "curated_social_drop"

    def __init__(self, drops: Sequence[dict[str, Any]] | None = None) -> None:
        self._drops = list(drops) if drops else []

    @staticmethod
    def _detect_platform(url: str) -> str:
        host = urlparse(url).netloc.lower()
        if "facebook.com" in host or "fb.watch" in host:
            return "fb"
        if "instagram.com" in host:
            return "ig"
        if "x.com" in host or "twitter.com" in host:
            return "x"
        return "web"

    def ingest_drop(
        self,
        *,
        url: str,
        notes: str = "",
        title: str | None = None,
        market: Literal["US", "JP"] = "US",
        tags: list[str] | None = None,
    ) -> RawSignal:
        """Convert a single user-supplied URL + notes into a RawSignal."""
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"Invalid drop URL: {url!r}")
        platform = self._detect_platform(url)
        clean_notes = notes.strip()
        derived_title = (title or "").strip() or (
            clean_notes[:100] if clean_notes else f"Curated {platform.upper()} drop"
        )
        merged_tags = sorted({platform, "curated", *(tags or [])})
        return RawSignal(
            signal_id=f"drop:{platform}:{abs(hash((url, clean_notes))) % 10**9}",
            source=self.name,
            title=derived_title,
            url=url,
            summary=clean_notes,
            tags=merged_tags,
            market=market,
            raw_meta={"platform": platform},
        )

    def ingest_file(
        self, path: Path, *, market: Literal["US", "JP"] = "US"
    ) -> list[RawSignal]:
        """Load curated drops from a pipe-delimited text file (`url | notes`)."""
        signals: list[RawSignal] = []
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if "|" in line:
                url_part, notes_part = line.split("|", 1)
                signals.append(
                    self.ingest_drop(
                        url=url_part.strip(), notes=notes_part.strip(), market=market
                    )
                )
            else:
                signals.append(self.ingest_drop(url=line, market=market))
        return signals

    def fetch(self, *, market: Literal["US", "JP"] = "US", limit: int = 20) -> list[RawSignal]:
        signals: list[RawSignal] = []
        for item in self._drops[:limit]:
            signals.append(
                self.ingest_drop(
                    url=item["url"],
                    notes=item.get("notes", ""),
                    title=item.get("title"),
                    market=item.get("market", market),
                    tags=item.get("tags"),
                )
            )
        return signals
