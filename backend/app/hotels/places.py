"""Hotel facts shared across offers: sync from offers, OSM lookups, copy back to offers.

Flow (scheduler, after imports):
1. ``sync_places`` - one hotel_places row per hotel (normalized name + country) with the
   agencies' coordinates, facility tags (union over agencies) and arrival airport.
2. ``refresh_places`` - for a few hotels per run: find coordinates by name when no agency
   gave them, nearest OSM beach, nearest charter airport and OSRM driving time.
3. ``apply_to_offers`` - copy beach_m, transfer_min and the tag union onto offers so the
   search can filter and sort on them.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.enrichment.locations import COUNTRY_CODES, fold, resolve_location
from app.hotels.features import ordered
from app.hotels.osm import OsmClient, airport_candidates, estimate_route, haversine_m
from app.models.hotel_place import HotelPlace
from app.models.offer import Offer
from app.services.personal_service import hotel_norm

logger = logging.getLogger(__name__)

RECHECK_AFTER = timedelta(days=90)
MAX_ATTEMPTS = 3
PAUSE_SECONDS = 1.5  # between OSM calls (fair use)
COORDS_MOVED_M = 300


def place_key(hotel_name: str, country: str) -> str:
    return f"{hotel_norm(hotel_name)}|{country}"


# The hotel's transfer is measured from one airport; an offer that flies to another one
# gets no transfer time rather than a wrong one.
TRANSFER_SQL = (
    "CASE WHEN o.arrival_airport IS NULL OR o.arrival_airport = hp.airport_iata "
    "THEN hp.transfer_min END"
)

# SQL twin of place_key, for joins with offers.
KEY_SQL = "regexp_replace(lower(trim(o.hotel_name)), '\\s+', ' ', 'g') || '|' || o.country"


async def sync_places(session: AsyncSession) -> int:
    """Create/refresh hotel_places from available offers. Returns rows touched."""
    rows = (
        await session.execute(
            select(
                Offer.hotel_name, Offer.country, Offer.region, Offer.hotel_lat, Offer.hotel_lon,
                Offer.hotel_features, Offer.arrival_airport,
            )
            .where(Offer.is_available.is_(True))
            .distinct()
        )
    ).all()
    agg: dict[str, dict] = {}
    for name, country, region, lat, lon, feats, airport in rows:
        key = place_key(name, country)
        a = agg.setdefault(key, {
            "name": name, "country": country, "regions": Counter(), "coords": [],
            "features": set(), "airports": Counter(),
        })
        if region:
            a["regions"][region] += 1
        if lat is not None and lon is not None:
            a["coords"].append((lat, lon))
        a["features"].update(feats or [])
        if airport:
            a["airports"][airport] += 1
    if not agg:
        return 0

    existing = {
        p.key: p
        for p in (
            await session.execute(select(HotelPlace).where(HotelPlace.key.in_(list(agg))))
        ).scalars()
    }
    touched = 0
    for key, a in agg.items():
        place = existing.get(key)
        if place is None:
            place = HotelPlace(key=key, hotel_name=a["name"][:500], country=a["country"], attempts=0)
            session.add(place)
        region = a["regions"].most_common(1)[0][0] if a["regions"] else None
        features = ordered(a["features"])
        airport = a["airports"].most_common(1)[0][0] if a["airports"] else None
        changed = False
        if a["coords"]:
            lat = sum(c[0] for c in a["coords"]) / len(a["coords"])
            lon = sum(c[1] for c in a["coords"]) / len(a["coords"])
            moved = (
                place.latitude is None
                or place.coords_source != "agency"
                or haversine_m(place.latitude, place.longitude, lat, lon) > COORDS_MOVED_M
            )
            if moved:
                place.latitude, place.longitude, place.coords_source = lat, lon, "agency"
                place.beach_checked_at = place.transfer_checked_at = None
                place.attempts = 0
                changed = True
        if region and place.region != region:
            place.region, changed = region, True
        if features != (place.features or []):
            place.features, changed = features, True
        if airport and airport != place.arrival_airport:
            place.arrival_airport = airport
            place.transfer_checked_at = None
            changed = True
        touched += changed
    await session.flush()
    return touched


async def _lookup(osm: OsmClient, session: AsyncSession, place: HotelPlace) -> None:
    now = datetime.now(UTC)
    if place.latitude is None:
        near = None
        loc = await resolve_location(session, place.country, place.region, None)
        if loc is not None:
            near = (loc.latitude, loc.longitude)
        found = await osm.find_hotel(place.hotel_name, near, COUNTRY_CODES.get(fold(place.country)))
        await asyncio.sleep(PAUSE_SECONDS)
        if found is None:
            place.coords_source = "none"
            place.last_error = "Nie znaleziono hotelu w OpenStreetMap"
            place.beach_checked_at = place.transfer_checked_at = now
            return
        place.latitude, place.longitude, place.coords_source = found[0], found[1], "nominatim"
    lat, lon = place.latitude, place.longitude

    if place.beach_checked_at is None or now - place.beach_checked_at > RECHECK_AFTER:
        beach = await osm.beach(lat, lon)
        place.beach_m = beach.distance_m if beach else None
        place.beach_name = beach.name if beach else None
        place.beach_checked_at = now
        await asyncio.sleep(PAUSE_SECONDS)

    if place.transfer_checked_at is None or now - place.transfer_checked_at > RECHECK_AFTER:
        airports = await osm.airports(lat, lon)
        await asyncio.sleep(PAUSE_SECONDS)
        best = None
        for ap in airport_candidates(airports, place.arrival_airport):
            route = await osm.drive((ap.lat, ap.lon), (lat, lon))
            await asyncio.sleep(PAUSE_SECONDS / 2)
            if route is None:
                route = estimate_route(ap.straight_km)
            if best is None or route.minutes < best[1].minutes:
                best = (ap, route)
        if best:
            ap, route = best
            place.airport_iata, place.airport_name = ap.iata, ap.name
            place.transfer_min, place.transfer_km, place.transfer_source = (
                route.minutes, route.km, route.source,
            )
        else:
            place.airport_iata = place.airport_name = place.transfer_source = None
            place.transfer_min = place.transfer_km = None
        place.transfer_checked_at = now
    place.last_error = None


async def refresh_places(
    session: AsyncSession, *, limit: int = 20, osm: OsmClient | None = None
) -> dict[str, int]:
    """Look up beach/airport for up to ``limit`` hotels that need it (oldest first)."""
    now = datetime.now(UTC)
    stale = now - RECHECK_AFTER
    places = (
        await session.execute(
            select(HotelPlace)
            .where(
                HotelPlace.attempts < MAX_ATTEMPTS,
                (HotelPlace.beach_checked_at.is_(None))
                | (HotelPlace.transfer_checked_at.is_(None))
                | (HotelPlace.beach_checked_at < stale)
                | (HotelPlace.transfer_checked_at < stale),
            )
            .order_by(HotelPlace.coords_source.is_(None), HotelPlace.created_at)
            .limit(limit)
        )
    ).scalars().all()
    stats: dict[str, int] = defaultdict(int)
    own = osm is None
    osm = osm or OsmClient()
    try:
        for place in places:
            try:
                await _lookup(osm, session, place)
                stats["ok"] += 1
            except Exception as exc:  # network trouble: retry on a later run
                place.attempts = (place.attempts or 0) + 1
                place.last_error = str(exc)[:300]
                stats["failed"] += 1
                logger.warning("Hotel place %s: %s", place.key, exc)
            await session.flush()
    finally:
        if own:
            await osm.close()
    return dict(stats)


async def apply_to_offers(session: AsyncSession) -> int:
    """Copy hotel facts onto offers (only rows whose values differ)."""
    result = await session.execute(
        text(
            f"""
            UPDATE offers o SET
                beach_m = hp.beach_m,
                transfer_min = {TRANSFER_SQL},
                hotel_tags = hp.features
            FROM hotel_places hp
            WHERE hp.key = {KEY_SQL}
              AND (o.beach_m IS DISTINCT FROM hp.beach_m
                   OR o.transfer_min IS DISTINCT FROM ({TRANSFER_SQL})
                   OR o.hotel_tags IS DISTINCT FROM hp.features)
            """
        )
    )
    return result.rowcount or 0


async def run_hotel_places(session_factory, *, limit: int = 20) -> dict[str, int]:
    """Scheduled job body. Commits after each phase."""
    async with session_factory() as session:
        synced = await sync_places(session)
        await session.commit()
        stats = await refresh_places(session, limit=limit)
        await session.commit()
        applied = await apply_to_offers(session)
        await session.commit()
    return {"synced": synced, **stats, "offers_updated": applied}


async def place_for_offer(session: AsyncSession, offer: Offer) -> HotelPlace | None:
    return (
        await session.execute(
            select(HotelPlace).where(HotelPlace.key == place_key(offer.hotel_name, offer.country))
        )
    ).scalar_one_or_none()
