"""Flight layer of the deal map: cheapest stored Aviasales fare per destination city.

Reads only fares already in the database (collected by the scheduler or earlier searches),
so opening the map never spends API calls. Prices are for one adult, return trips.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enrichment.locations import CURATED, fold
from app.flights.places import POLISH_AIRPORT_CODES, ensure_places, place
from app.flights.service import evaluate_fares, fare_out, row_to_fare
from app.models.flight import FlightFare

OBSERVED_DAYS = 7


def _coords(code: str) -> tuple[float, float] | None:
    p = place(code)
    if p.lat is not None and p.lon is not None:
        return p.lat, p.lon
    return CURATED.get(fold(p.name))


async def flight_points(
    session: AsyncSession,
    origins: list[str],
    date_from: date | None,
    date_to: date | None,
    nights_min: int | None,
    nights_max: int | None,
    max_price: float | None = None,
    now: datetime | None = None,
) -> dict:
    await ensure_places()
    now = now or datetime.now(UTC)
    today = now.date()
    conds = [
        FlightFare.origin.in_(origins),
        FlightFare.observed_on >= today - timedelta(days=OBSERVED_DAYS),
        FlightFare.depart_date > today,
        FlightFare.trip_days > 0,
        FlightFare.variant == "any",
    ]
    if date_from:
        conds.append(FlightFare.depart_date >= date_from)
    if date_to:
        conds.append(FlightFare.depart_date <= date_to)
    if nights_min:
        conds.append(FlightFare.trip_days >= nights_min)
    if nights_max:
        conds.append(FlightFare.trip_days <= nights_max)
    if max_price:
        conds.append(FlightFare.price <= max_price)
    rows = (await session.execute(select(FlightFare).where(*conds))).scalars().all()

    # cheapest fare per destination (newest observation wins a tie)
    best: dict[str, FlightFare] = {}
    for r in rows:
        if r.destination in POLISH_AIRPORT_CODES:
            continue
        cur = best.get(r.destination)
        if cur is None or (r.price, -r.observed_at.timestamp()) < (
            cur.price,
            -cur.observed_at.timestamp(),
        ):
            best[r.destination] = r

    fares = [(row_to_fare(r), r) for r in best.values()]
    evaluated = await evaluate_fares(session, [f for f, _ in fares], calendar_fallback=False)
    items = []
    unplaced = 0
    for (f, deal), (_, row) in zip(evaluated, fares, strict=True):
        xy = _coords(f.destination)
        if xy is None:
            unplaced += 1
            continue
        out = fare_out(f, deal, row.observed_at)
        out["lat"], out["lon"] = xy
        items.append(out)
    items.sort(key=lambda i: i["price"])
    return {"items": items, "unplaced": unplaced, "observed_days": OBSERVED_DAYS}
