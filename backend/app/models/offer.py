from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.enums import MealType, Provider, TransportType


class Offer(Base):
    """Normalized travel offer from any provider.

    The unique constraint on (provider, external_id, departure_date,
    departure_city, adults, children) identifies the same bookable product
    across successive imports so we can track price changes.
    """

    __tablename__ = "offers"

    # Provider identification
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)

    # Destination
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    region: Mapped[str | None] = mapped_column(String(200), nullable=True)
    city: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Hotel
    hotel_name: Mapped[str] = mapped_column(String(500), nullable=False)
    hotel_stars: Mapped[float | None] = mapped_column(Numeric(2, 1), nullable=True)
    hotel_rating: Mapped[float | None] = mapped_column(Numeric(3, 1), nullable=True)

    # Travel dates
    departure_date: Mapped[date] = mapped_column(Date, nullable=False)
    return_date: Mapped[date] = mapped_column(Date, nullable=False)
    duration_nights: Mapped[int] = mapped_column(Integer, nullable=False)

    # Departure
    departure_city: Mapped[str] = mapped_column(String(100), nullable=False)

    # Travelers
    adults: Mapped[int] = mapped_column(Integer, nullable=False)
    children: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # "" = provider's default listing; "2+2:4,9" = priced for this party (app.core.party)
    party_key: Mapped[str] = mapped_column(
        String(40), nullable=False, default="", server_default=""
    )
    child_ages: Mapped[list | None] = mapped_column(JSONB, nullable=True)

    # Offer details
    meal_type: Mapped[str] = mapped_column(String(50), nullable=False)
    transport_type: Mapped[str] = mapped_column(String(50), nullable=False)

    # Pricing
    price_total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    price_per_person: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="PLN")

    # Links
    offer_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    image_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    # Guest reviews as shown by the provider (see NormalizedOffer)
    review_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    review_details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Flight times "HH:MM" (local) when the provider shows them; None = unknown
    outbound_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    return_time: Mapped[str | None] = mapped_column(String(5), nullable=True)

    # Hotel facts (app.hotels): agency coordinates + facility tags, then distance to the
    # nearest OSM beach and driving time from the airport, copied from hotel_places so
    # they can be filtered. None = unknown.
    hotel_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    hotel_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    hotel_features: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # this agency's
    # union over every agency selling the hotel (hotel_places.features); filters use this
    hotel_tags: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    arrival_airport: Mapped[str | None] = mapped_column(String(3), nullable=True)
    beach_m: Mapped[int | None] = mapped_column(Integer, nullable=True)
    transfer_min: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Variant identity (app.deals.variant): hotel + date + nights + airport + room + board
    # + party. Prices are compared only within one variant_key; product_fp changes when
    # the product changes (flight times, return date, room) without the price saying so.
    hotel_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    room_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    variant_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    product_fp: Mapped[str | None] = mapped_column(String(16), nullable=True)

    # Scoring. deal_score is the single score (app.deals.engine); travel_score
    # mirrors it for older clients.
    travel_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deal_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deal_details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    deal_scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Last re-check of this offer at the source (app.deals.verify):
    # confirmed | changed | gone | unverifiable; details holds old/new price and
    # changed conditions. None = never re-checked.
    price_check_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    price_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    price_check_details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Status
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # available | gone_variant (hotel still listed, this variant not) | gone_hotel | departed
    availability_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="available", server_default="available"
    )
    unavailable_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    price_history: Mapped[list["PriceHistory"]] = relationship(
        back_populates="offer",
        cascade="all, delete-orphan",
        order_by="PriceHistory.recorded_at",
        lazy="selectin",
    )

    __table_args__ = (
        UniqueConstraint(
            "provider",
            "external_id",
            "departure_date",
            "departure_city",
            "adults",
            "children",
            "party_key",
            name="uq_offer_identity",
        ),
        Index("ix_offer_party_key", "party_key"),
        Index("ix_offer_provider", "provider"),
        Index("ix_offer_country", "country"),
        Index("ix_offer_departure_date", "departure_date"),
        Index("ix_offer_price_per_person", "price_per_person"),
        Index("ix_offer_travel_score", "travel_score"),
        Index("ix_offer_deal_score", "deal_score"),
        Index("ix_offer_is_available", "is_available"),
        Index("ix_offer_last_seen_at", "last_seen_at"),
        Index("ix_offer_unavailable_since", "unavailable_since"),
        Index("ix_offer_variant_key", "provider", "variant_key"),
    )

    def __repr__(self) -> str:
        return (
            f"<Offer {self.provider}:{self.external_id} "
            f"{self.hotel_name} {self.departure_date}>"
        )


# Avoid circular import — PriceHistory is imported at module level for the relationship string ref.
from app.models.price_history import PriceHistory  # noqa: E402, F401
