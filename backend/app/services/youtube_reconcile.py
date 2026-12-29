"""Read-only YouTube channel uploads reconciliation into PublishRecord."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from googleapiclient.discovery import build
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Channel, PublishRecord
from app.publishers.youtube import _load_credentials

logger = logging.getLogger(__name__)


def _parse_yt_datetime(raw: str | None) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        return None


def reconcile_channel_uploads(
    channel: Channel,
    session: Session,
    max_results: int = 50,
) -> dict[str, Any]:
    """Read-only sync of a channel's real YouTube uploads into PublishRecord (idempotent)."""
    creds = _load_credentials(channel.id)
    if creds is None:
        return {
            "channel_id": channel.id,
            "skipped": True,
            "reason": "not_connected",
            "total_fetched": 0,
            "created": 0,
            "updated": 0,
        }

    youtube = build("youtube", "v3", credentials=creds)
    ch_resp = youtube.channels().list(part="contentDetails,snippet", mine=True).execute()
    items = ch_resp.get("items") or []
    if not items and channel.youtube_channel_id:
        ch_resp = (
            youtube.channels()
            .list(part="contentDetails,snippet", id=channel.youtube_channel_id)
            .execute()
        )
        items = ch_resp.get("items") or []

    if not items:
        return {
            "channel_id": channel.id,
            "skipped": True,
            "reason": "channel_not_found",
            "total_fetched": 0,
            "created": 0,
            "updated": 0,
        }

    ch_item = items[0]
    uploads_playlist_id = (
        ((ch_item.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
    )
    if not uploads_playlist_id:
        return {
            "channel_id": channel.id,
            "skipped": True,
            "reason": "no_uploads_playlist",
            "total_fetched": 0,
            "created": 0,
            "updated": 0,
        }

    target_limit = max(1, int(max_results))
    video_ids: list[str] = []
    page_token: str | None = None
    while len(video_ids) < target_limit:
        batch_size = min(50, target_limit - len(video_ids))
        pl_resp = (
            youtube.playlistItems()
            .list(
                part="snippet,contentDetails",
                playlistId=uploads_playlist_id,
                maxResults=batch_size,
                pageToken=page_token,
            )
            .execute()
        )
        for pl_item in pl_resp.get("items") or []:
            vid = (
                (pl_item.get("contentDetails") or {}).get("videoId")
                or ((pl_item.get("snippet") or {}).get("resourceId") or {}).get("videoId")
            )
            if vid and vid not in video_ids:
                video_ids.append(str(vid))
        page_token = pl_resp.get("nextPageToken")
        if not page_token:
            break

    videos: list[dict[str, Any]] = []
    for idx in range(0, len(video_ids), 50):
        chunk = video_ids[idx : idx + 50]
        v_resp = (
            youtube.videos()
            .list(part="snippet,status", id=",".join(chunk))
            .execute()
        )
        videos.extend(v_resp.get("items") or [])

    created = 0
    updated = 0
    for v_item in videos:
        vid = str(v_item.get("id") or "").strip()
        if not vid:
            continue
        snippet = v_item.get("snippet") or {}
        status_obj = v_item.get("status") or {}

        title = str(snippet.get("title") or vid)[:300]
        privacy = str(status_obj.get("privacyStatus") or "private").lower()
        sched_dt = _parse_yt_datetime(status_obj.get("publishAt"))
        pub_dt = _parse_yt_datetime(snippet.get("publishedAt"))

        if privacy == "public":
            rec_status = "published"
            visibility = "public"
        elif sched_dt is not None:
            rec_status = "scheduled"
            visibility = "scheduled"
        else:
            rec_status = "published" if privacy == "unlisted" else "scheduled"
            visibility = privacy

        remote_url = f"https://www.youtube.com/watch?v={vid}"
        existing = session.scalar(
            select(PublishRecord).where(
                PublishRecord.channel_id == channel.id,
                PublishRecord.platform == "youtube",
                PublishRecord.remote_video_id == vid,
            )
        )
        if existing is not None:
            changed = False
            for field, val in (
                ("title", title),
                ("remote_url", remote_url),
                ("status", rec_status),
                ("visibility", visibility),
                ("scheduled_publish_at", sched_dt),
                ("published_at", pub_dt),
            ):
                if getattr(existing, field) != val:
                    setattr(existing, field, val)
                    changed = True
            if changed:
                updated += 1
        else:
            rec = PublishRecord(
                channel_id=channel.id,
                platform="youtube",
                remote_video_id=vid,
                remote_url=remote_url,
                title=title,
                visibility=visibility,
                scheduled_publish_at=sched_dt,
                published_at=pub_dt,
                status=rec_status,
            )
            session.add(rec)
            created += 1

    if created or updated:
        session.commit()

    return {
        "channel_id": channel.id,
        "uploads_playlist_id": uploads_playlist_id,
        "total_fetched": len(videos),
        "created": created,
        "updated": updated,
    }
