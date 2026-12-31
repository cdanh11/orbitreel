from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin


class JobMode(StrEnum):
    AUTO = "auto"
    MANUAL = "manual"
    OWN_VIDEO = "own_video"
    EXPERIMENT_PIPELINE = "experiment_pipeline"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class OutputStatus(StrEnum):
    DRAFT = "draft"
    PICKED = "picked"
    PUBLISHED = "published"


class ScheduleLogStatus(StrEnum):
    STARTED = "started"
    SUCCESS = "success"
    FAILED = "failed"


class Job(IdMixin, TimestampMixin, Base):
    __tablename__ = "jobs"

    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    mode: Mapped[str] = mapped_column(String(20), default=JobMode.AUTO.value, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=JobStatus.QUEUED.value, nullable=False)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    # Phase 6: manual mode - user selected clip IDs
    selected_clip_ids: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    # Phase 6: own_video mode - user provided video path
    own_video_path: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Phase 7: retry logic
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)

    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Phase 2 SSOT: lease, scheduling, step state machine, idempotency
    lease_owner: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(nullable=True)
    step_state: Mapped[str] = mapped_column(
        String(40), default="planned", server_default="planned", nullable=False
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(160), unique=True, nullable=True)

    outputs: Mapped[list["Output"]] = relationship(back_populates="job")
    steps: Mapped[list["JobStep"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="JobStep.id",
    )


class JobStep(IdMixin, TimestampMixin, Base):
    __tablename__ = "job_steps"

    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    step_name: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", server_default="pending", nullable=False
    )
    attempt: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    payload_json: Mapped[dict] = mapped_column(
        JSON, default=dict, server_default="{}", nullable=False
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)

    job: Mapped[Job] = relationship(back_populates="steps")


class Output(IdMixin, TimestampMixin, Base):
    __tablename__ = "outputs"

    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True
    )
    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    caption_id: Mapped[int | None] = mapped_column(
        ForeignKey("captions.id", ondelete="SET NULL"), nullable=True
    )
    music_id: Mapped[int | None] = mapped_column(
        ForeignKey("music.id", ondelete="SET NULL"), nullable=True
    )

    source_clip_ids: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    candidate_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    thumbnail_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    caption_text: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    hashtags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    status: Mapped[str] = mapped_column(
        String(20), default=OutputStatus.DRAFT.value, nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(nullable=True)

    drive_file_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    drive_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(nullable=True)
    social_package: Mapped[dict] = mapped_column(
        JSON, default=dict, server_default="{}", nullable=False
    )
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    contains_synthetic_media: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )

    job: Mapped[Job | None] = relationship(back_populates="outputs")


class Schedule(IdMixin, TimestampMixin, Base):
    __tablename__ = "schedules"

    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    cron: Mapped[str] = mapped_column(String(60), default="0 6 * * *", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    requested_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(nullable=True)


class ScheduleLog(IdMixin, TimestampMixin, Base):
    __tablename__ = "schedule_logs"

    schedule_id: Mapped[int] = mapped_column(
        ForeignKey("schedules.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default=ScheduleLogStatus.STARTED.value, nullable=False
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
