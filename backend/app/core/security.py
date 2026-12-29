"""API key authentication dependency and OAuth CSRF state manager."""

from __future__ import annotations

import secrets
import threading
import time

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_OAUTH_STATE_TTL_SECONDS = 15 * 60
_OAUTH_STATES: dict[str, tuple[int, float]] = {}
_OAUTH_STATE_LOCK = threading.Lock()


def require_api_key(request: Request) -> None:
    """Require X-API-Key header matching settings.api_auth_token when configured."""
    token = (get_settings().api_auth_token or "").strip()
    if not token:
        return
    provided = request.headers.get("X-API-Key", "")
    if not provided or not secrets.compare_digest(
        provided.encode("utf-8"), token.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
        )


def issue_oauth_state(channel_id: int) -> str:
    """Issue a one-time OAuth CSRF state token bound to channel_id with a 15-minute TTL."""
    state = secrets.token_urlsafe(32)
    now = time.monotonic()
    expires_at = now + _OAUTH_STATE_TTL_SECONDS
    with _OAUTH_STATE_LOCK:
        expired = [k for k, (_, exp) in _OAUTH_STATES.items() if exp <= now]
        for key in expired:
            _OAUTH_STATES.pop(key, None)
        _OAUTH_STATES[state] = (channel_id, expires_at)
    return state


def verify_oauth_state(state: str) -> int | None:
    """Verify and consume a one-time OAuth CSRF state token, returning channel_id or None."""
    if not state:
        return None
    now = time.monotonic()
    with _OAUTH_STATE_LOCK:
        entry = _OAUTH_STATES.pop(state, None)
    if entry is None:
        return None
    channel_id, expires_at = entry
    if expires_at <= now:
        return None
    return channel_id
