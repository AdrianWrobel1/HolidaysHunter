"""How often to re-check prices, by days to departure.

Prices move faster as departure gets closer (daily change probability 13% at 90+ days
vs 45% at 0-3 days, Wakacje Maciek Studio 2026). So offers close to departure are
re-read more often, and an alert is only sent from a price that was confirmed recently
enough for its lead time.

    lead (days)   0-3   4-7   8-14   15-30   31-90   91+
    interval      1 h   2 h   3 h    6 h     12 h    24 h

Imports read whole provider x country listings, not single offers, so the scheduler's
"hot refresh" job re-imports the provider x country pairs that contain *important*
offers (watched, high score, or a price waiting for confirmation) once they are overdue.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

POLICY: list[tuple[int, timedelta]] = [
    (3, timedelta(hours=1)),
    (7, timedelta(hours=2)),
    (14, timedelta(hours=3)),
    (30, timedelta(hours=6)),
    (90, timedelta(hours=12)),
    (10_000, timedelta(hours=24)),
]
MIN_ALERT_AGE = timedelta(hours=3)
MAX_ALERT_AGE = timedelta(hours=36)
HOT_SCORE = 62
MAX_PAIRS_PER_RUN = 4


def refresh_interval(departure: date, today: date) -> timedelta:
    lead = (departure - today).days
    for upper, interval in POLICY:
        if lead <= upper:
            return interval
    return POLICY[-1][1]


def max_alert_age(departure: date, today: date) -> timedelta:
    """How old the last confirmation may be for an alert: 2 refresh intervals, 3-36 h."""
    return min(MAX_ALERT_AGE, max(MIN_ALERT_AGE, 2 * refresh_interval(departure, today)))


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def due_refreshes(
    session: AsyncSession, now: datetime | None = None, limit: int = MAX_PAIRS_PER_RUN
) -> list[tuple[str, str]]:
    """(provider, country) pairs with important offers that are overdue, most overdue first."""
    from app.models.offer import Offer
    from app.models.watchlist import OfferWatchlist

    now = now or datetime.now(UTC)
    today = now.date()
    watched = select(OfferWatchlist.offer_id)
    rows = (
        await session.execute(
            select(Offer.provider, Offer.country, Offer.departure_date, Offer.last_seen_at).where(
                Offer.is_available.is_(True),
                Offer.departure_date > today,
                or_(Offer.deal_score >= HOT_SCORE, Offer.id.in_(watched)),
            )
        )
    ).all()
    urgency: dict[tuple[str, str], float] = defaultdict(float)
    for provider, country, dep, last_seen in rows:
        age = now - _aware(last_seen)
        ratio = age / refresh_interval(dep, today)
        if ratio >= 1:
            urgency[(provider, country)] = max(urgency[(provider, country)], ratio)
    return [k for k, _ in sorted(urgency.items(), key=lambda kv: -kv[1])][:limit]
