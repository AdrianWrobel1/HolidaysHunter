"""Personal lists for the single user: blacklist, watched hotels, offers that came back.

Everything lives in app_settings (JSON) so no migration is needed. A hotel is identified
by its name (case-insensitive, trimmed) and country, the same way across providers.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, func, not_, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.search_profile import scoped_key
from app.enrichment.store import upsert
from app.models.enrichment import AppSetting
from app.models.offer import Offer

BLACKLIST_KEY = "blacklist"
WATCHED_HOTELS_KEY = "watched_hotels"
REAPPEARED_KEY = "reappeared_offers"

REAPPEARED_KEEP_DAYS = 14
REAPPEARED_MAX = 5000


def hotel_norm(name: str | None) -> str:
    return " ".join((name or "").lower().split())


def hotel_norm_sql():
    """SQL twin of hotel_norm: lowercase, trimmed, inner whitespace collapsed."""
    return func.regexp_replace(func.lower(func.trim(Offer.hotel_name)), r"\s+", " ", "g")


def daytime_flights_sql() -> list:
    """Flights between 06:00 and 21:59 ("HH:MM" compares as text); unknown times pass."""
    return [
        or_(col.is_(None), and_(col >= "06:00", col < "22:00"))
        for col in (Offer.outbound_time, Offer.return_time)
    ]


class HotelRef(BaseModel):
    name: str = Field(min_length=1, max_length=500)
    country: str = Field(min_length=1, max_length=100)

    @property
    def key(self) -> tuple[str, str]:
        return hotel_norm(self.name), self.country


class Blacklist(BaseModel):
    """Never show these (Szukaj, Okazje, kalendarz) and never send Telegram alerts about them."""

    countries: list[str] = Field(default_factory=list)
    regions: list[str] = Field(default_factory=list)
    hotels: list[HotelRef] = Field(default_factory=list)
    providers: list[str] = Field(default_factory=list)
    offer_ids: list[str] = Field(default_factory=list)

    @field_validator("countries", "regions", "providers", "offer_ids")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for x in v:
            x = (x or "").strip()
            if x and x not in out:
                out.append(x)
        return out

    @field_validator("hotels")
    @classmethod
    def _dedupe(cls, v: list[HotelRef]) -> list[HotelRef]:
        seen: set[tuple[str, str]] = set()
        out = []
        for h in v:
            if h.key not in seen:
                seen.add(h.key)
                out.append(h)
        return out

    def is_empty(self) -> bool:
        return not (self.countries or self.regions or self.hotels or self.providers or self.offer_ids)

    def hides(self, offer: Any) -> bool:
        """Python twin of conditions(), for lists not built by SQL."""
        return (
            offer.country in self.countries
            or (offer.region or "") in self.regions
            or offer.provider in self.providers
            or str(offer.id) in self.offer_ids
            or (hotel_norm(offer.hotel_name), offer.country) in {h.key for h in self.hotels}
        )

    def conditions(self) -> list:
        """SQL conditions that drop blacklisted offers."""
        conds: list = []
        if self.countries:
            conds.append(Offer.country.not_in(self.countries))
        if self.regions:
            conds.append(or_(Offer.region.is_(None), Offer.region.not_in(self.regions)))
        if self.providers:
            conds.append(Offer.provider.not_in(self.providers))
        if self.offer_ids:
            conds.append(_id_not_in(self.offer_ids))
        if self.hotels:
            conds.append(
                tuple_(hotel_norm_sql(), Offer.country).not_in([h.key for h in self.hotels])
            )
        return conds


def _id_not_in(ids: list[str]):
    import uuid

    valid = []
    for i in ids:
        try:
            valid.append(uuid.UUID(i))
        except ValueError:
            continue
    return Offer.id.not_in(valid) if valid else Offer.id.is_not(None)


class WatchedHotel(HotelRef):
    added_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    target_pp: int | None = Field(None, ge=0, description="Daj znać, gdy cena za osobę spadnie poniżej")
    # availability seen on the last check, to spot "back in stock"
    last_available: int | None = None
    back_at: datetime | None = None
    # Telegram: cheapest price per person we last told the user about (or the baseline
    # taken when the hotel was first seen after watching), see app.deals.alerts.
    last_alert_pp: float | None = None
    last_alert_at: datetime | None = None


class WatchedHotels(BaseModel):
    hotels: list[WatchedHotel] = Field(default_factory=list)


async def _load(session: AsyncSession, key: str) -> dict | None:
    row = (await session.execute(select(AppSetting).where(AppSetting.key == key))).scalar_one_or_none()
    return row.value if row else None


async def _save(session: AsyncSession, key: str, value: dict) -> None:
    await upsert(session, AppSetting, "key", {"key": key, "value": value})


async def load_blacklist(session: AsyncSession, profile_id: str | None = None) -> Blacklist:
    """Blacklist of the given search profile (default: the request's current profile)."""
    raw = await _load(session, scoped_key(BLACKLIST_KEY, profile_id))
    return Blacklist.model_validate(raw) if raw else Blacklist()


async def lock_blacklist(session: AsyncSession) -> Blacklist:
    """Load the blacklist with a row lock (creating it first if needed), so concurrent
    read-modify-write edits are applied one after another instead of overwriting each other."""
    key = scoped_key(BLACKLIST_KEY)
    await upsert(session, AppSetting, "key", {"key": key, "value": {}}, overwrite=False)
    row = (
        await session.execute(select(AppSetting).where(AppSetting.key == key).with_for_update())
    ).scalar_one()
    return Blacklist.model_validate(row.value or {})


async def save_blacklist(session: AsyncSession, value: Blacklist) -> Blacklist:
    await _save(session, scoped_key(BLACKLIST_KEY), value.model_dump(mode="json"))
    return value


async def load_watched_hotels(session: AsyncSession, profile_id: str | None = None) -> WatchedHotels:
    raw = await _load(session, scoped_key(WATCHED_HOTELS_KEY, profile_id))
    return WatchedHotels.model_validate(raw) if raw else WatchedHotels()


async def save_watched_hotels(
    session: AsyncSession, value: WatchedHotels, profile_id: str | None = None
) -> WatchedHotels:
    await _save(session, scoped_key(WATCHED_HOTELS_KEY, profile_id), value.model_dump(mode="json"))
    return value


def hotel_condition(name: str, country: str):
    return and_(hotel_norm_sql() == hotel_norm(name), Offer.country == country)


# --- offers that came back ------------------------------------------------------------------


async def load_reappeared(session: AsyncSession, now: datetime | None = None) -> dict[str, str]:
    """offer id -> ISO time it became available again (last 14 days; older entries are dropped on read)."""
    cutoff = (now or datetime.now(UTC)) - timedelta(days=REAPPEARED_KEEP_DAYS)
    raw = await _load(session, REAPPEARED_KEY) or {}
    return {k: v for k, v in raw.items() if (ts := _parse(v)) and ts >= cutoff}


async def remember_reappeared(session: AsyncSession, offers: list[Any], now: datetime | None = None) -> int:
    """Called by the import for offers that were unavailable and are bookable again."""
    if not offers:
        return 0
    now = now or datetime.now(UTC)
    data = await load_reappeared(session, now)
    for o in offers:
        data[str(o.id)] = now.isoformat()
    if len(data) > REAPPEARED_MAX:
        data = dict(sorted(data.items(), key=lambda kv: kv[1])[-REAPPEARED_MAX:])
    await _save(session, REAPPEARED_KEY, data)
    return len(offers)


def _parse(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def blacklist_hides_sql(bl: Blacklist):
    """One condition that is true for blacklisted offers (for counting what was hidden)."""
    conds = bl.conditions()
    return not_(and_(*conds)) if conds else Offer.id.is_(None)
