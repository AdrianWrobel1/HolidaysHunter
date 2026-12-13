"""Database side of the deal engine: recompute and store deal scores and forecasts."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.deals.engine import DealResult, MarketIndex, OfferSnapshot, PricePoint
from app.deals.forecast import EmpiricalForecaster, TrackedVariant, forecast_offer, label_samples
from app.deals.seasonality import estimate_factors
from app.deals.validation import is_market_sane
from app.deals.variant import current_segment
from app.models.offer import Offer

logger = logging.getLogger(__name__)

FORECAST_REFIT = timedelta(hours=6)
TRACKING_LOOKBACK = timedelta(days=400)
_forecaster_cache: dict[str, tuple[datetime, EmpiricalForecaster]] = {}


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _sorted_history(offer: Offer) -> list:
    return sorted(
        (h for h in (offer.price_history or []) if h.recorded_at is not None),
        key=lambda h: _aware(h.recorded_at),
    )


def snapshot_from_offer(offer: Offer) -> OfferSnapshot:
    rows = _sorted_history(offer)
    segment = current_segment(rows, getattr(offer, "product_fp", None))
    history = [PricePoint(float(h.price_per_person), _aware(h.recorded_at)) for h in segment]
    return OfferSnapshot(
        key=str(offer.id),
        provider=offer.provider,
        hotel_name=offer.hotel_name or "",
        country=offer.country,
        region=offer.region,
        meal_type=offer.meal_type,
        adults=offer.adults,
        children=offer.children or 0,
        hotel_stars=float(offer.hotel_stars) if offer.hotel_stars is not None else None,
        duration_nights=offer.duration_nights,
        departure_date=offer.departure_date,
        price_per_person=float(offer.price_per_person),
        history=history,
        transport_type=offer.transport_type or "unknown",
        hotel_rating=float(offer.hotel_rating) if getattr(offer, "hotel_rating", None) is not None else None,
        product_changed=len(segment) < len(rows),
        party_key=getattr(offer, "party_key", "") or "",
    )


def tracked_from_offer(offer: Offer) -> TrackedVariant | None:
    all_rows = _sorted_history(offer)
    rows = current_segment(all_rows, getattr(offer, "product_fp", None))
    if not rows or offer.first_seen_at is None or offer.last_seen_at is None:
        return None
    # a product change restarts tracking: before it, the price belonged to another product
    first = _aware(rows[0].recorded_at) if len(rows) < len(all_rows) else _aware(offer.first_seen_at)
    return TrackedVariant(
        key=str(offer.id),
        departure_date=offer.departure_date,
        first_seen_at=first,
        last_seen_at=_aware(offer.last_seen_at),
        is_available=bool(offer.is_available),
        prices=[(_aware(h.recorded_at), float(h.price_per_person)) for h in rows],
        gone_observed_at=_aware(offer.unavailable_since) if getattr(offer, "unavailable_since", None) else None,
    )


def fit_forecaster(offers: Iterable[Offer], as_of: datetime | None = None) -> EmpiricalForecaster:
    variants = [t for t in (tracked_from_offer(o) for o in offers) if t is not None]
    return EmpiricalForecaster().fit(label_samples(variants, as_of=as_of))


async def get_forecaster(session: AsyncSession, now: datetime | None = None) -> EmpiricalForecaster:
    """Forecast model fitted on all tracked variants, refreshed every few hours."""
    now = now or datetime.now(UTC)
    cached = _forecaster_cache.get("all")
    if cached and now - cached[0] < FORECAST_REFIT:
        return cached[1]
    stmt = (
        select(Offer)
        .where(Offer.last_seen_at >= now - TRACKING_LOOKBACK)
        .options(selectinload(Offer.price_history))
    )
    offers = list((await session.execute(stmt)).scalars().all())
    model = fit_forecaster(offers, as_of=now)
    _forecaster_cache["all"] = (now, model)
    logger.info("Deal forecast: fitted on %d samples from %d offers", model.samples, len(offers))
    return model


def apply_result(offer: Offer, result: DealResult, now: datetime, model: EmpiricalForecaster | None = None) -> None:
    details = result.to_json()
    if model is not None:
        typical = (
            result.market_ppn * offer.duration_nights if result.market_ppn else None
        )
        details["forecast"] = forecast_offer(
            model,
            departure_date=offer.departure_date,
            price=float(offer.price_per_person),
            typical_price=typical,
            now=now,
        )
    offer.deal_score = result.score
    offer.travel_score = result.score
    offer.deal_details = details
    offer.deal_scored_at = now


async def load_market(session: AsyncSession, countries: Iterable[str]) -> list[Offer]:
    countries = sorted({c for c in countries if c})
    if not countries:
        return []
    stmt = (
        select(Offer)
        .where(Offer.is_available.is_(True), Offer.country.in_(countries))
        .options(selectinload(Offer.price_history))
    )
    return list((await session.execute(stmt)).scalars().all())


def build_index(offers: list[Offer], snapshots: dict, now: datetime) -> MarketIndex:
    sane = [snapshots[o.id] for o in offers if is_market_sane(o, now=now)]
    return MarketIndex(sane, factors=estimate_factors(sane))


async def rescore_countries(
    session: AsyncSession, countries: Iterable[str], now: datetime | None = None
) -> int:
    """Recompute deal scores for every available offer in the given countries.

    The market moves when any offer in it changes, so the whole country is
    rescored, not only the offers touched by the import.
    """
    now = now or datetime.now(UTC)
    offers = await load_market(session, countries)
    if not offers:
        return 0
    snapshots = {o.id: snapshot_from_offer(o) for o in offers}
    # every offer gets a score, but only plausible prices form the benchmark
    index = build_index(offers, snapshots, now)
    try:
        model = await get_forecaster(session, now)
    except Exception:
        logger.exception("Deal forecast: fitting failed, scoring without forecast")
        model = None
    for offer in offers:
        apply_result(offer, index.score(snapshots[offer.id], now=now), now, model)
    logger.info("Deal engine: rescored %d offers in %s", len(offers), sorted(set(countries)))
    return len(offers)


async def score_single(session: AsyncSession, offer: Offer, now: datetime | None = None) -> DealResult:
    """Score one offer against its current market without storing anything."""
    now = now or datetime.now(UTC)
    market = [o for o in await load_market(session, [offer.country]) if o.id != offer.id]
    snaps = {o.id: snapshot_from_offer(o) for o in market}
    target = snapshot_from_offer(offer)
    return build_index(market, snaps, now).score(target, now=now)
