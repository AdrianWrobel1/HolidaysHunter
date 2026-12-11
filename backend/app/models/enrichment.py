"""Cached data for offer enrichments: destination coordinates, climate normals, app settings."""

from datetime import datetime

from sqlalchemy import DateTime, Float, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class DestinationLocation(Base):
    """Coordinates used for a destination (country + region/city), resolved once and reused.

    ``source`` is "curated" (built-in table), "geocoding" (Open-Meteo geocoding API),
    "country_fallback" or "manual" (set through the API; never overwritten automatically).
    """

    __tablename__ = "destination_locations"

    key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    label: Mapped[str] = mapped_column(String(300), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False)


class ClimateNormals(Base):
    """Day-of-year averages for one grid point, computed from several past years of
    Open-Meteo ERA5 (air) and marine (sea surface) data."""

    __tablename__ = "climate_normals"

    grid_key: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    # {"years": [2021, ...], "sea_years": [...], "days": {"07-15": {"tmax": .., ...}}}
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AppSetting(Base):
    """Small key/value store for single-user settings (e.g. trip cost assumptions)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
