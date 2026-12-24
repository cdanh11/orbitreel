"""Provider Pexels - chỉ chạy khi có API key, không crawl."""

import logging
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.providers.base import ClipCandidate, ProviderBase, ProviderError

logger = logging.getLogger(__name__)

PEXELS_API_URL = "https://api.pexels.com/videos/search"
RATE_LIMIT_PER_HOUR = 200


class PexelsProvider(ProviderBase):
    name = "pexels"

    def __init__(self) -> None:
        self._settings = get_settings()
        self._request_count = 0
        self._window_start = 0.0

    def _rate_limit(self) -> None:
        import time

        now = time.time()
        if now - self._window_start >= 3600:
            self._window_start = now
            self._request_count = 0
        if self._request_count >= RATE_LIMIT_PER_HOUR:
            wait_time = 3600 - (now - self._window_start)
            if wait_time > 0:
                logger.warning("Pexels rate limit reached, waiting %.1fs", wait_time)
                time.sleep(wait_time)
            self._window_start = time.time()
            self._request_count = 0

    def _check_api_key(self) -> str:
        key = self._settings.pexels_api_key
        if not key:
            raise ProviderError("Thiếu PEXELS_API_KEY trong .env - provider Pexels không hoạt động")
        return key

    def search(
        self, query: str, orientation: str = "vertical", per_page: int = 10, page: int = 1
    ) -> list[ClipCandidate]:
        if not self._settings.pexels_api_key:
            return []

        self._rate_limit()
        self._request_count += 1

        api_key = self._check_api_key()
        params = {
            "query": query,
            "orientation": orientation,
            "per_page": min(per_page, 80),
            "page": page,
        }
        headers = {"Authorization": api_key}

        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(PEXELS_API_URL, params=params, headers=headers)
        except httpx.RequestError as exc:
            raise ProviderError(f"Lỗi kết nối Pexels: {exc}") from exc

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "3600"))
            raise ProviderError("Pexels hết hạn mức (429)", retry_after=retry_after)
        if resp.status_code != 200:
            raise ProviderError(f"Pexels lỗi HTTP {resp.status_code}: {resp.text}")

        data = resp.json()
        items = data.get("videos", [])
        candidates = []
        for item in items:
            video_files = item.get("video_files", [])
            for vf in video_files:
                if vf.get("link"):
                    candidates.append(
                        ClipCandidate(
                            source_id=str(item.get("id", "")),
                            page_url=item.get("url", ""),
                            file_url=vf["link"],
                            duration_s=float(item.get("duration", 0)),
                            width=vf.get("width", 0),
                            height=vf.get("height", 0),
                        )
                    )
                    break
        return candidates

    def download(self, candidate: ClipCandidate, dest_dir: Path) -> Path:
        if not self._settings.pexels_api_key:
            raise ProviderError("Thiếu PEXELS_API_KEY - không thể tải từ Pexels")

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
            raise ProviderError(f"Lỗi tải clip Pexels: {exc}") from exc

        logger.info("Đã tải clip Pexels: %s", dest_path)
        return dest_path
