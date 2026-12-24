"""API routes for YouTube OAuth 2.0 connection, metrics sync, scheduled publish, and comments."""

from __future__ import annotations

import html
import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.scripter import generate_comment_reply
from app.api.routes.mcn import PublishQueueItemOut
from app.core.config import get_settings
from app.core.db import get_session
from app.models import (
    Channel,
    ChannelComment,
    Output,
    ProductionProject,
    PublishRecord,
)
from app.publishers.youtube import (
    build_auth_url,
    exchange_code,
    is_channel_connected,
    is_oauth_configured,
    reply_to_comment,
    sync_channel_comments,
    sync_channel_metrics,
    upload_scheduled_video,
)
from app.services.mcn import compute_next_golden_slot

router = APIRouter(prefix="/youtube", tags=["youtube"])

logger = logging.getLogger(__name__)


class PublishToYouTubeRequest(BaseModel):
    scheduled_publish_at: str | None = None
    dry_run: bool | None = None


class ChannelCommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int
    channel_name: str = "—"
    market_region: str = "VN"
    fleet_code: str = ""
    remote_video_id: str
    video_title: str
    remote_comment_id: str
    author_name: str
    text: str
    published_at: datetime | None
    ai_suggested_reply: str
    reply_status: str
    replied_at: datetime | None


class ReplyCommentRequest(BaseModel):
    reply_text: str = Field(min_length=1, max_length=2000)


def _to_comment_out(comment: ChannelComment, session: Session) -> ChannelCommentOut:
    ch = session.get(Channel, comment.channel_id)
    out = ChannelCommentOut.model_validate(comment)
    if ch:
        out.channel_name = ch.name
        out.market_region = ch.market_region
        out.fleet_code = ch.fleet_code
    return out


@router.get("/status")
def youtube_status(session: Session = Depends(get_session)) -> dict[str, Any]:
    settings = get_settings()
    secrets_path = settings.resolve_youtube_client_secrets()
    channels = session.scalars(
        select(Channel)
        .where(Channel.active.is_(True))
        .order_by(Channel.fleet_code.asc(), Channel.id.asc())
    ).all()
    return {
        "oauth_configured": is_oauth_configured(),
        "client_secrets_path": str(secrets_path),
        "redirect_uri": settings.youtube_oauth_redirect_uri,
        "channels": [
            {
                "channel_id": ch.id,
                "name": ch.name,
                "fleet_code": ch.fleet_code,
                "market_region": ch.market_region,
                "youtube_channel_id": ch.youtube_channel_id,
                "youtube_handle": ch.youtube_handle,
                "oauth_connected": bool(ch.oauth_connected) or is_channel_connected(ch.id),
            }
            for ch in channels
        ],
    }


