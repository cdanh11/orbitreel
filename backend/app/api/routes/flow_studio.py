"""API routes for Weekly Google Flow Series Prompt Studio."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.security import require_api_key
from app.services.flow_prompt_studio import (
    DEFAULT_USAGE_GUIDE,
    ChannelRotation,
    FlowDailyAutoprepConfig,
    FlowSeriesPack,
    FormatMode,
    MarketRegion,
    ScheduleSlot,
    delete_series_pack,
    ensure_default_packs,
    generate_weekly_series_pack,
    get_credit_budget_summary,
    get_daily_autoprep_config,
    get_series_pack,
    list_series_packs,
    run_daily_50cr_prep,
    toggle_scene_completed,
    update_daily_autoprep_config,
)
from app.services.flow_topic_brain import (
    list_flow_archetypes,
    propose_and_evaluate_custom_idea,
    research_and_evaluate_flow_topics,
)
from app.services.flow_topic_evaluator import (
    EvaluatedTopicCandidate,
    TopicEvaluationUnavailableError,
)
from app.services.scheduler import sync_daily_flow_prep_job

router = APIRouter(prefix="/flow-studio", tags=["flow-studio"])


class FlowSeriesGenerateRequest(BaseModel):
    market_region: MarketRegion = "US"
    format_mode: FormatMode = "short_3d"
    theme_hint: str = Field(default="", max_length=200)
    use_ai: bool = False
    archetype: str | None = None
    schedule_slot: ScheduleSlot = "adhoc"
    target_date: str | None = None
    topic_candidate: EvaluatedTopicCandidate | None = None


class FlowSceneProgressRequest(BaseModel):
    completed: bool


class FlowTopicDiscoverRequest(BaseModel):
    market_region: MarketRegion = "US"
    archetype: str | None = None
    format_mode: FormatMode = "short_3d"
    keyword: str = Field(default="", max_length=120)
    limit: int = Field(default=6, ge=1, le=12)


class FlowCustomTopicEvaluateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=220)
    market_region: MarketRegion = "US"
    format_mode: FormatMode = "short_3d"
    notes: str = Field(default="", max_length=500)


class FlowAutoprepUpdateRequest(BaseModel):
    daily_autoprep_enabled: bool | None = None
    daily_prep_hour: int | None = Field(default=None, ge=0, le=23)
    daily_prep_minute: int | None = Field(default=None, ge=0, le=59)
    channel_rotation: ChannelRotation | None = None
    preferred_archetype: str | None = None
    use_ai_discovery: bool | None = None


class FlowRunDailyRequest(BaseModel):
    force: bool = False


@router.get("/series")
def get_flow_series_list(
    market_region: MarketRegion | None = None,
) -> dict[str, Any]:
    """List saved Flow series packs, auto-seeding US/JP starters if empty."""
    all_packs = ensure_default_packs()
    items = list_series_packs(market_region=market_region)
    return {
        "items": [p.model_dump() for p in items],
        "total": len(items),
        "budget": get_credit_budget_summary(all_packs),
        "autoprep": get_daily_autoprep_config().model_dump(),
        "archetypes": [a.model_dump() for a in list_flow_archetypes()],
        "default_usage_guide": [s.model_dump() for s in DEFAULT_USAGE_GUIDE],
    }


@router.get("/series/{pack_id}", response_model=FlowSeriesPack)
def get_flow_series_detail(pack_id: str) -> FlowSeriesPack:
    """Fetch a single Flow series pack by ID."""
    pack = get_series_pack(pack_id)
    if pack is None:
        raise HTTPException(status_code=404, detail="Flow series pack not found")
    return pack


@router.post(
    "/series/generate",
    response_model=FlowSeriesPack,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def create_flow_series_pack(payload: FlowSeriesGenerateRequest) -> FlowSeriesPack:
    """Generate a new Flow series pack with locked anchors & frame chaining."""
    return generate_weekly_series_pack(
        market_region=payload.market_region,
        format_mode=payload.format_mode,
        theme_hint=payload.theme_hint,
        use_ai=payload.use_ai,
        archetype=payload.archetype,
        schedule_slot=payload.schedule_slot,
        target_date=payload.target_date,
        topic_candidate=payload.topic_candidate,
    )


@router.post("/topics/discover")
def discover_topics_endpoint(payload: FlowTopicDiscoverRequest) -> dict[str, Any]:
    """Run live multi-source research + Independent AI Critic Judge evaluation."""
    existing_packs = ensure_default_packs()
    used_titles = [p.title for p in existing_packs]
    report = research_and_evaluate_flow_topics(
        market_region=payload.market_region,
        archetype=payload.archetype or None,
        format_mode=payload.format_mode,
        keyword=payload.keyword,
        limit=payload.limit,
        used_titles=used_titles,
    )
    data = report.model_dump()
    data["candidates"] = data["approved_candidates"]
    return data


@router.post(
    "/topics/evaluate-custom",
    response_model=EvaluatedTopicCandidate,
    dependencies=[Depends(require_api_key)],
)
def evaluate_custom_topic_endpoint(
    payload: FlowCustomTopicEvaluateRequest,
) -> EvaluatedTopicCandidate:
    """Audit a user-submitted topic idea via the Independent AI Critic Judge."""
    existing_packs = ensure_default_packs()
    used_titles = [p.title for p in existing_packs]
    try:
        return propose_and_evaluate_custom_idea(
            title=payload.title,
            market_region=payload.market_region,
            format_mode=payload.format_mode,
            notes=payload.notes,
            used_titles=used_titles,
        )
    except TopicEvaluationUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/autoprep")
def get_flow_autoprep_status() -> dict[str, Any]:
    """Return daily 50-credit auto-prep config and dual-bucket credit budget."""
    packs = ensure_default_packs()
    return {
        "config": get_daily_autoprep_config().model_dump(),
        "budget": get_credit_budget_summary(packs),
    }


@router.patch(
    "/autoprep",
    response_model=FlowDailyAutoprepConfig,
    dependencies=[Depends(require_api_key)],
)
def patch_flow_autoprep_config(payload: FlowAutoprepUpdateRequest) -> FlowDailyAutoprepConfig:
    """Update daily 50-credit auto-prep schedule & rotation config."""
    updated = update_daily_autoprep_config(payload.model_dump(exclude_none=True))
    sync_daily_flow_prep_job()
    return updated


@router.post(
    "/autoprep/run-today",
    dependencies=[Depends(require_api_key)],
)
def trigger_daily_flow_prep(payload: FlowRunDailyRequest) -> dict[str, Any]:
    """Prepare today's 50-credit Flow Short pack immediately (max 1/day unless forced)."""
    res = run_daily_50cr_prep(force=payload.force, notify=False)
    pack = res["pack"]
    return {
        "created": res["created"],
        "reason": res["reason"],
        "detail": res.get("detail", ""),
        "today_date": res["today_date"],
        "pack": pack.model_dump() if pack is not None else None,
    }


@router.patch(
    "/series/{pack_id}/scenes/{scene_number}",
    response_model=FlowSeriesPack,
    dependencies=[Depends(require_api_key)],
)
def update_flow_scene_progress(
    pack_id: str,
    scene_number: int,
    payload: FlowSceneProgressRequest,
) -> FlowSeriesPack:
    """Toggle completed status for a single scene in a Flow series pack."""
    updated = toggle_scene_completed(
        pack_id=pack_id,
        scene_number=scene_number,
        completed=payload.completed,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Flow series pack not found")
    return updated


@router.delete(
    "/series/{pack_id}",
    dependencies=[Depends(require_api_key)],
)
def remove_flow_series_pack(pack_id: str) -> dict[str, Any]:
    """Delete a Flow series pack."""
    deleted = delete_series_pack(pack_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Flow series pack not found")
    return {"deleted": True, "id": pack_id}
