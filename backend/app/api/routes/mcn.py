"""API routes for OrbitReel MCN fleet management, batch localization, audits, and publish queue."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.projects import ProjectOut, _to_project_out
from app.api.schemas import ChannelOut
from app.core.db import get_session
from app.models import (
    Channel,
    EditorialAudit,
    ProductionProject,
    PublishRecord,
    TrendTopic,
)
from app.services.mcn import get_mcn_overview
from app.services.seed import seed_fleet_channels
from app.services.studio import create_localized_batch

router = APIRouter(prefix="/mcn", tags=["mcn"])

logger = logging.getLogger(__name__)

_VALID_MONETIZATION_MODES = {"adsense_ypp", "affiliate_cta", "dropship_cta"}


class LocalizeBatchRequest(BaseModel):
    master_topic: str = Field(min_length=2, max_length=300)
    topic_summary: str = ""
    channel_ids: list[int] = Field(min_length=1, max_length=10)
    target_format: str = "shorts"
    auto_run: bool = True


class LocalizeBatchResponse(BaseModel):
    created: int
    projects: list[ProjectOut]


class EditorialAuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int | None
    project_title: str | None = None
    trend_topic_id: int | None
    trend_title: str | None = None
    stage: str
    topic_score: int
    rpm_score: int
    safety_score: int
    policy_flags: list[str]
    decision: str
    reasoning: str
    created_at: datetime


class PublishQueueItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int | None
    output_id: int | None
    channel_id: int
    channel_name: str = "—"
    market_region: str = "VN"
    platform: str
    remote_video_id: str | None
    remote_url: str | None
    title: str
    visibility: str
    scheduled_publish_at: datetime | None
    published_at: datetime | None
    status: str
    error: str | None
    created_at: datetime


class MonetizationUpdateRequest(BaseModel):
    monetization_mode: str
    monetization_config: dict[str, Any] = Field(default_factory=dict)


@router.get("/overview")
def mcn_overview(session: Session = Depends(get_session)) -> dict[str, Any]:
    return get_mcn_overview(session)


@router.post("/seed-fleet")
def seed_fleet(session: Session = Depends(get_session)) -> dict[str, Any]:
    channels = seed_fleet_channels(session)
    out_channels = [ChannelOut.model_validate(c) for c in channels]
    return {
        "created": len(out_channels),
        "channels": out_channels,
        "fleet": out_channels,
    }


@router.post("/localize-batch", response_model=LocalizeBatchResponse, status_code=201)
def localize_batch(
    payload: LocalizeBatchRequest,
    session: Session = Depends(get_session),
) -> LocalizeBatchResponse:
    projects = create_localized_batch(
        session=session,
        master_topic=payload.master_topic,
        topic_summary=payload.topic_summary,
        channel_ids=payload.channel_ids,
        target_format=payload.target_format,
        auto_run=payload.auto_run,
    )
    if not projects:
        raise HTTPException(status_code=422, detail="Không tìm thấy kênh hợp lệ để tạo batch")
    return LocalizeBatchResponse(
        created=len(projects),
        projects=[_to_project_out(p, session) for p in projects],
    )


@router.get("/audits", response_model=list[EditorialAuditOut])
def list_audits(
    stage: str | None = Query(None),
    decision: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> list[EditorialAuditOut]:
    stmt = select(EditorialAudit).order_by(EditorialAudit.id.desc()).limit(limit)
    if stage:
        stmt = stmt.where(EditorialAudit.stage == stage)
    if decision:
        stmt = stmt.where(EditorialAudit.decision == decision)
    rows = session.scalars(stmt).all()

    result: list[EditorialAuditOut] = []
    for row in rows:
        out = EditorialAuditOut.model_validate(row)
        if row.project_id:
            proj = session.get(ProductionProject, row.project_id)
            out.project_title = proj.title if proj else None
        if row.trend_topic_id:
            topic = session.get(TrendTopic, row.trend_topic_id)
            out.trend_title = topic.title if topic else None
        result.append(out)
    return result


@router.get("/publish-queue", response_model=list[PublishQueueItemOut])
def list_publish_queue(
    channel_id: int | None = Query(None),
    status: str | None = Query(None),
    session: Session = Depends(get_session),
) -> list[PublishQueueItemOut]:
    stmt = select(PublishRecord).order_by(PublishRecord.id.desc())
    if channel_id:
        stmt = stmt.where(PublishRecord.channel_id == channel_id)
    if status:
        stmt = stmt.where(PublishRecord.status == status)
    rows = session.scalars(stmt).all()

    result: list[PublishQueueItemOut] = []
    for row in rows:
        ch = session.get(Channel, row.channel_id)
        out = PublishQueueItemOut.model_validate(row)
        if ch:
            out.channel_name = ch.name
            out.market_region = ch.market_region
        result.append(out)
    return result


@router.patch("/channels/{channel_id}/monetization", response_model=ChannelOut)
def update_channel_monetization(
    channel_id: int,
    payload: MonetizationUpdateRequest,
    session: Session = Depends(get_session),
) -> ChannelOut:
    channel = session.get(Channel, channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")
    if payload.monetization_mode not in _VALID_MONETIZATION_MODES:
        raise HTTPException(
            status_code=422,
            detail=f"Chế độ kiếm tiền không hợp lệ: {payload.monetization_mode}",
        )

    channel.monetization_mode = payload.monetization_mode
    channel.monetization_config = payload.monetization_config
    session.commit()
    session.refresh(channel)
    return ChannelOut.model_validate(channel)
