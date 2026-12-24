from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin


class MonetizationOffer(IdMixin, TimestampMixin, Base):
    __tablename__ = "monetization_offers"

    channel_id: Mapped[int | None] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    network: Mapped[str] = mapped_column(String(30), default="amazon", nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    destination_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    cta_text: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    disclosure_text: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    market_region: Mapped[str] = mapped_column(String(16), default="ALL", nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", nullable=False)
    click_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    last_clicked_at: Mapped[datetime | None] = mapped_column(nullable=True)


class OfferClickLog(IdMixin, TimestampMixin, Base):
    __tablename__ = "offer_click_logs"

    offer_id: Mapped[int] = mapped_column(
        ForeignKey("monetization_offers.id", ondelete="CASCADE"), nullable=False
    )
    referrer: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    user_agent: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    clicked_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)
