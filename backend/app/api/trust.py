"""Trust API: re-check a price at the agency, condition changes, plan B, why no alert."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import OfferResponse
from app.database.session import get_session
from app.deals.conditions import condition_changes
from app.deals.plan_b import find_plan_b
from app.deals.verify import verify_offers
from app.deals.why_no_alert import explain_profile
from app.models.offer import Offer
from app.models.travel_profile import TravelProfile

router = APIRouter(tags=["trust"])


@router.post("/api/offers/{offer_id}/verify")
async def verify_offer_now(offer_id: UUID, session: AsyncSession = Depends(get_session)):
    """Read the agency again right now and say whether the price still holds."""
    offer = await session.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    checks = await verify_offers(session, [offer], force=True)
    check = checks[offer.id]
    if check.status in ("changed", "gone"):
        from app.deals.service import rescore_countries

        try:
            await rescore_countries(session, {offer.country})
        except Exception:  # scoring must not hide the check result
            pass
    await session.commit()
    await session.refresh(offer)
    plan_b = None
    if check.status == "gone":
        plan_b = await find_plan_b(session, offer)
        from app.deals.plan_b import notify_gone_watched

        try:  # a watched offer found gone here gets its plan B message too
            await notify_gone_watched(session)
            await session.commit()
        except Exception:
            pass
    return {
        "check": check.as_details(),
        "offer": OfferResponse.model_validate(offer).model_dump(mode="json"),
        "plan_b": plan_b,
    }


@router.get("/api/offers/{offer_id}/changes")
async def offer_condition_changes(offer_id: UUID, session: AsyncSession = Depends(get_session)):
    """Changes of room, board, length, return date and flight times, newest first."""
    if await session.get(Offer, offer_id) is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    events = await condition_changes(session, offer_id)
    return [{"at": e["at"].isoformat(), "changes": e["changes"]} for e in events]


@router.get("/api/offers/{offer_id}/plan-b")
async def offer_plan_b(offer_id: UUID, session: AsyncSession = Depends(get_session)):
    """Closest available alternatives: same hotel other dates/airports, then similar hotels."""
    offer = await session.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    return await find_plan_b(session, offer)


@router.get("/api/profiles/{profile_id}/why-no-alert")
async def why_no_alert(profile_id: UUID, session: AsyncSession = Depends(get_session)):
    """Where the offers of this saved search drop out on the way to an alert."""
    profile = await session.get(TravelProfile, profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    return await explain_profile(session, profile)


@router.get("/api/offers/{offer_id}/savings")
async def offer_savings(offer_id: UUID, session: AsyncSession = Depends(get_session)):
    """„Ile zaoszczędzę, jeśli zmienię warunki?”: cheaper real variants of the same hotel."""
    from app.deals.savings import find_savings

    offer = await session.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    return await find_savings(session, offer)
