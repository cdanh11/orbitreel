"""Pydantic payloads and dataclasses for AI scriptwriter."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.ai.base import (
    ProductAnalysis,
    SceneBadge,
    SceneDraft,
    SocialPackage,
    SocialPlatformMeta,
    StoryboardResult,
)


@dataclass(frozen=True)
class HealingTheme:
    id: str
    vi_name: str
    en_name: str
    stock_queries: tuple[str, ...]
    vi_lines: tuple[str, ...]
    en_lines: tuple[str, ...]
    vi_title: str
    en_title: str


class _ChapterMarker(BaseModel):
    title: str
    scene_index: int = Field(ge=0)


class _LongformStoryboardPayload(BaseModel):
    title: str
    theme: str
    music_mood: str = "cinematic"
    chapters: list[_ChapterMarker] = Field(default_factory=list)
    scenes: list[SceneDraft] = Field(default_factory=list)
    social_package: SocialPackage


class _CommentReplyPayload(BaseModel):
    reply: str


__all__ = [
    "HealingTheme",
    "ProductAnalysis",
    "SceneBadge",
    "SceneDraft",
    "SocialPackage",
    "SocialPlatformMeta",
    "StoryboardResult",
    "_ChapterMarker",
    "_CommentReplyPayload",
    "_LongformStoryboardPayload",
]
