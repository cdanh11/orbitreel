"""Daily digest of production activity plus optional Telegram/Discord notification."""

from __future__ import annotations

import logging
import math
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ProductionProject, ProjectStatus
from app.models.automation import (
    AutomationRule,
    DailyDigest,
    ProductQueueItem,
    QueueItemStatus,
    TrendStatus,
    TrendTopic,
)

logger = logging.getLogger(__name__)

# Vietnam has no DST, so a fixed UTC+7 offset avoids a tzdata dependency on Windows.
VN_TZ = timezone(timedelta(hours=7))
MINUTES_PER_REVIEW = 1.0


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _vn_today() -> str:
    return datetime.now(VN_TZ).strftime("%Y-%m-%d")


def _vn_day_start_utc(digest_date: str) -> datetime:
    """UTC-naive start of the given Vietnam-local day (DB timestamps are UTC-naive)."""
    local_start = datetime.strptime(digest_date, "%Y-%m-%d").replace(tzinfo=VN_TZ)
    return local_start.astimezone(UTC).replace(tzinfo=None)


def _count(session: Session, *conditions: Any, model: Any = ProductionProject) -> int:
    stmt = select(func.count()).select_from(model)
    for condition in conditions:
        stmt = stmt.where(condition)
    return int(session.scalar(stmt) or 0)


def _pending_archival_count(session: Session) -> int:
    try:
        from app.services.archival import _find_expired_candidates

        days = getattr(get_settings(), "local_retention_days", 7)
        return len(_find_expired_candidates(session, days))
    except Exception as exc:
        logger.info("digest: archival count unavailable", extra={"error": str(exc)[:200]})
        return 0


def build_daily_digest(session: Session, digest_date: str | None = None) -> dict[str, Any]:
    """Compute the production summary for a day and upsert it in `daily_digests`."""
    digest_date = digest_date or _vn_today()
    since_24h = _utcnow() - timedelta(hours=24)
    day_start = _vn_day_start_utc(digest_date)
    day_end = day_start + timedelta(days=1)

    created_24h = ProductionProject.created_at >= since_24h
    pending_review = _count(
        session, ProductionProject.status == ProjectStatus.AWAITING_REVIEW.value
    )

    recent_failures_rows = session.scalars(
        select(ProductionProject)
        .where(created_24h, ProductionProject.status == ProjectStatus.FAILED.value)
        .order_by(ProductionProject.id.desc())
        .limit(5)
    ).all()
    ready_rows = session.scalars(
        select(ProductionProject)
        .where(ProductionProject.status == ProjectStatus.AWAITING_REVIEW.value)
        .order_by(ProductionProject.id.desc())
        .limit(10)
    ).all()

    data: dict[str, Any] = {
        "digest_date": digest_date,
        "projects_created_24h": _count(session, created_24h),
        "pending_review_count": pending_review,
        "approved_today": _count(
            session,
            ProductionProject.status == ProjectStatus.APPROVED.value,
            ProductionProject.updated_at >= day_start,
            ProductionProject.updated_at < day_end,
        ),
        "failed_24h": _count(
            session, created_24h, ProductionProject.status == ProjectStatus.FAILED.value
        ),
        "healing_count_24h": _count(
            session, created_24h, ProductionProject.content_type == "healing_random"
        ),
        "product_count_24h": _count(
            session, created_24h, ProductionProject.content_type == "product_affiliate"
        ),
        "trend_count_24h": _count(
            session, created_24h, ProductionProject.content_type == "trend_video"
        ),
        "new_trends_count": _count(
            session, TrendTopic.status == TrendStatus.NEW.value, model=TrendTopic
        ),
        "queued_products_count": _count(
            session,
            ProductQueueItem.status == QueueItemStatus.QUEUED.value,
            model=ProductQueueItem,
        ),
        "active_rules_count": _count(
            session, AutomationRule.enabled.is_(True), model=AutomationRule
        ),
        "pending_archival_count": _pending_archival_count(session),
        "estimated_review_minutes": int(math.ceil(pending_review * MINUTES_PER_REVIEW)),
        "recent_failures": [
            {
                "id": p.id,
                "title": p.title,
                "content_type": p.content_type,
                "error": (p.error or "")[:300],
            }
            for p in recent_failures_rows
        ],
        "ready_items": [
            {
                "id": p.id,
                "title": p.title,
                "content_type": p.content_type,
                "qa_score": (p.qa_report or {}).get("score"),
            }
            for p in ready_rows
        ],
    }

    row = session.scalar(select(DailyDigest).where(DailyDigest.digest_date == digest_date))
    if row is None:
        session.add(DailyDigest(digest_date=digest_date, summary_json=data))
    else:
        row.summary_json = data
    session.commit()
    return data


