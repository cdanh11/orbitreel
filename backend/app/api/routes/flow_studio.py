"""API routes for Weekly Google Flow Series Prompt Studio."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.security import require_api_key
from app.services.flow_prompt_studio import (
    DEFAULT_USAGE_GUIDE,
    FlowSeriesPack,
    FormatMode,
    MarketRegion,
    delete_series_pack,
    ensure_default_packs,
    generate_weekly_series_pack,
    get_credit_budget_summary,
    get_series_pack,
    list_series_packs,
    toggle_scene_completed,
)

router = APIRouter(prefix="/flow-studio", tags=["flow-studio"])


class FlowSeriesGenerateRequest(BaseModel):
    market_region: MarketRegion = "US"
    format_mode: FormatMode = "short_3d"
    theme_hint: str = Field(default="", max_length=200)
    use_ai: bool = False


class FlowSceneProgressRequest(BaseModel):
    completed: bool


@router.get("/series")
def get_flow_series_list(
    market_region: MarketRegion | None = None,
) -> dict[str, Any]:
    """List saved weekly Flow series packs, auto-seeding US/JP starters if empty."""
    all_packs = ensure_default_packs()
    items = list_series_packs(market_region=market_region)
    return {
        "items": [p.model_dump() for p in items],
        "total": len(items),
        "budget": get_credit_budget_summary(all_packs),
        "default_usage_guide": [s.model_dump() for s in DEFAULT_USAGE_GUIDE],
    }


@router.get("/series/{pack_id}", response_model=FlowSeriesPack)
def get_flow_series_detail(pack_id: str) -> FlowSeriesPack:
    """Fetch a single weekly Flow series pack by ID."""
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
    """Generate a new weekly Flow series pack with locked anchors & frame chaining."""
    return generate_weekly_series_pack(
        market_region=payload.market_region,
        format_mode=payload.format_mode,
        theme_hint=payload.theme_hint,
        use_ai=payload.use_ai,
    )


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
    """Delete a weekly Flow series pack."""
    deleted = delete_series_pack(pack_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Flow series pack not found")
    return {"deleted": True, "id": pack_id}
