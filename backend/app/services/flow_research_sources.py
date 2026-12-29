"""Live multi-source research collector (YouTube Outliers, Google Trends, Reddit, Channel DB)."""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from typing import Literal

import httpx
from googleapiclient.discovery import build
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import ChannelMetricSnapshot, ProductionProject, PublishRecord
from app.publishers.youtube import _load_credentials

logger = logging.getLogger(__name__)

MarketRegion = Literal["US", "JP"]
SignalSource = Literal["youtube_outlier", "google_trends", "reddit_community", "channel_memory"]

_ARCHETYPE_QUERY_HINTS: dict[str, dict[MarketRegion, str]] = {
    "what_if_physics": {
        "US": "physics experiment what if slow motion 3D",
        "JP": "物理 実験 なぜ 3D",
    },
    "impossible_craft_asmr": {
        "US": "satisfying glass metal craft slow motion",
        "JP": "職人 精密 ガラス 木工",
    },
    "sci_fi_micro_story": {
        "US": "3D animated sci fi short film twist",
        "JP": "3D ショートアニメ SF",
    },
    "nature_scale_wonder": {
        "US": "microscopic nature crystal wonder 3D",
        "JP": "ミクロ 自然 結晶 科学",
    },
    "everyday_hidden_world": {
        "US": "how it works inside cutaway mechanism",
        "JP": "仕組み 内部 構造 機械",
    },
    "paradox_mind_bender": {
        "US": "visual physics paradox mind blowing",
        "JP": "パラドックス 錯視 数学",
    },
}


class ResearchSignal(BaseModel):
    signal_id: str
    source: SignalSource
    market_region: MarketRegion
    title: str
    summary: str = ""
    url: str = ""
    query: str = ""
    views: int = 0
    subscribers: int = 0
    outlier_ratio: float = 0.0
    views_per_day: float = 0.0
    engagement_rate: float = 0.0
    published_at: str = ""


class ChannelMemory(BaseModel):
    channel_id: int
    market_region: MarketRegion
    subscribers: int = 0
    total_views: int = 0
    recent_titles: list[str] = Field(default_factory=list)
    top_performing_notes: list[str] = Field(default_factory=list)


class LiveResearchBundle(BaseModel):
    market_region: MarketRegion
    fetched_at: str
    signals: list[ResearchSignal] = Field(default_factory=list)
    channel_memory: ChannelMemory
    source_status: dict[str, str] = Field(default_factory=dict)


def _build_search_query(
    market_region: MarketRegion,
    keyword: str,
    archetype: str | None,
) -> str:
    kw = keyword.strip()
    if kw:
        return kw
    if archetype and archetype in _ARCHETYPE_QUERY_HINTS:
        return _ARCHETYPE_QUERY_HINTS[archetype][market_region]
    return "science physics curiosity 3D" if market_region == "US" else "科学 物理 仕組み 3D"


