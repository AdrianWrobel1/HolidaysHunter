""""Jadę gdziekolwiek": budget + dates -> the 3 best trips, each with reasons.

Candidates:
- packages from the database (real prices, Deal Score, guest rating),
- flight + hotel ideas from stored Aviasales fares, where the money left after the flight
  is enough for a decent hotel. The hotel part is never priced by the app: the idea says
  how much is left per night and links to a hotel search.

Ranking is deterministic and every number in the reasons comes from the data:
  package  = 45% Deal Score + 25% guest rating + 15% weather fit + 15% budget headroom - risk
  DIY idea = 40 + up to 25 for money left per night + 15% weather fit - risk (capped at 72,
             because the hotel is unknown)
The top 3 are picked from different countries when possible.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.airports import canonical_airport, expand_airports
from app.deals.validation import validate_offer
from app.enrichment.locations import fold
from app.flights.places import place
from app.models.offer import Offer
from app.planner.climate import max_temp, months_between
from app.planner.schemas import MEAL_LABELS_PL
from app.services.app_settings_service import UserPreferences, load_preferences
from app.services.personal_service import hotel_norm, load_blacklist
from app.trips.diy import (
    best_fares_in_window,
    compare_offer,
    hotel_search_links,
    load_diy_settings,
)
from app.trips.places import DEPARTURE_IATA, IATA_COUNTRY
from app.trips.risk import assess, risk_penalty
from app.trips.store import load_risk_notes

CANDIDATE_MAX_AGE_HOURS = 72
CANDIDATE_LIMIT = 4000
MIN_HOTEL_PER_NIGHT = 250  # zł per room per night: below this a DIY idea is not realistic
DIY_SCORE_CAP = 72.0


class AnywhereRequest(BaseModel):
    budget: int = Field(..., ge=200, le=200_000, description="Budżet w zł")
    budget_basis: Literal["total", "per_person"] = "total"
    date_from: date
    date_to: date
    nights_min: int = Field(6, ge=1, le=30)
    nights_max: int = Field(10, ge=1, le=30)
    adults: int | None = Field(None, ge=1, le=9)
    children: int | None = Field(None, ge=0, le=9)
    airports: list[str] | None = None
    include_flights: bool = True
    meals: list[str] = Field(default_factory=list)
    min_stars: float | None = Field(None, ge=0, le=5)

    @model_validator(mode="after")
    def _order(self) -> AnywhereRequest:
        if self.date_to < self.date_from:
            self.date_from, self.date_to = self.date_to, self.date_from
        if self.nights_max < self.nights_min:
            self.nights_min, self.nights_max = self.nights_max, self.nights_min
        if (self.date_to - self.date_from).days > 180:
            self.date_to = self.date_from + timedelta(days=180)
        return self


@dataclass
class Option:
    kind: Literal["package", "flight_hotel"]
    score: float
    country: str
    title: str
    place: str
    total: int
    per_person: int
    reasons: list[str] = field(default_factory=list)
    watch_out: list[str] = field(default_factory=list)
    data: dict = field(default_factory=dict)
    risk: dict | None = None

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "score": round(self.score, 1),
            "country": self.country,
            "title": self.title,
            "place": self.place,
            "total": self.total,
            "per_person": self.per_person,
            "reasons": self.reasons,
            "watch_out": self.watch_out,
            "risk": self.risk,
            **self.data,
        }


def weather_fit(country: str, region: str | None, start: date, end: date, prefs: UserPreferences) -> tuple[float, int | None]:
    """0-100 and the approximate max temperature."""
    temps = [t for m in months_between(start, end) if (t := max_temp(country, region, m)) is not None]
    if not temps:
        return 50.0, None
    t = round(sum(temps) / len(temps))
    lo, hi = prefs.weather.air_min, prefs.weather.air_max
    off = (lo - t) if t < lo else (t - hi) if t > hi else 0
    return max(0.0, 100.0 - 12.0 * off), t


def _persons(req: AnywhereRequest, prefs: UserPreferences) -> tuple[int, int]:
    adults = req.adults if req.adults is not None else prefs.adults
    children = req.children if req.children is not None else prefs.children
    return adults, children


def _fmt(n: float) -> str:
    return f"{round(n):,}".replace(",", " ") + " zł"


async def package_candidates(
    session: AsyncSession,
    *,
    date_from: date,
    date_to: date,
    nights_min: int,
    nights_max: int,
    max_pp: float | None,
    airports: list[str],
    meals: list[str] | None = None,
    min_stars: float | None = None,
    countries: list[str] | None = None,
    max_age_hours: int = CANDIDATE_MAX_AGE_HOURS,
    now: datetime | None = None,
    adults: int | None = None,
    children: int | None = None,
    extra_conditions: list | None = None,
) -> list[Offer]:
    now = now or datetime.now(UTC)
    bl = await load_blacklist(session)
    q = select(Offer).where(
        Offer.is_available.is_(True),
        Offer.departure_date.between(max(date_from, now.date() + timedelta(days=1)), date_to),
        Offer.duration_nights.between(nights_min, nights_max),
        Offer.last_seen_at >= now - timedelta(hours=max_age_hours),
        *bl.conditions(),
    )
    if max_pp is not None:
        q = q.where(Offer.price_per_person <= max_pp)
    if airports:
        raw = (await session.execute(select(Offer.departure_city).distinct())).scalars().all()
        names = expand_airports(airports, raw)
        q = q.where(Offer.departure_city.in_(names or ["__none__"]))
    if meals:
        q = q.where(Offer.meal_type.in_(meals))
    if min_stars:
        q = q.where(Offer.hotel_stars >= min_stars)
    if countries:
        q = q.where(Offer.country.in_(countries))
    if adults is not None:
        q = q.where(Offer.adults == adults, Offer.children == (children or 0))
    if extra_conditions:
        q = q.where(*extra_conditions)
    q = q.order_by(Offer.deal_score.desc().nulls_last(), Offer.price_per_person).limit(CANDIDATE_LIMIT)
    rows = (await session.execute(q)).scalars().all()
    # same sanity gate as /api/deals/for-me: no suspicious drops, stale or inconsistent prices
    now = datetime.now(UTC)
    return [o for o in rows if validate_offer(o, now=now).ok]


def _package_option(o: Offer, *, persons: int, budget_total: float, prefs: UserPreferences, risk_notes, party_differs: bool) -> Option:
    total = float(o.price_per_person) * persons
    deal = o.deal_score if o.deal_score is not None else 45
    rating = float(o.hotel_rating) * 10 if o.hotel_rating is not None else 50
    wfit, temp = weather_fit(o.country, o.region, o.departure_date, o.return_date, prefs)
    headroom = min(100.0, max(0.0, 50 + 100 * (1 - total / budget_total)))
    risk = assess(o.country, o.region, o.departure_date, o.return_date, notes=risk_notes, tolerance=prefs.weather.heat_tolerance)
    score = 0.45 * deal + 0.25 * rating + 0.15 * wfit + 0.15 * headroom - risk_penalty(risk)

    reasons: list[str] = []
    details = o.deal_details or {}
    if o.deal_score is not None and o.deal_score >= 62:
        pct = details.get("discount_pct") or details.get("value_pct")
        reasons.append(
            f"Okazja: Deal Score {o.deal_score}/100"
            + (f", ok. {round(float(pct))}% taniej niż podobne oferty" if isinstance(pct, (int, float)) and pct > 0 else "")
        )
    if o.hotel_rating is not None and float(o.hotel_rating) >= 8:
        reasons.append(f"Bardzo dobre opinie gości: {float(o.hotel_rating):.1f}/10")
    if temp is not None and wfit >= 88:
        reasons.append(f"Pogoda pod Ciebie: średnio ok. {temp}°C w dzień")
    left = budget_total - total
    if left > 0:
        reasons.append(f"Zostaje {_fmt(left)} z budżetu ({_fmt(total)} za {persons} os.)")
    reasons.append(
        f"{MEAL_LABELS_PL.get(o.meal_type, o.meal_type).capitalize()}, {o.duration_nights} nocy, wylot: {canonical_airport(o.departure_city)}"
    )

    watch: list[str] = [i["title"] for i in risk["items"] if i["severity"] >= 2]
    if o.deal_score is None:
        watch.append("Za mało podobnych ofert, by ocenić, czy to okazja")
    if party_differs:
        watch.append(f"Cena policzona z ceny za osobę dla {o.adults}+{o.children}; dla Twojego składu sprawdź u biura")
    if temp is not None and wfit < 60:
        watch.append(f"Temperatura poza Twoim zakresem (ok. {temp}°C)")
    place_name = ", ".join(x for x in (o.region, o.city) if x) or o.country
    return Option(
        kind="package",
        score=score,
        country=o.country,
        title=o.hotel_name,
        place=place_name,
        total=round(total),
        per_person=round(float(o.price_per_person)),
        reasons=reasons[:4],
        watch_out=watch[:4],
        risk=risk,
        data={
            "offer_id": str(o.id),
            "provider": o.provider,
            "hotel_name": o.hotel_name,
            "hotel_stars": float(o.hotel_stars) if o.hotel_stars is not None else None,
            "hotel_rating": float(o.hotel_rating) if o.hotel_rating is not None else None,
            "departure_date": o.departure_date.isoformat(),
            "return_date": o.return_date.isoformat(),
            "nights": o.duration_nights,
            "departure_city": canonical_airport(o.departure_city),
            "meal_type": o.meal_type,
            "deal_score": o.deal_score,
            "image_url": o.image_url,
            "offer_url": o.offer_url,
            "approx_max_temp_c": temp,
            "last_seen_at": o.last_seen_at.isoformat() if o.last_seen_at else None,
        },
    )


def _diy_option(fare, *, persons: int, adults: int, children: int, budget_total: float, prefs: UserPreferences, risk_notes, cfg) -> Option | None:
    nights = (fare.return_date - fare.depart_date).days if fare.return_date else 0
    if nights < 1:
        return None
    p = place(fare.destination)
    country = (p.country or IATA_COUNTRY.get(fare.destination, "")).strip()
    if not country:
        return None
    country = country[0].upper() + country[1:]
    flight_total = fare.price * persons
    # same assumptions as diy.break_even: luggage, transfer and (optional) food allowance
    extras = (cfg.transfer_pp + cfg.luggage_pp) * persons + cfg.meals_pp_day * persons * nights
    left = budget_total - flight_total - extras
    per_night = left / nights
    if per_night < MIN_HOTEL_PER_NIGHT:
        return None
    wfit, temp = weather_fit(country, None, fare.depart_date, fare.return_date, prefs)
    risk = assess(country, None, fare.depart_date, fare.return_date, notes=risk_notes, tolerance=prefs.weather.heat_tolerance)
    score = min(DIY_SCORE_CAP, 40 + min(25.0, per_night / 30) + 0.15 * wfit - risk_penalty(risk))
    name = p.name if p.name != fare.destination else fare.destination
    reasons = [
        f"Lot w obie strony od {_fmt(fare.price)}/os. ({place(fare.origin).name} → {name})",
        f"Na nocleg zostaje ok. {_fmt(per_night)} za noc (po bagażu, transferze"
        + (" i jedzeniu" if cfg.meals_pp_day else "") + ")",
    ]
    if temp is not None and wfit >= 88:
        reasons.append(f"Pogoda pod Ciebie: średnio ok. {temp}°C w dzień")
    watch = [
        "Hotel trzeba znaleźć samemu: aplikacja nie zna cen hoteli",
        "Bez ochrony z pakietu (organizator nie odpowiada za lot i hotel razem)",
    ]
    if fare.transfers:
        watch.append("Najtańszy lot ma przesiadkę")
    watch += [i["title"] for i in risk["items"] if i["severity"] >= 2]
    links = hotel_search_links(name, country, fare.depart_date, fare.return_date, adults, children)
    return Option(
        kind="flight_hotel",
        score=score,
        country=country,
        title=f"Lot + hotel: {name}",
        place=name,
        total=round(flight_total + extras),
        per_person=round(fare.price),
        reasons=reasons,
        watch_out=watch[:4],
        risk=risk,
        data={
            "fare": fare.as_dict(),
            "nights": nights,
            "departure_date": fare.depart_date.isoformat(),
            "return_date": fare.return_date.isoformat() if fare.return_date else None,
            "hotel_budget_total": round(left),
            "hotel_budget_per_night": round(per_night),
            "hotel_links": links,
            "approx_max_temp_c": temp,
            "total_note": "Lot + bagaż + transfer" + (" + jedzenie" if cfg.meals_pp_day else "") + ". Hotel nie jest wliczony.",
        },
    )


def pick_diverse(options: list[Option], n: int = 3) -> list[Option]:
    ordered = sorted(options, key=lambda o: -o.score)
    picked: list[Option] = []
    seen_countries: set[str] = set()
    seen_titles: set[str] = set()
    for o in ordered:
        if len(picked) >= n:
            break
        if fold(o.country) in seen_countries or hotel_norm(o.title) in seen_titles:
            continue
        picked.append(o)
        seen_countries.add(fold(o.country))
        seen_titles.add(hotel_norm(o.title))
    for o in ordered:  # not enough countries: fill with other hotels
        if len(picked) >= n:
            break
        if o not in picked and hotel_norm(o.title) not in seen_titles:
            picked.append(o)
            seen_titles.add(hotel_norm(o.title))
    return picked


async def go_anywhere(session: AsyncSession, req: AnywhereRequest, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    prefs = await load_preferences(session)
    risk_notes = await load_risk_notes(session)
    cfg = await load_diy_settings(session)
    adults, children = _persons(req, prefs)
    persons = adults + children
    budget_total = float(req.budget * persons if req.budget_basis == "per_person" else req.budget)
    airports = req.airports if req.airports is not None else prefs.home_airports

    offers = await package_candidates(
        session,
        date_from=req.date_from,
        date_to=req.date_to,
        nights_min=req.nights_min,
        nights_max=req.nights_max,
        max_pp=budget_total / persons,
        airports=airports,
        meals=req.meals,
        min_stars=req.min_stars,
        now=now,
    )
    # one option per hotel (its best-scoring variant)
    by_hotel: dict[tuple[str, str], Option] = {}
    for o in offers:
        opt = _package_option(
            o, persons=persons, budget_total=budget_total, prefs=prefs, risk_notes=risk_notes,
            party_differs=(o.adults, o.children) != (adults, children),
        )
        k = (hotel_norm(o.hotel_name), o.country)
        if k not in by_hotel or opt.score > by_hotel[k].score:
            by_hotel[k] = opt
    options = list(by_hotel.values())

    flight_note = None
    if req.include_flights:
        origins = sorted({DEPARTURE_IATA[canonical_airport(a)] for a in airports if canonical_airport(a) in DEPARTURE_IATA})
        if not origins:
            origins = ["WAW", "KTW", "KRK"]
            flight_note = "Nie masz zapisanych lotnisk, więc loty sprawdziłem z Warszawy, Katowic i Krakowa."
        fares = await best_fares_in_window(
            session, origins, req.date_from, req.date_to, req.nights_min, req.nights_max,
            max_age_days=cfg.fare_max_age_days,
        )
        bl = await load_blacklist(session)
        for f in fares:
            opt = _diy_option(f, persons=persons, adults=adults, children=children, budget_total=budget_total, prefs=prefs, risk_notes=risk_notes, cfg=cfg)
            if opt and opt.country not in bl.countries:
                options.append(opt)

    top = pick_diverse(options, 3)
    more = pick_diverse([o for o in options if o not in top], 3)
    # always show the best flight + hotel idea, so the two ways can be compared
    diy_ideas = sorted((o for o in options if o.kind == "flight_hotel"), key=lambda o: -o.score)
    if diy_ideas and not any(o.kind == "flight_hotel" for o in top + more):
        more = [*more[:2], diy_ideas[0]]

    # package vs DIY comparison for the packages in the top 3 (stored fares only, no API calls)
    for o in top:
        if o.kind == "package":
            offer = await session.get(Offer, uuid.UUID(o.data["offer_id"]))
            if offer:
                o.data["diy"] = await compare_offer(session, offer, live=False, cfg=cfg)

    countries = sorted({o.country for o in options})
    summary = (
        f"Przejrzałem {len(offers)} ofert z {len(by_hotel)} hoteli"
        + (f" i loty do {sum(1 for o in options if o.kind == 'flight_hotel')} miejsc" if req.include_flights else "")
        + f" w {len(countries)} krajach. Oto 3 najlepsze wyjazdy dla {persons} os. za maks. {_fmt(budget_total)}."
        if top
        else "Nic nie pasuje do tego budżetu i terminu. Spróbuj szerszych dat, innej długości albo wyższego budżetu."
    )
    return {
        "request": req.model_dump(mode="json"),
        "persons": persons,
        "budget_total": round(budget_total),
        "summary": summary,
        "options": [o.as_dict() for o in top],
        "more": [o.as_dict() for o in more],
        "candidates": {"packages": len(offers), "hotels": len(by_hotel), "options": len(options)},
        "notes": [n for n in [flight_note, "Ranking: Deal Score, opinie gości, pogoda pod Ciebie, zapas budżetu i ryzyka sezonowe. Wszystkie liczby z prawdziwych danych."] if n],
        "generated_at": now.isoformat(),
    }
