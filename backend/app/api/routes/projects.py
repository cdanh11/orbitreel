"""API routes for AI Studio projects (Product-to-Video & Zero-Input Random Healing)."""

from __future__ import annotations

import logging
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.db import get_session
from app.core.security import require_api_key
from app.models import (
    ApprovalMode,
    Channel,
    EditorialAudit,
    Output,
    OutputStatus,
    ProductionProject,
    ProjectScene,
    ProjectStatus,
)
from app.providers.explainer_catalog import (
    ExplainerStyleInfo,
    get_explainer_engine_status,
    load_explainer_catalog,
)
from app.providers.google_flow import check_flow_status
from app.providers.youtube_radar import BenchmarkVideoIdea, fetch_benchmark_rss_ideas
from app.services.studio import enqueue_project, scan_inbox_folder

router = APIRouter(prefix="/projects", tags=["projects"])

logger = logging.getLogger(__name__)

_ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
_ALLOWED_ASSET_EXTS = _ALLOWED_IMAGE_EXTS | {".mp4", ".mov", ".webm", ".mkv"}
_VALID_ASPECTS = {"9:16", "16:9", "1:1"}
_VALID_APPROVAL_MODES = {m.value for m in ApprovalMode}


class ProjectSceneOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    scene_index: int
    role: str
    narration_text: str
    on_screen_text: str
    overlay_badge: dict[str, Any] | None
    visual_type: str
    visual_query: str
    visual_prompt: str
    preferred_input_index: int | None
    asset_path: str | None
    asset_url: str | None = None
    asset_source: str | None
    asset_license: str | None
    asset_attribution: str | None
    motion_effect: str
    transition_in: str
    sfx_cue: str
    tts_audio_path: str | None
    tts_duration_s: float
    word_timings: list[Any]
    duration_s: float


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int
    channel_name: str = "—"
    title: str
    content_type: str
    source_mode: str
    status: str
    progress: int
    language: str
    aspect_ratio: str
    approval_mode: str
    voice_enabled: bool | None
    brief_json: dict[str, Any]
    input_assets: list[Any]
    input_asset_urls: list[str] = Field(default_factory=list)
    audience_analysis: dict[str, Any]
    script_json: dict[str, Any]
    social_package: dict[str, Any]
    qa_report: dict[str, Any]
    output_id: int | None
    music_id: int | None
    media_url: str | None = None
    thumbnail_url: str | None = None
    error: str | None
    created_at: datetime
    updated_at: datetime
    scenes: list[ProjectSceneOut] = Field(default_factory=list)


class RandomHealingRequest(BaseModel):
    channel_id: int | None = None
    aspect_ratio: str = "9:16"
    language: str = "vi"
    voice_enabled: bool = False
    duration_s: int = Field(default=28, ge=10, le=90)
    approval_mode: str = ApprovalMode.REVIEW_OUTPUT.value
    auto_run: bool = True


class PhysicsASMRRequest(BaseModel):
    channel_id: int | None = None
    mode: str = "auto"
    aspect_ratio: str = "9:16"
    language: str = "en"
    duration_s: int = Field(default=32, ge=3, le=90)
    fps: int = Field(default=60, ge=15, le=60)
    palette: str = ""
    scale: str = ""
    hook_text: str = ""
    target_count: int = Field(default=1024, ge=32, le=2048)
    arena_shape: str = "circle"
    map_variant: str = "auto"
    melody: str = "auto"
    approval_mode: str = ApprovalMode.REVIEW_OUTPUT.value
    auto_run: bool = True


class AIStoryRequest(BaseModel):
    channel_id: int | None = None
    topic: str = ""
    archetype: str = "auto"
    language: str = "en"
    duration_s: int = Field(default=32, ge=10, le=240)
    voice_enabled: bool | None = None
    use_flow: bool = True
    seamless_video_chain: bool = True
    approval_mode: str = ApprovalMode.REVIEW_OUTPUT.value
    auto_run: bool = True


class Explainer3DRequest(BaseModel):
    channel_id: int | None = None
    topic: str = ""
    style_slug: str = "kurzgesagt-cosmos"
    reference_url: str = ""
    aspect_ratio: str = "16:9"
    duration_s: int = Field(default=60, ge=20, le=600)
    language: str | None = None
    voice_enabled: bool = True
    fps: int = Field(default=30, ge=15, le=60)
    approval_mode: str = ApprovalMode.REVIEW_OUTPUT.value
    auto_run: bool = True


