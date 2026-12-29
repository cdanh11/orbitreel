"""Zero-quota YouTube RSS radar and oEmbed reference inspector for explainer styles."""

from __future__ import annotations

import json
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from pydantic import BaseModel

from app.core.config import get_settings
from app.providers.explainer_catalog import ExplainerStyleInfo, load_explainer_catalog

logger = logging.getLogger(__name__)

_ATOM_NS = "http://www.w3.org/2005/Atom"
_YT_NS = "http://www.youtube.com/xml/schemas/2015"
_MEDIA_NS = "http://search.yahoo.com/mrss/"

_TAG_TITLE = f"{{{_ATOM_NS}}}title"
_TAG_ENTRY = f"{{{_ATOM_NS}}}entry"
_TAG_ID = f"{{{_ATOM_NS}}}id"
_TAG_LINK = f"{{{_ATOM_NS}}}link"
_TAG_PUBLISHED = f"{{{_ATOM_NS}}}published"
_TAG_AUTHOR = f"{{{_ATOM_NS}}}author"
_TAG_NAME = f"{{{_ATOM_NS}}}name"
_TAG_YT_VIDEO_ID = f"{{{_YT_NS}}}videoId"
_TAG_MEDIA_GROUP = f"{{{_MEDIA_NS}}}group"
_TAG_MEDIA_DESC = f"{{{_MEDIA_NS}}}description"


class BenchmarkVideoIdea(BaseModel):
    """A benchmark science/3D video idea fetched from a channel's public Atom RSS feed."""

    video_id: str
    title: str
    channel_handle: str
    channel_name: str
    url: str
    published_at: str
    style_slug: str
    summary: str
    suggested_angle: str


# Verified public channel IDs (0 YouTube Data API quota via Atom RSS feeds).
# Each entry maps style_slug -> (handle, channel_name, channel_id).
VERIFIED_STYLE_CHANNELS: dict[str, tuple[str, str, str]] = {
    "kurzgesagt-cosmos": ("@kurzgesagt", "Kurzgesagt – In a Nutshell", "UCsXVk37bltHxD1rDPwtNM8Q"),
    "exploded-3d": ("@Animagraffs", "Animagraffs", "UC8uT9cgJorJPWu7ITLGo9Ww"),
    "blackhole-glsl": ("@ScienceClicEN", "ScienceClic English", "UCWvq4kcdNI1r1jZKFw9TiUA"),
    "llm-transformer-3d": ("@3blue1brown", "3Blue1Brown", "UCYO_jab_esuFRV4b17AJtAw"),
    "branch-hardware-3d": ("@BranchEducation", "Branch Education", "UCdp4_l1vPmpN-gDbUwhaRUQ"),
    "astrum-space-odyssey": ("@astrumspace", "Astrum", "UC-9b7aDP6ZN0coj9-xFnrtw"),
    "lesics-engineering-3d": ("@Lesics", "Lesics", "UCqZQJ4600a9wIfMPbYc60OQ"),
    "teded-editorial-cutout": ("@TEDEd", "TED-Ed", "UCsooa4yRKGN_zEE8iknghZA"),
    "algorithm-manim-canvas": ("@Reducible", "Reducible", "UCK8XIGR5kRidIw2fWqwyHRA"),
    "intuitive-3d-physics": (
        "@EugeneKhutoryansky",
        "Physics Videos by Eugene Khutoryansky",
        "UCJ0yBou72Lz9fqeMXh9mkog",
    ),
    "cellular-bio-3d": ("@corticalstudios", "Cortical Studios", "UCg9M55Rj7LwYZfr90yHJvaw"),
    "nasa-cosmos-sim": ("@NASAGoddard", "NASA Goddard", "UCAY-SMFNfynqz1bdoaV8BeQ"),
    "machine-cutaway-3d": ("@JaredOwen", "Jared Owen", "UCbsfyGlrjrKQC0gbzK0-EiA"),
    "industrial-flow-cutaway": ("@Jaescompany", "JAES Company", "UCb7TkWFn3nyb6XhudxGu5tw"),
    "bio-cellular-micro": (
        "@nucleusmedicalmedia",
        "Nucleus Medical Media",
        "UC85VW73bQLEjs_taFKP7TwQ",
    ),
    "organ-physiology-anim": (
        "@AniMedical-Animations",
        "AniMedical Animations",
        "UCzzt0uN76ZaIb7-4RebaACw",
    ),
    "amerra-medical-3d": ("@Amerra", "Amerra Medical", "UCX_qXJIrDNJ6bt75eCEIF2w"),
}

_DEFAULT_RADAR_SLUGS: tuple[str, ...] = (
    "kurzgesagt-cosmos",
    "exploded-3d",
    "blackhole-glsl",
    "llm-transformer-3d",
    "branch-hardware-3d",
    "astrum-space-odyssey",
    "lesics-engineering-3d",
    "teded-editorial-cutout",
)