@router.get("/auth-url/{channel_id}")
def youtube_auth_url(channel_id: int, session: Session = Depends(get_session)) -> dict[str, str]:
    channel = session.get(Channel, channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")
    try:
        url = build_auth_url(channel_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"url": url, "auth_url": url}


@router.get("/oauth-callback")
def youtube_oauth_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...),
    session: Session = Depends(get_session),
) -> Any:
    try:
        channel_id = int(state)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="state channel_id không hợp lệ") from exc

    channel = session.get(Channel, channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    try:
        result = exchange_code(channel_id, code, session=session)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"OAuth callback lỗi: {exc}") from exc

    accept = request.headers.get("accept", "").lower()
    if "text/html" in accept:
        settings = get_settings()
        settings_url = f"{settings.frontend_origin.rstrip('/')}/settings"
        safe_url = html.escape(settings_url, quote=True)
        handle = html.escape(str(result.get("youtube_handle") or channel.name))
        yt_id = html.escape(str(result.get("youtube_channel_id") or "Đã lưu token"))
        body = f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta http-equiv="refresh" content="2;url={safe_url}" />
  <title>OrbitReel · Kết nối YouTube thành công</title>
  <style>
    body {{
      margin: 0; font-family: system-ui, -apple-system, sans-serif;
      background: #0b0d12; color: #eef2ff; display: grid; place-items: center;
      min-height: 100vh;
    }}
    .card {{
      background: #141821; border: 1px solid #262c3a; border-radius: 14px;
      padding: 28px 32px; max-width: 440px; text-align: center;
    }}
    h1 {{ font-size: 18px; margin: 0 0 8px; color: #34d399; }}
    p {{ font-size: 14px; color: #9ca3af; margin: 6px 0; }}
    code {{ color: #fbbf24; font-family: ui-monospace, monospace; }}
    a {{
      display: inline-block; margin-top: 16px; padding: 10px 18px;
      background: #f59e0b; color: #0b0d12; border-radius: 8px;
      text-decoration: none; font-weight: 600; font-size: 14px;
    }}
  </style>
</head>
<body>
  <div class="card">
    <h1>Đã kết nối YouTube thành công</h1>
    <p>Kênh: <strong>{handle}</strong></p>
    <p>YouTube ID: <code>{yt_id}</code></p>
    <p>Đang tự động quay lại OrbitReel Cài đặt…</p>
    <a href="{safe_url}">Quay lại Cài đặt ngay</a>
  </div>
</body>
</html>"""
        return HTMLResponse(content=body)

    return result


@router.post("/sync")
def sync_youtube(
    channel_id: int | None = Query(None),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    if channel_id is not None:
        ch = session.get(Channel, channel_id)
        if ch is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy kênh")
        targets = [ch]
    else:
        channels = session.scalars(
            select(Channel).where(Channel.active.is_(True)).order_by(Channel.id.asc())
        ).all()
        fleet = [c for c in channels if (c.fleet_code or "").strip()]
        targets = fleet or channels

    snapshots = []
    for ch in targets:
        snap = sync_channel_metrics(ch, session)
        snapshots.append(
            {
                "channel_id": ch.id,
                "subscribers": snap.subscribers,
                "total_views": snap.total_views,
                "watch_hours_365d": snap.watch_hours_365d,
                "source": snap.source,
            }
        )
    return {
        "synced": len(snapshots),
        "snapshots": snapshots,
        "detail": f"Đã đồng bộ {len(snapshots)} kênh",
    }


@router.post("/publish/{project_id}", response_model=PublishQueueItemOut)
def publish_project_to_youtube(
    project_id: int,
    payload: PublishToYouTubeRequest | None = None,
    session: Session = Depends(get_session),
) -> PublishQueueItemOut:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    if not project.output_id:
        raise HTTPException(status_code=422, detail="Dự án chưa có video thành phẩm để xuất bản")
    output = session.get(Output, project.output_id)
    if output is None:
        raise HTTPException(status_code=422, detail="Không tìm thấy bản ghi Output của dự án")
    channel = session.get(Channel, project.channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    settings = get_settings()
    req = payload or PublishToYouTubeRequest()
    if req.scheduled_publish_at:
        try:
            dt = datetime.fromisoformat(req.scheduled_publish_at.replace("Z", "+00:00"))
            scheduled_dt = dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="scheduled_publish_at không hợp lệ"
            ) from exc
    else:
        scheduled_dt = compute_next_golden_slot(
            channel.timezone,
            buffer_hours=settings.scheduled_buffer_hours,
        )

    dry_run = req.dry_run if req.dry_run is not None else (not is_channel_connected(channel.id))
    yt_meta = (project.social_package or {}).get("youtube") or {}
    title = str(yt_meta.get("title") or project.title or "OrbitReel Video")
    desc = str(yt_meta.get("caption") or output.caption_text or "")
    tags = list(yt_meta.get("hashtags") or output.hashtags or [])

    pub_res = upload_scheduled_video(
        channel=channel,
        output=output,
        title=title,
        description=desc,
        tags=tags,
        scheduled_publish_at=scheduled_dt,
        thumbnail_path=output.thumbnail_path,
        dry_run=dry_run,
    )

    rec = PublishRecord(
        project_id=project.id,
        output_id=output.id,
        channel_id=channel.id,
        platform="youtube",
        remote_video_id=pub_res.post_id,
        remote_url=pub_res.post_url,
        title=title[:300],
        visibility="scheduled",
        scheduled_publish_at=scheduled_dt,
        status="scheduled" if pub_res.success else "failed",
        error=pub_res.error,
    )
    session.add(rec)
    session.commit()
    session.refresh(rec)

    out = PublishQueueItemOut.model_validate(rec)
    out.channel_name = channel.name
    out.market_region = channel.market_region
    return out


@router.get("/comments", response_model=list[ChannelCommentOut])
def list_comments(
    channel_id: int | None = Query(None),
    status: str | None = Query(None),
    session: Session = Depends(get_session),
) -> list[ChannelCommentOut]:
    stmt = select(ChannelComment).order_by(ChannelComment.id.desc())
    if channel_id:
        stmt = stmt.where(ChannelComment.channel_id == channel_id)
    if status:
        stmt = stmt.where(ChannelComment.reply_status == status)
    rows = session.scalars(stmt).all()
    return [_to_comment_out(c, session) for c in rows]


@router.post("/comments/sync")
def sync_comments(
    channel_id: int | None = Query(None),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    if channel_id is not None:
        ch = session.get(Channel, channel_id)
        if ch is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy kênh")
        targets = [ch]
    else:
        targets = session.scalars(
            select(Channel).where(Channel.active.is_(True)).order_by(Channel.id.asc())
        ).all()

    total_added = 0
    synced = 0
    for ch in targets:
        if ch.oauth_connected or is_channel_connected(ch.id):
            added = sync_channel_comments(ch, session)
            total_added += len(added)
            synced += 1

    return {
        "synced": synced,
        "added": total_added,
        "detail": f"Đã quét {synced} kênh, thêm {total_added} bình luận mới",
    }


@router.post("/comments/{comment_id}/suggest-reply", response_model=ChannelCommentOut)
def suggest_comment_reply(
    comment_id: int,
    session: Session = Depends(get_session),
) -> ChannelCommentOut:
    comment = session.get(ChannelComment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bình luận")
    channel = session.get(Channel, comment.channel_id)
    language = channel.language if channel else "en"
    tone = channel.niche if channel and channel.niche else "friendly, helpful"

    reply = generate_comment_reply(
        comment_text=comment.text,
        video_title=comment.video_title,
        language=language,
        channel_tone=tone,
    )
    comment.ai_suggested_reply = reply
    session.commit()
    session.refresh(comment)
    return _to_comment_out(comment, session)


@router.post("/comments/{comment_id}/reply", response_model=ChannelCommentOut)
def send_comment_reply(
    comment_id: int,
    payload: ReplyCommentRequest,
    session: Session = Depends(get_session),
) -> ChannelCommentOut:
    comment = session.get(ChannelComment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bình luận")
    channel = session.get(Channel, comment.channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    res = reply_to_comment(channel, comment, payload.reply_text.strip())
    if not res.get("sent"):
        raise HTTPException(status_code=502, detail=res.get("detail") or "Gửi bình luận thất bại")

    comment.ai_suggested_reply = payload.reply_text.strip()
    comment.reply_status = "replied"
    comment.replied_at = datetime.utcnow()
    session.commit()
    session.refresh(comment)
    return _to_comment_out(comment, session)


@router.post("/comments/{comment_id}/ignore", response_model=ChannelCommentOut)
def ignore_comment(comment_id: int, session: Session = Depends(get_session)) -> ChannelCommentOut:
    comment = session.get(ChannelComment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bình luận")
    comment.reply_status = "ignored"
    session.commit()
    session.refresh(comment)
    return _to_comment_out(comment, session)
