"""Provider Pixabay - nguồn clip chính."""

import logging
import time
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.providers.base import ClipCandidate, ProviderBase, ProviderError

logger = logging.getLogger(__name__)

PIXABAY_API_URL = "https://pixabay.com/api/videos/"
RATE_LIMIT_PER_MINUTE = 100


class PixabayProvider(ProviderBase):
    name = "pixabay"

    def __init__(self) -> None:
        self._settings = get_settings()
        self._last_request_time = 0.0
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
                logger.warning("Pixabay rate limit reached, waiting %.1fs", wait_time)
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
        orientation: str = "vertical",
        per_page: int = 10,
        page: int = 1,
        video_type: str | None = "film",
    ) -> list[ClipCandidate]:
        self._rate_limit()
        self._request_count += 1

        api_key = self._check_api_key()
        params: dict[str, str | int] = {
            "key": api_key,
            "q": query,
            "orientation": orientation,
            "per_page": max(3, min(per_page, 200)),
            "page": page,
            "safesearch": "true",
        }
        if video_type:
            params["video_type"] = video_type

        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(PIXABAY_API_URL, params=params)
        except httpx.RequestError as exc:
            raise ProviderError(f"Lỗi kết nối Pixabay: {exc}") from exc

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "60"))
            raise ProviderError("Pixabay hết hạn mức (429)", retry_after=retry_after)
        if resp.status_code != 200:
            raise ProviderError(f"Pixabay lỗi HTTP {resp.status_code}: {resp.text}")

        data = resp.json()
        hits = data.get("hits", [])
        candidates = []
        for hit in hits:
            videos = hit.get("videos", {})
            for quality in ("large", "medium", "small", "tiny"):
                vid = videos.get(quality)
                if vid and vid.get("url"):
                    candidates.append(
                        ClipCandidate(
                            source_id=str(hit["id"]),
                            page_url=hit.get("pageURL", ""),
                            file_url=vid["url"],
                            duration_s=float(hit.get("duration", 0)),
                            width=vid.get("width", 0),
                            height=vid.get("height", 0),
                        )
                    )
                    break
        return candidates

    def download(self, candidate: ClipCandidate, dest_dir: Path) -> Path:
        self._rate_limit()
        self._request_count += 1

        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / f"{self.name}_{candidate.source_id}.mp4"

        if dest_path.exists():
            logger.info("File đã tồn tại, bỏ qua tải: %s", dest_path)
            return dest_path

        try:
            with httpx.Client(timeout=300.0) as client:
                with client.stream("GET", candidate.file_url) as resp:
                    resp.raise_for_status()
                    with open(dest_path, "wb") as f:
                        for chunk in resp.iter_bytes(chunk_size=8192):
                            f.write(chunk)
        except httpx.RequestError as exc:
            if dest_path.exists():
                dest_path.unlink(missing_ok=True)
            raise ProviderError(f"Lỗi tải clip Pixabay: {exc}") from exc

        logger.info("Đã tải clip Pixabay: %s", dest_path)
        return dest_path
