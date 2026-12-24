"""Studio orchestration service: AI Product-to-Video & Zero-Input Healing pipelines."""

from __future__ import annotations

import json
import logging
import random
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.analyzer import analyze_product
from app.ai.base import SceneDraft, SocialPackage, SocialPlatformMeta, StoryboardResult
from app.ai.editorial import (
    ScriptComplianceVerdict,
    audit_script_compliance,
    evaluate_smart_auto_gate,
)
from app.ai.research import generate_creative_blueprint
from app.ai.scripter import (
    generate_localized_storyboard,
    generate_longform_storyboard,
    generate_product_storyboard,
    generate_random_healing_storyboard,
    generate_trend_storyboard,
)
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import (
    ApprovalMode,
    AutomationKind,
    AutomationRule,
    Channel,
    Clip,
    EditorialAudit,
    Music,
    Output,
    OutputStatus,
    ProductionProject,
    ProductQueueItem,
    ProjectScene,
    ProjectStatus,
    PublishRecord,
    QueueItemStatus,
    TrendStatus,
    TrendTopic,
)
from app.providers.audio_providers import fetch_dynamic_audio
from app.providers.sourcing import source_assets_for_project
from app.publishers.youtube import is_channel_connected, upload_scheduled_video
from app.render.ai_story_pipeline import render_ai_visual_story
from app.render.explainer_pipeline import render_explainer_3d
from app.render.physics_asmr import (
    PHYSICS_MODES,
    PhysicsASMRConfig,
    build_physics_social_package,
    render_physics_asmr,
)
from app.render.qa import run_video_qa
from app.render.scene_pipeline import get_aspect_profile, render_project_video
from app.render.tts import default_voice_for_language, synthesize_tts_with_timings
from app.services.audio_library import ensure_audio_library
from app.services.commerce import build_monetization_block
from app.services.mcn import compute_next_golden_slot
from app.services.seed import seed_local_media
from app.services.sfx import ensure_default_sfx

logger = logging.getLogger(__name__)

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

_studio_queue: Queue[tuple[int, bool]] = Queue()
_studio_thread: threading.Thread | None = None
_studio_shutdown = False


def _save_scenes_from_storyboard(
    session: Session,
    project: ProductionProject,
    storyboard: StoryboardResult,
) -> None:
    """Replace project scenes with scenes generated in a StoryboardResult."""
    for existing in list(project.scenes):
        session.delete(existing)
    session.flush()

    for idx, draft in enumerate(storyboard.scenes):
        badge_dict = draft.overlay_badge.model_dump() if draft.overlay_badge else None
        scene = ProjectScene(
            project_id=project.id,
            scene_index=idx,
            role=draft.role,
            narration_text=draft.narration_text,
            on_screen_text=draft.on_screen_text,
            overlay_badge=badge_dict,
            visual_type=draft.visual_type,
            visual_query=draft.visual_query,
            visual_prompt=draft.visual_prompt,
            preferred_input_index=draft.preferred_input_index,
            motion_effect=draft.motion_effect,
            transition_in=draft.transition_in,
            sfx_cue=draft.sfx_cue,
            duration_s=float(draft.duration_s or 5.0),
        )
        session.add(scene)
    session.flush()
    session.refresh(project)


def _infer_audio_query(
    mood: str | None,
    theme: str | None = None,
    queries: list[str] | None = None,
) -> str:
    combined = " ".join([theme or "", *(queries or [])]).lower()
    if any(
        k in combined
        for k in ("suối", "thác", "sông", "stream", "creek", "river", "waterfall", "brook")
    ):
        return "flowing stream brook water nature"
    if any(k in combined for k in ("mưa", "rain", "droplet")):
        return "gentle rain nature"
    if any(k in combined for k in ("biển", "sóng", "ocean", "sea", "wave", "beach")):
        return "ocean waves calm"
    if any(
        k in combined
        for k in ("rừng", "thông", "gió", "forest", "pine", "wind", "woodland", "leaf", "leaves")
    ):
        return "forest wind birds ambient"
    if any(k in combined for k in ("trà", "tea", "bình minh", "hoàng hôn", "morning", "sunset")):
        return "calm acoustic piano ambient"
    m = (mood or "").strip().lower()
    if m == "upbeat":
        return "upbeat acoustic instrumental"
    if m == "cinematic":
        return "cinematic ambient strings"
    if m == "chill":
        return "chill lofi ambient"
    return "nature ambient meditation"


def _pick_studio_music(
    session: Session,
    mood: str | None,
    theme: str | None = None,
    queries: list[str] | None = None,
    allow_remote: bool = True,
    exclude_music_ids: set[int] | None = None,
) -> Music | None:
    """Select (and dynamically grow) copyright-free music matching theme & mood."""
    target = (mood or "").strip().lower() or "calm"
    excluded = exclude_music_ids or set()

    def _load_valid_tracks() -> list[Music]:
        return [
            m
            for m in session.scalars(
                select(Music).order_by(Music.used_count.asc(), func.random())
            ).all()
            if m.path and Path(m.path).exists() and not Path(m.path).stem.startswith("placeholder_")
        ]

    candidates = _load_valid_tracks()
    non_excluded = [m for m in candidates if m.id not in excluded]
    pool_all = non_excluded or candidates
    matching = [m for m in pool_all if (m.mood or "").strip().lower() == target]
    unused_matching = [m for m in matching if (m.used_count or 0) == 0]

    # Dynamically fetch a fresh theme-matched copyright-free track when pool is small or all used
    if allow_remote and (len(matching) < 6 or not unused_matching):
        try:
            audio_q = _infer_audio_query(target, theme=theme, queries=queries)
            fetched = fetch_dynamic_audio(
                query=audio_q,
                mood=target,
                dest_dir=get_settings().music_dir,
                min_duration_s=15.0,
                limit=1,
            )
            for item in fetched:
                existing = session.scalar(select(Music).where(Music.path == str(item.path)))
                if existing is None:
                    new_track = Music(
                        path=str(item.path),
                        title=item.title[:200],
                        mood=item.mood[:60],
                        duration_s=item.duration_s,
                        license=item.license[:120],
                    )
                    session.add(new_track)
                    session.commit()
                    session.refresh(new_track)
                    return new_track
        except Exception as exc:
            logger.debug("Không tải thêm được nhạc động (%s): %s", target, exc)

    if not pool_all:
        ensure_audio_library(fetch_remote=False, synthesize_if_missing=True)
        seed_local_media(session)
        candidates = _load_valid_tracks()
        non_excluded = [m for m in candidates if m.id not in excluded]
        pool_all = non_excluded or candidates
        matching = [m for m in pool_all if (m.mood or "").strip().lower() == target]

    if not pool_all:
        return None

    if matching:
        min_used = min(m.used_count or 0 for m in matching)
        least_used = [m for m in matching if (m.used_count or 0) == min_used]
        return random.choice(least_used)

    if target == "healing":
        chill_calm = [m for m in pool_all if (m.mood or "").strip().lower() in ("calm", "chill")]
        if chill_calm:
            min_used = min(m.used_count or 0 for m in chill_calm)
            least_used = [m for m in chill_calm if (m.used_count or 0) == min_used]
            return random.choice(least_used)

    min_used = min(m.used_count or 0 for m in pool_all)
    least_used = [m for m in pool_all if (m.used_count or 0) == min_used]
    return random.choice(least_used)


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


def _recent_healing_themes(session: Session, exclude_project_id: int) -> list[str]:
    rows = session.scalars(
        select(ProductionProject)
        .where(
            ProductionProject.content_type == "healing_random",
            ProductionProject.id != exclude_project_id,
        )
        .order_by(ProductionProject.id.desc())
        .limit(6)
    ).all()
    themes: list[str] = []
    for row in rows:
        theme = (row.script_json or {}).get("theme")
        if isinstance(theme, str) and theme.strip():
            themes.append(theme.strip())
    return themes


def _recent_channel_titles(
    session: Session,
    channel_id: int,
    exclude_project_id: int,
) -> list[str]:
    rows = session.scalars(
        select(ProductionProject.title)
        .where(
            ProductionProject.channel_id == channel_id,
            ProductionProject.id != exclude_project_id,
        )
        .order_by(ProductionProject.id.desc())
        .limit(10)
    ).all()
    return [str(t).strip() for t in rows if t and str(t).strip()]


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


