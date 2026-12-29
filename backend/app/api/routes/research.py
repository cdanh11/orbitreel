"""API routes for Research Brain ideas & System Alerts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.security import require_api_key
from app.models import Channel, CreativeIdea, ProductionProject, ProjectStatus
from app.services.alerts import list_active_alerts, resolve_alert
from app.services.research_brain import (
    ALLOWED_PILLARS,
    CHANNEL_PROMISE,
    create_grounded_idea,
    evaluate_brand_safety,
    get_channel_collections_overview,
    list_channel_creative_memory,
    validate_sources,
)

router = APIRouter(tags=["research"])


class CreativeIdeaCreateRequest(BaseModel):
    channel_id: int
    pillar: str
    title: str = Field(min_length=1, max_length=300)
    hook_question: str = Field(min_length=1)
    hypothesis: str = ""
    simulation_spec_json: dict[str, Any] = Field(default_factory=dict)
    sources_json: list[Any] = Field(default_factory=list)
    beats: dict[str, Any] | None = None
    contains_synthetic_media: bool = False


class CreativeIdeaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int
    pillar: str
    title: str
    hook_question: str
    hypothesis: str
    simulation_spec_json: dict[str, Any]
    sources_json: list[Any]
    brand_safety_score: int
    status: str
    created_at: datetime
    updated_at: datetime


class PromoteIdeaRequest(BaseModel):
    aspect_ratio: str | None = None
    content_type: str = "simulation_experiment"


class SystemAlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    severity: str
    category: str
    title: str
    detail: str
    resolved: bool
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


@router.get("/research/collections")
def get_research_collections() -> dict[str, Any]:
    """Return the 4 curated content collections per channel and provider capabilities."""
    return get_channel_collections_overview()


@router.get("/research/memory")
def get_research_memory(
    channel_id: int | None = Query(None),
    limit: int = Query(30, ge=1, le=200),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Return stored Structural Video DNA memory records (newest first)."""
    items = list_channel_creative_memory(session, channel_id=channel_id, limit=limit)
    return {
        "items": items,
        "total": len(items),
    }


@router.get("/research/ideas")
def list_research_ideas(
    channel_id: int | None = Query(None),
    pillar: str | None = Query(None),
    status: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    stmt = select(CreativeIdea).order_by(CreativeIdea.created_at.desc(), CreativeIdea.id.desc())
    if channel_id is not None:
        stmt = stmt.where(CreativeIdea.channel_id == channel_id)
    if pillar:
        stmt = stmt.where(CreativeIdea.pillar == pillar)
    if status:
        stmt = stmt.where(CreativeIdea.status == status)
    items = session.scalars(stmt.limit(limit)).all()
    return {
        "channel_promise": CHANNEL_PROMISE,
        "allowed_pillars": list(ALLOWED_PILLARS),
        "items": [CreativeIdeaOut.model_validate(i).model_dump() for i in items],
        "total": len(items),
    }


@router.post(
    "/research/ideas",
    response_model=CreativeIdeaOut,
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def create_research_idea(
    payload: CreativeIdeaCreateRequest,
    session: Session = Depends(get_session),
) -> CreativeIdeaOut:
    channel = session.get(Channel, payload.channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Channel not found")

    try:
        idea = create_grounded_idea(
            session,
            channel_id=payload.channel_id,
            pillar=payload.pillar,
            title=payload.title,
            hook_question=payload.hook_question,
            hypothesis=payload.hypothesis,
            simulation_spec_json=payload.simulation_spec_json,
            sources_json=payload.sources_json,
            beats=payload.beats,
            market_region=channel.market_region or "JP",
            contains_synthetic_media=payload.contains_synthetic_media,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return CreativeIdeaOut.model_validate(idea)


@router.post(
    "/research/ideas/{idea_id}/promote",
    status_code=201,
    dependencies=[Depends(require_api_key)],
)
def promote_research_idea(
    idea_id: int,
    payload: PromoteIdeaRequest | None = None,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    idea = session.get(CreativeIdea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="CreativeIdea not found")

    channel = session.get(Channel, idea.channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Channel not found")

    src_ok, src_errors = validate_sources(idea.sources_json, min_sources=2)
    if not src_ok:
        raise HTTPException(status_code=422, detail="; ".join(src_errors))

    safety = evaluate_brand_safety(
        title=idea.title,
        script_text=f"{idea.hook_question}\n{idea.hypothesis}",
        contains_synthetic_media=False,
        simulation_spec=idea.simulation_spec_json,
    )
    if not safety["passed"]:
        raise HTTPException(status_code=422, detail="; ".join(safety["blocked_reasons"]))

    req = payload or PromoteIdeaRequest()
    project = ProductionProject(
        channel_id=idea.channel_id,
        title=idea.title[:200],
        content_type=req.content_type or "simulation_experiment",
        source_mode="research_brain",
        status=ProjectStatus.DRAFT.value,
        language=channel.language or "en",
        aspect_ratio=req.aspect_ratio or channel.aspect_ratio or "9:16",
        pillar=idea.pillar,
        brief_json={
            "idea_id": idea.id,
            "hook_question": idea.hook_question,
            "hypothesis": idea.hypothesis,
            "simulation_spec": idea.simulation_spec_json,
            "sources": idea.sources_json,
        },
    )
    session.add(project)
    idea.status = "promoted"
    session.commit()
    session.refresh(project)
    session.refresh(idea)

    return {
        "idea": CreativeIdeaOut.model_validate(idea).model_dump(),
        "project": {
            "id": project.id,
            "channel_id": project.channel_id,
            "title": project.title,
            "content_type": project.content_type,
            "source_mode": project.source_mode,
            "status": project.status,
            "language": project.language,
            "aspect_ratio": project.aspect_ratio,
            "pillar": project.pillar,
        },
    }


@router.get("/alerts")
def get_alerts(
    limit: int = Query(50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    alerts = list_active_alerts(session, limit=limit)
    return {
        "items": [SystemAlertOut.model_validate(a).model_dump() for a in alerts],
        "total": len(alerts),
    }


@router.post(
    "/alerts/{alert_id}/resolve",
    response_model=SystemAlertOut,
    dependencies=[Depends(require_api_key)],
)
def resolve_system_alert(
    alert_id: int,
    session: Session = Depends(get_session),
) -> SystemAlertOut:
    alert = resolve_alert(session, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="SystemAlert not found")
    return SystemAlertOut.model_validate(alert)
