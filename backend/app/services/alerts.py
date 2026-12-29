"""System alerts service with optional Telegram/Discord webhook dispatch."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import SystemAlert

logger = logging.getLogger(__name__)


def _utcnow_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _dispatch_alert_webhooks(alert: SystemAlert, timeout: float = 5.0) -> dict[str, Any]:
    """Send alert notification to Telegram and/or Discord if configured (safe no-op otherwise)."""
    settings = get_settings()
    token = (getattr(settings, "telegram_bot_token", "") or "").strip()
    chat_id = (getattr(settings, "telegram_chat_id", "") or "").strip()
    discord_url = (getattr(settings, "discord_webhook_url", "") or "").strip()

    if not ((token and chat_id) or discord_url):
        return {"sent": False, "channels": []}

    icon = {"critical": "🚨", "error": "❌", "warning": "⚠️", "info": "ℹ️"}.get(
        alert.severity.lower(), "🔔"
    )
    text = f"{icon} [{alert.severity.upper()}] ({alert.category}) {alert.title}"
    if alert.detail:
        text += f"\n{alert.detail[:1200]}"

    sent: list[str] = []
    try:
        with httpx.Client(timeout=timeout) as client:
            if token and chat_id:
                try:
                    resp = client.post(
                        f"https://api.telegram.org/bot{token}/sendMessage",
                        json={"chat_id": chat_id, "text": text},
                    )
                    resp.raise_for_status()
                    sent.append("telegram")
                except Exception as exc:
                    logger.warning("Telegram alert dispatch failed: %s", type(exc).__name__)
            if discord_url:
                try:
                    resp = client.post(discord_url, json={"content": text[:1900]})
                    resp.raise_for_status()
                    sent.append("discord")
                except Exception as exc:
                    logger.warning("Discord alert dispatch failed: %s", type(exc).__name__)
    except Exception as exc:
        logger.warning("Alert webhook client error: %s", type(exc).__name__)

    return {"sent": bool(sent), "channels": sent}


def raise_alert(
    session: Session,
    severity: str,
    category: str,
    title: str,
    detail: str = "",
    send_webhook: bool = True,
) -> SystemAlert:
    """Create and persist a SystemAlert, optionally dispatching Telegram/Discord webhooks."""
    alert = SystemAlert(
        severity=(severity or "warning").strip().lower()[:20],
        category=(category or "system").strip()[:60],
        title=(title or "System Alert").strip()[:300],
        detail=(detail or "").strip(),
        resolved=False,
    )
    session.add(alert)
    session.commit()
    session.refresh(alert)

    if send_webhook:
        _dispatch_alert_webhooks(alert)

    return alert


def list_active_alerts(session: Session, limit: int = 50) -> list[SystemAlert]:
    """Return unresolved SystemAlert rows ordered newest-first."""
    stmt = (
        select(SystemAlert)
        .where(SystemAlert.resolved.is_(False))
        .order_by(SystemAlert.created_at.desc(), SystemAlert.id.desc())
        .limit(max(1, int(limit)))
    )
    return list(session.scalars(stmt).all())


def resolve_alert(session: Session, alert_id: int) -> SystemAlert | None:
    """Mark an alert as resolved and return it, or None if not found."""
    alert = session.get(SystemAlert, alert_id)
    if alert is None:
        return None
    if not alert.resolved:
        alert.resolved = True
        alert.resolved_at = _utcnow_naive()
        session.commit()
        session.refresh(alert)
    return alert
