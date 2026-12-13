"""One hotel's location facts, shared by all its offers (any agency)."""

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class HotelPlace(Base):
    """Keyed by normalized hotel name + country (app.services.personal_service.hotel_norm).

    Coordinates come from the agency (ITAKA, TUI) or, when no agency gives them, from
    OpenStreetMap Nominatim by hotel name. Beach distance is measured to the nearest
    OpenStreetMap natural=beach; transfer time is OSRM driving time from the airport.
    """

    __tablename__ = "hotel_places"

    key: Mapped[str] = mapped_column(String(700), nullable=False, unique=True)
    hotel_name: Mapped[str] = mapped_column(String(500), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    region: Mapped[str | None] = mapped_column(String(200), nullable=True)

    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    # agency | nominatim | none
    coords_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # union of facility tags (app.hotels.features) over all agencies' offers
    features: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    arrival_airport: Mapped[str | None] = mapped_column(String(3), nullable=True)

    # metres to the nearest OSM beach; None = not checked or none within the search radius
    beach_m: Mapped[int | None] = mapped_column(Integer, nullable=True)
    beach_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    beach_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    airport_iata: Mapped[str | None] = mapped_column(String(3), nullable=True)
    airport_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    transfer_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    transfer_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    # osrm | estimate
    transfer_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    transfer_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
