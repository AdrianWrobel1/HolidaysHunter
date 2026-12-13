"""Paste an agency link and watch the offer ("Wklej link i obserwuj")."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import OfferResponse
from app.database.session import get_session
from app.linkwatch.links import LinkError, parse_offer_link
from app.linkwatch.service import add_link, check_link, find_offer, owner_chat_id
from app.models.link_watch import LinkWatch
from app.services.watchlist_service import remove_from_watchlist

router = APIRouter(prefix="/api/links", tags=["links"])

STATUS_LABELS = {
    "matched": "Obserwujemy",
    "hotel": "Obserwujemy hotel (najtańszy termin)",
    "pending": "Czekamy na dane z biura",
    "gone": "Oferta zniknęła",
    "failed": "Nie udało się odczytać",
}


class LinkBody(BaseModel):
    url: str = Field(min_length=8, max_length=4000)
    target_pp: Decimal | None = Field(None, ge=0, description="Daj znać, gdy cena za osobę spadnie do")


class PricePoint(BaseModel):
    checked_at: datetime
    price_per_person: Decimal
    available: bool
    source: str


class LinkWatchResponse(BaseModel):
    id: UUID
    url: str
    provider: str
    status: str
    status_label: str
    match_kind: str | None
    offer: OfferResponse | None
    title: str | None
    hotel_name: str | None
    country: str | None
    departure_date: date | None
    nights: int | None
    departure_city: str | None
    adults: int | None
    children: int | None
    first_price_per_person: Decimal | None
    last_price_per_person: Decimal | None
    min_price_per_person: Decimal | None
    target_price_per_person: Decimal | None
    change_pct: float | None
    last_checked_at: datetime | None
    last_error: str | None
    created_at: datetime
    prices: list[PricePoint]
    parsed: dict


class AddLinkResponse(LinkWatchResponse):
    created: bool


def to_response(w: LinkWatch) -> LinkWatchResponse:
    change = None
    if w.first_price_per_person and w.last_price_per_person:
        change = round(float((w.last_price_per_person - w.first_price_per_person) / w.first_price_per_person * 100), 1)
    return LinkWatchResponse(
        id=w.id, url=w.url, provider=w.provider, status=w.status,
        status_label=STATUS_LABELS.get(w.status, w.status), match_kind=w.match_kind,
        offer=OfferResponse.model_validate(w.offer) if w.offer is not None else None,
        title=w.title, hotel_name=w.hotel_name, country=w.country, departure_date=w.departure_date,
        nights=w.nights, departure_city=w.departure_city, adults=w.adults, children=w.children,
        first_price_per_person=w.first_price_per_person, last_price_per_person=w.last_price_per_person,
        min_price_per_person=w.min_price_per_person, target_price_per_person=w.target_price_per_person,
        change_pct=change, last_checked_at=w.last_checked_at, last_error=w.last_error,
        created_at=w.created_at,
        prices=[PricePoint(checked_at=p.checked_at, price_per_person=p.price_per_person,
                           available=p.available, source=p.source) for p in w.prices],
        parsed=w.parsed or {},
    )


@router.post("/preview")
async def preview_link(body: LinkBody, session: AsyncSession = Depends(get_session)):
    """What we can read from the link and whether we already have the offer (no saving)."""
    try:
        link = parse_offer_link(body.url)
    except LinkError as exc:
        raise HTTPException(422, str(exc)) from exc
    offer, kind = await find_offer(session, link)
    return {
        "link": link.describe(),
        "match_kind": kind,
        "offer": OfferResponse.model_validate(offer) if offer is not None else None,
    }


@router.post("", response_model=AddLinkResponse, status_code=201)
async def watch_link(body: LinkBody, session: AsyncSession = Depends(get_session)):
    try:
        watch, created = await add_link(session, body.url, target_pp=body.target_pp)
    except LinkError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(watch)
    return AddLinkResponse(**to_response(watch).model_dump(), created=created)


@router.get("", response_model=list[LinkWatchResponse])
async def list_links(session: AsyncSession = Depends(get_session)):
    rows = (
        await session.execute(select(LinkWatch).where(LinkWatch.active.is_(True)).order_by(LinkWatch.created_at.desc()))
    ).scalars().all()
    return [to_response(w) for w in rows]


async def _get(session: AsyncSession, watch_id: UUID) -> LinkWatch:
    w = await session.get(LinkWatch, watch_id)
    if w is None:
        raise HTTPException(404, "Nie ma takiego linku")
    return w


@router.post("/{watch_id}/check", response_model=LinkWatchResponse)
async def check_now(watch_id: UUID, session: AsyncSession = Depends(get_session)):
    w = await _get(session, watch_id)
    await check_link(session, w, force_page=True)
    await session.commit()
    await session.refresh(w)
    return to_response(w)


class TargetBody(BaseModel):
    target_pp: Decimal | None = Field(None, ge=0)


@router.patch("/{watch_id}", response_model=LinkWatchResponse)
async def set_target(watch_id: UUID, body: TargetBody, session: AsyncSession = Depends(get_session)):
    w = await _get(session, watch_id)
    w.target_price_per_person = body.target_pp
    await session.commit()
    await session.refresh(w)
    return to_response(w)


@router.delete("/{watch_id}", status_code=204)
async def delete_link(watch_id: UUID, session: AsyncSession = Depends(get_session)):
    w = await _get(session, watch_id)
    if w.offer_id is not None and w.match_kind in ("exact", "same_trip"):
        # another active link may rely on the same watchlist entry for its drop alerts
        others = (
            await session.execute(
                select(LinkWatch.id).where(
                    LinkWatch.offer_id == w.offer_id,
                    LinkWatch.id != w.id,
                    LinkWatch.active.is_(True),
                    LinkWatch.match_kind.in_(("exact", "same_trip")),
                )
            )
        ).first()
        if others is None:
            await remove_from_watchlist(session, owner_chat_id(), w.offer_id)
    await session.delete(w)
    await session.commit()
