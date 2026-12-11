"""Offer enrichments: weather & sea temperature, real trip cost, hotel review pros/cons, compare."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_session
from app.enrichment import trip_cost
from app.enrichment.locations import set_manual_location
from app.enrichment.reviews import review_summary
from app.enrichment.service import compare_offers, load_offers, offer_trip_cost, offer_weather
from app.models.enrichment import DestinationLocation
from app.models.offer import Offer

router = APIRouter(prefix="/api", tags=["enrichment"])

MAX_COMPARE = 4


async def _offer(session: AsyncSession, offer_id: UUID) -> Offer:
    offers = await load_offers(session, [offer_id])
    if not offers:
        raise HTTPException(status_code=404, detail="Offer not found")
    return offers[0]


@router.get("/offers/{offer_id}/weather")
async def get_offer_weather(offer_id: UUID, session: AsyncSession = Depends(get_session)) -> dict:
    """Air/sea temperature, sunshine and rain for the offer's dates (forecast or climate normals)."""
    result = await offer_weather(session, await _offer(session, offer_id))
    await session.commit()  # keep cached coordinates/normals
    return result


@router.get("/offers/{offer_id}/trip-cost")
async def get_offer_trip_cost(offer_id: UUID, session: AsyncSession = Depends(get_session)) -> dict:
    """Package price plus airport transport, parking, baggage, tips, visa and local fees."""
    result = await offer_trip_cost(session, await _offer(session, offer_id))
    await session.commit()  # keep cached exchange rates
    return result


@router.get("/offers/{offer_id}/reviews")
async def get_offer_reviews(offer_id: UUID, session: AsyncSession = Depends(get_session)) -> dict:
    """Guest ratings from every provider selling this hotel, condensed into pros and cons."""
    return await review_summary(session, await _offer(session, offer_id))


@router.get("/compare")
async def compare(
    ids: list[UUID] = Query(..., description="2-4 offer ids: ?ids=a&ids=b"),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Side-by-side comparison with the winner of each metric (null on a tie)."""
    unique = list(dict.fromkeys(ids))
    if not 2 <= len(unique) <= MAX_COMPARE:
        raise HTTPException(status_code=400, detail=f"Podaj od 2 do {MAX_COMPARE} różnych ofert")
    result = await compare_offers(session, unique)
    await session.commit()
    if len(result["offers"]) < 2:
        raise HTTPException(status_code=404, detail="Za mało istniejących ofert do porównania")
    return result


@router.get("/trip-cost/settings", response_model=trip_cost.TripCostSettings)
async def get_trip_cost_settings(session: AsyncSession = Depends(get_session)):
    return await trip_cost.load_settings(session)


@router.put("/trip-cost/settings", response_model=trip_cost.TripCostSettings)
async def put_trip_cost_settings(
    body: trip_cost.TripCostSettings, session: AsyncSession = Depends(get_session)
):
    saved = await trip_cost.save_settings(session, body)
    await session.commit()
    return saved


class LocationOverride(BaseModel):
    label: str = Field(..., min_length=1, max_length=300)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)


@router.get("/weather/locations")
async def list_locations(session: AsyncSession = Depends(get_session)) -> list[dict]:
    """Coordinates used for each destination and how they were found (check 'country_fallback')."""
    rows = (await session.execute(select(DestinationLocation).order_by(DestinationLocation.key))).scalars()
    return [
        {"key": r.key, "label": r.label, "latitude": r.latitude, "longitude": r.longitude, "source": r.source}
        for r in rows
    ]


@router.put("/weather/locations/{key}")
async def override_location(
    key: str, body: LocationOverride, session: AsyncSession = Depends(get_session)
) -> dict:
    """Fix a destination's coordinates by hand; manual entries are never replaced automatically."""
    loc = await set_manual_location(session, key, body.label, body.latitude, body.longitude)
    await session.commit()
    return loc.__dict__
