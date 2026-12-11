"""Glue between the API and the enrichment modules: one call per enrichment, plus comparison."""

from __future__ import annotations

import logging
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload

from app.enrichment import fx, trip_cost
from app.enrichment.locations import resolve_location
from app.enrichment.reviews import review_summary
from app.enrichment.weather import WeatherUnavailable, trip_weather
from app.models.offer import Offer

logger = logging.getLogger(__name__)


async def load_offers(session: AsyncSession, ids: list[UUID]) -> list[Offer]:
    rows = (
        await session.execute(
            select(Offer).options(lazyload(Offer.price_history)).where(Offer.id.in_(ids))
        )
    ).scalars().all()
    by_id = {o.id: o for o in rows}
    return [by_id[i] for i in ids if i in by_id]


async def offer_weather(
    session: AsyncSession, offer: Offer, client: httpx.AsyncClient | None = None
) -> dict:
    """Weather summary, or {"available": False, "reason": ...} when it can't be computed."""
    location = await resolve_location(session, offer.country, offer.region, offer.city, client)
    if location is None:
        return {"available": False, "reason": f"Nie znam współrzędnych dla: {offer.country}"}
    try:
        data = await trip_weather(
            session, location, offer.departure_date, offer.return_date, client=client
        )
    except WeatherUnavailable as exc:
        logger.warning("Weather for offer %s unavailable: %s", offer.id, exc)
        return {"available": False, "reason": "Open-Meteo chwilowo niedostępne", "location": {
            "label": location.label, "precision": location.source, "key": location.key,
        }}
    return {"available": True, **data}


async def offer_trip_cost(session: AsyncSession, offer: Offer) -> dict:
    settings = await trip_cost.load_settings(session)
    rates = await fx.get_rates(
        session, {"EUR": settings.eur_pln_fallback, "USD": settings.usd_pln_fallback}
    )
    return trip_cost.calculate_trip_cost(offer, settings, rates)


def _offer_core(o: Offer) -> dict:
    return {
        "id": str(o.id),
        "provider": o.provider,
        "hotel_name": o.hotel_name,
        "country": o.country,
        "region": o.region,
        "city": o.city,
        "hotel_stars": float(o.hotel_stars) if o.hotel_stars is not None else None,
        "hotel_rating": float(o.hotel_rating) if o.hotel_rating is not None else None,
        "departure_date": o.departure_date.isoformat(),
        "return_date": o.return_date.isoformat(),
        "duration_nights": o.duration_nights,
        "departure_city": o.departure_city,
        "adults": o.adults,
        "children": o.children,
        "meal_type": o.meal_type,
        "price_total": float(o.price_total),
        "price_per_person": float(o.price_per_person),
        "offer_url": o.offer_url,
        "image_url": o.image_url,
        "is_available": o.is_available,
    }


def _pick(entries: list[dict], metric, *, highest: bool) -> str | None:
    scored = [(metric(e), e["offer"]["id"]) for e in entries]
    scored = [(v, i) for v, i in scored if v is not None]
    if len(scored) < 2:
        return None
    best_value = (max if highest else min)(v for v, _ in scored)
    winners = [i for v, i in scored if v == best_value]
    return winners[0] if len(winners) == 1 else None  # a tie has no winner


async def compare_offers(session: AsyncSession, ids: list[UUID]) -> dict:
    offers = await load_offers(session, ids)
    missing = [str(i) for i in ids if i not in {o.id for o in offers}]
    entries = []
    async with httpx.AsyncClient(timeout=30) as client:
        for o in offers:
            cost = await offer_trip_cost(session, o)
            weather = await offer_weather(session, o, client)
            reviews = await review_summary(session, o)
            travellers = max(o.adults + o.children, 1)
            entries.append({
                "offer": _offer_core(o),
                "trip_cost": cost,
                "weather": weather,
                "reviews": reviews,
                "real_cost_per_person_per_night": round(
                    cost["total"] / travellers / max(o.duration_nights, 1), 2
                ),
            })

    def weather_value(name):
        # Offers with incomplete weather data don't take part: a partial trip isn't comparable.
        return lambda e: (
            e["weather"].get(name)
            if e["weather"].get("available") and not e["weather"].get("partial")
            else None
        )

    best = {
        "lowest_package_price_per_person": _pick(entries, lambda e: e["offer"]["price_per_person"], highest=False),
        "lowest_real_cost_per_person": _pick(entries, lambda e: e["trip_cost"]["total_per_person"], highest=False),
        "lowest_real_cost_per_night": _pick(entries, lambda e: e["real_cost_per_person_per_night"], highest=False),
        "best_reviews": _pick(entries, lambda e: e["reviews"]["rating"], highest=True),
        "most_nights": _pick(entries, lambda e: e["offer"]["duration_nights"], highest=True),
        "warmest_sea": _pick(entries, weather_value("sea_temp"), highest=True),
        "warmest_air": _pick(entries, weather_value("air_temp_max"), highest=True),
        "fewest_rainy_days": _pick(entries, weather_value("rainy_days"), highest=False),
    }
    return {"offers": entries, "best": best, "missing_ids": missing}