def _storyboard_from_project(project: ProductionProject) -> StoryboardResult:
    scene_drafts: list[SceneDraft] = []
    for s in sorted(project.scenes, key=lambda sc: sc.scene_index):
        scene_drafts.append(
            SceneDraft(
                role=s.role or "body",
                narration_text=s.narration_text or "",
                on_screen_text=s.on_screen_text or "",
                visual_type=s.visual_type or "stock_image",  # type: ignore[arg-type]
                visual_query=s.visual_query or "minimal aesthetic",
                visual_prompt=s.visual_prompt or "",
                preferred_input_index=s.preferred_input_index,
                motion_effect=s.motion_effect or "zoom_in",  # type: ignore[arg-type]
                transition_in=s.transition_in or "fade",  # type: ignore[arg-type]
                sfx_cue=s.sfx_cue or "none",  # type: ignore[arg-type]
                duration_s=float(s.duration_s or 5.0),
                overlay_badge=None,
            )
        )
    empty_meta = SocialPlatformMeta(
        title=project.title or "Video",
        caption=project.title or "",
        hashtags=[],
        cta="",
        thumbnail_text="",
    )
    pkg = SocialPackage(
        tiktok=empty_meta,
        youtube=empty_meta,
        facebook=empty_meta,
        instagram=empty_meta,
        x=empty_meta,
    )
    script_meta = project.script_json or {}
    return StoryboardResult(
        title=str(script_meta.get("title") or project.title or "Video"),
        theme=str(script_meta.get("theme") or "general"),
        music_mood=str(script_meta.get("music_mood") or "calm"),
        scenes=scene_drafts,
        social_package=pkg,
    )


def _batch_exclusions(
    session: Session,
    project: ProductionProject,
) -> tuple[set[int], set[int], set[str]]:
    brief = project.brief_json or {}
    ex_clips: set[int] = {int(x) for x in (brief.get("exclude_clip_ids") or []) if str(x).isdigit()}
    ex_music: set[int] = {
        int(x) for x in (brief.get("exclude_music_ids") or []) if str(x).isdigit()
    }
    ex_paths: set[str] = set()

    batch_id = brief.get("batch_id")
    if batch_id:
        siblings = session.scalars(
            select(ProductionProject).where(ProductionProject.id != project.id)
        ).all()
        for sib in siblings:
            if (sib.brief_json or {}).get("batch_id") != batch_id:
                continue
            if sib.music_id:
                ex_music.add(int(sib.music_id))
            for sc in sib.scenes or []:
                if sc.asset_path:
                    ex_paths.add(str(Path(sc.asset_path).resolve()))
    return ex_clips, ex_music, ex_paths


def _dedupe_batch_scene_clips(
    session: Session,
    project: ProductionProject,
    ex_clips: set[int],
    ex_paths: set[str],
) -> None:
    if not ex_clips and not ex_paths:
        return
    ratio = (project.aspect_ratio or "9:16").strip()
    if ratio == "16:9":
        orients = ("landscape", "horizontal")
    elif ratio == "1:1":
        orients = ("square", "portrait", "landscape")
    else:
        orients = ("portrait", "vertical")

    for scene in project.scenes:
        if not scene.asset_path or scene.asset_source == "user_input":
            continue
        resolved = str(Path(scene.asset_path).resolve())
        current_clip = session.scalar(select(Clip).where(Clip.path == scene.asset_path).limit(1))
        clip_excluded = current_clip is not None and current_clip.id in ex_clips
        if not clip_excluded and resolved not in ex_paths:
            continue

        alt = session.scalars(
            select(Clip)
            .where(Clip.orientation.in_(orients), Clip.duration_s > 0, Clip.path.is_not(None))
            .order_by(Clip.used_count.asc(), func.random())
        ).all()
        for cand in alt:
            if not cand.path or not Path(cand.path).exists():
                continue
            cand_res = str(Path(cand.path).resolve())
            if cand.id in ex_clips or cand_res in ex_paths:
                continue
            scene.asset_path = cand.path
            scene.asset_source = cand.provider
            cand.used_count += 1
            ex_paths.add(cand_res)
            ex_clips.add(cand.id)
            break
    session.commit()


