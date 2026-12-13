"""Flights: collection, search, price calendar, history and deal ranking."""

import asyncio
import logging
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import case, delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.flights.client import Fare, FlightsApiError, TravelpayoutsClient, booking_url
from app.flights.deals import (
    BUCKET_LABELS,
    FlightDeal,
    RouteStats,
    evaluate,
    fare_warnings,
    stats_from_prices,
    trip_bucket,
)
from app.flights.places import POLISH_AIRPORT_CODES, ensure_places, place
from app.models.flight import FlightFare, FlightWatch

logger = logging.getLogger(__name__)

_collect_lock = asyncio.Lock()
last_collect: dict[str, Any] = {}

# Short in-memory cache for user searches (the API data itself refreshes ~hourly).
_search_cache: dict[tuple, tuple[float, list[Fare]]] = {}
_SEARCH_TTL = 15 * 60


def _now() -> datetime:
    return datetime.now(UTC)


def month_str(d: date) -> str:
    return d.strftime("%Y-%m")


def months_between(start: date, end: date, cap: int = 12) -> list[str]:
    out: list[str] = []
    cur = date(start.year, start.month, 1)
    while cur <= end and len(out) < cap:
        out.append(month_str(cur))
        cur = date(cur.year + (cur.month // 12), cur.month % 12 + 1, 1)
    return out


def _local_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def row_to_fare(row: FlightFare) -> Fare:
    return Fare(
        origin=row.origin,
        destination=row.destination,
        depart_date=row.depart_date,
        return_date=row.return_date,
        price=Decimal(row.price),
        origin_airport=row.origin_airport,
        destination_airport=row.destination_airport,
        airline=row.airline,
        flight_number=row.flight_number,
        transfers=row.transfers,
        return_transfers=row.return_transfers,
        duration_minutes=row.duration_minutes,
        departure_at=_local_dt(row.departure_at),
        return_at=_local_dt(row.return_at),
        link=row.link,
        found_on=row.found_on,
        gate=row.gate,
    )


# --- Storage -------------------------------------------------------------------


async def save_fares(session: AsyncSession, fares: list[Fare], source: str) -> int:
    """Upsert observations: per route/date/trip length/day keep the lowest price.

    Variant "any" is the cheapest itinerary (price history and statistics use only it).
    When that one has a stopover or a night leg, the cheapest direct ("direct") and the
    cheapest daytime ("day") itineraries are kept too, so alerts that require them
    still see a matching fare.
    """
    if not fares:
        return 0
    now = _now()
    today = now.date()
    best: dict[tuple, Fare] = {}
    for f in fares:
        variants = ["any"]
        if f.transfers == 0 and (f.return_transfers or 0) == 0:
            variants.append("direct")
        if not fare_warnings(f.departure_at, f.return_at, 0):
            variants.append("day")
        for v in variants:
            k = (f.origin, f.destination, f.depart_date, f.trip_days, v)
            if k not in best or f.price < best[k].price:
                best[k] = f
    # Drop "direct"/"day" rows that are the same itinerary as "any".
    for k in [k for k in best if k[4] != "any"]:
        if best[k] is best.get((*k[:4], "any")):
            del best[k]
    rows = [
        {
            "origin": f.origin[:3],
            "destination": f.destination[:3],
            "origin_airport": (f.origin_airport or None) and f.origin_airport[:3],
            "destination_airport": (f.destination_airport or None) and f.destination_airport[:3],
            "depart_date": f.depart_date,
            "return_date": f.return_date,
            "trip_days": f.trip_days,
            "price": f.price,
            "airline": (f.airline or None) and f.airline[:3],
            "flight_number": (f.flight_number or None) and f.flight_number[:10],
            "transfers": f.transfers,
            "return_transfers": f.return_transfers,
            "duration_minutes": f.duration_minutes,
            "departure_at": f.departure_at.isoformat() if f.departure_at else None,
            "return_at": f.return_at.isoformat() if f.return_at else None,
            "link": f.link,
            "found_on": f.found_on,
            "gate": f.gate,
            "observed_on": today,
            "observed_at": now,
            "source": source,
            "variant": k[4],
        }
        for k, f in best.items()
    ]
    total = 0
    for i in range(0, len(rows), 500):
        chunk = rows[i : i + 500]
        stmt = insert(FlightFare).values(chunk)
        updatable = {
            c: stmt.excluded[c]
            for c in chunk[0]
            if c
            not in ("origin", "destination", "depart_date", "trip_days", "observed_on", "variant")
        }
        # Equal price: refresh freshness (observed_at, found_on, link) as well.
        stmt = stmt.on_conflict_do_update(
            constraint="uq_flight_fare_daily",
            set_=updatable,
            where=stmt.excluded.price <= FlightFare.price,
        )
        await session.execute(stmt)
        total += len(chunk)
    return total


async def prune_history(session: AsyncSession) -> int:
    cutoff = _now().date() - timedelta(days=settings.flights_history_days)
    res = await session.execute(delete(FlightFare).where(FlightFare.observed_on < cutoff))
    return res.rowcount or 0


# --- Statistics ----------------------------------------------------------------

_bucket_sql = case(
    (FlightFare.trip_days <= 0, 0),
    (FlightFare.trip_days <= 4, 1),
    (FlightFare.trip_days <= 9, 2),
    (FlightFare.trip_days <= 16, 3),
    else_=4,
)
_month_sql = func.to_char(FlightFare.depart_date, "YYYY-MM")

StatsKey = tuple[str, str, int, str]  # origin, destination, bucket, YYYY-MM


def stats_key(f: Fare) -> StatsKey:
    return (f.origin, f.destination, trip_bucket(f.trip_days), month_str(f.depart_date))


def route_stats_query(since: date, where=()):
    """Per route, trip type and departure month: distribution of per-departure prices.

    Each (departure date, trip length) contributes ONE value, the median of its daily
    lows over the observation window, so a cached fare repeated for days or a date
    that is checked often does not outweigh the rest.
    """
    per_date = (
        select(
            FlightFare.origin.label("o"),
            FlightFare.destination.label("d"),
            _bucket_sql.label("b"),
            _month_sql.label("m"),
            func.percentile_cont(0.5).within_group(FlightFare.price).label("p"),
            func.min(FlightFare.price).label("lo"),
        )
        .where(FlightFare.observed_on >= since, FlightFare.variant == "any", *where)
        .group_by(
            FlightFare.origin, FlightFare.destination, FlightFare.depart_date, FlightFare.trip_days
        )
        .subquery()
    )
    return (
        select(
            per_date.c.o,
            per_date.c.d,
            per_date.c.b,
            per_date.c.m,
            func.count().label("n"),
            func.percentile_cont(0.5).within_group(per_date.c.p).label("p50"),
            func.percentile_cont(0.25).within_group(per_date.c.p).label("p25"),
            func.percentile_cont(0.75).within_group(per_date.c.p).label("p75"),
            func.min(per_date.c.lo).label("pmin"),
        )
        .group_by(per_date.c.o, per_date.c.d, per_date.c.b, per_date.c.m)
    )


async def history_stats(session: AsyncSession, keys: set[StatsKey]) -> dict[StatsKey, RouteStats]:
    """Typical fare per route, trip type and departure month from stored observations."""
    if not keys:
        return {}
    since = _now().date() - timedelta(days=settings.flights_history_days)
    route_list = list({(k[0], k[1]) for k in keys})
    out: dict[StatsKey, RouteStats] = {}
    for i in range(0, len(route_list), 400):
        chunk = route_list[i : i + 400]
        q = route_stats_query(
            since, (tuple_(FlightFare.origin, FlightFare.destination).in_(chunk),)
        )
        for r in (await session.execute(q)).all():
            key = (r.o, r.d, int(r.b), r.m)
            if key in keys:
                out[key] = RouteStats(
                    sample_size=int(r.n),
                    median=float(r.p50),
                    p25=float(r.p25),
                    p75=float(r.p75),
                    minimum=float(r.pmin),
                    source="history",
                )
    return out


async def previous_prices(session: AsyncSession, fares: list[Fare]) -> dict[str, Decimal]:
    """Latest price for the same route + dates observed before today."""
    if not fares:
        return {}
    today = _now().date()
    keys = list({(f.origin, f.destination, f.depart_date, f.trip_days) for f in fares})
    out: dict[str, Decimal] = {}
    for i in range(0, len(keys), 400):
        chunk = keys[i : i + 400]
        key_cols = (
            FlightFare.origin,
            FlightFare.destination,
            FlightFare.depart_date,
            FlightFare.trip_days,
        )
        latest = (
            select(*key_cols, func.max(FlightFare.observed_on).label("last_on"))
            .where(
                FlightFare.observed_on < today,
                FlightFare.variant == "any",
                tuple_(*key_cols).in_(chunk),
            )
            .group_by(*key_cols)
            .subquery()
        )
        q = select(*key_cols, FlightFare.price).join(
            latest,
            (FlightFare.origin == latest.c.origin)
            & (FlightFare.destination == latest.c.destination)
            & (FlightFare.depart_date == latest.c.depart_date)
            & (FlightFare.trip_days == latest.c.trip_days)
            & (FlightFare.observed_on == latest.c.last_on)
            & (FlightFare.variant == "any"),
        )
        for r in (await session.execute(q)).all():
            out[f"{r.origin}|{r.destination}|{r.depart_date}|{r.trip_days}"] = Decimal(r.price)
    return out


async def evaluate_fares(
    session: AsyncSession, fares: list[Fare], calendar_fallback: bool = True
) -> list[tuple[Fare, FlightDeal]]:
    """Deal evaluation for a batch. Falls back to the batch itself (same route,
    trip type and month) when stored history is too short."""
    keys = {stats_key(f) for f in fares}
    hist = await history_stats(session, keys)
    prev = await previous_prices(session, fares)
    batch: dict[StatsKey, list[float]] = defaultdict(list)
    if calendar_fallback:
        for f in fares:
            batch[stats_key(f)].append(float(f.price))
    out = []
    for f in fares:
        k = stats_key(f)
        stats = hist.get(k)
        if (stats is None or stats.sample_size < 8) and calendar_fallback:
            stats = stats_from_prices(batch[k], source="calendar") or stats
        warns = fare_warnings(f.departure_at, f.return_at, f.transfers, f.return_transfers)
        p = prev.get(f"{f.origin}|{f.destination}|{f.depart_date}|{f.trip_days}")
        out.append((f, evaluate(f.price, stats, p, warns)))
    return out


def fare_out(f: Fare, deal: FlightDeal | None = None, observed_at: datetime | None = None) -> dict:
    o, d = place(f.origin), place(f.destination)
    return {
        "key": f.key,
        "origin": f.origin,
        "origin_name": o.name,
        "origin_airport": f.origin_airport,
        "destination": f.destination,
        "destination_name": d.name,
        "destination_airport": f.destination_airport,
        "country": d.country,
        "country_code": d.country_code,
        "depart_date": f.depart_date.isoformat(),
        "return_date": f.return_date.isoformat() if f.return_date else None,
        "trip_days": f.trip_days,
        "trip_type": BUCKET_LABELS[trip_bucket(f.trip_days)],
        "price": float(f.price),
        "airline": f.airline,
        "flight_number": f.flight_number,
        "transfers": f.transfers,
        "return_transfers": f.return_transfers,
        "duration_minutes": f.duration_minutes,
        "departure_at": f.departure_at.isoformat() if f.departure_at else None,
        "return_at": f.return_at.isoformat() if f.return_at else None,
        "booking_url": booking_url(f.link, f),
        "found_on": f.found_on.isoformat() if f.found_on else None,
        "gate": f.gate,
        "observed_at": observed_at.isoformat() if observed_at else None,
        "deal": deal.as_dict() if deal else None,
    }


# --- Filters -------------------------------------------------------------------


def matches(
    f: Fare,
    *,
    one_way: bool | None = None,
    min_days: int | None = None,
    max_days: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    direct: bool = False,
    max_price: float | None = None,
    avoid_night: bool = False,
    countries: set[str] | None = None,
    destinations: set[str] | None = None,
    exclude_domestic: bool = True,
) -> bool:
    if one_way is True and f.return_date is not None:
        return False
    if one_way is False and f.return_date is None:
        return False
    if f.return_date is not None:
        if min_days is not None and f.trip_days < min_days:
            return False
        if max_days is not None and f.trip_days > max_days:
            return False
    if date_from and f.depart_date < date_from:
        return False
    if date_to and f.depart_date > date_to:
        return False
    if direct and (f.transfers > 0 or (f.return_transfers or 0) > 0):
        return False
    if max_price is not None and float(f.price) > max_price:
        return False
    if avoid_night and fare_warnings(f.departure_at, f.return_at, 0):
        return False
    if destinations and f.destination not in destinations:
        return False
    if countries and (place(f.destination).country_code or "") not in countries:
        return False
    return not (exclude_domestic and f.destination in POLISH_AIRPORT_CODES)


# --- Live search -----------------------------------------------------------------


async def _cached(key: tuple, loader) -> list[Fare]:
    loop = asyncio.get_running_loop()
    hit = _search_cache.get(key)
    if hit and loop.time() - hit[0] < _SEARCH_TTL:
        return hit[1]
    fares = await loader()
    _search_cache[key] = (loop.time(), fares)
    if len(_search_cache) > 500:
        for k in sorted(_search_cache, key=lambda k: _search_cache[k][0])[:100]:
            _search_cache.pop(k, None)
    return fares


async def search_anywhere(
    session: AsyncSession,
    origins: list[str],
    date_from: date,
    date_to: date,
    *,
    one_way: bool = False,
    min_days: int | None = None,
    max_days: int | None = None,
    direct: bool = False,
    max_price: float | None = None,
    avoid_night: bool = False,
    countries: set[str] | None = None,
    sort: str = "price",
    limit: int = 60,
) -> dict:
    """Cheapest destination from any of the origins ("dokądkolwiek")."""
    await ensure_places()
    months = months_between(date_from, date_to, cap=6)  # 120 days span at most 5 months
    fares: list[Fare] = []
    async with TravelpayoutsClient() as api:
        for origin in origins:
            for m in months:
                ck = ("any", origin, m, one_way, direct)
                fares += await _cached(
                    ck,
                    lambda origin=origin, m=m: api.prices_for_dates(
                        origin, departure_at=m, one_way=one_way, direct=direct, limit=1000
                    ),
                )
    await save_fares(session, fares, "search")
    await session.commit()
    flt = [
        f
        for f in fares
        if matches(
            f,
            one_way=one_way,
            min_days=min_days,
            max_days=max_days,
            date_from=date_from,
            date_to=date_to,
            direct=direct,
            max_price=max_price,
            avoid_night=avoid_night,
            countries=countries,
        )
    ]
    evaluated = await evaluate_fares(session, flt)
    best: dict[str, tuple[Fare, FlightDeal]] = {}
    for f, d in evaluated:
        cur = best.get(f.destination)
        if cur is None or f.price < cur[0].price:
            best[f.destination] = (f, d)
    items = list(best.values())
    if sort == "deal":
        items.sort(key=lambda x: (-(x[1].score if x[1].score is not None else -1), x[0].price))
    else:
        items.sort(key=lambda x: x[0].price)
    return {
        "items": [fare_out(f, d) for f, d in items[:limit]],
        "total_destinations": len(best),
        "searched_months": months,
        "source_note": "Ceny Aviasales z wyszukiwań z ostatnich dni, za 1 dorosłego.",
    }


async def price_calendar(
    session: AsyncSession,
    origin: str,
    destination: str,
    month: str,
    *,
    one_way: bool = True,
    min_days: int | None = None,
    max_days: int | None = None,
    direct: bool = False,
) -> dict:
    """Cheapest fare per departure day of a month, each rated against the route's typical fare."""
    await ensure_places()
    async with TravelpayoutsClient() as api:
        ck = ("cal", origin, destination, month, one_way, min_days, max_days, direct)
        fares = await _cached(
            ck,
            lambda: api.grouped_prices(
                origin,
                destination,
                departure_at=month,
                direct=direct,
                min_trip_duration=None if one_way else (min_days or 1),
                max_trip_duration=None if one_way else (max_days or 30),
            ),
        )
        fares = [
            f
            for f in fares
            if matches(
                f,
                one_way=one_way,
                min_days=min_days,
                max_days=max_days,
                direct=direct,
                exclude_domestic=False,
            )
        ]
        if not fares:
            # grouped_prices may be empty for some routes; prices_for_dates covers the same cache.
            fares = await _cached(
                ("calp", *ck[1:]),
                lambda: api.prices_for_dates(
                    origin,
                    destination,
                    departure_at=month,
                    return_at=None if one_way else month,
                    one_way=one_way,
                    direct=direct,
                    limit=1000,
                ),
            )
            fares = [
                f
                for f in fares
                if matches(
                    f,
                    one_way=one_way,
                    min_days=min_days,
                    max_days=max_days,
                    direct=direct,
                    exclude_domestic=False,
                )
            ]
    await save_fares(session, fares, "search")
    await session.commit()
    per_day: dict[date, Fare] = {}
    for f in fares:
        if f.depart_date not in per_day or f.price < per_day[f.depart_date].price:
            per_day[f.depart_date] = f
    evaluated = await evaluate_fares(session, list(per_day.values()))
    by_day = {f.depart_date: (f, d) for f, d in evaluated}
    y, m = (int(x) for x in month.split("-"))
    first = date(y, m, 1)
    nxt = date(y + (m // 12), m % 12 + 1, 1)
    days = []
    d = first
    cheapest = min((f.price for f in per_day.values()), default=None)
    while d < nxt:
        hit = by_day.get(d)
        days.append(
            {
                "date": d.isoformat(),
                "fare": fare_out(*hit) if hit else None,
                "cheapest": bool(hit and hit[0].price == cheapest),
            }
        )
        d += timedelta(days=1)
    prices = sorted(float(f.price) for f in per_day.values())
    return {
        "origin": origin,
        "origin_name": place(origin).name,
        "destination": destination,
        "destination_name": place(destination).name,
        "month": month,
        "days": days,
        "min_price": prices[0] if prices else None,
        "median_price": prices[len(prices) // 2] if prices else None,
        "days_with_price": len(prices),
    }


# --- Stored data -----------------------------------------------------------------


async def top_deals(
    session: AsyncSession,
    origins: list[str] | None = None,
    *,
    max_age_hours: int = 48,
    min_score: int = 60,
    one_way: bool | None = None,
    countries: set[str] | None = None,
    max_price: float | None = None,
    direct: bool = False,
    avoid_night: bool = False,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 40,
) -> list[dict]:
    """Best recently seen fares vs their route's history, one per destination and trip type."""
    await ensure_places()
    since = _now() - timedelta(hours=max_age_hours)
    q = select(FlightFare).where(
        FlightFare.observed_at >= since,
        FlightFare.depart_date >= max(date_from or date.min, _now().date() + timedelta(days=1)),
    )
    if origins:
        q = q.where(FlightFare.origin.in_(origins))
    if date_to:
        q = q.where(FlightFare.depart_date <= date_to)
    if max_price is not None:
        q = q.where(FlightFare.price <= max_price)
    if one_way is not None:
        q = q.where((FlightFare.trip_days == 0) if one_way else (FlightFare.trip_days > 0))
    if min_score > 50:
        # Pre-filter in SQL: keep only fares below the route median by the discount the
        # score threshold implies (score = 50 + 1.2 * discount%). Exact scoring follows.
        hist_since = _now().date() - timedelta(days=settings.flights_history_days)
        stats = route_stats_query(
            hist_since, (FlightFare.origin.in_(origins),) if origins else ()
        ).having(func.count() >= 8)
        stats = stats.subquery()
        factor = 1 - (min_score - 50) / 1.2 / 100
        q = q.join(
            stats,
            (stats.c.o == FlightFare.origin)
            & (stats.c.d == FlightFare.destination)
            & (stats.c.b == _bucket_sql)
            & (stats.c.m == _month_sql),
        ).where(FlightFare.price <= stats.c.p50 * factor + 0.5)
    rows = (await session.execute(q)).scalars().all()
    fares_obs = [(row_to_fare(r), r.observed_at) for r in rows]
    fares_obs = [
        (f, t)
        for f, t in fares_obs
        if matches(
            f,
            one_way=one_way,
            countries=countries,
            max_price=max_price,
            direct=direct,
            avoid_night=avoid_night,
        )
    ]
    observed = {f.key: t for f, t in fares_obs}
    evaluated = await evaluate_fares(session, [f for f, _ in fares_obs], calendar_fallback=False)
    best: dict[tuple, tuple[Fare, FlightDeal]] = {}
    for f, d in evaluated:
        if d.score is None or d.score < min_score:
            continue
        k = (f.origin, f.destination, trip_bucket(f.trip_days))
        cur = best.get(k)
        if cur is None or (d.score, -f.price) > (cur[1].score, -cur[0].price):
            best[k] = (f, d)
    # One per destination + trip type across origins: keep the highest score.
    per_dest: dict[tuple, tuple[Fare, FlightDeal]] = {}
    for (_, dest, bucket), (f, d) in best.items():
        cur = per_dest.get((dest, bucket))
        if cur is None or (d.score, -f.price) > (cur[1].score, -cur[0].price):
            per_dest[(dest, bucket)] = (f, d)
    items = sorted(per_dest.values(), key=lambda x: (-(x[1].score or 0), x[0].price))
    return [fare_out(f, d, observed.get(f.key)) for f, d in items[:limit]]


async def route_history(
    session: AsyncSession,
    origin: str,
    destination: str,
    *,
    one_way: bool = True,
    depart_month: str | None = None,
) -> dict:
    """Lowest price seen each day (any departure date in the month, or all) for a price chart."""
    await ensure_places()
    since = _now().date() - timedelta(days=settings.flights_history_days)
    q = (
        select(FlightFare.observed_on, func.min(FlightFare.price), func.count())
        .where(
            FlightFare.origin == origin,
            FlightFare.destination == destination,
            FlightFare.observed_on >= since,
            FlightFare.variant == "any",
            (FlightFare.trip_days == 0) if one_way else (FlightFare.trip_days > 0),
        )
        .group_by(FlightFare.observed_on)
        .order_by(FlightFare.observed_on)
    )
    if depart_month:
        q = q.where(_month_sql == depart_month)
    points = [
        {"date": d.isoformat(), "min_price": float(p), "fares": int(n)}
        for d, p, n in (await session.execute(q)).all()
    ]
    stats_q = select(
        func.count(),
        func.percentile_cont(0.5).within_group(FlightFare.price),
        func.min(FlightFare.price),
        func.max(FlightFare.price),
    ).where(
        FlightFare.origin == origin,
        FlightFare.destination == destination,
        FlightFare.observed_on >= since,
        FlightFare.variant == "any",
        (FlightFare.trip_days == 0) if one_way else (FlightFare.trip_days > 0),
    )
    if depart_month:
        stats_q = stats_q.where(_month_sql == depart_month)
    n, med, lo, hi = (await session.execute(stats_q)).one()
    return {
        "origin": origin,
        "origin_name": place(origin).name,
        "destination": destination,
        "destination_name": place(destination).name,
        "one_way": one_way,
        "depart_month": depart_month,
        "points": points,
        "observations": int(n or 0),
        "median_price": float(med) if med is not None else None,
        "min_price": float(lo) if lo is not None else None,
        "max_price": float(hi) if hi is not None else None,
    }


# --- Collection --------------------------------------------------------------------


async def collection_origins(session: AsyncSession) -> list[str]:
    origins = list(settings.flight_origin_list)
    rows = await session.execute(select(FlightWatch.origins).where(FlightWatch.is_active.is_(True)))
    for (codes,) in rows:
        for c in codes or []:
            if c and c.upper() not in origins:
                origins.append(c.upper())
    return origins


async def collect(session_factory, run_alerts: bool = True) -> dict[str, Any]:
    """Pull the cheapest fares from every home airport for the next months and store them."""
    if not settings.flights_enabled:
        return {"ok": False, "message": "Brak TRAVELPAYOUTS_TOKEN"}
    if _collect_lock.locked():
        return {"ok": False, "message": "Pobieranie lotów już trwa"}
    async with _collect_lock:
        started = _now()
        summary: dict[str, Any] = {"started_at": started.isoformat(), "fares": 0, "errors": []}
        await ensure_places()
        async with session_factory() as session:
            origins = await collection_origins(session)
            watch_routes = (
                await session.execute(
                    select(FlightWatch.origins, FlightWatch.destinations).where(
                        FlightWatch.is_active.is_(True)
                    )
                )
            ).all()
        today = started.date()
        months = months_between(
            today, today + timedelta(days=31 * settings.flights_months_ahead), cap=12
        )
        fetched: list[tuple[list[Fare], str]] = []
        async with TravelpayoutsClient() as api:
            for origin in origins:
                for m in months:
                    for one_way in (True, False):
                        try:
                            fetched.append(
                                (
                                    await api.prices_for_dates(
                                        origin,
                                        departure_at=m,
                                        one_way=one_way,
                                        limit=settings.flights_collect_limit,
                                    ),
                                    "collect",
                                )
                            )
                        except FlightsApiError as exc:
                            summary["errors"].append(f"{origin} {m}: {exc}")
                            if "401" in str(exc):
                                break
                try:
                    fetched.append((await api.special_offers(origin), "special"))
                except FlightsApiError as exc:
                    summary["errors"].append(f"{origin} okazje Aviasales: {exc}")
            # Specific destinations from alert rules get their own, deeper calendar.
            pairs = {
                (o.upper(), d.upper())
                for origins_, dests in watch_routes
                for o in origins_ or []
                for d in dests or []
            }
            for o, d in sorted(pairs)[:60]:
                for m in months[:4]:
                    for one_way in (True, False):
                        try:
                            fetched.append(
                                (
                                    await api.prices_for_dates(
                                        o, d, departure_at=m, one_way=one_way, limit=200
                                    ),
                                    "collect",
                                )
                            )
                        except FlightsApiError as exc:
                            summary["errors"].append(f"{o}-{d} {m}: {exc}")
        async with session_factory() as session:
            for fares, source in fetched:
                summary["fares"] += await save_fares(session, fares, source)
            summary["pruned"] = await prune_history(session)
            await session.commit()
        summary["origins"] = origins
        summary["months"] = months
        if run_alerts:
            from app.flights.alerts import run_flight_alerts

            try:
                summary["alerts"] = await run_flight_alerts(session_factory)
            except Exception:
                logger.exception("Flights: alerts failed")
                summary["errors"].append("Alerty lotnicze: błąd, szczegóły w logach")
        summary["finished_at"] = _now().isoformat()
        summary["ok"] = not summary["errors"] or summary["fares"] > 0
        last_collect.clear()
        last_collect.update(summary)
        logger.info(
            "Flights: collected %d fares from %s (%d errors)",
            summary["fares"],
            origins,
            len(summary["errors"]),
        )
        return summary


async def status(session: AsyncSession) -> dict:
    count, last = (
        await session.execute(select(func.count(FlightFare.id), func.max(FlightFare.observed_at)))
    ).one()
    routes = (
        await session.execute(
            select(func.count()).select_from(
                select(FlightFare.origin, FlightFare.destination).distinct().subquery()
            )
        )
    ).scalar()
    return {
        "enabled": settings.flights_enabled,
        "affiliate": bool(settings.travelpayouts_marker),
        "origins": settings.flight_origin_list,
        "interval_minutes": settings.flights_interval_minutes,
        "fares_stored": int(count or 0),
        "routes": int(routes or 0),
        "last_observed_at": last.isoformat() if last else None,
        "last_collect": dict(last_collect) or None,
        "collecting": _collect_lock.locked(),
    }
