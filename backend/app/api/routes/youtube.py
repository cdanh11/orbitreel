"""API routes for YouTube OAuth 2.0 connection, metrics sync, scheduled publish, and comments."""

from __future__ import annotations

import html
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from googleapiclient.discovery import build
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.scripter import generate_comment_reply
from app.api.routes.mcn import PublishQueueItemOut
from app.core.config import get_settings
from app.core.db import get_session
from app.core.security import issue_oauth_state, require_api_key, verify_oauth_state
from app.models import (
    Channel,
    ChannelComment,
    ChannelMetricSnapshot,
    Job,
    Output,
    ProductionProject,
    ProjectStatus,
    PublishRecord,
)
from app.publishers.youtube import (
    _load_credentials,
    build_auth_url,
    exchange_code,
    is_channel_connected,
    is_oauth_configured,
    reply_to_comment,
    sync_channel_comments,
    sync_channel_metrics,
)
from app.services.alerts import list_active_alerts
from app.services.maintenance import get_disk_usage_report
from app.services.mcn import compute_next_golden_slot
from app.services.studio_publish import (
    DuplicatePublishError,
    FallbackContentPublishError,
    publish_project_output_idempotent,
)
from app.services.youtube_reconcile import reconcile_channel_uploads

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
    csrf_state = issue_oauth_state(channel_id)
    parsed = urlparse(url)
    qs = parse_qs(parsed.query, keep_blank_values=True)
    qs["state"] = [csrf_state]
    url = urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))
    return {"url": url, "auth_url": url}


@router.get("/oauth-callback")
def youtube_oauth_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...),
    session: Session = Depends(get_session),
) -> Any:
    channel_id = verify_oauth_state(state)
    if channel_id is None:
        raise HTTPException(status_code=422, detail="OAuth state không hợp lệ hoặc đã hết hạn")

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


@router.post("/sync", dependencies=[Depends(require_api_key)])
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


@router.post(
    "/publish/{project_id}",
    response_model=PublishQueueItemOut,
    dependencies=[Depends(require_api_key)],
)
def publish_project_to_youtube(
    project_id: int,
    payload: PublishToYouTubeRequest | None = None,
    session: Session = Depends(get_session),
) -> PublishQueueItemOut:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    if project.status != ProjectStatus.APPROVED.value:
        raise HTTPException(
            status_code=422,
            detail="Dự án phải ở trạng thái approved trước khi xuất bản",
        )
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

    try:
        rec = publish_project_output_idempotent(
            session=session,
            project=project,
            channel=channel,
            output=output,
            title=title,
            description=desc,
            tags=tags,
            scheduled_dt=scheduled_dt,
            thumbnail_path=output.thumbnail_path,
            dry_run=dry_run,
        )
    except FallbackContentPublishError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DuplicatePublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    out = PublishQueueItemOut.model_validate(rec)
    out.channel_name = channel.name
    out.market_region = channel.market_region
    return out


class ReconcilePublishRecordRequest(BaseModel):
    action: Literal["attach_video_id", "confirm_not_uploaded"]
    remote_video_id: str | None = None
    target_status: Literal["scheduled", "published"] = "scheduled"
    reason: str = Field(..., min_length=1, max_length=500)


