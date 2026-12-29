from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin


class AutomationKind(StrEnum):
    HEALING_RANDOM = "healing_random"
    INBOX_WATCH = "inbox_watch"
    PRODUCT_QUEUE = "product_queue"
    TREND_VIDEO = "trend_video"
    PHYSICS_ASMR = "physics_asmr"
    AI_VISUAL_STORY = "ai_visual_story"
    EXPLAINER_3D = "explainer_3d"
    STORYBOOK_FACTORY = "storybook_factory"


class TrendStatus(StrEnum):
    NEW = "new"
    QUEUED = "queued"
    PRODUCED = "produced"
    DISMISSED = "dismissed"


class QueueItemStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


class AutomationRule(IdMixin, TimestampMixin, Base):
    __tablename__ = "automation_rules"

    name: Mapped[str] = mapped_column(String(140), nullable=False)
    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    cron: Mapped[str] = mapped_column(String(60), default="0 6 * * *", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    videos_per_run: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="9:16", nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="vi", nullable=False)
    voice_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approval_mode: Mapped[str] = mapped_column(String(30), default="review_output", nullable=False)
    config_json: Mapped[dict] = mapped_column(
        JSON, default=dict, server_default="{}", nullable=False
    )

    last_run_at: Mapped[datetime | None] = mapped_column(nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class TrendTopic(IdMixin, TimestampMixin, Base):
    __tablename__ = "trend_topics"

    source: Mapped[str] = mapped_column(String(40), nullable=False)
    region: Mapped[str] = mapped_column(String(16), default="VN", nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="general", nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default=TrendStatus.NEW.value, nullable=False)
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    discovered_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)


class ProductQueueItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "product_queue"

    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    price: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    highlights: Mapped[str] = mapped_column(Text, default="", nullable=False)
    product_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    image_paths: Mapped[list[str]] = mapped_column(
        JSON, default=list, server_default="[]", nullable=False
    )
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default=QueueItemStatus.QUEUED.value, nullable=False
    )
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class DailyDigest(IdMixin, TimestampMixin, Base):
    __tablename__ = "daily_digests"

    digest_date: Mapped[str] = mapped_column(String(10), unique=True, nullable=False)
    summary_json: Mapped[dict] = mapped_column(
        JSON, default=dict, server_default="{}", nullable=False
    )
    notified_at: Mapped[datetime | None] = mapped_column(nullable=True)
