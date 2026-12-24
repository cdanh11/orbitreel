from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin


class TemplateKind(StrEnum):
    TITLE_CARD = "title_card"
    KARAOKE = "karaoke"
    MINIMAL_HOOK = "minimal_hook"


TEMPLATE_LABELS: dict[TemplateKind, str] = {
    TemplateKind.TITLE_CARD: "Title card + caption tĩnh",
    TemplateKind.KARAOKE: "Phụ đề karaoke từng từ",
    TemplateKind.MINIMAL_HOOK: "Hook ngắn tối giản",
}


class Channel(IdMixin, TimestampMixin, Base):
    __tablename__ = "channels"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)

    template: Mapped[str] = mapped_column(
        String(40), default=TemplateKind.TITLE_CARD.value, nullable=False
    )
    voice_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    voice: Mapped[str | None] = mapped_column(String(80), nullable=True)
    music_mood: Mapped[str | None] = mapped_column(String(60), nullable=True)
    source_query: Mapped[str] = mapped_column(String(200), default="", nullable=False)

    duration_s: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    width: Mapped[int] = mapped_column(Integer, default=1080, nullable=False)
    height: Mapped[int] = mapped_column(Integer, default=1920, nullable=False)
    fps: Mapped[int] = mapped_column(Integer, default=30, nullable=False)

    accent_color: Mapped[str] = mapped_column(String(9), default="#3fb950", nullable=False)
    font_name: Mapped[str] = mapped_column(
        String(80), default="BeVietnamPro-SemiBold", nullable=False
    )
    watermark: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    content_type: Mapped[str] = mapped_column(
        String(40), default="product_affiliate", server_default="product_affiliate", nullable=False
    )
    language: Mapped[str] = mapped_column(
        String(16), default="vi", server_default="vi", nullable=False
    )
    aspect_ratio: Mapped[str] = mapped_column(
        String(16), default="9:16", server_default="9:16", nullable=False
    )
    approval_mode: Mapped[str] = mapped_column(
        String(32), default="review_output", server_default="review_output", nullable=False
    )
    persona: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}", nullable=False)

    market_region: Mapped[str] = mapped_column(
        String(16), default="VN", server_default="VN", nullable=False
    )
    timezone: Mapped[str] = mapped_column(
        String(60), default="Asia/Ho_Chi_Minh", server_default="Asia/Ho_Chi_Minh", nullable=False
    )
    fleet_code: Mapped[str] = mapped_column(
        String(16), default="", server_default="", nullable=False
    )
    niche: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    target_format: Mapped[str] = mapped_column(
        String(20), default="hybrid", server_default="hybrid", nullable=False
    )
    monetization_mode: Mapped[str] = mapped_column(
        String(30), default="adsense_ypp", server_default="adsense_ypp", nullable=False
    )
    monetization_config: Mapped[dict] = mapped_column(
        JSON, default=dict, server_default="{}", nullable=False
    )
    youtube_channel_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    youtube_handle: Mapped[str | None] = mapped_column(String(120), nullable=True)
    oauth_connected: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )
    posting_schedule_label: Mapped[str] = mapped_column(
        String(120), default="", server_default="", nullable=False
    )

    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    captions: Mapped[list["Caption"]] = relationship(
        back_populates="channel", cascade="all, delete-orphan", passive_deletes=True
    )


class Caption(IdMixin, TimestampMixin, Base):
    __tablename__ = "captions"

    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    hook: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    text: Mapped[str] = mapped_column(String(1000), nullable=False)
    hashtags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(nullable=True)

    channel: Mapped[Channel] = relationship(back_populates="captions")


class Music(IdMixin, TimestampMixin, Base):
    __tablename__ = "music"

    path: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    mood: Mapped[str] = mapped_column(String(60), default="calm", nullable=False)
    bpm: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    license: Mapped[str] = mapped_column(String(120), default="royalty-free", nullable=False)

    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(nullable=True)


class Clip(IdMixin, TimestampMixin, Base):
    __tablename__ = "clips"
    __table_args__ = (UniqueConstraint("provider", "source_id", name="uq_clip_provider_source"),)

    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    source_id: Mapped[str] = mapped_column(String(80), nullable=False)
    page_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    file_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    path: Mapped[str | None] = mapped_column(String(500), nullable=True)

    query: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    orientation: Mapped[str] = mapped_column(String(20), default="portrait", nullable=False)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    width: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    height: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    downloaded_at: Mapped[datetime | None] = mapped_column(nullable=True)

    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(nullable=True)
