from datetime import datetime

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin


class ChannelMetricSnapshot(IdMixin, TimestampMixin, Base):
    __tablename__ = "channel_metric_snapshots"

    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    subscribers: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_views: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    long_views: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    shorts_views: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    watch_hours_365d: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    shorts_views_90d: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    live_video_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    scheduled_video_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_rpm_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    source: Mapped[str] = mapped_column(String(30), default="simulated", nullable=False)
    synced_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)


class PublishRecord(IdMixin, TimestampMixin, Base):
    __tablename__ = "publish_records"

    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    output_id: Mapped[int | None] = mapped_column(
        ForeignKey("outputs.id", ondelete="SET NULL"), nullable=True
    )
    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(30), default="youtube", nullable=False)
    remote_video_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    remote_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    title: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    visibility: Mapped[str] = mapped_column(String(20), default="scheduled", nullable=False)
    scheduled_publish_at: Mapped[datetime | None] = mapped_column(nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="queued", nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class ChannelComment(IdMixin, TimestampMixin, Base):
    __tablename__ = "channel_comments"

    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    remote_video_id: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    video_title: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    remote_comment_id: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    author_name: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(nullable=True)
    ai_suggested_reply: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reply_status: Mapped[str] = mapped_column(String(30), default="new", nullable=False)
    replied_at: Mapped[datetime | None] = mapped_column(nullable=True)


class EditorialAudit(IdMixin, TimestampMixin, Base):
    __tablename__ = "editorial_audits"

    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    trend_topic_id: Mapped[int | None] = mapped_column(
        ForeignKey("trend_topics.id", ondelete="CASCADE"), nullable=True
    )
    stage: Mapped[str] = mapped_column(String(30), nullable=False)
    topic_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rpm_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    safety_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    policy_flags: Mapped[list[str]] = mapped_column(
        JSON, default=list, server_default="[]", nullable=False
    )
    decision: Mapped[str] = mapped_column(String(30), nullable=False)
    reasoning: Mapped[str] = mapped_column(Text, default="", nullable=False)
