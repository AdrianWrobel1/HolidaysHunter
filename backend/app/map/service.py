"""Data for the deal map ("Mapa okazji").

One query reads the matching offers (light columns only), then everything is aggregated in
Python: per destination region (merged when two agencies spell one resort area differently but
it resolves to the same place) and per country. Every number comes from stored offers:
- price: cheapest and median price per person,
- deal: best Deal Score (50 = typical price for similar offers) and the biggest discount
  vs similar offers (deal_details.discount_pct, from the deal engine),
- position: app.enrichment.locations (curated resort areas, cached geocoding, country
  fallback). ``approx`` marks a destination placed at its country's main resort area.

Hotels have no coordinates, so the map never pretends to know where a hotel is: below the
region level the app lists hotels instead of placing pins.
"""

from __future__ import annotations

import logging
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.airports import canonical_airport, expand_airports
from app.core.party import Party, party_key_periods
from app.enrichment.locations import (
    COUNTRY_CODES,
    COUNTRY_FALLBACK,
    CURATED,
    Location,
    destination_key,
    fold,
    resolve_location,
)
from app.hotels.places import place_key
from app.models.enrichment import DestinationLocation
from app.models.hotel_place import HotelPlace
from app.models.offer import Offer
from app.services.personal_service import hotel_norm, load_blacklist

logger = logging.getLogger(__name__)

ROW_LIMIT = 80_000
GEOCODE_PER_REQUEST = 30  # new places looked up online per request; the rest wait for the next one
DEAL_GOOD = 70  # Deal Score from which an offer counts as a deal on the map
DISCOUNT_PCT = Offer.deal_details["discount_pct"].as_float()

# Countries sold as their own destination although they belong to a larger state.
EXTRA_CODES = {"wyspy kanaryjskie": "ES", "madera": "PT", "baleary": "ES", "zanzibar": "TZ"}


