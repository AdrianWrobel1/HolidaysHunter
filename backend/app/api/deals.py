"""Deals API: real-deal ranking, best time to buy, last minute radar, watchlist."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.services.personal_service import daytime_flights_sql, load_blacklist
from app.api.schemas import OfferResponse
from app.core.airports import expand_airports
from app.core.config import settings
from app.database.session import get_session
from app.deals.best_time import best_time_to_buy
from app.deals.last_minute import RadarFilters, last_minute_radar
from app.deals.service import rescore_countries, score_single
from app.deals.alerts import package_key
from app.deals.validation import validate_offer
from app.models.offer import Offer
from app.services.app_settings_service import UserPreferences, load_preferences
from app.services.offer_service import list_offers
from app.models.watchlist import OfferWatchlist
from app.services.watchlist_service import add_to_watchlist, remove_from_watchlist

router = APIRouter(prefix="/api/deals", tags=["deals"])
watchlist_router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


class DealOfferResponse(BaseModel):
    offer: OfferResponse
    reasons: list[str]


class DealDetailResponse(BaseModel):
    offer_id: UUID
    score: int | None
    label: str
    confidence: str
    discount_pct: float | None
    market_ppn: float | None
    offer_ppn: float
    comparables: int
    market_scope: str | None
    history: dict
    reasons: list[str]
    valid_for_alerts: bool
    validation_problems: list[str]


class WatchlistItemResponse(BaseModel):
    offer: OfferResponse
    watched_price_per_person: Decimal | None
    price_change_pct: float | None
    watched_since: datetime


def _csv(value: str | None) -> list[str] | None:
    if not value:
        return None
    items = [v.strip() for v in value.split(",") if v.strip()]
    return items or None


@router.get("/top", response_model=list[DealOfferResponse])
async def top_deals(
    country: str | None = Query(None, description="Kraje po przecinku"),
    departure_city: str | None = Query(None, description="Lotniska po przecinku"),
    adults: int | None = None,
    min_score: int = Query(62, ge=0, le=100),
    limit: int = Query(30, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    """Best real deals right now: validated offers ranked by deal score, one per hotel/date."""
    now = datetime.now(UTC)
    stmt = (
        select(Offer)
        .where(
            Offer.is_available.is_(True),
            Offer.deal_score >= min_score,
            Offer.departure_date > now.date(),
        )
        .options(selectinload(Offer.price_history))
        .order_by(Offer.deal_score.desc(), Offer.price_per_person.asc())
        .limit(limit * 5)
    )
    if countries := _csv(country):
        stmt = stmt.where(Offer.country.in_(countries))
    if cities := _csv(departure_city):
        raw_names = (await session.execute(select(Offer.departure_city).distinct())).scalars().all()
        stmt = stmt.where(Offer.departure_city.in_(expand_airports(cities, raw_names) or cities))
    if adults is not None:
        stmt = stmt.where(Offer.adults == adults)
    stmt = stmt.where(*(await load_blacklist(session)).conditions())
    offers = (await session.execute(stmt)).scalars().all()
    seen: set[tuple] = set()
    out: list[DealOfferResponse] = []
    for o in offers:
        key = package_key(o)
        if key in seen or not validate_offer(o, now=now).ok:
            continue
        seen.add(key)
        out.append(
            DealOfferResponse(
                offer=OfferResponse.model_validate(o),
                reasons=list((o.deal_details or {}).get("reasons") or []),
            )
        )
        if len(out) >= limit:
            break
    return out


class ForMeResponse(BaseModel):
    preferences: UserPreferences
    offers: list[DealOfferResponse]
    # offers matching the settings before the value threshold (to explain an empty list)
    matching_total: int


@router.get("/for-me", response_model=ForMeResponse)
async def deals_for_me(
    limit: int = Query(60, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    """"Okazje": only offers that match the start wizard AND are at least
    `min_value_pct` % cheaper than similar offers, with a fresh, validated price.
    One per hotel and date, biggest value first."""
    prefs = await load_preferences(session)
    now = datetime.now(UTC)
    common = dict(
        departure_city=prefs.home_airports or None,
        country=prefs.countries or None,
        meal_type=prefs.meals or None,
        hotel_stars_min=prefs.stars_min or None,
        price_max=Decimal(prefs.budget_pp_max) if prefs.budget_pp_max else None,
        date_from=max(prefs.date_from, now.date()) if prefs.date_from else now.date(),
        date_to=prefs.date_to,
        duration_min=prefs.nights_min,
        duration_max=prefs.nights_max,
        adults=prefs.adults,
        children=prefs.children,
        fresh_hours=prefs.max_price_age_hours,
        price_total_max=Decimal(prefs.budget_total_max) if prefs.budget_total_max else None,
        extra_conditions=[
            *(await load_blacklist(session)).conditions(),
            *(daytime_flights_sql() if prefs.flights.avoid_night_flights else []),
        ],
    )
    _, matching_total = await list_offers(session, **common, page_size=1)
    offers, _ = await list_offers(
        session,
        **common,
        value_min=prefs.min_value_pct,
        sort_by="value_pct",
        sort_order="desc",
        page_size=limit * 4,
    )
    seen: set[tuple] = set()
    out: list[DealOfferResponse] = []
    for o in offers:
        key = package_key(o)
        if key in seen or not validate_offer(o, now=now).ok:
            continue
        seen.add(key)
        out.append(
            DealOfferResponse(
                offer=OfferResponse.model_validate(o),
                reasons=list((o.deal_details or {}).get("reasons") or []),
            )
        )
        if len(out) >= limit:
            break
    return ForMeResponse(preferences=prefs, offers=out, matching_total=matching_total)


@router.get("/last-minute", response_model=list[DealOfferResponse])
async def last_minute(
    days: int = Query(14, ge=1, le=30),
    departure_city: str | None = Query(None, description="Lotniska po przecinku"),
    country: str | None = Query(None, description="Kraje po przecinku"),
    adults: int | None = None,
    children: int | None = None,
    max_price_per_person: float | None = None,
    min_nights: int | None = None,
    max_nights: int | None = None,
    min_stars: float | None = None,
    meal_type: str | None = Query(None, description="Wyżywienie po przecinku"),
    limit: int = Query(30, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    """Last minute radar: best validated departures within `days` days."""
    filters = RadarFilters(
        days=days,
        departure_cities=_csv(departure_city),
        countries=_csv(country),
        adults=adults,
        children=children,
        max_price_per_person=max_price_per_person,
        min_nights=min_nights,
        max_nights=max_nights,
        min_stars=min_stars,
        meal_types=_csv(meal_type),
        extra_conditions=(await load_blacklist(session)).conditions(),
    )
    rows = await last_minute_radar(session, filters, limit=limit)
    return [DealOfferResponse(offer=OfferResponse.model_validate(o), reasons=r) for o, r in rows]


@router.get("/best-time")
async def best_time(
    country: str,
    month: int | None = Query(None, ge=1, le=12, description="Miesiąc wylotu"),
    adults: int | None = None,
    meal_type: str | None = None,
    departure_date: date | None = Query(None, description="Planowana data wylotu"),
    session: AsyncSession = Depends(get_session),
):
    """When to buy: price curve by days before departure, from tracked offers."""
    return await best_time_to_buy(
        session,
        country,
        departure_month=month,
        adults=adults,
        meal_type=meal_type,
        departure_date=departure_date,
    )


@router.get("/offer/{offer_id}", response_model=DealDetailResponse)
async def offer_deal(offer_id: UUID, session: AsyncSession = Depends(get_session)):
    """Why is this offer (not) a deal. Computed live against the current market."""
    offer = (
        await session.execute(
            select(Offer).where(Offer.id == offer_id).options(selectinload(Offer.price_history))
        )
    ).scalar_one_or_none()
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    result = await score_single(session, offer)
    check = validate_offer(offer)
    return DealDetailResponse(
        offer_id=offer.id,
        valid_for_alerts=check.ok,
        validation_problems=check.problems,
        **{k: v for k, v in result.to_json().items()},
    )


@router.post("/rescore")
async def rescore_all(session: AsyncSession = Depends(get_session)):
    """Recompute deal scores for all available offers (e.g. after deploying this engine)."""
    countries = (
        await session.execute(select(Offer.country).where(Offer.is_available.is_(True)).distinct())
    ).scalars().all()
    count = await rescore_countries(session, countries)
    await session.commit()
    return {"rescored": count, "countries": sorted(countries)}


def _owner_chat_id() -> str:
    # Single user: the watchlist belongs to the configured Telegram chat, so
    # watching in the app and via the bot's button is the same list.
    return settings.telegram_chat_id or "app"


@watchlist_router.get("", response_model=list[WatchlistItemResponse])
async def list_watchlist(session: AsyncSession = Depends(get_session)):
    rows = (
        await session.execute(
            select(OfferWatchlist)
            .where(OfferWatchlist.user_chat_id == _owner_chat_id())
            .order_by(OfferWatchlist.created_at.desc())
        )
    ).scalars().all()
    out = []
    for row in rows:
        o = row.offer
        base = row.last_notified_price
        change = (
            round(float((o.price_per_person - base) / base * 100), 1) if base and base > 0 else None
        )
        out.append(
            WatchlistItemResponse(
                offer=OfferResponse.model_validate(o),
                watched_price_per_person=base,
                price_change_pct=change,
                watched_since=row.created_at,
            )
        )
    return out


@watchlist_router.post("/{offer_id}", status_code=201)
async def watch_offer(offer_id: UUID, session: AsyncSession = Depends(get_session)):
    offer = await session.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    await add_to_watchlist(
        session, _owner_chat_id(), offer_id,
        current_price=offer.price_per_person, current_deal_score=offer.deal_score,
    )
    await session.commit()
    return {"watched": True}


@watchlist_router.delete("/{offer_id}", status_code=204)
async def unwatch_offer(offer_id: UUID, session: AsyncSession = Depends(get_session)):
    await remove_from_watchlist(session, _owner_chat_id(), offer_id)
    await session.commit()
