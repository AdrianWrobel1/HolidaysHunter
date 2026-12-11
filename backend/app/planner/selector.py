"""Deterministic selection and ranking of real offers for TripCriteria.

Ranking = 60% "deal" (price per night vs the median of comparable available
offers) + 40% hotel rating. Every number shown to the user is computed here.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import and_, extract, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from app.models.offer import Offer
from app.models.price_history import PriceHistory
from app.planner.climate import (
    CANARY_REGIONS,
    COUNTRY_MAX_TEMP_C,
    REGION_MAX_TEMP_C,
    max_temp,
    months_between,
)
from app.planner.schemas import TripCriteria

CANDIDATE_LIMIT = 1500
MIN_COMPARABLES = 5


@dataclass
class Ranked:
    offer: Offer
    score: float
    deal_component: float
    rating_component: float
    deal_pct: float | None
    median_ppn: Decimal | None
    comparable_count: int
    comparable_basis: str | None
    approx_temp: int | None
    over_budget: bool
    group_price: Decimal


@dataclass
class Selection:
    criteria: TripCriteria
    ranked: list[Ranked]
    candidates_count: int
    relaxations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    history: dict[Any, tuple[Decimal, Decimal]] = field(default_factory=dict)


def _ppn(offer: Offer) -> Decimal:
    nights = max(int(offer.duration_nights or 1), 1)
    return Decimal(offer.price_per_person) / nights


def _budget_limit_pp(c: TripCriteria, tolerance: Decimal = Decimal(1)) -> Decimal | None:
    if c.budget is None:
        return None
    per_person = c.budget if c.budget_basis == "per_person" else c.budget / c.persons
    return per_person * tolerance


def _conditions(c: TripCriteria, today: date, budget_tolerance: Decimal) -> list[Any]:
    conds: list[Any] = [Offer.is_available.is_(True), Offer.departure_date >= today]
    if c.countries:
        conds.append(Offer.country.in_(c.countries))
    if c.regions:
        conds.append(
            or_(
                *[
                    or_(
                        Offer.region.ilike(f"%{r}%"),
                        Offer.city.ilike(f"%{r}%"),
                        Offer.title.ilike(f"%{r}%"),
                    )
                    for r in c.regions
                ]
            )
        )
    if c.departure_cities:
        conds.append(or_(*[Offer.departure_city.ilike(f"%{d}%") for d in c.departure_cities]))
    if c.date_from:
        conds.append(Offer.departure_date >= c.date_from)
    if c.date_to:
        conds.append(Offer.departure_date <= c.date_to)
    if c.duration_min:
        conds.append(Offer.duration_nights >= c.duration_min)
    if c.duration_max:
        conds.append(Offer.duration_nights <= c.duration_max)
    limit_pp = _budget_limit_pp(c, budget_tolerance)
    if limit_pp is not None:
        conds.append(Offer.price_per_person <= limit_pp)
    if c.meal_types:
        conds.append(Offer.meal_type.in_(c.meal_types))
    if c.hotel_stars_min:
        conds.append(Offer.hotel_stars >= c.hotel_stars_min)
    if c.hotel_rating_min:
        conds.append(Offer.hotel_rating >= c.hotel_rating_min)
    if c.min_temp_c is not None:
        conds.append(_temperature_condition(c.min_temp_c))
    return conds


def _temperature_condition(min_temp: int) -> Any:
    """SQL predicate: (country, departure month) is warm enough per the climate table.

    Applied in SQL so the candidate LIMIT never cuts off warm offers in favour of
    cheaper cold ones. Mirrors ``max_temp``: Canary regions use their own climate.
    """
    month = extract("month", Offer.departure_date)
    canary_months = [
        m for m in range(1, 13) if REGION_MAX_TEMP_C["Wyspy Kanaryjskie"][m - 1] >= min_temp
    ]
    region_lower = func.lower(func.coalesce(Offer.region, ""))
    is_canary = region_lower.in_(sorted(CANARY_REGIONS))
    clauses = []
    if canary_months:
        clauses.append(and_(is_canary, month.in_(canary_months)))
    for country, temps in COUNTRY_MAX_TEMP_C.items():
        months = [m for m in range(1, 13) if temps[m - 1] >= min_temp]
        if months:
            clauses.append(and_(~is_canary, Offer.country == country, month.in_(months)))
    return or_(*clauses) if clauses else Offer.id.is_(None)


def _fits_temperature(offer: Offer, min_temp: int | None) -> tuple[bool, int | None]:
    t = max_temp(offer.country, offer.region, offer.departure_date.month)
    if min_temp is None:
        return True, t
    return (t is not None and t >= min_temp), t


async def _fetch(session: AsyncSession, c: TripCriteria, today: date, tol: Decimal) -> list[Offer]:
    stmt = (
        select(Offer)
        .options(raiseload(Offer.price_history))
        .where(and_(*_conditions(c, today, tol)))
        .order_by(Offer.price_per_person.asc())
        .limit(CANDIDATE_LIMIT)
    )
    offers = list((await session.execute(stmt)).scalars().all())
    if c.min_temp_c is not None:
        offers = [o for o in offers if _fits_temperature(o, c.min_temp_c)[0]]
    return offers


def _relaxation_steps(c: TripCriteria) -> list[tuple[str, TripCriteria, Decimal]]:
    """Progressively looser variants of the criteria, each with its description."""
    steps: list[tuple[str, TripCriteria, Decimal]] = []
    cur = c
    tol = Decimal(1)
    if cur.date_from or cur.date_to:
        cur = replace_criteria(
            cur,
            date_from=cur.date_from - timedelta(days=7) if cur.date_from else None,
            date_to=cur.date_to + timedelta(days=7) if cur.date_to else None,
        )
        steps.append(("Poszerzyłem termin o 7 dni w każdą stronę.", cur, tol))
    if cur.duration_min or cur.duration_max:
        cur = replace_criteria(
            cur,
            duration_min=max(1, cur.duration_min - 2) if cur.duration_min else None,
            duration_max=cur.duration_max + 2 if cur.duration_max else None,
        )
        steps.append(("Dopuściłem długość pobytu ±2 noce.", cur, tol))
    if cur.hotel_rating_min or cur.hotel_stars_min:
        cur = replace_criteria(cur, hotel_rating_min=None, hotel_stars_min=None)
        steps.append(("Pominąłem minimalną ocenę i gwiazdki hotelu.", cur, tol))
    if cur.budget is not None:
        tol = Decimal("1.15")
        steps.append(("Dopuściłem oferty do 15% ponad budżet (są oznaczone).", cur, tol))
    if cur.departure_cities:
        cur = replace_criteria(cur, departure_cities=[])
        steps.append(("Pominąłem lotnisko wylotu.", cur, tol))
    if cur.meal_types:
        cur = replace_criteria(cur, meal_types=[])
        steps.append(("Pominąłem rodzaj wyżywienia.", cur, tol))
    return steps


def replace_criteria(c: TripCriteria, **changes: Any) -> TripCriteria:
    return c.model_copy(update=changes)


async def _medians(
    session: AsyncSession, offers: list[Offer], today: date
) -> dict[tuple, list[Decimal]]:
    """Price-per-night samples of comparable available offers, keyed for lookup."""
    if not offers:
        return {}
    countries = sorted({o.country for o in offers})
    lo = min(o.departure_date for o in offers) - timedelta(days=30)
    hi = max(o.departure_date for o in offers) + timedelta(days=30)
    stmt = select(
        Offer.country,
        Offer.meal_type,
        Offer.hotel_stars,
        Offer.departure_date,
        Offer.price_per_person,
        Offer.duration_nights,
    ).where(
        Offer.is_available.is_(True),
        Offer.departure_date >= max(lo, today),
        Offer.departure_date <= hi,
        Offer.country.in_(countries),
        Offer.duration_nights > 0,
    )
    samples: dict[tuple, list[tuple[date, Decimal]]] = {}
    for country, meal, stars, dep, ppp, nights in (await session.execute(stmt)).all():
        ppn = Decimal(ppp) / max(int(nights), 1)
        star_bucket = int(stars) if stars is not None else None
        samples.setdefault(("full", country, meal, star_bucket), []).append((dep, ppn))
        samples.setdefault(("meal", country, meal), []).append((dep, ppn))
        samples.setdefault(("country", country), []).append((dep, ppn))
    return samples  # type: ignore[return-value]


def _comparable(offer: Offer, samples: dict) -> tuple[Decimal | None, int, str | None]:
    stars = int(offer.hotel_stars) if offer.hotel_stars is not None else None
    meal_label = offer.meal_type
    keys = [
        (
            ("full", offer.country, offer.meal_type, stars),
            f"{offer.country}, {meal_label}, {stars}*"
            if stars
            else f"{offer.country}, {meal_label}",
        ),
        (("meal", offer.country, offer.meal_type), f"{offer.country}, {meal_label}"),
        (("country", offer.country), offer.country),
    ]
    for key, label in keys:
        window = [
            ppn for dep, ppn in samples.get(key, []) if abs((dep - offer.departure_date).days) <= 30
        ]
        if len(window) >= MIN_COMPARABLES:
            return Decimal(statistics.median(window)), len(window), f"{label}, wylot ±30 dni"
    return None, 0, None


def _rank(
    c: TripCriteria, offers: list[Offer], samples: dict, budget_pp: Decimal | None
) -> list[Ranked]:
    ranked: list[Ranked] = []
    for o in offers:
        median, count, basis = _comparable(o, samples)
        deal_pct = None
        deal_component = 50.0
        if median and median > 0:
            deal_pct = float((median - _ppn(o)) / median * 100)
            deal_component = max(0.0, min(100.0, (deal_pct + 30) / 70 * 100))
        rating_component = float(o.hotel_rating) * 10 if o.hotel_rating is not None else 50.0
        score = round(0.6 * deal_component + 0.4 * rating_component, 1)
        _, temp = _fits_temperature(o, None)
        ranked.append(
            Ranked(
                offer=o,
                score=score,
                deal_component=round(deal_component, 1),
                rating_component=round(rating_component, 1),
                deal_pct=round(deal_pct, 1) if deal_pct is not None else None,
                median_ppn=median.quantize(Decimal("1"), ROUND_HALF_UP) if median else None,
                comparable_count=count,
                comparable_basis=basis,
                approx_temp=temp,
                over_budget=bool(budget_pp is not None and Decimal(o.price_per_person) > budget_pp),
                group_price=(Decimal(o.price_per_person) * c.persons).quantize(
                    Decimal("1"), ROUND_HALF_UP
                ),
            )
        )
    ranked.sort(key=lambda r: (r.over_budget, -r.score, r.offer.price_per_person))
    return ranked


def _diversify(ranked: list[Ranked], limit: int) -> list[Ranked]:
    """One offer per hotel; then at most 2 per region while alternatives exist."""
    seen_hotels: set[str] = set()
    per_hotel: list[Ranked] = []
    for r in ranked:
        key = f"{r.offer.provider}|{r.offer.hotel_name}".lower()
        hotel_key = r.offer.hotel_name.lower()
        if hotel_key in seen_hotels or key in seen_hotels:
            continue
        seen_hotels.add(hotel_key)
        per_hotel.append(r)
    picked: list[Ranked] = []
    region_count: dict[str, int] = {}
    for r in per_hotel:
        region = (r.offer.region or r.offer.country).lower()
        if region_count.get(region, 0) >= 2:
            continue
        region_count[region] = region_count.get(region, 0) + 1
        picked.append(r)
        if len(picked) == limit:
            return picked
    for r in per_hotel:  # not enough variety: fill up regardless of region
        if r not in picked:
            picked.append(r)
            if len(picked) == limit:
                break
    return picked


async def select_offers(
    session: AsyncSession, criteria: TripCriteria, *, limit: int, today: date
) -> Selection:
    warnings: list[str] = []
    c = criteria
    if c.min_temp_c is not None and not c.countries:
        # Restrict the SQL query to destinations that can be warm enough at all.
        # Without an upper date any future month is searchable, so check all of them.
        start = c.date_from or today
        end = c.date_to or (start + timedelta(days=365))
        months = months_between(start, end)
        warm = [
            country
            for country, temps in COUNTRY_MAX_TEMP_C.items()
            if any(temps[m - 1] >= c.min_temp_c for m in months)
        ]
        canary_warm = any(max_temp("Hiszpania", "Teneryfa", m) >= c.min_temp_c for m in months)
        if canary_warm and "Hiszpania" not in warm:
            warm.append("Hiszpania")
        c = replace_criteria(c, countries=warm)

    relaxations: list[str] = []
    tol = Decimal(1)
    offers = await _fetch(session, c, today, tol)
    if not offers:
        for description, relaxed, relaxed_tol in _relaxation_steps(c):
            offers = await _fetch(session, relaxed, today, relaxed_tol)
            relaxations.append(description)
            if offers:
                c, tol = relaxed, relaxed_tol
                break

    if not offers:
        total = (
            await session.execute(
                select(func.count(Offer.id)).where(
                    Offer.is_available.is_(True), Offer.departure_date >= today
                )
            )
        ).scalar_one()
        if total == 0:
            warnings.append(
                "Baza nie ma żadnych aktualnych ofert. Uruchom import i spróbuj ponownie."
            )
        return Selection(
            criteria=c, ranked=[], candidates_count=0, relaxations=relaxations, warnings=warnings
        )

    if c.min_temp_c is not None:
        warnings.append(
            "Temperatura to orientacyjna średnia maksymalna dla kierunku i miesiąca, nie prognoza."
        )
    if c.children:
        warnings.append(
            "Cenę dla grupy liczę jak dla dorosłych; zniżki dla dzieci sprawdź u biura."
        )

    samples = await _medians(session, offers, today)
    ranked = _rank(c, offers, samples, _budget_limit_pp(c))
    picked = _diversify(ranked, limit)

    history: dict[Any, tuple[Decimal, Decimal]] = {}
    ids = [r.offer.id for r in picked]
    if ids:
        rows = await session.execute(
            select(PriceHistory.offer_id, PriceHistory.price_per_person, PriceHistory.recorded_at)
            .where(PriceHistory.offer_id.in_(ids))
            .order_by(PriceHistory.recorded_at.asc())
        )
        first: dict[Any, Decimal] = {}
        low: dict[Any, Decimal] = {}
        for oid, ppp, _ in rows.all():
            first.setdefault(oid, Decimal(ppp))
            low[oid] = min(low.get(oid, Decimal(ppp)), Decimal(ppp))
        history = {oid: (first[oid], low[oid]) for oid in first}

    return Selection(
        criteria=c,
        ranked=picked,
        candidates_count=len(offers),
        relaxations=relaxations,
        warnings=warnings,
        history=history,
    )
