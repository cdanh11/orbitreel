"""API routes for multi-platform content packaging, browser queue, and commerce settings."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session
from app.models import Channel, MonetizationOffer, Output, PublishRecord
from app.publishers.social_adapters import stage_browser_queue_manifest
from app.services.commerce import (
    build_monetization_block,
    get_monetization_settings,
    set_monetization_auto_inject,
)
from app.services.content_packager import generate_multiplatform_package

router = APIRouter(prefix="/distribution", tags=["distribution"])

logger = logging.getLogger(__name__)

_TRACKED_PLATFORMS = ("youtube", "facebook", "instagram", "x")


def _normalize_platform_bucket(platform: str) -> str:
    p = (platform or "").strip().lower()
    if p.startswith("facebook"):
        return "facebook"
    if p.startswith("instagram"):
        return "instagram"
    if p.startswith("youtube"):
        return "youtube"
    if p == "x" or p.startswith("twitter"):
        return "x"
    return p


def _social_queue_dir() -> Path:
    queue_dir = Path(get_settings().data_dir) / "social_queue"
    queue_dir.mkdir(parents=True, exist_ok=True)
    return queue_dir


class PackageRequest(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content_kind: str = "asmr"
    script_or_summary: str = ""
    language: str = "en-US"
    include_commerce: bool | None = None
    channel_id: int | None = None
    project_id: int | None = None
    output_id: int | None = None
    video_path: str = ""
    stage_queue: bool = False
    platforms: list[str] | None = None
    scheduled_at: datetime | None = None


class MarkPublishedRequest(BaseModel):
    id: str = Field(min_length=1)
    remote_url: str | None = None
    screenshot_path: str | None = None
    publish_record_id: int | None = None


class CommerceSettingsPatch(BaseModel):
    monetization_auto_inject: bool


def _extract_meta_for_platform(pkg: dict[str, Any], platform: str, title: str) -> dict[str, Any]:
    if platform == "youtube":
        yt = pkg.get("youtube") or {}
        return {
            "title": yt.get("title") or title,
            "caption": yt.get("description") or "",
            "hashtags": yt.get("tags") or [],
        }
    if platform == "facebook_reels":
        fb = pkg.get("facebook_reels") or {}
        return {
            "title": title,
            "hook": fb.get("hook") or "",
            "caption": fb.get("caption") or "",
            "hashtags": fb.get("hashtags") or [],
        }
    if platform == "facebook_blog":
        blog = pkg.get("facebook_blog") or {}
        return {
            "title": blog.get("title") or title,
            "caption": blog.get("body") or "",
            "body": blog.get("body") or "",
            "hashtags": [],
        }
    if platform in ("instagram", "instagram_reels"):
        ig = pkg.get("instagram_reels") or {}
        return {
            "title": title,
            "caption": ig.get("caption") or "",
            "hashtags": ig.get("hashtags") or [],
        }
    if platform == "x":
        x_meta = pkg.get("x") or {}
        return {
            "title": title,
            "caption": x_meta.get("hook_tweet") or "",
            "hook_tweet": x_meta.get("hook_tweet") or "",
            "first_reply": x_meta.get("first_reply") or "",
            "hashtags": [],
        }
    return {"title": title, "caption": "", "hashtags": []}


@router.post("/package")
def create_distribution_package(
    body: PackageRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    settings_data = get_monetization_settings()
    include_commerce = (
        bool(body.include_commerce)
        if body.include_commerce is not None
        else bool(settings_data.get("monetization_auto_inject", False))
    )

    channel: Channel | None = None
    if body.channel_id is not None:
        channel = session.get(Channel, body.channel_id)
        if channel is None:
            raise HTTPException(status_code=404, detail="Channel not found")

    offer_block: dict[str, Any] | None = None
    if include_commerce and channel is not None:
        offer_block = build_monetization_block(session, channel)

    pkg = generate_multiplatform_package(
        title=body.title,
        content_kind=body.content_kind,
        script_or_summary=body.script_or_summary,
        language=body.language,
        include_commerce=include_commerce,
        offer_block=offer_block,
    )

    resolved_video_path = body.video_path
    if not resolved_video_path and body.output_id is not None:
        output_row = session.get(Output, body.output_id)
        if output_row is not None:
            resolved_video_path = output_row.path

    staged_manifests: list[dict[str, Any]] = []
    publish_record_ids: list[int] = []

    if body.stage_queue:
        target_platforms = body.platforms or pkg.get("recommended_platforms") or []
        output_obj = SimpleNamespace(id=body.output_id, path=resolved_video_path)
        item_status = "scheduled" if body.scheduled_at is not None else "queued"
        scheduled_iso = body.scheduled_at.isoformat() if body.scheduled_at is not None else None

        for plat in target_platforms:
            meta = _extract_meta_for_platform(pkg, plat, body.title)
            meta["content_kind"] = pkg.get("content_kind", body.content_kind)
            meta["scheduled_at"] = scheduled_iso

            extra: dict[str, Any] = {"status": item_status}
            if plat == "x":
                extra["clip_path"] = resolved_video_path
                extra["hook_tweet"] = meta.get("hook_tweet", "")
                extra["first_reply"] = meta.get("first_reply", "")

            rec_id: int | None = None
            if channel is not None:
                rec = PublishRecord(
                    project_id=body.project_id,
                    output_id=body.output_id,
                    channel_id=channel.id,
                    platform=_normalize_platform_bucket(plat),
                    title=str(meta.get("title") or body.title)[:300],
                    visibility="scheduled" if body.scheduled_at else "public",
                    scheduled_publish_at=body.scheduled_at,
                    status=item_status,
                )
                session.add(rec)
                session.flush()
                rec_id = rec.id
                publish_record_ids.append(rec.id)
                extra["publish_record_id"] = rec.id

            _mid, manifest_path, manifest = stage_browser_queue_manifest(
                platform=plat,
                output=output_obj,
                meta=meta,
                extra=extra,
            )
            manifest["manifest_path"] = str(manifest_path)
            if rec_id is not None:
                manifest["publish_record_id"] = rec_id
            staged_manifests.append(manifest)

        if channel is not None:
            session.commit()

    return {
        **pkg,
        "staged_manifests": staged_manifests,
        "publish_record_ids": publish_record_ids,
    }


@router.get("/queue")
def get_distribution_queue(session: Session = Depends(get_session)) -> dict[str, Any]:
    platform_counts: dict[str, dict[str, int]] = {
        p: {"queued": 0, "scheduled": 0, "published": 0} for p in _TRACKED_PLATFORMS
    }
    queue_items: list[dict[str, Any]] = []

    queue_dir = _social_queue_dir()
    for path in sorted(queue_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Skipping unreadable queue manifest %s: %s", path, exc)
            continue
        if not isinstance(data, dict):
            continue

        raw_platform = str(data.get("platform") or "")
        bucket = _normalize_platform_bucket(raw_platform)
        status = str(data.get("status") or "queued").strip().lower()
        if bucket in platform_counts and status in ("queued", "scheduled", "published"):
            platform_counts[bucket][status] += 1

        queue_items.append(
            {
                "id": str(data.get("id") or path.stem),
                "platform": raw_platform,
                "content_kind": str(data.get("content_kind") or ""),
                "title": str(data.get("title") or ""),
                "status": status,
                "scheduled_at": data.get("scheduled_at"),
                "video_path": str(data.get("video_path") or data.get("clip_path") or ""),
                "copy_preview": str(
                    data.get("copy_preview")
                    or data.get("hook_tweet")
                    or data.get("caption")
                    or data.get("title")
                    or ""
                )[:180],
                "remote_url": data.get("remote_url"),
                "created_at": str(data.get("created_at") or ""),
            }
        )

    total_offers = int(session.scalar(select(func.count(MonetizationOffer.id))) or 0)
    active_offers = int(
        session.scalar(
            select(func.count(MonetizationOffer.id)).where(MonetizationOffer.active.is_(True))
        )
        or 0
    )
    total_clicks = int(
        session.scalar(select(func.coalesce(func.sum(MonetizationOffer.click_count), 0))) or 0
    )

    monetization_settings = get_monetization_settings()

    return {
        "platform_counts": platform_counts,
        "queue_items": queue_items,
        "offers_summary": {
            "total_offers": total_offers,
            "active_offers": active_offers,
            "total_clicks": total_clicks,
        },
        "monetization_auto_inject": bool(
            monetization_settings.get("monetization_auto_inject", False)
        ),
    }


@router.post("/mark-published")
def mark_distribution_published(
    body: MarkPublishedRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    queue_dir = _social_queue_dir()
    matched_path: Path | None = None
    manifest_data: dict[str, Any] | None = None

    direct_path = queue_dir / f"{body.id}.json"
    if direct_path.is_file():
        matched_path = direct_path
        manifest_data = json.loads(direct_path.read_text(encoding="utf-8"))
    else:
        for path in queue_dir.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(data, dict) and str(data.get("id") or "") == body.id:
                matched_path = path
                manifest_data = data
                break

    now_utc = datetime.now(UTC)
    if matched_path is not None and manifest_data is not None:
        manifest_data["status"] = "published"
        manifest_data["remote_url"] = body.remote_url
        manifest_data["screenshot_path"] = body.screenshot_path
        manifest_data["published_at"] = now_utc.isoformat()
        matched_path.write_text(
            json.dumps(manifest_data, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    rec_id = body.publish_record_id or (
        manifest_data.get("publish_record_id") if isinstance(manifest_data, dict) else None
    )
    if rec_id is None and body.id.isdigit():
        rec_id = int(body.id)

    updated_record_id: int | None = None
    if rec_id is not None:
        rec = session.get(PublishRecord, int(rec_id))
        if rec is not None:
            rec.status = "published"
            if body.remote_url is not None:
                rec.remote_url = body.remote_url
            rec.published_at = now_utc.replace(tzinfo=None)
            session.commit()
            updated_record_id = rec.id

    if matched_path is None and updated_record_id is None:
        raise HTTPException(status_code=404, detail="Queue manifest or PublishRecord not found")

    return {
        "ok": True,
        "id": body.id,
        "status": "published",
        "remote_url": body.remote_url,
        "screenshot_path": body.screenshot_path,
        "publish_record_id": updated_record_id,
    }


@router.get("/commerce-settings")
def read_commerce_settings() -> dict[str, Any]:
    return get_monetization_settings()


@router.patch("/commerce-settings")
def update_commerce_settings(body: CommerceSettingsPatch) -> dict[str, Any]:
    return set_monetization_auto_inject(body.monetization_auto_inject)