def format_digest_message(digest_data: dict[str, Any]) -> str:
    lines = [
        f"📋 Báo cáo ngày {digest_data.get('digest_date', '')}",
        f"• Chờ duyệt: {digest_data.get('pending_review_count', 0)} video "
        f"(~{digest_data.get('estimated_review_minutes', 0)} phút)",
        f"• Tạo mới 24h: {digest_data.get('projects_created_24h', 0)} "
        f"(Healing {digest_data.get('healing_count_24h', 0)}, "
        f"Sản phẩm {digest_data.get('product_count_24h', 0)}, "
        f"Trend {digest_data.get('trend_count_24h', 0)})",
        f"• Đã duyệt hôm nay: {digest_data.get('approved_today', 0)}",
        f"• Lỗi 24h: {digest_data.get('failed_24h', 0)}",
        f"• Quy tắc tự chạy: {digest_data.get('active_rules_count', 0)} · "
        f"Trend mới: {digest_data.get('new_trends_count', 0)} · "
        f"Hàng đợi sản phẩm: {digest_data.get('queued_products_count', 0)}",
        f"• Chờ đẩy Drive: {digest_data.get('pending_archival_count', 0)}",
    ]
    failures = digest_data.get("recent_failures") or []
    if failures:
        lines.append("⚠️ Lỗi gần đây:")
        lines.extend(f"  - #{f.get('id')} {f.get('title', '')[:50]}" for f in failures[:3])
    return "\n".join(lines)


def send_webhook_notification(
    digest_data: dict[str, Any],
    session: Session | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Send the digest to Telegram and/or Discord when configured."""
    settings = get_settings()
    token = (settings.telegram_bot_token or "").strip()
    chat_id = (settings.telegram_chat_id or "").strip()
    discord_url = (settings.discord_webhook_url or "").strip()

    targets: list[str] = []
    if token and chat_id:
        targets.append("telegram")
    if discord_url:
        targets.append("discord")
    if not targets:
        return {
            "sent": False,
            "channels": [],
            "detail": "Chưa cấu hình Telegram hoặc Discord webhook",
        }

    message = format_digest_message(digest_data)
    sent: list[str] = []
    errors: list[str] = []
    with httpx.Client(timeout=timeout) as client:
        for target in targets:
            try:
                if target == "telegram":
                    response = client.post(
                        f"https://api.telegram.org/bot{token}/sendMessage",
                        json={"chat_id": chat_id, "text": message},
                    )
                else:
                    response = client.post(discord_url, json={"content": message[:1900]})
                response.raise_for_status()
                sent.append(target)
            except Exception as exc:
                # Never include the URL: it embeds the bot token / webhook secret.
                status = getattr(getattr(exc, "response", None), "status_code", None)
                errors.append(f"{target}: {type(exc).__name__} {status or ''}".strip())
                logger.warning("digest notification failed", extra={"target": target})

    if sent and session is not None:
        row = session.scalar(
            select(DailyDigest).where(DailyDigest.digest_date == digest_data.get("digest_date"))
        )
        if row is not None:
            row.notified_at = _utcnow()
            session.commit()

    detail = "Đã gửi báo cáo" if sent else "Gửi thất bại"
    if errors:
        detail += " (" + "; ".join(errors) + ")"
    return {"sent": bool(sent), "channels": sent, "detail": detail}
