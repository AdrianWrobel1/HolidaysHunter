"""Profile-side features: blacklist, hotel page (all variants), watched hotels,
cheapest date x airport calendar and offers that are bookable again."""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import OfferResponse
from app.core.airports import canonical_airport, expand_airports
from app.database.session import get_session
from app.models.offer import Offer
from app.services.personal_service import (
    Blacklist,
    HotelRef,
    WatchedHotel,
    hotel_condition,
    hotel_norm,
    load_blacklist,
    lock_blacklist,
    load_reappeared,
    load_watched_hotels,
    save_blacklist,
    save_watched_hotels,
)

router = APIRouter(prefix="/api", tags=["personal"])

CALENDAR_MAX_ROWS = 40_000
HOTEL_MAX_OFFERS = 600


def _as_list(v: list[str] | str | None) -> list[str]:
    if v is None:
        return []
    items = [v] if isinstance(v, str) else v
    return [x.strip() for x in items if x and x.strip()]


# --- blacklist ------------------------------------------------------------------------------


@router.get("/settings/blacklist", response_model=Blacklist)
async def get_blacklist(session: AsyncSession = Depends(get_session)):
    return await load_blacklist(session)


@router.put("/settings/blacklist", response_model=Blacklist)
async def put_blacklist(body: Blacklist, session: AsyncSession = Depends(get_session)):
    saved = await save_blacklist(session, body)
    await session.commit()
    return saved


class BlacklistAdd(BaseModel):
    kind: str  # country | region | hotel | provider | offer
    value: str
    country: str | None = None  # for kind=hotel


@router.post("/settings/blacklist/add", response_model=Blacklist)
async def add_to_blacklist(body: BlacklistAdd, session: AsyncSession = Depends(get_session)):
    """One-tap "Ukryj" from an offer card. Row-locked, so two quick taps both stick."""
    bl = await lock_blacklist(session)
    v = body.value.strip()
    if not v:
        raise HTTPException(422, "Pusta wartość")
    if body.kind == "country":
        bl.countries.append(v)
    elif body.kind == "region":
        bl.regions.append(v)
    elif body.kind == "provider":
        bl.providers.append(v)
    elif body.kind == "offer":
        bl.offer_ids.append(v)
    elif body.kind == "hotel":
        if not body.country:
            raise HTTPException(422, "Hotel wymaga kraju")
        bl.hotels.append(HotelRef(name=v, country=body.country))
    else:
        raise HTTPException(422, "Nieznany rodzaj")
    saved = await save_blacklist(session, Blacklist.model_validate(bl.model_dump()))
    await session.commit()
    return saved


# --- back in stock --------------------------------------------------------------------------