class MapFilters(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    nights_min: int | None = Field(None, ge=1, le=30)
    nights_max: int | None = Field(None, ge=1, le=30)
    budget_pp: int | None = Field(None, ge=0, description="Maks. cena za osobę")
    budget_total: int | None = Field(None, ge=0, description="Maks. cena za cały wyjazd")
    adults: int | None = Field(None, ge=1, le=9)
    children: int | None = Field(None, ge=0, le=9)
    airports: list[str] = Field(default_factory=list)
    meals: list[str] = Field(default_factory=list)
    stars_min: float | None = Field(None, ge=0, le=5)
    rating_min: float | None = Field(None, ge=0, le=10)
    providers: list[str] = Field(default_factory=list)
    fresh_hours: int = Field(72, ge=1, le=24 * 30)

    @model_validator(mode="after")
    def _order(self) -> MapFilters:
        if self.date_from and self.date_to and self.date_to < self.date_from:
            self.date_from, self.date_to = self.date_to, self.date_from
        if self.nights_min and self.nights_max and self.nights_max < self.nights_min:
            self.nights_min, self.nights_max = self.nights_max, self.nights_min
        return self


@dataclass
class Row:
    id: str
    country: str
    region: str | None
    city: str | None
    hotel_name: str
    hotel_stars: float | None
    hotel_rating: float | None
    price_pp: float
    price_total: float
    deal_score: int | None
    discount_pct: float | None
    departure_date: date
    nights: int
    meal_type: str
    provider: str
    departure_city: str
    image_url: str | None
    offer_url: str | None
    hotel_lat: float | None = None
    hotel_lon: float | None = None

    def brief(self) -> dict:
        return {
            "id": self.id,
            "hotel_name": self.hotel_name,
            "hotel_stars": self.hotel_stars,
            "hotel_rating": self.hotel_rating,
            "region": self.region,
            "city": self.city,
            "price_pp": round(self.price_pp),
            "price_total": round(self.price_total),
            "deal_score": self.deal_score,
            "discount_pct": round(self.discount_pct, 1) if self.discount_pct is not None else None,
            "departure_date": self.departure_date.isoformat(),
            "nights": self.nights,
            "meal_type": self.meal_type,
            "provider": self.provider,
            "departure_airport": canonical_airport(self.departure_city),
            "image_url": self.image_url,
        }


def _best_key(r: Row) -> tuple:
    """Best deal first; without a score the discount, then the lower price decides."""
    return (r.deal_score if r.deal_score is not None else -1, r.discount_pct or -999, -r.price_pp)


@dataclass
class Bucket:
    rows: list[Row] = field(default_factory=list)

    def summary(self) -> dict:
        prices = sorted(r.price_pp for r in self.rows)
        scores = [r.deal_score for r in self.rows if r.deal_score is not None]
        discounts = [r.discount_pct for r in self.rows if r.discount_pct is not None]
        cheapest = min(self.rows, key=lambda r: (r.price_pp, -(r.deal_score or 0)))
        best = max(self.rows, key=_best_key)
        return {
            "offers": len(self.rows),
            "hotels": len({hotel_norm(r.hotel_name) for r in self.rows}),
            "min_pp": round(prices[0]),
            "median_pp": round(statistics.median(prices)),
            "best_score": max(scores) if scores else None,
            "scored": len(scores),
            "deals": sum(1 for s in scores if s >= DEAL_GOOD),
            "best_discount_pct": round(max(discounts), 1) if discounts else None,
            "cheapest": cheapest.brief(),
            "best": best.brief() if best.deal_score is not None else None,
        }


def _party_conditions(party: Party, today: date) -> list:
    periods = party_key_periods(party, today, today + timedelta(days=3 * 366))
    return [
        or_(
            *(
                and_(Offer.departure_date.between(frm, to), Offer.party_key == key)
                for frm, to, key in periods
            )
        )
    ]


async def load_rows(
    session: AsyncSession,
    f: MapFilters,
    party: Party | None = None,
    country: str | None = None,
    region_names: list[str] | None = None,
    ignore_dates: bool = False,
    now: datetime | None = None,
) -> list[Row]:
    now = now or datetime.now(UTC)
    today = now.date()
    conds = [
        Offer.is_available.is_(True),
        Offer.departure_date > today,
        Offer.last_seen_at >= now - timedelta(hours=f.fresh_hours),
        *(await load_blacklist(session)).conditions(),
    ]
    if not ignore_dates:
        if f.date_from:
            conds.append(Offer.departure_date >= f.date_from)
        if f.date_to:
            conds.append(Offer.departure_date <= f.date_to)
    if f.nights_min:
        conds.append(Offer.duration_nights >= f.nights_min)
    if f.nights_max:
        conds.append(Offer.duration_nights <= f.nights_max)
    if f.budget_pp:
        conds.append(Offer.price_per_person <= Decimal(f.budget_pp))
    if f.budget_total:
        conds.append(Offer.price_total <= Decimal(f.budget_total))
    if f.adults is not None:
        conds.append(Offer.adults == f.adults)
    if f.children is not None:
        conds.append(Offer.children == f.children)
    if party is not None and not party.is_default:
        # a non-default party (1 adult, a family) sees prices for exactly that party,
        # never 2-adult prices relabelled
        conds.extend(_party_conditions(party, today))
    elif f.adults is not None and f.children is not None and (f.adults, f.children) != (2, 0):
        # custom party without exact ages: the default listing for that count or prices
        # fetched for any family of that size ("2+1:7")
        conds.append(
            or_(Offer.party_key == "", Offer.party_key.like(f"{f.adults}+{f.children}%"))
        )
    elif f.children is not None or f.adults is not None:
        conds.append(Offer.party_key == "")
    if f.airports:
        raw = (await session.execute(select(Offer.departure_city).distinct())).scalars().all()
        conds.append(Offer.departure_city.in_(expand_airports(f.airports, raw) or f.airports))
    if f.meals:
        conds.append(Offer.meal_type.in_(f.meals))
    if f.stars_min:
        conds.append(Offer.hotel_stars >= f.stars_min)
    if f.rating_min:
        conds.append(Offer.hotel_rating >= f.rating_min)
    if f.providers:
        conds.append(Offer.provider.in_(f.providers))
    if country:
        conds.append(Offer.country == country)
    if region_names is not None:
        # "" stands for offers without a region (placed at the country's main resort area)
        named = [n for n in region_names if n]
        parts = [Offer.region.in_(named)] if named else []
        if "" in region_names or not named:
            parts.append(Offer.region.is_(None))
        conds.append(or_(*parts))

    stmt = (
        select(
            Offer.id,
            Offer.country,
            Offer.region,
            Offer.city,
            Offer.hotel_name,
            Offer.hotel_stars,
            Offer.hotel_rating,
            Offer.price_per_person,
            Offer.price_total,
            Offer.deal_score,
            DISCOUNT_PCT,
            Offer.departure_date,
            Offer.duration_nights,
            Offer.meal_type,
            Offer.provider,
            Offer.departure_city,
            Offer.image_url,
            Offer.offer_url,
            Offer.hotel_lat,
            Offer.hotel_lon,
        )
        .where(*conds)
        .order_by(Offer.price_per_person)
        .limit(ROW_LIMIT)
    )
    out: list[Row] = []
    for r in (await session.execute(stmt)).all():
        out.append(
            Row(
                id=str(r[0]),
                country=r[1],
                region=r[2],
                city=r[3],
                hotel_name=r[4],
                hotel_stars=float(r[5]) if r[5] is not None else None,
                hotel_rating=float(r[6]) if r[6] is not None else None,
                price_pp=float(r[7]),
                price_total=float(r[8]),
                deal_score=r[9],
                discount_pct=float(r[10]) if r[10] is not None else None,
                departure_date=r[11],
                nights=r[12],
                meal_type=r[13],
                provider=r[14],
                departure_city=r[15],
                image_url=r[16],
                offer_url=r[17],
                hotel_lat=r[18],
                hotel_lon=r[19],
            )
        )
    return out


def country_code(country: str) -> str | None:
    key = fold(country)
    return EXTRA_CODES.get(key) or COUNTRY_CODES.get(key)


async def locate(
    session: AsyncSession, pairs: set[tuple[str, str | None]]
) -> dict[tuple[str, str | None], Location | None]:
    """Coordinates for (country, region) pairs: stored/curated first, then a bounded number
    of online lookups. Pairs still unknown get the country's main resort area (approx)."""
    keys = {p: destination_key(p[0], p[1], None) for p in pairs}
    stored = {
        s.key: s
        for s in (
            await session.execute(
                select(DestinationLocation).where(DestinationLocation.key.in_(set(keys.values())))
            )
        ).scalars()
    }
    out: dict[tuple[str, str | None], Location | None] = {}
    todo: list[tuple[str, str | None]] = []
    for pair, key in keys.items():
        s = stored.get(key)
        if s:
            out[pair] = Location(key, s.label, s.latitude, s.longitude, s.source)
        else:
            todo.append(pair)
    # most common first is not known here; alphabetical keeps it deterministic
    todo.sort(key=lambda p: (p[0], p[1] or ""))
    looked_up = 0
    async with httpx.AsyncClient(timeout=8) as client:
        for country, region in todo:
            needs_network = bool(region) and not _curated_hit(region)
            if needs_network and looked_up >= GEOCODE_PER_REQUEST:
                out[(country, region)] = _fallback(country)
                continue
            looked_up += int(needs_network)
            try:
                out[(country, region)] = await resolve_location(
                    session, country, region, None, client
                )
            except Exception as exc:  # never break the map on one bad place
                logger.warning("Map: could not place %s / %s: %s", country, region, exc)
                out[(country, region)] = _fallback(country)
    return out


def _curated_hit(name: str) -> bool:
    from app.enrichment.locations import _curated

    return _curated(name) is not None


def _fallback(country: str) -> Location | None:
    main = COUNTRY_FALLBACK.get(fold(country))
    if not main:
        return None
    lat, lon = CURATED[main]
    return Location(fold(country), country, lat, lon, "country_fallback")


def _region_id(country: str, loc: Location | None, region: str | None) -> str:
    if loc is not None and loc.source != "country_fallback":
        return f"{fold(country)}@{loc.latitude:.2f},{loc.longitude:.2f}"
    return f"{fold(country)}#{fold(region)}"


async def build_map(session: AsyncSession, f: MapFilters, party: Party | None = None) -> dict:
    rows = await load_rows(session, f, party)
    pairs = {(r.country, r.region) for r in rows}
    locs = await locate(session, pairs)

    regions: dict[str, Bucket] = defaultdict(Bucket)
    region_meta: dict[str, dict] = {}
    names: dict[str, Counter] = defaultdict(Counter)
    countries: dict[str, Bucket] = defaultdict(Bucket)
    for r in rows:
        loc = locs.get((r.country, r.region))
        rid = _region_id(r.country, loc, r.region)
        regions[rid].rows.append(r)
        names[rid][r.region or ""] += 1
        countries[r.country].rows.append(r)
        if rid not in region_meta:
            region_meta[rid] = {
                "country": r.country,
                "lat": loc.latitude if loc else None,
                "lon": loc.longitude if loc else None,
                "approx": loc is None or loc.source == "country_fallback",
            }

    region_out = []
    by_country_regions: dict[str, list[dict]] = defaultdict(list)
    for rid, bucket in regions.items():
        meta = region_meta[rid]
        label = names[rid].most_common(1)[0][0] or meta["country"]
        item = {
            "id": rid,
            "name": label,
            "names": [n for n, _ in names[rid].most_common() if n],
            **meta,
            **bucket.summary(),
        }
        region_out.append(item)
        by_country_regions[meta["country"]].append(item)

    country_out = []
    for name, bucket in countries.items():
        regs = by_country_regions[name]
        placed = [g for g in regs if g["lat"] is not None]
        main = _fallback(name)
        if main is None and placed:
            top = max(placed, key=lambda g: g["offers"])
            lat, lon = top["lat"], top["lon"]
        elif main is not None:
            lat, lon = main.latitude, main.longitude
        else:
            lat = lon = None
        bounds = None
        if placed:
            bounds = [
                min(g["lon"] for g in placed),
                min(g["lat"] for g in placed),
                max(g["lon"] for g in placed),
                max(g["lat"] for g in placed),
            ]
        country_out.append(
            {
                "name": name,
                "iso2": country_code(name),
                "lat": lat,
                "lon": lon,
                "bounds": bounds,
                "regions": len(regs),
                **bucket.summary(),
            }
        )

    country_out.sort(key=lambda c: -c["offers"])
    region_out.sort(key=lambda g: -g["offers"])
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "total_offers": len(rows),
        "total_hotels": len({(r.country, hotel_norm(r.hotel_name)) for r in rows}),
        "truncated": len(rows) >= ROW_LIMIT,
        "deal_good": DEAL_GOOD,
        "countries": country_out,
        "regions": region_out,
    }