def _finalize_project_output(
    session: Session,
    project: ProductionProject,
    channel: Channel,
    settings: Any,
    output_path: Path,
    thumbnail_path: Path | None,
    duration_s: float,
    expected_w: int,
    expected_h: int,
    expected_duration_s: float,
    compliance: ScriptComplianceVerdict,
    music: Music | None,
) -> ProductionProject:
    """Run QA + Layer-3 auto-approval gate, inject commerce block, save Output, and schedule YT."""
    qa_report = run_video_qa(
        video_path=output_path,
        scenes=list(project.scenes),
        expected_w=expected_w,
        expected_h=expected_h,
        expected_duration_s=expected_duration_s,
    )

    gate = evaluate_smart_auto_gate(
        qa_report=qa_report,
        compliance=compliance,
        qa_threshold=settings.auto_approve_qa_threshold,
        safety_threshold=settings.auto_approve_safety_threshold,
    )
    session.add(
        EditorialAudit(
            project_id=project.id,
            stage="final_gate",
            topic_score=0,
            rpm_score=0,
            safety_score=gate.safety_score,
            policy_flags=list(compliance.policy_flags),
            decision=gate.decision,
            reasoning=gate.reasoning,
        )
    )
    project.qa_report = {
        **qa_report,
        "editorial_safety_score": gate.safety_score,
        "editorial_decision": gate.decision,
        "editorial_reasoning": gate.reasoning,
    }

    mon_block = build_monetization_block(session, channel)
    if mon_block.get("description_footer") or mon_block.get("pinned_comment"):
        pkg_copy = dict(project.social_package or {})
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
        project.social_package = pkg_copy

    caption_text, hashtags = _extract_caption_from_social(project.social_package or {})
    if not caption_text:
        caption_text = project.title

    auto_approve = (
        gate.decision == "auto_approved"
        and project.approval_mode != ApprovalMode.REVIEW_SCRIPT.value
    ) or project.approval_mode == ApprovalMode.FULL_AUTO.value
    if gate.decision == "rejected":
        auto_approve = False

    output_status = OutputStatus.PICKED.value if auto_approve else OutputStatus.DRAFT.value
    thumb = str(thumbnail_path) if thumbnail_path and thumbnail_path.exists() else None
    output = Output(
        job_id=None,
        channel_id=channel.id,
        caption_id=None,
        music_id=music.id if music else None,
        source_clip_ids=[],
        candidate_index=0,
        path=str(output_path),
        thumbnail_path=thumb,
        caption_text=caption_text,
        hashtags=hashtags,
        duration_s=duration_s,
        status=output_status,
        social_package=project.social_package or {},
    )
    session.add(output)
    if music:
        music.used_count += 1
        music.last_used_at = datetime.utcnow()
    session.flush()

    project.output_id = output.id
    if gate.decision == "rejected":
        project.status = ProjectStatus.REJECTED.value
        project.error = gate.reasoning
    elif auto_approve:
        project.status = ProjectStatus.APPROVED.value
        project.error = None
        scheduled_dt = compute_next_golden_slot(
            channel.timezone,
            buffer_hours=settings.scheduled_buffer_hours,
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
            thumbnail_path=thumb,
            dry_run=not is_channel_connected(channel.id),
        )
        session.add(
            PublishRecord(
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
        )
    else:
        project.status = ProjectStatus.AWAITING_REVIEW.value
        project.error = None

    project.progress = 100
    session.commit()
    session.refresh(project)
    _ = list(project.scenes)
    logger.info(
        "Studio project %s hoàn thành (status=%s, output=%s)",
        project.id,
        project.status,
        output.id,
    )
    return project


def _process_physics_asmr_project(
    session: Session,
    project: ProductionProject,
    channel: Channel,
    settings: Any,
) -> ProductionProject:
    """Render a standalone 60fps 2D Physics ASMR project and pass it through QA + auto-publish."""
    brief = project.brief_json or {}
    requested_mode = str(brief.get("mode") or "auto").strip().lower()
    mode = (
        requested_mode
        if requested_mode in PHYSICS_MODES
        else PHYSICS_MODES[project.id % len(PHYSICS_MODES)]
    )
    profile = get_aspect_profile(project.aspect_ratio)
    dur_s = float(brief.get("duration_s") or 30.0)
    fps = int(brief.get("fps") or 60)
    requested_map_variant = str(brief.get("map_variant") or "auto")
    requested_melody = str(brief.get("melody") or "auto")

    project.status = ProjectStatus.RENDERING.value
    project.progress = 35
    session.commit()

    render_res = render_physics_asmr(
        PhysicsASMRConfig(
            mode=mode,
            seed=brief.get("seed") if isinstance(brief.get("seed"), int) else project.id * 97 + 13,
            width=profile.width,
            height=profile.height,
            fps=fps,
            duration_s=dur_s,
            language=project.language or channel.language or "en",
            palette=str(brief.get("palette") or ""),
            scale=str(brief.get("scale") or ""),
            hook_text=str(brief.get("hook_text") or ""),
            target_count=int(brief.get("target_count") or 1024),
            arena_shape=str(brief.get("arena_shape") or "circle"),
            map_variant=requested_map_variant,
            melody=requested_melody,
        ),
        channel_slug=channel.slug or "physics-asmr",
    )

    resolved_map_variant = str(getattr(render_res, "map_variant", None) or requested_map_variant)
    resolved_melody = str(getattr(render_res, "melody", None) or requested_melody)

    project.status = ProjectStatus.QA_CHECKING.value
    project.progress = 88
    social_pkg = build_physics_social_package(
        render_res,
        language=project.language or channel.language or "en",
        channel_name=channel.name,
    )
    yt_title = str((social_pkg.get("youtube") or {}).get("title") or project.title)
    project.title = yt_title[:200]
    project.social_package = social_pkg
    project.audience_analysis = {
        "mode": render_res.mode,
        "palette": render_res.palette,
        "scale": render_res.scale,
        "map_variant": resolved_map_variant,
        "melody": resolved_melody,
        "bounces": render_res.bounces,
        "rings_broken": render_res.rings_broken,
        "winner": render_res.winner,
    }
    project.script_json = {
        "title": project.title,
        "theme": f"physics_asmr_{render_res.mode}",
        "music_mood": render_res.scale,
        "map_variant": resolved_map_variant,
        "melody": resolved_melody,
    }

    for existing in list(project.scenes):
        session.delete(existing)
    session.flush()
    session.add(
        ProjectScene(
            project_id=project.id,
            scene_index=0,
            role="physics_simulation",
            narration_text=render_res.hook_text,
            on_screen_text=render_res.hook_text,
            visual_type="procedural_2d",
            visual_query=f"2D physics {render_res.mode}",
            asset_path=str(render_res.output_path),
            asset_source="procedural_physics_2d",
            asset_license="Original Procedural (OrbitReel Engine)",
            asset_attribution="OrbitReel 2D Physics Engine",
            duration_s=render_res.duration_s,
        )
    )
    session.commit()
    session.refresh(project, ["scenes"])

    compliance = ScriptComplianceVerdict(
        safety_score=100,
        quality_score=100,
        policy_flags=[],
        decision="passed",
        reasoning="Nội dung mô phỏng vật lý 2D nguyên bản 100%, an toàn cho mọi thị trường.",
    )
    return _finalize_project_output(
        session=session,
        project=project,
        channel=channel,
        settings=settings,
        output_path=render_res.output_path,
        thumbnail_path=render_res.thumbnail_path,
        duration_s=render_res.duration_s,
        expected_w=render_res.width,
        expected_h=render_res.height,
        expected_duration_s=render_res.duration_s,
        compliance=compliance,
        music=None,
    )


def _process_ai_visual_story_project(
    session: Session,
    project: ProductionProject,
    channel: Channel,
    settings: Any,
) -> ProductionProject:
    """Generate an open 3-Act AI visual story/quiz/Roblox video with Vision Critic & Foley."""
    brief = project.brief_json or {}
    project.status = ProjectStatus.SCRIPTING.value
    project.progress = 18
    session.commit()

    blueprint = generate_creative_blueprint(
        topic=str(brief.get("topic") or ""),
        archetype=str(brief.get("archetype") or "auto"),
        language=project.language or channel.language or "en",
        duration_s=int(brief.get("duration_s") or 35),
        voice_enabled=(
            brief.get("voice_enabled")
            if brief.get("voice_enabled") is not None
            else project.voice_enabled
        ),
        use_flow_video=bool(brief.get("use_flow", True)),
        seed=brief.get("seed") if isinstance(brief.get("seed"), int) else project.id * 101 + 7,
    )

    project.status = ProjectStatus.RENDERING.value
    project.progress = 45
    session.commit()

    profile = get_aspect_profile(project.aspect_ratio)
    render_res = render_ai_visual_story(
        blueprint,
        channel_slug=channel.slug or "ai-story",
        width=profile.width,
        height=profile.height,
        fps=int(brief.get("fps") or 30),
        use_flow=bool(brief.get("use_flow", True)),
        run_vision_critic=bool(brief.get("run_vision_critic", True)),
        use_ai_image_network=bool(brief.get("use_ai_image_network", True)),
        use_gemini_vision=bool(brief.get("use_gemini_vision", True)),
        seamless_video_chain=bool(brief.get("seamless_video_chain", True)),
    )

    project.status = ProjectStatus.QA_CHECKING.value
    project.progress = 88

    social_pkg = dict(blueprint.social_package or {})
    yt_title = str((social_pkg.get("youtube") or {}).get("title") or blueprint.title)
    project.title = yt_title[:200]
    project.social_package = social_pkg

    vision_scores = [int(r.get("vision_score", 90)) for r in (render_res.scenes_report or [])]
    project.audience_analysis = {
        "archetype": blueprint.archetype,
        "topic": blueprint.topic,
        "vision_scores": vision_scores,
        "avg_vision_score": render_res.avg_vision_score,
        "flow_credits_used": render_res.flow_credits_used,
        "style_bible": blueprint.style_bible.model_dump(),
    }
    project.script_json = {
        "title": project.title,
        "archetype": blueprint.archetype,
        "hook_question": blueprint.hook_question,
        "quiz_answer": blueprint.quiz_answer,
        "vision_scores": vision_scores,
        "flow_credits_used": render_res.flow_credits_used,
    }

    for existing in list(project.scenes):
        session.delete(existing)
    session.flush()

    report_by_idx = {
        int(r.get("scene_index", idx)): r for idx, r in enumerate(render_res.scenes_report or [])
    }
    for idx, sc in enumerate(blueprint.scenes):
        rep = report_by_idx.get(sc.scene_index, {})
        badge = (
            {"label": sc.badge_label, "value": sc.badge_value}
            if (sc.badge_label or sc.badge_value)
            else None
        )
        session.add(
            ProjectScene(
                project_id=project.id,
                scene_index=idx,
                role=sc.role,
                narration_text=sc.narration_text,
                on_screen_text=sc.on_screen_text,
                overlay_badge=badge,
                visual_type=sc.asset_preference,
                visual_query=blueprint.topic,
                visual_prompt=sc.visual_prompt,
                asset_path=str(rep.get("asset_path") or ""),
                asset_source=str(rep.get("asset_source") or "ai_procedural_storyboard"),
                asset_license=str(
                    rep.get("asset_license") or "Original Procedural (OrbitReel Storyboard)"
                ),
                asset_attribution=f"Vision {rep.get('vision_score', 90)}/100",
                motion_effect=sc.motion_effect,
                sfx_cue=sc.foley_cue,
                duration_s=float(rep.get("duration_s") or sc.duration_s),
            )
        )
    session.commit()
    session.refresh(project, ["scenes"])

    compliance = ScriptComplianceVerdict(
        safety_score=100,
        quality_score=max(85, int(render_res.avg_vision_score)),
        policy_flags=[],
        decision="passed",
        reasoning=(
            f"AI Visual Story ({blueprint.archetype}) qua Vision Critic "
            f"({render_res.avg_vision_score:.1f}/100)."
        ),
    )
    return _finalize_project_output(
        session=session,
        project=project,
        channel=channel,
        settings=settings,
        output_path=render_res.output_path,
        thumbnail_path=render_res.thumbnail_path,
        duration_s=render_res.duration_s,
        expected_w=render_res.width,
        expected_h=render_res.height,
        expected_duration_s=render_res.duration_s,
        compliance=compliance,
        music=None,
    )


def _process_explainer_3d_project(
    session: Session,
    project: ProductionProject,
    channel: Channel,
    settings: Any,
) -> ProductionProject:
    """Render a zero-credit pure-code 3D/Vector Explainer project and run QA + auto-publish."""
    brief = project.brief_json or {}
    project.status = ProjectStatus.SCRIPTING.value
    project.progress = 15
    session.commit()

    def _on_progress(stage: str, pct: int) -> None:
        status_map = {
            "scripting": ProjectStatus.SCRIPTING.value,
            "sourcing": ProjectStatus.SOURCING.value,
            "rendering": ProjectStatus.RENDERING.value,
            "qa_checking": ProjectStatus.QA_CHECKING.value,
        }
        project.status = status_map.get(stage, ProjectStatus.RENDERING.value)
        project.progress = max(int(project.progress or 0), min(85, int(pct)))
        session.commit()

    voice_enabled = (
        bool(brief["voice_enabled"])
        if brief.get("voice_enabled") is not None
        else (bool(project.voice_enabled) if project.voice_enabled is not None else True)
    )
    render_res = render_explainer_3d(
        topic=str(brief.get("topic") or ""),
        style_slug=str(brief.get("style_slug") or "kurzgesagt-cosmos"),
        reference_url=str(brief.get("reference_url") or ""),
        aspect_ratio=project.aspect_ratio or channel.aspect_ratio or "16:9",
        duration_s=int(brief.get("duration_s") or 60),
        language=project.language or channel.language or "en",
        voice_enabled=voice_enabled,
        fps=int(brief.get("fps") or 30),
        channel_slug=channel.slug or "explainer-3d",
        channel_name=channel.name,
        project_id=project.id,
        progress_callback=_on_progress,
    )

    project.status = ProjectStatus.QA_CHECKING.value
    project.progress = 88

    social_pkg = dict(render_res.social_package or {})
    yt_title = str(
        (social_pkg.get("youtube") or {}).get("title") or render_res.title or project.title
    )
    project.title = yt_title[:200]
    project.social_package = social_pkg
    project.voice_enabled = render_res.voice_enabled
    project.audience_analysis = {
        "style_slug": render_res.style_slug,
        "topic": render_res.topic,
        "bgm": render_res.bgm,
        "repair_attempts": render_res.repair_attempts,
        "chapters_count": len(render_res.chapters),
    }
    project.script_json = {
        "title": project.title,
        "theme": render_res.style_slug,
        "style_slug": render_res.style_slug,
        "bgm": render_res.bgm,
        "narration": render_res.narration_script,
        "chapters": render_res.chapters,
    }

    for existing in list(project.scenes):
        session.delete(existing)
    session.flush()

    chapters = render_res.chapters or [
        {
            "start_s": 0.0,
            "end_s": render_res.duration_s,
            "title": render_res.title,
            "narration": render_res.narration_script,
            "on_screen_label": render_res.style_slug,
            "visual_action": f"Explainer 3D ({render_res.style_slug})",
            "sfx": "whoosh",
        }
    ]
    for idx, ch in enumerate(chapters):
        role = "hook" if idx == 0 else ("cta" if idx == len(chapters) - 1 else "body")
        dur_s = max(1.0, float(ch.get("end_s", 5.0)) - float(ch.get("start_s", 0.0)))
        session.add(
            ProjectScene(
                project_id=project.id,
                scene_index=idx,
                role=role,
                narration_text=str(ch.get("narration") or ch.get("text") or ""),
                on_screen_text=str(ch.get("on_screen_label") or ch.get("title") or "")[:300],
                visual_type="ai_video_slot",
                visual_query=render_res.topic[:300],
                visual_prompt=str(ch.get("visual_action") or ""),
                asset_path=str(render_res.output_path),
                asset_source=f"explainer_engine:{render_res.style_slug}"[:60],
                asset_license="Original Pure-Code Explainer (OrbitReel Engine)",
                asset_attribution=f"Explainer 3D · {render_res.style_slug}"[:300],
                sfx_cue=str(ch.get("sfx") or "none")[:40],
                duration_s=dur_s,
            )
        )
    session.commit()
    session.refresh(project, ["scenes"])

    compliance = ScriptComplianceVerdict(
        safety_score=100,
        quality_score=96,
        policy_flags=[],
        decision="passed",
        reasoning=(
            f"Explainer 3D ({render_res.style_slug}) nguyên bản 100%, "
            f"đã vượt qua readcheck.mjs (repairs={render_res.repair_attempts})."
        ),
    )
    return _finalize_project_output(
        session=session,
        project=project,
        channel=channel,
        settings=settings,
        output_path=render_res.output_path,
        thumbnail_path=render_res.thumbnail_path,
        duration_s=render_res.duration_s,
        expected_w=render_res.width,
        expected_h=render_res.height,
        expected_duration_s=render_res.duration_s,
        compliance=compliance,
        music=None,
    )


def build_story_brief(
    story: Any,
    *,
    sketch_preset: str | None = None,
    use_veo_hook: bool | None = None,
) -> dict[str, Any]:
    """Build the ProductionProject.brief_json for a StorybookEntry."""
    notes = getattr(story, "notes_json", None) or {}
    preset = sketch_preset or notes.get("sketch_preset") or "colored_pencil"
    veo_hook = (
        bool(notes.get("use_veo_hook", False)) if use_veo_hook is None else bool(use_veo_hook)
    )
    return {
        "story_id": story.id,
        "title": story.title,
        "premise": story.premise or "",
        "category": getattr(story, "category", None) or "knowledge",
        "engine_style": story.engine_style,
        "explainer_slug": story.explainer_slug,
        "brand_label": story.brand_label,
        "duration_s": int(story.duration_s or 90),
        "duration_mode": str(notes.get("duration_mode") or "auto"),
        "reference_url": story.reference_url or "",
        "sketch_preset": str(preset),
        "use_veo_hook": veo_hook,
    }


def _process_animation_story_project(
    session: Session,
    project: ProductionProject,
    channel: Channel,
    settings: Any,
) -> ProductionProject:
    """Run the 7-stage Animation Crew (gatekeeper-approved) and finalize the output."""
    from app.models.storybook import StorybookEntry, StoryStatus
    from app.services.animation_crew import run_animation_crew

    brief = project.brief_json or {}
    story_id = brief.get("story_id")
    story = session.get(StorybookEntry, int(story_id)) if story_id else None
    project.status = ProjectStatus.SCRIPTING.value
    project.progress = 10
    session.commit()

    def _on_progress(name: str, stage: int) -> None:
        mapping = {
            1: ProjectStatus.SCRIPTING.value,
            2: ProjectStatus.SCRIPTING.value,
            3: ProjectStatus.SCRIPTING.value,
            4: ProjectStatus.SCRIPTING.value,
            5: ProjectStatus.RENDERING.value,
            6: ProjectStatus.RENDERING.value,
            7: ProjectStatus.QA_CHECKING.value,
        }
        project.status = mapping.get(stage, ProjectStatus.RENDERING.value)
        project.progress = max(int(project.progress or 0), min(85, 10 + stage * 10))
        session.commit()

    voice_enabled = (
        bool(brief["voice_enabled"])
        if brief.get("voice_enabled") is not None
        else (bool(project.voice_enabled) if project.voice_enabled is not None else True)
    )
    engine_style = str(brief.get("engine_style") or "sketchbook_2d")
    sketch_preset = str(brief.get("sketch_preset") or "colored_pencil")
    use_veo_hook = bool(brief.get("use_veo_hook", False))
    try:
        res = run_animation_crew(
            title=str(brief.get("title") or project.title),
            premise=str(brief.get("premise") or ""),
            category=str(brief.get("category") or "knowledge"),
            language=project.language or channel.language or "vi",
            aspect_ratio=project.aspect_ratio or channel.aspect_ratio or "9:16",
            duration_s=int(brief.get("duration_s") or 90),
            duration_mode=str(brief.get("duration_mode") or "auto"),
            engine_style=engine_style,
            explainer_slug=str(brief.get("explainer_slug") or "kurzgesagt-cosmos"),
            brand_label=str(brief.get("brand_label") or "ORBITREEL"),
            reference_url=str(brief.get("reference_url") or ""),
            voice_enabled=voice_enabled,
            sketch_preset=sketch_preset,
            use_veo_hook=use_veo_hook,
            project_id=project.id,
            channel_name=channel.name,
            channel_slug=channel.slug or "animation-story",
            progress_callback=_on_progress,
        )
    except Exception as exc:
        if story is not None:
            story.status = StoryStatus.FAILED.value
            hist = getattr(exc, "gatekeeper_history", None)
            if hist:
                story.last_score = float(hist[-1].get("score") or 0)
            session.commit()
        trace = getattr(exc, "crew_trace", None)
        if trace is not None:
            project.audience_analysis = {
                "crew_trace": trace,
                "gatekeeper_history": getattr(exc, "gatekeeper_history", []),
                "engine_style": engine_style,
            }
            session.commit()
        raise

    project.status = ProjectStatus.QA_CHECKING.value
    project.progress = 88
    project.title = str(res.title)[:200]
    project.social_package = dict(res.social_package)
    project.voice_enabled = voice_enabled
    project.audience_analysis = {
        "crew_trace": res.crew_trace,
        "gatekeeper_history": res.gatekeeper_history,
        "final_gatekeeper_score": res.final_score,
        "engine_style": res.engine_style,
        "offline_mode": res.offline_mode,
        "story_id": story_id,
        "research_sources": getattr(res, "research_sources", []),
        "voice_mean_db": getattr(res, "voice_mean_db", None),
        "pacing_plan": getattr(res, "pacing_plan", {}),
        "story_arc_summary": getattr(res, "story_arc_summary", ""),
    }
    project.script_json = {
        "title": project.title,
        "theme": res.engine_style,
        "engine_style": res.engine_style,
        "narration": res.narration,
        "beats": res.beats,
        "dossier": res.dossier,
        "crew_trace": res.crew_trace,
        "gatekeeper_history": res.gatekeeper_history,
        "final_gatekeeper_score": res.final_score,
        "research_sources": getattr(res, "research_sources", []),
        "voice_mean_db": getattr(res, "voice_mean_db", None),
        "pacing_plan": getattr(res, "pacing_plan", {}),
        "story_arc_summary": getattr(res, "story_arc_summary", ""),
    }

    for existing in list(project.scenes):
        session.delete(existing)
    session.flush()
    beats = res.beats or [{"start_s": 0.0, "end_s": res.duration_s, "headline": res.title}]
    for idx, beat in enumerate(beats):
        role = "hook" if idx == 0 else ("cta" if idx == len(beats) - 1 else "body")
        start = float(beat.get("start_s") or 0.0)
        end = float(beat.get("end_s") or (start + res.duration_s / max(1, len(beats))))
        session.add(
            ProjectScene(
                project_id=project.id,
                scene_index=idx,
                role=role,
                narration_text=str(beat.get("narration") or beat.get("headline") or ""),
                on_screen_text=str(beat.get("headline") or "")[:300],
                visual_type="ai_video_slot",
                visual_query=str(brief.get("title") or project.title)[:300],
                visual_prompt=str(beat.get("layout") or beat.get("visual_hint") or ""),
                asset_path=str(res.output_path),
                asset_source=f"animation_crew:{res.engine_style}"[:60],
                asset_license="Original Pure-Code Animation (OrbitReel Engine)",
                asset_attribution=f"Animation Story · {res.engine_style}"[:300],
                sfx_cue=str(beat.get("sfx_cue") or "none")[:40],
                duration_s=max(1.0, end - start),
            )
        )
    session.commit()
    session.refresh(project, ["scenes"])

    compliance = ScriptComplianceVerdict(
        safety_score=100,
        quality_score=int(round(res.final_score * 10)),
        policy_flags=[],
        decision="passed",
        reasoning=(
            f"Lão Canh Mũi ĐẠT {res.final_score:.1f}/10 sau {len(res.gatekeeper_history)} vòng "
            f"({res.engine_style})."
        ),
    )
    session.add(
        EditorialAudit(
            project_id=project.id,
            stage="script",
            topic_score=int(round(res.final_score * 10)),
            rpm_score=0,
            safety_score=100,
            policy_flags=[],
            decision="passed",
            reasoning=compliance.reasoning,
        )
    )
    session.commit()
    done = _finalize_project_output(
        session=session,
        project=project,
        channel=channel,
        settings=settings,
        output_path=res.output_path,
        thumbnail_path=res.thumbnail_path,
        duration_s=res.duration_s,
        expected_w=res.width,
        expected_h=res.height,
        expected_duration_s=res.duration_s,
        compliance=compliance,
        music=None,
    )
    if story is not None:
        story.status = StoryStatus.DONE.value
        story.last_score = float(res.final_score)
        story.project_id = project.id
        session.commit()
    return done


def process_project(
    project_id: int,
    resume_after_script: bool = False,
    session_factory=None,
) -> ProductionProject | None:
    """Execute the Studio state machine for a ProductionProject."""
    factory = session_factory or SessionLocal
    session: Session = factory()
    try:
        project = session.get(ProductionProject, project_id)
        if project is None:
            logger.warning("Studio project %s not found", project_id)
            return None

        channel = session.get(Channel, project.channel_id)
        if channel is None:
            raise ValueError(f"Kênh {project.channel_id} không tồn tại")

        settings = get_settings()
        project.error = None
        compliance: ScriptComplianceVerdict | None = None

        if project.content_type == "physics_asmr":
            return _process_physics_asmr_project(session, project, channel, settings)
        if project.content_type == "ai_visual_story":
            return _process_ai_visual_story_project(session, project, channel, settings)
        if project.content_type == "explainer_3d":
            return _process_explainer_3d_project(session, project, channel, settings)
        if project.content_type == "animation_story":
            return _process_animation_story_project(session, project, channel, settings)

        if not resume_after_script:
            brief_dict = project.brief_json or {}
            monetization_cfg = channel.monetization_config or {}
            monetization_cta = str(
                brief_dict.get("monetization_cta")
                or monetization_cfg.get("cta_text")
                or monetization_cfg.get("cta_url")
                or ""
            ).strip()
            chapters_meta: list[dict[str, Any]] = []

            if project.content_type == "healing_random":
                project.status = ProjectStatus.SCRIPTING.value
                project.progress = 15
                session.commit()

                avoid = _recent_healing_themes(session, project.id)
                dur_s = int(brief_dict.get("duration_s") or 28)
                storyboard = generate_random_healing_storyboard(
                    aspect_ratio=project.aspect_ratio,
                    language=project.language,
                    duration_s=dur_s,
                    avoid_themes=avoid,
                )
                project.title = storyboard.title
                project.audience_analysis = {
                    "theme": storyboard.theme,
                    "tone": "tĩnh lặng, chữa lành, sâu lắng",
                }
            elif project.content_type == "trend_video":
                project.status = ProjectStatus.SCRIPTING.value
                project.progress = 20
                session.commit()

                topic_title = str(brief_dict.get("topic_title") or project.title or "Xu hướng")
                topic_summary = str(brief_dict.get("topic_summary") or "")
                dur_s = int(brief_dict.get("duration_s") or channel.duration_s or 35)
                storyboard = generate_trend_storyboard(
                    topic_title=topic_title,
                    topic_summary=topic_summary,
                    aspect_ratio=project.aspect_ratio,
                    language=project.language,
                    duration_s=dur_s,
                )
                if not project.title.strip() or project.title == topic_title:
                    project.title = storyboard.title[:200]
                project.audience_analysis = {
                    "topic_title": topic_title,
                    "topic_summary": topic_summary,
                    "tone": "thời sự, súc tích, dễ hiểu",
                }
            elif project.content_type == "longform_video":
                project.status = ProjectStatus.SCRIPTING.value
                project.progress = 20
                session.commit()

                topic_title = str(
                    brief_dict.get("master_topic")
                    or brief_dict.get("topic_title")
                    or project.title
                    or "Deep Dive"
                )
                topic_summary = str(brief_dict.get("topic_summary") or "")
                dur_s = int(brief_dict.get("duration_s") or 210)
                storyboard, chapters_meta = generate_longform_storyboard(
                    topic_title=topic_title,
                    topic_summary=topic_summary,
                    market_region=channel.market_region,
                    language=project.language,
                    niche=channel.niche,
                    duration_s=dur_s,
                    monetization_cta=monetization_cta,
                )
                if not project.title.strip() or project.title == topic_title:
                    project.title = storyboard.title[:200]
                project.audience_analysis = {
                    "topic_title": topic_title,
                    "topic_summary": topic_summary,
                    "market_region": channel.market_region,
                    "chapters": chapters_meta,
                }
            elif project.content_type == "localized_variant":
                project.status = ProjectStatus.SCRIPTING.value
                project.progress = 20
                session.commit()

                master_topic = str(
                    brief_dict.get("master_topic")
                    or brief_dict.get("topic_title")
                    or project.title
                    or "Creator Story"
                )
                topic_summary = str(brief_dict.get("topic_summary") or "")
                target_fmt = str(
                    brief_dict.get("target_format") or channel.target_format or "shorts"
                )
                dur_s = int(brief_dict.get("duration_s") or channel.duration_s or 35)
                storyboard = generate_localized_storyboard(
                    master_topic=master_topic,
                    topic_summary=topic_summary,
                    market_region=channel.market_region,
                    language=project.language,
                    niche=channel.niche,
                    aspect_ratio=project.aspect_ratio,
                    target_format=target_fmt,
                    duration_s=dur_s,
                    monetization_cta=monetization_cta,
                )
                if not project.title.strip() or project.title == master_topic:
                    project.title = storyboard.title[:200]
                project.audience_analysis = {
                    "master_topic": master_topic,
                    "topic_summary": topic_summary,
                    "market_region": channel.market_region,
                    "niche": channel.niche,
                }
            else:
                project.status = ProjectStatus.ANALYZING.value
                project.progress = 10
                session.commit()

                image_paths = [
                    Path(p) for p in (project.input_assets or []) if p and Path(str(p)).exists()
                ]
                analysis = analyze_product(
                    image_paths=image_paths,
                    brief=project.brief_json,
                    language=project.language,
                )
                project.audience_analysis = analysis.model_dump()

                project.status = ProjectStatus.SCRIPTING.value
                project.progress = 25
                session.commit()

                target_dur = int(brief_dict.get("duration_s") or channel.duration_s or 35)
                storyboard = generate_product_storyboard(
                    analysis=analysis,
                    brief=project.brief_json,
                    aspect_ratio=project.aspect_ratio,
                    language=project.language,
                    target_duration_s=target_dur,
                    num_input_images=max(1, len(image_paths)),
                )
                if not project.title.strip() or project.title in ("Video sản phẩm", "Dự án mới"):
                    project.title = storyboard.title

            # Layer 2 Editorial & Compliance Audit
            recent_titles = _recent_channel_titles(session, channel.id, project.id)
            compliance = audit_script_compliance(
                storyboard,
                language=project.language,
                market_region=channel.market_region,
                recent_titles=recent_titles,
            )
            session.add(
                EditorialAudit(
                    project_id=project.id,
                    stage="script",
                    topic_score=0,
                    rpm_score=0,
                    safety_score=compliance.safety_score,
                    policy_flags=list(compliance.policy_flags),
                    decision=compliance.decision,
                    reasoning=compliance.reasoning,
                )
            )

            social_dict = storyboard.social_package.model_dump()
            if chapters_meta:
                social_dict = _inject_chapter_timestamps(
                    social_dict, storyboard.scenes, chapters_meta
                )

            project.script_json = {
                "title": storyboard.title,
                "theme": storyboard.theme,
                "music_mood": storyboard.music_mood,
                "chapters": chapters_meta,
                "editorial_safety_score": compliance.safety_score,
                "editorial_decision": compliance.decision,
            }
            project.social_package = social_dict
            _save_scenes_from_storyboard(session, project, storyboard)

            if compliance.decision == "rejected":
                project.status = ProjectStatus.REJECTED.value
                project.error = compliance.reasoning
                project.qa_report = {
                    "passed": False,
                    "score": 0,
                    "editorial_safety_score": compliance.safety_score,
                    "editorial_decision": "rejected",
                    "policy_flags": list(compliance.policy_flags),
                    "checks": [],
                }
                session.commit()
                session.refresh(project)
                _ = list(project.scenes)
                return project

            session.commit()

            if project.approval_mode == ApprovalMode.REVIEW_SCRIPT.value:
                project.status = ProjectStatus.AWAITING_SCRIPT_APPROVAL.value
                project.progress = 35
                session.commit()
                session.refresh(project)
                _ = list(project.scenes)
                return project

        session.refresh(project)
        if not project.scenes:
            raise ValueError("Dự án chưa có cảnh nào để sản xuất")

        if compliance is None:
            recent_titles = _recent_channel_titles(session, channel.id, project.id)
            compliance = audit_script_compliance(
                _storyboard_from_project(project),
                language=project.language,
                market_region=channel.market_region,
                recent_titles=recent_titles,
            )
            if compliance.decision == "rejected":
                project.status = ProjectStatus.REJECTED.value
                project.error = compliance.reasoning
                session.commit()
                session.refresh(project)
                _ = list(project.scenes)
                return project

        ex_clips, ex_music, ex_paths = _batch_exclusions(session, project)

        # Step 2: Asset sourcing
        project.status = ProjectStatus.SOURCING.value
        project.progress = 45
        session.commit()
        source_assets_for_project(session, project)
        session.refresh(project)
        _dedupe_batch_scene_clips(session, project, ex_clips, ex_paths)

        # Step 3: Per-scene TTS
        use_voice = (
            bool(project.voice_enabled)
            if project.voice_enabled is not None
            else (project.content_type != "healing_random")
        )
        project.voice_enabled = use_voice
        voice = channel.voice or default_voice_for_language(project.language)

        for scene in sorted(project.scenes, key=lambda s: s.scene_index):
            if use_voice and (scene.narration_text or "").strip():
                try:
                    tts_res = synthesize_tts_with_timings(
                        scene.narration_text.strip(),
                        voice=voice,
                    )
                    scene.tts_audio_path = str(tts_res.path)
                    scene.tts_duration_s = float(tts_res.duration_s)
                    scene.word_timings = list(tts_res.word_timings or [])
                except Exception as exc:
                    logger.warning(
                        "TTS cảnh %s thất bại, tiếp tục không giọng: %s",
                        scene.scene_index,
                        exc,
                    )
                    scene.tts_audio_path = None
                    scene.tts_duration_s = 0.0
                    scene.word_timings = []
            else:
                scene.tts_audio_path = None
                scene.tts_duration_s = 0.0
                scene.word_timings = []

        project.progress = 60
        session.commit()

        # Step 4: Pick music & ensure SFX
        ensure_default_sfx()
        desired_mood = (project.script_json or {}).get("music_mood") or (
            "healing" if project.content_type == "healing_random" else channel.music_mood
        )
        theme_str = str((project.script_json or {}).get("theme") or project.title or "")
        scene_queries = [s.visual_query for s in project.scenes if s.visual_query]
        music = _pick_studio_music(
            session,
            desired_mood,
            theme=theme_str,
            queries=scene_queries,
            exclude_music_ids=ex_music,
        )
        project.music_id = music.id if music else None

        # Step 5: Render multi-scene video
        project.status = ProjectStatus.RENDERING.value
        project.progress = 70
        session.commit()

        render_res = render_project_video(project, channel, music)

        # Step 6: QA verification + Layer 3 Smart Auto-Approval Gate
        project.status = ProjectStatus.QA_CHECKING.value
        project.progress = 90
        session.commit()

        expected_dur = render_res.duration_s
        if render_res.scene_timings:
            last_t = render_res.scene_timings[-1]
            expected_dur = float(last_t["start_s"]) + float(last_t["duration_s"])

        return _finalize_project_output(
            session=session,
            project=project,
            channel=channel,
            settings=settings,
            output_path=render_res.output_path,
            thumbnail_path=render_res.thumbnail_path,
            duration_s=render_res.duration_s,
            expected_w=render_res.width,
            expected_h=render_res.height,
            expected_duration_s=expected_dur,
            compliance=compliance,
            music=music,
        )

    except Exception as exc:
        session.rollback()
        logger.exception("Studio project %s thất bại: %s", project_id, exc)
        failed = session.get(ProductionProject, project_id)
        if failed is not None:
            failed.status = ProjectStatus.FAILED.value
            failed.error = str(exc)
            session.commit()
            session.refresh(failed)
            return failed
        return None
    finally:
        session.close()


def _studio_worker_loop() -> None:
    logger.info("Studio worker started")
    while not _studio_shutdown:
        try:
            project_id, resume_after_script = _studio_queue.get(timeout=0.5)
        except Empty:
            continue
        try:
            process_project(project_id, resume_after_script=resume_after_script)
        finally:
            _studio_queue.task_done()
    logger.info("Studio worker stopped")


def start_studio_worker() -> None:
    global _studio_thread, _studio_shutdown
    if _studio_thread and _studio_thread.is_alive():
        return
    _studio_shutdown = False
    _studio_thread = threading.Thread(
        target=_studio_worker_loop,
        daemon=True,
        name="studio-worker",
    )
    _studio_thread.start()


def stop_studio_worker() -> None:
    global _studio_thread, _studio_shutdown
    _studio_shutdown = True
    if _studio_thread:
        _studio_thread.join(timeout=5.0)
        _studio_thread = None


def enqueue_project(project_id: int, resume_after_script: bool = False) -> None:
    _studio_queue.put((project_id, resume_after_script))


def _resolve_target_channel(session: Session, channel_id: int | None) -> Channel:
    if channel_id:
        channel = session.get(Channel, channel_id)
        if channel is None:
            raise ValueError(f"Không tìm thấy kênh #{channel_id}")
        return channel
    channel = session.scalar(
        select(Channel).where(Channel.active.is_(True)).order_by(Channel.id.asc()).limit(1)
    )
    if channel is None:
        channel = session.scalar(select(Channel).order_by(Channel.id.asc()).limit(1))
    if channel is None:
        raise ValueError("Chưa có kênh nào trong hệ thống")
    return channel


def _parse_inbox_brief(folder: Path) -> dict[str, Any]:
    brief_json_path = folder / "brief.json"
    if brief_json_path.is_file():
        try:
            loaded = json.loads(brief_json_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return loaded
        except Exception as exc:
            logger.warning("Không đọc được %s: %s", brief_json_path, exc)

    brief_txt_path = folder / "brief.txt"
    if brief_txt_path.is_file():
        lines = [
            line.strip()
            for line in brief_txt_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if lines:
            return {
                "product_name": lines[0][:120],
                "highlights": "\n".join(lines[1:]) if len(lines) > 1 else lines[0],
            }
    return {"product_name": folder.name.replace("_", " ").replace("-", " ").title()}


def scan_inbox_folder(
    session: Session,
    channel_id: int | None = None,
    auto_run: bool = True,
) -> dict[str, Any]:
    """Scan inbox/<subfolder>/ for product images + brief.txt/brief.json and import projects."""
    settings = get_settings()
    inbox_dir = Path(getattr(settings, "inbox_dir", settings.data_dir.parent / "inbox"))
    inbox_dir.mkdir(parents=True, exist_ok=True)

    imported: list[ProductionProject] = []
    skipped = 0

    for subfolder in sorted(inbox_dir.iterdir()):
        if not subfolder.is_dir():
            continue
        marker = subfolder / ".imported"
        if marker.exists():
            skipped += 1
            continue

        images = sorted(
            p
            for p in subfolder.iterdir()
            if p.is_file() and p.suffix.lower() in _IMAGE_EXTS and p.stat().st_size > 0
        )[:10]
        if not images:
            skipped += 1
            continue

        brief = _parse_inbox_brief(subfolder)
        target_ch = _resolve_target_channel(
            session,
            int(brief["channel_id"]) if brief.get("channel_id") else channel_id,
        )
        title = str(brief.get("title") or brief.get("product_name") or subfolder.name).strip()[:200]
        aspect_ratio = str(brief.get("aspect_ratio") or target_ch.aspect_ratio or "9:16")
        language = str(brief.get("language") or target_ch.language or "vi")
        approval_mode = str(
            brief.get("approval_mode")
            or target_ch.approval_mode
            or ApprovalMode.REVIEW_OUTPUT.value
        )

        project = ProductionProject(
            channel_id=target_ch.id,
            title=title,
            content_type="product_affiliate",
            source_mode="inbox",
            status=ProjectStatus.DRAFT.value,
            progress=0,
            language=language,
            aspect_ratio=aspect_ratio,
            approval_mode=approval_mode,
            voice_enabled=True,
            brief_json=brief,
            input_assets=[],
        )
        session.add(project)
        session.flush()

        base_assets = Path(getattr(settings, "project_assets_dir", settings.cache_dir / "projects"))
        dest_dir = base_assets / str(project.id) / "inputs"
        dest_dir.mkdir(parents=True, exist_ok=True)
        copied_paths: list[str] = []
        for idx, src in enumerate(images):
            dest = dest_dir / f"input_{idx}{src.suffix.lower()}"
            shutil.copy2(src, dest)
            copied_paths.append(str(dest))

        project.input_assets = copied_paths
        session.commit()
        session.refresh(project)

        marker.write_text(
            json.dumps(
                {
                    "project_id": project.id,
                    "imported_at": datetime.utcnow().isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        imported.append(project)
        if auto_run:
            enqueue_project(project.id)

    return {
        "imported": len(imported),
        "skipped": skipped,
        "projects": imported,
    }


def run_automation_rule(rule_id: int, session_factory=None) -> dict[str, Any]:
    """Execute one AutomationRule run (healing_random, inbox_watch, product_queue, trend_video)."""
    from app.services.scheduler import compute_next_fire_time
    from app.services.trends import discover_and_store_trends

    factory = session_factory or SessionLocal
    session: Session = factory()
    try:
        rule = session.get(AutomationRule, rule_id)
        if rule is None:
            return {
                "rule_id": rule_id,
                "status": "skipped",
                "created_count": 0,
                "project_ids": [],
                "detail": "Không tìm thấy quy tắc",
            }

        channel = session.get(Channel, rule.channel_id)
        if channel is None:
            raise ValueError(f"Kênh #{rule.channel_id} không tồn tại")

        created_projects: list[ProductionProject] = []
        count_target = max(1, int(rule.videos_per_run or 1))
        cfg = rule.config_json or {}

        if rule.kind == AutomationKind.HEALING_RANDOM.value:
            for _ in range(count_target):
                p = ProductionProject(
                    channel_id=channel.id,
                    title="Healing ngẫu nhiên",
                    content_type="healing_random",
                    source_mode="automation",
                    status=ProjectStatus.DRAFT.value,
                    progress=0,
                    language=rule.language,
                    aspect_ratio=rule.aspect_ratio,
                    approval_mode=rule.approval_mode,
                    voice_enabled=rule.voice_enabled,
                    brief_json={"duration_s": int(cfg.get("duration_s", 28))},
                    input_assets=[],
                )
                session.add(p)
                session.flush()
                created_projects.append(p)
            session.commit()
            for p in created_projects:
                enqueue_project(p.id)

        elif rule.kind == AutomationKind.PHYSICS_ASMR.value:
            for _ in range(count_target):
                p = ProductionProject(
                    channel_id=channel.id,
                    title="2D Physics ASMR",
                    content_type="physics_asmr",
                    source_mode="automation",
                    status=ProjectStatus.DRAFT.value,
                    progress=0,
                    language=rule.language,
                    aspect_ratio=rule.aspect_ratio,
                    approval_mode=rule.approval_mode,
                    voice_enabled=False,
                    brief_json={
                        "mode": str(cfg.get("mode") or "auto"),
                        "duration_s": int(cfg.get("duration_s", 32)),
                        "palette": str(cfg.get("palette") or ""),
                        "scale": str(cfg.get("scale") or ""),
                        "map_variant": str(cfg.get("map_variant") or "auto"),
                        "melody": str(cfg.get("melody") or "auto"),
                    },
                    input_assets=[],
                )
                session.add(p)
                session.flush()
                created_projects.append(p)
            session.commit()
            for p in created_projects:
                enqueue_project(p.id)

        elif rule.kind == AutomationKind.AI_VISUAL_STORY.value:
            for _ in range(count_target):
                topic_str = str(cfg.get("topic") or "").strip()
                arch_str = str(cfg.get("archetype") or "auto").strip()
                voice_val = (
                    bool(cfg["voice_enabled"])
                    if cfg.get("voice_enabled") is not None
                    else rule.voice_enabled
                )
                p = ProductionProject(
                    channel_id=channel.id,
                    title=f"AI Story · {topic_str[:80] or arch_str}"[:200],
                    content_type="ai_visual_story",
                    source_mode="automation",
                    status=ProjectStatus.DRAFT.value,
                    progress=0,
                    language=rule.language,
                    aspect_ratio=rule.aspect_ratio,
                    approval_mode=rule.approval_mode,
                    voice_enabled=voice_val,
                    brief_json={
                        "topic": topic_str,
                        "archetype": arch_str,
                        "use_flow": bool(cfg.get("use_flow", True)),
                        "seamless_video_chain": bool(cfg.get("seamless_video_chain", True)),
                        "voice_enabled": voice_val,
                        "duration_s": int(cfg.get("duration_s", 32)),
                    },
                    input_assets=[],
                )
                session.add(p)
                session.flush()
                created_projects.append(p)
            session.commit()
            for p in created_projects:
                enqueue_project(p.id)

        elif rule.kind == AutomationKind.EXPLAINER_3D.value:
            for _ in range(count_target):
                topic_str = str(cfg.get("topic") or "").strip()
                style_str = str(cfg.get("style_slug") or "auto").strip() or "auto"
                ref_url = str(cfg.get("reference_url") or "").strip()
                voice_val = (
                    bool(cfg["voice_enabled"])
                    if cfg.get("voice_enabled") is not None
                    else rule.voice_enabled
                )
                default_dur = 90 if (rule.aspect_ratio or "16:9") == "16:9" else 45
                p = ProductionProject(
                    channel_id=channel.id,
                    title=(
                        f"Explainer 3D · {topic_str[:80]}"
                        if topic_str
                        else f"Explainer 3D · {style_str}"
                    )[:200],
                    content_type="explainer_3d",
                    source_mode="automation",
                    status=ProjectStatus.DRAFT.value,
                    progress=0,
                    language=rule.language,
                    aspect_ratio=rule.aspect_ratio,
                    approval_mode=rule.approval_mode,
                    voice_enabled=voice_val,
                    brief_json={
                        "topic": topic_str,
                        "style_slug": style_str,
                        "reference_url": ref_url,
                        "duration_s": int(cfg.get("duration_s", default_dur)),
                        "fps": int(cfg.get("fps", 30)),
                        "voice_enabled": voice_val,
                    },
                    input_assets=[],
                )
                session.add(p)
                session.flush()
                created_projects.append(p)
            session.commit()
            for p in created_projects:
                enqueue_project(p.id)

        elif rule.kind == AutomationKind.STORYBOOK_FACTORY.value:
            from app.models.storybook import StorybookEntry, StoryStatus
            from app.services.storybook import discover_storybook_ideas, ensure_starter_stories

            ensure_starter_stories(session)
            for _ in range(count_target):
                stmt = (
                    select(StorybookEntry)
                    .where(StorybookEntry.status == StoryStatus.QUEUED.value)
                    .order_by(StorybookEntry.priority.desc(), StorybookEntry.id.asc())
                )
                if cfg.get("engine_style"):
                    stmt = stmt.where(StorybookEntry.engine_style == str(cfg["engine_style"]))
                story = session.scalars(stmt).first()
                if story is None:
                    discover_storybook_ideas(
                        session,
                        language=rule.language,
                        engine_style=str(cfg.get("engine_style") or "sketchbook_2d"),
                        count=5,
                        channel_id=channel.id,
                    )
                    session.commit()
                    story = session.scalars(stmt).first()
                if story is None:
                    break
                p = ProductionProject(
                    channel_id=channel.id,
                    title=f"Animation Story · {story.title}"[:200],
                    content_type="animation_story",
                    source_mode="automation",
                    status=ProjectStatus.DRAFT.value,
                    progress=0,
                    language=story.language or rule.language,
                    aspect_ratio=story.aspect_ratio or rule.aspect_ratio,
                    approval_mode=rule.approval_mode,
                    voice_enabled=rule.voice_enabled,
                    brief_json=build_story_brief(story),
                    input_assets=[],
                )
                session.add(p)
                session.flush()
                story.status = StoryStatus.IN_PROGRESS.value
                story.project_id = p.id
                created_projects.append(p)
            session.commit()
            for p in created_projects:
                enqueue_project(p.id)

        elif rule.kind == AutomationKind.INBOX_WATCH.value:
            scan_res = scan_inbox_folder(session, channel_id=channel.id, auto_run=True)
            created_projects.extend(scan_res["projects"])

        elif rule.kind == AutomationKind.PRODUCT_QUEUE.value:
            items = session.scalars(
                select(ProductQueueItem)
                .where(ProductQueueItem.status == QueueItemStatus.QUEUED.value)
                .order_by(ProductQueueItem.priority.desc(), ProductQueueItem.id.asc())
                .limit(count_target)
            ).all()
            for item in items:
                p = ProductionProject(
                    channel_id=item.channel_id or channel.id,
                    title=item.product_name[:200],
                    content_type="product_affiliate",
                    source_mode="automation",
                    status=ProjectStatus.DRAFT.value,
                    progress=0,
                    language=rule.language,
                    aspect_ratio=rule.aspect_ratio,
                    approval_mode=rule.approval_mode,
                    voice_enabled=True if rule.voice_enabled is None else rule.voice_enabled,
                    brief_json={
                        "product_name": item.product_name,
                        "price": item.price,
                        "highlights": item.highlights,
                        "product_url": item.product_url,
                        "duration_s": int(cfg.get("duration_s", 35)),
                    },
                    input_assets=list(item.image_paths or []),
                )
                session.add(p)
                session.flush()
                item.project_id = p.id
                item.status = QueueItemStatus.DONE.value
                item.error = None
                created_projects.append(p)
            session.commit()
            for p in created_projects:
                enqueue_project(p.id)

        elif rule.kind == AutomationKind.TREND_VIDEO.value:
            regions = tuple(cfg.get("regions") or (channel.market_region or "VN",))
            topics = session.scalars(
                select(TrendTopic)
                .where(
                    TrendTopic.status == TrendStatus.NEW.value,
                    TrendTopic.region.in_(regions),
                )
                .order_by(TrendTopic.score.desc(), TrendTopic.id.desc())
                .limit(count_target)
            ).all()
            if len(topics) < count_target:
                include_rss = bool(cfg.get("include_rss", True))
                discover_and_store_trends(
                    session,
                    regions=regions,
                    include_rss=include_rss,
                    limit_per_source=10,
                )
                topics = session.scalars(
                    select(TrendTopic)
                    .where(
                        TrendTopic.status == TrendStatus.NEW.value,
                        TrendTopic.region.in_(regions),
                    )
                    .order_by(TrendTopic.score.desc(), TrendTopic.id.desc())
                    .limit(count_target)
                ).all()

            for topic in topics:
                p = ProductionProject(
                    channel_id=channel.id,
                    title=topic.title[:200],
                    content_type="trend_video",
                    source_mode="automation",
                    status=ProjectStatus.DRAFT.value,
                    progress=0,
                    language=rule.language,
                    aspect_ratio=rule.aspect_ratio,
                    approval_mode=rule.approval_mode,
                    voice_enabled=rule.voice_enabled,
                    brief_json={
                        "topic_id": topic.id,
                        "topic_title": topic.title,
                        "topic_summary": topic.summary,
                        "topic_url": topic.url,
                        "duration_s": int(cfg.get("duration_s", 35)),
                    },
                    input_assets=[],
                )
                session.add(p)
                session.flush()
                topic.project_id = p.id
                topic.status = TrendStatus.PRODUCED.value
                created_projects.append(p)
            session.commit()
            for p in created_projects:
                enqueue_project(p.id)

        else:
            raise ValueError(f"Loại automation không hỗ trợ: {rule.kind}")

        rule.last_run_at = datetime.utcnow()
        rule.next_run_at = compute_next_fire_time(rule.cron)
        rule.last_status = "success"
        rule.last_error = None
        session.commit()

        project_ids = [p.id for p in created_projects]
        return {
            "rule_id": rule.id,
            "status": "success",
            "created_count": len(project_ids),
            "project_ids": project_ids,
            "detail": f"Đã tạo {len(project_ids)} dự án từ quy tắc '{rule.name}'",
        }
    except Exception as exc:
        session.rollback()
        logger.exception("run_automation_rule(%s) failed: %s", rule_id, exc)
        failed_rule = session.get(AutomationRule, rule_id)
        if failed_rule is not None:
            failed_rule.last_run_at = datetime.utcnow()
            failed_rule.last_status = "failed"
            failed_rule.last_error = str(exc)
            session.commit()
        return {
            "rule_id": rule_id,
            "status": "failed",
            "created_count": 0,
            "project_ids": [],
            "detail": str(exc),
        }
    finally:
        session.close()


def create_localized_batch(
    session: Session,
    master_topic: str,
    topic_summary: str,
    channel_ids: list[int],
    target_format: str = "shorts",
    auto_run: bool = True,
) -> list[ProductionProject]:
    """Create localized multi-market project variants (US/JP/VN) sharing a batch_id."""
    batch_id = uuid.uuid4().hex[:10]
    fmt = (target_format or "shorts").strip().lower()
    created: list[ProductionProject] = []

    for cid in dict.fromkeys(channel_ids):
        channel = session.get(Channel, cid)
        if channel is None:
            continue

        if fmt == "longform":
            aspect_ratio = "16:9"
            content_type = "longform_video"
            duration_s = 210
        elif fmt == "hybrid" and (channel.target_format or "").lower() == "longform":
            aspect_ratio = "16:9"
            content_type = "longform_video"
            duration_s = 210
        else:
            aspect_ratio = channel.aspect_ratio or "9:16"
            content_type = "localized_variant"
            duration_s = int(channel.duration_s or 35)

        m_cfg = channel.monetization_config or {}
        cta = str(m_cfg.get("cta_text") or m_cfg.get("cta_url") or "").strip()

        proj = ProductionProject(
            channel_id=channel.id,
            title=master_topic.strip()[:200],
            content_type=content_type,
            source_mode="localize_batch",
            status=ProjectStatus.DRAFT.value,
            progress=0,
            language=channel.language or "vi",
            aspect_ratio=aspect_ratio,
            approval_mode=channel.approval_mode or ApprovalMode.REVIEW_OUTPUT.value,
            voice_enabled=True,
            brief_json={
                "master_topic": master_topic.strip(),
                "topic_summary": (topic_summary or "").strip(),
                "target_format": fmt,
                "duration_s": duration_s,
                "batch_id": batch_id,
                "monetization_cta": cta,
                "exclude_clip_ids": [],
                "exclude_music_ids": [],
            },
            input_assets=[],
        )
        session.add(proj)
        created.append(proj)

    if created:
        session.commit()
        for proj in created:
            session.refresh(proj)
            if auto_run:
                enqueue_project(proj.id)

    return created
