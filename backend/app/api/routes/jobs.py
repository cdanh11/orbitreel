"""API jobs: tạo và quản lý job render."""

import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session
from app.core.security import require_api_key
from app.models import Channel, Clip, Job, JobMode, JobStatus, Output, OutputStatus
from app.render.thread import enqueue_job, get_queue_size, start_worker

router = APIRouter(prefix="/jobs", tags=["jobs"])

logger = logging.getLogger(__name__)

UPLOAD_DIR = get_settings().cache_dir / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


class JobCreate(BaseModel):
    channel_id: int = Field(ge=1)
    mode: str = Field(default=JobMode.AUTO.value)
    requested_count: int = Field(default=1, ge=1, le=5)
    selected_clip_ids: list[int] = Field(default_factory=list)
    own_video_path: str | None = None


class JobUpdate(BaseModel):
    selected_clip_ids: list[int] | None = None
    own_video_path: str | None = None


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int
    mode: str
    status: str
    progress: int
    error: str | None
    requested_count: int
    selected_clip_ids: list[int]
    own_video_path: str | None
    retry_count: int = 0
    max_retries: int = 3
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class OutputOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int | None
    channel_id: int
    caption_id: int | None
    music_id: int | None
    source_clip_ids: list[int]
    candidate_index: int
    path: str
    thumbnail_path: str | None
    caption_text: str
    hashtags: list[str]
    duration_s: float
    status: str
    published_at: datetime | None
    created_at: datetime


class QueueStatusOut(BaseModel):
    pending: int
    worker_alive: bool


class PickOutputRequest(BaseModel):
    output_id: int


start_worker()


@router.get("", response_model=list[JobOut])
def list_jobs(
    status: str | None = Query(None),
    session: Session = Depends(get_session),
) -> list[JobOut]:
    stmt = select(Job).order_by(Job.id.desc())
    if status:
        stmt = stmt.where(Job.status == status)
    rows = session.scalars(stmt).all()
    return [JobOut.model_validate(j) for j in rows]


