"""Deals API: real-deal ranking, best time to buy, last minute radar, watchlist."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.services.personal_service import daytime_flights_sql, load_blacklist
from app.api.schemas import OfferResponse
from app.core.airports import expand_airports
from app.core.config import settings
from app.core.party import party_from_preferences, party_key_periods
from app.database.session import get_session
from app.deals.best_time import best_time_to_buy
from app.deals.last_minute import RadarFilters, last_minute_radar
from app.deals.forecast import forecast_offer
from app.deals.service import get_forecaster, rescore_countries, score_single
from app.deals.alerts import package_key
from app.deals.validation import validate_offer
from app.models.offer import Offer
from app.models.offer_event import OfferEvent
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
    model_version: str | None = None
    market: dict = {}
    components: dict = {}
    flags: list[str] = []
    season: dict = {}
    forecast: dict | None = None
    events: list[dict] = []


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


def _party_conditions(party, today: date) -> list:
    """Only prices for exactly this family: the children's ages on each departure day must
    match, not just their number (ages edited in the profile leave older prices behind)."""
    if party is None:
        return []
    periods = party_key_periods(party, today, today + timedelta(days=3 * 366))
    return [
        or_(
            *(
                and_(Offer.departure_date.between(frm, to), Offer.party_key == key)
                for frm, to, key in periods
            )
        )
    ]


async def for_me_offers(
    session: AsyncSession, limit: int, extra_conditions: list | None = None
) -> ForMeResponse:
    """Offers for "Okazje dla Ciebie"; ``extra_conditions`` narrows them (e.g. new since)."""
    prefs = await load_preferences(session)
    now = datetime.now(UTC)
    party = party_from_preferences(prefs)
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
        # a family sees its own prices (ITAKA, Rainbow), never 2-adult prices relabelled
        party_key_prefix=f"{party.adults}+{party.children}" if party else "",
        fresh_hours=prefs.max_price_age_hours,
        price_total_max=Decimal(prefs.budget_total_max) if prefs.budget_total_max else None,
        extra_conditions=[
            *_party_conditions(party, now.date()),
            *(await load_blacklist(session)).conditions(),
            *(daytime_flights_sql() if prefs.flights.avoid_night_flights else []),
            *(extra_conditions or []),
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


@router.get("/for-me", response_model=ForMeResponse)
async def deals_for_me(
    limit: int = Query(60, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    """"Okazje": only offers that match the start wizard AND are at least
    `min_value_pct` % cheaper than similar offers, with a fresh, validated price.
    One per hotel and date, biggest value first."""
    return await for_me_offers(session, limit)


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
    model = await get_forecaster(session)
    fc = forecast_offer(
        model,
        departure_date=offer.departure_date,
        price=float(offer.price_per_person),
        typical_price=result.market_ppn * offer.duration_nights if result.market_ppn else None,
    )
    events = (
        await session.execute(
            select(OfferEvent).where(OfferEvent.offer_id == offer.id).order_by(OfferEvent.created_at.desc()).limit(20)
        )
    ).scalars().all()
    return DealDetailResponse(
        offer_id=offer.id,
        valid_for_alerts=check.ok,
        validation_problems=check.problems,
        forecast=fc,
        events=[{"kind": e.kind, "at": e.created_at.isoformat(), "details": e.details} for e in events],
        **{k: v for k, v in result.to_json().items()},
    )


@router.get("/model")
async def model_info(session: AsyncSession = Depends(get_session)):
    """Current deal-model parameters: season multipliers (estimated from today's offers)
    and the forecast's outcome probabilities per lead-time bucket."""
    from app.deals.forecast import LEAD_BUCKETS
    from app.deals.seasonality import estimate_factors
    from app.deals.service import load_market, snapshot_from_offer

    offers = await load_market(session, [
        c for (c,) in (await session.execute(select(Offer.country).distinct())).all()
    ])
    factors = estimate_factors([snapshot_from_offer(o) for o in offers])
    model = await get_forecaster(session)
    probe = date.today()
    table = []
    for label, lo, hi in LEAD_BUCKETS:
        lead = min(hi, lo + 3)
        for high, dep in (
            (False, date(probe.year + 1, 10, 15)),
            (True, date(probe.year + 1, 8, 5)),
        ):
            f = model.predict(lead, dep)
            table.append({"lead": label, "high_season": high, "p": f["p"], "n_eff": f["n_eff"]})
    return {
        "model_version": "v2",
        "season_factors": factors.to_json(),
        "forecast_samples": model.samples,
        "forecast": table,
        "docs": "docs/deal-model.md",
    }


@router.post("/backtest")
async def backtest(weeks: int = Query(8, ge=1, le=52), session: AsyncSession = Depends(get_session)):
    """Walk-forward backtest on stored history (can take a while on a big database)."""
    from app.deals.backtest import from_offer, run_backtest

    rows = (
        await session.execute(select(Offer).options(selectinload(Offer.price_history)))
    ).scalars().all()
    offers = [h for h in (from_offer(o) for o in rows) if h is not None]
    return run_backtest(offers, weeks=weeks)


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
