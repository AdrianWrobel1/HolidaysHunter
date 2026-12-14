"""Protection after purchase: keep tracking the price of an offer you already bought.

Agencies run price guarantees and free-change windows that change from season to season,
so the app does not claim a refund. It tells you when the same offer (or the same hotel on
the same dates at another agency) is now cheaper than what you paid, with the difference,
so you can ask the agency.
"""

from __future__ import annotations

import html
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.offer import Offer
from app.services.personal_service import hotel_condition
from app.trips.store import Purchase, Purchases, load_purchases, save_purchases

logger = logging.getLogger(__name__)

Sender = Callable[[str], Awaitable[bool]]

# An alert needs the price to fall at least this much under what was paid (per person).
MIN_DROP_PCT = 2.0
MIN_DROP_PLN = 50.0
# ...and a further drop of this much before the next alert for the same purchase.
REPEAT_DROP_PLN = 30.0

PROTECTION_TIPS = [
    "Zadzwoń lub napisz do biura (albo agenta, u którego kupiłeś) i podaj numer rezerwacji oraz nową cenę ze zrzutem ekranu.",
    "Część biur ma gwarancję najniższej ceny (zwrot różnicy) albo pozwala bezpłatnie zmienić rezerwację na tańszą. "
    "Warunki zmieniają się co sezon i zależą od daty zakupu: sprawdź swoją umowę i regulamin promocji.",
    "Jeśli biuro nie oddaje różnicy, zapytaj o zmianę pokoju lub wyżywienia na lepsze w tej samej cenie.",
]


def snapshot(offer: Offer) -> dict:
    return {
        "provider": offer.provider,
        "hotel_name": offer.hotel_name,
        "country": offer.country,
        "region": offer.region,
        "departure_date": offer.departure_date,
        "return_date": offer.return_date,
        "duration_nights": offer.duration_nights,
        "departure_city": offer.departure_city,
        "meal_type": offer.meal_type,
        "offer_url": offer.offer_url,
        "adults": offer.adults,
        "children": offer.children,
        "transport_type": offer.transport_type,
        "product_fp": offer.product_fp,
    }


async def _offer(session: AsyncSession, offer_id: str) -> Offer | None:
    try:
        oid = UUID(offer_id)
    except ValueError:
        return None
    return await session.get(Offer, oid)


async def same_trip_elsewhere(session: AsyncSession, p: Purchase, exclude_id=None) -> Offer | None:
    """Cheapest available offer for the same hotel, date, nights, board and party (any agency)."""
    if not p.departure_date or not p.hotel_name:
        return None
    conds = [
        hotel_condition(p.hotel_name, p.country),
        Offer.departure_date == p.departure_date,
        Offer.duration_nights == (p.duration_nights or 0),
        Offer.meal_type == p.meal_type,
        *([Offer.return_date == p.return_date] if p.return_date else []),
        Offer.is_available.is_(True),
    ]
    # Per-person prices are only comparable for the same party: a family price divided by
    # adults + children is not bookable by two adults (and vice versa).
    if p.adults is not None:
        conds += [Offer.adults == p.adults, Offer.children == (p.children or 0)]
    # a coach or own-transport offer is not the same trip as a flight package
    if p.transport_type:
        conds.append(Offer.transport_type == p.transport_type)
    if exclude_id is not None:
        conds.append(Offer.id != exclude_id)
    q = select(Offer).where(*conds).order_by(Offer.price_per_person).limit(1)
    return (await session.execute(q)).scalars().first()


