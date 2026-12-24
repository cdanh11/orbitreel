import re
import unicodedata
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

_NON_SLUG = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(c for c in normalized if not unicodedata.combining(c))
    return _NON_SLUG.sub("-", ascii_only.lower()).strip("-") or "kenh"


class ChannelBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    template: str = "title_card"
    voice_enabled: bool = False
    voice: str | None = None
    music_mood: str | None = None
    source_query: str = Field(default="", max_length=200)
    duration_s: int = Field(default=30, ge=5, le=180)
    width: int = Field(default=1080, ge=240)
    height: int = Field(default=1920, ge=240)
    fps: int = Field(default=30, ge=15, le=60)
    accent_color: str = Field(default="#3fb950", max_length=9)
    font_name: str = Field(default="BeVietnamPro-SemiBold", max_length=80)
    watermark: bool = False
    content_type: str = Field(default="product_affiliate", max_length=40)
    language: str = Field(default="vi", max_length=16)
    aspect_ratio: str = Field(default="9:16", max_length=16)
    approval_mode: str = Field(default="review_output", max_length=32)
    persona: dict[str, Any] = Field(default_factory=dict)
    market_region: str = Field(default="VN", max_length=16)
    timezone: str = Field(default="Asia/Ho_Chi_Minh", max_length=60)
    fleet_code: str = Field(default="", max_length=16)
    niche: str = Field(default="", max_length=160)
    target_format: str = Field(default="hybrid", max_length=20)
    monetization_mode: str = Field(default="adsense_ypp", max_length=30)
    monetization_config: dict[str, Any] = Field(default_factory=dict)
    youtube_channel_id: str | None = Field(default=None, max_length=120)
    youtube_handle: str | None = Field(default=None, max_length=120)
    oauth_connected: bool = False
    posting_schedule_label: str = Field(default="", max_length=120)
    active: bool = True


class ChannelCreate(ChannelBase):
    pass


class ChannelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    template: str | None = None
    voice_enabled: bool | None = None
    voice: str | None = None
    music_mood: str | None = None
    source_query: str | None = Field(default=None, max_length=200)
    duration_s: int | None = Field(default=None, ge=5, le=180)
    accent_color: str | None = Field(default=None, max_length=9)
    font_name: str | None = Field(default=None, max_length=80)
    watermark: bool | None = None
    content_type: str | None = Field(default=None, max_length=40)
    language: str | None = Field(default=None, max_length=16)
    aspect_ratio: str | None = Field(default=None, max_length=16)
    approval_mode: str | None = Field(default=None, max_length=32)
    persona: dict[str, Any] | None = None
    market_region: str | None = Field(default=None, max_length=16)
    timezone: str | None = Field(default=None, max_length=60)
    fleet_code: str | None = Field(default=None, max_length=16)
    niche: str | None = Field(default=None, max_length=160)
    target_format: str | None = Field(default=None, max_length=20)
    monetization_mode: str | None = Field(default=None, max_length=30)
    monetization_config: dict[str, Any] | None = None
    youtube_channel_id: str | None = Field(default=None, max_length=120)
    youtube_handle: str | None = Field(default=None, max_length=120)
    oauth_connected: bool | None = None
    posting_schedule_label: str | None = Field(default=None, max_length=120)
    active: bool | None = None


class ChannelOut(ChannelBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    caption_count: int = 0


class CaptionBase(BaseModel):
    hook: str = Field(default="", max_length=200)
    text: str = Field(min_length=1, max_length=1000)
    hashtags: list[str] = Field(default_factory=list)
    active: bool = True


class CaptionCreate(CaptionBase):
    pass


class CaptionUpdate(BaseModel):
    hook: str | None = Field(default=None, max_length=200)
    text: str | None = Field(default=None, min_length=1, max_length=1000)
    hashtags: list[str] | None = None
    active: bool | None = None


class CaptionOut(CaptionBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int
    used_count: int
    last_used_at: datetime | None


class MusicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    path: str
    title: str
    mood: str
    bpm: float | None
    duration_s: float
    license: str
    used_count: int


class MusicScanResult(BaseModel):
    added: int
    removed: int
    total: int


class TemplateOut(BaseModel):
    id: str
    label: str
