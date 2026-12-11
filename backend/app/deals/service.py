"""Database side of the deal engine: recompute and store deal scores."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.deals.engine import DealResult, MarketIndex, OfferSnapshot, PricePoint
from app.deals.validation import is_market_sane
from app.models.offer import Offer

logger = logging.getLogger(__name__)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def snapshot_from_offer(offer: Offer) -> OfferSnapshot:
    history = [
        PricePoint(float(h.price_per_person), _aware(h.recorded_at))
        for h in (offer.price_history or [])
        if h.recorded_at is not None
    ]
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
    )


def apply_result(offer: Offer, result: DealResult, now: datetime) -> None:
    offer.deal_score = result.score
    offer.travel_score = result.score
    offer.deal_details = result.to_json()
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
    index = MarketIndex(snapshots[o.id] for o in offers if is_market_sane(o, now=now))
    for offer in offers:
        apply_result(offer, index.score(snapshots[offer.id], now=now), now)
    logger.info("Deal engine: rescored %d offers in %s", len(offers), sorted(set(countries)))
    return len(offers)


async def score_single(session: AsyncSession, offer: Offer, now: datetime | None = None) -> DealResult:
    """Score one offer against its current market without storing anything."""
    now = now or datetime.now(UTC)
    market = await load_market(session, [offer.country])
    snaps = [
        snapshot_from_offer(o)
        for o in market
        if o.id != offer.id and is_market_sane(o, now=now)
    ]
    target = snapshot_from_offer(offer)
    return MarketIndex(snaps).score(target, now=now)
