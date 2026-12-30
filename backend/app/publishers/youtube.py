"""YouTube Data API v3 publisher, OAuth 2.0 flow, metrics sync, and comments."""

from __future__ import annotations

import hashlib
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import (
    Channel,
    ChannelComment,
    ChannelMetricSnapshot,
    PublishRecord,
)
from app.publishers.base import PublishResult, SocialPublisherBase, register_publisher

logger = logging.getLogger(__name__)

YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

_MARKET_DEFAULT_RPM = {
    "US": 6.8,
    "JP": 4.5,
    "VN": 1.4,
}

_PENDING_CODE_VERIFIERS: dict[int, str] = {}


def _verifier_path(channel_id: int) -> Path:
    oauth_dir = Path(get_settings().oauth_dir)
    oauth_dir.mkdir(parents=True, exist_ok=True)
    return oauth_dir / f".pkce_channel_{channel_id}.txt"


def _save_code_verifier(channel_id: int, verifier: str) -> None:
    _PENDING_CODE_VERIFIERS[channel_id] = verifier
    _verifier_path(channel_id).write_text(verifier, encoding="utf-8")


def _load_code_verifier(channel_id: int) -> str | None:
    if channel_id in _PENDING_CODE_VERIFIERS:
        return _PENDING_CODE_VERIFIERS[channel_id]
    path = _verifier_path(channel_id)
    if path.exists():
        text = path.read_text(encoding="utf-8").strip()
        return text or None
    return None


def _clear_code_verifier(channel_id: int) -> None:
    _PENDING_CODE_VERIFIERS.pop(channel_id, None)
    _verifier_path(channel_id).unlink(missing_ok=True)


def _client_secrets_path() -> Path:
    return get_settings().resolve_youtube_client_secrets()


def _token_path(channel_id: int) -> Path:
    settings = get_settings()
    oauth_dir = Path(settings.oauth_dir)
    oauth_dir.mkdir(parents=True, exist_ok=True)
    return oauth_dir / f"channel_{channel_id}.json"


def is_oauth_configured() -> bool:
    """Return True if Google OAuth client_secrets.json exists on disk."""
    path = _client_secrets_path()
    return path.exists() and path.is_file() and path.stat().st_size > 0


def is_channel_connected(channel_id: int) -> bool:
    """Return True if a stored OAuth token exists for the given channel."""
    path = _token_path(channel_id)
    return path.exists() and path.is_file() and path.stat().st_size > 0


def _load_credentials(channel_id: int) -> Credentials | None:
    token_file = _token_path(channel_id)
    if not token_file.exists():
        return None
    try:
        creds = Credentials.from_authorized_user_file(str(token_file), YOUTUBE_SCOPES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            token_file.write_text(creds.to_json(), encoding="utf-8")
        return creds
    except Exception as exc:
        logger.warning("Không đọc/làm mới được token YouTube kênh %s: %s", channel_id, exc)
        return None


def build_auth_url(channel_id: int, state: str | None = None) -> str:
    """Build Google OAuth2 authorization URL for connecting a YouTube channel."""
    secrets = _client_secrets_path()
    if not secrets.exists():
        raise FileNotFoundError(
            f"Chưa có file cấu hình OAuth: {secrets}. "
            "Hãy tải client_secrets.json từ Google Cloud Console."
        )
    settings = get_settings()
    flow = Flow.from_client_secrets_file(
        str(secrets),
        scopes=YOUTUBE_SCOPES,
        redirect_uri=settings.youtube_oauth_redirect_uri,
    )
    auth_url, _state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        state=state or str(channel_id),
    )
    verifier = getattr(flow, "code_verifier", None)
    if verifier:
        _save_code_verifier(channel_id, str(verifier))
    return str(auth_url)


