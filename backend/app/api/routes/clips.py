"""API clips: tìm kiếm, tải về, quản lý kho clip."""

import logging
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session
from app.models import Channel, Clip
from app.providers import coverr, pexels, pixabay

router = APIRouter(prefix="/clips", tags=["clips"])

logger = logging.getLogger(__name__)

PROVIDERS = [
    ("pixabay", pixabay.PixabayProvider()),
    ("coverr", coverr.CoverrProvider()),
    ("pexels", pexels.PexelsProvider()),
]


class ClipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    source_id: str
    page_url: str
    file_url: str
    path: str | None
    query: str
    orientation: str
    duration_s: float
    width: int
    height: int
    downloaded_at: datetime | None
    used_count: int
    last_used_at: datetime | None

    @field_validator("orientation")
    @classmethod
    def normalize_orientation(cls, value: str) -> str:
        return "portrait" if value == "vertical" else value


class FetchRequest(BaseModel):
    channel_id: int = Field(ge=1)
    query: str | None = None
    orientation: str = "vertical"
    per_page: int = Field(default=10, ge=1, le=50)
    requested_count: int = Field(default=1, ge=1, le=5)
    download_count: int = Field(default=1, ge=1, le=50)


class FetchResult(BaseModel):
    provider: str
    searched: int
    downloaded: int
    skipped: int
    errors: list[str]
    requested: int
    complete: bool
    skipped_reasons: dict[str, int]
    stop_reason: str


def _get_provider(name: str):
    for p_name, provider in PROVIDERS:
        if p_name == name:
            return provider
    return None


def _get_all_providers():
    return PROVIDERS


@router.get("", response_model=list[ClipOut])
def list_clips(session: Session = Depends(get_session)) -> list[ClipOut]:
    rows = session.scalars(select(Clip).order_by(Clip.id.desc())).all()
    return [ClipOut.model_validate(c) for c in rows]


@router.post("/fetch", response_model=FetchResult)
def fetch_clips(payload: FetchRequest, session: Session = Depends(get_session)) -> FetchResult:
    channel = session.get(Channel, payload.channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    query = payload.query or channel.source_query
    if not query:
        raise HTTPException(
            status_code=422,
            detail="Kênh chưa có source_query và request không truyền query",
        )

    cache_dir = get_settings().cache_dir / "clips"
    cache_dir.mkdir(parents=True, exist_ok=True)

    errors: list[str] = []
    total_searched = 0
    total_downloaded = 0
    skipped_reasons = {"duplicate": 0, "orientation": 0, "duration": 0}
    last_provider = ""
    # Keep pending downloads visible even when the session disables autoflush.
    downloaded_keys = set(session.execute(select(Clip.provider, Clip.source_id)).all())
    horizontal = payload.orientation in {"horizontal", "landscape"}

    # Duration segmentation is independent of the number of downloads requested.
    min_clip_duration = channel.duration_s / payload.requested_count

    for provider_name, provider in _get_all_providers():
        seen_keys: set[tuple[str, str]] = set()
        try:
            for page in range(1, 11):
                candidates = provider.search(query, payload.orientation, payload.per_page, page)
                total_searched += len(candidates)
                if not candidates:
                    break
                page_keys = {(provider_name, cand.source_id) for cand in candidates}
                repeated_only = page_keys <= seen_keys
                seen_keys.update(page_keys)

                for cand in candidates:
                    key = (provider_name, cand.source_id)
                    if key in downloaded_keys:
                        skipped_reasons["duplicate"] += 1
                        continue
                    matches_orientation = (
                        cand.width > cand.height if horizontal else cand.height > cand.width
                    )
                    if min(cand.width, cand.height) <= 0 or not matches_orientation:
                        skipped_reasons["orientation"] += 1
                        continue
                    if cand.duration_s < min_clip_duration:
                        skipped_reasons["duration"] += 1
                        continue

                    local_path = provider.download(cand, cache_dir)
                    clip = Clip(
                        provider=provider_name,
                        source_id=cand.source_id,
                        page_url=cand.page_url,
                        file_url=cand.file_url,
                        path=str(local_path),
                        query=query,
                        orientation="landscape" if horizontal else "portrait",
                        duration_s=cand.duration_s,
                        width=cand.width,
                        height=cand.height,
                        downloaded_at=datetime.utcnow(),
                    )
                    session.add(clip)
                    downloaded_keys.add(key)
                    total_downloaded += 1
                    last_provider = provider_name
                    if total_downloaded == payload.download_count:
                        break

                if total_downloaded == payload.download_count or repeated_only:
                    break

        except Exception as exc:
            logger.warning("Provider %s lỗi: %s", provider_name, exc)
            errors.append(f"{provider_name}: {exc}")

        if total_downloaded == payload.download_count:
            break

    session.commit()

    if total_downloaded == 0 and total_searched == 0 and errors:
        raise HTTPException(status_code=502, detail="; ".join(errors))

    return FetchResult(
        provider=last_provider or "none",
        searched=total_searched,
        downloaded=total_downloaded,
        skipped=sum(skipped_reasons.values()),
        errors=errors,
        requested=payload.download_count,
        complete=total_downloaded == payload.download_count,
        skipped_reasons=skipped_reasons,
        stop_reason=(
            "target_reached" if total_downloaded == payload.download_count else "search_exhausted"
        ),
    )


@router.delete("/{clip_id}", status_code=204)
def delete_clip(clip_id: int, session: Session = Depends(get_session)) -> None:
    clip = session.get(Clip, clip_id)
    if clip is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy clip")

    if clip.path:
        try:
            Path(clip.path).unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Không xoá được file clip %s: %s", clip.path, exc)

    session.delete(clip)
    session.commit()