class ScanInboxRequest(BaseModel):
    channel_id: int | None = None
    auto_run: bool = True


class ScanInboxResponse(BaseModel):
    imported: int
    skipped: int
    projects: list[ProjectOut]


class RunProjectRequest(BaseModel):
    resume_after_script: bool = False


class ScenePatchItem(BaseModel):
    id: int | None = None
    scene_index: int = Field(ge=0)
    role: str = "body"
    narration_text: str = ""
    on_screen_text: str = ""
    overlay_badge: dict[str, Any] | None = None
    visual_type: str = "stock_image"
    visual_query: str = ""
    visual_prompt: str = ""
    preferred_input_index: int | None = None
    motion_effect: str = "zoom_in"
    transition_in: str = "fade"
    sfx_cue: str = "none"
    duration_s: float = Field(default=5.0, ge=1.0, le=60.0)


class ScriptPatchRequest(BaseModel):
    title: str | None = None
    script_json: dict[str, Any] | None = None
    social_package: dict[str, Any] | None = None
    scenes: list[ScenePatchItem] | None = None


class RejectProjectRequest(BaseModel):
    reason: str = ""


class SatisfyingProduceRequest(BaseModel):
    channel_id: int
    preferred_variant: str | None = None
    seed: int | None = None
    width: int = Field(default=1080, ge=120, le=3840)
    height: int = Field(default=1920, ge=120, le=3840)
    fps: int = Field(default=60, ge=10, le=120)
    duration_s: float = Field(default=20.0, ge=1.0, le=120.0)


class SelectPackageRequest(BaseModel):
    option_index: int = Field(..., ge=0)


class HunterIngestRequest(BaseModel):
    platform: str = "web"
    url: str
    notes: str = ""
    title: str | None = None
    market: str = "US"


class HunterIntakeBriefRequest(BaseModel):
    channel_id: int
    brief: dict[str, Any]
    run_worker: bool = True
    width: int = Field(default=1080, ge=120, le=3840)
    height: int = Field(default=1920, ge=120, le=3840)
    fps: int = Field(default=60, ge=10, le=120)
    duration_s: float = Field(default=20.0, ge=1.0, le=120.0)


class HunterFeedbackRequest(BaseModel):
    brief_id: str = Field(..., min_length=1)
    decision: Literal["approved", "rejected"]
    reason: str = ""
    tags: list[str] = Field(default_factory=list)
    db_path: str | None = None


def _path_to_media_url(path_str: str | None) -> str | None:
    if not path_str:
        return None
    settings = get_settings()
    p = Path(path_str)
    for mount_prefix, base_dir in (
        ("/media/out", settings.out_dir),
        ("/media/cache", settings.cache_dir),
        ("/media/assets", settings.music_dir.parent),
    ):
        try:
            rel = p.resolve().relative_to(base_dir.resolve())
            return f"{mount_prefix}/{rel.as_posix()}"
        except Exception:
            continue
    norm = path_str.replace("\\", "/")
    for marker, mount_prefix in (
        ("/out/", "/media/out/"),
        ("/cache/", "/media/cache/"),
        ("/assets/", "/media/assets/"),
    ):
        idx = norm.rfind(marker)
        if idx != -1:
            return mount_prefix + norm[idx + len(marker) :]
    return None


def _to_project_out(
    project: ProductionProject,
    session: Session,
    include_scenes: bool = True,
) -> ProjectOut:
    channel = session.get(Channel, project.channel_id)
    media_url: str | None = None
    thumbnail_url: str | None = None
    if project.output_id:
        output = session.get(Output, project.output_id)
        if output:
            media_url = _path_to_media_url(output.path)
            thumbnail_url = _path_to_media_url(output.thumbnail_path)

    input_asset_urls = [
        url
        for item in (project.input_assets or [])
        if (url := _path_to_media_url(str(item))) is not None
    ]

    scene_outs: list[ProjectSceneOut] = []
    if include_scenes:
        for s in sorted(project.scenes or [], key=lambda sc: sc.scene_index):
            s_out = ProjectSceneOut.model_validate(s)
            s_out.asset_url = _path_to_media_url(s.asset_path)
            scene_outs.append(s_out)

    return ProjectOut(
        id=project.id,
        channel_id=project.channel_id,
        channel_name=channel.name if channel else "—",
        title=project.title,
        content_type=project.content_type,
        source_mode=project.source_mode,
        status=project.status,
        progress=project.progress,
        language=project.language,
        aspect_ratio=project.aspect_ratio,
        approval_mode=project.approval_mode,
        voice_enabled=project.voice_enabled,
        brief_json=project.brief_json or {},
        input_assets=project.input_assets or [],
        input_asset_urls=input_asset_urls,
        audience_analysis=project.audience_analysis or {},
        script_json=project.script_json or {},
        social_package=project.social_package or {},
        qa_report=project.qa_report or {},
        output_id=project.output_id,
        music_id=project.music_id,
        media_url=media_url,
        thumbnail_url=thumbnail_url,
        error=project.error,
        created_at=project.created_at,
        updated_at=project.updated_at,
        scenes=scene_outs,
    )


