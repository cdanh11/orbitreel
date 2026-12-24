"""REST endpoints for Storybook entries & 1-click Animation Factory launch."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.projects import ProjectOut, _resolve_channel, _to_project_out
from app.core.db import get_session
from app.models import (
    ProductionProject,
    ProjectStatus,
    StorybookEntry,
    StoryEngineStyle,
    StoryStatus,
)
from app.services.evolution import evolve_storybook_cycle, get_evolution_summary
from app.services.storybook import (
    discover_storybook_ideas,
    ensure_starter_stories,
    run_daily_mission,
)
from app.services.studio import build_story_brief, enqueue_project

router = APIRouter(prefix="/storybook", tags=["storybook"])

_VALID_STATUSES = {s.value for s in StoryStatus}
_VALID_ENGINES = {e.value for e in StoryEngineStyle}
SketchPresetLiteral = Literal["colored_pencil", "graphite_pencil", "inked_cartoon"]


class StorybookEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    premise: str
    category: str
    language: str
    aspect_ratio: str
    duration_s: int
    engine_style: str
    explainer_slug: str
    brand_label: str
    reference_url: str
    channel_id: int | None = None
    priority: int
    status: str
    project_id: int | None = None
    last_score: float | None = None
    notes_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class StorybookCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=240)
    premise: str = ""
    category: str = Field(default="knowledge", max_length=60)
    language: str = Field(default="vi", max_length=16)
    aspect_ratio: str = Field(default="9:16", max_length=16)
    duration_s: int = Field(default=90, ge=20, le=600)
    duration_mode: Literal["auto", "custom"] = "auto"
    engine_style: str = Field(default=StoryEngineStyle.SKETCHBOOK_2D.value, max_length=40)
    explainer_slug: str = Field(default="kurzgesagt-cosmos", max_length=80)
    brand_label: str = Field(default="ORBITREEL", max_length=80)
    reference_url: str = Field(default="", max_length=500)
    channel_id: int | None = None
    priority: int = 0
    sketch_preset: SketchPresetLiteral | None = None
    use_veo_hook: bool = False
    notes_json: dict[str, Any] = Field(default_factory=dict)


class StorybookPatchRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=240)
    premise: str | None = None
    category: str | None = Field(default=None, max_length=60)
    language: str | None = Field(default=None, max_length=16)
    aspect_ratio: str | None = Field(default=None, max_length=16)
    duration_s: int | None = Field(default=None, ge=20, le=600)
    duration_mode: Literal["auto", "custom"] | None = None
    engine_style: str | None = Field(default=None, max_length=40)
    explainer_slug: str | None = Field(default=None, max_length=80)
    brand_label: str | None = Field(default=None, max_length=80)
    reference_url: str | None = Field(default=None, max_length=500)
    channel_id: int | None = None
    priority: int | None = None
    status: str | None = Field(default=None, max_length=30)
    sketch_preset: SketchPresetLiteral | None = None
    use_veo_hook: bool | None = None
    notes_json: dict[str, Any] | None = None


class StorybookDiscoverRequest(BaseModel):
    language: str = Field(default="vi", max_length=16)
    engine_style: str = Field(default=StoryEngineStyle.SKETCHBOOK_2D.value, max_length=40)
    count: int = Field(default=5, ge=1, le=20)
    channel_id: int | None = None


class StorybookDiscoverResponse(BaseModel):
    created: int
    items: list[StorybookEntryOut]


class StorybookStartRequest(BaseModel):
    channel_id: int | None = None
    approval_mode: str | None = None
    voice_enabled: bool | None = None
    sketch_preset: SketchPresetLiteral | None = None
    use_veo_hook: bool | None = None


class StorybookStartResponse(BaseModel):
    story: StorybookEntryOut
    project: ProjectOut


def _validate_engine(engine_style: str) -> str:
    val = (engine_style or StoryEngineStyle.SKETCHBOOK_2D.value).strip()
    if val not in _VALID_ENGINES:
        raise HTTPException(
            status_code=422,
            detail=f"engine_style không hợp lệ: {val}. Hợp lệ: {sorted(_VALID_ENGINES)}",
        )
    return val


@router.get("", response_model=list[StorybookEntryOut])
def list_storybook_entries(
    status: str | None = Query(default=None),
    language: str | None = Query(default=None),
    engine_style: str | None = Query(default=None),
    session: Session = Depends(get_session),
) -> list[StorybookEntryOut]:
    ensure_starter_stories(session)
    stmt = select(StorybookEntry).order_by(
        StorybookEntry.priority.desc(), StorybookEntry.id.desc()
    )
    if status:
        stmt = stmt.where(StorybookEntry.status == status)
    if language:
        stmt = stmt.where(StorybookEntry.language == language)
    if engine_style:
        stmt = stmt.where(StorybookEntry.engine_style == engine_style)
    rows = session.scalars(stmt).all()
    return [StorybookEntryOut.model_validate(r) for r in rows]


@router.post("", response_model=StorybookEntryOut, status_code=201)
def create_storybook_entry(
    payload: StorybookCreateRequest,
    session: Session = Depends(get_session),
) -> StorybookEntryOut:
    engine = _validate_engine(payload.engine_style)
    notes = dict(payload.notes_json or {})
    notes["duration_mode"] = payload.duration_mode
    if payload.sketch_preset is not None:
        notes["sketch_preset"] = payload.sketch_preset
    if payload.use_veo_hook:
        notes["use_veo_hook"] = True
    entry = StorybookEntry(
        title=payload.title.strip(),
        premise=payload.premise.strip(),
        category=payload.category.strip() or "knowledge",
        language=payload.language.strip() or "vi",
        aspect_ratio="16:9" if payload.aspect_ratio == "16:9" else "9:16",
        duration_s=payload.duration_s,
        engine_style=engine,
        explainer_slug=payload.explainer_slug.strip() or "kurzgesagt-cosmos",
        brand_label=payload.brand_label.strip() or "ORBITREEL",
        reference_url=payload.reference_url.strip(),
        channel_id=payload.channel_id,
        priority=payload.priority,
        status=StoryStatus.QUEUED.value,
        notes_json=notes,
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    return StorybookEntryOut.model_validate(entry)


class DailyMissionRequest(BaseModel):
    max_per_channel: int = Field(default=1, ge=1, le=3)
    include_vi_demo: bool = False
    dry_run: bool = False


class DailyMissionItemOut(BaseModel):
    channel_id: int
    channel_name: str
    story: StorybookEntryOut
    project: ProjectOut


class DailyMissionResponse(BaseModel):
    launched: int
    replenished: int
    items: list[DailyMissionItemOut]


@router.post("/daily-mission", response_model=DailyMissionResponse)
def trigger_daily_mission(
    payload: DailyMissionRequest | None = None,
    session: Session = Depends(get_session),
) -> DailyMissionResponse:
    req = payload or DailyMissionRequest()
    res = run_daily_mission(
        session,
        max_per_channel=req.max_per_channel,
        include_vi_demo=req.include_vi_demo,
        enqueue=not req.dry_run,
    )
    return DailyMissionResponse(
        launched=res["launched"],
        replenished=res["replenished"],
        items=[
            DailyMissionItemOut(
                channel_id=item["channel_id"],
                channel_name=item["channel_name"],
                story=StorybookEntryOut.model_validate(item["story"]),
                project=_to_project_out(item["project"], session),
            )
            for item in res["items"]
        ],
    )


@router.post("/discover", response_model=StorybookDiscoverResponse)
def discover_storybook(
    payload: StorybookDiscoverRequest | None = None,
    session: Session = Depends(get_session),
) -> StorybookDiscoverResponse:
    req = payload or StorybookDiscoverRequest()
    engine = _validate_engine(req.engine_style)
    items = discover_storybook_ideas(
        session,
        language=req.language,
        engine_style=engine,
        count=req.count,
        channel_id=req.channel_id,
    )
    return StorybookDiscoverResponse(
        created=len(items),
        items=[StorybookEntryOut.model_validate(item) for item in items],
    )


class EvolutionTopPerformerOut(BaseModel):
    id: int
    title: str
    language: str
    engine_style: str
    last_score: float | None = None
    evolution_action: str | None = None


class EvolutionSummaryOut(BaseModel):
    total_stories: int
    queued: int
    in_progress: int
    done: int
    failed: int
    evolved_generated: int
    avg_gatekeeper_score: float | None = None
    total_channel_views: int
    total_subscribers: int
    shorts_quota_saved_units: int
    top_performers: list[EvolutionTopPerformerOut] = Field(default_factory=list)


class EvolutionTriggerRequest(BaseModel):
    channel_id: int | None = None
    max_new: int = Field(default=3, ge=1, le=10)


class EvolutionTriggerResponse(BaseModel):
    evaluated: int
    created: int
    actions: dict[str, int]
    items: list[StorybookEntryOut]


@router.get("/evolution-summary", response_model=EvolutionSummaryOut)
def get_storybook_evolution_summary(
    session: Session = Depends(get_session),
) -> EvolutionSummaryOut:
    return EvolutionSummaryOut(**get_evolution_summary(session))


@router.post("/evolve", response_model=EvolutionTriggerResponse)
def trigger_storybook_evolution(
    payload: EvolutionTriggerRequest | None = None,
    session: Session = Depends(get_session),
) -> EvolutionTriggerResponse:
    req = payload or EvolutionTriggerRequest()
    res = evolve_storybook_cycle(
        session,
        channel_id=req.channel_id,
        max_new=req.max_new,
    )
    return EvolutionTriggerResponse(
        evaluated=res["evaluated"],
        created=res["created"],
        actions=res["actions"],
        items=[StorybookEntryOut.model_validate(item) for item in res["items"]],
    )


@router.patch("/{story_id}", response_model=StorybookEntryOut)
def update_storybook_entry(
    story_id: int,
    payload: StorybookPatchRequest,
    session: Session = Depends(get_session),
) -> StorybookEntryOut:
    entry = session.get(StorybookEntry, story_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy chuyện trong Sổ Chuyện")

    data = payload.model_dump(exclude_unset=True)
    sketch_preset = data.pop("sketch_preset", None)
    use_veo_hook = data.pop("use_veo_hook", None)
    duration_mode = data.pop("duration_mode", None)
    if "engine_style" in data and data["engine_style"] is not None:
        data["engine_style"] = _validate_engine(data["engine_style"])
    if "status" in data and data["status"] is not None:
        if data["status"] not in _VALID_STATUSES:
            raise HTTPException(
                status_code=422,
                detail=f"status không hợp lệ: {data['status']}. Hợp lệ: {sorted(_VALID_STATUSES)}",
            )
    for field_name, val in data.items():
        if isinstance(val, str):
            val = val.strip()
        setattr(entry, field_name, val)
    if sketch_preset is not None or use_veo_hook is not None or duration_mode is not None:
        notes = dict(entry.notes_json or {})
        if sketch_preset is not None:
            notes["sketch_preset"] = sketch_preset
        if use_veo_hook is not None:
            notes["use_veo_hook"] = bool(use_veo_hook)
        if duration_mode is not None:
            notes["duration_mode"] = duration_mode
        entry.notes_json = notes

    session.commit()
    session.refresh(entry)
    return StorybookEntryOut.model_validate(entry)


@router.delete("/{story_id}", status_code=204)
def delete_storybook_entry(
    story_id: int,
    session: Session = Depends(get_session),
) -> Response:
    entry = session.get(StorybookEntry, story_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy chuyện trong Sổ Chuyện")
    session.delete(entry)
    session.commit()
    return Response(status_code=204)


@router.post("/{story_id}/start", response_model=StorybookStartResponse, status_code=201)
def start_storybook_entry(
    story_id: int,
    payload: StorybookStartRequest | None = None,
    session: Session = Depends(get_session),
) -> StorybookStartResponse:
    entry = session.get(StorybookEntry, story_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy chuyện trong Sổ Chuyện")

    req = payload or StorybookStartRequest()
    channel = _resolve_channel(session, req.channel_id or entry.channel_id)
    approval_mode = (
        req.approval_mode
        or getattr(channel, "approval_mode", None)
        or "review_before_publish"
    )
    voice_enabled = True if req.voice_enabled is None else bool(req.voice_enabled)

    project = ProductionProject(
        channel_id=channel.id,
        title=f"Animation Story · {entry.title}"[:200],
        content_type="animation_story",
        source_mode="manual",
        status=ProjectStatus.DRAFT.value,
        progress=0,
        language=entry.language or channel.language or "vi",
        aspect_ratio=entry.aspect_ratio or channel.aspect_ratio or "9:16",
        approval_mode=approval_mode,
        voice_enabled=voice_enabled,
        brief_json=build_story_brief(
            entry,
            sketch_preset=req.sketch_preset,
            use_veo_hook=req.use_veo_hook,
        ),
        input_assets=[],
    )
    session.add(project)
    session.flush()

    entry.status = StoryStatus.IN_PROGRESS.value
    entry.project_id = project.id
    session.commit()
    session.refresh(entry)
    session.refresh(project)

    enqueue_project(project.id)
    return StorybookStartResponse(
        story=StorybookEntryOut.model_validate(entry),
        project=_to_project_out(project, session),
    )