@router.post(
    "/publish-records/{record_id}/reconcile",
    response_model=PublishQueueItemOut,
    dependencies=[Depends(require_api_key)],
)
def reconcile_publish_record(
    record_id: int,
    payload: ReconcilePublishRecordRequest,
    session: Session = Depends(get_session),
) -> PublishQueueItemOut:
    rec = session.get(PublishRecord, record_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi PublishRecord")

    if rec.status not in ("needs_reconcile", "uploading"):
        raise HTTPException(
            status_code=422,
            detail=f"Chỉ đối soát bản ghi đang needs_reconcile/uploading (hiện tại: {rec.status})",
        )

    reason_clean = payload.reason.strip()
    if not reason_clean:
        raise HTTPException(status_code=422, detail="Bắt buộc nhập lý do đối soát")

    if payload.action == "attach_video_id":
        vid = (payload.remote_video_id or "").strip()
        if not vid:
            raise HTTPException(
                status_code=422,
                detail="Bắt buộc nhập remote_video_id khi chọn attach_video_id",
            )
        rec.remote_video_id = vid
        rec.remote_url = f"https://www.youtube.com/watch?v={vid}"
        rec.status = payload.target_status
        rec.error = None
    else:
        rec.status = "failed"
        rec.error = f"Reconciled not uploaded: {reason_clean}"

    session.commit()
    session.refresh(rec)
    ch = session.get(Channel, rec.channel_id)
    out = PublishQueueItemOut.model_validate(rec)
    out.channel_name = ch.name if ch else ""
    out.market_region = ch.market_region if ch else "VN"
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


@router.post("/comments/sync", dependencies=[Depends(require_api_key)])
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


@router.post(
    "/comments/{comment_id}/suggest-reply",
    response_model=ChannelCommentOut,
    dependencies=[Depends(require_api_key)],
)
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


@router.post(
    "/comments/{comment_id}/reply",
    response_model=ChannelCommentOut,
    dependencies=[Depends(require_api_key)],
)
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


@router.post(
    "/comments/{comment_id}/ignore",
    response_model=ChannelCommentOut,
    dependencies=[Depends(require_api_key)],
)
def ignore_comment(comment_id: int, session: Session = Depends(get_session)) -> ChannelCommentOut:
    comment = session.get(ChannelComment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bình luận")
    comment.reply_status = "ignored"
    session.commit()
    session.refresh(comment)
    return _to_comment_out(comment, session)


_LIVE_TRACKER_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_LIVE_TRACKER_TTL_S = 300.0


def _classify_video_category(title: str) -> str:
    low = (title or "").lower()
    if any(
        k in low
        for k in (
            "asmr",
            "ball",
            "doubles",
            "sand",
            "domino",
            "plinko",
            "ring",
            "xylophone",
            "ドロップ",
            "ネオン砂",
            "玉",
            "スーパーノヴァ",
            "増殖",
        )
    ):
        return "ASMR Physics"
    if any(
        k in low
        for k in (
            "black hole",
            "prism",
            "t-rex",
            "science",
            "physics",
            "ppi",
            "ブラックホール",
            "ティラノサウルス",
        )
    ):
        return "Science & Explainer"
    if any(k in low for k in ("vending", "midnight", "自販機", "story", "rain", "cat")):
        return "AI Story / Flow"
    return "Other"


def _fetch_channel_top_geographies(
    creds: Any, target_region: str
) -> tuple[list[dict[str, Any]], float]:
    """Query YouTube Analytics API v2 for 90-day country view breakdown."""
    try:
        yta = build("youtubeAnalytics", "v2", credentials=creds)
        end_dt = datetime.now(UTC).date()
        start_dt = end_dt - timedelta(days=90)
        rep = (
            yta.reports()
            .query(
                ids="channel==MINE",
                startDate=start_dt.isoformat(),
                endDate=end_dt.isoformat(),
                metrics="views",
                dimensions="country",
                sort="-views",
                maxResults=8,
            )
            .execute()
        )
        rows = rep.get("rows") or []
        total_geo_views = sum(int(r[1]) for r in rows if len(r) >= 2)
        if total_geo_views <= 0:
            return [], 0.0
        geo_list: list[dict[str, Any]] = []
        target_share = 0.0
        tgt = (target_region or "").strip().upper()
        for r in rows:
            if len(r) < 2:
                continue
            code = str(r[0]).upper()
            v_cnt = int(r[1])
            pct = round((v_cnt / total_geo_views) * 100.0, 1)
            geo_list.append({"country": code, "views": v_cnt, "share_pct": pct})
            if code == tgt:
                target_share = pct
        return geo_list, target_share
    except Exception as exc:
        logger.warning("Analytics top geographies unavailable: %s", exc)
        return [], 0.0


def _fetch_channel_retention_metrics(creds: Any) -> dict[str, float]:
    """Query YouTube Analytics API v2 for 90-day averageViewDuration & averageViewPercentage."""
    try:
        yta = build("youtubeAnalytics", "v2", credentials=creds)
        end_dt = datetime.now(UTC).date()
        start_dt = end_dt - timedelta(days=90)
        rep = (
            yta.reports()
            .query(
                ids="channel==MINE",
                startDate=start_dt.isoformat(),
                endDate=end_dt.isoformat(),
                metrics="averageViewDuration,averageViewPercentage",
            )
            .execute()
        )
        rows = rep.get("rows") or []
        if rows and len(rows[0]) >= 2:
            return {
                "average_view_duration_s": round(float(rows[0][0] or 0.0), 2),
                "average_view_percentage": round(float(rows[0][1] or 0.0), 2),
            }
        return {"average_view_duration_s": 0.0, "average_view_percentage": 0.0}
    except Exception as exc:
        logger.warning("Analytics retention metrics unavailable: %s", exc)
        return {"average_view_duration_s": 0.0, "average_view_percentage": 0.0}


def _build_ypp_2027_progress(
    subscribers: int,
    watch_hours_365d: float,
    shorts_views_90d: int,
    avg_view_percentage: float,
    total_views: int,
) -> dict[str, Any]:
    return {
        "fan_funding_subs_target": 500,
        "full_subs_target": 1000,
        "watch_hours_target": 8000,
        "shorts_views_90d_target": 20000000,
        "current_subs": subscribers,
        "current_watch_hours": round(watch_hours_365d, 2),
        "current_shorts_views_90d": shorts_views_90d,
        "fan_funding_subs_pct": round(min(100.0, (subscribers / 500.0) * 100.0), 1),
        "full_subs_pct": round(min(100.0, (subscribers / 1000.0) * 100.0), 1),
        "watch_hours_pct": round(min(100.0, (watch_hours_365d / 8000.0) * 100.0), 1),
        "shorts_views_90d_pct": round(min(100.0, (shorts_views_90d / 20000000.0) * 100.0), 2),
        "decision_gate_6w": {
            "shorts_retention_target": 70,
            "long_retention_target": 35,
            "subs_per_1k_views_target": 5,
            "current_avg_view_percentage": round(avg_view_percentage, 2),
            "current_subs_per_1k_views": (
                round(subscribers / (total_views / 1000.0), 2) if total_views > 0 else 0.0
            ),
        },
    }


def _build_db_pipeline_progress(session: Session) -> dict[str, Any]:
    proj_rows = session.execute(
        select(ProductionProject.status, func.count(ProductionProject.id)).group_by(
            ProductionProject.status
        )
    ).all()
    projects_by_status = {str(s): int(c) for s, c in proj_rows}
    total_projects = sum(projects_by_status.values())
    total_outputs = int(session.scalar(select(func.count(Output.id))) or 0)

    pub_rows = session.execute(
        select(PublishRecord.status, func.count(PublishRecord.id)).group_by(PublishRecord.status)
    ).all()
    publish_records_by_status = {str(s): int(c) for s, c in pub_rows}
    total_publish_records = sum(publish_records_by_status.values())

    return {
        "done": projects_by_status.get("approved", 0),
        "running": sum(
            projects_by_status.get(s, 0)
            for s in ("analyzing", "scripting", "sourcing", "rendering", "qa_checking")
        ),
        "queued": sum(
            projects_by_status.get(s, 0)
            for s in ("draft", "awaiting_script_approval", "awaiting_review")
        ),
        "failed": projects_by_status.get("failed", 0),
        "rejected": projects_by_status.get("rejected", 0),
        "total_projects": total_projects,
        "total_outputs": total_outputs,
        "total_publish_records": total_publish_records,
        "projects_by_status": projects_by_status,
        "publish_records_by_status": publish_records_by_status,
    }


def _build_db_job_summary(session: Session) -> dict[str, Any]:
    proj_rows = session.execute(
        select(ProductionProject.status, func.count(ProductionProject.id)).group_by(
            ProductionProject.status
        )
    ).all()
    projects_by_status = {str(s): int(c) for s, c in proj_rows}
    total_projects = sum(projects_by_status.values())

    published_count = int(
        session.scalar(
            select(func.count(PublishRecord.id)).where(PublishRecord.status == "published")
        )
        or 0
    )
    now_naive = datetime.now(UTC).replace(tzinfo=None)
    active_leases = int(
        session.scalar(
            select(func.count(Job.id)).where(
                Job.lease_owner.is_not(None),
                Job.lease_until.is_not(None),
                Job.lease_until > now_naive,
            )
        )
        or 0
    )
    needs_reconcile = int(
        session.scalar(
            select(func.count(Job.id)).where(Job.step_state == "needs_reconcile")
        )
        or 0
    )

    approved = projects_by_status.get("approved", 0)
    return {
        "total_projects": total_projects,
        "awaiting_review": projects_by_status.get("awaiting_review", 0),
        "approved": approved,
        "rejected": projects_by_status.get("rejected", 0),
        "running": sum(
            projects_by_status.get(s, 0)
            for s in ("analyzing", "scripting", "sourcing", "rendering", "qa_checking")
        ),
        "queued": sum(
            projects_by_status.get(s, 0)
            for s in ("draft", "awaiting_script_approval", "awaiting_review")
        ),
        "failed": projects_by_status.get("failed", 0),
        "done": approved,
        "published_count": published_count,
        "active_leases": active_leases,
        "needs_reconcile": needs_reconcile,
    }


def _serialize_active_alerts(session: Session, limit: int = 20) -> list[dict[str, Any]]:
    alerts = list_active_alerts(session, limit=limit)
    return [
        {
            "id": a.id,
            "severity": a.severity,
            "category": a.category,
            "title": a.title,
            "detail": a.detail,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in alerts
    ]


@router.post("/reconcile", dependencies=[Depends(require_api_key)])
def reconcile_youtube_uploads(
    channel_id: int | None = Query(None),
    max_results: int = Query(50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Read-only reconciliation of real YouTube uploads into PublishRecord."""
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

    results = [reconcile_channel_uploads(ch, session, max_results=max_results) for ch in targets]
    total_fetched = sum(int(r.get("total_fetched") or 0) for r in results)
    total_created = sum(int(r.get("created") or 0) for r in results)
    total_updated = sum(int(r.get("updated") or 0) for r in results)
    return {
        "total_channels": len(results),
        "reconciled_channels": len(results),
        "total_fetched": total_fetched,
        "created": total_created,
        "updated": total_updated,
        "total_created": total_created,
        "total_updated": total_updated,
        "results": results,
    }


@router.get("/live-tracker")
def youtube_live_tracker(
    refresh: bool = Query(default=False),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Fetch live YouTube channel/video metrics (views, likes, comments) and niche analysis."""
    now = time.time()
    cached = _LIVE_TRACKER_CACHE.get("data")
    if (
        not refresh
        and cached is not None
        and (now - float(_LIVE_TRACKER_CACHE.get("ts") or 0.0)) < _LIVE_TRACKER_TTL_S
    ):
        cached["pipeline_progress"] = _build_db_pipeline_progress(session)
        cached["job_summary"] = _build_db_job_summary(session)
        cached["active_alerts"] = _serialize_active_alerts(session)
        cached["disk_usage"] = get_disk_usage_report()
        return cached

    channels = session.scalars(
        select(Channel)
        .where(Channel.active.is_(True))
        .order_by(Channel.fleet_code.asc(), Channel.id.asc())
    ).all()

    channel_rows: list[dict[str, Any]] = []
    video_rows: list[dict[str, Any]] = []
    connected_channels = 0

    for ch in channels:
        creds = _load_credentials(ch.id)
        if creds is None:
            continue
        try:
            yt = build("youtube", "v3", credentials=creds)
            ch_resp = (
                yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()
            )
            items = ch_resp.get("items") or []
            if not items:
                continue
            connected_channels += 1
            ch_item = items[0]
            ch_stats = ch_item.get("statistics") or {}
            ch_subs = int(ch_stats.get("subscriberCount") or 0)
            ch_views = int(ch_stats.get("viewCount") or 0)
            ch_video_count = int(ch_stats.get("videoCount") or 0)
            uploads_pl = ((ch_item.get("contentDetails") or {}).get("relatedPlaylists") or {}).get(
                "uploads"
            )
            yt_handle = (
                (ch_item.get("snippet") or {}).get("customUrl") or ch.youtube_handle or ch.name
            )

            ch_videos: list[dict[str, Any]] = []
            if uploads_pl:
                pl_resp = (
                    yt.playlistItems()
                    .list(part="contentDetails", playlistId=uploads_pl, maxResults=30)
                    .execute()
                )
                vid_ids = [
                    p["contentDetails"]["videoId"]
                    for p in (pl_resp.get("items") or [])
                    if (p.get("contentDetails") or {}).get("videoId")
                ]
                if vid_ids:
                    v_resp = (
                        yt.videos()
                        .list(part="snippet,statistics,contentDetails", id=",".join(vid_ids))
                        .execute()
                    )
                    for v in v_resp.get("items") or []:
                        vid = str(v.get("id") or "")
                        sn = v.get("snippet") or {}
                        st = v.get("statistics") or {}
                        thumbs = sn.get("thumbnails") or {}
                        thumb_url = (
                            (thumbs.get("medium") or {}).get("url")
                            or (thumbs.get("high") or {}).get("url")
                            or (thumbs.get("default") or {}).get("url")
                            or ""
                        )
                        views = int(st.get("viewCount") or 0)
                        likes = int(st.get("likeCount") or 0)
                        comments = int(st.get("commentCount") or 0)
                        eng = round(((likes + comments) / views) * 100.0, 2) if views > 0 else 0.0
                        title = str(sn.get("title") or "")
                        row = {
                            "video_id": vid,
                            "channel_id": ch.id,
                            "channel_name": ch.name,
                            "fleet_code": ch.fleet_code or "",
                            "market_region": (ch.market_region or "VN").upper(),
                            "youtube_handle": yt_handle,
                            "title": title,
                            "published_at": str(sn.get("publishedAt") or ""),
                            "thumbnail_url": thumb_url,
                            "youtube_url": f"https://www.youtube.com/shorts/{vid}",
                            "views": views,
                            "likes": likes,
                            "comments": comments,
                            "engagement_rate": eng,
                            "category": _classify_video_category(title),
                        }
                        ch_videos.append(row)
                        video_rows.append(row)

            ch_total_likes = sum(v["likes"] for v in ch_videos)
            top_v = max(ch_videos, key=lambda x: x["views"], default=None)
            avg_views = round(ch_views / ch_video_count, 1) if ch_video_count > 0 else 0.0
            region_upper = (ch.market_region or "VN").upper()
            top_geos, target_share = _fetch_channel_top_geographies(creds, region_upper)
            retention = _fetch_channel_retention_metrics(creds)
            latest_snap = session.scalar(
                select(ChannelMetricSnapshot)
                .where(ChannelMetricSnapshot.channel_id == ch.id)
                .order_by(ChannelMetricSnapshot.synced_at.desc(), ChannelMetricSnapshot.id.desc())
                .limit(1)
            )
            watch_hours_365d = float(latest_snap.watch_hours_365d) if latest_snap else 0.0
            shorts_views_90d = (
                int(latest_snap.shorts_views_90d)
                if latest_snap and latest_snap.shorts_views_90d
                else ch_views
            )
            ypp_2027 = _build_ypp_2027_progress(
                subscribers=ch_subs,
                watch_hours_365d=watch_hours_365d,
                shorts_views_90d=shorts_views_90d,
                avg_view_percentage=retention["average_view_percentage"],
                total_views=ch_views,
            )
            channel_rows.append(
                {
                    "channel_id": ch.id,
                    "name": ch.name,
                    "fleet_code": ch.fleet_code or "",
                    "market_region": region_upper,
                    "youtube_handle": yt_handle,
                    "subscribers": ch_subs,
                    "total_views": ch_views,
                    "total_likes": ch_total_likes,
                    "video_count": ch_video_count,
                    "avg_views_per_video": avg_views,
                    "top_video_title": top_v["title"] if top_v else "—",
                    "top_video_views": top_v["views"] if top_v else 0,
                    "top_geographies": top_geos,
                    "target_market_share_pct": target_share,
                    "retention": {
                        "average_view_duration_s": retention["average_view_duration_s"],
                        "average_view_percentage": retention["average_view_percentage"],
                    },
                    "average_view_duration_s": retention["average_view_duration_s"],
                    "average_view_percentage": retention["average_view_percentage"],
                    "ypp_2027": ypp_2027,
                }
            )
        except Exception as exc:
            logger.warning("Live tracker skip channel %s: %s", ch.id, exc)

    video_rows.sort(key=lambda x: (x["views"], x["published_at"]), reverse=True)

    total_views = sum(c["total_views"] for c in channel_rows)
    total_likes = sum(v["likes"] for v in video_rows)
    total_comments = sum(v["comments"] for v in video_rows)
    total_subs = sum(c["subscribers"] for c in channel_rows)
    total_videos = len(video_rows)
    avg_eng = (
        round(((total_likes + total_comments) / total_views) * 100.0, 2) if total_views > 0 else 0.0
    )

    cat_map: dict[str, list[dict[str, Any]]] = {}
    for v in video_rows:
        cat_map.setdefault(v["category"], []).append(v)

    category_rows: list[dict[str, Any]] = []
    for cat, items in cat_map.items():
        c_views = sum(i["views"] for i in items)
        c_likes = sum(i["likes"] for i in items)
        c_comments = sum(i["comments"] for i in items)
        c_avg_views = round(c_views / len(items), 1) if items else 0.0
        c_eng = round(((c_likes + c_comments) / c_views) * 100.0, 2) if c_views > 0 else 0.0
        category_rows.append(
            {
                "category": cat,
                "video_count": len(items),
                "total_views": c_views,
                "avg_views": c_avg_views,
                "total_likes": c_likes,
                "avg_engagement_rate": c_eng,
                "is_winner": False,
            }
        )
    category_rows.sort(key=lambda x: x["avg_views"], reverse=True)
    if category_rows:
        category_rows[0]["is_winner"] = True

    pipeline_progress = _build_db_pipeline_progress(session)
    job_summary = _build_db_job_summary(session)
    active_alerts = _serialize_active_alerts(session)
    disk_usage = get_disk_usage_report()
    avg_dur_s = (
        round(sum(c["average_view_duration_s"] for c in channel_rows) / len(channel_rows), 2)
        if channel_rows
        else 0.0
    )
    avg_pct = (
        round(sum(c["average_view_percentage"] for c in channel_rows) / len(channel_rows), 2)
        if channel_rows
        else 0.0
    )
    agg_watch_hours = sum(
        float((c.get("ypp_2027") or {}).get("current_watch_hours") or 0.0) for c in channel_rows
    )
    agg_shorts_views_90d = sum(
        int((c.get("ypp_2027") or {}).get("current_shorts_views_90d") or 0) for c in channel_rows
    )
    agg_ypp_2027 = _build_ypp_2027_progress(
        subscribers=total_subs,
        watch_hours_365d=agg_watch_hours,
        shorts_views_90d=agg_shorts_views_90d,
        avg_view_percentage=avg_pct,
        total_views=total_views,
    )

    recommendations = [
        {
            "mode": "ball_multiply (multiplier_gates · hexagon · 2048)",
            "title_en": "1 Ball Multiplies to 2048 Balls in a Neon Hexagon · Supernova ASMR",
            "title_ja": "【ASMR】1つの光の玉が2048個に増殖！六角形スーパーノヴァ",
            "reason": (
                "Nhân bản công thức #1 (1,321 views US) với bản đồ lục giác + "
                "cổng nhân 2x/3x và ngưỡng nổ 2048 bóng."
            ),
            "expected_hook": "1 Ball × Multiplier Gates → 2048 Supernova",
        },
        {
            "mode": "ring_escape (12-Ring Neon Shatter)",
            "title_en": "12 Rotating Neon Rings · Can the Core Ball Shatter All 12?",
            "title_ja": "【ASMR】回転する12層のネオンリングを全て破壊できるか？",
            "reason": (
                "Nhịp va chạm tăng tốc liên tục giữ chân người xem tới giây cuối "
                "khi vòng thứ 12 vỡ tung."
            ),
            "expected_hook": "12 Rings · Wait for Ring #12 Shatter",
        },
        {
            "mode": "gravity_sand (8-Layer Crystal Laser)",
            "title_en": "8 Neon Crystal Sand Layers · Watch the Laser Crest Finale",
            "title_ja": "【ASMR】8色のネオン結晶砂が満たされる究極の癒し映像",
            "reason": (
                "Đã đạt 1,122 views trên JP B3; nâng cấp độ phân giải hạt mịn & "
                "âm thanh cát rơi stereo."
            ),
            "expected_hook": "8-Layer Neon Sand · Wait for Full Crest",
        },
        {
            "mode": "xylophone_bounce (Perfect Pitch Gong)",
            "title_en": "25 Light Balls vs Perfect Pitch Xylophone · Finale Gong",
            "title_ja": "【ASMR】25個の光玉が奏でる完璧な音階｜フィナーレゴング",
            "reason": (
                "Kết hợp thành công 1,131 views của '25-ball drop' với "
                "âm giai Pentatonic/Hirajoshi chuẩn nhịp."
            ),
            "expected_hook": "Perfect Pitch Bounce · Wait for Finale Gong",
        },
    ]

    payload = {
        "synced_at": datetime.now(UTC).isoformat(),
        "summary": {
            "total_views": total_views,
            "total_likes": total_likes,
            "total_comments": total_comments,
            "total_subscribers": total_subs,
            "total_videos": total_videos,
            "avg_engagement_rate": avg_eng,
            "connected_channels": connected_channels,
            "avg_view_duration_s": avg_dur_s,
            "avg_view_percentage": avg_pct,
        },
        "channels": channel_rows,
        "videos": video_rows,
        "category_performance": category_rows,
        "recommendations": recommendations,
        "pipeline_progress": pipeline_progress,
        "job_summary": job_summary,
        "ypp_2027": agg_ypp_2027,
        "active_alerts": active_alerts,
        "disk_usage": disk_usage,
    }
    _LIVE_TRACKER_CACHE["ts"] = now
    _LIVE_TRACKER_CACHE["data"] = payload
    return payload
