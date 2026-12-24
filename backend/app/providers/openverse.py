"""Provider Openverse Image - ảnh Creative Commons / Public Domain miễn phí không cần API key."""

import logging
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image

from app.providers.base import ProviderError
from app.providers.pixabay_image import ImageCandidate

logger = logging.getLogger(__name__)

OPENVERSE_IMAGE_API_URL = "https://api.openverse.org/v1/images/"
_USER_AGENT = "VideoTool/1.0 (https://localhost/video-tool)"
_VALID_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _format_openverse_license(item: dict) -> str:
    lic = str(item.get("license") or "").strip().lower()
    version = str(item.get("license_version") or "").strip()
    if lic == "cc0":
        return f"CC0 {version}".strip()
    if lic == "pdm":
        return "Public Domain Mark"
    if lic:
        return f"CC {lic.upper()} {version}".strip()
    return "Openverse Commercial License"


def _orientation_to_aspect_ratio(orientation: str) -> str | None:
    value = (orientation or "all").lower()
    if value in ("vertical", "portrait"):
        return "tall"
    if value in ("horizontal", "landscape"):
        return "wide"
    return None


class OpenverseImageProvider:
    name = "openverse"

    def search(
        self,
        query: str,
        orientation: str = "all",
        per_page: int = 10,
        page: int = 1,
        min_side: int = 600,
        min_long_side: int = 800,
    ) -> list[ImageCandidate]:
        params: dict[str, str | int] = {
            "q": query,
            "license_type": "commercial,modification",
            "page_size": max(1, min(per_page, 20)),
            "page": page,
        }
        aspect_ratio = _orientation_to_aspect_ratio(orientation)
        if aspect_ratio:
            params["aspect_ratio"] = aspect_ratio

        headers = {"User-Agent": _USER_AGENT}
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.get(OPENVERSE_IMAGE_API_URL, params=params, headers=headers)
        except httpx.RequestError as exc:
            raise ProviderError(f"Lỗi kết nối Openverse: {exc}") from exc

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "60"))
            raise ProviderError("Openverse hết hạn mức (429)", retry_after=retry_after)
        if resp.status_code != 200:
            raise ProviderError(f"Openverse lỗi HTTP {resp.status_code}: {resp.text}")

        data = resp.json()
        candidates: list[ImageCandidate] = []
        for item in data.get("results", []):
            file_url = item.get("url") or ""
            if not file_url:
                continue
            width = int(item.get("width") or 0)
            height = int(item.get("height") or 0)
            if min(width, height) < min_side or max(width, height) < min_long_side:
                continue
            creator = str(item.get("creator") or "").strip()
            license_str = _format_openverse_license(item)
            attribution = f"{creator} (Openverse)" if creator else "Openverse"
            candidates.append(
                ImageCandidate(
                    source_id=str(item.get("id", "")),
                    page_url=str(item.get("foreign_landing_url") or ""),
                    file_url=file_url,
                    width=width,
                    height=height,
                    user=creator,
                    license=license_str,
                    attribution=attribution,
                )
            )
        return candidates

    def download(self, candidate: ImageCandidate, dest_dir: Path) -> tuple[Path, str, str]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(urlparse(candidate.file_url).path).suffix.lower()
        if suffix not in _VALID_IMAGE_EXTS:
            suffix = ".jpg"
        safe_id = "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in candidate.source_id
        )
        dest_path = dest_dir / f"{self.name}_{safe_id[:48]}{suffix}"

        if dest_path.exists() and dest_path.stat().st_size > 0:
            return dest_path, candidate.license, candidate.attribution

        headers = {"User-Agent": _USER_AGENT}
        try:
            with httpx.Client(timeout=25.0, follow_redirects=True, headers=headers) as client:
                resp = client.get(candidate.file_url)
                resp.raise_for_status()
            content = resp.content
            with Image.open(BytesIO(content)) as img:
                img.verify()
            with Image.open(BytesIO(content)) as img:
                w, h = img.size
                if min(w, h) < 400:
                    raise ProviderError(f"Ảnh Openverse độ phân giải quá thấp ({w}x{h})")
                if suffix == ".jpg" and img.mode not in ("RGB", "L"):
                    img.convert("RGB").save(dest_path, format="JPEG", quality=92)
                else:
                    dest_path.write_bytes(content)
        except ProviderError:
            dest_path.unlink(missing_ok=True)
            raise
        except (httpx.HTTPError, OSError, Exception) as exc:
            dest_path.unlink(missing_ok=True)
            raise ProviderError(f"Lỗi tải ảnh Openverse: {exc}") from exc

        logger.info("Đã tải ảnh Openverse: %s", dest_path)
        return dest_path, candidate.license, candidate.attribution