async def purchase_status(session: AsyncSession, p: Purchase, today: date | None = None) -> dict:
    today = today or date.today()
    offer = await _offer(session, p.offer_id)
    # the row may have been updated into another product (room, board, dates, flights)
    changed = bool(offer and p.product_fp and offer.product_fp and offer.product_fp != p.product_fp)
    current = float(offer.price_per_person) if offer and offer.is_available and not changed else None
    other = await same_trip_elsewhere(session, p, exclude_id=offer.id if changed else None)
    other_pp = float(other.price_per_person) if other else None
    best = min((x for x in (current, other_pp) if x is not None), default=None)
    diff_pp = round(p.paid_pp - best) if best is not None else None
    return {
        **p.model_dump(mode="json"),
        "current_pp": round(current) if current is not None else None,
        "current_available": bool(offer and offer.is_available),
        "product_changed": changed,
        "current_seen_at": offer.last_seen_at.isoformat() if offer else None,
        "elsewhere": (
            {
                "offer_id": str(other.id),
                "provider": other.provider,
                "price_pp": round(float(other.price_per_person)),
                "departure_city": other.departure_city,
                "offer_url": other.offer_url,
            }
            if other and str(other.id) != p.offer_id
            else None
        ),
        "best_now_pp": round(best) if best is not None else None,
        "saving_pp": diff_pp if diff_pp and diff_pp > 0 else 0,
        "saving_total": round(diff_pp * p.persons) if diff_pp and diff_pp > 0 else 0,
        "departed": bool(p.departure_date and p.departure_date < today),
        "tips": PROTECTION_TIPS,
    }


def _alert_text(p: Purchase, st: dict) -> str:
    name = html.escape(p.hotel_name)
    lines = [
        "🛡️ <b>Kupiona wycieczka jest teraz tańsza</b>",
        f"🏨 {name} · {p.departure_date:%d.%m.%Y}" if p.departure_date else f"🏨 {name}",
        f"Zapłaciłeś: {round(p.paid_pp)} zł/os. · teraz: <b>{st['best_now_pp']} zł/os.</b>",
        f"Różnica: <b>{st['saving_total']} zł</b> dla {p.persons} os.",
    ]
    if st.get("elsewhere") and st["elsewhere"]["price_pp"] == st["best_now_pp"]:
        e = st["elsewhere"]
        lines.append(f"Najtaniej teraz w: {html.escape(e['provider'])} (wylot {html.escape(e['departure_city'])})")
    lines.append("Co zrobić: " + html.escape(PROTECTION_TIPS[0]))
    lines.append("<i>" + html.escape(PROTECTION_TIPS[1]) + "</i>")
    return "\n".join(lines)


async def run_purchase_checks(session: AsyncSession, sender: Sender | None, now: datetime | None = None) -> dict:
    """Update lowest-seen prices and alert on a real drop below what was paid."""
    now = now or datetime.now(UTC)
    purchases = await load_purchases(session, lock=True)
    sent = 0
    for p in purchases.items:
        if p.archived or (p.departure_date and p.departure_date < now.date()):
            continue
        st = await purchase_status(session, p, now.date())
        best = st["best_now_pp"]
        p.last_checked_at = now
        if best is None:
            continue
        if p.lowest_seen_pp is None or best < p.lowest_seen_pp:
            p.lowest_seen_pp, p.lowest_seen_at = float(best), now
        drop = p.paid_pp - best
        if drop < max(MIN_DROP_PLN, p.paid_pp * MIN_DROP_PCT / 100):
            continue
        if p.last_alert_pp is not None and best > p.last_alert_pp - REPEAT_DROP_PLN:
            continue
        if sender is not None and await sender(_alert_text(p, st)):
            p.last_alert_pp = float(best)
            sent += 1
    await save_purchases(session, purchases)
    await session.commit()
    return {"checked": len(purchases.items), "sent": sent}


def new_purchase(offer: Offer, paid_pp: float | Decimal | None, **extra) -> Purchase:
    persons = max(1, (offer.adults or 2) + (offer.children or 0))
    pp = float(paid_pp) if paid_pp else float(offer.price_per_person)
    return Purchase(
        offer_id=str(offer.id),
        paid_pp=pp,
        paid_total=extra.pop("paid_total", None) or round(pp * persons, 2),
        persons=extra.pop("persons", None) or persons,
        lowest_seen_pp=pp,
        **snapshot(offer),
        **extra,
    )


def upsert_purchase(purchases: Purchases, p: Purchase) -> Purchases:
    old = purchases.find(p.offer_id)
    if old is not None:
        # editing the price or booking number keeps the ticked checklist
        p.checklist_done, p.reminded_on, p.reminded_items = old.checklist_done, old.reminded_on, old.reminded_items
    return Purchases(items=[*(x for x in purchases.items if x.offer_id != p.offer_id), p])
