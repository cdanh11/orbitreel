"""Social metadata & YouTube scheduling/publish helpers extracted from studio.py."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.ai.base import SceneDraft
from app.models import Channel, Output, ProductionProject, PublishRecord
from app.publishers.youtube import is_channel_connected, upload_scheduled_video
from app.services.commerce import build_monetization_block
from app.services.mcn import compute_next_golden_slot


def _extract_caption_from_social(social_package: dict[str, Any]) -> tuple[str, list[str]]:
    for key in ("tiktok", "facebook", "instagram", "youtube", "x"):
        meta = social_package.get(key)
        if isinstance(meta, dict) and (meta.get("caption") or meta.get("title")):
            title = str(meta.get("title") or "").strip()
            caption = str(meta.get("caption") or "").strip()
            full_caption = (
                f"{title}\n\n{caption}".strip()
                if title and title not in caption
                else (caption or title)
            )
            tags = [str(t) for t in (meta.get("hashtags") or []) if str(t).strip()]
            return full_caption[:1000], tags
    return "", []


def _inject_chapter_timestamps(
    social_dict: dict[str, Any],
    scenes: list[SceneDraft],
    chapters: list[dict[str, Any]],
) -> dict[str, Any]:
    if not chapters or not scenes:
        return social_dict
    t_cursor = 0.0
    scene_starts: dict[int, float] = {}
    for idx, sc in enumerate(scenes):
        scene_starts[idx] = t_cursor
        overlap = 0.35 if idx < len(scenes) - 1 else 0.0
        t_cursor += max(1.0, float(sc.duration_s or 5.0) - overlap)

    lines: list[str] = []
    for ch in chapters:
        s_idx = int(ch.get("scene_index", 0) or 0)
        sec = max(0, int(round(scene_starts.get(s_idx, 0.0))))
        mm, ss = divmod(sec, 60)
        title = str(ch.get("title") or "").strip()
        if title:
            lines.append(f"{mm:02d}:{ss:02d} {title}")

    if not lines:
        return social_dict

    yt = dict(social_dict.get("youtube") or {})
    caption = str(yt.get("caption") or "").strip()
    chapter_block = "Chapters:\n" + "\n".join(lines)
    if "Chapters:" not in caption:
        yt["caption"] = f"{caption}\n\n{chapter_block}".strip()
        social_dict["youtube"] = yt
    return social_dict


def inject_monetization_into_social(
    session: Session,
    channel: Channel,
    social_package: dict[str, Any] | None,
) -> dict[str, Any]:
    """Attach channel monetization footer & pinned comment into a social_package dict."""
    pkg_copy = dict(social_package or {})
    mon_block = build_monetization_block(session, channel)
    if not (mon_block.get("description_footer") or mon_block.get("pinned_comment")):
        return pkg_copy

    footer = str(mon_block.get("description_footer") or "").strip()
    pinned = str(mon_block.get("pinned_comment") or "").strip()
    if footer:
        for plat in ("youtube", "tiktok", "facebook", "instagram", "x"):
            p_meta = pkg_copy.get(plat)
            if isinstance(p_meta, dict):
                p_dict = dict(p_meta)
                cur_cap = str(p_dict.get("caption") or "").strip()
                if footer not in cur_cap:
                    p_dict["caption"] = f"{cur_cap}\n\n{footer}".strip()
                pkg_copy[plat] = p_dict
    if pinned:
        pkg_copy["pinned_comment"] = pinned
    return pkg_copy


def schedule_youtube_publish_for_project(
    session: Session,
    project: ProductionProject,
    channel: Channel,
    output: Output,
    caption_text: str,
    hashtags: list[str],
    thumbnail_path: str | None,
    buffer_hours: int,
) -> PublishRecord:
    """Schedule an explicitly approved project's output to YouTube and record PublishRecord."""
    scheduled_dt = compute_next_golden_slot(
        channel.timezone,
        buffer_hours=buffer_hours,
    )
    yt_meta = (project.social_package or {}).get("youtube") or {}
    yt_title = str(yt_meta.get("title") or project.title or "OrbitReel Video")
    yt_desc = str(yt_meta.get("caption") or caption_text or "")
    yt_tags = list(yt_meta.get("hashtags") or hashtags or [])
    pub_res = upload_scheduled_video(
        channel=channel,
        output=output,
        title=yt_title,
        description=yt_desc,
        tags=yt_tags,
        scheduled_publish_at=scheduled_dt,
        thumbnail_path=thumbnail_path,
        dry_run=not is_channel_connected(channel.id),
    )
    record = PublishRecord(
        project_id=project.id,
        output_id=output.id,
        channel_id=channel.id,
        platform="youtube",
        remote_video_id=pub_res.post_id,
        remote_url=pub_res.post_url,
        title=yt_title[:300],
        visibility="scheduled",
        scheduled_publish_at=scheduled_dt,
        status="scheduled" if pub_res.success else "failed",
        error=pub_res.error,
    )
    session.add(record)
    return record
