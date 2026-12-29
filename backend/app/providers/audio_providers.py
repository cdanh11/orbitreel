"""Multi-source copyright-free audio fetcher (Wikimedia, Openverse, Freesound)."""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

from app.core import ffmpeg as ff
from app.core.config import get_settings
from app.providers.wikimedia import _clean_text, _is_commercial_license, _query_commons_files

logger = logging.getLogger(__name__)

OPENVERSE_AUDIO_API_URL = "https://api.openverse.org/v1/audio/"
FREESOUND_SEARCH_URL = "https://freesound.org/apiv2/search/text/"
_USER_AGENT = "VideoTool/2.0 (https://localhost/video-tool; audio-automation)"
_VALID_AUDIO_EXTS = {".mp3", ".ogg", ".oga", ".wav", ".flac", ".m4a"}
_MAX_AUDIO_BYTES = 35 * 1024 * 1024
_SLUG_RE = re.compile(r"[^a-z0-9]+")


@dataclass
class DownloadedAudio:
    path: Path
    title: str
    mood: str
    duration_s: float
    license: str
    source: str


def _safe_slug(text: str, fallback: str = "track") -> str:
    cleaned = _SLUG_RE.sub("_", (text or "").lower()).strip("_")
    return (cleaned[:48] or fallback).strip("_") or fallback


def _transcode_to_mp3(src_path: Path, mp3_path: Path, max_duration_s: float = 90.0) -> float:
    """Convert any downloaded audio (.ogg/.wav/.flac/.mp3) to uniform stereo 44.1kHz 192k MP3."""
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        "-i",
        str(src_path),
        "-t",
        f"{max_duration_s:.1f}",
        "-vn",
        "-ac",
        "2",
        "-ar",
        "44100",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "192k",
        str(mp3_path),
    ]
    ff.run_ffmpeg(args, timeout=180)
    return ff.audio_duration(mp3_path)


