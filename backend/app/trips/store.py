"""JSON state for trip features, kept in app_settings (single user, no migration)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enrichment.store import upsert
from app.models.enrichment import AppSetting

PURCHASES_KEY = "purchases"
HOTEL_NOTES_KEY = "hotel_notes"
WEEKLY_REPORT_KEY = "weekly_report"
RISK_NOTES_KEY = "risk_notes"
ITINERARY_CACHE_KEY = "itinerary_cache"
DIY_SETTINGS_KEY = "diy_settings"
TRAVEL_DOCUMENTS_KEY = "travel_documents"
TODAY_VISITS_KEY = "today_visits"


def _now() -> datetime:
    return datetime.now(UTC)


async def load_json(session: AsyncSession, key: str) -> dict | None:
    row = (await session.execute(select(AppSetting).where(AppSetting.key == key))).scalar_one_or_none()
    return row.value if row else None


async def lock_json(session: AsyncSession, key: str) -> dict | None:
    """Same as load_json but row-locked until commit (read-modify-write from two taps)."""
    row = (
        await session.execute(select(AppSetting).where(AppSetting.key == key).with_for_update())
    ).scalar_one_or_none()
    return row.value if row else None


async def save_json(session: AsyncSession, key: str, value: dict[str, Any]) -> None:
    await upsert(session, AppSetting, "key", {"key": key, "value": value})


# --- purchases ------------------------------------------------------------------------------


class Purchase(BaseModel):
    """An offer Adrian bought. The offer row keeps being imported, so its price stays fresh."""

    offer_id: str
    bought_at: datetime = Field(default_factory=_now)
    paid_pp: float = Field(..., gt=0, description="Zapłacona cena za osobę")
    paid_total: float | None = Field(None, gt=0)
    persons: int = Field(2, ge=1, le=12)
    booking_ref: str | None = Field(None, max_length=80)
    note: str | None = Field(None, max_length=500)
    # snapshot, so the purchase still makes sense when the offer row disappears
    provider: str = ""
    hotel_name: str = ""
    country: str = ""
    region: str | None = None
    departure_date: date | None = None
    return_date: date | None = None
    duration_nights: int | None = None
    departure_city: str = ""
    meal_type: str = ""
    # party the price was for; alternatives must be for the same party (None = older entry)
    adults: int | None = None
    children: int | None = None
    transport_type: str | None = None
    # product fingerprint at purchase (board, room, return date, flight times); a later
    # import can change the same row into a different product
    product_fp: str | None = None
    offer_url: str | None = None
    # tracking state
    lowest_seen_pp: float | None = None
    lowest_seen_at: datetime | None = None
    last_alert_pp: float | None = None
    last_checked_at: datetime | None = None
    archived: bool = False
    # "before you go" checklist (app.trips.checklist): ticked item ids, Telegram reminder state
    checklist_done: list[str] = Field(default_factory=list)
    reminded_on: date | None = None
    reminded_items: list[str] = Field(default_factory=list)


class Purchases(BaseModel):
    items: list[Purchase] = Field(default_factory=list)

    def find(self, offer_id: str) -> Purchase | None:
        return next((p for p in self.items if p.offer_id == offer_id), None)


async def load_purchases(session: AsyncSession, *, lock: bool = False) -> Purchases:
    raw = await (lock_json if lock else load_json)(session, PURCHASES_KEY)
    return Purchases.model_validate(raw) if raw else Purchases()


async def save_purchases(session: AsyncSession, value: Purchases) -> Purchases:
    await save_json(session, PURCHASES_KEY, value.model_dump(mode="json"))
    return value


# --- travel documents -------------------------------------------------------------------------


class TravelDocument(BaseModel):
    """Only what the checklist needs: whose document, which kind, valid until when.
    No document numbers are stored."""

    person: str = Field(min_length=1, max_length=40)
    kind: str = Field("passport", pattern="^(passport|id_card)$")
    expires_on: date


class TravelDocuments(BaseModel):
    documents: list[TravelDocument] = Field(default_factory=list, max_length=20)


async def load_travel_documents(session: AsyncSession) -> TravelDocuments:
    raw = await load_json(session, TRAVEL_DOCUMENTS_KEY)
    return TravelDocuments.model_validate(raw) if raw else TravelDocuments()


async def save_travel_documents(session: AsyncSession, value: TravelDocuments) -> TravelDocuments:
    await save_json(session, TRAVEL_DOCUMENTS_KEY, value.model_dump(mode="json"))
    return value


# --- hotel notes ----------------------------------------------------------------------------


class HotelNote(BaseModel):
    name: str = Field(min_length=1, max_length=500)
    country: str = Field(min_length=1, max_length=100)
    rating: int | None = Field(None, ge=1, le=5, description="Twoja ocena 1-5")
    note: str = Field("", max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=12)
    checked: dict[str, bool] = Field(default_factory=dict, description="Co już sprawdzone (opinie, zdjęcia, plaża)")
    updated_at: datetime = Field(default_factory=_now)


class HotelNotes(BaseModel):
    hotels: list[HotelNote] = Field(default_factory=list)


async def load_hotel_notes(session: AsyncSession, *, lock: bool = False) -> HotelNotes:
    raw = await (lock_json if lock else load_json)(session, HOTEL_NOTES_KEY)
    return HotelNotes.model_validate(raw) if raw else HotelNotes()


async def save_hotel_notes(session: AsyncSession, value: HotelNotes) -> HotelNotes:
    await save_json(session, HOTEL_NOTES_KEY, value.model_dump(mode="json"))
    return value


# --- weekly report --------------------------------------------------------------------------


class WeeklyReportSettings(BaseModel):
    enabled: bool = True
    weekday: int = Field(6, ge=0, le=6, description="0 = poniedziałek, 6 = niedziela")
    hour: int = Field(18, ge=0, le=23, description="Godzina wysyłki (czas polski)")
    max_items: int = Field(5, ge=1, le=15)
    last_sent_at: datetime | None = None


async def load_weekly_settings(session: AsyncSession) -> WeeklyReportSettings:
    raw = await load_json(session, WEEKLY_REPORT_KEY)
    return WeeklyReportSettings.model_validate(raw) if raw else WeeklyReportSettings()


async def save_weekly_settings(session: AsyncSession, value: WeeklyReportSettings) -> WeeklyReportSettings:
    await save_json(session, WEEKLY_REPORT_KEY, value.model_dump(mode="json"))
    return value


# --- MSZ notes ------------------------------------------------------------------------------


class RiskNote(BaseModel):
    """What Adrian read on the MSZ page for a country (the page can't be read automatically)."""

    country: str = Field(min_length=1, max_length=100)
    level: int = Field(..., ge=1, le=4, description="1 zwykła ostrożność, 2 szczególna, 3 odradza niekonieczne, 4 odradza wszelkie")
    note: str = Field("", max_length=500)
    checked_on: date = Field(default_factory=lambda: _now().date())


class RiskNotes(BaseModel):
    countries: list[RiskNote] = Field(default_factory=list)

    def for_country(self, country: str) -> RiskNote | None:
        c = country.strip().lower()
        return next((n for n in self.countries if n.country.strip().lower() == c), None)


async def load_risk_notes(session: AsyncSession) -> RiskNotes:
    raw = await load_json(session, RISK_NOTES_KEY)
    return RiskNotes.model_validate(raw) if raw else RiskNotes()


async def save_risk_notes(session: AsyncSession, value: RiskNotes) -> RiskNotes:
    await save_json(session, RISK_NOTES_KEY, value.model_dump(mode="json"))
    return value


# --- flight + hotel assumptions ---------------------------------------------------------------


class DiySettings(BaseModel):
    """Assumptions for "złóż sam". Shown next to every result, editable in Ustawienia."""

    transfer_pp: float = Field(80, ge=0, le=2000, description="Transfer lotnisko-hotel w obie strony, zł/os.")
    luggage_pp: float = Field(250, ge=0, le=3000, description="Bagaż rejestrowany tam i z powrotem, zł/os. (w pakiecie jest)")
    meals_pp_day: float = Field(0, ge=0, le=1000, description="Dolicz jedzenie, zł/os./dzień (0 = porównuj sam nocleg)")
    fare_max_age_days: int = Field(7, ge=1, le=30)