def exchange_code(
    channel_id: int,
    code: str,
    session: Session | None = None,
) -> dict[str, Any]:
    """Exchange OAuth authorization code for credentials and store token JSON."""
    secrets = _client_secrets_path()
    if not secrets.exists():
        raise FileNotFoundError(f"Chưa có file cấu hình OAuth: {secrets}")
    settings = get_settings()
    os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
    code_verifier = _load_code_verifier(channel_id)
    flow = Flow.from_client_secrets_file(
        str(secrets),
        scopes=YOUTUBE_SCOPES,
        redirect_uri=settings.youtube_oauth_redirect_uri,
        code_verifier=code_verifier,
        autogenerate_code_verifier=False,
    )
    flow.fetch_token(code=code)
    _clear_code_verifier(channel_id)
    creds = flow.credentials
    token_file = _token_path(channel_id)
    token_file.write_text(creds.to_json(), encoding="utf-8")

    yt_channel_id: str | None = None
    yt_handle: str | None = None
    try:
        youtube = build("youtube", "v3", credentials=creds)
        resp = youtube.channels().list(part="id,snippet", mine=True).execute()
        items = resp.get("items") or []
        if items:
            first = items[0]
            yt_channel_id = first.get("id")
            snippet = first.get("snippet") or {}
            yt_handle = snippet.get("customUrl") or snippet.get("title")
    except Exception as exc:
        logger.warning("Không lấy được metadata kênh YouTube sau OAuth: %s", exc)

    if session is not None:
        channel = session.get(Channel, channel_id)
        if channel is not None:
            if yt_channel_id:
                channel.youtube_channel_id = yt_channel_id
            if yt_handle:
                channel.youtube_handle = yt_handle
            channel.oauth_connected = True
            session.commit()

    return {
        "channel_id": channel_id,
        "youtube_channel_id": yt_channel_id,
        "youtube_handle": yt_handle,
        "connected": True,
    }


def _resolve_youtube_language(market_region: str | None, language: str | None) -> tuple[str, str]:
    reg = (market_region or "").strip().upper()
    lang = (language or "").strip().lower()[:2]
    if reg == "US" or lang == "en":
        return ("en-US", "en-US")
    if reg == "JP" or lang == "ja":
        return ("ja", "ja")
    if reg == "VN" or lang == "vi":
        return ("vi", "vi")
    return ("en-US", "en-US")


def _to_yt_iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt_utc = dt.astimezone(UTC)
    else:
        dt_utc = dt.replace(tzinfo=UTC)
    return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


@register_publisher
class YouTubePublisher(SocialPublisherBase):
    """YouTube Data API v3 publisher supporting scheduled uploads, metrics, and comments."""

    platform = "youtube"

    def check_auth(self) -> tuple[bool, str]:
        if not is_oauth_configured():
            return False, f"Chưa có {_client_secrets_path()}"
        return True, "Đã cấu hình Google OAuth client_secrets.json"

    def publish(self, output: Any, social_meta: dict[str, Any]) -> PublishResult:
        meta = social_meta if isinstance(social_meta, dict) else {}
        yt_meta = meta.get("youtube") if isinstance(meta.get("youtube"), dict) else meta
        title = str(
            yt_meta.get("title") or getattr(output, "caption_text", "") or "OrbitReel Video"
        )
        description = str(yt_meta.get("caption") or getattr(output, "caption_text", "") or "")
        tags = list(yt_meta.get("hashtags") or getattr(output, "hashtags", []) or [])
        channel = meta.get("_channel")
        session = meta.get("_session")
        project = meta.get("_project")
        if channel is None or session is None or project is None:
            return PublishResult(
                success=False,
                platform=self.platform,
                error=(
                    "Thiếu _session, _project hoặc _channel; "
                    "mọi đường upload phải qua publish_project_output_idempotent"
                ),
            )

        from app.services.studio_publish import (
            DuplicatePublishError,
            FallbackContentPublishError,
            publish_project_output_idempotent,
        )

        try:
            rec = publish_project_output_idempotent(
                session=session,
                project=project,
                channel=channel,
                output=output,
                title=title,
                description=description,
                tags=tags,
                scheduled_dt=meta.get("_scheduled_publish_at"),
                thumbnail_path=getattr(output, "thumbnail_path", None),
                dry_run=bool(meta.get("_dry_run", False)),
            )
        except (DuplicatePublishError, FallbackContentPublishError) as exc:
            return PublishResult(
                success=False,
                platform=self.platform,
                error=str(exc),
            )

        return PublishResult(
            success=rec.status in ("scheduled", "published", "simulated"),
            platform=self.platform,
            post_id=rec.remote_video_id,
            post_url=rec.remote_url,
            error=rec.error,
            raw={
                "publish_record_id": rec.id,
                "status": rec.status,
                "content_sha256": rec.content_sha256,
                "contains_synthetic_media": rec.contains_synthetic_media,
                "upload_session_uri": rec.upload_session_uri,
            },
        )