def _resolve_channel(session: Session, channel_id: int | None) -> Channel:
    if channel_id is not None:
        channel = session.get(Channel, channel_id)
        if channel is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy kênh")
        return channel
    channel = session.scalar(
        select(Channel).where(Channel.active.is_(True)).order_by(Channel.id.asc()).limit(1)
    )
    if channel is None:
        channel = session.scalar(select(Channel).order_by(Channel.id.asc()).limit(1))
    if channel is None:
        raise HTTPException(status_code=422, detail="Chưa có kênh nào để gắn dự án")
    return channel


@router.get("", response_model=list[ProjectOut])
def list_projects(
    channel_id: int | None = Query(None),
    status: str | None = Query(None),
    content_type: str | None = Query(None),
    session: Session = Depends(get_session),
) -> list[ProjectOut]:
    stmt = select(ProductionProject).order_by(ProductionProject.id.desc())
    if channel_id:
        stmt = stmt.where(ProductionProject.channel_id == channel_id)
    if status:
        stmt = stmt.where(ProductionProject.status == status)
    if content_type:
        stmt = stmt.where(ProductionProject.content_type == content_type)
    rows = session.scalars(stmt).all()
    return [_to_project_out(p, session, include_scenes=False) for p in rows]


@router.post("", response_model=ProjectOut, status_code=201)
async def create_product_project(
    channel_id: Annotated[int | None, Form()] = None,
    title: Annotated[str, Form()] = "",
    product_name: Annotated[str, Form()] = "",
    price: Annotated[str, Form()] = "",
    highlights: Annotated[str, Form()] = "",
    product_url: Annotated[str, Form()] = "",
    aspect_ratio: Annotated[str, Form()] = "9:16",
    language: Annotated[str, Form()] = "vi",
    approval_mode: Annotated[str, Form()] = ApprovalMode.REVIEW_OUTPUT.value,
    voice_enabled: Annotated[bool | None, Form()] = None,
    auto_run: Annotated[bool, Form()] = True,
    files: Annotated[list[UploadFile] | None, File()] = None,
    session: Session = Depends(get_session),
) -> ProjectOut:
    upload_list = [f for f in (files or []) if f.filename]
    if len(upload_list) > 10:
        raise HTTPException(status_code=422, detail="Tối đa 10 ảnh sản phẩm cho mỗi dự án")
    if len(upload_list) == 0 and not product_url.strip():
        raise HTTPException(
            status_code=422,
            detail="Cần tải lên 1–10 ảnh sản phẩm hoặc nhập link sản phẩm",
        )
    if aspect_ratio not in _VALID_ASPECTS:
        raise HTTPException(status_code=422, detail=f"Khung hình không hợp lệ: {aspect_ratio}")
    if approval_mode not in _VALID_APPROVAL_MODES:
        raise HTTPException(status_code=422, detail=f"Chế độ duyệt không hợp lệ: {approval_mode}")

    for up in upload_list:
        ext = Path(up.filename or "").suffix.lower()
        if ext not in _ALLOWED_IMAGE_EXTS:
            raise HTTPException(
                status_code=422,
                detail=f"Định dạng ảnh không hỗ trợ: {up.filename}",
            )

    channel = _resolve_channel(session, channel_id)
    resolved_title = (title or product_name or "Video sản phẩm").strip()[:200]
    brief = {
        "product_name": product_name.strip() or resolved_title,
        "price": price.strip(),
        "highlights": highlights.strip(),
        "product_url": product_url.strip(),
    }

    project = ProductionProject(
        channel_id=channel.id,
        title=resolved_title,
        content_type="product_affiliate",
        source_mode="ui",
        status=ProjectStatus.DRAFT.value,
        progress=0,
        language=language,
        aspect_ratio=aspect_ratio,
        approval_mode=approval_mode,
        voice_enabled=True if voice_enabled is None else voice_enabled,
        brief_json=brief,
        input_assets=[],
    )
    session.add(project)
    session.flush()

    settings = get_settings()
    base_assets = Path(getattr(settings, "project_assets_dir", settings.cache_dir / "projects"))
    inputs_dir = base_assets / str(project.id) / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)

    saved_paths: list[str] = []
    for idx, up in enumerate(upload_list):
        ext = Path(up.filename or "image.jpg").suffix.lower() or ".jpg"
        dest = inputs_dir / f"input_{idx}_{uuid.uuid4().hex[:6]}{ext}"
        with dest.open("wb") as fp:
            shutil.copyfileobj(up.file, fp)
        saved_paths.append(str(dest))

    project.input_assets = saved_paths
    session.commit()
    session.refresh(project)

    if auto_run:
        enqueue_project(project.id)

    return _to_project_out(project, session)


