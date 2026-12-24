"""API schedules: quản lý lịch chạy tự động."""

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session
from app.models import Channel, Schedule, ScheduleLog
from app.services.scheduler import (
    add_schedule,
    get_scheduler,
    remove_schedule,
    start_scheduler,
    stop_scheduler,
)

router = APIRouter(prefix="/schedules", tags=["schedules"])

logger = logging.getLogger(__name__)


def verify_scheduler_api_key(x_scheduler_key: str = Header(default="")) -> None:
    """Verify scheduler API key from header."""
    settings = get_settings()
    expected_key = settings.scheduler_api_key
    if expected_key and x_scheduler_key != expected_key:
        raise HTTPException(status_code=401, detail="Khóa API lịch không hợp lệ")


class ScheduleCreate(BaseModel):
    channel_id: int = Field(ge=1)
    cron: str = Field(
        default="0 6 * * *",
        pattern=r"^(\*|([0-9]|1[0-9]|2[0-9]|3[0-9]|4[0-9]|5[0-9])|(\*/[0-9]+))(\s+(\*|([0-9]|1[0-9]|2[0-9]|3[0-9]|4[0-9]|5[0-9])|(\*/[0-9]+))){4}$",
    )
    enabled: bool = Field(default=False)
    requested_count: int = Field(default=1, ge=1, le=5)


class ScheduleUpdate(BaseModel):
    cron: str | None = None
    enabled: bool | None = None
    requested_count: int | None = None


class ScheduleOut(BaseModel):
    id: int
    channel_id: int
    channel_name: str
    cron: str
    enabled: bool
    requested_count: int
    last_run_at: datetime | None
    next_run_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ScheduleLogOut(BaseModel):
    id: int
    schedule_id: int
    job_id: int | None
    status: str
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None


@router.get("", response_model=list[ScheduleOut])
def list_schedules(
    session: Session = Depends(get_session), _: None = Depends(verify_scheduler_api_key)
) -> list[ScheduleOut]:
    schedules = session.scalars(select(Schedule).order_by(Schedule.id)).all()
    result = []
    for s in schedules:
        channel = session.get(Channel, s.channel_id)
        result.append(
            ScheduleOut(
                id=s.id,
                channel_id=s.channel_id,
                channel_name=channel.name if channel else "—",
                cron=s.cron,
                enabled=s.enabled,
                requested_count=s.requested_count,
                last_run_at=s.last_run_at,
                next_run_at=s.next_run_at,
                created_at=s.created_at,
                updated_at=s.updated_at,
            )
        )
    return result


@router.post("", response_model=ScheduleOut, status_code=201)
def create_schedule(
    payload: ScheduleCreate,
    session: Session = Depends(get_session),
    _: None = Depends(verify_scheduler_api_key),
) -> ScheduleOut:
    channel = session.get(Channel, payload.channel_id)
    if not channel:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    if not channel.active:
        raise HTTPException(status_code=422, detail="Kênh đang tắt")

    if not channel.source_query:
        raise HTTPException(status_code=422, detail="Kênh chưa có source_query cho chế độ auto")

    # Check if schedule already exists for this channel
    existing = session.scalar(select(Schedule).where(Schedule.channel_id == payload.channel_id))
    if existing:
        raise HTTPException(status_code=422, detail="Kênh này đã có lịch chạy")

    schedule = Schedule(
        channel_id=payload.channel_id,
        cron=payload.cron,
        enabled=payload.enabled,
        requested_count=payload.requested_count,
    )
    session.add(schedule)
    session.commit()
    session.refresh(schedule)

    # Update scheduler
    add_schedule(schedule)

    channel_name = channel.name
    return ScheduleOut(
        id=schedule.id,
        channel_id=schedule.channel_id,
        channel_name=channel_name,
        cron=schedule.cron,
        enabled=schedule.enabled,
        requested_count=schedule.requested_count,
        last_run_at=schedule.last_run_at,
        next_run_at=schedule.next_run_at,
        created_at=schedule.created_at,
        updated_at=schedule.updated_at,
    )