def _is_youtube_short(output: Any, video_path: Path) -> bool:
    """Detect vertical 9:16 short-form video (<= 65s) so Shorts skip redundant thumbnail upload."""
    meta = getattr(output, "meta_json", None) or {}
    if not isinstance(meta, dict):
        meta = {}
    aspect = str(getattr(output, "aspect_ratio", "") or meta.get("aspect_ratio") or "").strip()
    width = int(getattr(output, "width", 0) or meta.get("width") or 0)
    height = int(getattr(output, "height", 0) or meta.get("height") or 0)
    duration_s = float(
        getattr(output, "duration_s", 0)
        or getattr(output, "duration", 0)
        or meta.get("duration_s")
        or 0
    )

    if (width <= 0 or height <= 0 or duration_s <= 0) and video_path.is_file():
        try:
            from app.core.ffmpeg import probe

            info = probe(video_path)
            width = width or int(getattr(info, "width", 0) or 0)
            height = height or int(getattr(info, "height", 0) or 0)
            duration_s = duration_s or float(getattr(info, "duration_s", 0) or 0)
        except Exception as exc:
            logger.debug("Probe video thất bại khi kiểm tra Short (%s): %s", video_path, exc)

    is_vertical = aspect == "9:16" or (width > 0 and height > width)
    return bool(is_vertical and 0 < duration_s <= 65.0)


def _compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _find_existing_publish_record(
    channel_id: int,
    content_sha256: str,
    session: Session | None = None,
    exclude_record_id: int | None = None,
) -> PublishRecord | None:
    """Return existing non-failed/non-simulated PublishRecord for (channel_id, content_sha256)."""
    if not content_sha256 or not hasattr(PublishRecord, "content_sha256"):
        return None

    def _query(db: Session) -> PublishRecord | None:
        stmt = select(PublishRecord).where(
            PublishRecord.channel_id == channel_id,
            PublishRecord.platform == "youtube",
            PublishRecord.content_sha256 == content_sha256,
            PublishRecord.status.notin_(("failed", "simulated")),
        )
        if exclude_record_id is not None:
            stmt = stmt.where(PublishRecord.id != exclude_record_id)
        return db.scalar(stmt)

    if session is not None:
        return _query(session)
    try:
        with SessionLocal() as db:
            return _query(db)
    except Exception as exc:
        logger.debug("Bỏ qua kiểm tra trùng lặp content_sha256: %s", exc)
        return None


