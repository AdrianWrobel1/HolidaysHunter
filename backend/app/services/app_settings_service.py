"""Settings Adrian can change in the app (Ustawienia), stored in the app_settings table.

Every group has defaults that match the previous hard-coded behaviour, so an empty
table behaves exactly like before. Env vars (IMPORT_COUNTRIES etc.) stay the defaults
for the import scope until something is saved from the app.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.enrichment.store import upsert
from app.models.enrichment import AppSetting

IMPORT_KEY = "import_settings"
ALERT_KEY = "alert_settings"


def _clean_list(values: list[str]) -> list[str]:
    seen: list[str] = []
    for v in values:
        v = (v or "").strip()
        if v and v not in seen:
            seen.append(v)
    return seen


class ImportSettings(BaseModel):
    """What the scheduler imports and how often."""

    countries: list[str] = Field(default_factory=lambda: list(settings.import_country_list))
    departure_cities: list[str] = Field(default_factory=lambda: list(settings.import_departure_city_list))
    interval_minutes: int = Field(default_factory=lambda: settings.import_interval_minutes, ge=15, le=24 * 60)
    include_profile_countries: bool = Field(default_factory=lambda: settings.import_profile_countries)
    paused: bool = False

    @field_validator("countries", "departure_cities")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        return _clean_list(v)


class AlertSettings(BaseModel):
    """Thresholds for Telegram alerts (defaults = values used since the deal engine shipped)."""

    watch_min_drop_pct: float = Field(2.0, ge=0, le=90)
    watch_min_drop_pln: float = Field(30.0, ge=0)
    search_min_drop_pct: float = Field(3.0, ge=0, le=90)
    search_min_drop_pln: float = Field(50.0, ge=0)
    max_per_search: int = Field(5, ge=1, le=50)
    good_deal_score: int = Field(62, ge=0, le=100, description="Próg dla 'Dobra cena i lepsze'")
    great_deal_score: int = Field(80, ge=0, le=100, description="Próg dla 'Tylko super okazje'")


async def _load(session: AsyncSession, key: str) -> dict | None:
    row = (await session.execute(select(AppSetting).where(AppSetting.key == key))).scalar_one_or_none()
    return row.value if row else None


async def load_import_settings(session: AsyncSession) -> ImportSettings:
    raw = await _load(session, IMPORT_KEY)
    return ImportSettings.model_validate(raw) if raw else ImportSettings()


async def save_import_settings(session: AsyncSession, value: ImportSettings) -> ImportSettings:
    await upsert(session, AppSetting, "key", {"key": IMPORT_KEY, "value": value.model_dump()})
    return value


async def load_alert_settings(session: AsyncSession) -> AlertSettings:
    raw = await _load(session, ALERT_KEY)
    return AlertSettings.model_validate(raw) if raw else AlertSettings()


async def save_alert_settings(session: AsyncSession, value: AlertSettings) -> AlertSettings:
    await upsert(session, AppSetting, "key", {"key": ALERT_KEY, "value": value.model_dump()})
    return value


def policy_min_score(policy: str | None, alert: AlertSettings) -> int | None:
    """Minimum deal score for a saved search's notification policy."""
    return {
        "MUST_SEE_ONLY": alert.great_deal_score,
        "HIGH_AND_MUST_SEE": alert.good_deal_score,
        "ALL_ALERTS": 0,
        "DAILY_DIGEST": None,
    }.get(policy or "HIGH_AND_MUST_SEE", alert.good_deal_score)