def _channel_cache_path() -> Path:
    return Path(get_settings().data_dir) / "yt_channel_ids.json"


def _load_channel_id_cache() -> dict[str, str]:
    cache: dict[str, str] = {
        handle.lower(): cid for handle, _name, cid in VERIFIED_STYLE_CHANNELS.values()
    }
    cache_file = _channel_cache_path()
    if cache_file.is_file():
        try:
            loaded = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for key, val in loaded.items():
                    if isinstance(key, str) and isinstance(val, str) and val.startswith("UC"):
                        cache[key.strip().lower()] = val.strip()
        except Exception as exc:
            logger.warning("Failed reading yt_channel_ids.json", extra={"error": str(exc)})
    return cache


def _save_channel_id_cache(cache: dict[str, str]) -> None:
    cache_file = _channel_cache_path()
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(
            json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
    except Exception as exc:
        logger.warning("Failed writing yt_channel_ids.json", extra={"error": str(exc)})


def _extract_handle(url_or_handle: str) -> str:
    raw = (url_or_handle or "").strip()
    if not raw:
        return ""
    match = re.search(r"/@([A-Za-z0-9._-]+)", raw)
    if match:
        return f"@{match.group(1)}"
    if raw.startswith("@"):
        return raw.split("/")[0]
    return ""


def _resolve_channel_id(handle: str, cache: dict[str, str], timeout_s: float) -> str:
    key = handle.strip().lower()
    if not key:
        return ""
    if key in cache:
        return cache[key]

    try:
        resp = httpx.get(
            f"https://www.youtube.com/{handle}",
            follow_redirects=True,
            timeout=timeout_s,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        if resp.status_code == 200:
            match = re.search(r"channel_id=(UC[A-Za-z0-9_-]+)", resp.text) or re.search(
                r'"externalId":"(UC[A-Za-z0-9_-]+)"', resp.text
            )
            if match:
                cid = match.group(1)
                cache[key] = cid
                _save_channel_id_cache(cache)
                return cid
    except Exception as exc:
        logger.debug("Channel ID lookup failed", extra={"handle": handle, "error": str(exc)})
    return ""


def _clean_summary(raw_desc: str, max_chars: int = 240) -> str:
    lines = [line.strip() for line in (raw_desc or "").splitlines() if line.strip()]
    joined = " ".join(lines)
    if len(joined) <= max_chars:
        return joined
    return joined[: max_chars - 3].rstrip() + "..."


def _fetch_single_channel_rss(
    *,
    style_slug: str,
    handle: str,
    channel_name: str,
    channel_id: str,
    limit: int,
    timeout_s: float,
) -> list[BenchmarkVideoIdea]:
    rss_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        resp = httpx.get(rss_url, timeout=timeout_s, follow_redirects=True)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
    except Exception as exc:
        logger.warning(
            "RSS fetch failed for benchmark channel",
            extra={"handle": handle, "channel_id": channel_id, "error": str(exc)},
        )
        return []

    feed_title = (root.findtext(_TAG_TITLE) or "").strip()
    resolved_name = feed_title or channel_name

    ideas: list[BenchmarkVideoIdea] = []
    for entry in root.findall(_TAG_ENTRY)[:limit]:
        video_id = (entry.findtext(_TAG_YT_VIDEO_ID) or "").strip()
        if not video_id:
            raw_id = (entry.findtext(_TAG_ID) or "").strip()
            if raw_id.startswith("yt:video:"):
                video_id = raw_id.split("yt:video:", 1)[1]
        if not video_id:
            continue

        title = (entry.findtext(_TAG_TITLE) or "").strip()
        published_at = (entry.findtext(_TAG_PUBLISHED) or "").strip()

        video_url = ""
        for link in entry.findall(_TAG_LINK):
            if link.attrib.get("rel", "alternate") == "alternate" and link.attrib.get("href"):
                video_url = link.attrib["href"]
                break
        if not video_url:
            video_url = f"https://www.youtube.com/watch?v={video_id}"

        author_el = entry.find(_TAG_AUTHOR)
        author_name = (
            (author_el.findtext(_TAG_NAME) or "").strip() if author_el is not None else ""
        )
        final_channel_name = author_name or resolved_name

        media_group = entry.find(_TAG_MEDIA_GROUP)
        raw_desc = (
            (media_group.findtext(_TAG_MEDIA_DESC) or "") if media_group is not None else ""
        )
        summary = _clean_summary(raw_desc) or title
        suggested_angle = (
            f"Giải thích trực quan theo phong cách {style_slug}: "
            f"tái dựng cơ chế cốt lõi của '{title}'."
        )

        ideas.append(
            BenchmarkVideoIdea(
                video_id=video_id,
                title=title,
                channel_handle=handle,
                channel_name=final_channel_name,
                url=video_url,
                published_at=published_at,
                style_slug=style_slug,
                summary=summary,
                suggested_angle=suggested_angle,
            )
        )
    return ideas


def fetch_benchmark_rss_ideas(
    style_slugs: list[str] | None = None,
    limit_per_channel: int = 3,
    timeout_s: float = 10.0,
) -> list[BenchmarkVideoIdea]:
    """Fetch recent videos from verified Science/Space/3D YouTube RSS feeds (0 API quota)."""
    target_slugs = style_slugs if style_slugs else list(_DEFAULT_RADAR_SLUGS)
    cache = _load_channel_id_cache()
    catalog_by_slug: dict[str, ExplainerStyleInfo] = {}

    targets: list[tuple[str, str, str, str]] = []
    seen_channels: set[str] = set()

    for slug in target_slugs:
        if slug in VERIFIED_STYLE_CHANNELS:
            handle, name, cid = VERIFIED_STYLE_CHANNELS[slug]
        else:
            if not catalog_by_slug:
                catalog_by_slug = {item.slug: item for item in load_explainer_catalog()}
            style_info = catalog_by_slug.get(slug)
            if not style_info or not style_info.benchmark_url:
                continue
            handle = _extract_handle(style_info.benchmark_url)
            name = style_info.benchmark_channel or handle or slug
            cid = _resolve_channel_id(handle, cache, timeout_s=timeout_s) if handle else ""
            if not cid:
                continue

        if cid in seen_channels:
            continue
        seen_channels.add(cid)
        targets.append((slug, handle, name, cid))

    if not targets:
        return []

    results: list[BenchmarkVideoIdea] = []
    with ThreadPoolExecutor(max_workers=min(6, len(targets))) as pool:
        futures = [
            pool.submit(
                _fetch_single_channel_rss,
                style_slug=slug,
                handle=handle,
                channel_name=name,
                channel_id=cid,
                limit=max(1, limit_per_channel),
                timeout_s=timeout_s,
            )
            for slug, handle, name, cid in targets
        ]
        for future in futures:
            try:
                results.extend(future.result())
            except Exception as exc:
                logger.warning("RSS worker failed", extra={"error": str(exc)})

    results.sort(key=lambda item: item.published_at, reverse=True)
    return results


def _match_catalog_style(
    *,
    author_name: str,
    author_url: str,
    title: str,
    catalog: list[ExplainerStyleInfo],
) -> str:
    if not catalog:
        return ""

    norm_author = author_name.strip().lower()
    norm_handle = _extract_handle(author_url).lower()

    # 1. Exact channel handle or benchmark channel name match
    for item in catalog:
        style_handle = _extract_handle(item.benchmark_url).lower()
        style_channel = item.benchmark_channel.strip().lower()
        if norm_handle and style_handle and norm_handle == style_handle:
            return item.slug
        if norm_author and style_channel and (
            norm_author == style_channel
            or norm_author in style_channel
            or style_channel in norm_author
        ):
            return item.slug

    # 2. Keyword overlap between video title and style metadata
    tokens = {
        tok
        for tok in re.findall(r"[a-z0-9]+", f"{title} {author_name}".lower())
        if len(tok) >= 3
    }
    best_slug = ""
    best_score = -1
    for item in catalog:
        haystack = " ".join(
            [
                item.slug.replace("-", " "),
                item.name,
                item.category,
                item.description,
                *item.best_for,
            ]
        ).lower()
        hay_tokens = set(re.findall(r"[a-z0-9]+", haystack))
        overlap = len(tokens & hay_tokens)
        score = overlap * 10 + (1 if item.is_priority_science else 0)
        if score > best_score:
            best_score = score
            best_slug = item.slug

    return best_slug or catalog[0].slug


def inspect_reference_youtube_url(url: str, timeout_s: float = 10.0) -> dict[str, str]:
    """Inspect a YouTube video URL via oEmbed and match it to the closest explainer style."""
    clean_url = (url or "").strip()
    title = ""
    author_name = ""
    author_url = ""
    thumbnail_url = ""

    if clean_url:
        try:
            resp = httpx.get(
                "https://www.youtube.com/oembed",
                params={"url": clean_url, "format": "json"},
                timeout=timeout_s,
                follow_redirects=True,
            )
            if resp.status_code == 200:
                payload = resp.json()
                if isinstance(payload, dict):
                    title = str(payload.get("title") or "").strip()
                    author_name = str(payload.get("author_name") or "").strip()
                    author_url = str(payload.get("author_url") or "").strip()
                    thumbnail_url = str(payload.get("thumbnail_url") or "").strip()
        except Exception as exc:
            logger.warning(
                "YouTube oEmbed inspection failed",
                extra={"url": clean_url, "error": str(exc)},
            )

    catalog = load_explainer_catalog()
    style_slug = _match_catalog_style(
        author_name=author_name,
        author_url=author_url,
        title=title,
        catalog=catalog,
    )

    return {
        "url": clean_url,
        "title": title,
        "author_name": author_name,
        "author_url": author_url,
        "thumbnail_url": thumbnail_url,
        "style_slug": style_slug,
    }
