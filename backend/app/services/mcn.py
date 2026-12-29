"""OrbitReel MCN fleet metrics, YPP tracking, journey clock, and golden posting slots."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Channel,
    ChannelMetricSnapshot,
    EditorialAudit,
    Output,
    PublishRecord,
)
from app.publishers.youtube import is_channel_connected, is_oauth_configured

logger = logging.getLogger(__name__)

_MARKET_DEFAULT_RPM = {
    "US": 6.8,
    "JP": 4.5,
    "VN": 1.4,
}

_FALLBACK_OFFSETS = {
    "America/New_York": -5,
    "America/Los_Angeles": -8,
    "Asia/Tokyo": 9,
    "Asia/Ho_Chi_Minh": 7,
    "UTC": 0,
}


def _resolve_tz(timezone_str: str):
    tz_name = (timezone_str or "Asia/Ho_Chi_Minh").strip()
    try:
        return ZoneInfo(tz_name)
    except Exception:
        hours = _FALLBACK_OFFSETS.get(tz_name, 7)
        return timezone(timedelta(hours=hours))


def _golden_hours_for_tz(timezone_str: str) -> tuple[int, ...]:
    tz = (timezone_str or "").lower()
    if "america" in tz:
        return (11, 17, 20)
    if "tokyo" in tz:
        return (12, 18, 21)
    return (12, 19, 21)


def compute_next_golden_slot(timezone_str: str, buffer_hours: int = 18) -> datetime:
    """Compute next golden posting time >= now + buffer_hours in channel's local timezone.

    Returns naive UTC datetime for consistent SQLite storage.
    """
    tz = _resolve_tz(timezone_str)
    earliest_utc = datetime.now(UTC) + timedelta(hours=max(0, int(buffer_hours)))
    earliest_local = earliest_utc.astimezone(tz)
    hours = _golden_hours_for_tz(timezone_str)

    for day_offset in range(0, 4):
        day_date = (earliest_local + timedelta(days=day_offset)).date()
        for hour in hours:
            candidate_local = datetime(
                day_date.year,
                day_date.month,
                day_date.day,
                hour,
                0,
                0,
                tzinfo=tz,
            )
            if candidate_local >= earliest_local:
                return candidate_local.astimezone(UTC).replace(tzinfo=None)

    fallback = earliest_utc + timedelta(hours=1)
    return fallback.replace(tzinfo=None)


def _milestone_label(first_video_at: datetime | None, elapsed_seconds: int) -> str:
    if first_video_at is None:
        return "Chưa khởi hành"
    if elapsed_seconds < 86_400:
        return "0h Video #1"
    if elapsed_seconds < 7 * 86_400:
        return "24h Seed"
    if elapsed_seconds < 30 * 86_400:
        return "7d Tuần 1"
    if elapsed_seconds < 90 * 86_400:
        return "30d Tháng 1"
    return "90d YPP"


def get_mcn_overview(session: Session) -> dict[str, Any]:
    """Build OrbitReel MCN overview: journey clock, YPP targets, fleet cards, editorial stats."""
    channels = session.scalars(
        select(Channel).order_by(Channel.fleet_code.asc(), Channel.id.asc())
    ).all()
    fleet_channels = [c for c in channels if (c.fleet_code or "").strip() and c.active]

    fleet_items: list[dict[str, Any]] = []
    agg_subs = 0
    agg_views = 0
    agg_long_views = 0
    agg_shorts_views = 0
    agg_watch_hours = 0.0
    agg_shorts_90d = 0
    agg_live = 0
    agg_scheduled = 0
    rpm_values: list[float] = []
    est_monthly_rev = 0.0

    for ch in fleet_channels:
        snap = session.scalar(
            select(ChannelMetricSnapshot)
            .where(ChannelMetricSnapshot.channel_id == ch.id)
            .order_by(ChannelMetricSnapshot.synced_at.desc(), ChannelMetricSnapshot.id.desc())
            .limit(1)
        )
        live_db = int(
            session.scalar(
                select(func.count())
                .select_from(PublishRecord)
                .where(PublishRecord.channel_id == ch.id, PublishRecord.status == "published")
            )
            or 0
        )
        sched_db = int(
            session.scalar(
                select(func.count())
                .select_from(PublishRecord)
                .where(PublishRecord.channel_id == ch.id, PublishRecord.status == "scheduled")
            )
            or 0
        )

        default_rpm = _MARKET_DEFAULT_RPM.get((ch.market_region or "VN").upper(), 1.5)
        subs = snap.subscribers if snap else 0
        total_views = snap.total_views if snap else 0
        long_views = snap.long_views if snap else 0
        shorts_views = snap.shorts_views if snap else 0
        watch_hours = snap.watch_hours_365d if snap else 0.0
        shorts_90d = snap.shorts_views_90d if snap else 0
        live_cnt = max(snap.live_video_count if snap else 0, live_db)
        sched_cnt = max(snap.scheduled_video_count if snap else 0, sched_db)
        rpm = snap.estimated_rpm_usd if snap and snap.estimated_rpm_usd else default_rpm

        connected = bool(ch.oauth_connected) or is_channel_connected(ch.id)

        agg_subs += subs
        agg_views += total_views
        agg_long_views += long_views
        agg_shorts_views += shorts_views
        agg_watch_hours += watch_hours
        agg_shorts_90d += shorts_90d
        agg_live += live_cnt
        agg_scheduled += sched_cnt
        rpm_values.append(rpm)
        est_monthly_rev += (total_views / 1000.0) * rpm

        fleet_items.append(
            {
                "id": ch.id,
                "channel_id": ch.id,
                "name": ch.name,
                "slug": ch.slug,
                "fleet_code": ch.fleet_code,
                "market_region": ch.market_region,
                "timezone": ch.timezone,
                "niche": ch.niche,
                "target_format": ch.target_format,
                "monetization_mode": ch.monetization_mode,
                "monetization_config": ch.monetization_config or {},
                "youtube_channel_id": ch.youtube_channel_id,
                "youtube_handle": ch.youtube_handle,
                "oauth_connected": connected,
                "posting_schedule_label": ch.posting_schedule_label,
                "subscribers": subs,
                "total_views": total_views,
                "long_views": long_views,
                "shorts_views": shorts_views,
                "watch_hours_365d": round(watch_hours, 2),
                "shorts_views_90d": shorts_90d,
                "live_video_count": live_cnt,
                "scheduled_video_count": sched_cnt,
                "estimated_rpm_usd": round(rpm, 2),
                "source": snap.source if snap else "simulated",
                "synced_at": snap.synced_at.isoformat() if snap else None,
            }
        )

    first_output_at = session.scalar(select(func.min(Output.created_at)))
    first_publish_at = session.scalar(select(func.min(PublishRecord.created_at)))
    candidates = [dt for dt in (first_output_at, first_publish_at) if dt is not None]
    first_video_at = min(candidates) if candidates else None
    elapsed_seconds = (
        max(0, int((datetime.utcnow() - first_video_at).total_seconds()))
        if first_video_at is not None
        else 0
    )

    auto_approved = int(
        session.scalar(
            select(func.count())
            .select_from(EditorialAudit)
            .where(EditorialAudit.decision == "auto_approved")
        )
        or 0
    )
    needs_review = int(
        session.scalar(
            select(func.count())
            .select_from(EditorialAudit)
            .where(EditorialAudit.decision.in_(("needs_admin_review", "needs_revision")))
        )
        or 0
    )
    rejected = int(
        session.scalar(
            select(func.count())
            .select_from(EditorialAudit)
            .where(EditorialAudit.decision == "rejected")
        )
        or 0
    )

    avg_rpm = round(sum(rpm_values) / len(rpm_values), 2) if rpm_values else 0.0

    return {
        "journey": {
            "first_video_at": first_video_at.isoformat() if first_video_at else None,
            "elapsed_seconds": elapsed_seconds,
            "milestone_label": _milestone_label(first_video_at, elapsed_seconds),
        },
        "ypp_targets": {
            "subscribers": 1000,
            "watch_hours": 4000,
            "shorts_views": 10_000_000,
        },
        "aggregate": {
            "subscribers": agg_subs,
            "total_views": agg_views,
            "long_views": agg_long_views,
            "shorts_views": agg_shorts_views,
            "watch_hours_365d": round(agg_watch_hours, 2),
            "shorts_views_90d": agg_shorts_90d,
            "live_video_count": agg_live,
            "scheduled_video_count": agg_scheduled,
            "estimated_rpm_usd": avg_rpm,
            "estimated_monthly_revenue_usd": round(est_monthly_rev, 2),
        },
        "fleet": fleet_items,
        "editorial": {
            "auto_approved": auto_approved,
            "needs_review": needs_review,
            "rejected": rejected,
        },
        "oauth_configured": is_oauth_configured(),
    }
