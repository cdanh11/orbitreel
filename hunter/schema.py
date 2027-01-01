"""Pydantic v2 schemas and fingerprinting helpers for Content Hunter Brain."""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator

AXIS_WEIGHTS: dict[str, float] = {
    "outlier_signal": 0.25,
    "visual_hook_2s": 0.25,
    "escalation_climax": 0.20,
    "zero_cost_render_fit": 0.20,
    "brand_safety": 0.10,
}


def compute_fingerprint(title: str, target_engine: str, template_id: str) -> str:
    """Compute a deterministic SHA-256 fingerprint for 60-day deduplication."""
    normalized_title = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    canonical = f"{target_engine}|{template_id}|{normalized_title}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class RawSignal(BaseModel):
    """Normalized signal collected from any hunter source adapter."""

    signal_id: str = Field(default_factory=lambda: f"sig_{uuid4().hex[:12]}")
    source: str
    title: str
    url: str | None = None
    summary: str = ""
    author_or_channel: str = ""
    published_at: datetime | None = None
    views: int | None = None
    subscribers: int | None = None
    upvotes: int | None = None
    comments: int | None = None
    outlier_ratio: float | None = None
    tags: list[str] = Field(default_factory=list)
    market: Literal["US", "JP"] = "US"
    raw_meta: dict[str, Any] = Field(default_factory=dict)
    collected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ScoreBreakdown(BaseModel):
    """5-axis evaluation breakdown (0..100 each) and weighted total."""

    outlier_signal: float = Field(ge=0.0, le=100.0)
    visual_hook_2s: float = Field(ge=0.0, le=100.0)
    escalation_climax: float = Field(ge=0.0, le=100.0)
    zero_cost_render_fit: float = Field(ge=0.0, le=100.0)
    brand_safety: float = Field(ge=0.0, le=100.0)
    total: float = Field(default=0.0, ge=0.0, le=100.0)

    @model_validator(mode="after")
    def _compute_total(self) -> ScoreBreakdown:
        if self.brand_safety <= 0.0:
            self.total = 0.0
            return self
        weighted = (
            self.outlier_signal * AXIS_WEIGHTS["outlier_signal"]
            + self.visual_hook_2s * AXIS_WEIGHTS["visual_hook_2s"]
            + self.escalation_climax * AXIS_WEIGHTS["escalation_climax"]
            + self.zero_cost_render_fit * AXIS_WEIGHTS["zero_cost_render_fit"]
            + self.brand_safety * AXIS_WEIGHTS["brand_safety"]
        )
        self.total = round(min(100.0, max(0.0, weighted)), 2)
        return self


class ContentBrief(BaseModel):
    """Structured production brief routed to juicy_asmr or explainer_3d."""

    version: Literal["1.0"] = "1.0"
    brief_id: str = Field(default_factory=lambda: f"brief_{uuid4().hex[:12]}")
    target_engine: Literal["juicy_asmr", "explainer_3d"]
    template_id: str
    market: Literal["US", "JP"] = "US"
    hook_concept: str
    escalation_arc: str
    climax_payoff: str
    curiosity_question: str = ""
    angle_type: str = ""  # why|where|how|what_if|weird_fact
    script_beats: list[dict[str, Any]] = Field(default_factory=list)
    cliche_penalty: float = 0.0
    audio_spec: dict[str, Any] = Field(default_factory=dict)
    render_params: dict[str, Any] = Field(default_factory=dict)
    sources: list[RawSignal] = Field(default_factory=list)
    score: ScoreBreakdown
    fingerprint: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class FeedbackRecord(BaseModel):
    """Human review decision for self-learning topic adjustments."""

    brief_id: str
    decision: Literal["approved", "rejected"]
    reason: str = ""
    tags: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
