""""Odkrywaj" (swipe cards): a queue of real offers that fit the trip basics, ordered by
taste learned from swipes and by how much cheaper than usual they are.

- right (like): remembered in "Polubione", the model learns;
- up (love): like ×2 and the offer goes to "Obserwowane" (price alerts);
- left (nope): the model learns, the hotel is not shown again for 30 days.

Swipes are kept per search profile ("dla kogo szukam").
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deals import _owner_chat_id, _party_conditions
from app.api.schemas import OfferResponse
from app.core.party import party_from_preferences
from app.core.search_profile import current_profile
from app.database.session import get_session
from app.deals.alerts import package_key
from app.deals.validation import validate_offer
from app.deals.value import offer_value
from app.discover.taste import Candidate, Swipe, build_model, offer_features, order, summary
from app.models.offer import Offer
from app.models.together import OfferSwipe
from app.services.app_settings_service import load_preferences
from app.services.offer_service import list_offers
from app.services.personal_service import daytime_flights_sql, hotel_norm, load_blacklist
from app.services.watchlist_service import add_to_watchlist, is_offer_watched, remove_from_watchlist

router = APIRouter(prefix="/api/discover", tags=["discover"])

NOPE_HIDE_DAYS = 30
CANDIDATE_POOL = 900
HISTORY_LIMIT = 2000


class Card(BaseModel):
    offer: OfferResponse
    match: int
    explore: bool
    why: list[str]


class QueueResponse(BaseModel):
    cards: list[Card]
    swipes: int
    likes: int
    learning_pct: int
    mode: str
    # what the queue is limited by, for the chips above the cards
    filters: list[str]
    pool: int


class SwipeIn(BaseModel):
    offer_id: UUID
    decision: Literal["nope", "like", "love"]


class LikedItem(BaseModel):
    swipe_id: UUID
    decision: str
    swiped_at: datetime
    offer: OfferResponse | None
    hotel_name: str
    country: str
    price_pp_then: float | None


def hotel_key(o: Offer) -> str:
    return f"{(o.country or '').lower()}|{hotel_norm(o.hotel_name)}"[:700]


async def _history(session: AsyncSession, profile: str) -> list[OfferSwipe]:
    return list(
        (
            await session.execute(
                select(OfferSwipe)
                .where(OfferSwipe.search_profile_id == profile)
                .order_by(OfferSwipe.created_at.desc())
                .limit(HISTORY_LIMIT)
            )
        ).scalars().all()
    )


def _model(history: list[OfferSwipe]):
    return build_model([Swipe(s.decision, s.features or {}) for s in history])


def _pln(v: int) -> str:
    return f"{v:,}".replace(",", " ") + " zł"


@router.get("/queue", response_model=QueueResponse)
async def queue(
    limit: int = Query(12, ge=1, le=40),
    mode: Literal["surprise", "mine"] = Query(
        "surprise", description="surprise = dowolny kraj; mine = kraje, wyżywienie i standard z profilu"
    ),
    country: str | None = Query(None, description="Tylko te kraje (po przecinku)"),
    exclude: str | None = Query(None, description="Id ofert już pokazanych (po przecinku)"),
    session: AsyncSession = Depends(get_session),
):
    """Next cards: fit your airports, party, budget and dates; never swiped before; one per
    hotel; real bargains first, then your taste the more you swipe."""
    profile = current_profile()
    prefs = await load_preferences(session)
    party = party_from_preferences(prefs)
    now = datetime.now(UTC)
    history = await _history(session, profile)
    model = _model(history)

    swiped_offers = {s.offer_id for s in history if s.offer_id}
    hide_hotels = {
        s.hotel_key
        for s in history
        if s.decision != "nope" or (now - s.created_at) < timedelta(days=NOPE_HIDE_DAYS)
    }
    skip_ids = {x.strip() for x in (exclude or "").split(",") if x.strip()}

    countries = [c.strip() for c in (country or "").split(",") if c.strip()] or (
        prefs.countries if mode == "mine" else []
    )
    filters: list[str] = []
    if prefs.home_airports:
        filters.append("Wylot: " + ", ".join(prefs.home_airports))
    if prefs.budget_pp_max:
        filters.append(f"do {_pln(prefs.budget_pp_max)}/os")
    if prefs.budget_total_max:
        filters.append(f"do {_pln(prefs.budget_total_max)} razem")
    if party:
        filters.append(party.label())
    if countries:
        filters.append(", ".join(countries[:3]) + ("…" if len(countries) > 3 else ""))

    offers, _ = await list_offers(
        session,
        departure_city=prefs.home_airports or None,
        country=countries or None,
        meal_type=(prefs.meals or None) if mode == "mine" else None,
        hotel_stars_min=(prefs.stars_min or None) if mode == "mine" else None,
        price_max=Decimal(prefs.budget_pp_max) if prefs.budget_pp_max else None,
        price_total_max=Decimal(prefs.budget_total_max) if prefs.budget_total_max else None,
        date_from=max(prefs.date_from, now.date()) if prefs.date_from else now.date() + timedelta(days=1),
        date_to=prefs.date_to,
        duration_min=prefs.nights_min,
        duration_max=prefs.nights_max,
        adults=prefs.adults,
        children=prefs.children,
        party_key_prefix=f"{party.adults}+{party.children}" if party else "",
        fresh_hours=prefs.max_price_age_hours,
        extra_conditions=[
            *_party_conditions(party, now.date()),
            *(await load_blacklist(session)).conditions(),
            *(daytime_flights_sql() if prefs.flights.avoid_night_flights else []),
        ],
        sort_by="value_pct",
        sort_order="desc",
        page_size=CANDIDATE_POOL,
    )

    seen_packages: set[tuple] = set()
    by_id: dict[str, Offer] = {}
    cands: list[Candidate] = []
    for o in offers:
        hk = hotel_key(o)
        if o.id in swiped_offers or hk in hide_hotels or str(o.id) in skip_ids:
            continue
        pk = package_key(o)
        if pk in seen_packages or not validate_offer(o, now=now).ok:
            continue
        seen_packages.add(pk)
        val = offer_value(o, now=now, history=[])
        pct = val.get("pct") if val else None
        cands.append(
            Candidate(
                key=str(o.id),
                feats=offer_features(o, pct),
                value_pct=pct,
                value_amount_pp=val.get("amount_pp") if val else None,
                rating=float(o.hotel_rating) if o.hotel_rating is not None else None,
                hotel_key=hk,
            )
        )
        by_id[str(o.id)] = o

    picked = order(cands, model, limit)
    cards = [
        Card(
            offer=OfferResponse.model_validate(by_id[c.key]),
            match=round(c.match),
            explore=c.explore,
            why=c.why,
        )
        for c in picked
    ]
    return QueueResponse(
        cards=cards,
        swipes=model.swipes,
        likes=sum(1 for s in history if s.decision != "nope"),
        learning_pct=round(model.trust * 100),
        mode=mode,
        filters=filters,
        pool=len({c.hotel_key for c in cands}),
    )


@router.post("/swipe")
async def swipe(body: SwipeIn, session: AsyncSession = Depends(get_session)):
    offer = await session.get(Offer, body.offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Nie ma takiej oferty.")
    profile = current_profile()
    val = offer_value(offer, history=[])
    added = False
    if body.decision == "love":
        chat = _owner_chat_id()
        if not await is_offer_watched(session, chat, offer.id):
            await add_to_watchlist(
                session, chat, offer.id,
                current_price=offer.price_per_person, current_deal_score=offer.deal_score,
            )
            added = True
    row = OfferSwipe(
        offer_id=offer.id,
        search_profile_id=profile,
        decision=body.decision,
        features=offer_features(offer, val.get("pct") if val else None),
        hotel_key=hotel_key(offer),
        added_to_watchlist=added,
    )
    session.add(row)
    await session.commit()
    total = (await _history(session, profile))
    model = _model(total)
    return {
        "id": str(row.id),
        "watched": body.decision == "love",
        "swipes": model.swipes,
        "learning_pct": round(model.trust * 100),
    }


@router.post("/undo")
async def undo(session: AsyncSession = Depends(get_session)):
    """Take back the last swipe; the card comes back."""
    last = (
        await session.execute(
            select(OfferSwipe)
            .where(OfferSwipe.search_profile_id == current_profile())
            .order_by(OfferSwipe.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if last is None:
        raise HTTPException(status_code=404, detail="Nie ma czego cofnąć.")
    offer = last.offer
    if last.added_to_watchlist and last.offer_id:
        await remove_from_watchlist(session, _owner_chat_id(), last.offer_id)
    await session.delete(last)
    await session.commit()
    return {
        "decision": last.decision,
        "offer": OfferResponse.model_validate(offer).model_dump(mode="json") if offer else None,
    }


@router.get("/liked", response_model=list[LikedItem])
async def liked(session: AsyncSession = Depends(get_session)):
    history = await _history(session, current_profile())
    out: list[LikedItem] = []
    seen: set = set()
    for s in history:
        if s.decision == "nope" or s.offer_id in seen:
            continue
        seen.add(s.offer_id)
        f = s.features or {}
        out.append(
            LikedItem(
                swipe_id=s.id,
                decision=s.decision,
                swiped_at=s.created_at,
                offer=OfferResponse.model_validate(s.offer) if s.offer is not None else None,
                hotel_name=f.get("_hotel") or (s.offer.hotel_name if s.offer else ""),
                country=f.get("country") or "",
                price_pp_then=f.get("_price_pp"),
            )
        )
    return out


@router.delete("/liked/{swipe_id}", status_code=204)
async def unlike(swipe_id: UUID, session: AsyncSession = Depends(get_session)):
    row = await session.get(OfferSwipe, swipe_id)
    if row is None or row.search_profile_id != current_profile():
        raise HTTPException(status_code=404, detail="Nie ma takiego polubienia.")
    # stays in the history as a "no", so the model learns the change of mind
    row.decision = "nope"
    await session.commit()


@router.get("/taste")
async def taste(session: AsyncSession = Depends(get_session)):
    history = await _history(session, current_profile())
    model = _model(history)
    return {
        "swipes": model.swipes,
        "likes": sum(1 for s in history if s.decision != "nope"),
        "loves": sum(1 for s in history if s.decision == "love"),
        "learning_pct": round(model.trust * 100),
        "dimensions": summary(model),
    }


@router.delete("/taste", status_code=204)
async def reset_taste(session: AsyncSession = Depends(get_session)):
    """Forget every swipe of this profile (Obserwowane stay)."""
    await session.execute(delete(OfferSwipe).where(OfferSwipe.search_profile_id == current_profile()))
    await session.commit()
