"""Flight + hotel vs package.

No free, legal source of hotel prices exists (Hotellook closed, Booking can't be scraped),
so this never invents a hotel price. It answers the question the other way round:
"the package costs X; the flight alone costs Y (real Aviasales fare); so building the trip
yourself pays off only if you find this hotel for less than Z per night". Z is exact
arithmetic on real prices plus assumptions that are shown and editable (DiySettings).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.flights.client import (
    FlightsApiError,
    FlightsNotConfigured,
    TravelpayoutsClient,
    booking_url,
)
from app.models.flight import FlightFare
from app.models.offer import Offer
from app.planner.schemas import MEAL_LABELS_PL
from app.trips.places import departure_iata, destination_iata
from app.trips.store import DIY_SETTINGS_KEY, DiySettings, load_json

logger = logging.getLogger(__name__)


async def load_diy_settings(session: AsyncSession) -> DiySettings:
    raw = await load_json(session, DIY_SETTINGS_KEY)
    return DiySettings.model_validate(raw) if raw else DiySettings()


@dataclass
class FoundFare:
    origin: str
    destination: str
    depart_date: date
    return_date: date | None
    price: float  # one adult, PLN, round trip
    transfers: int
    airline: str | None
    found_on: date | None
    observed_at: datetime
    booking_url: str | None
    exact_dates: bool

    def as_dict(self) -> dict:
        return {
            "origin": self.origin,
            "destination": self.destination,
            "depart_date": self.depart_date.isoformat(),
            "return_date": self.return_date.isoformat() if self.return_date else None,
            "price_pp": round(self.price),
            "transfers": self.transfers,
            "airline": self.airline,
            "found_on": self.found_on.isoformat() if self.found_on else None,
            "observed_at": self.observed_at.isoformat(),
            "booking_url": self.booking_url,
            "exact_dates": self.exact_dates,
        }


def _row_fare(r: FlightFare, exact: bool) -> FoundFare:
    return FoundFare(
        origin=r.origin,
        destination=r.destination,
        depart_date=r.depart_date,
        return_date=r.return_date,
        price=float(r.price),
        transfers=r.transfers or 0,
        airline=r.airline,
        found_on=r.found_on,
        observed_at=r.observed_at,
        booking_url=booking_url(r.link, None) if r.link else None,
        exact_dates=exact,
    )


async def find_round_trip(
    session: AsyncSession,
    origin: str,
    destinations: list[str],
    depart: date,
    nights: int,
    *,
    max_age_days: int = 7,
    flex_days: int = 1,
) -> FoundFare | None:
    """Cheapest stored round trip for these dates (exact first, then ±flex_days)."""
    if not destinations:
        return None
    since = datetime.now(UTC) - timedelta(days=max_age_days)
    exact = (
        await session.execute(
            select(FlightFare)
            .where(
                FlightFare.origin == origin,
                FlightFare.destination.in_(destinations),
                FlightFare.depart_date == depart,
                FlightFare.trip_days == nights,
                FlightFare.observed_at >= since,
            )
            .order_by(FlightFare.price)
            .limit(1)
        )
    ).scalar_one_or_none()
    if exact is not None:
        return _row_fare(exact, True)
    rows = (
        (
            await session.execute(
                select(FlightFare)
                .where(
                    FlightFare.origin == origin,
                    FlightFare.destination.in_(destinations),
                    FlightFare.depart_date.between(depart - timedelta(days=flex_days), depart + timedelta(days=flex_days)),
                    FlightFare.trip_days.between(max(1, nights - flex_days), nights + flex_days),
                    FlightFare.observed_at >= since,
                )
                .order_by(FlightFare.price)
                .limit(1)
            )
        )
        .scalars()
        .all()
    )
    return _row_fare(rows[0], False) if rows else None


async def fetch_round_trip_live(
    session: AsyncSession, origin: str, destinations: list[str], depart: date, nights: int
) -> FoundFare | None:
    """Ask Aviasales for exactly these dates (only when a token is set). Saves what it gets."""
    if not settings.flights_enabled:
        return None
    from app.flights.service import save_fares

    ret = depart + timedelta(days=nights)
    fares = []
    try:
        async with TravelpayoutsClient() as api:
            for dest in destinations[:3]:
                fares += await api.prices_for_dates(
                    origin,
                    destination=dest,
                    departure_at=depart.isoformat(),
                    return_at=ret.isoformat(),
                    one_way=False,
                    limit=10,
                )
    except (FlightsApiError, FlightsNotConfigured) as exc:
        logger.info("DIY: live fare lookup failed: %s", exc)
        return None
    if not fares:
        return None
    await save_fares(session, fares, "search")
    await session.commit()
    best = min(fares, key=lambda f: f.price)
    return FoundFare(
        origin=best.origin,
        destination=best.destination,
        depart_date=best.depart_date,
        return_date=best.return_date,
        price=float(best.price),
        transfers=best.transfers,
        airline=best.airline,
        found_on=best.found_on,
        observed_at=datetime.now(UTC),
        booking_url=booking_url(best.link, best),
        exact_dates=best.depart_date == depart and best.trip_days == nights,
    )


def hotel_search_links(hotel: str, place: str | None, checkin: date, checkout: date, adults: int, children: int) -> dict:
    """Plain search links (no scraping): the user checks the hotel price themselves."""
    q = " ".join(x for x in (hotel, place) if x)
    booking = "https://www.booking.com/searchresults.pl.html?" + urlencode(
        {
            "ss": q,
            "checkin": checkin.isoformat(),
            "checkout": checkout.isoformat(),
            "group_adults": adults,
            "group_children": children,
            "no_rooms": 1,
        }
    )
    google = "https://www.google.com/travel/search?" + urlencode(
        {"q": f"{q} {checkin.isoformat()} {checkout.isoformat()}"}
    )
    return {"booking": booking, "google_hotels": google}


def break_even(
    *,
    package_pp: float,
    persons: int,
    nights: int,
    flight_pp: float,
    cfg: DiySettings,
) -> dict:
    """Money left for the hotel if you buy the same flight yourself."""
    package_total = package_pp * persons
    flight_total = flight_pp * persons
    extras = (cfg.transfer_pp + cfg.luggage_pp) * persons + cfg.meals_pp_day * persons * nights
    hotel_budget = package_total - flight_total - extras
    per_night = hotel_budget / max(nights, 1)
    return {
        "package_total": round(package_total),
        "flight_total": round(flight_total),
        "extras_total": round(extras),
        "hotel_budget_total": round(hotel_budget),
        "hotel_budget_per_night": round(per_night),
        "flight_share_pct": round(100 * flight_total / package_total) if package_total else None,
    }


def verdict(be: dict, meal_type: str) -> tuple[str, str]:
    """(code, Polish sentence). Codes: package | diy_possible | diy_likely."""
    per_night = be["hotel_budget_per_night"]
    meal = MEAL_LABELS_PL.get(meal_type, "")
    if be["hotel_budget_total"] <= 0:
        return "package", "Pakiet wygrywa: sam lot z bagażem i transferem kosztuje tyle co cały pakiet."
    board = f" z wyżywieniem „{meal}”" if meal_type in ("all_inclusive", "full_board", "half_board") else ""
    if per_night < 200:
        return (
            "package",
            f"Pakiet prawie na pewno taniej: na nocleg{board} zostaje tylko {per_night} zł za noc za pokój.",
        )
    if per_night < 450 or meal_type == "all_inclusive":
        return (
            "diy_possible",
            f"Złożenie samemu opłaci się tylko, jeśli znajdziesz ten hotel{board} poniżej {per_night} zł za noc za pokój.",
        )
    return (
        "diy_likely",
        f"Warto sprawdzić samemu: przy tym locie na hotel{board} zostaje aż {per_night} zł za noc za pokój.",
    )


async def compare_offer(
    session: AsyncSession, offer: Offer, *, live: bool = True, cfg: DiySettings | None = None
) -> dict:
    cfg = cfg or await load_diy_settings(session)
    persons = max(1, (offer.adults or 2) + (offer.children or 0))
    nights = offer.duration_nights
    links = hotel_search_links(
        offer.hotel_name, offer.city or offer.region, offer.departure_date, offer.return_date,
        offer.adults or 2, offer.children or 0,
    )
    base = {
        "offer_id": str(offer.id),
        "persons": persons,
        "nights": nights,
        "package_pp": round(float(offer.price_per_person)),
        "assumptions": cfg.model_dump(),
        "hotel_links": links,
        "hotel_price_note": (
            "Ceny hoteli nie są pobierane automatycznie (brak darmowego, legalnego źródła). "
            "Sprawdź hotel w linkach i porównaj z kwotą poniżej."
        ),
    }
    origin = departure_iata(offer.departure_city)
    dests = destination_iata(offer.country, offer.region, offer.city)
    if not origin or not dests:
        return {**base, "status": "no_route", "message": "Nie znam kodu lotniska dla tego kierunku, więc nie porównam z lotem."}

    fare = await find_round_trip(
        session, origin, dests, offer.departure_date, nights, max_age_days=cfg.fare_max_age_days
    )
    if (fare is None or not fare.exact_dates) and live:
        live_fare = await fetch_round_trip_live(session, origin, dests, offer.departure_date, nights)
        if live_fare and (fare is None or live_fare.exact_dates or live_fare.price < fare.price):
            fare = live_fare
    if fare is None:
        msg = (
            "Brak ceny lotu na te dni w Aviasales."
            if settings.flights_enabled
            else "Loty są wyłączone (brak TRAVELPAYOUTS_TOKEN), więc nie porównam z lotem."
        )
        return {**base, "status": "no_fare", "route": {"origin": origin, "destinations": dests}, "message": msg}

    be = break_even(package_pp=float(offer.price_per_person), persons=persons, nights=nights, flight_pp=fare.price, cfg=cfg)
    code, text = verdict(be, offer.meal_type)
    notes = []
    if not fare.exact_dates:
        notes.append(
            f"Lot na najbliższe dostępne daty ({fare.depart_date:%d.%m}"
            + (f"–{fare.return_date:%d.%m}" if fare.return_date else "")
            + "), nie dokładnie te z pakietu."
        )
    if fare.transfers:
        notes.append("Najtańszy lot ma przesiadkę, a w pakiecie lot jest zwykle bezpośredni.")
    notes.append("Cena lotu z wyszukiwań Aviasales (do kilku dni wstecz), za 1 dorosłego; dzieci liczone jak dorośli.")
    return {
        **base,
        "status": "ok",
        "route": {"origin": origin, "destinations": dests},
        "fare": fare.as_dict(),
        **be,
        "verdict": code,
        "verdict_text": text,
        "notes": notes,
    }


async def best_fares_in_window(
    session: AsyncSession,
    origins: list[str],
    date_from: date,
    date_to: date,
    nights_min: int,
    nights_max: int,
    *,
    max_age_days: int = 7,
) -> list[FoundFare]:
    """Cheapest stored round trip per destination (for flight + hotel ideas)."""
    if not origins:
        return []
    since = datetime.now(UTC) - timedelta(days=max_age_days)
    rows = (
        (
            await session.execute(
                select(FlightFare)
                .where(
                    FlightFare.origin.in_(origins),
                    FlightFare.depart_date.between(date_from, date_to),
                    FlightFare.trip_days.between(nights_min, nights_max),
                    FlightFare.observed_at >= since,
                    FlightFare.price > Decimal(0),
                )
                .order_by(FlightFare.price)
                .limit(3000)
            )
        )
        .scalars()
        .all()
    )
    best: dict[str, FoundFare] = {}
    for r in rows:
        if r.destination not in best:
            best[r.destination] = _row_fare(r, True)
    return list(best.values())
