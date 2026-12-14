"""Deal map API ("Mapa okazji"): destinations coloured by price and deal score."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.airports import canonical_airport
from app.core.party import party_from_preferences
from app.database.session import get_session
from app.map.flights import flight_points
from app.map.service import MapFilters, build_map, region_detail
from app.services.app_settings_service import load_preferences
from app.trips.places import DEPARTURE_IATA

router = APIRouter(prefix="/api/map", tags=["map"])


def _split(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


async def _filters(
    session: AsyncSession,
    *,
    date_from: date | None,
    date_to: date | None,
    nights_min: int | None,
    nights_max: int | None,
    budget_pp: int | None,
    budget_total: int | None,
    party: str,
    adults: int | None,
    children: int | None,
    airports: str | None,
    meals: str | None,
    stars_min: float | None,
    rating_min: float | None,
    providers: str | None,
    fresh_hours: int,
):
    """Filters + the party whose prices are shown. party=mine: the profile's travellers
    (children's exact ages); party=custom: the adults/children given here."""
    prefs = await load_preferences(session)
    who = None
    if party == "mine":
        who = party_from_preferences(prefs)
        adults, children = prefs.adults, prefs.children
    try:
        f = MapFilters(
            date_from=date_from,
            date_to=date_to,
            nights_min=nights_min,
            nights_max=nights_max,
            budget_pp=budget_pp,
            budget_total=budget_total,
            adults=adults,
            children=children,
            airports=_split(airports),
            meals=_split(meals),
            stars_min=stars_min,
            rating_min=rating_min,
            providers=_split(providers),
            fresh_hours=fresh_hours,
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    return f, who, prefs


def _common(
    date_from: date | None = None,
    date_to: date | None = None,
    nights_min: int | None = Query(None, ge=1, le=30),
    nights_max: int | None = Query(None, ge=1, le=30),
    budget_pp: int | None = Query(None, ge=0),
    budget_total: int | None = Query(None, ge=0),
    party: str = Query("mine", pattern="^(mine|custom|any)$"),
    adults: int | None = Query(None, ge=1, le=9),
    children: int | None = Query(None, ge=0, le=9),
    airports: str | None = Query(None, description="Lotniska wylotu, po przecinku"),
    meals: str | None = Query(None, description="Wyżywienie, po przecinku"),
    stars_min: float | None = Query(None, ge=0, le=5),
    rating_min: float | None = Query(None, ge=0, le=10),
    providers: str | None = Query(None),
    fresh_hours: int = Query(72, ge=1, le=24 * 30),
) -> dict:
    return dict(
        date_from=date_from,
        date_to=date_to,
        nights_min=nights_min,
        nights_max=nights_max,
        budget_pp=budget_pp,
        budget_total=budget_total,
        party=party,
        adults=None if party == "any" else adults,
        children=None if party == "any" else children,
        airports=airports,
        meals=meals,
        stars_min=stars_min,
        rating_min=rating_min,
        providers=providers,
        fresh_hours=fresh_hours,
    )


@router.get("/destinations")
async def destinations(
    params: dict = Depends(_common),
    session: AsyncSession = Depends(get_session),
):
    """Countries and resort areas with offers matching the filters: cheapest/median price
    per person, best Deal Score, number of deals, the cheapest and the best offer."""
    f, who, prefs = await _filters(session, **params)
    data = await build_map(session, f, who)
    data["party"] = {
        "adults": f.adults,
        "children": f.children,
        "label": who.label() if who else None,
    }
    data["home_airports"] = prefs.home_airports
    return data


@router.get("/region")
async def region(
    country: str = Query(..., min_length=1),
    regions: str = Query(
        "", description="Nazwy regionu z mapy (names), po przecinku; pusty = bez regionu"
    ),
    limit: int = Query(40, ge=1, le=100),
    params: dict = Depends(_common),
    session: AsyncSession = Depends(get_session),
):
    """One map destination: hotels (best offer each), cheapest price per month, per airport."""
    f, who, _ = await _filters(session, **params)
    names = [n.strip() for n in regions.split("|")] if regions else [""]
    return await region_detail(session, f, country, names, who, limit=limit)


@router.get("/flights")
async def flights(
    origins: str | None = Query(None, description="Lotniska (nazwy lub kody IATA), po przecinku"),
    date_from: date | None = None,
    date_to: date | None = None,
    nights_min: int | None = Query(None, ge=1, le=30),
    nights_max: int | None = Query(None, ge=1, le=30),
    max_price: float | None = Query(None, gt=0),
    session: AsyncSession = Depends(get_session),
):
    """Cheapest stored return fare per destination city, with coordinates (1 adult)."""
    # "all" = every Polish airport (the map's "Wszystkie"), empty = the profile's airports
    if (origins or "").strip().lower() == "all":
        wanted = list(dict.fromkeys(DEPARTURE_IATA.values()))
    else:
        wanted = _split(origins) or (await load_preferences(session)).home_airports
    codes = []
    for name in wanted:
        code = (
            name.upper()
            if len(name) == 3 and name.isalpha()
            else DEPARTURE_IATA.get(canonical_airport(name))
        )
        if code and code not in codes:
            codes.append(code)
    codes = codes or ["WAW"]
    data = await flight_points(
        session, codes, date_from, date_to, nights_min, nights_max, max_price
    )
    data["origins"] = codes
    return data
