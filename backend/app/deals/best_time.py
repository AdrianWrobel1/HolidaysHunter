"""Best time to buy: how prices of the offers we tracked moved as departure got closer.

We only store a price row when the price changes, so an offer's price at any
moment between first_seen_at and last_seen_at is known exactly (a step
function). For each tracked offer we read its price at fixed "days before
departure" checkpoints, divide by that offer's own average, and take the
median across offers. That gives a curve like "7 days before: -6% vs usual".
No modelling, no guessing: with too little history we say so.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

# (label, lead-days lower bound exclusive, upper bound inclusive, checkpoint)
BUCKETS: list[tuple[str, int, int, int]] = [
    ("180+ dni", 180, 400, 240),
    ("90–180 dni", 90, 180, 135),
    ("60–90 dni", 60, 90, 75),
    ("30–60 dni", 30, 60, 45),
    ("14–30 dni", 14, 30, 21),
    ("7–14 dni", 7, 14, 10),
    ("0–7 dni", 0, 7, 4),
]
MIN_OFFERS_PER_BUCKET = 8
MIN_TRACKED_OFFERS = 10
MEANINGFUL_PCT = 3.0


@dataclass
class TrackedOffer:
    departure_date: date
    first_seen_at: datetime
    last_seen_at: datetime
    # (recorded_at, price_per_person) sorted ascending
    prices: list[tuple[datetime, float]]


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def price_at(t: TrackedOffer, moment: datetime) -> float | None:
    if moment < _aware(t.first_seen_at) or moment > _aware(t.last_seen_at):
        return None
    value = None
    for recorded_at, price in t.prices:
        if _aware(recorded_at) <= moment + timedelta(minutes=5):
            value = price
        else:
            break
    if value is None and t.prices:
        value = t.prices[0][1]
    return value


def _checkpoint_moment(dep: date, lead_days: int) -> datetime:
    return datetime(dep.year, dep.month, dep.day, 12, tzinfo=UTC) - timedelta(days=lead_days)


def bucket_for_lead(lead_days: int) -> str | None:
    for label, lo, hi, _ in BUCKETS:
        if lo < lead_days <= hi or (lo == 0 and lead_days == 0):
            return label
    return None


def build_curve(tracked: Sequence[TrackedOffer]) -> tuple[list[dict], int]:
    """Return per-bucket median relative price and how many offers had usable history."""
    per_bucket: dict[str, list[float]] = {label: [] for label, *_ in BUCKETS}
    usable = 0
    for t in tracked:
        samples: dict[str, float] = {}
        for label, _lo, _hi, checkpoint in BUCKETS:
            p = price_at(t, _checkpoint_moment(t.departure_date, checkpoint))
            if p is not None and p > 0:
                samples[label] = p
        if len(samples) < 2:
            continue
        usable += 1
        avg = statistics.fmean(samples.values())
        for label, p in samples.items():
            per_bucket[label].append(p / avg)
    curve = []
    for label, lo, hi, _ in BUCKETS:
        values = per_bucket[label]
        curve.append(
            {
                "bucket": label,
                "days_from": lo,
                "days_to": hi,
                "offers": len(values),
                "relative_price_pct": (
                    round((statistics.median(values) - 1) * 100, 1)
                    if len(values) >= MIN_OFFERS_PER_BUCKET
                    else None
                ),
            }
        )
    return curve, usable


def recommend(curve: list[dict], usable: int, lead_days: int | None) -> dict:
    if usable < MIN_TRACKED_OFFERS:
        return {
            "verdict": "insufficient_data",
            "message": (
                f"Za mało historii cen: mamy {usable} ofert śledzonych w kilku terminach "
                f"przed wylotem, potrzeba co najmniej {MIN_TRACKED_OFFERS}. "
                "Wynik pojawi się sam, gdy import pozbiera więcej danych."
            ),
        }
    known = [c for c in curve if c["relative_price_pct"] is not None]
    if len(known) < 2:
        return {
            "verdict": "insufficient_data",
            "message": "Za mało danych w poszczególnych okresach przed wylotem.",
        }
    cheapest = min(known, key=lambda c: c["relative_price_pct"])
    if lead_days is None:
        return {
            "verdict": "info",
            "cheapest_bucket": cheapest["bucket"],
            "message": (
                f"Najtaniej zwykle {cheapest['bucket']} przed wylotem "
                f"({cheapest['relative_price_pct']:+.0f}% względem średniej ceny oferty)."
            ),
        }
    current_label = bucket_for_lead(lead_days)
    current = next((c for c in known if c["bucket"] == current_label), None)
    later = [c for c in known if c["days_to"] <= lead_days and c["bucket"] != current_label]
    if current is None:
        return {
            "verdict": "insufficient_data",
            "message": f"Brak danych dla okresu {current_label or lead_days} dni przed wylotem.",
            "cheapest_bucket": cheapest["bucket"],
        }
    if not later:
        if lead_days <= 7:  # final booking window: nothing left to wait for
            return {
                "verdict": "buy_now",
                "message": "Do wylotu zostało niewiele czasu, nie ma na co czekać.",
                "cheapest_bucket": cheapest["bucket"],
            }
        return {
            "verdict": "insufficient_data",
            "message": "Brak historii cen z okresu bliżej wylotu, więc nie wiemy, czy warto czekać.",
            "current_bucket": current_label,
            "cheapest_bucket": cheapest["bucket"],
        }
    best_later = min(later, key=lambda c: c["relative_price_pct"])
    diff = current["relative_price_pct"] - best_later["relative_price_pct"]
    if diff >= MEANINGFUL_PCT:
        verdict, message = (
            "wait",
            f"Zwykle tanieje: {best_later['bucket']} przed wylotem ceny były średnio "
            f"o {diff:.0f}% niższe niż teraz. Uwaga, najlepsze hotele mogą się wyprzedać.",
        )
    elif max(c["relative_price_pct"] for c in later) - current["relative_price_pct"] >= MEANINGFUL_PCT:
        verdict, message = (
            "buy_now",
            "Zwykle drożeje bliżej wylotu, więc lepiej kupić teraz.",
        )
    else:
        verdict, message = ("stable", "Ceny zwykle są stabilne, czekanie raczej niewiele da.")
    return {
        "verdict": verdict,
        "message": message,
        "current_bucket": current_label,
        "cheapest_bucket": cheapest["bucket"],
    }


async def best_time_to_buy(
    session,
    country: str,
    *,
    departure_month: int | None = None,
    adults: int | None = None,
    meal_type: str | None = None,
    departure_date: date | None = None,
    now: datetime | None = None,
) -> dict:
    """Curve + verdict for one destination, from offers we tracked over time.

    departure_date (optional) is the trip the user plans; it sets "now" on the
    curve (how many days before departure we are today).
    """
    from sqlalchemy import extract, select
    from sqlalchemy.orm import selectinload

    from app.models.offer import Offer

    now = now or datetime.now(UTC)
    stmt = (
        select(Offer)
        .where(Offer.country == country)
        .options(selectinload(Offer.price_history))
    )
    if departure_month is not None:
        stmt = stmt.where(extract("month", Offer.departure_date) == departure_month)
    if adults is not None:
        stmt = stmt.where(Offer.adults == adults)
    if meal_type:
        stmt = stmt.where(Offer.meal_type == meal_type)
    offers = (await session.execute(stmt)).scalars().all()

    tracked = [
        TrackedOffer(
            departure_date=o.departure_date,
            first_seen_at=_aware(o.first_seen_at),
            last_seen_at=_aware(o.last_seen_at),
            prices=sorted(
                ((_aware(h.recorded_at), float(h.price_per_person)) for h in o.price_history),
                key=lambda x: x[0],
            ),
        )
        for o in offers
        if o.first_seen_at and o.last_seen_at
    ]
    curve, usable = build_curve(tracked)
    lead_days = (departure_date - now.date()).days if departure_date else None
    return {
        "country": country,
        "departure_month": departure_month,
        "offers_considered": len(tracked),
        "offers_with_history": usable,
        "lead_days": lead_days,
        "curve": curve,
        "recommendation": recommend(curve, usable, lead_days),
    }
