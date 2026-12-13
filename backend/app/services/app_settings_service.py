"""Settings Adrian can change in the app (Ustawienia), stored in the app_settings table.

Every group has defaults that match the previous hard-coded behaviour, so an empty
table behaves exactly like before. Env vars (IMPORT_COUNTRIES etc.) stay the defaults
for the import scope until something is saved from the app.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.search_profile import scoped_key
from app.enrichment.store import upsert
from app.models.enrichment import AppSetting

IMPORT_KEY = "import_settings"
ALERT_KEY = "alert_settings"
PREFERENCES_KEY = "user_preferences"


class WeatherPrefs(BaseModel):
    """What weather the person likes. Comparisons rate weather against this instead of
    assuming that hotter is always better."""

    air_min: float = Field(24, ge=0, le=45, description="Idealna temp. powietrza od (°C, maks. dzienna)")
    air_max: float = Field(30, ge=0, le=50, description="Idealna temp. powietrza do (°C)")
    sea_min: float | None = Field(22, ge=0, le=35, description="Najzimniejsze morze, jakie akceptujesz")
    heat_tolerance: str = Field("medium", pattern="^(low|medium|high)$", description="Jak znosisz upał")
    rain_matters: bool = True

    @model_validator(mode="after")
    def _order(self) -> "WeatherPrefs":
        if self.air_min > self.air_max:
            self.air_min, self.air_max = self.air_max, self.air_min
        return self


class FlightPrefs(BaseModel):
    """Flight times that eat a day of the holiday (used by the rest-time calculator)."""

    latest_good_outbound: str = Field("14:00", pattern=r"^\d{2}:\d{2}$", description="Wylot później = pierwszy dzień stracony")
    earliest_good_return: str = Field("10:00", pattern=r"^\d{2}:\d{2}$", description="Powrót wcześniej = ostatni dzień stracony")
    avoid_night_flights: bool = False
    transfer_hours: float = Field(1.5, ge=0, le=8, description="Ile średnio trwa transfer lotnisko-hotel")


class VacationPrefs(BaseModel):
    """Work schedule for the vacation-days optimizer (Urlop)."""

    leave_days: int = Field(5, ge=0, le=60, description="Ile dni urlopu chcesz wykorzystać na wyjazd")
    voivodeship: str | None = Field(None, max_length=40, description="Województwo (ferie zimowe)")
    workdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4], description="0 = poniedziałek")
    extra_days_off: list[date] = Field(default_factory=list, description="Dni wolne poza świętami")
    holidays_off: bool = Field(True, description="Święta państwowe są dla Ciebie wolne")
    school_only: bool = Field(False, description="Tylko terminy w wolne od szkoły")
    buffer_after_return: bool = Field(False, description="Dzień wolny po powrocie")
    work_end: str | None = Field(None, pattern=r"^\d{2}:\d{2}$", description="Kończysz pracę o (wylot po pracy)")

    @field_validator("workdays")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        return sorted({int(d) for d in v if 0 <= int(d) <= 6})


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
    # Price errors (app.deals.price_errors): immediate alert after a forced re-read at the agency.
    price_error_alerts: bool = Field(True, description="Natychmiastowy alert o błędach cenowych")
    price_error_min_discount_pct: float = Field(
        40.0, ge=25, le=90, description="O ile % taniej niż mediana podobnych ofert"
    )
    price_error_my_airports_only: bool = Field(
        True, description="Tylko wyloty z moich lotnisk (gdy są ustawione w profilu)"
    )


class UserPreferences(BaseModel):
    """Answers from the start wizard. They decide what "Okazje" shows; "Szukaj" ignores them."""

    onboarded: bool = False
    home_airports: list[str] = Field(default_factory=list, description="Skąd lecisz")
    budget_pp_max: int | None = Field(None, ge=0, description="Budżet za osobę (zł)")
    date_from: date | None = None
    date_to: date | None = None
    nights_min: int | None = Field(None, ge=1, le=30)
    nights_max: int | None = Field(None, ge=1, le=30)
    adults: int = Field(2, ge=1, le=9)
    children: int = Field(0, ge=0, le=9)
    countries: list[str] = Field(default_factory=list)
    meals: list[str] = Field(default_factory=list)
    stars_min: float | None = Field(None, ge=0, le=5)
    min_value_pct: float = Field(15.0, ge=0, le=90, description="Próg okazji: o ile % taniej niż zwykle")
    max_price_age_hours: int = Field(6, ge=1, le=24 * 7, description="Starsze ceny są zablokowane")
    # Profile (added with the profile page). All optional, so older saved answers still load.
    display_name: str | None = Field(None, max_length=60)
    child_ages: list[int] = Field(default_factory=list, description="Wiek dzieci w dniu wyjazdu")
    # Exact birth dates make family prices exact; without them ages are used (app.core.party).
    child_birth_dates: list[date] = Field(default_factory=list, description="Daty urodzenia dzieci")
    family_pricing: bool = Field(True, description="Pobieraj ceny dla mojej rodziny (ITAKA, Rainbow, TUI)")
    budget_total_max: int | None = Field(None, ge=0, description="Budżet na cały wyjazd dla wszystkich (zł)")
    airports_strict: bool = Field(False, description="Także w Szukaj pokazuj tylko wyloty z moich lotnisk")
    weather: WeatherPrefs = Field(default_factory=WeatherPrefs)
    flights: FlightPrefs = Field(default_factory=FlightPrefs)
    tutorial_done: bool = False
    vacation: VacationPrefs = Field(default_factory=VacationPrefs)

    @field_validator("child_ages")
    @classmethod
    def _ages(cls, v: list[int]) -> list[int]:
        return [max(0, min(17, int(a))) for a in v][:9]

    @field_validator("home_airports", "countries", "meals")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        return _clean_list(v)

    @model_validator(mode="after")
    def _ranges(self) -> "UserPreferences":
        if self.nights_min and self.nights_max and self.nights_min > self.nights_max:
            self.nights_min, self.nights_max = self.nights_max, self.nights_min
        if self.date_from and self.date_to and self.date_from > self.date_to:
            self.date_from, self.date_to = self.date_to, self.date_from
        # "children" is the source of truth; ages beyond it are dropped
        self.child_ages = self.child_ages[: self.children]
        today = date.today()
        self.child_birth_dates = sorted(
            d for d in self.child_birth_dates if d <= today and (today.year - d.year) < 19
        )[: self.children]
        return self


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


async def load_preferences(session: AsyncSession, profile_id: str | None = None) -> UserPreferences:
    """Preferences of the given search profile (default: the request's current profile)."""
    raw = await _load(session, scoped_key(PREFERENCES_KEY, profile_id))
    return UserPreferences.model_validate(raw) if raw else UserPreferences()


async def save_preferences(
    session: AsyncSession, value: UserPreferences, profile_id: str | None = None
) -> UserPreferences:
    key = scoped_key(PREFERENCES_KEY, profile_id)
    await upsert(session, AppSetting, "key", {"key": key, "value": value.model_dump(mode="json")})
    return value
