"""Guest-rating history per hotel and review source (for "rating is dropping" warnings)."""

from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class HotelRatingSnapshot(Base):
    """One row per hotel + review source whenever its published rating or review count changes.

    Keyed like the hotel page: hotel_norm(name) + country. The daily job (app.hotels.ranking)
    copies the newest rating each source shows; nothing is estimated.
    """

    __tablename__ = "hotel_rating_snapshots"
    __table_args__ = (
        UniqueConstraint("hotel_key", "country", "source", "observed_on", name="uq_hotel_rating_snapshot"),
    )

    hotel_key: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    rating: Mapped[Decimal] = mapped_column(Numeric(3, 1), nullable=False)
    review_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    positive_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    categories: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    observed_on: Mapped[date] = mapped_column(Date, nullable=False)