def upload_scheduled_video(
    channel: Channel,
    output: Any,
    title: str,
    description: str,
    tags: list[str],
    scheduled_publish_at: datetime | None,
    thumbnail_path: str | Path | None = None,
    dry_run: bool = False,
    contains_synthetic_media: bool = False,
    content_sha256: str | None = None,
    session: Session | None = None,
    exclude_record_id: int | None = None,
) -> PublishResult:
    """Upload a video to YouTube as scheduled private (with publishAt) or simulate in dry_run."""
    publish_at_iso = _to_yt_iso_utc(scheduled_publish_at)
    video_path = Path(str(getattr(output, "path", "") or ""))
    resolved_sha256 = (
        content_sha256
        or getattr(output, "content_sha256", None)
        or (_compute_file_sha256(video_path) if video_path.is_file() else None)
    )
    resolved_synthetic = bool(
        contains_synthetic_media or getattr(output, "contains_synthetic_media", False)
    )

    if dry_run:
        return PublishResult(
            success=True,
            platform="youtube",
            post_id=f"dryrun_{getattr(output, 'id', 0)}_{channel.id}",
            post_url=(
                f"https://studio.youtube.com/channel/{channel.youtube_channel_id}"
                if channel.youtube_channel_id
                else "https://studio.youtube.com/"
            ),
            raw={
                "dry_run": True,
                "status": "simulated",
                "scheduled_publish_at": publish_at_iso,
                "title": title[:100],
                "content_sha256": resolved_sha256,
                "contains_synthetic_media": resolved_synthetic,
            },
        )

    if resolved_sha256:
        existing = _find_existing_publish_record(
            channel.id,
            resolved_sha256,
            session=session,
            exclude_record_id=exclude_record_id,
        )
        if existing is not None:
            return PublishResult(
                success=False,
                platform="youtube",
                post_id=existing.remote_video_id,
                post_url=existing.remote_url,
                error=f"Video đã tồn tại trên kênh (content_sha256={resolved_sha256})",
                raw={
                    "duplicate": True,
                    "pre_upload_error": True,
                    "existing_record_id": existing.id,
                    "content_sha256": resolved_sha256,
                },
            )

    creds = _load_credentials(channel.id)
    if creds is None:
        return PublishResult(
            success=False,
            platform="youtube",
            error="Kênh chưa kết nối YouTube OAuth",
            raw={"pre_upload_error": True},
        )

    if not video_path.is_file():
        return PublishResult(
            success=False,
            platform="youtube",
            error=f"File video không tồn tại: {video_path}",
            raw={"pre_upload_error": True},
        )

    clean_tags = [str(t).lstrip("#").strip() for t in (tags or []) if str(t).strip()][:30]
    status_obj: dict[str, Any] = {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": resolved_synthetic,
    }
    if publish_at_iso:
        status_obj["publishAt"] = publish_at_iso

    default_lang, default_audio_lang = _resolve_youtube_language(
        getattr(channel, "market_region", None),
        getattr(channel, "language", None),
    )

    body = {
        "snippet": {
            "title": (title or "OrbitReel Video")[:100],
            "description": (description or "")[:5000],
            "tags": clean_tags,
            "categoryId": "22",
            "defaultLanguage": default_lang,
            "defaultAudioLanguage": default_audio_lang,
        },
        "status": status_obj,
    }

    upload_session_uri: str | None = None
    try:
        youtube = build("youtube", "v3", credentials=creds)
        media = MediaFileUpload(str(video_path), chunksize=4 * 1024 * 1024, resumable=True)
        request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
        response: dict[str, Any] | None = None
        while response is None:
            _status, response = request.next_chunk()
            if not upload_session_uri:
                upload_session_uri = getattr(request, "resumable_uri", None)

        video_id = str((response or {}).get("id") or "")
        if not video_id:
            return PublishResult(
                success=False,
                platform="youtube",
                error="YouTube API không trả về video ID",
                raw=response or {},
            )

        is_short = _is_youtube_short(output, video_path)
        thumb = Path(str(thumbnail_path)) if thumbnail_path else None
        thumb_skipped_for_short = False
        if is_short:
            thumb_skipped_for_short = bool(thumb and thumb.is_file())
            logger.info(
                "Bỏ qua upload thumbnail cho YouTube Short %s (tiết kiệm 50 quota units)",
                video_id,
            )
        elif thumb and thumb.is_file():
            try:
                youtube.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(str(thumb)),
                ).execute()
            except Exception as exc:
                logger.warning("Upload thumbnail cho %s thất bại (bỏ qua): %s", video_id, exc)

        raw_payload = dict(response or {})
        raw_payload["is_short"] = is_short
        raw_payload["thumbnail_skipped_for_short"] = thumb_skipped_for_short
        raw_payload["content_sha256"] = resolved_sha256
        raw_payload["contains_synthetic_media"] = resolved_synthetic
        if upload_session_uri:
            raw_payload["upload_session_uri"] = upload_session_uri

        return PublishResult(
            success=True,
            platform="youtube",
            post_id=video_id,
            post_url=f"https://www.youtube.com/watch?v={video_id}",
            raw=raw_payload,
        )
    except Exception as exc:
        logger.exception("YouTube upload thất bại cho kênh %s: %s", channel.id, exc)
        return PublishResult(
            success=False,
            platform="youtube",
            error=str(exc),
            raw={"upload_attempted": True, "upload_session_uri": upload_session_uri},
        )


