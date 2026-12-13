"""Last minute radar: the best validated departures in the next few days."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.deals.alerts import package_key
from app.deals.validation import validate_offer
from app.core.airports import expand_airports
from app.models.offer import Offer

MAX_DAYS = 30


@dataclass
class RadarFilters:
    days: int = 14
    departure_cities: list[str] | None = None
    countries: list[str] | None = None
    adults: int | None = None
    children: int | None = None
    max_price_per_person: float | None = None
    min_nights: int | None = None
    max_nights: int | None = None
    min_stars: float | None = None
    meal_types: list[str] | None = None
    # extra SQL conditions, e.g. the user's blacklist (applied before dedupe and limit)
    extra_conditions: list | None = None


async def last_minute_radar(
    session: AsyncSession,
    filters: RadarFilters,
    limit: int = 30,
    now: datetime | None = None,
) -> list[tuple[Offer, list[str]]]:
    """Return (offer, reasons) sorted best deal first.

    Only offers that pass validation are listed, and each hotel/date appears
    once (its cheapest variant), so the list is not 10 airports of one hotel.
    """
    now = now or datetime.now(UTC)
    today: date = now.date()
    days = max(1, min(MAX_DAYS, filters.days))
    stmt = (
        select(Offer)
        .where(
            Offer.is_available.is_(True),
            Offer.departure_date > today,
            Offer.departure_date <= today + timedelta(days=days),
        )
        .options(selectinload(Offer.price_history))
    )
    if filters.departure_cities:
        raw_names = (await session.execute(select(Offer.departure_city).distinct())).scalars().all()
        expanded = expand_airports(filters.departure_cities, raw_names)
        stmt = stmt.where(Offer.departure_city.in_(expanded or filters.departure_cities))
    if filters.countries:
        stmt = stmt.where(Offer.country.in_(filters.countries))
    if filters.adults is not None:
        stmt = stmt.where(Offer.adults == filters.adults)
    if filters.children is not None:
        stmt = stmt.where(Offer.children == filters.children)
    if filters.max_price_per_person is not None:
        stmt = stmt.where(Offer.price_per_person <= filters.max_price_per_person)
    if filters.min_nights is not None:
        stmt = stmt.where(Offer.duration_nights >= filters.min_nights)
    if filters.max_nights is not None:
        stmt = stmt.where(Offer.duration_nights <= filters.max_nights)
    if filters.min_stars is not None:
        stmt = stmt.where(Offer.hotel_stars >= filters.min_stars)
    if filters.meal_types:
        stmt = stmt.where(Offer.meal_type.in_(filters.meal_types))
    if filters.extra_conditions:
        stmt = stmt.where(*filters.extra_conditions)

    offers = list((await session.execute(stmt)).scalars().all())

    best: dict[tuple, Offer] = {}
    for offer in offers:
        if not validate_offer(offer, now=now).ok:
            continue
        key = package_key(offer)
        current = best.get(key)
        if current is None or offer.price_per_person < current.price_per_person:
            best[key] = offer

    def sort_key(o: Offer):
        score = o.deal_score if o.deal_score is not None else -1
        return (-score, float(o.price_per_person) / max(1, o.duration_nights))

    ranked = sorted(best.values(), key=sort_key)[:limit]
    result = []
    for o in ranked:
        reasons = list((o.deal_details or {}).get("reasons") or [])
        days_left = (o.departure_date - today).days
        reasons.insert(0, f"Wylot za {days_left} {'dzień' if days_left == 1 else 'dni'}.")
        result.append((o, reasons))
    return result