@router.post("/random-healing", response_model=ProjectOut, status_code=201)
def create_random_healing_project(
    payload: RandomHealingRequest | None = None,
    session: Session = Depends(get_session),
) -> ProjectOut:
    req = payload or RandomHealingRequest()
    if req.aspect_ratio not in _VALID_ASPECTS:
        raise HTTPException(status_code=422, detail=f"Khung hình không hợp lệ: {req.aspect_ratio}")
    if req.approval_mode not in _VALID_APPROVAL_MODES:
        raise HTTPException(
            status_code=422, detail=f"Chế độ duyệt không hợp lệ: {req.approval_mode}"
        )

    channel = _resolve_channel(session, req.channel_id)
    project = ProductionProject(
        channel_id=channel.id,
        title="Healing ngẫu nhiên",
        content_type="healing_random",
        source_mode="quick_healing",
        status=ProjectStatus.DRAFT.value,
        progress=0,
        language=req.language,
        aspect_ratio=req.aspect_ratio,
        approval_mode=req.approval_mode,
        voice_enabled=req.voice_enabled,
        brief_json={"duration_s": req.duration_s},
        input_assets=[],
    )
    session.add(project)
    session.commit()
    session.refresh(project)

    if req.auto_run:
        enqueue_project(project.id)

    return _to_project_out(project, session)


@router.post("/physics-asmr", response_model=ProjectOut, status_code=201)
def create_physics_asmr_project(
    payload: PhysicsASMRRequest | None = None,
    session: Session = Depends(get_session),
) -> ProjectOut:
    req = payload or PhysicsASMRRequest()
    if req.aspect_ratio not in _VALID_ASPECTS:
        raise HTTPException(status_code=422, detail=f"Khung hình không hợp lệ: {req.aspect_ratio}")
    if req.approval_mode not in _VALID_APPROVAL_MODES:
        raise HTTPException(
            status_code=422, detail=f"Chế độ duyệt không hợp lệ: {req.approval_mode}"
        )

    channel = _resolve_channel(session, req.channel_id)
    project = ProductionProject(
        channel_id=channel.id,
        title=f"2D Physics ASMR · {req.mode}",
        content_type="physics_asmr",
        source_mode="physics_asmr",
        status=ProjectStatus.DRAFT.value,
        progress=0,
        language=req.language or channel.language or "en",
        aspect_ratio=req.aspect_ratio,
        approval_mode=req.approval_mode,
        voice_enabled=False,
        brief_json={
            "mode": req.mode,
            "duration_s": req.duration_s,
            "fps": req.fps,
            "palette": req.palette,
            "scale": req.scale,
            "hook_text": req.hook_text,
            "target_count": req.target_count,
            "arena_shape": req.arena_shape,
            "map_variant": req.map_variant,
            "melody": req.melody,
        },
        input_assets=[],
    )
    session.add(project)
    session.commit()
    session.refresh(project)

    if req.auto_run:
        enqueue_project(project.id)

    return _to_project_out(project, session)


@router.get("/flow-status")
def get_flow_status() -> dict[str, Any]:
    return check_flow_status()


