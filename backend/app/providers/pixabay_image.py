"""Provider Pixabay Image - tìm và tải ảnh chất lượng cao theo API chính thức."""

import logging
import time
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image

from app.core.config import get_settings
from app.providers.base import ProviderError

logger = logging.getLogger(__name__)

PIXABAY_IMAGE_API_URL = "https://pixabay.com/api/"
RATE_LIMIT_PER_MINUTE = 100
PIXABAY_LICENSE = "Pixabay Content License"
_VALID_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


@dataclass
class ImageCandidate:
    source_id: str
    page_url: str
    file_url: str
    width: int
    height: int
    user: str = ""
    license: str = PIXABAY_LICENSE
    attribution: str = ""


def _normalize_orientation(orientation: str) -> str:
    value = (orientation or "all").lower()
    if value in ("vertical", "portrait"):
        return "vertical"
    if value in ("horizontal", "landscape"):
        return "horizontal"
    return "all"


def _validate_image_bytes(raw: bytes) -> None:
    with Image.open(BytesIO(raw)) as img:
        img.verify()


class PixabayImageProvider:
    name = "pixabay_image"

    def __init__(self) -> None:
        self._settings = get_settings()
        self._request_count = 0
        self._window_start = time.time()

    def _rate_limit(self) -> None:
        now = time.time()
        if now - self._window_start >= 60:
            self._window_start = now
            self._request_count = 0
        if self._request_count >= RATE_LIMIT_PER_MINUTE:
            wait_time = 60 - (now - self._window_start)
            if wait_time > 0:
                logger.warning("Pixabay Image rate limit reached, waiting %.1fs", wait_time)
                time.sleep(wait_time)
            self._window_start = time.time()
            self._request_count = 0

    def _check_api_key(self) -> str:
        key = self._settings.pixabay_api_key
        if not key:
            raise ProviderError("Thiếu PIXABAY_API_KEY trong .env")
        return key

    def search(
        self,
        query: str,
        orientation: str = "all",
        per_page: int = 10,
        page: int = 1,
        min_size: int = 720,
    ) -> list[ImageCandidate]:
        self._rate_limit()
        self._request_count += 1

        api_key = self._check_api_key()
        norm_orientation = _normalize_orientation(orientation)
        params = {
            "key": api_key,
            "q": query,
            "image_type": "photo",
            "orientation": norm_orientation,
            "min_width": min_size,
            "min_height": min_size,
            "per_page": max(3, min(per_page, 200)),
            "page": page,
            "safesearch": "true",
        }

        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(PIXABAY_IMAGE_API_URL, params=params)
        except httpx.RequestError as exc:
            raise ProviderError(f"Lỗi kết nối Pixabay Image: {exc}") from exc

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "60"))
            raise ProviderError("Pixabay Image hết hạn mức (429)", retry_after=retry_after)
        if resp.status_code != 200:
            raise ProviderError(f"Pixabay Image lỗi HTTP {resp.status_code}: {resp.text}")

        data = resp.json()
        candidates: list[ImageCandidate] = []
        for hit in data.get("hits", []):
            file_url = hit.get("largeImageURL") or hit.get("webformatURL") or ""
            if not file_url:
                continue
            width = int(hit.get("imageWidth") or hit.get("webformatWidth") or 0)
            height = int(hit.get("imageHeight") or hit.get("webformatHeight") or 0)
            if width < min_size or height < min_size:
                continue
            user = str(hit.get("user") or "Pixabay").strip()
            candidates.append(
                ImageCandidate(
                    source_id=str(hit["id"]),
                    page_url=str(hit.get("pageURL", "")),
                    file_url=file_url,
                    width=width,
                    height=height,
                    user=user,
                    license=PIXABAY_LICENSE,
                    attribution=user,
                )
            )
        return candidates

    def download(self, candidate: ImageCandidate, dest_dir: Path) -> tuple[Path, str, str]:
        self._rate_limit()
        self._request_count += 1

        dest_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(urlparse(candidate.file_url).path).suffix.lower()
        if suffix not in _VALID_IMAGE_EXTS:
            suffix = ".jpg"
        dest_path = dest_dir / f"{self.name}_{candidate.source_id}{suffix}"
        attribution = candidate.user or candidate.attribution or "Pixabay"

        if dest_path.exists() and dest_path.stat().st_size > 0:
            logger.info("Ảnh Pixabay đã tồn tại, dùng lại: %s", dest_path)
            return dest_path, PIXABAY_LICENSE, attribution

        try:
            with httpx.Client(timeout=60.0, follow_redirects=True) as client:
                resp = client.get(candidate.file_url)
                resp.raise_for_status()
            content = resp.content
            _validate_image_bytes(content)
            dest_path.write_bytes(content)
        except (httpx.HTTPError, OSError, Exception) as exc:
            dest_path.unlink(missing_ok=True)
            raise ProviderError(f"Lỗi tải ảnh Pixabay: {exc}") from exc

        logger.info("Đã tải ảnh Pixabay: %s", dest_path)
        return dest_path, PIXABAY_LICENSE, attribution
