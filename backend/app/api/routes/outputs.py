"""API outputs: quản lý video thành phẩm."""

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.routes.jobs import JobCreate, JobOut, create_job
from app.core.db import get_session
from app.core.security import require_api_key
from app.models import Channel, Clip, Output, OutputStatus
from app.services.archival import archive_expired_outputs, get_archival_status
from app.services.maintenance import cleanup_intermediate_media, get_disk_usage_report

router = APIRouter(prefix="/outputs", tags=["outputs"])

logger = logging.getLogger(__name__)


class OutputOut(BaseModel):
    id: int
    job_id: int | None
    channel_id: int
    channel_name: str
    caption_id: int | None
    music_id: int | None
    source_clip_ids: list[int]
    candidate_index: int
    path: str
    filename: str
    thumbnail_path: str | None
    caption_text: str
    hashtags: list[str]
    duration_s: float
    status: str
    published_at: datetime | None
    created_at: datetime
    drive_file_id: str | None = None
    drive_url: str | None = None
    archived_at: datetime | None = None
    social_package: dict[str, Any] = Field(default_factory=dict)


class OutputsListResponse(BaseModel):
    items: list[OutputOut]
    total: int
    page: int
    page_size: int


def _to_output_out(o: Output, channel: Channel | None) -> OutputOut:
    return OutputOut(
        id=o.id,
        job_id=o.job_id,
        channel_id=o.channel_id,
        channel_name=channel.name if channel else "—",
        caption_id=o.caption_id,
        music_id=o.music_id,
        source_clip_ids=o.source_clip_ids,
        candidate_index=o.candidate_index,
        path=o.path,
        filename=Path(o.path).name,
        thumbnail_path=o.thumbnail_path,
        caption_text=o.caption_text,
        hashtags=o.hashtags,
        duration_s=o.duration_s,
        status=o.status,
        published_at=o.published_at,
        created_at=o.created_at,
        drive_file_id=o.drive_file_id,
        drive_url=o.drive_url,
        archived_at=o.archived_at,
        social_package=o.social_package or {},
    )


@router.get("/archival-status")
def archival_status(
    retention_days: int | None = Query(None, ge=0, le=3650),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return get_archival_status(session, retention_days=retention_days)


@router.post("/archive-expired")
def trigger_archive_expired(
    retention_days: int | None = Query(None, ge=0, le=3650),
    dry_run: bool = Query(False),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return archive_expired_outputs(session, retention_days=retention_days, dry_run=dry_run)


@router.get("/disk-usage")
def outputs_disk_usage() -> dict[str, Any]:
    return get_disk_usage_report()


@router.post("/cleanup-disk", dependencies=[Depends(require_api_key)])
def outputs_cleanup_disk() -> dict[str, Any]:
    return cleanup_intermediate_media(dry_run=False)


@router.get("", response_model=OutputsListResponse)
def list_outputs(
    channel_id: int | None = Query(None),
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
) -> OutputsListResponse:
    stmt = select(Output).order_by(desc(Output.created_at))
    if channel_id:
        stmt = stmt.where(Output.channel_id == channel_id)
    if status:
        stmt = stmt.where(Output.status == status)

    # Count total
    total = session.scalar(select(func.count()).select_from(stmt.subquery()))

    # Paginate
    items = session.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()

    result = []
    for o in items:
        channel = session.get(Channel, o.channel_id)
        result.append(_to_output_out(o, channel))

    return OutputsListResponse(items=result, total=total, page=page, page_size=page_size)


@router.get("/{output_id}", response_model=OutputOut)
def get_output(output_id: int, session: Session = Depends(get_session)) -> OutputOut:
    output = session.get(Output, output_id)
    if not output:
        raise HTTPException(status_code=404, detail="Không tìm thấy video thành phẩm")

    channel = session.get(Channel, output.channel_id)
    return _to_output_out(output, channel)


@router.post("/{output_id}/mark-published", response_model=OutputOut)
def mark_published(output_id: int, session: Session = Depends(get_session)) -> OutputOut:
    output = session.get(Output, output_id)
    if not output:
        raise HTTPException(status_code=404, detail="Không tìm thấy video thành phẩm")

    output.status = OutputStatus.PUBLISHED.value
    output.published_at = datetime.utcnow()
    session.commit()
    session.refresh(output)

    channel = session.get(Channel, output.channel_id)
    return _to_output_out(output, channel)


@router.post("/{output_id}/rerender", response_model=JobOut, status_code=201)
def rerender_output(output_id: int, session: Session = Depends(get_session)) -> JobOut:
    output = session.get(Output, output_id)
    if output is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy video thành phẩm")
    if not output.source_clip_ids:
        raise HTTPException(
            status_code=422,
            detail="Video cũ chưa lưu nguồn clip. Hãy chọn clip thủ công trong Xưởng sản xuất.",
        )
    clips = session.scalars(select(Clip).where(Clip.id.in_(output.source_clip_ids))).all()
    if len(clips) != len(output.source_clip_ids) or any(
        not clip.path or not Path(clip.path).is_file() for clip in clips
    ):
        raise HTTPException(
            status_code=422, detail="Clip nguồn đã bị xoá hoặc file không còn tồn tại"
        )
    return create_job(
        JobCreate(
            channel_id=output.channel_id,
            mode="manual",
            requested_count=1,
            selected_clip_ids=output.source_clip_ids,
        ),
        session,
    )


@router.delete("/{output_id}", status_code=204)
def delete_output(output_id: int, session: Session = Depends(get_session)) -> None:
    output = session.get(Output, output_id)
    if not output:
        raise HTTPException(status_code=404, detail="Không tìm thấy video thành phẩm")

    # Delete file on disk
    try:
        Path(output.path).unlink(missing_ok=True)
    except Exception as e:
        logger.warning("Không thể xoá file %s: %s", output.path, e)

    session.delete(output)
    session.commit()