@router.post("/ai-story", response_model=ProjectOut, status_code=201)
def create_ai_story_project(
    payload: AIStoryRequest | None = None,
    session: Session = Depends(get_session),
) -> ProjectOut:
    req = payload or AIStoryRequest()
    if req.approval_mode not in _VALID_APPROVAL_MODES:
        raise HTTPException(
            status_code=422, detail=f"Chế độ duyệt không hợp lệ: {req.approval_mode}"
        )

    channel = _resolve_channel(session, req.channel_id)
    title_topic = req.topic.strip()[:80]
    title = f"AI Story · {title_topic}" if title_topic else f"AI Story · {req.archetype}"
    project = ProductionProject(
        channel_id=channel.id,
        title=title[:200],
        content_type="ai_visual_story",
        source_mode="ai_visual_story",
        status=ProjectStatus.DRAFT.value,
        progress=0,
        language=req.language or channel.language or "en",
        aspect_ratio="9:16",
        approval_mode=req.approval_mode,
        voice_enabled=True if req.voice_enabled is None else bool(req.voice_enabled),
        brief_json={
            "topic": req.topic.strip(),
            "archetype": req.archetype,
            "duration_s": req.duration_s,
            "voice_enabled": req.voice_enabled,
            "use_flow": req.use_flow,
            "seamless_video_chain": req.seamless_video_chain,
        },
        input_assets=[],
    )
    session.add(project)
    session.commit()
    session.refresh(project)

    if req.auto_run:
        enqueue_project(project.id)

    return _to_project_out(project, session)


@router.get("/explainer-status")
def get_explainer_status() -> dict[str, Any]:
    return get_explainer_engine_status()


@router.get("/explainer-styles", response_model=list[ExplainerStyleInfo])
def list_explainer_styles(
    priority_only: bool = Query(False),
    category: str | None = Query(None),
) -> list[ExplainerStyleInfo]:
    styles = load_explainer_catalog()
    if priority_only:
        styles = [s for s in styles if s.is_priority_science]
    if category and category.strip():
        target_cat = category.strip().lower()
        styles = [s for s in styles if s.category.strip().lower() == target_cat]
    return styles


