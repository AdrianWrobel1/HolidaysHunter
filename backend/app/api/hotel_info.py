"""Hotel facts (facilities, beach, airport transfer) and search-by-sentence."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import async_session_factory, get_session
from app.hotels.features import FEATURE_LABELS, KIDS_FEATURES
from app.hotels.places import place_for_offer, run_hotel_places
from app.models.hotel_place import HotelPlace
from app.models.offer import Offer
from app.planner.gemini import gemini_enabled
from app.planner.nl_search import NlSearchRequest, NlSearchResponse, parse_search

router = APIRouter(tags=["hotel-info"])


class HotelInfo(BaseModel):
    features: list[dict]
    latitude: float | None = None
    longitude: float | None = None
    coords_source: str | None = None
    beach_m: int | None = None
    beach_name: str | None = None
    beach_checked: bool = False
    airport_iata: str | None = None
    airport_name: str | None = None
    transfer_min: int | None = None
    transfer_km: float | None = None
    transfer_source: str | None = None
    transfer_checked: bool = False
    agency_says_beach: bool = False


@router.get("/api/hotel-info/features")
async def feature_list() -> dict:
    return {
        "features": [{"code": k, "label": v, "kids": k in KIDS_FEATURES} for k, v in FEATURE_LABELS.items()],
        "gemini": gemini_enabled(),
    }


@router.get("/api/hotel-info/status")
async def places_status(session: AsyncSession = Depends(get_session)) -> dict:
    total = (await session.execute(select(func.count(HotelPlace.id)))).scalar_one()
    beach = (
        await session.execute(select(func.count(HotelPlace.id)).where(HotelPlace.beach_checked_at.is_not(None)))
    ).scalar_one()
    transfer = (
        await session.execute(select(func.count(HotelPlace.id)).where(HotelPlace.transfer_min.is_not(None)))
    ).scalar_one()
    return {"hotels": total, "beach_checked": beach, "transfer_known": transfer}


@router.post("/api/hotel-info/refresh")
async def refresh_now(limit: int = 10) -> dict:
    """Run one batch now (normally every 20 min)."""
    return await run_hotel_places(async_session_factory, limit=max(0, min(limit, 50)))


@router.get("/api/hotel-info/offer/{offer_id}", response_model=HotelInfo)
async def offer_hotel_info(offer_id: UUID, session: AsyncSession = Depends(get_session)) -> HotelInfo:
    offer = await session.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(404, "Nie ma takiej oferty")
    place = await place_for_offer(session, offer)
    tags = (place.features if place and place.features is not None else offer.hotel_tags) or []
    info = HotelInfo(
        features=[{"code": t, "label": FEATURE_LABELS.get(t, t)} for t in tags],
        agency_says_beach="przy_plazy" in tags,
    )
    if place:
        info.latitude, info.longitude, info.coords_source = place.latitude, place.longitude, place.coords_source
        info.beach_m, info.beach_name = place.beach_m, place.beach_name
        info.beach_checked = place.beach_checked_at is not None and place.coords_source != "none"
        info.airport_iata, info.airport_name = place.airport_iata, place.airport_name
        info.transfer_min, info.transfer_km, info.transfer_source = (
            place.transfer_min, place.transfer_km, place.transfer_source,
        )
        info.transfer_checked = place.transfer_checked_at is not None and place.coords_source != "none"
        if offer.arrival_airport and place.airport_iata and offer.arrival_airport != place.airport_iata:
            # measured from another airport than this offer flies to
            info.airport_iata, info.airport_name = offer.arrival_airport, None
            info.transfer_min = info.transfer_km = info.transfer_source = None
    return info


@router.post("/api/search/parse", response_model=NlSearchResponse)
async def parse_sentence(req: NlSearchRequest, session: AsyncSession = Depends(get_session)) -> NlSearchResponse:
    """A sentence -> search filters (Gemini when configured, rules otherwise)."""
    return await parse_search(session, req.query)
