"""Provider Wikimedia Commons - ảnh & video CC0/CC-BY/Public Domain miễn phí không cần key."""

from __future__ import annotations

import logging
import re
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image

from app.providers.base import ClipCandidate, ProviderBase, ProviderError
from app.providers.pixabay_image import ImageCandidate

logger = logging.getLogger(__name__)

COMMONS_API_URL = "https://commons.wikimedia.org/w/api.php"
_USER_AGENT = "VideoTool/2.0 (https://localhost/video-tool; media-automation)"
_VALID_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
_VALID_VIDEO_EXTS = {".mp4", ".webm", ".mov"}
_MAX_VIDEO_BYTES = 45 * 1024 * 1024
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_EXCLUDE_COMMONS_TERMS = (
    "cira",
    "noaa",
    "radar",
    "satellite",
    "goes-",
    "goes16",
    "goes18",
    "himawari",
    "diagram",
    "chart",
    "map",
    "graph",
    "screenshot",
    "infrared",
)


def _is_excluded_commons_item(page_obj: dict, file_url: str) -> bool:
    haystack = f"{page_obj.get('title', '')} {file_url}".lower()
    return any(term in haystack for term in _EXCLUDE_COMMONS_TERMS)


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    return _HTML_TAG_RE.sub("", str(raw)).strip()


def _is_commercial_license(license_short: str) -> bool:
    lic = (license_short or "").strip().lower()
    if not lic:
        return False
    # Exclude non-commercial or no-derivatives licenses for commercial safety
    if "nc" in lic or "nd" in lic or "fair use" in lic or "copyrighted" in lic:
        return False
    return any(
        token in lic
        for token in ("cc0", "cc-by", "cc by", "public domain", "pd", "gfdl", "mit", "bsd")
    )


def _query_commons_files(
    query: str,
    limit: int = 20,
    offset: int = 0,
) -> list[dict]:
    params: dict[str, str | int] = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": 6,
        "gsrsearch": query,
        "gsrlimit": max(5, min(limit, 50)),
        "gsroffset": max(0, offset),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
    }
    headers = {"User-Agent": _USER_AGENT}
    try:
        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            resp = client.get(COMMONS_API_URL, params=params, headers=headers)
    except httpx.RequestError as exc:
        raise ProviderError(f"Lỗi kết nối Wikimedia Commons: {exc}") from exc

    if resp.status_code == 429:
        retry_after = int(resp.headers.get("Retry-After", "60"))
        raise ProviderError("Wikimedia Commons hết hạn mức (429)", retry_after=retry_after)
    if resp.status_code != 200:
        raise ProviderError(f"Wikimedia Commons lỗi HTTP {resp.status_code}")

    pages = (resp.json().get("query") or {}).get("pages") or {}
    return list(pages.values())


class WikimediaImageProvider:
    name = "wikimedia_image"

    def search(
        self,
        query: str,
        orientation: str = "all",
        per_page: int = 10,
        page: int = 1,
        min_size: int = 720,
    ) -> list[ImageCandidate]:
        offset = (max(1, page) - 1) * max(1, per_page)
        pages = _query_commons_files(
            f"{query} filetype:bitmap", limit=max(15, per_page * 2), offset=offset
        )
        norm_ori = (orientation or "all").lower()

        candidates: list[ImageCandidate] = []
        for page_obj in pages:
            infos = page_obj.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            mime = str(info.get("mime") or "").lower()
            if not mime.startswith("image/") or "svg" in mime or "tiff" in mime or "gif" in mime:
                continue
            width = int(info.get("width") or 0)
            height = int(info.get("height") or 0)
            if min(width, height) < min_size:
                continue
            if norm_ori in ("vertical", "portrait") and width > height * 1.05:
                continue
            if norm_ori in ("horizontal", "landscape") and height > width * 1.05:
                continue

            meta = info.get("extmetadata") or {}
            lic = _clean_text((meta.get("LicenseShortName") or {}).get("value"))
            if not _is_commercial_license(lic):
                continue

            file_url = str(info.get("url") or "")
            if not file_url or _is_excluded_commons_item(page_obj, file_url):
                continue
            artist = _clean_text((meta.get("Artist") or {}).get("value"))
            attr = f"{artist} (Wikimedia Commons)" if artist else "Wikimedia Commons"
            candidates.append(
                ImageCandidate(
                    source_id=str(page_obj.get("pageid") or ""),
                    page_url=str(info.get("descriptionurl") or ""),
                    file_url=file_url,
                    width=width,
                    height=height,
                    user=artist,
                    license=lic or "Wikimedia Commons Free License",
                    attribution=attr[:280],
                )
            )
            if len(candidates) >= per_page:
                break
        return candidates

    def download(self, candidate: ImageCandidate, dest_dir: Path) -> tuple[Path, str, str]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(urlparse(candidate.file_url).path).suffix.lower()
        if suffix not in _VALID_IMAGE_EXTS:
            suffix = ".jpg"
        dest_path = dest_dir / f"{self.name}_{candidate.source_id}{suffix}"

        if dest_path.exists() and dest_path.stat().st_size > 0:
            return dest_path, candidate.license, candidate.attribution

        headers = {"User-Agent": _USER_AGENT}
        try:
            with httpx.Client(timeout=30.0, follow_redirects=True) as client:
                resp = client.get(candidate.file_url, headers=headers)
                resp.raise_for_status()
                raw = resp.content
        except httpx.RequestError as exc:
            raise ProviderError(f"Lỗi tải ảnh Wikimedia: {exc}") from exc
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"Wikimedia lỗi tải ảnh HTTP {exc.response.status_code}") from exc

        try:
            with Image.open(BytesIO(raw)) as img:
                img.verify()
        except Exception as exc:
            raise ProviderError(f"Ảnh Wikimedia không hợp lệ: {exc}") from exc

        dest_path.write_bytes(raw)
        logger.info("Đã tải ảnh Wikimedia: %s", dest_path)
        return dest_path, candidate.license, candidate.attribution