@router.get("/offers-back")
async def offers_back_in_stock(session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    """offer id -> when it became bookable again (last 14 days). Cards show "Wróciła"."""
    return await load_reappeared(session)


# --- hotel page -----------------------------------------------------------------------------


class CalendarCell(BaseModel):
    date: date
    airport: str
    min_pp: float
    offer_id: str
    hotel_name: str | None = None
    nights: int | None = None
    count: int


class HotelSummary(BaseModel):
    name: str
    country: str
    region: str | None
    city: str | None
    stars: float | None
    rating: float | None
    image_url: str | None
    providers: list[str]
    airports: list[str]
    nights: list[int]
    meals: list[str]
    available: int
    unavailable: int
    min_pp: float | None
    median_pp: float | None
    watched: bool
    blacklisted: bool
    back_in_stock: int


class HotelResponse(BaseModel):
    hotel: HotelSummary
    offers: list[OfferResponse]
    offers_truncated: bool = False
    calendar: list[CalendarCell]
    back_ids: list[str]


@router.get("/hotels", response_model=HotelResponse)
async def hotel_page(
    name: str = Query(..., min_length=1),
    country: str = Query(..., min_length=1),
    adults: int | None = Query(None, ge=1),
    children: int | None = Query(None, ge=0),
    session: AsyncSession = Depends(get_session),
):
    """Everything we have for one hotel across agencies: dates, nights, airports, boards.

    Summary and calendar use every matching row (light columns); only the variants list is capped."""
    base = [hotel_condition(name, country), Offer.departure_date >= datetime.now(UTC).date()]
    if adults is not None:
        base.append(Offer.adults == adults)
    if children is not None:
        base.append(Offer.children == children)
    light = (
        await session.execute(
            select(
                Offer.id, Offer.is_available, Offer.price_per_person, Offer.departure_date, Offer.departure_city,
                Offer.duration_nights, Offer.meal_type, Offer.provider, Offer.hotel_name,
            ).where(*base)
        )
    ).all()
    if not light:
        raise HTTPException(404, "Nie mamy ofert tego hotelu")
    avail_rows = [r for r in light if r.is_available]
    rows = (
        await session.execute(
            select(Offer)
            .where(*base, Offer.is_available.is_(True))
            .order_by(Offer.departure_date, Offer.price_per_person)
            .limit(HOTEL_MAX_OFFERS)
        )
    ).scalars().all()
    ref = rows[0] if rows else (
        await session.execute(select(Offer).where(*base).order_by(Offer.last_seen_at.desc()).limit(1))
    ).scalar_one()
    prices = [float(r.price_per_person) for r in avail_rows]
    watched = await load_watched_hotels(session)
    bl = await load_blacklist(session)
    back = await load_reappeared(session)
    back_ids = [str(r.id) for r in avail_rows if str(r.id) in back]

    return HotelResponse(
        hotel=HotelSummary(
            name=ref.hotel_name,
            country=ref.country,
            region=ref.region,
            city=ref.city,
            stars=float(ref.hotel_stars) if ref.hotel_stars is not None else None,
            rating=float(ref.hotel_rating) if ref.hotel_rating is not None else None,
            image_url=next((o.image_url for o in rows if o.image_url), ref.image_url),
            providers=sorted({r.provider for r in light}),
            airports=sorted({canonical_airport(r.departure_city) for r in avail_rows}),
            nights=sorted({r.duration_nights for r in avail_rows}),
            meals=sorted({r.meal_type for r in avail_rows}),
            available=len(avail_rows),
            unavailable=len(light) - len(avail_rows),
            min_pp=min(prices) if prices else None,
            median_pp=round(statistics.median(prices)) if prices else None,
            watched=any(h.key == (hotel_norm(name), country) for h in watched.hotels),
            blacklisted=(hotel_norm(name), country) in {h.key for h in bl.hotels},
            back_in_stock=len(back_ids),
        ),
        offers=[OfferResponse.model_validate(o) for o in rows],
        offers_truncated=len(avail_rows) > len(rows),
        calendar=_calendar_cells(
            (r.departure_date, r.departure_city, float(r.price_per_person), str(r.id), r.hotel_name, r.duration_nights)
            for r in avail_rows
        ),
        back_ids=back_ids,
    )


def _calendar_cells(rows) -> list[CalendarCell]:
    best: dict[tuple[date, str], list] = {}
    counts: dict[tuple[date, str], int] = defaultdict(int)
    for dep, city, price, oid, hotel, nights in rows:
        key = (dep, canonical_airport(city))
        counts[key] += 1
        if key not in best or price < best[key][0]:
            best[key] = [price, oid, hotel, nights]
    return [
        CalendarCell(date=d, airport=a, min_pp=round(v[0]), offer_id=v[1], hotel_name=v[2], nights=v[3], count=counts[(d, a)])
        for (d, a), v in sorted(best.items())
    ]


# --- watched hotels -------------------------------------------------------------------------


class WatchedHotelStatus(BaseModel):
    name: str
    country: str
    added_at: datetime
    target_pp: int | None
    available: int
    cheapest: OfferResponse | None
    below_target: bool
    back_in_stock: bool
    back_at: datetime | None
    sold_out: bool


class WatchHotelBody(BaseModel):
    name: str
    country: str
    target_pp: int | None = None


@router.get("/hotels/watched", response_model=list[WatchedHotelStatus])
async def watched_hotels(session: AsyncSession = Depends(get_session)):
    """Watched hotels with the cheapest bookable offer now; notices when a sold-out hotel is back."""
    data = await load_watched_hotels(session)
    back = await load_reappeared(session)
    out: list[WatchedHotelStatus] = []
    changed = False
    now = datetime.now(UTC)
    for h in data.hotels:
        offers = (
            await session.execute(
                select(Offer)
                .where(
                    hotel_condition(h.name, h.country),
                    Offer.is_available.is_(True),
                    Offer.departure_date >= now.date(),
                )
                .order_by(Offer.price_per_person)
                .limit(200)
            )
        ).scalars().all()
        n = len(offers)
        if h.last_available == 0 and n > 0:
            h.back_at = now
        if any(str(o.id) in back for o in offers) and h.back_at is None:
            h.back_at = now
        if h.last_available != n:
            h.last_available = n
            changed = True
        cheapest = offers[0] if offers else None
        recent_back = bool(h.back_at and (now - h.back_at).days < 7 and n > 0)
        out.append(
            WatchedHotelStatus(
                name=h.name,
                country=h.country,
                added_at=h.added_at,
                target_pp=h.target_pp,
                available=n,
                cheapest=OfferResponse.model_validate(cheapest) if cheapest else None,
                below_target=bool(cheapest and h.target_pp and float(cheapest.price_per_person) <= h.target_pp),
                back_in_stock=recent_back,
                back_at=h.back_at,
                sold_out=n == 0,
            )
        )
    if changed:
        await save_watched_hotels(session, data)
        await session.commit()
    return out


@router.post("/hotels/watched", response_model=list[WatchedHotelStatus], status_code=201)
async def watch_hotel(body: WatchHotelBody, session: AsyncSession = Depends(get_session)):
    data = await load_watched_hotels(session)
    key = (hotel_norm(body.name), body.country)
    existing = next((h for h in data.hotels if h.key == key), None)
    if existing:
        existing.target_pp = body.target_pp
    else:
        n = (
            await session.execute(
                select(func.count(Offer.id)).where(hotel_condition(body.name, body.country), Offer.is_available.is_(True))
            )
        ).scalar_one()
        data.hotels.append(WatchedHotel(name=body.name.strip(), country=body.country, target_pp=body.target_pp, last_available=n))
    await save_watched_hotels(session, data)
    await session.commit()
    return await watched_hotels(session)


@router.delete("/hotels/watched", status_code=204)
async def unwatch_hotel(name: str, country: str, session: AsyncSession = Depends(get_session)):
    data = await load_watched_hotels(session)
    key = (hotel_norm(name), country)
    data.hotels = [h for h in data.hotels if h.key != key]
    await save_watched_hotels(session, data)
    await session.commit()


# --- cheapest date x airport calendar -------------------------------------------------------


class CalendarResponse(BaseModel):
    airports: list[str]
    dates: list[date]
    cells: list[CalendarCell]
    offers_considered: int
    truncated: bool


@router.get("/calendar", response_model=CalendarResponse)
async def cheapest_calendar(
    country: list[str] | str | None = Query(None),
    region: list[str] | str | None = Query(None),
    departure_city: list[str] | str | None = Query(None),
    meal_type: list[str] | str | None = Query(None),
    date_from: date | None = None,
    date_to: date | None = None,
    nights_min: int | None = Query(None, ge=1),
    nights_max: int | None = Query(None, ge=1),
    stars_min: float | None = Query(None, ge=0, le=5),
    rating_min: float | None = Query(None, ge=0, le=10),
    adults: int | None = Query(None, ge=1),
    children: int | None = Query(None, ge=0),
    price_max: Decimal | None = Query(None, ge=0),
    session: AsyncSession = Depends(get_session),
):
    """Cheapest price per person for every departure date x airport (any hotel matching the filters)."""
    today = datetime.now(UTC).date()
    stmt = select(
        Offer.departure_date, Offer.departure_city, Offer.price_per_person, Offer.id, Offer.hotel_name, Offer.duration_nights
    ).where(Offer.is_available.is_(True), Offer.departure_date >= max(date_from or today, today))
    if countries := _as_list(country):
        stmt = stmt.where(Offer.country.in_(countries))
    if regions := _as_list(region):
        stmt = stmt.where(Offer.region.in_(regions))
    if cities := _as_list(departure_city):
        raw = (await session.execute(select(Offer.departure_city).distinct())).scalars().all()
        stmt = stmt.where(Offer.departure_city.in_(expand_airports(cities, raw) or cities))
    if meals := _as_list(meal_type):
        stmt = stmt.where(Offer.meal_type.in_(meals))
    if date_to:
        stmt = stmt.where(Offer.departure_date <= date_to)
    if nights_min:
        stmt = stmt.where(Offer.duration_nights >= nights_min)
    if nights_max:
        stmt = stmt.where(Offer.duration_nights <= nights_max)
    if stars_min:
        stmt = stmt.where(Offer.hotel_stars >= stars_min)
    if rating_min:
        stmt = stmt.where(Offer.hotel_rating >= rating_min)
    if adults is not None:
        stmt = stmt.where(Offer.adults == adults)
    if children is not None:
        stmt = stmt.where(Offer.children == children)
    if price_max is not None:
        stmt = stmt.where(Offer.price_per_person <= price_max)
    stmt = stmt.where(*(await load_blacklist(session)).conditions())
    rows = (
        await session.execute(stmt.order_by(Offer.departure_date).limit(CALENDAR_MAX_ROWS + 1))
    ).all()
    truncated = len(rows) > CALENDAR_MAX_ROWS
    rows = rows[:CALENDAR_MAX_ROWS]
    cells = _calendar_cells((r[0], r[1], float(r[2]), str(r[3]), r[4], r[5]) for r in rows)
    return CalendarResponse(
        airports=sorted({c.airport for c in cells}),
        dates=sorted({c.date for c in cells}),
        cells=cells,
        offers_considered=len(rows),
        truncated=truncated,
    )