def fetch_youtube_outliers(
    market_region: MarketRegion,
    *,
    keyword: str = "",
    archetype: str | None = None,
    max_results: int = 6,
) -> tuple[list[ResearchSignal], str]:
    """Query YouTube Data API v3 for recent high-outlier videos in the target market."""
    channel_id = 4 if market_region == "US" else 6
    creds = _load_credentials(channel_id)
    if creds is None:
        return [], f"Chưa kết nối OAuth YouTube kênh {market_region} (channel_id={channel_id})"

    query = _build_search_query(market_region, keyword, archetype)
    lang = "en" if market_region == "US" else "ja"
    published_after = (datetime.now(UTC) - timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ")

    try:
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        search_res = (
            yt.search()
            .list(
                part="snippet",
                q=query,
                type="video",
                order="viewCount",
                publishedAfter=published_after,
                regionCode=market_region,
                relevanceLanguage=lang,
                maxResults=max(1, min(max_results, 10)),
            )
            .execute()
        )
        items = search_res.get("items", [])
        video_ids = [
            it.get("id", {}).get("videoId")
            for it in items
            if it.get("id", {}).get("videoId")
        ]
        if not video_ids:
            return [], f"OK (0 video khớp '{query}')"

        vid_res = (
            yt.videos()
            .list(part="statistics,snippet", id=",".join(video_ids))
            .execute()
        )
        vid_items = vid_res.get("items", [])
        ch_ids = list(
            {
                v.get("snippet", {}).get("channelId")
                for v in vid_items
                if v.get("snippet", {}).get("channelId")
            }
        )
        sub_map: dict[str, int] = {}
        if ch_ids:
            ch_res = yt.channels().list(part="statistics", id=",".join(ch_ids)).execute()
            for ch in ch_res.get("items", []):
                cid = ch.get("id")
                subs = int(ch.get("statistics", {}).get("subscriberCount") or 0)
                if cid:
                    sub_map[cid] = subs

        now = datetime.now(UTC)
        signals: list[ResearchSignal] = []
        for v in vid_items:
            vid = v.get("id", "")
            snip = v.get("snippet", {})
            stats = v.get("statistics", {})
            views = int(stats.get("viewCount") or 0)
            likes = int(stats.get("likeCount") or 0)
            comments = int(stats.get("commentCount") or 0)
            subs = sub_map.get(snip.get("channelId", ""), 0)
            pub_raw = snip.get("publishedAt", "")
            age_days = 1.0
            if pub_raw:
                try:
                    pub_dt = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                    age_days = max(1.0, (now - pub_dt).total_seconds() / 86400.0)
                except ValueError:
                    age_days = 1.0

            outlier_ratio = round(views / max(subs, 500), 2)
            views_per_day = round(views / age_days, 1)
            eng_rate = round(((likes + comments) / max(views, 1)) * 100.0, 2)
            signals.append(
                ResearchSignal(
                    signal_id=f"yt_{vid}",
                    source="youtube_outlier",
                    market_region=market_region,
                    title=str(snip.get("title") or "").strip(),
                    summary=str(snip.get("description") or "")[:220].strip(),
                    url=f"https://www.youtube.com/watch?v={vid}",
                    query=query,
                    views=views,
                    subscribers=subs,
                    outlier_ratio=outlier_ratio,
                    views_per_day=views_per_day,
                    engagement_rate=eng_rate,
                    published_at=pub_raw,
                )
            )

        signals.sort(key=lambda s: (s.outlier_ratio, s.views_per_day), reverse=True)
        return signals, f"OK ({len(signals)} video · '{query}')"
    except Exception as exc:
        logger.warning("YouTube outlier fetch failed (%s): %s", market_region, exc)
        return [], f"Lỗi YouTube API: {type(exc).__name__}"


def fetch_google_trends_rss(
    market_region: MarketRegion,
    *,
    limit: int = 6,
) -> tuple[list[ResearchSignal], str]:
    """Fetch live daily trending topics from Google Trends RSS for US or JP."""
    url = f"https://trends.google.com/trending/rss?geo={market_region}"
    try:
        resp = httpx.get(
            url,
            timeout=8.0,
            headers={"User-Agent": "OrbitReelResearch/1.0"},
            follow_redirects=True,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        signals: list[ResearchSignal] = []
        for idx, item in enumerate(root.findall(".//item")[:limit]):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            traffic = ""
            for child in item:
                if child.tag.endswith("approx_traffic") and child.text:
                    traffic = child.text.strip()
                    break
            if not title:
                continue
            signals.append(
                ResearchSignal(
                    signal_id=f"gt_{market_region.lower()}_{idx}",
                    source="google_trends",
                    market_region=market_region,
                    title=title,
                    summary=f"Google Trends {market_region} ({traffic or 'trending'})",
                    url=link or url,
                    query=market_region,
                    published_at=pub,
                )
            )
        return signals, f"OK ({len(signals)} trend)"
    except Exception as exc:
        logger.warning("Google Trends RSS fetch failed (%s): %s", market_region, exc)
        return [], f"Không lấy được RSS ({type(exc).__name__})"


def fetch_reddit_curiosity_signals(
    market_region: MarketRegion,
    *,
    keyword: str = "",
    limit: int = 6,
) -> tuple[list[ResearchSignal], str]:
    """Fetch high-upvote curiosity & visual science discussions from public Reddit JSON."""
    subreddits = (
        ("Physics", "Damnthatsinteresting", "Satisfyingasfuck")
        if market_region == "US"
        else ("Damnthatsinteresting", "science", "Physics")
    )
    kw = keyword.strip().lower()
    headers = {"User-Agent": "OrbitReelResearch/1.0"}
    signals: list[ResearchSignal] = []

    try:
        with httpx.Client(timeout=8.0, headers=headers, follow_redirects=True) as client:
            for sub in subreddits:
                if len(signals) >= limit:
                    break
                try:
                    resp = client.get(f"https://www.reddit.com/r/{sub}/hot.json?limit=8")
                    if resp.status_code != 200:
                        continue
                    children = resp.json().get("data", {}).get("children", [])
                    for child in children:
                        data = child.get("data", {})
                        if data.get("stickied") or data.get("over_18"):
                            continue
                        title = str(data.get("title") or "").strip()
                        if not title:
                            continue
                        if kw and kw not in title.lower():
                            continue
                        ups = int(data.get("ups") or 0)
                        permalink = str(data.get("permalink") or "")
                        signals.append(
                            ResearchSignal(
                                signal_id=f"rd_{data.get('id', len(signals))}",
                                source="reddit_community",
                                market_region=market_region,
                                title=title[:220],
                                summary=f"r/{sub} · {ups} upvotes",
                                url=f"https://www.reddit.com{permalink}" if permalink else "",
                                query=f"r/{sub}",
                                views=ups,
                            )
                        )
                        if len(signals) >= limit:
                            break
                except Exception:
                    continue
        if not signals:
            return [], "OK (0 bài khớp)"
        return signals, f"OK ({len(signals)} bài thảo luận)"
    except Exception as exc:
        logger.warning("Reddit fetch failed (%s): %s", market_region, exc)
        return [], f"Không lấy được Reddit ({type(exc).__name__})"


def fetch_channel_performance_memory(market_region: MarketRegion) -> tuple[ChannelMemory, str]:
    """Read channel history & recent titles from SQLite to prevent repetition & guide fit."""
    channel_id = 4 if market_region == "US" else 6
    memory = ChannelMemory(channel_id=channel_id, market_region=market_region)
    try:
        with SessionLocal() as session:
            snap = session.scalars(
                select(ChannelMetricSnapshot)
                .where(ChannelMetricSnapshot.channel_id == channel_id)
                .order_by(ChannelMetricSnapshot.synced_at.desc(), ChannelMetricSnapshot.id.desc())
                .limit(1)
            ).first()
            if snap is not None:
                memory.subscribers = int(snap.subscribers or 0)
                memory.total_views = int(snap.total_views or 0)
                memory.top_performing_notes.append(
                    f"Kênh {market_region}: {snap.subscribers} subs · "
                    f"{snap.total_views} views · {snap.watch_hours_365d:.1f}h xem"
                )

            pub_titles = session.scalars(
                select(PublishRecord.title)
                .where(PublishRecord.channel_id == channel_id)
                .order_by(PublishRecord.id.desc())
                .limit(25)
            ).all()
            proj_titles = session.scalars(
                select(ProductionProject.title)
                .where(ProductionProject.channel_id == channel_id)
                .order_by(ProductionProject.id.desc())
                .limit(25)
            ).all()
            seen: set[str] = set()
            merged: list[str] = []
            for raw in [*pub_titles, *proj_titles]:
                clean = (raw or "").strip()
                if clean and clean not in seen:
                    seen.add(clean)
                    merged.append(clean)
            memory.recent_titles = merged[:30]
        return memory, f"OK ({len(memory.recent_titles)} video gần đây)"
    except Exception as exc:
        logger.debug("Channel DB memory unavailable: %s", exc)
        return memory, "Chưa đọc được DB kênh"


def gather_live_research(
    market_region: MarketRegion,
    *,
    keyword: str = "",
    archetype: str | None = None,
) -> LiveResearchBundle:
    """Gather live signals from YouTube Outliers, Google Trends, Reddit, and Channel DB."""
    yt_signals, yt_status = fetch_youtube_outliers(
        market_region,
        keyword=keyword,
        archetype=archetype,
    )
    gt_signals, gt_status = fetch_google_trends_rss(market_region)
    rd_signals, rd_status = fetch_reddit_curiosity_signals(market_region, keyword=keyword)
    memory, db_status = fetch_channel_performance_memory(market_region)

    return LiveResearchBundle(
        market_region=market_region,
        fetched_at=datetime.now(UTC).isoformat(),
        signals=[*yt_signals, *rd_signals, *gt_signals],
        channel_memory=memory,
        source_status={
            "youtube_outlier": yt_status,
            "google_trends": gt_status,
            "reddit_community": rd_status,
            "channel_memory": db_status,
        },
    )
