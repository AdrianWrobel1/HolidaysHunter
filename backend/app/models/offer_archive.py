from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class OfferPriceArchive(Base):
    """Summary of old offers deleted by the retention job (app/maintenance/retention.py).

    One row per group of similar offers (agency, country, region, departure month, nights,
    board, stars, party) and clean-up day. Keeps "how much did such a trip cost back then"
    after the individual offers and their price history are gone.
    """

    __tablename__ = "offer_price_archive"

    archived_on: Mapped[date] = mapped_column(Date, nullable=False)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    region: Mapped[str | None] = mapped_column(String(200), nullable=True)
    departure_month: Mapped[date] = mapped_column(Date, nullable=False)  # first day of month
    duration_nights: Mapped[int] = mapped_column(Integer, nullable=False)
    meal_type: Mapped[str] = mapped_column(String(50), nullable=False)
    hotel_stars: Mapped[Decimal | None] = mapped_column(Numeric(2, 1), nullable=True)
    adults: Mapped[int] = mapped_column(Integer, nullable=False)
    children: Mapped[int] = mapped_column(Integer, nullable=False)
    offers: Mapped[int] = mapped_column(Integer, nullable=False)
    # per person, PLN: last known price of each offer, and the lowest it ever had
    price_min: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    price_median: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    price_avg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    price_max: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    lowest_seen_median: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    price_changes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (Index("ix_offer_price_archive_lookup", "country", "departure_month"),)
