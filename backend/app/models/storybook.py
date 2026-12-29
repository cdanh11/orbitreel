from enum import StrEnum

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin


class StoryStatus(StrEnum):
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"
    ARCHIVED = "archived"


class StoryEngineStyle(StrEnum):
    SKETCHBOOK_2D = "sketchbook_2d"
    NEO_BRUTALIST_CHIBI = "neo_brutalist_chibi"
    EXPLAINER_3D = "explainer_3d"


class StorybookEntry(IdMixin, TimestampMixin, Base):
    __tablename__ = "storybook_entries"

    title: Mapped[str] = mapped_column(String(240), nullable=False)
    premise: Mapped[str] = mapped_column(Text, default="", nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="knowledge", nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="vi", nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="9:16", nullable=False)
    duration_s: Mapped[int] = mapped_column(Integer, default=45, nullable=False)
    engine_style: Mapped[str] = mapped_column(
        String(40), default=StoryEngineStyle.SKETCHBOOK_2D.value, nullable=False
    )
    explainer_slug: Mapped[str] = mapped_column(
        String(80), default="kurzgesagt-cosmos", nullable=False
    )
    brand_label: Mapped[str] = mapped_column(String(80), default="ORBITREEL", nullable=False)
    reference_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    channel_id: Mapped[int | None] = mapped_column(
        ForeignKey("channels.id", ondelete="SET NULL"), nullable=True
    )
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default=StoryStatus.QUEUED.value, nullable=False
    )
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    last_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes_json: Mapped[dict] = mapped_column(
        JSON, default=dict, server_default="{}", nullable=False
    )