class WikimediaVideoProvider(ProviderBase):
    name = "wikimedia"

    def search(
        self, query: str, orientation: str = "vertical", per_page: int = 10, page: int = 1
    ) -> list[ClipCandidate]:
        offset = (max(1, page) - 1) * max(1, per_page)
        pages = _query_commons_files(
            f"{query} filetype:video", limit=max(15, per_page * 2), offset=offset
        )
        norm_ori = (orientation or "all").lower()

        candidates: list[ClipCandidate] = []
        for page_obj in pages:
            infos = page_obj.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            mime = str(info.get("mime") or "").lower()
            file_url = str(info.get("url") or "")
            ext = Path(urlparse(file_url).path).suffix.lower()
            if not (mime.startswith("video/") or ext in _VALID_VIDEO_EXTS):
                continue
            if _is_excluded_commons_item(page_obj, file_url):
                continue

            size_bytes = int(info.get("size") or 0)
            if size_bytes <= 0 or size_bytes > _MAX_VIDEO_BYTES:
                continue

            width = int(info.get("width") or 0)
            height = int(info.get("height") or 0)
            if width < 480 or height < 480:
                continue
            if norm_ori in ("vertical", "portrait") and width > height:
                continue
            if norm_ori in ("horizontal", "landscape") and height > width:
                continue

            meta = info.get("extmetadata") or {}
            lic = _clean_text((meta.get("LicenseShortName") or {}).get("value"))
            if not _is_commercial_license(lic):
                continue

            duration = float(info.get("duration") or 10.0)
            candidates.append(
                ClipCandidate(
                    source_id=str(page_obj.get("pageid") or ""),
                    page_url=str(info.get("descriptionurl") or ""),
                    file_url=file_url,
                    duration_s=duration,
                    width=width,
                    height=height,
                )
            )
            if len(candidates) >= per_page:
                break
        return candidates

    def download(self, candidate: ClipCandidate, dest_dir: Path) -> Path:
        dest_dir.mkdir(parents=True, exist_ok=True)
        ext = Path(urlparse(candidate.file_url).path).suffix.lower()
        if ext not in _VALID_VIDEO_EXTS:
            ext = ".webm"
        dest_path = dest_dir / f"{self.name}_{candidate.source_id}{ext}"

        if dest_path.exists() and dest_path.stat().st_size > 0:
            return dest_path

        headers = {"User-Agent": _USER_AGENT}
        try:
            with httpx.Client(timeout=180.0, follow_redirects=True) as client:
                with client.stream("GET", candidate.file_url, headers=headers) as resp:
                    resp.raise_for_status()
                    with open(dest_path, "wb") as f:
                        for chunk in resp.iter_bytes(chunk_size=16384):
                            f.write(chunk)
        except Exception as exc:
            dest_path.unlink(missing_ok=True)
            raise ProviderError(f"Lỗi tải video Wikimedia: {exc}") from exc

        logger.info("Đã tải video Wikimedia: %s", dest_path)
        return dest_path