def sync_channel_metrics(channel: Channel, session: Session) -> ChannelMetricSnapshot:
    """Sync YouTube channel metrics into ChannelMetricSnapshot (live API or simulated baseline)."""
    live_count_db = int(
        session.scalar(
            select(func.count())
            .select_from(PublishRecord)
            .where(PublishRecord.channel_id == channel.id, PublishRecord.status == "published")
        )
        or 0
    )
    sched_count_db = int(
        session.scalar(
            select(func.count())
            .select_from(PublishRecord)
            .where(PublishRecord.channel_id == channel.id, PublishRecord.status == "scheduled")
        )
        or 0
    )
    default_rpm = _MARKET_DEFAULT_RPM.get((channel.market_region or "VN").upper(), 1.5)

    creds = _load_credentials(channel.id)
    if creds is not None:
        try:
            youtube = build("youtube", "v3", credentials=creds)
            resp = youtube.channels().list(part="statistics,snippet", mine=True).execute()
            items = resp.get("items") or []
            if items:
                item = items[0]
                stats = item.get("statistics") or {}
                snippet = item.get("snippet") or {}
                channel.youtube_channel_id = item.get("id") or channel.youtube_channel_id
                channel.youtube_handle = (
                    snippet.get("customUrl") or snippet.get("title") or channel.youtube_handle
                )
                channel.oauth_connected = True

                subs = int(stats.get("subscriberCount") or 0)
                total_views = int(stats.get("viewCount") or 0)
                video_count = int(stats.get("videoCount") or live_count_db)

                watch_hours = 0.0
                try:
                    analytics = build("youtubeAnalytics", "v2", credentials=creds)
                    end_d = datetime.now(UTC).date()
                    start_d = end_d - timedelta(days=365)
                    a_resp = (
                        analytics.reports()
                        .query(
                            ids="channel==MINE",
                            startDate=start_d.isoformat(),
                            endDate=end_d.isoformat(),
                            metrics="estimatedMinutesWatched",
                        )
                        .execute()
                    )
                    rows = a_resp.get("rows") or []
                    if rows and rows[0]:
                        watch_hours = round(float(rows[0][0]) / 60.0, 2)
                except Exception as exc:
                    logger.debug("YouTube Analytics watch_hours fallback: %s", exc)

                snap = ChannelMetricSnapshot(
                    channel_id=channel.id,
                    subscribers=subs,
                    total_views=total_views,
                    long_views=int(total_views * 0.4),
                    shorts_views=int(total_views * 0.6),
                    watch_hours_365d=watch_hours,
                    shorts_views_90d=int(total_views * 0.6),
                    live_video_count=max(video_count, live_count_db),
                    scheduled_video_count=sched_count_db,
                    estimated_rpm_usd=default_rpm,
                    source="youtube_api",
                    synced_at=datetime.utcnow(),
                )
                session.add(snap)
                session.commit()
                session.refresh(snap)
                return snap
        except Exception as exc:
            logger.warning("Sync YouTube metrics kênh %s lỗi, dùng fallback: %s", channel.id, exc)

    latest = session.scalar(
        select(ChannelMetricSnapshot)
        .where(ChannelMetricSnapshot.channel_id == channel.id)
        .order_by(ChannelMetricSnapshot.synced_at.desc(), ChannelMetricSnapshot.id.desc())
        .limit(1)
    )
    snap = ChannelMetricSnapshot(
        channel_id=channel.id,
        subscribers=latest.subscribers if latest else 0,
        total_views=latest.total_views if latest else 0,
        long_views=latest.long_views if latest else 0,
        shorts_views=latest.shorts_views if latest else 0,
        watch_hours_365d=latest.watch_hours_365d if latest else 0.0,
        shorts_views_90d=latest.shorts_views_90d if latest else 0,
        live_video_count=max(latest.live_video_count if latest else 0, live_count_db),
        scheduled_video_count=sched_count_db,
        estimated_rpm_usd=latest.estimated_rpm_usd
        if latest and latest.estimated_rpm_usd
        else default_rpm,
        source="simulated",
        synced_at=datetime.utcnow(),
    )
    session.add(snap)
    session.commit()
    session.refresh(snap)
    return snap


