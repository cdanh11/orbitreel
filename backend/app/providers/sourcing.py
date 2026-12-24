"""Điều phối tìm và tải tài nguyên (video, ảnh, ảnh AI, fallback) cho từng scene."""

import logging
import random
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageDraw
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Clip
from app.providers.ai_image import generate_ai_image
from app.providers.base import ProviderError
from app.providers.coverr import CoverrProvider
from app.providers.openverse import OpenverseImageProvider
from app.providers.pexels import PexelsProvider
from app.providers.pixabay import PixabayProvider
from app.providers.pixabay_image import PixabayImageProvider
from app.providers.wikimedia import WikimediaImageProvider, WikimediaVideoProvider
from app.services.seed import TEST_CLIP_IDS

logger = logging.getLogger(__name__)

_STOP_WORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "with",
    "for",
    "in",
    "on",
    "at",
    "to",
    "of",
    "from",
    "through",
    "into",
    "over",
    "under",
    "near",
    "by",
    "is",
    "are",
    "calm",
    "minimal",
    "aesthetic",
}

_HEALING_BROAD_QUERIES = [
    "nature forest",
    "river stream",
    "waterfall",
    "rain drops",
    "ocean waves",
    "sunrise mountains",
    "trees sunlight",
    "calm water",
    "green leaves",
    "misty valley",
    "pine forest",
    "pouring tea",
]

_PRODUCT_BROAD_QUERIES = [
    "modern lifestyle",
    "minimalist interior",
    "clean aesthetic",
    "sunlight home",
    "natural texture",
    "daily routine",
]


def _relax_queries(query: str, content_type: str = "product_affiliate") -> list[str]:
    """Progressive query relaxation: specific -> 2-word -> 1-word -> randomized broad theme."""
    cleaned = " ".join((query or "").replace(",", " ").split()).strip()
    candidates: list[str] = []
    if cleaned:
        candidates.append(cleaned)

    words = [w for w in cleaned.split() if len(w) >= 3 and w.lower() not in _STOP_WORDS]
    if len(words) >= 2:
        two_words = f"{words[0]} {words[1]}"
        if two_words.lower() != cleaned.lower():
            candidates.append(two_words)
    if words:
        one_word = words[0]
        if one_word.lower() not in {c.lower() for c in candidates}:
            candidates.append(one_word)

    pool = _HEALING_BROAD_QUERIES if content_type == "healing_random" else _PRODUCT_BROAD_QUERIES
    broad_picks = random.sample(pool, k=min(2, len(pool)))
    for bp in broad_picks:
        if bp.lower() not in {c.lower() for c in candidates}:
            candidates.append(bp)
    return candidates or ["nature forest"]


def _aspect_to_orientations(aspect_ratio: str) -> tuple[str, tuple[str, ...], tuple[int, int]]:
    """Trả về (provider_orientation, db_orientations, (width, height))."""
    ratio = (aspect_ratio or "9:16").strip()
    if ratio == "16:9":
        return "horizontal", ("landscape", "horizontal"), (1920, 1080)
    if ratio == "1:1":
        return "all", ("square", "portrait", "landscape"), (1080, 1080)
    return "vertical", ("portrait", "vertical"), (1080, 1920)


def _extract_input_paths(input_assets: list | None) -> list[Path]:
    paths: list[Path] = []
    for item in input_assets or []:
        raw = item.get("path") if isinstance(item, dict) else item
        if not raw:
            continue
        p = Path(str(raw))
        if p.exists() and p.is_file() and p.stat().st_size > 0:
            paths.append(p)
    return paths


