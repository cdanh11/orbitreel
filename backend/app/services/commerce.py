"""Affiliate/Dropship offer monetization builder and multi-platform export bundler."""

from __future__ import annotations

import logging
import zipfile
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Channel, MonetizationOffer, Output, ProductionProject

logger = logging.getLogger(__name__)


def default_disclosure_for_region(region: str, language: str = "vi") -> str:
    """Return standard affiliate/PR legal disclosure text for US, JP, or VN."""
    reg = (region or "").strip().upper()
    lang = (language or "").strip().lower()
    if reg == "US" or lang.startswith("en"):
        return "Disclosure: As an affiliate partner, I may earn from qualifying purchases."
    if reg == "JP" or lang.startswith("ja"):
        return "【PR】本動画にはアフィリエイト・プロモーションリンクが含まれます。"
    return "Lưu ý: Mô tả có chứa liên kết tiếp thị liên kết (Affiliate)."


def build_tracked_offer_url(slug: str) -> str:
    base = str(getattr(get_settings(), "public_base_url", "http://127.0.0.1:8000") or "").rstrip(
        "/"
    )
    return f"{base}/r/{slug}"


def build_monetization_block(session: Session, channel: Channel) -> dict[str, Any]:
    """Build tracked affiliate/dropship CTA footer and pinned comment for a channel."""
    mode = (channel.monetization_mode or "adsense_ypp").strip().lower()
    if mode not in ("affiliate_cta", "dropship_cta"):
        return {
            "description_footer": "",
            "pinned_comment": "",
            "offers_used": [],
        }

    region = (channel.market_region or "VN").strip().upper()
    stmt = (
        select(MonetizationOffer)
        .where(
            MonetizationOffer.active.is_(True),
            or_(
                MonetizationOffer.channel_id == channel.id,
                (
                    MonetizationOffer.channel_id.is_(None)
                    & MonetizationOffer.market_region.in_((region, "ALL"))
                ),
            ),
        )
        .order_by(MonetizationOffer.channel_id.desc(), MonetizationOffer.id.desc())
        .limit(3)
    )
    offers = session.scalars(stmt).all()

    lines: list[str] = []
    offers_used: list[dict[str, Any]] = []
    disclosure = ""

    for offer in offers:
        tracked = build_tracked_offer_url(offer.slug)
        cta_label = (offer.cta_text or offer.name).strip()
        lines.append(f"{cta_label}: {tracked}")
        if not disclosure and (offer.disclosure_text or "").strip():
            disclosure = offer.disclosure_text.strip()
        offers_used.append(
            {
                "id": offer.id,
                "name": offer.name,
                "slug": offer.slug,
                "network": offer.network,
                "tracked_url": tracked,
            }
        )

    cfg = channel.monetization_config or {}
    cfg_text = str(cfg.get("cta_text") or "").strip()
    cfg_url = str(cfg.get("cta_url") or "").strip()
    if not lines and (cfg_text or cfg_url):
        lines.append(f"{cfg_text}: {cfg_url}".strip(": "))

    if not lines:
        return {
            "description_footer": "",
            "pinned_comment": "",
            "offers_used": [],
        }

    if not disclosure:
        disclosure = default_disclosure_for_region(region, channel.language)

    footer = "\n".join(lines) + f"\n{disclosure}"
    pinned_comment = f"{lines[0]}\n{disclosure}"

    return {
        "description_footer": footer,
        "pinned_comment": pinned_comment,
        "offers_used": offers_used,
    }


def _format_captions_txt(project: ProductionProject) -> str:
    pkg = project.social_package or {}
    lines: list[str] = [
        f"OrbitReel Export Bundle - Project #{project.id}: {project.title}",
        "=" * 64,
        "",
    ]

    for platform, label in (
        ("tiktok", "TIKTOK"),
        ("youtube", "YOUTUBE"),
        ("facebook", "FACEBOOK REELS"),
        ("instagram", "INSTAGRAM REELS"),
        ("x", "X (TWITTER)"),
    ):
        meta = pkg.get(platform)
        if not isinstance(meta, dict):
            continue
        title = str(meta.get("title") or "").strip()
        caption = str(meta.get("caption") or "").strip()
        cta = str(meta.get("cta") or "").strip()
        thumb_text = str(meta.get("thumbnail_text") or "").strip()
        tags = " ".join(
            tag if str(tag).startswith("#") else f"#{tag}"
            for tag in (meta.get("hashtags") or [])
            if str(tag).strip()
        )
        lines.extend(
            [
                f"[{label}]",
                f"Title: {title}",
                f"Thumbnail Text: {thumb_text}",
                f"Caption:\n{caption}",
                f"CTA: {cta}",
                f"Hashtags: {tags}",
                "-" * 48,
                "",
            ]
        )

    pinned = str(pkg.get("pinned_comment") or "").strip()
    if pinned:
        lines.extend(["[PINNED COMMENT]", pinned, ""])

    return "\n".join(lines)


def create_project_export_bundle(
    project: ProductionProject,
    output: Output | None,
) -> Path:
    """Create a ZIP bundle with MP4, JPG thumbnail, and 5-platform captions text file."""
    settings = get_settings()
    base_dir = Path(getattr(settings, "project_assets_dir", settings.cache_dir / "projects"))
    proj_dir = base_dir / str(project.id)
    proj_dir.mkdir(parents=True, exist_ok=True)
    zip_path = proj_dir / f"export_p{project.id}.zip"

    captions_txt = _format_captions_txt(project)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if output and output.path:
            mp4 = Path(output.path)
            if mp4.is_file():
                zf.write(mp4, arcname=mp4.name)
        if output and output.thumbnail_path:
            jpg = Path(output.thumbnail_path)
            if jpg.is_file():
                zf.write(jpg, arcname=jpg.name)
        zf.writestr("captions_5_platforms.txt", captions_txt.encode("utf-8"))

    return zip_path
