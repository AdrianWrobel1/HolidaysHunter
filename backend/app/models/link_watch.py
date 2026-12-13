"""Offers watched from a pasted agency link ("Wklej link i obserwuj").

A link is matched to an imported Offer when we have it (then the regular watchlist does the
alerts). Until then, or when the agency page is the only source, the app reads the offer
page itself and keeps its own price points in ``link_watch_prices``.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class LinkWatch(Base):
    __tablename__ = "link_watches"

    url: Mapped[str] = mapped_column(Text, nullable=False)
    # identity of the link (external_id, url key or url) — one watch per offer
    link_key: Mapped[str] = mapped_column(String(600), nullable=False, unique=True)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    parsed: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # matched | hotel | pending | gone | failed
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    # exact | same_trip | same_hotel | page
    match_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    offer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("offers.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    hotel_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    departure_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    nights: Mapped[int | None] = mapped_column(Integer, nullable=True)
    departure_city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    adults: Mapped[int | None] = mapped_column(Integer, nullable=True)
    children: Mapped[int | None] = mapped_column(Integer, nullable=True)
    first_price_per_person: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    last_price_per_person: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    last_price_total: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    min_price_per_person: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    # price last sent in a Telegram alert (page-only watches; matched ones use the watchlist)
    last_notified_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    target_price_per_person: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    offer: Mapped["Offer | None"] = relationship(lazy="selectin")
    prices: Mapped[list["LinkWatchPrice"]] = relationship(
        back_populates="watch", cascade="all, delete-orphan", lazy="selectin",
        order_by="LinkWatchPrice.checked_at",
    )

    __table_args__ = (
        Index("ix_link_watches_status", "status"),
        Index("ix_link_watches_offer_id", "offer_id"),
    )


class LinkWatchPrice(Base):
    __tablename__ = "link_watch_prices"

    watch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("link_watches.id", ondelete="CASCADE"), nullable=False
    )
    price_per_person: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    price_total: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # import (matched Offer row) | page (read from the agency page)
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    watch: Mapped[LinkWatch] = relationship(back_populates="prices")

    __table_args__ = (Index("ix_link_watch_prices_watch_id", "watch_id", "checked_at"),)


from app.models.offer import Offer  # noqa: E402, F401