@router.get("/status")
def scheduler_status(_: None = Depends(verify_scheduler_api_key)) -> dict:
    scheduler = get_scheduler()
    if not scheduler:
        return {"running": False, "jobs": 0}
    return {"running": scheduler.running, "jobs": len(scheduler.get_jobs())}


@router.get("/{schedule_id}", response_model=ScheduleOut)
def get_schedule(
    schedule_id: int,
    session: Session = Depends(get_session),
    _: None = Depends(verify_scheduler_api_key),
) -> ScheduleOut:
    schedule = session.get(Schedule, schedule_id)
    if not schedule:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch")

    channel = session.get(Channel, schedule.channel_id)
    return ScheduleOut(
        id=schedule.id,
        channel_id=schedule.channel_id,
        channel_name=channel.name if channel else "—",
        cron=schedule.cron,
        enabled=schedule.enabled,
        requested_count=schedule.requested_count,
        last_run_at=schedule.last_run_at,
        next_run_at=schedule.next_run_at,
        created_at=schedule.created_at,
        updated_at=schedule.updated_at,
    )


@router.patch("/{schedule_id}", response_model=ScheduleOut)
def update_schedule(
    schedule_id: int,
    payload: ScheduleUpdate,
    session: Session = Depends(get_session),
    _: None = Depends(verify_scheduler_api_key),
) -> ScheduleOut:
    schedule = session.get(Schedule, schedule_id)
    if not schedule:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch")

    if payload.cron is not None:
        schedule.cron = payload.cron
    if payload.enabled is not None:
        schedule.enabled = payload.enabled
    if payload.requested_count is not None:
        schedule.requested_count = payload.requested_count

    session.commit()
    session.refresh(schedule)

    # Update scheduler
    if schedule.enabled:
        add_schedule(schedule)
    else:
        remove_schedule(schedule.id)

    channel = session.get(Channel, schedule.channel_id)
    return ScheduleOut(
        id=schedule.id,
        channel_id=schedule.channel_id,
        channel_name=channel.name if channel else "—",
        cron=schedule.cron,
        enabled=schedule.enabled,
        requested_count=schedule.requested_count,
        last_run_at=schedule.last_run_at,
        next_run_at=schedule.next_run_at,
        created_at=schedule.created_at,
        updated_at=schedule.updated_at,
    )


@router.delete("/{schedule_id}", status_code=204)
def delete_schedule(
    schedule_id: int,
    session: Session = Depends(get_session),
    _: None = Depends(verify_scheduler_api_key),
) -> None:
    schedule = session.get(Schedule, schedule_id)
    if not schedule:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch")

    # Remove from scheduler
    remove_schedule(schedule_id)

    session.delete(schedule)
    session.commit()


@router.get("/{schedule_id}/logs", response_model=list[ScheduleLogOut])
def list_schedule_logs(
    schedule_id: int,
    limit: int = Query(50, ge=1, le=200),
    session: Session = Depends(get_session),
    _: None = Depends(verify_scheduler_api_key),
) -> list[ScheduleLogOut]:
    schedule = session.get(Schedule, schedule_id)
    if not schedule:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch")

    logs = session.scalars(
        select(ScheduleLog)
        .where(ScheduleLog.schedule_id == schedule_id)
        .order_by(desc(ScheduleLog.started_at))
        .limit(limit)
    ).all()

    return [
        ScheduleLogOut(
            id=log.id,
            schedule_id=log.schedule_id,
            job_id=log.job_id,
            status=log.status,
            error=log.error,
            started_at=log.started_at,
            finished_at=log.finished_at,
        )
        for log in logs
    ]


@router.post("/start")
def start_scheduler_endpoint(_: None = Depends(verify_scheduler_api_key)) -> dict:
    start_scheduler()
    return {"status": "started"}


@router.post("/stop")
def stop_scheduler_endpoint(_: None = Depends(verify_scheduler_api_key)) -> dict:
    stop_scheduler()
    return {"status": "stopped"}
