"""API dashboard: thống kê tổng quan."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import Channel, Output

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class ChannelStat(BaseModel):
    channel_id: int
    channel_name: str
    total_videos: int
    published_videos: int
    draft_videos: int
    total_duration_s: float


class DashboardStats(BaseModel):
    total_channels: int
    total_outputs: int
    published_outputs: int
    draft_outputs: int
    total_duration_s: float
    today_outputs: int
    week_outputs: int
    month_outputs: int
    by_channel: list[ChannelStat]


@router.get("/stats", response_model=DashboardStats)
def get_dashboard_stats(
    days: int = Query(30, ge=1, le=365),
    session: Session = Depends(get_session),
) -> DashboardStats:
    # Total channels
    total_channels = session.scalar(select(func.count(Channel.id)))

    # Date range
    since = datetime.utcnow() - timedelta(days=days)

    # All outputs in range
    outputs_stmt = select(Output).where(Output.created_at >= since)
    outputs = session.scalars(outputs_stmt).all()

    total_outputs = len(outputs)
    published_outputs = sum(1 for o in outputs if o.status == "published")
    draft_outputs = sum(1 for o in outputs if o.status == "draft")
    total_duration_s = sum(o.duration_s for o in outputs)

    # Today, week, month
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=7)
    month_start = today_start - timedelta(days=30)

    today_outputs = sum(1 for o in outputs if o.created_at >= today_start)
    week_outputs = sum(1 for o in outputs if o.created_at >= week_start)
    month_outputs = sum(1 for o in outputs if o.created_at >= month_start)

    # By channel
    channel_stats = []
    channels = session.scalars(select(Channel)).all()
    for ch in channels:
        ch_outputs = [o for o in outputs if o.channel_id == ch.id]
        channel_stats.append(
            ChannelStat(
                channel_id=ch.id,
                channel_name=ch.name,
                total_videos=len(ch_outputs),
                published_videos=sum(1 for o in ch_outputs if o.status == "published"),
                draft_videos=sum(1 for o in ch_outputs if o.status == "draft"),
                total_duration_s=sum(o.duration_s for o in ch_outputs),
            )
        )

    return DashboardStats(
        total_channels=total_channels,
        total_outputs=total_outputs,
        published_outputs=published_outputs,
        draft_outputs=draft_outputs,
        total_duration_s=total_duration_s,
        today_outputs=today_outputs,
        week_outputs=week_outputs,
        month_outputs=month_outputs,
        by_channel=channel_stats,
    )
