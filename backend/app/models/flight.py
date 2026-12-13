"""Flight fares observed from the Aviasales Data API and flight alert rules.

``FlightFare`` keeps, per route, departure date, trip length and day of
observation, the lowest price seen that day. That history is what "typical
fare" and deal detection are computed from (app/flights/deals.py).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class FlightFare(Base):
    __tablename__ = "flight_fares"

    # IATA city codes (WAW covers Chopin and Modlin).
    origin: Mapped[str] = mapped_column(String(3), nullable=False)
    destination: Mapped[str] = mapped_column(String(3), nullable=False)
    origin_airport: Mapped[str | None] = mapped_column(String(3), nullable=True)
    destination_airport: Mapped[str | None] = mapped_column(String(3), nullable=True)
    depart_date: Mapped[date] = mapped_column(Date, nullable=False)
    return_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # 0 = one way, otherwise nights between outbound and return.
    trip_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Price for one adult, in PLN.
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    airline: Mapped[str | None] = mapped_column(String(3), nullable=True)
    flight_number: Mapped[str | None] = mapped_column(String(10), nullable=True)
    transfers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    return_transfers: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # ISO 8601 with the airport's UTC offset, e.g. "2027-02-14T06:35:00+01:00". Kept as text:
    # a timestamptz column would come back in UTC and lose the local hour shown to users.
    departure_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    return_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Path returned by the API, e.g. "/search/WAW1502BCN1?t=...". Booking URL is built from it.
    link: Mapped[str | None] = mapped_column(Text, nullable=True)
    found_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    gate: Mapped[str | None] = mapped_column(String(60), nullable=True)
    observed_on: Mapped[date] = mapped_column(Date, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # "collect" (scheduler), "search" (user search), "special" (Aviasales special offer).
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="collect")
    # "any" (cheapest; used for history/stats), "direct" or "day" (cheapest of that kind
    # when the cheapest itinerary has a stopover / night leg). See save_fares().
    variant: Mapped[str] = mapped_column(String(10), nullable=False, default="any")

    __table_args__ = (
        UniqueConstraint(
            "origin",
            "destination",
            "depart_date",
            "trip_days",
            "observed_on",
            "variant",
            name="uq_flight_fare_daily",
        ),
        Index("ix_flight_fares_route", "origin", "destination", "trip_days", "depart_date"),
        Index("ix_flight_fares_observed_at", "observed_at"),
    )


class FlightWatch(Base):
    """A flight alert rule ("powiadom mnie, gdy ...")."""

    __tablename__ = "flight_watches"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    origins: Mapped[list[str]] = mapped_column(ARRAY(String(3)), nullable=False)
    # Empty = anywhere.
    destinations: Mapped[list[str]] = mapped_column(ARRAY(String(3)), nullable=False, default=list)
    date_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    one_way: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    min_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    # Minimum discount vs typical fare, in percent (e.g. 25). Null = price limit only.
    min_discount_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    direct_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    avoid_night: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class FlightWatchNotification(Base):
    """Last alert sent for a watch + fare (route, dates), to avoid repeats."""

    __tablename__ = "flight_watch_notifications"

    watch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flight_watches.id", ondelete="CASCADE"), nullable=False
    )
    fare_key: Mapped[str] = mapped_column(String(60), nullable=False)
    last_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("watch_id", "fare_key", name="uq_flight_watch_notification"),
    )