def sync_channel_comments(
    channel: Channel,
    session: Session,
    max_results: int = 20,
) -> list[ChannelComment]:
    """Fetch latest YouTube comments for a connected channel and store new ones."""
    creds = _load_credentials(channel.id)
    if creds is None:
        return []

    yt_channel_id = channel.youtube_channel_id
    try:
        youtube = build("youtube", "v3", credentials=creds)
        if not yt_channel_id:
            ch_resp = youtube.channels().list(part="id", mine=True).execute()
            items = ch_resp.get("items") or []
            if items:
                yt_channel_id = items[0].get("id")
                channel.youtube_channel_id = yt_channel_id
        if not yt_channel_id:
            return []

        resp = (
            youtube.commentThreads()
            .list(
                part="snippet",
                allThreadsRelatedToChannelId=yt_channel_id,
                maxResults=min(max(1, max_results), 50),
                order="time",
            )
            .execute()
        )
        added: list[ChannelComment] = []
        for thread in resp.get("items") or []:
            top = (thread.get("snippet") or {}).get("topLevelComment") or {}
            cid = str(top.get("id") or thread.get("id") or "").strip()
            if not cid:
                continue
            existing = session.scalar(
                select(ChannelComment).where(ChannelComment.remote_comment_id == cid)
            )
            if existing is not None:
                continue
            csnip = top.get("snippet") or {}
            pub_raw = csnip.get("publishedAt")
            pub_dt: datetime | None = None
            if isinstance(pub_raw, str) and pub_raw:
                try:
                    pub_dt = datetime.fromisoformat(pub_raw.replace("Z", "+00:00")).replace(
                        tzinfo=None
                    )
                except ValueError:
                    pub_dt = None
            comment = ChannelComment(
                channel_id=channel.id,
                remote_video_id=str(csnip.get("videoId") or ""),
                video_title=str(csnip.get("videoId") or ""),
                remote_comment_id=cid,
                author_name=str(csnip.get("authorDisplayName") or "YouTube Viewer")[:160],
                text=str(csnip.get("textDisplay") or csnip.get("textOriginal") or ""),
                published_at=pub_dt,
                reply_status="new",
            )
            session.add(comment)
            added.append(comment)

        if added:
            session.commit()
            for item in added:
                session.refresh(item)
        return added
    except Exception as exc:
        logger.warning("Đồng bộ bình luận YouTube kênh %s thất bại: %s", channel.id, exc)
        return []


def reply_to_comment(
    channel: Channel,
    comment: ChannelComment,
    reply_text: str,
) -> dict[str, Any]:
    """Post a reply to a YouTube comment if OAuth is connected, else record local reply."""
    creds = _load_credentials(channel.id)
    if creds is None:
        return {
            "sent": True,
            "remote": False,
            "simulated": True,
            "detail": "Đã lưu phản hồi cục bộ (kênh chưa kết nối YouTube OAuth)",
        }

    try:
        youtube = build("youtube", "v3", credentials=creds)
        resp = (
            youtube.comments()
            .insert(
                part="snippet",
                body={
                    "snippet": {
                        "parentId": comment.remote_comment_id,
                        "textOriginal": reply_text,
                    }
                },
            )
            .execute()
        )
        return {
            "sent": True,
            "remote": True,
            "simulated": False,
            "remote_reply_id": resp.get("id"),
            "detail": "Đã đăng phản hồi lên YouTube",
        }
    except Exception as exc:
        logger.warning("Gửi trả lời bình luận YouTube thất bại: %s", exc)
        return {
            "sent": False,
            "remote": False,
            "simulated": False,
            "detail": str(exc),
        }