def _month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


async def region_detail(
    session: AsyncSession,
    f: MapFilters,
    country: str,
    region_names: list[str],
    party: Party | None = None,
    limit: int = 40,
) -> dict:
    """Hotels (best offer each) in one map destination, the cheapest price per month (ignoring
    the date filter, to show when it's cheapest) and per departure airport."""
    rows = await load_rows(session, f, party, country=country, region_names=region_names)
    all_dates = await load_rows(
        session, f, party, country=country, region_names=region_names, ignore_dates=True
    )

    hotels: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        hotels[hotel_norm(r.hotel_name)].append(r)
    hotel_out = []
    for group in hotels.values():
        best = max(group, key=_best_key)
        cheapest = min(group, key=lambda r: r.price_pp)
        hotel_out.append(
            {
                **best.brief(),
                "variants": len(group),
                "min_pp": round(cheapest.price_pp),
                "cheapest_id": cheapest.id,
            }
        )
    hotel_out.sort(key=lambda h: (-(h["deal_score"] or -1), h["min_pp"]))
    hotel_out = hotel_out[:limit]

    # Position, beach and transfer per hotel (app.hotels.places); agency coordinates win.
    keys = {place_key(h["hotel_name"], country): h for h in hotel_out}
    places = {
        p.key: p
        for p in (
            await session.execute(select(HotelPlace).where(HotelPlace.key.in_(list(keys))))
        ).scalars()
    }
    coords = {}
    for r in rows:
        if r.hotel_lat is not None and r.hotel_lon is not None:
            coords.setdefault(place_key(r.hotel_name, country), (r.hotel_lat, r.hotel_lon))
    for key, h in keys.items():
        p = places.get(key)
        lat, lon = coords.get(key) or (
            (p.latitude, p.longitude) if p and p.latitude is not None else (None, None)
        )
        h["lat"], h["lon"] = lat, lon
        h["beach_m"] = p.beach_m if p else None
        h["transfer_min"] = p.transfer_min if p else None

    months: dict[str, list[float]] = defaultdict(list)
    for r in all_dates:
        months[_month(r.departure_date)].append(r.price_pp)
    month_out = [
        {
            "month": m,
            "min_pp": round(min(p)),
            "median_pp": round(statistics.median(p)),
            "offers": len(p),
        }
        for m, p in sorted(months.items())
    ]

    airports: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        airports[canonical_airport(r.departure_city)].append(r.price_pp)
    airport_out = sorted(
        ({"airport": a, "min_pp": round(min(p)), "offers": len(p)} for a, p in airports.items()),
        key=lambda a: a["min_pp"],
    )

    summary = Bucket(rows).summary() if rows else None
    return {
        "country": country,
        "regions": region_names,
        "summary": summary,
        "hotels": hotel_out,
        "hotels_total": len(hotels),
        "months": month_out,
        "airports": airport_out,
    }