@router.post("", response_model=JobOut, status_code=201, dependencies=[Depends(require_api_key)])
def create_job(payload: JobCreate, session: Session = Depends(get_session)) -> JobOut:
    channel = session.get(Channel, payload.channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    if not channel.active:
        raise HTTPException(status_code=422, detail="Kênh đang tắt")

    if payload.mode not in [m.value for m in JobMode]:
        raise HTTPException(status_code=422, detail=f"Chế độ không hợp lệ: {payload.mode}")

    if payload.mode == JobMode.AUTO.value:
        if not channel.source_query:
            raise HTTPException(status_code=422, detail="Kênh chưa có source_query cho chế độ auto")

    if payload.mode == JobMode.MANUAL.value:
        if not payload.selected_clip_ids or len(set(payload.selected_clip_ids)) != len(
            payload.selected_clip_ids
        ):
            raise HTTPException(status_code=422, detail="Chọn ít nhất một clip, không lặp ID")
        found = session.scalars(select(Clip.id).where(Clip.id.in_(payload.selected_clip_ids))).all()
        if len(found) != len(payload.selected_clip_ids):
            raise HTTPException(status_code=422, detail="Một số clip đã bị xoá hoặc không tồn tại")

    job = Job(
        channel_id=payload.channel_id,
        mode=payload.mode,
        requested_count=payload.requested_count,
        selected_clip_ids=payload.selected_clip_ids if payload.mode == JobMode.MANUAL.value else [],
        own_video_path=payload.own_video_path,
        status=JobStatus.QUEUED.value,
    )
    session.add(job)
    session.commit()
    session.refresh(job)

    enqueue_job(job.id)
    logger.info("Đã tạo job %s cho kênh %s", job.id, channel.name)

    return JobOut.model_validate(job)


class QuickStartRequest(BaseModel):
    channel_ids: list[int] = Field(min_length=1, max_length=5)
    mode: str = Field(default=JobMode.AUTO.value)
    requested_count: int = Field(default=1, ge=1, le=3)


class QuickStartResult(BaseModel):
    jobs: list[JobOut]
    skipped: list[dict[str, str]]


@router.post(
    "/quick-start",
    response_model=QuickStartResult,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def quick_start(
    payload: QuickStartRequest, session: Session = Depends(get_session)
) -> QuickStartResult:
    """Tạo video một chạm: mỗi kênh được chọn là một job, nội dung ngẫu nhiên."""
    if payload.mode not in [m.value for m in JobMode]:
        raise HTTPException(status_code=422, detail=f"Chế độ không hợp lệ: {payload.mode}")

    jobs: list[Job] = []
    skipped: list[dict[str, str]] = []

    for channel_id in dict.fromkeys(payload.channel_ids):
        channel = session.get(Channel, channel_id)
        if channel is None:
            skipped.append({"channel_id": str(channel_id), "reason": "Không tìm thấy kênh"})
            continue
        if not channel.active:
            skipped.append({"channel_id": str(channel_id), "reason": "Kênh đang tắt"})
            continue
        if payload.mode == JobMode.AUTO.value and not channel.source_query:
            skipped.append({"channel_id": str(channel_id), "reason": "Kênh chưa có source_query"})
            continue

        job = Job(
            channel_id=channel.id,
            mode=payload.mode,
            requested_count=payload.requested_count,
            status=JobStatus.QUEUED.value,
        )
        session.add(job)
        jobs.append(job)

    if not jobs:
        raise HTTPException(status_code=422, detail="Không kênh nào có thể tạo video")

    session.commit()
    for job in jobs:
        session.refresh(job)
        enqueue_job(job.id)

    logger.info("Quick-start tạo %d job: %s", len(jobs), [j.id for j in jobs])
    return QuickStartResult(
        jobs=[JobOut.model_validate(j) for j in jobs],
        skipped=skipped,
    )


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: int, session: Session = Depends(get_session)) -> JobOut:
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job")
    return JobOut.model_validate(job)


@router.get("/{job_id}/outputs", response_model=list[OutputOut])
def list_job_outputs(job_id: int, session: Session = Depends(get_session)) -> list[OutputOut]:
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job")
    outputs = session.scalars(
        select(Output).where(Output.job_id == job_id).order_by(Output.candidate_index)
    ).all()
    return [OutputOut.model_validate(o) for o in outputs]


@router.post("/{job_id}/retry", response_model=JobOut, dependencies=[Depends(require_api_key)])
def retry_job(job_id: int, session: Session = Depends(get_session)) -> JobOut:
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job")

    if job.status not in (JobStatus.FAILED.value, JobStatus.DONE.value):
        raise HTTPException(status_code=422, detail="Chỉ có thể retry job failed hoặc done")

    channel = session.get(Channel, job.channel_id)
    if channel is None or not channel.active:
        raise HTTPException(status_code=422, detail="Kênh không tồn tại hoặc đang tắt")

    if job.status == JobStatus.DONE.value:
        sources = [output.source_clip_ids for output in job.outputs]
        if not sources or not sources[0] or any(ids != sources[0] for ids in sources):
            raise HTTPException(
                status_code=422,
                detail="Hãy chọn từng video trong Thành phẩm để render lại từ nguồn đã lưu",
            )
        return create_job(
            JobCreate(
                channel_id=job.channel_id,
                mode=JobMode.MANUAL.value,
                requested_count=job.requested_count,
                selected_clip_ids=sources[0],
            ),
            session,
        )

    job.status = JobStatus.QUEUED.value
    job.progress = 0
    job.error = None
    job.retry_count = 0
    job.started_at = None
    job.finished_at = None
    session.commit()
    session.refresh(job)

    enqueue_job(job.id)
    logger.info("Retry job %s", job_id)

    return JobOut.model_validate(job)


@router.delete("/{job_id}", status_code=204, dependencies=[Depends(require_api_key)])
def delete_job(job_id: int, session: Session = Depends(get_session)) -> None:
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job")
    session.delete(job)
    session.commit()


@router.get("/queue/status", response_model=QueueStatusOut)
def queue_status() -> QueueStatusOut:
    return QueueStatusOut(pending=get_queue_size(), worker_alive=True)


@router.patch("/{job_id}", response_model=JobOut, dependencies=[Depends(require_api_key)])
def update_job(job_id: int, payload: JobUpdate, session: Session = Depends(get_session)) -> JobOut:
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job")

    if job.status != JobStatus.QUEUED.value:
        raise HTTPException(status_code=422, detail="Chỉ cập nhật được job ở trạng thái queued")

    if payload.selected_clip_ids is not None:
        if job.mode != JobMode.MANUAL.value:
            raise HTTPException(
                status_code=422, detail="selected_clip_ids chỉ dành cho chế độ manual"
            )
        job.selected_clip_ids = payload.selected_clip_ids

    if payload.own_video_path is not None:
        if job.mode != JobMode.OWN_VIDEO.value:
            raise HTTPException(
                status_code=422, detail="own_video_path chỉ dành cho chế độ own_video"
            )
        job.own_video_path = payload.own_video_path

    session.commit()
    session.refresh(job)
    return JobOut.model_validate(job)


@router.post(
    "/{job_id}/upload-video", response_model=JobOut, dependencies=[Depends(require_api_key)]
)
async def upload_video(
    job_id: int, file: Annotated[UploadFile, File()], session: Session = Depends(get_session)
) -> JobOut:
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job")

    if job.mode != JobMode.OWN_VIDEO.value:
        raise HTTPException(status_code=422, detail="Chỉ upload video cho chế độ own_video")

    if job.status != JobStatus.QUEUED.value:
        raise HTTPException(status_code=422, detail="Chỉ upload được khi job ở trạng thái queued")

    ext = Path(file.filename or "video.mp4").suffix
    if ext.lower() not in (".mp4", ".mov", ".mkv", ".webm"):
        raise HTTPException(status_code=422, detail="Định dạng video không hỗ trợ")

    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    dest = UPLOAD_DIR / f"job_{job_id}_{uuid.uuid4().hex[:8]}{ext}"
    total_bytes = 0
    try:
        with dest.open("wb") as f:
            while chunk := await file.read(1024 * 1024):
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File vượt quá giới hạn {settings.max_upload_mb} MB",
                    )
                f.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise

    job.own_video_path = str(dest)
    session.commit()
    session.refresh(job)
    return JobOut.model_validate(job)


@router.post(
    "/{job_id}/pick-output", response_model=OutputOut, dependencies=[Depends(require_api_key)]
)
def pick_output(
    job_id: int, payload: PickOutputRequest, session: Session = Depends(get_session)
) -> OutputOut:
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job")

    output = session.get(Output, payload.output_id)
    if output is None or output.job_id != job_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy ứng viên")

    # Unpick all other outputs of this job
    for o in job.outputs:
        if o.id != output.id:
            o.status = OutputStatus.DRAFT.value

    output.status = OutputStatus.PICKED.value
    session.commit()
    session.refresh(output)
    return OutputOut.model_validate(output)


@router.post("/{job_id}/delete-unpicked", status_code=204, dependencies=[Depends(require_api_key)])
def delete_unpicked_outputs(job_id: int, session: Session = Depends(get_session)) -> None:
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job")

    for output in list(job.outputs):
        if output.status != OutputStatus.PICKED.value:
            # Delete file on disk
            try:
                Path(output.path).unlink(missing_ok=True)
            except Exception:
                pass
            session.delete(output)

    session.commit()