@router.get("/explainer-radar", response_model=list[BenchmarkVideoIdea])
def get_explainer_radar(
    limit: int = Query(12, ge=1, le=50),
) -> list[BenchmarkVideoIdea]:
    per_channel = max(1, min(5, (limit + 7) // 8))
    return fetch_benchmark_rss_ideas(limit_per_channel=per_channel)[:limit]


@router.post("/explainer-3d", response_model=ProjectOut, status_code=201)
def create_explainer_3d_project(
    payload: Explainer3DRequest | None = None,
    session: Session = Depends(get_session),
) -> ProjectOut:
    req = payload or Explainer3DRequest()
    if req.aspect_ratio not in {"16:9", "9:16"}:
        raise HTTPException(
            status_code=422,
            detail=f"Explainer 3D chỉ hỗ trợ khung hình 16:9 hoặc 9:16 (nhận {req.aspect_ratio})",
        )
    if req.approval_mode not in _VALID_APPROVAL_MODES:
        raise HTTPException(
            status_code=422, detail=f"Chế độ duyệt không hợp lệ: {req.approval_mode}"
        )

    channel = _resolve_channel(session, req.channel_id)
    topic_clean = req.topic.strip()
    style_clean = req.style_slug.strip() or "kurzgesagt-cosmos"
    resolved_lang = (req.language or channel.language or "en").strip() or "en"
    title = (
        f"Explainer 3D · {topic_clean[:80]}"
        if topic_clean
        else f"Explainer 3D · {style_clean}"
    )[:200]

    project = ProductionProject(
        channel_id=channel.id,
        title=title,
        content_type="explainer_3d",
        source_mode="explainer_3d",
        status=ProjectStatus.DRAFT.value,
        progress=0,
        language=resolved_lang,
        aspect_ratio=req.aspect_ratio,
        approval_mode=req.approval_mode,
        voice_enabled=req.voice_enabled,
        brief_json={
            "topic": topic_clean,
            "style_slug": style_clean,
            "reference_url": req.reference_url.strip(),
            "duration_s": req.duration_s,
            "fps": req.fps,
            "voice_enabled": req.voice_enabled,
        },
        input_assets=[],
    )
    session.add(project)
    session.commit()
    session.refresh(project)

    if req.auto_run:
        enqueue_project(project.id)

    return _to_project_out(project, session)


@router.post("/scan-inbox", response_model=ScanInboxResponse)
def scan_inbox(
    payload: ScanInboxRequest | None = None,
    session: Session = Depends(get_session),
) -> ScanInboxResponse:
    req = payload or ScanInboxRequest()
    try:
        res = scan_inbox_folder(session, channel_id=req.channel_id, auto_run=req.auto_run)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ScanInboxResponse(
        imported=res["imported"],
        skipped=res["skipped"],
        projects=[_to_project_out(p, session) for p in res["projects"]],
    )


@router.get("/satisfying/formats", dependencies=[Depends(require_api_key)])
def get_satisfying_formats() -> dict[str, Any]:
    from app.render.formats import list_formats

    formats = [
        {
            "name": fmt.name,
            "family": fmt.family,
            "description": fmt.description,
            "default_palette": [list(c) for c in fmt.default_palette],
        }
        for fmt in list_formats()
    ]
    return {"formats": formats}


@router.post("/satisfying/produce", dependencies=[Depends(require_api_key)])
def produce_satisfying(
    payload: SatisfyingProduceRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    ch = session.get(Channel, payload.channel_id)
    if ch is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    from app.satisfying import produce_satisfying_project

    factory = sessionmaker(bind=session.get_bind(), autoflush=False, expire_on_commit=False)
    try:
        plan, job, proj = produce_satisfying_project(
            factory,
            channel_id=payload.channel_id,
            preferred_variant=payload.preferred_variant,
            seed=payload.seed,
            width=payload.width,
            height=payload.height,
            fps=payload.fps,
            duration_s=payload.duration_s,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    db_proj = session.get(ProductionProject, proj.id)
    if db_proj is None:
        raise HTTPException(status_code=500, detail="Không tìm thấy dự án vừa tạo")
    return {
        "project": _to_project_out(db_proj, session),
        "plan": plan.model_dump(),
        "qa_report": db_proj.qa_report or {},
        "job_id": job.id,
        "step_state": job.step_state,
    }


@router.post("/hunter/ingest", dependencies=[Depends(require_api_key)])
def ingest_hunter_signal(payload: HunterIngestRequest) -> dict[str, Any]:
    import sys

    from pydantic import ValidationError

    repo_root = str(Path(__file__).resolve().parents[4])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    from hunter.scorer import build_brief
    from hunter.sources import CuratedSocialDropAdapter

    adapter = CuratedSocialDropAdapter()
    market: str = "JP" if payload.market.strip().upper() == "JP" else "US"
    tags = [payload.platform.strip().lower()] if payload.platform.strip() else None
    try:
        signal = adapter.ingest_drop(
            url=payload.url,
            notes=payload.notes,
            title=payload.title,
            market=market,  # type: ignore[arg-type]
            tags=tags,
        )
        brief = build_brief(signal, min_score=0.0)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if brief is None:
        raise HTTPException(
            status_code=422,
            detail="Signal rejected by Content Hunter brand-safety gate",
        )
    return {"brief": brief.model_dump(mode="json")}


@router.post("/hunter/intake-brief", dependencies=[Depends(require_api_key)])
def intake_hunter_brief_route(
    payload: HunterIntakeBriefRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    from pydantic import ValidationError

    from app.services.brief_intake import intake_content_brief

    try:
        return intake_content_brief(
            session,
            payload.channel_id,
            payload.brief,
            run_worker=payload.run_worker,
            width=payload.width,
            height=payload.height,
            fps=payload.fps,
            duration_s=payload.duration_s,
        )
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/hunter/feedback", dependencies=[Depends(require_api_key)])
def submit_hunter_feedback(payload: HunterFeedbackRequest) -> dict[str, Any]:
    import sys

    from pydantic import ValidationError

    repo_root = str(Path(__file__).resolve().parents[4])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    from hunter.schema import FeedbackRecord
    from hunter.store import BriefStore

    try:
        record = FeedbackRecord(
            brief_id=payload.brief_id,
            decision=payload.decision,
            reason=payload.reason,
            tags=payload.tags,
        )
        store = BriefStore(db_path=payload.db_path) if payload.db_path else BriefStore()
        store.record_feedback(record)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "ok": True,
        "brief_id": payload.brief_id,
        "decision": payload.decision,
    }


@router.get("/satisfying/weekly-report", dependencies=[Depends(require_api_key)])
def get_satisfying_weekly_report(
    channel_id: int = Query(...),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    ch = session.get(Channel, channel_id)
    if ch is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kênh")

    from app.services.satisfying_brain import build_weekly_format_report

    return build_weekly_format_report(session, channel_id)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, session: Session = Depends(get_session)) -> ProjectOut:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")
    return _to_project_out(project, session)


@router.post("/{project_id}/run", response_model=ProjectOut)
def run_project(
    project_id: int,
    payload: RunProjectRequest | None = None,
    session: Session = Depends(get_session),
) -> ProjectOut:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")

    req = payload or RunProjectRequest()
    resume = req.resume_after_script or (
        project.status == ProjectStatus.AWAITING_SCRIPT_APPROVAL.value
    )
    project.error = None
    if resume and project.scenes:
        project.status = ProjectStatus.SOURCING.value
        project.progress = max(project.progress, 35)
    else:
        project.status = ProjectStatus.DRAFT.value
        project.progress = 0
    session.commit()
    session.refresh(project)

    enqueue_project(project.id, resume_after_script=resume)
    return _to_project_out(project, session)


@router.patch("/{project_id}/script", response_model=ProjectOut)
def patch_project_script(
    project_id: int,
    payload: ScriptPatchRequest,
    session: Session = Depends(get_session),
) -> ProjectOut:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")

    was_fallback = bool(
        (project.brief_json or {}).get("is_fallback")
        or (project.script_json or {}).get("is_fallback")
        or (project.social_package or {}).get("is_fallback")
    )

    if payload.title is not None:
        project.title = payload.title.strip()[:200]
    if payload.script_json is not None:
        next_script = dict(payload.script_json)
        if was_fallback:
            next_script["is_fallback"] = True
        project.script_json = next_script
    if payload.social_package is not None:
        next_social = dict(payload.social_package)
        if was_fallback:
            next_social["is_fallback"] = True
        project.social_package = next_social

    if payload.scenes is not None:
        existing_by_id = {s.id: s for s in project.scenes}
        existing_by_idx = {s.scene_index: s for s in project.scenes}
        for item in sorted(payload.scenes, key=lambda x: x.scene_index):
            target = (
                existing_by_id.get(item.id)
                if item.id is not None
                else existing_by_idx.get(item.scene_index)
            )
            if target is None:
                target = ProjectScene(project_id=project.id, scene_index=item.scene_index)
                session.add(target)
            target.scene_index = item.scene_index
            target.role = item.role
            target.narration_text = item.narration_text
            target.on_screen_text = item.on_screen_text
            target.overlay_badge = item.overlay_badge
            target.visual_type = item.visual_type
            target.visual_query = item.visual_query
            target.visual_prompt = item.visual_prompt
            target.preferred_input_index = item.preferred_input_index
            target.motion_effect = item.motion_effect
            target.transition_in = item.transition_in
            target.sfx_cue = item.sfx_cue
            target.duration_s = float(item.duration_s)

    # Editing script/social requires re-audit (fail-closed)
    project.qa_report = {
        **(project.qa_report or {}),
        "editorial_decision": "needs_review",
    }
    session.add(
        EditorialAudit(
            project_id=project.id,
            stage="script_edit",
            topic_score=0,
            rpm_score=0,
            safety_score=0,
            policy_flags=["script_edited_requires_re_audit"],
            decision="needs_review",
            reasoning="Kịch bản đã chỉnh sửa, cần kiểm duyệt lại trước khi xuất bản",
        )
    )

    session.commit()
    session.refresh(project)
    return _to_project_out(project, session)


@router.post("/{project_id}/scenes/{scene_id}/upload-asset", response_model=ProjectOut)
async def upload_scene_asset(
    project_id: int,
    scene_id: int,
    file: Annotated[UploadFile, File()],
    session: Session = Depends(get_session),
) -> ProjectOut:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")

    scene = session.get(ProjectScene, scene_id)
    if scene is None or scene.project_id != project_id:
        raise HTTPException(status_code=404, detail="Không tìm thấy phân cảnh")

    ext = Path(file.filename or "").suffix.lower()
    if ext not in _ALLOWED_ASSET_EXTS:
        raise HTTPException(status_code=422, detail=f"Định dạng tư liệu không hỗ trợ: {ext}")

    settings = get_settings()
    base_assets = Path(getattr(settings, "project_assets_dir", settings.cache_dir / "projects"))
    assets_dir = base_assets / str(project.id) / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    dest = assets_dir / f"scene_{scene.id}_{uuid.uuid4().hex[:6]}{ext}"
    with dest.open("wb") as fp:
        shutil.copyfileobj(file.file, fp)

    scene.asset_path = str(dest)
    scene.asset_source = "user_upload"
    scene.asset_license = "User Owned"
    scene.asset_attribution = file.filename or dest.name
    if ext in {".mp4", ".mov", ".webm", ".mkv"}:
        scene.visual_type = "ai_video_slot"
    elif scene.visual_type in ("stock_video", "ai_video_slot"):
        scene.visual_type = "product_image"

    session.commit()
    session.refresh(project)
    return _to_project_out(project, session)


class ApproveProjectRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=1000)


@router.post(
    "/{project_id}/select-package",
    response_model=ProjectOut,
    dependencies=[Depends(require_api_key)],
)
def select_project_package(
    project_id: int,
    payload: SelectPackageRequest,
    session: Session = Depends(get_session),
) -> ProjectOut:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")

    pkg = dict(project.social_package or {})
    candidates = list(pkg.get("candidates") or [])
    if not candidates or payload.option_index >= len(candidates):
        max_idx = max(0, len(candidates) - 1)
        raise HTTPException(
            status_code=422,
            detail=f"option_index={payload.option_index} out of range (0..{max_idx})",
        )

    chosen = dict(candidates[payload.option_index])
    pkg["selected_option_index"] = payload.option_index
    chosen_title = str(chosen.get("title") or project.title)
    project.title = chosen_title[:200]

    yt = dict(pkg.get("youtube") or {})
    yt["title"] = chosen_title[:100]
    if chosen.get("description") is not None:
        yt["caption"] = str(chosen["description"])
    if chosen.get("hashtags") is not None:
        yt["hashtags"] = list(chosen["hashtags"])
    if chosen.get("thumbnail_path") is not None:
        yt["thumbnail_path"] = str(chosen["thumbnail_path"])
    pkg["youtube"] = yt
    project.social_package = pkg

    if project.output_id:
        out = session.get(Output, project.output_id)
        if out is not None:
            out.social_package = pkg
            out.caption_text = project.title
            if chosen.get("thumbnail_path"):
                out.thumbnail_path = str(chosen["thumbnail_path"])

    session.commit()
    session.refresh(project)
    return _to_project_out(project, session)


@router.post("/{project_id}/approve", response_model=ProjectOut)
def approve_project(
    project_id: int,
    payload: ApproveProjectRequest,
    session: Session = Depends(get_session),
) -> ProjectOut:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")

    reason_clean = payload.reason.strip()
    if not reason_clean:
        raise HTTPException(
            status_code=422, detail="Bắt buộc nhập lý do duyệt dự án"
        )

    is_fallback = bool(
        (project.brief_json or {}).get("is_fallback")
        or (project.script_json or {}).get("is_fallback")
        or (project.social_package or {}).get("is_fallback")
    )
    if is_fallback:
        raise HTTPException(
            status_code=422,
            detail="Nội dung từ kịch bản fallback (AI offline) không được phép duyệt xuất bản",
        )

    output = session.get(Output, project.output_id) if project.output_id else None
    if output is None:
        raise HTTPException(status_code=422, detail="Dự án chưa có Output thành phẩm để duyệt")

    from app.services.studio_publish import (
        FallbackContentPublishError,
        verify_output_file_sha256,
    )

    try:
        resolved_sha256 = verify_output_file_sha256(output)
    except FallbackContentPublishError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if output.status == OutputStatus.DRAFT.value:
        output.status = OutputStatus.PICKED.value
    if project.social_package:
        output.social_package = project.social_package

    session.add(
        EditorialAudit(
            project_id=project.id,
            stage="human_review",
            topic_score=0,
            rpm_score=0,
            safety_score=0,
            policy_flags=[],
            decision="human_approved",
            reasoning=reason_clean,
            content_sha256=resolved_sha256,
        )
    )
    project.qa_report = {
        **(project.qa_report or {}),
        "editorial_decision": "human_approved",
        "human_approved_sha256": resolved_sha256,
    }
    project.status = ProjectStatus.APPROVED.value
    project.error = None
    session.commit()

    from app.services.experiment_worker import advance_approved_experiment_job

    advance_approved_experiment_job(session, project.id)
    session.refresh(project)
    return _to_project_out(project, session)


@router.post("/{project_id}/reject", response_model=ProjectOut)
def reject_project(
    project_id: int,
    payload: RejectProjectRequest | None = None,
    session: Session = Depends(get_session),
) -> ProjectOut:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")

    project.status = ProjectStatus.REJECTED.value
    if payload and payload.reason.strip():
        project.error = payload.reason.strip()
    session.commit()
    session.refresh(project)
    return _to_project_out(project, session)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int, session: Session = Depends(get_session)) -> None:
    project = session.get(ProductionProject, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy dự án")

    settings = get_settings()
    base_assets = Path(getattr(settings, "project_assets_dir", settings.cache_dir / "projects"))
    proj_dir = base_assets / str(project.id)
    if proj_dir.exists():
        shutil.rmtree(proj_dir, ignore_errors=True)

    session.delete(project)
    session.commit()