def _download_and_validate(
    url: str,
    title: str,
    mood: str,
    license_str: str,
    source_name: str,
    dest_dir: Path,
    min_duration_s: float = 15.0,
) -> DownloadedAudio | None:
    ext = Path(urlparse(url).path).suffix.lower()
    if ext not in _VALID_AUDIO_EXTS:
        ext = ".ogg"

    dest_dir.mkdir(parents=True, exist_ok=True)
    slug = _safe_slug(title, source_name)
    unique = uuid.uuid4().hex[:6]
    tmp_path = dest_dir / f".tmp_{source_name}_{slug}_{unique}{ext}"
    mp3_path = dest_dir / f"{source_name}_{slug}_{unique}.mp3"

    headers = {"User-Agent": _USER_AGENT}
    try:
        with httpx.Client(timeout=60.0, follow_redirects=True) as client:
            with client.stream("GET", url, headers=headers) as resp:
                resp.raise_for_status()
                total = 0
                with open(tmp_path, "wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=16384):
                        total += len(chunk)
                        if total > _MAX_AUDIO_BYTES:
                            raise ValueError("Audio file exceeds max limit")
                        f.write(chunk)
        dur = _transcode_to_mp3(tmp_path, mp3_path)
        if dur < min_duration_s:
            mp3_path.unlink(missing_ok=True)
            return None
        return DownloadedAudio(
            path=mp3_path,
            title=title or mp3_path.stem,
            mood=mood,
            duration_s=dur,
            license=license_str,
            source=source_name,
        )
    except Exception as exc:
        logger.debug("Bỏ qua audio %s (%s): %s", url, source_name, exc)
        mp3_path.unlink(missing_ok=True)
        return None
    finally:
        tmp_path.unlink(missing_ok=True)


def _search_wikimedia_audio(query: str, limit: int = 8) -> list[dict[str, str]]:
    pages = _query_commons_files(f"{query} filetype:audio", limit=max(12, limit * 2), offset=0)
    results: list[dict[str, str]] = []
    for page_obj in pages:
        infos = page_obj.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        mime = str(info.get("mime") or "").lower()
        file_url = str(info.get("url") or "")
        ext = Path(urlparse(file_url).path).suffix.lower()
        if not (mime.startswith("audio/") or mime == "application/ogg" or ext in _VALID_AUDIO_EXTS):
            continue
        size_bytes = int(info.get("size") or 0)
        if size_bytes <= 10_000 or size_bytes > _MAX_AUDIO_BYTES:
            continue
        dur = float(info.get("duration") or 0.0)
        if dur and dur < 15.0:
            continue

        meta = info.get("extmetadata") or {}
        lic = _clean_text((meta.get("LicenseShortName") or {}).get("value"))
        if not _is_commercial_license(lic):
            continue
        raw_title = str(page_obj.get("title") or "").replace("File:", "").rsplit(".", 1)[0]
        results.append(
            {
                "url": file_url,
                "title": raw_title or query,
                "license": lic or "Wikimedia Commons Free License",
                "source": "wikimedia",
            }
        )
        if len(results) >= limit:
            break
    return results


def _search_openverse_audio(query: str, limit: int = 8) -> list[dict[str, str]]:
    params: dict[str, str | int] = {
        "q": query,
        "license_type": "commercial,modification",
        "page_size": max(3, min(limit, 20)),
        "page": 1,
    }
    headers = {"User-Agent": _USER_AGENT}
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        resp = client.get(OPENVERSE_AUDIO_API_URL, params=params, headers=headers)
    if resp.status_code != 200:
        return []
    results: list[dict[str, str]] = []
    for item in resp.json().get("results", []):
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        dur_ms = int(item.get("duration") or 0)
        if dur_ms and dur_ms < 15_000:
            continue
        lic = str(item.get("license") or "cc0").upper()
        ver = str(item.get("license_version") or "").strip()
        lic_label = f"CC0 {ver}".strip() if lic == "CC0" else f"CC {lic} {ver}".strip()
        results.append(
            {
                "url": url,
                "title": str(item.get("title") or query).strip(),
                "license": lic_label,
                "source": "openverse",
            }
        )
        if len(results) >= limit:
            break
    return results


def _search_freesound_audio(query: str, limit: int = 8) -> list[dict[str, str]]:
    api_key = getattr(get_settings(), "freesound_api_key", "") or ""
    if not api_key:
        return []
    params: dict[str, str | int] = {
        "query": query,
        "filter": 'license:("Creative Commons 0" OR "Attribution") duration:[15 TO 180]',
        "fields": "id,name,duration,license,previews",
        "page_size": max(3, min(limit, 15)),
        "token": api_key,
    }
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        resp = client.get(FREESOUND_SEARCH_URL, params=params)
    if resp.status_code != 200:
        return []
    results: list[dict[str, str]] = []
    for item in resp.json().get("results", []):
        previews = item.get("previews") or {}
        url = previews.get("preview-hq-mp3") or previews.get("preview-lq-mp3")
        if not url:
            continue
        results.append(
            {
                "url": str(url),
                "title": str(item.get("name") or query).strip(),
                "license": str(item.get("license") or "Freesound CC"),
                "source": "freesound",
            }
        )
        if len(results) >= limit:
            break
    return results


def fetch_dynamic_audio(
    query: str,
    mood: str,
    dest_dir: Path,
    min_duration_s: float = 15.0,
    limit: int = 1,
) -> list[DownloadedAudio]:
    """Fetch copyright-free music/nature audio dynamically from Freesound, Wikimedia, Openverse."""
    clean_query = (query or "").strip() or "ambient nature stream"
    mood_dir = dest_dir / (mood or "healing").strip().lower()

    searchers = [
        ("freesound", _search_freesound_audio),
        ("wikimedia", _search_wikimedia_audio),
        ("openverse", _search_openverse_audio),
    ]

    downloaded: list[DownloadedAudio] = []
    seen_urls: set[str] = set()

    for name, fn in searchers:
        if len(downloaded) >= limit:
            break
        try:
            items = fn(clean_query, limit=max(5, limit * 3))
        except Exception as exc:
            logger.debug("Audio search %s lỗi (%s): %s", name, clean_query, exc)
            continue

        for item in items:
            url = item["url"]
            if url in seen_urls:
                continue
            seen_urls.add(url)
            res = _download_and_validate(
                url=url,
                title=item["title"],
                mood=mood,
                license_str=item["license"],
                source_name=item["source"],
                dest_dir=mood_dir,
                min_duration_s=min_duration_s,
            )
            if res is not None:
                downloaded.append(res)
                logger.info("Đã tải audio sạch bản quyền [%s]: %s", res.source, res.path.name)
                if len(downloaded) >= limit:
                    break

    return downloaded