def _project_assets_dir(project_id: int) -> Path:
    settings = get_settings()
    base = Path(getattr(settings, "project_assets_dir", settings.cache_dir / "projects"))
    dest = base / str(project_id) / "assets"
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def _create_gradient_card(dest_dir: Path, scene_index: int, width: int, height: int) -> Path:
    """Fallback cuối cùng: tạo ảnh gradient tối giản sạch sẽ bằng Pillow."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_path = dest_dir / f"gradient_scene_{scene_index}.jpg"
    palettes = [
        ((24, 34, 48), (52, 78, 96)),
        ((32, 42, 38), (64, 96, 82)),
        ((42, 32, 28), (94, 68, 52)),
        ((28, 30, 46), (62, 68, 102)),
    ]
    top_c, bot_c = palettes[scene_index % len(palettes)]

    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(top_c[0] + (bot_c[0] - top_c[0]) * t)
        g = int(top_c[1] + (bot_c[1] - top_c[1]) * t)
        b = int(top_c[2] + (bot_c[2] - top_c[2]) * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    img.save(out_path, format="JPEG", quality=90)
    return out_path


def _keywords(query: str) -> set[str]:
    return {w.lower() for w in (query or "").replace(",", " ").split() if len(w.strip()) >= 3}


def _find_local_unused_clip(
    session: Session,
    db_orientations: tuple[str, ...],
    query: str,
    exclude_clip_ids: set[int],
) -> Clip | None:
    stmt = (
        select(Clip)
        .filter(
            Clip.orientation.in_(db_orientations),
            Clip.duration_s > 0,
            Clip.used_count == 0,
            Clip.path.is_not(None),
            ~((Clip.provider == "local") & Clip.source_id.in_(TEST_CLIP_IDS)),
        )
        .order_by(func.random())
    )
    candidates = [
        c
        for c in session.scalars(stmt).all()
        if c.id not in exclude_clip_ids and c.path and Path(c.path).exists()
    ]
    if not candidates:
        return None

    q_words = _keywords(query)
    if q_words:
        for clip in candidates:
            if q_words & _keywords(clip.query):
                return clip
        return None
    return candidates[0]


def _video_provider_license(provider_name: str) -> tuple[str, str]:
    if provider_name == "pixabay":
        return "Pixabay Content License", "Pixabay"
    if provider_name == "coverr":
        return "Coverr Free License", "Coverr"
    if provider_name == "pexels":
        return "Pexels License", "Pexels"
    if provider_name == "wikimedia":
        return "Wikimedia Commons Free License", "Wikimedia Commons"
    return "Local Library", "Local"


def _download_stock_video(
    session: Session,
    query: str,
    provider_orientation: str,
    db_orientations: tuple[str, ...],
    exclude_clip_ids: set[int],
    content_type: str = "product_affiliate",
) -> Clip | None:
    settings = get_settings()
    clip_dir = settings.cache_dir / "clips"
    clip_dir.mkdir(parents=True, exist_ok=True)
    target_db_orientation = db_orientations[0]

    providers: list[tuple[str, object]] = [
        ("pixabay", PixabayProvider()),
        ("coverr", CoverrProvider()),
    ]
    if getattr(settings, "pexels_api_key", ""):
        providers.append(("pexels", PexelsProvider()))
    providers.append(("wikimedia", WikimediaVideoProvider()))

    search_queries = _relax_queries(query, content_type=content_type)

    # First pass: strict orientation; second pass: relaxed orientation ("all") for top queries
    passes: list[tuple[str, str, str | None]] = [
        (q, provider_orientation, "film") for q in search_queries[:3]
    ]
    passes.append((search_queries[0], "all", None))
    if len(search_queries) > 1:
        passes.append((search_queries[-1], provider_orientation, None))

    for search_q, orient, pixabay_vtype in passes:
        for provider_name, provider in providers:
            try:
                if provider_name == "pixabay":
                    candidates = provider.search(
                        search_q,
                        orientation=orient,
                        per_page=10,
                        page=1,
                        video_type=pixabay_vtype,
                    )
                else:
                    candidates = provider.search(
                        search_q,
                        orientation=orient,
                        per_page=10,
                        page=1,
                    )
            except ProviderError as exc:
                logger.warning("Video search %s lỗi (%s): %s", provider_name, search_q, exc)
                continue
            except Exception as exc:
                logger.warning("Video search %s lỗi bất ngờ: %s", provider_name, exc)
                continue

            if not candidates:
                continue
            shuffled = list(candidates)
            random.shuffle(shuffled)

            for cand in shuffled:
                existing = session.scalar(
                    select(Clip).filter_by(provider=provider_name, source_id=cand.source_id)
                )
                if existing is not None:
                    if (
                        existing.id not in exclude_clip_ids
                        and existing.path
                        and Path(existing.path).exists()
                        and existing.used_count == 0
                    ):
                        return existing
                    continue

                if orient != "all" and cand.width > 0 and cand.height > 0:
                    if orient == "vertical" and cand.width > cand.height:
                        continue
                    if orient == "horizontal" and cand.height > cand.width:
                        continue

                try:
                    local_path = provider.download(cand, clip_dir)
                except ProviderError as exc:
                    logger.warning(
                        "Tải video %s_%s thất bại: %s", provider_name, cand.source_id, exc
                    )
                    continue

                clip = Clip(
                    provider=provider_name,
                    source_id=cand.source_id,
                    page_url=cand.page_url,
                    file_url=cand.file_url,
                    path=str(local_path),
                    query=search_q,
                    orientation=target_db_orientation,
                    duration_s=cand.duration_s or 10.0,
                    width=cand.width,
                    height=cand.height,
                    downloaded_at=datetime.now(UTC).replace(tzinfo=None),
                )
                session.add(clip)
                session.flush()
                return clip

    return None


def _source_image_asset(
    query: str,
    prompt: str,
    provider_orientation: str,
    dims: tuple[int, int],
    assets_dir: Path,
    scene_index: int,
    prefer_ai: bool,
    used_image_keys: set[tuple[str, str]],
    input_paths: list[Path],
    content_type: str = "product_affiliate",
) -> tuple[str, str, str, str]:
    settings = get_settings()
    ai_enabled = bool(getattr(settings, "ai_image_fallback_enabled", True))
    width, height = dims
    clean_query = (query or "").strip() or "minimalist aesthetic background"
    clean_prompt = (prompt or "").strip() or clean_query

    if prefer_ai and ai_enabled:
        ai_path = generate_ai_image(
            prompt=clean_prompt,
            dest_dir=assets_dir,
            width=width,
            height=height,
            filename=f"scene_{scene_index}_ai.jpg",
        )
        if ai_path is not None:
            return str(ai_path), "ai_image", "AI Generated (Pollinations)", "Pollinations.ai"

    image_providers: list[tuple[str, object]] = [
        ("pixabay_image", PixabayImageProvider()),
        ("openverse", OpenverseImageProvider()),
        ("wikimedia_image", WikimediaImageProvider()),
    ]
    # Rotate starting provider per scene so multi-scene outputs draw from varied sources
    shift = scene_index % len(image_providers)
    rotated_providers = image_providers[shift:] + image_providers[:shift]

    relaxed = _relax_queries(clean_query, content_type=content_type)
    search_attempts: list[tuple[str, str]] = [(q, provider_orientation) for q in relaxed[:3]]
    if provider_orientation != "all":
        search_attempts.append((relaxed[0], "all"))

    for search_q, orient in search_attempts:
        for p_name, provider in rotated_providers:
            try:
                candidates = provider.search(
                    search_q,
                    orientation=orient,
                    per_page=10,
                    page=1,
                )
            except ProviderError as exc:
                logger.warning("Tìm ảnh %s thất bại (%s): %s", p_name, search_q, exc)
                continue
            except Exception as exc:
                logger.warning("Tìm ảnh %s lỗi bất ngờ: %s", p_name, exc)
                continue

            if not candidates:
                continue
            shuffled = list(candidates)
            random.shuffle(shuffled)

            for cand in shuffled:
                key = (p_name, cand.source_id)
                if key in used_image_keys:
                    continue
                try:
                    path, license_str, attribution = provider.download(cand, assets_dir)
                    used_image_keys.add(key)
                    return str(path), p_name, license_str, attribution
                except ProviderError as exc:
                    logger.debug("Bỏ qua ứng viên ảnh %s/%s: %s", p_name, cand.source_id, exc)
                    continue

    if not prefer_ai and ai_enabled:
        ai_path = generate_ai_image(
            prompt=clean_prompt,
            dest_dir=assets_dir,
            width=width,
            height=height,
            filename=f"scene_{scene_index}_ai.jpg",
        )
        if ai_path is not None:
            return str(ai_path), "ai_image", "AI Generated (Pollinations)", "Pollinations.ai"

    if input_paths:
        picked = input_paths[scene_index % len(input_paths)]
        return str(picked), "user_input", "User Owned", "User Input"

    card_path = _create_gradient_card(assets_dir, scene_index, width, height)
    return str(card_path), "generated_card", "Generated Fallback", "VideoTool"


def source_assets_for_project(session: Session, project) -> None:
    """Tìm và gán asset hợp lệ cho toàn bộ scene của một ProductionProject."""
    provider_orientation, db_orientations, dims = _aspect_to_orientations(
        getattr(project, "aspect_ratio", "9:16")
    )
    assets_dir = _project_assets_dir(project.id)
    input_paths = _extract_input_paths(getattr(project, "input_assets", []))

    used_clip_ids: set[int] = set()
    used_image_keys: set[tuple[str, str]] = set()
    prev_input_path: Path | None = None
    round_robin_cursor = 0

    content_type = getattr(project, "content_type", "product_affiliate") or "product_affiliate"
    scenes = sorted(getattr(project, "scenes", []), key=lambda s: s.scene_index)
    for scene in scenes:
        # 1. Giữ nguyên asset nếu đã có trên đĩa (vd clip Google Flow do người dùng tải lên)
        if scene.asset_path:
            existing_path = Path(scene.asset_path)
            if (
                existing_path.exists()
                and existing_path.is_file()
                and existing_path.stat().st_size > 0
            ):
                if not scene.asset_source:
                    scene.asset_source = "user_upload"
                if not scene.asset_license:
                    scene.asset_license = "User Owned"
                continue

        vtype = (scene.visual_type or "stock_image").lower()

        # 2. Ảnh sản phẩm do người dùng tải lên
        if vtype == "product_image" and input_paths:
            pref = scene.preferred_input_index
            chosen: Path | None = None
            if pref is not None and 0 <= pref < len(input_paths):
                chosen = input_paths[pref]
            else:
                for offset in range(len(input_paths)):
                    candidate = input_paths[(round_robin_cursor + offset) % len(input_paths)]
                    if len(input_paths) == 1 or candidate != prev_input_path:
                        chosen = candidate
                        round_robin_cursor = (round_robin_cursor + offset + 1) % len(input_paths)
                        break
                if chosen is None:
                    chosen = input_paths[round_robin_cursor % len(input_paths)]
                    round_robin_cursor += 1

            prev_input_path = chosen
            scene.asset_path = str(chosen)
            scene.asset_source = "user_input"
            scene.asset_license = "User Owned"
            scene.asset_attribution = "User Input"
            continue

        # 3. Stock video (hoặc ai_video_slot chưa có file)
        if vtype in ("stock_video", "ai_video_slot"):
            clip = _find_local_unused_clip(
                session=session,
                db_orientations=db_orientations,
                query=scene.visual_query or "",
                exclude_clip_ids=used_clip_ids,
            )
            if clip is None:
                clip = _download_stock_video(
                    session=session,
                    query=scene.visual_query or "",
                    provider_orientation=provider_orientation,
                    db_orientations=db_orientations,
                    exclude_clip_ids=used_clip_ids,
                    content_type=content_type,
                )

            if clip is not None and clip.path:
                used_clip_ids.add(clip.id)
                clip.used_count += 1
                clip.last_used_at = datetime.now(UTC).replace(tzinfo=None)
                lic, attr = _video_provider_license(clip.provider)
                scene.asset_path = clip.path
                scene.asset_source = clip.provider
                scene.asset_license = lic
                scene.asset_attribution = attr
                continue

            # Fallback sang stock_image nếu video search thất bại hoàn toàn
            logger.info(
                "Scene %s (%s) không tìm thấy video, fallback sang stock_image",
                scene.scene_index,
                scene.visual_query,
            )

        # 4. Stock image / AI image (hoặc fallback từ video/product_image rỗng)
        path_str, source_name, lic, attr = _source_image_asset(
            query=scene.visual_query or scene.on_screen_text or project.title,
            prompt=scene.visual_prompt or scene.visual_query or project.title,
            provider_orientation=provider_orientation,
            dims=dims,
            assets_dir=assets_dir,
            scene_index=scene.scene_index,
            prefer_ai=(vtype == "ai_image"),
            used_image_keys=used_image_keys,
            input_paths=input_paths,
            content_type=content_type,
        )
        scene.asset_path = path_str
        scene.asset_source = source_name
        scene.asset_license = lic
        scene.asset_attribution = attr

    session.commit()
