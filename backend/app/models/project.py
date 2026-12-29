from enum import StrEnum

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin


class ProjectStatus(StrEnum):
    DRAFT = "draft"
    ANALYZING = "analyzing"
    SCRIPTING = "scripting"
    AWAITING_SCRIPT_APPROVAL = "awaiting_script_approval"
    SOURCING = "sourcing"
    RENDERING = "rendering"
    QA_CHECKING = "qa_checking"
    AWAITING_REVIEW = "awaiting_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"


class ApprovalMode(StrEnum):
    REVIEW_SCRIPT = "review_script"
    REVIEW_OUTPUT = "review_output"
    FULL_AUTO = "full_auto"


class SceneVisualType(StrEnum):
    PRODUCT_IMAGE = "product_image"
    STOCK_VIDEO = "stock_video"
    STOCK_IMAGE = "stock_image"
    AI_IMAGE = "ai_image"
    AI_VIDEO_SLOT = "ai_video_slot"


class ProductionProject(IdMixin, TimestampMixin, Base):
    __tablename__ = "projects"

    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    content_type: Mapped[str] = mapped_column(
        String(40), default="product_affiliate", nullable=False
    )
    source_mode: Mapped[str] = mapped_column(String(40), default="ui", nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), default=ProjectStatus.DRAFT.value, nullable=False
    )
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    language: Mapped[str] = mapped_column(String(16), default="vi", nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="9:16", nullable=False)
    approval_mode: Mapped[str] = mapped_column(
        String(32), default=ApprovalMode.REVIEW_OUTPUT.value, nullable=False
    )
    voice_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    brief_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    input_assets: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    audience_analysis: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    script_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    social_package: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    qa_report: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    output_id: Mapped[int | None] = mapped_column(
        ForeignKey("outputs.id", ondelete="SET NULL"), nullable=True
    )
    music_id: Mapped[int | None] = mapped_column(
        ForeignKey("music.id", ondelete="SET NULL"), nullable=True
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    pillar: Mapped[str] = mapped_column(
        String(60), default="general", server_default="general", nullable=False
    )
    series_slug: Mapped[str] = mapped_column(
        String(120), default="", server_default="", nullable=False
    )
    episode_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    contains_synthetic_media: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )

    scenes: Mapped[list["ProjectScene"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProjectScene.scene_index",
    )


class ProjectScene(IdMixin, TimestampMixin, Base):
    __tablename__ = "project_scenes"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    scene_index: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(40), default="body", nullable=False)

    narration_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    on_screen_text: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    overlay_badge: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    visual_type: Mapped[str] = mapped_column(
        String(40), default=SceneVisualType.STOCK_IMAGE.value, nullable=False
    )
    visual_query: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    visual_prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    preferred_input_index: Mapped[int | None] = mapped_column(Integer, nullable=True)

    asset_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    asset_source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    asset_license: Mapped[str | None] = mapped_column(String(120), nullable=True)
    asset_attribution: Mapped[str | None] = mapped_column(String(300), nullable=True)

    motion_effect: Mapped[str] = mapped_column(String(40), default="zoom_in", nullable=False)
    transition_in: Mapped[str] = mapped_column(String(40), default="fade", nullable=False)
    sfx_cue: Mapped[str] = mapped_column(String(40), default="none", nullable=False)

    tts_audio_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tts_duration_s: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    word_timings: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    duration_s: Mapped[float] = mapped_column(Float, default=5.0, nullable=False)

    project: Mapped[ProductionProject] = relationship(back_populates="scenes")
