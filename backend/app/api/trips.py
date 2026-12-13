"""Trip features: go anywhere, flight+hotel vs package, risks, hotel check, purchases,
weekly report and the per-offer trip plan."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_session
from app.models.offer import Offer
from app.services.app_settings_service import load_preferences
from app.trips.anywhere import AnywhereRequest, go_anywhere
from app.trips.checklist import checklist, upcoming
from app.trips.diy import compare_offer, load_diy_settings
from app.trips.hotel_check import find_note, hotel_links, upsert_note
from app.trips.itinerary import ItineraryRequest, plan_itinerary
from app.trips.purchases import new_purchase, purchase_status, run_purchase_checks, upsert_purchase
from app.trips.risk import MSZ_LEVELS, assess
from app.trips.store import (
    DIY_SETTINGS_KEY,
    DiySettings,
    HotelNote,
    RiskNote,
    RiskNotes,
    TravelDocuments,
    load_travel_documents,
    save_travel_documents,
    WeeklyReportSettings,
    load_hotel_notes,
    load_purchases,
    load_risk_notes,
    load_weekly_settings,
    save_hotel_notes,
    save_json,
    save_purchases,
    save_risk_notes,
    save_weekly_settings,
)
from app.trips.weekly import build_report, format_report, send_report, telegram_sender

router = APIRouter(prefix="/api/trips", tags=["trips"])


async def _offer(session: AsyncSession, offer_id: str) -> Offer:
    try:
        oid = uuid.UUID(offer_id)
    except ValueError as exc:
        raise HTTPException(404, "Nie ma takiej oferty") from exc
    offer = await session.get(Offer, oid)
    if not offer:
        raise HTTPException(404, "Nie ma takiej oferty")
    return offer


# --- go anywhere ------------------------------------------------------------------------------


@router.post("/anywhere")
async def anywhere(req: AnywhereRequest, session: AsyncSession = Depends(get_session)):
    return await go_anywhere(session, req)


# --- flight + hotel vs package ---------------------------------------------------------------


@router.get("/diy/{offer_id}")
async def diy(offer_id: str, live: bool = True, session: AsyncSession = Depends(get_session)):
    return await compare_offer(session, await _offer(session, offer_id), live=live)


@router.get("/diy-settings", response_model=DiySettings)
async def get_diy_settings(session: AsyncSession = Depends(get_session)):
    return await load_diy_settings(session)


@router.put("/diy-settings", response_model=DiySettings)
async def put_diy_settings(body: DiySettings, session: AsyncSession = Depends(get_session)):
    await save_json(session, DIY_SETTINGS_KEY, body.model_dump(mode="json"))
    await session.commit()
    return body


# --- risks --------------------------------------------------------------------------------------


@router.get("/risk/{offer_id}")
async def offer_risk(offer_id: str, session: AsyncSession = Depends(get_session)):
    o = await _offer(session, offer_id)
    prefs = await load_preferences(session)
    return assess(
        o.country, o.region, o.departure_date, o.return_date,
        notes=await load_risk_notes(session), tolerance=prefs.weather.heat_tolerance,
    )


@router.get("/risk")
async def destination_risk(
    country: str,
    date_from: date,
    date_to: date,
    region: str | None = None,
    session: AsyncSession = Depends(get_session),
):
    prefs = await load_preferences(session)
    return assess(country, region, date_from, date_to, notes=await load_risk_notes(session), tolerance=prefs.weather.heat_tolerance)


@router.get("/risk-notes")
async def get_risk_notes(session: AsyncSession = Depends(get_session)):
    return {"notes": (await load_risk_notes(session)).countries, "levels": MSZ_LEVELS}


@router.put("/risk-notes/{country}", response_model=RiskNotes)
async def put_risk_note(country: str, body: RiskNote, session: AsyncSession = Depends(get_session)):
    notes = await load_risk_notes(session)
    body.country = country
    notes.countries = [n for n in notes.countries if n.country.lower() != country.lower()] + [body]
    saved = await save_risk_notes(session, notes)
    await session.commit()
    return saved


@router.delete("/risk-notes/{country}", response_model=RiskNotes)
async def delete_risk_note(country: str, session: AsyncSession = Depends(get_session)):
    notes = await load_risk_notes(session)
    notes.countries = [n for n in notes.countries if n.country.lower() != country.lower()]
    saved = await save_risk_notes(session, notes)
    await session.commit()
    return saved


# --- hotel check ----------------------------------------------------------------------------------


@router.get("/hotel-check")
async def hotel_check(
    name: str = Query(..., min_length=1),
    country: str = Query(..., min_length=1),
    region: str | None = None,
    city: str | None = None,
    session: AsyncSession = Depends(get_session),
):
    note = find_note(await load_hotel_notes(session), name, country)
    return {"links": hotel_links(name, country, region, city), "note": note}


@router.get("/hotel-notes")
async def list_hotel_notes(session: AsyncSession = Depends(get_session)):
    return (await load_hotel_notes(session)).hotels


@router.put("/hotel-notes", response_model=HotelNote | None)
async def put_hotel_note(body: HotelNote, session: AsyncSession = Depends(get_session)):
    notes = await load_hotel_notes(session, lock=True)
    body.updated_at = datetime.now(UTC)
    saved = await save_hotel_notes(session, upsert_note(notes, body))
    await session.commit()
    return find_note(saved, body.name, body.country)


# --- purchases ------------------------------------------------------------------------------------


class PurchaseIn(BaseModel):
    offer_id: str
    paid_pp: float | None = Field(None, gt=0)
    paid_total: float | None = Field(None, gt=0)
    persons: int | None = Field(None, ge=1, le=12)
    booking_ref: str | None = Field(None, max_length=80)
    note: str | None = Field(None, max_length=500)


@router.get("/purchases")
async def list_purchases(session: AsyncSession = Depends(get_session)):
    items = (await load_purchases(session)).items
    out = [await purchase_status(session, p) for p in items if not p.archived]
    out.sort(key=lambda x: x.get("departure_date") or "")
    return out


@router.post("/purchases", status_code=201)
async def add_purchase(body: PurchaseIn, session: AsyncSession = Depends(get_session)):
    offer = await _offer(session, body.offer_id)
    paid_pp = body.paid_pp
    if paid_pp is None and body.paid_total and body.persons:
        paid_pp = body.paid_total / body.persons
    p = new_purchase(
        offer, paid_pp, paid_total=body.paid_total, persons=body.persons,
        booking_ref=body.booking_ref, note=body.note,
    )
    purchases = await load_purchases(session, lock=True)
    await save_purchases(session, upsert_purchase(purchases, p))
    await session.commit()
    return await purchase_status(session, p)


@router.delete("/purchases/{offer_id}", status_code=204)
async def delete_purchase(offer_id: str, session: AsyncSession = Depends(get_session)):
    purchases = await load_purchases(session, lock=True)
    purchases.items = [p for p in purchases.items if p.offer_id != offer_id]
    await save_purchases(session, purchases)
    await session.commit()


@router.post("/purchases/check")
async def check_purchases(notify: bool = False, session: AsyncSession = Depends(get_session)):
    return await run_purchase_checks(session, telegram_sender if notify else None)


# --- countdown and "before you go" checklist ----------------------------------------------------


@router.get("/checklists")
async def list_checklists(session: AsyncSession = Depends(get_session)):
    """Upcoming bought trips, nearest first, each with its countdown and checklist."""
    today = date.today()
    docs = await load_travel_documents(session)
    return [checklist(p, docs, today) for p in upcoming((await load_purchases(session)).items, today)]


@router.get("/purchases/{offer_id}/checklist")
async def get_checklist(offer_id: str, session: AsyncSession = Depends(get_session)):
    p = (await load_purchases(session)).find(offer_id)
    if p is None:
        raise HTTPException(404, "Nie ma takiego zakupu")
    return checklist(p, await load_travel_documents(session))


class ChecklistTick(BaseModel):
    done: bool


@router.put("/purchases/{offer_id}/checklist/{item_id}")
async def tick_checklist(offer_id: str, item_id: str, body: ChecklistTick, session: AsyncSession = Depends(get_session)):
    purchases = await load_purchases(session, lock=True)
    p = purchases.find(offer_id)
    if p is None:
        raise HTTPException(404, "Nie ma takiego zakupu")
    docs = await load_travel_documents(session)
    if item_id not in {x["id"] for x in checklist(p, docs)["items"]}:
        raise HTTPException(404, "Nie ma takiego punktu listy")
    done = set(p.checklist_done)
    (done.add if body.done else done.discard)(item_id)
    p.checklist_done = sorted(done)
    await save_purchases(session, purchases)
    await session.commit()
    return checklist(p, docs)


@router.get("/documents", response_model=TravelDocuments)
async def get_documents(session: AsyncSession = Depends(get_session)):
    return await load_travel_documents(session)


@router.put("/documents", response_model=TravelDocuments)
async def put_documents(body: TravelDocuments, session: AsyncSession = Depends(get_session)):
    saved = await save_travel_documents(session, body)
    await session.commit()
    return saved


# --- weekly report ----------------------------------------------------------------------------------


@router.get("/weekly/settings", response_model=WeeklyReportSettings)
async def get_weekly_settings(session: AsyncSession = Depends(get_session)):
    return await load_weekly_settings(session)


@router.put("/weekly/settings", response_model=WeeklyReportSettings)
async def put_weekly_settings(body: WeeklyReportSettings, session: AsyncSession = Depends(get_session)):
    cur = await load_weekly_settings(session)
    body.last_sent_at = cur.last_sent_at
    saved = await save_weekly_settings(session, body)
    await session.commit()
    return saved


@router.get("/weekly/preview")
async def weekly_preview(session: AsyncSession = Depends(get_session)):
    cfg = await load_weekly_settings(session)
    report = await build_report(session, max_items=cfg.max_items)
    return {"text": format_report(report), "counts": report["counts"], "settings": cfg}


@router.post("/weekly/send")
async def weekly_send(session: AsyncSession = Depends(get_session)):
    return await send_report(session, telegram_sender, force=True)


# --- trip plan ---------------------------------------------------------------------------------------


@router.post("/itinerary/{offer_id}")
async def itinerary(offer_id: str, body: ItineraryRequest, session: AsyncSession = Depends(get_session)):
    return await plan_itinerary(session, await _offer(session, offer_id), body)
