"""Pydantic v2 models for AI product analysis, storyboards, and social metadata."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ProductAnalysis(BaseModel):
    product_name: str = ""
    product_summary: str = ""
    visual_features: list[str] = Field(default_factory=list)
    target_audience: str = ""
    pain_points: list[str] = Field(default_factory=list)
    selling_points: list[str] = Field(default_factory=list)
    hook_angles: list[str] = Field(default_factory=list)
    tone: str = "chân thật, gần gũi"


class SceneBadge(BaseModel):
    label: str
    value: str
    position: Literal["top_right", "bottom_left", "top_left"] = "top_right"


class SceneDraft(BaseModel):
    role: str
    narration_text: str = ""
    on_screen_text: str = ""
    visual_type: Literal[
        "product_image",
        "stock_video",
        "stock_image",
        "ai_image",
        "ai_video_slot",
    ] = "stock_image"
    visual_query: str = ""
    visual_prompt: str = ""
    preferred_input_index: int | None = None
    motion_effect: Literal[
        "zoom_in",
        "zoom_out",
        "pan_left",
        "pan_right",
        "ken_burns",
        "static",
    ] = "zoom_in"
    transition_in: Literal[
        "fade",
        "wipeleft",
        "slideleft",
        "dissolve",
        "none",
    ] = "fade"
    sfx_cue: Literal["whoosh", "pop", "ding", "riser", "none"] = "none"
    duration_s: float = Field(default=5.0, gt=0.0, le=60.0)
    overlay_badge: SceneBadge | None = None


class SocialPlatformMeta(BaseModel):
    title: str = ""
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    cta: str = ""
    thumbnail_text: str = ""


class SocialPackage(BaseModel):
    tiktok: SocialPlatformMeta
    youtube: SocialPlatformMeta
    facebook: SocialPlatformMeta
    instagram: SocialPlatformMeta
    x: SocialPlatformMeta


class StoryboardResult(BaseModel):
    title: str
    theme: str
    music_mood: str = "chill"
    scenes: list[SceneDraft] = Field(default_factory=list)
    social_package: SocialPackage
    is_fallback: bool = False
