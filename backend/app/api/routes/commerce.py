"""API routes for commerce offers, /r/{slug} tracking, bundle export, thumbnails & maintenance."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.projects import _path_to_media_url
from app.api.schemas import slugify
from app.core.config import get_settings
from app.core.db import get_session
from app.models import (
    Channel,
    MonetizationOffer,
    OfferClickLog,
    Output,
    ProductionProject,
)
from app.publishers import list_publisher_status
from app.render.thumbnail import generate_ctr_thumbnail
from app.services.commerce import (
    build_tracked_offer_url,
    create_project_export_bundle,
    default_disclosure_for_region,
)
from app.services.maintenance import get_maintenance_status, run_daily_maintenance

router = APIRouter(prefix="/commerce", tags=["commerce"])
redirect_router = APIRouter(tags=["redirect"])

logger = logging.getLogger(__name__)

_VALID_NETWORKS = {"amazon", "shopee", "tiktok_shop", "dropship", "saas", "custom"}


class OfferCreate(BaseModel):
    channel_id: int | None = None
    name: str = Field(min_length=1, max_length=160)
    network: str = "amazon"
    slug: str = ""
    destination_url: str = Field(min_length=4, max_length=1000)
    cta_text: str = ""
    disclosure_text: str = ""
    market_region: str = "ALL"
    active: bool = True


class OfferUpdate(BaseModel):
    channel_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=160)
    network: str | None = None
    slug: str | None = None
    destination_url: str | None = Field(default=None, min_length=4, max_length=1000)
    cta_text: str | None = None
    disclosure_text: str | None = None
    market_region: str | None = None
    active: bool | None = None


class OfferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int | None
    channel_name: str | None = None
    name: str
    network: str
    slug: str
    destination_url: str
    cta_text: str
    disclosure_text: str
    market_region: str
    active: bool
    click_count: int
    last_clicked_at: datetime | None
    tracked_url: str = ""
    created_at: datetime
    updated_at: datetime


class RegenerateThumbnailRequest(BaseModel):
    headline: str | None = None
    badge_text: str | None = None


def _to_offer_out(offer: MonetizationOffer, session: Session) -> OfferOut:
    out = OfferOut.model_validate(offer)
    if offer.channel_id:
        ch = session.get(Channel, offer.channel_id)
        out.channel_name = ch.name if ch else None
    out.tracked_url = build_tracked_offer_url(offer.slug)
    return out


def _validate_url(url: str) -> str:
    cleaned = (url or "").strip()
    if not cleaned.startswith(("http://", "https://")):
        raise HTTPException(
            status_code=422, detail="destination_url phải bắt đầu bằng http:// hoặc https://"
        )
    return cleaned


@router.get("/offers", response_model=list[OfferOut])
def list_offers(
    channel_id: int | None = Query(None),
    active: bool | None = Query(None),
    session: Session = Depends(get_session),
) -> list[OfferOut]:
    stmt = select(MonetizationOffer).order_by(MonetizationOffer.id.desc())
    if channel_id is not None:
        stmt = stmt.where(MonetizationOffer.channel_id == channel_id)
    if active is not None:
        stmt = stmt.where(MonetizationOffer.active.is_(active))
    rows = session.scalars(stmt).all()
    return [_to_offer_out(row, session) for row in rows]


@router.post("/offers", response_model=OfferOut, status_code=201)
def create_offer(payload: OfferCreate, session: Session = Depends(get_session)) -> OfferOut:
    if payload.network not in _VALID_NETWORKS:
        raise HTTPException(status_code=422, detail=f"Network không hợp lệ: {payload.network}")
    dest_url = _validate_url(payload.destination_url)

    channel: Channel | None = None
    if payload.channel_id is not None:
        channel = session.get(Channel, payload.channel_id)
        if channel is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    raw_slug = payload.slug.strip() or slugify(payload.name)
    base_slug = slugify(raw_slug)[:68]
    candidate_slug = base_slug
    if session.scalar(select(MonetizationOffer).where(MonetizationOffer.slug == candidate_slug)):
        candidate_slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"

    region = (
        (payload.market_region or (channel.market_region if channel else "ALL")).strip().upper()
    )
    lang = (
        channel.language
        if channel
        else ("en" if region == "US" else ("ja" if region == "JP" else "vi"))
    )
    disclosure = (payload.disclosure_text or "").strip() or default_disclosure_for_region(
        region, lang
    )

    offer = MonetizationOffer(
        channel_id=payload.channel_id,
        name=payload.name.strip()[:160],
        network=payload.network,
        slug=candidate_slug,
        destination_url=dest_url,
        cta_text=payload.cta_text.strip()[:300],
        disclosure_text=disclosure[:300],
        market_region=region[:16],
        active=payload.active,
    )
    session.add(offer)
    session.commit()
    session.refresh(offer)
    return _to_offer_out(offer, session)


@router.patch("/offers/{offer_id}", response_model=OfferOut)
def update_offer(
    offer_id: int,
    payload: OfferUpdate,
    session: Session = Depends(get_session),
) -> OfferOut:
    offer = session.get(MonetizationOffer, offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy offer")

    data = payload.model_dump(exclude_unset=True)
    if "network" in data and data["network"] not in _VALID_NETWORKS:
        raise HTTPException(status_code=422, detail=f"Network không hợp lệ: {data['network']}")
    if "destination_url" in data:
        data["destination_url"] = _validate_url(data["destination_url"])
    if "channel_id" in data and data["channel_id"] is not None:
        if session.get(Channel, data["channel_id"]) is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy kênh")
    if "slug" in data and data["slug"]:
        new_slug = slugify(data["slug"])[:80]
        dup = session.scalar(
            select(MonetizationOffer).where(
                MonetizationOffer.slug == new_slug,
                MonetizationOffer.id != offer.id,
            )
        )
        if dup is not None:
            raise HTTPException(status_code=422, detail=f"Slug '{new_slug}' đã tồn tại")
        data["slug"] = new_slug

    for key, val in data.items():
        setattr(offer, key, val)

    session.commit()
    session.refresh(offer)
    return _to_offer_out(offer, session)


@router.delete("/offers/{offer_id}", status_code=204)
def delete_offer(offer_id: int, session: Session = Depends(get_session)) -> None:
    offer = session.get(MonetizationOffer, offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy offer")
    session.delete(offer)
    session.commit()


@router.get("/publishers")
def list_publishers() -> list[dict[str, Any]]:
    raw = list_publisher_status()
    return [
        {
            "platform": platform,
            "registered": bool(info.get("registered")),
            "configured": bool(info.get("authenticated")),
            "authenticated": bool(info.get("authenticated")),
            "connected": bool(info.get("authenticated")),
            "detail": str(info.get("detail") or ""),
        }
        for platform, info in raw.items()
    ]


@router.post("/projects/{project_id}/export-bundle")
def export_project_bundle(project_id: int, session: Session = Depends(get_session)) -> FileResponse:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    output = session.get(Output, project.output_id) if project.output_id else None
    zip_path = create_project_export_bundle(project, output)
    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        filename=f"orbitreel_project_{project.id}.zip",
    )


@router.post("/projects/{project_id}/regenerate-thumbnail")
def regenerate_project_thumbnail(
    project_id: int,
    payload: RegenerateThumbnailRequest | None = None,
    session: Session = Depends(get_session),
) -> dict[str, str]:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")

    channel = session.get(Channel, project.channel_id)
    output = session.get(Output, project.output_id) if project.output_id else None
    settings = get_settings()

    source_path: Path | None = None
    if output and output.path and Path(output.path).is_file():
        source_path = Path(output.path)
    elif output and output.thumbnail_path and Path(output.thumbnail_path).is_file():
        source_path = Path(output.thumbnail_path)
    elif project.input_assets:
        for asset in project.input_assets:
            cand = Path(str(asset))
            if cand.is_file():
                source_path = cand
                break

    if source_path is None:
        raise HTTPException(
            status_code=422, detail="Dự án chưa có video hoặc ảnh nguồn để tạo thumbnail"
        )

    if output and output.thumbnail_path:
        out_thumb = Path(output.thumbnail_path)
    elif output and output.path:
        out_thumb = Path(output.path).with_suffix(".jpg")
    else:
        base_dir = Path(getattr(settings, "project_assets_dir", settings.cache_dir / "projects"))
        out_thumb = base_dir / str(project.id) / "thumb_ctr.jpg"

    req = payload or RegenerateThumbnailRequest()
    yt_meta = (project.social_package or {}).get("youtube") or {}
    headline = (
        (req.headline or "").strip()
        or str(yt_meta.get("thumbnail_text") or "").strip()
        or project.title
        or "OrbitReel"
    )[:48]
    badge_text = (
        req.badge_text.strip()
        if req.badge_text is not None
        else (channel.market_region if channel else "")
    ) or ""
    accent = (channel.accent_color if channel else "#f59e0b") or "#f59e0b"

    generated = generate_ctr_thumbnail(
        source_path,
        out_thumb,
        headline,
        aspect_ratio=project.aspect_ratio or "9:16",
        language=project.language or "vi",
        accent_color=accent,
        badge_text=badge_text,
    )

    if output is not None and output.thumbnail_path != str(generated):
        output.thumbnail_path = str(generated)
        session.commit()

    thumb_url = _path_to_media_url(str(generated)) or ""
    return {"thumbnail_url": thumb_url, "path": str(generated)}


@router.get("/maintenance/status")
def maintenance_status() -> dict[str, Any]:
    return get_maintenance_status()


@router.post("/maintenance/run")
def maintenance_run() -> dict[str, Any]:
    return run_daily_maintenance()


@redirect_router.get("/r/{slug}")
def track_and_redirect_offer(
    slug: str,
    request: Request,
    session: Session = Depends(get_session),
) -> RedirectResponse:
    offer = session.scalar(select(MonetizationOffer).where(MonetizationOffer.slug == slug))
    if offer is None or not offer.active:
        raise HTTPException(status_code=404, detail="Offer không tồn tại hoặc đã tắt")

    offer.click_count = int(offer.click_count or 0) + 1
    offer.last_clicked_at = datetime.utcnow()
    session.add(
        OfferClickLog(
            offer_id=offer.id,
            referrer=str(request.headers.get("referer") or "")[:500],
            user_agent=str(request.headers.get("user-agent") or "")[:300],
            clicked_at=datetime.utcnow(),
        )
    )
    session.commit()
    return RedirectResponse(url=offer.destination_url, status_code=302)
