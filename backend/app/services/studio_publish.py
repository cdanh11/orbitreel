"""Social metadata & YouTube scheduling/publish helpers extracted from studio.py."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.base import SceneDraft
from app.models import Channel, EditorialAudit, Output, ProductionProject, PublishRecord
from app.publishers.youtube import (
    _compute_file_sha256,
    is_channel_connected,
    upload_scheduled_video,
)
from app.services.commerce import build_monetization_block
from app.services.mcn import compute_next_golden_slot


class FallbackContentPublishError(Exception):
    """Raised when attempting to publish an offline-fallback storyboard."""


class DuplicatePublishError(Exception):
    """Raised when an output or content_sha256 is already active/published on a channel."""

    def __init__(
        self,
        existing: PublishRecord,
        message: str | None = None,
        *,
        needs_reconcile: bool = False,
    ) -> None:
        self.existing = existing
        self.needs_reconcile = needs_reconcile
        detail = message or (
            "Video đang chờ đối soát sau lỗi upload trước đó; không tự động upload lại"
            if needs_reconcile
            else "Video này đã được xuất bản hoặc lên lịch trên kênh này"
        )
        super().__init__(detail)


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


def _assert_project_publishable(
    session: Session,
    project: ProductionProject,
    resolved_sha256: str | None,
) -> None:
    """Fail-closed publish gate: require valid passed/human_approved audit matching hash."""
    is_fallback = bool(
        (getattr(project, "brief_json", None) or {}).get("is_fallback")
        or (getattr(project, "social_package", None) or {}).get("is_fallback")
        or (getattr(project, "script_json", None) or {}).get("is_fallback")
    )
    if is_fallback:
        raise FallbackContentPublishError(
            "Nội dung từ kịch bản fallback (AI offline) không được phép xuất bản"
        )

    allowed_decisions = {"passed", "human_approved"}
    qa_decision = str((getattr(project, "qa_report", None) or {}).get("editorial_decision") or "")
    if qa_decision and qa_decision not in allowed_decisions:
        raise FallbackContentPublishError(
            f"Dự án đang ở trạng thái kiểm duyệt '{qa_decision}', không được phép xuất bản"
        )

    latest_audit = session.scalar(
        select(EditorialAudit)
        .where(EditorialAudit.project_id == project.id)
        .order_by(EditorialAudit.id.desc())
        .limit(1)
    )
    if latest_audit is None:
        raise FallbackContentPublishError(
            "Dự án chưa có EditorialAudit hợp lệ, không được phép xuất bản"
        )

    decision = str(latest_audit.decision or "")
    if decision not in allowed_decisions:
        raise FallbackContentPublishError(
            f"EditorialAudit mới nhất có quyết định '{decision}', "
            "không được phép xuất bản"
        )

    if decision == "human_approved":
        audit_sha = (getattr(latest_audit, "content_sha256", None) or "").strip()
        if not resolved_sha256 or not audit_sha or audit_sha != resolved_sha256:
            raise FallbackContentPublishError(
                "Quyết định human_approved không khớp content_sha256 của output hiện tại"
            )

    proj_lang = (getattr(project, "language", None) or "").strip().lower()
    brief = getattr(project, "brief_json", None) or {}
    if proj_lang.startswith("ja") and "ja_reviewed" in brief and not bool(brief.get("ja_reviewed")):
        raise FallbackContentPublishError(
            "Nội dung tiếng Nhật cần ja_reviewed=true (đã kiểm tiếng Nhật) trước khi xuất bản"
        )


def verify_output_file_sha256(output: Output) -> str:
    """Compute SHA-256 from real file on disk; fail-closed if missing or mismatched."""
    raw_path = str(getattr(output, "path", "") or "").strip()
    video_path = Path(raw_path) if raw_path else Path("")
    if not raw_path or not video_path.is_file():
        raise FallbackContentPublishError(
            f"Thiếu file video thành phẩm trên đĩa: {raw_path or '<empty>'}"
        )
    actual_sha = _compute_file_sha256(video_path)
    stored_sha = (getattr(output, "content_sha256", None) or "").strip()
    if stored_sha and stored_sha != actual_sha:
        raise FallbackContentPublishError(
            "File video trên đĩa khác với output.content_sha256 đã lưu; từ chối thao tác"
        )
    return actual_sha


def publish_project_output_idempotent(
    session: Session,
    *,
    project: ProductionProject,
    channel: Channel,
    output: Output,
    title: str,
    description: str,
    tags: list[str],
    scheduled_dt: datetime | None,
    thumbnail_path: str | Path | None = None,
    dry_run: bool = False,
) -> PublishRecord:
    """Persist PublishRecord BEFORE YouTube insert and enforce content_sha256 idempotency."""
    resolved_sha256 = verify_output_file_sha256(output)

    _assert_project_publishable(session, project, resolved_sha256)

    resolved_synthetic = bool(
        getattr(project, "contains_synthetic_media", False)
        or getattr(output, "contains_synthetic_media", False)
    )

    blocked_statuses = (
        ("scheduled", "published", "simulated")
        if dry_run
        else ("uploading", "needs_reconcile", "scheduled", "published")
    )
    existing_by_output = session.scalar(
        select(PublishRecord)
        .where(
            PublishRecord.channel_id == channel.id,
            PublishRecord.output_id == output.id,
            PublishRecord.platform == "youtube",
            PublishRecord.status.in_(blocked_statuses),
        )
        .limit(1)
    )
    if existing_by_output is not None:
        raise DuplicatePublishError(
            existing_by_output,
            needs_reconcile=existing_by_output.status in ("uploading", "needs_reconcile"),
        )

    if not dry_run and resolved_sha256:
        existing_by_hash = session.scalar(
            select(PublishRecord)
            .where(
                PublishRecord.channel_id == channel.id,
                PublishRecord.platform == "youtube",
                PublishRecord.content_sha256 == resolved_sha256,
                PublishRecord.status.in_(
                    ("uploading", "needs_reconcile", "scheduled", "published")
                ),
            )
            .limit(1)
        )
        if existing_by_hash is not None:
            raise DuplicatePublishError(
                existing_by_hash,
                needs_reconcile=existing_by_hash.status in ("uploading", "needs_reconcile"),
            )

    if dry_run:
        pub_res = upload_scheduled_video(
            channel=channel,
            output=output,
            title=title,
            description=description,
            tags=tags,
            scheduled_publish_at=scheduled_dt,
            thumbnail_path=thumbnail_path,
            dry_run=True,
            contains_synthetic_media=resolved_synthetic,
            content_sha256=resolved_sha256,
            session=session,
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
            status="simulated" if pub_res.success else "failed",
            error=pub_res.error,
            content_sha256=resolved_sha256,
            contains_synthetic_media=resolved_synthetic,
        )
        session.add(rec)
        session.commit()
        session.refresh(rec)
        return rec

    rec = PublishRecord(
        project_id=project.id,
        output_id=output.id,
        channel_id=channel.id,
        platform="youtube",
        title=title[:300],
        visibility="scheduled",
        scheduled_publish_at=scheduled_dt,
        status="uploading",
        content_sha256=resolved_sha256,
        contains_synthetic_media=resolved_synthetic,
    )
    session.add(rec)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        conflict = None
        if resolved_sha256:
            conflict = session.scalar(
                select(PublishRecord)
                .where(
                    PublishRecord.channel_id == channel.id,
                    PublishRecord.platform == "youtube",
                    PublishRecord.content_sha256 == resolved_sha256,
                    PublishRecord.status.notin_(("failed", "simulated")),
                )
                .limit(1)
            )
        if conflict is not None:
            raise DuplicatePublishError(
                conflict,
                needs_reconcile=conflict.status in ("uploading", "needs_reconcile"),
            ) from exc
        raise

    session.refresh(rec)

    try:
        pub_res = upload_scheduled_video(
            channel=channel,
            output=output,
            title=title,
            description=description,
            tags=tags,
            scheduled_publish_at=scheduled_dt,
            thumbnail_path=thumbnail_path,
            dry_run=False,
            contains_synthetic_media=resolved_synthetic,
            content_sha256=resolved_sha256,
            session=session,
            exclude_record_id=rec.id,
        )
    except Exception as exc:
        rec.status = "needs_reconcile"
        rec.error = str(exc)
        session.commit()
        session.refresh(rec)
        return rec

    raw_info = pub_res.raw if isinstance(pub_res.raw, dict) else {}
    if pub_res.success:
        rec.status = "scheduled"
        rec.remote_video_id = pub_res.post_id
        rec.remote_url = pub_res.post_url
        rec.upload_session_uri = raw_info.get("upload_session_uri")
        rec.error = None
    elif raw_info.get("pre_upload_error"):
        rec.status = "failed"
        rec.error = pub_res.error
    else:
        rec.status = "needs_reconcile"
        rec.upload_session_uri = raw_info.get("upload_session_uri") or rec.upload_session_uri
        rec.error = pub_res.error

    session.commit()
    session.refresh(rec)

    if rec.status in ("scheduled", "published") and not dry_run:
        from app.services.research_brain import record_creative_fingerprint

        record_creative_fingerprint(
            session,
            channel_id=channel.id,
            project_id=project.id,
            output_id=output.id,
            title=title,
            pillar=getattr(project, "pillar", "general") or "general",
            seed=getattr(output, "seed", None),
            content_sha256=resolved_sha256,
        )

    return rec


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
    return publish_project_output_idempotent(
        session=session,
        project=project,
        channel=channel,
        output=output,
        title=yt_title,
        description=yt_desc,
        tags=yt_tags,
        scheduled_dt=scheduled_dt,
        thumbnail_path=thumbnail_path,
        dry_run=not is_channel_connected(channel.id),
    )
